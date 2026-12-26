"""Opt-in public, synthetic lab turns only. Caller owns redaction and fallback."""
import asyncio
from concurrent.futures import Future
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from collections import Counter

import httpx

import model_gate
from groq_adapter import URL, MODELS
from model_quota import Quota, Limits
from reception.model_router import Policy

ROLES = ("interpret", "answer")
DB = "/var/lib/v2s-quota/usage.db"
FILE = Path("/run/secrets/v2s-hosted")
_counts = Counter()
_lock = threading.Lock()
_MAX = 512


class Unavailable(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def snapshot():
    with _lock:
        return dict(_counts)


def _count(code, n=1):
    with _lock:
        _counts[code] += n


def _env():
    if not FILE.is_file():
        return os.environ
    if FILE.stat().st_uid or FILE.stat().st_mode & 0o077:
        raise Unavailable("settings")
    values = dict(line.split("=", 1) for line in FILE.read_text().splitlines() if line)
    values["VOCURA_ENV"] = os.getenv("VOCURA_ENV")
    # Only the explicit hosted overlay may override the file's disabled defaults.
    for switch in ("V2S_HOSTED", "V2S_HOSTED_SYNTHETIC"):
        values[switch] = os.getenv(switch, "0")
    return values


def _development(env):
    if (env.get("V2S_HOSTED_SYNTHETIC") == "1" or env.get("V2S_HOSTED") == "1"):
        if env.get("VOCURA_ENV") != "development":
            raise Unavailable("denied")


_development(_env())


def _settings():
    env = _env()
    _development(env)
    if env.get("V2S_HOSTED") != "1" or env.get("V2S_HOSTED_SYNTHETIC") != "1":
        raise Unavailable("off")
    key = env.get("GROQ_API_KEY", "").strip()
    models = env.get("V2S_HOSTED_MODELS", "").split(",")
    pools = env.get("V2S_HOSTED_LIMITS", "").split(";")
    if (not key or len(models) != len(set(models)) or not set(models) <= set(MODELS[:2])
            or len(pools) not in (1, len(models))):
        raise Unavailable("settings")
    limits = []
    for row in pools:
        values = tuple(map(int, row.split(",")))
        if len(values) != 4 or min(values) < 1:
            raise Unavailable("settings")
        limits.append(Limits(*values))
    return key, [(m, "shared" if len(pools) == 1 else m, limits[i % len(pools)])
                 for i, m in enumerate(models)]


def ready():
    try:
        _, candidates = _settings()
        quota = Quota(DB)
        return any(quota.reserve(pool, cap, _MAX + 128, probe=True) for _, pool, cap in candidates)
    except Exception:
        return False


def _fits(value, rule):
    """Fail closed on schema keywords outside the agreed subset."""
    if rule.keys() - {"type", "properties", "required", "additionalProperties", "enum", "items",
                      "minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum",
                      "description", "title", "const", "anyOf"}:
        return False
    if "anyOf" in rule:
        return (not rule.keys() - {"anyOf", "description", "title"}
                and any(_fits(value, option) for option in rule["anyOf"]))
    kind = rule["type"]
    if isinstance(kind, list):
        return any(_fits(value, dict(rule, type=k)) for k in kind)
    if "enum" in rule and not any(type(value) is type(x) and x == value for x in rule["enum"]):
        return False
    if "const" in rule and (type(value) is not type(rule["const"]) or value != rule["const"]):
        return False
    if kind == "object":
        props = rule["properties"]
        return (type(value) is dict and rule.get("additionalProperties") is False
                and set(value) == set(props) == set(rule["required"])
                and all(_fits(value[k], sub) for k, sub in props.items()))
    if kind == "array":
        return (type(value) is list and rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", math.inf)
                and all(_fits(x, rule["items"]) for x in value))
    if kind == "string":
        return type(value) is str and rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", math.inf)
    if kind in ("number", "integer"):
        return (type(value) in ((int,) if kind == "integer" else (int, float)) and math.isfinite(value)
                and rule.get("minimum", -math.inf) <= value <= rule.get("maximum", math.inf))
    return (kind == "null" and value is None) or (kind == "boolean" and type(value) is bool)


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _post(body, key, end):
    async def send():
        async with asyncio.timeout(end - time.monotonic()):
            async with httpx.AsyncClient(proxy="http://groq-relay:8080", trust_env=False,
                                         follow_redirects=False) as client:
                if time.monotonic() >= end:
                    raise TimeoutError
                async with client.stream("POST", URL, json=body, headers={"Authorization": "Bearer "+key}) as r:
                    if r.status_code != 200:
                        return r.status_code, r.headers, {}
                    data = bytearray()
                    async for chunk in r.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 65536:
                            raise ValueError
                    return 200, r.headers, json.loads(data, object_pairs_hook=_object)
    with asyncio.Runner() as runner:
        return runner.run(send())


def _check(policy, end):
    current = policy()
    if (not isinstance(current, Policy) or current.engine != "event" or current.stage != "public"
            or current.consent is not True or current.synthetic is not True):
        raise Unavailable("denied")
    if time.monotonic() >= end:
        raise Unavailable("timeout")


def _bounded_post(body, key, end):
    # DNS cleanup or a stalled transport must never hold the model worker.
    # Only this one HTTP operation may outlive the wait. No callback can
    # apply its answer or initiate a retry. Keep its quota reservation.
    pending = Future()

    def send():
        try:
            if time.monotonic() >= end:
                raise TimeoutError
            pending.set_result(_post(body, key, end))
        except Exception as exc:
            pending.set_exception(exc)

    threading.Thread(target=send, daemon=True).start()
    return pending.result(timeout=max(0, end - time.monotonic()))


def _request(role, system, user, schema, call_id, policy, end):
    if (role not in ROLES or not call_id or not callable(policy) or schema.get("type") != "object"
            or not all(isinstance(s, str) and s.strip() for s in (system, user))
            or re.search(r"@|(?:\d[\s()./+:-]*){4,}|gsk_|\b(?:otp|password|dob)\b", system+" "+user, re.I)):
        raise Unavailable("denied")
    _check_deadline = end - time.monotonic()
    if _check_deadline <= 0:
        raise Unavailable("timeout")
    key, candidates = _settings()
    quota = Quota(DB)
    for model, pool, limits in candidates:
        body = dict(model=model, messages=[dict(role="system", content=system), dict(role="user", content=user)],
                    stream=False, temperature=0, max_completion_tokens=_MAX, reasoning_effort="low",
                    response_format={"type":"json_schema", "json_schema":{
                        "name":role, "strict":True, "schema":schema}})
        # Estimate in Unicode characters so Devanagari isn't charged per UTF-8
        # byte. Keep output/framing headroom. Quota.finish reconciles actual
        # token usage and independently enforces the provider's header bounds.
        estimate = len(json.dumps(body, ensure_ascii=False)) + _MAX + 128
        _check(policy, end)
        ticket = quota.reserve(pool, limits, estimate)
        if not ticket:
            continue
        try:
            _check(policy, end)
        except Exception:
            quota.cancel(ticket)
            raise
        status, headers, tokens = None, {}, None
        try:
            _count(model)
            status, headers, reply = _bounded_post(body, key, end)
            units = (reply.get("usage") or {}).get("total_tokens")
            if type(units) is int and units >= 0:
                tokens = units
                _count("tokens", units)
        finally:
            if status is not None or time.monotonic() < end:
                quota.finish(ticket, tokens, headers, limited=status == 429)
        _check(policy, end)
        if status == 429:
            _count("limited")
            continue
        if status != 200:
            raise Unavailable("http")
        choice, = reply["choices"]
        if choice["finish_reason"] != "stop" or choice["message"].get("refusal"):
            raise Unavailable("incomplete")
        value = json.loads(choice["message"]["content"], object_pairs_hook=_object)
        if not _fits(value, schema):
            raise Unavailable("invalid")
        return value
    raise Unavailable("quota")


def ask(role, system, user, schema, *, call_id, policy):
    start = time.monotonic()
    remaining = model_gate.remaining()
    end = start + min(2.5, remaining if remaining is not None else 2.5)
    try:
        value = _request(role, system, user, schema, call_id, policy, end)
        if time.monotonic() >= end:
            raise Unavailable("timeout")
    except Unavailable as error:
        code = error.code
    except (TimeoutError, httpx.TimeoutException):
        code = "timeout"
    except httpx.RequestError:
        code = "network"
    except Exception:
        code = "invalid"
    else:
        _count(role)
        return value
    finally:
        _count("elapsed_ms", round(1000 * (time.monotonic() - start)))
    _count(code)
    raise Unavailable(code)
