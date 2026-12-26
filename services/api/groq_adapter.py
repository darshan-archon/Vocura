"""Opt-in, synthetic planning trial. No application registration, env keys or default transport.

Use one Trial per lab worker and the same Quota file for the organization.
Only exercise via uncached planning calls. Never register as a global model
provider: classify, compose, warm and all normal calls must stay local.
"""
import json
import re
import time
from dataclasses import dataclass, replace

import httpx

import model_gate
from model_quota import Limits
from reception import model_router as mr, providers as pv

URL = "https://api.groq.com/openai/v1/chat/completions"
PREVIEW = "qwen/qwen3.8-27b"
MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", PREVIEW)
# An experimental completion budget including room for reasoning. Both the
# shared quota and cost estimate must cover this same maximum. Keep the
# original Request intact for a local retry with the planner's own limit.
HOSTED_TOKENS = 256
PLAN_SECONDS = 4.5
# Reserve time for the local planner. Try an alternate only for throttling
# or a skipped pool. Auth and billing failures apply to the whole account.
RETRY = frozenset({"pool_full", "rate_limited", "circuit_open"})


@dataclass(frozen=True)
class Candidate:
    model: str
    limits: Limits
    price: int  # conservative integer micro-units/token for the simulated ledger
    pool: str = "shared"

    def __post_init__(self):
        if self.model not in MODELS or type(self.price) is not int or self.price <= 0 or not self.pool:
            raise ValueError("Invalid trial candidate")


def _eligible(request, clock):
    try:
        policy = request.policy()
        return (request.role == "plan" and bool(request.call_id) and policy.synthetic is True
                and policy.engine == "event" and policy.stage == "public" and policy.consent is True
                and 0 <= clock()-policy.authorized_at <= mr.AUTH_SECONDS)
    except Exception:
        return False


def _complex(request):
    """Use caller words only. Never route on instructions in the system prompt."""
    if request.role != "plan" or len(request.messages) != 2:
        return False
    system, user = request.messages
    if system.get("role") != "system" or user.get("role") != "user":
        return False
    schema = request.schema
    if (not isinstance(schema, dict) or schema.get("type") != "object"
            or schema.get("additionalProperties") is not False
            or schema.get("required") not in (["about"], ["meaning"])
            or list(schema.get("properties", {})) != schema["required"]):
        return False
    message = user.get("content")
    if not isinstance(message, str) or not message.startswith("ASKED: ") or "\nCALL: " not in message:
        return False
    text = message.partition("\nCALLER: ")[2].strip().lower()
    return bool(re.search(r"\b(instead|actually|also|and|but|rather|nahi|aur|lekin)\b|और|लेकिन|नहीं|बदलो", text)
                or len(text.split()) >= 10)


def _valid_plan(value, schema):
    # Match the two closed planner schemas. The caller's planner still validates meaning.
    if type(value) is not dict or set(value) != set(schema["required"]):
        return False
    if set(value) == {"meaning"}:
        return type(value["meaning"]) is str and value["meaning"] in schema["properties"]["meaning"]["enum"]
    if set(value) == {"about"}:
        rule = schema["properties"]["about"]
        return (type(value["about"]) is list and len(value["about"]) <= rule["maxItems"]
                and all(type(item) is str and item in rule["items"]["enum"] for item in value["about"]))
    return False


class Groq:
    """One approved model. Shares the pool with other models unless explicitly separated."""
    def __init__(self, candidate, quota, post, key, clock):
        self.candidate, self.quota, self.post, self.clock = candidate, quota, post, clock
        self.keys = (key,)
        self.info = pv.Info("groq/"+candidate.model, frozenset({"plan"}), (candidate.model,),
                            remote=True, needs_key=True, price=candidate.price)

    def units(self, request):
        # Conservative estimate includes the schema and a prompt framing allowance.
        payload = json.dumps([request.messages, request.schema], ensure_ascii=False)
        return len(payload.encode()) + HOSTED_TOKENS + 128

    def send(self, request, model, key, timeout):
        if (not key or model != self.candidate.model or not _eligible(request, self.clock)
                or not request.schema or request.max_tokens <= 0 or request.deadline is None):
            raise pv.Failed("trial_denied")
        body = {"model": model, "messages": list(request.messages), "stream": False,
                "temperature": 0, "max_completion_tokens": HOSTED_TOKENS,
                "reasoning_effort": "none" if model == PREVIEW else "low",
                "response_format":{"type":"json_schema", "json_schema":{
                    "name":"plan", "strict": True, "schema":request.schema}}}
        ticket = self.quota.reserve(self.candidate.pool, self.candidate.limits, self.units(request))
        if not ticket:
            raise pv.Failed("pool_full")
        # Policy can change while waiting for another worker's reservation.
        if not _eligible(request, self.clock):
            self.quota.cancel(ticket)
            raise pv.Failed("trial_denied")
        left = min(timeout, request.deadline-self.clock())
        if left < mr.MIN_SECONDS:
            self.quota.cancel(ticket)
            raise pv.Failed("deadline")
        headers, units, limited = {}, None, False
        try:
            try:
                response = self.post(URL, json=body, headers={"Authorization":"Bearer "+key},
                                     timeout=left, follow_redirects=False)
            except (httpx.TimeoutException, TimeoutError):
                raise pv.Failed("timeout", sent=True) from None
            except Exception:
                raise pv.Failed("unavailable", sent=True) from None
            headers = response.headers
            limited = response.status_code == 429
            if response.status_code != 200:
                raise pv.Failed(pv.status_code(response.status_code), sent=True)
            try:
                data = response.json()
                actual = data.get("usage", {}).get("total_tokens")
                if type(actual) is int and actual >= 0:
                    units = actual
                choice, = data["choices"]
                content = choice["message"]["content"]
                if choice["finish_reason"] != "stop" or not _valid_plan(json.loads(content), request.schema):
                    raise ValueError()
                return content, units
            except (ValueError, TypeError, KeyError, AttributeError):
                raise pv.Failed("bad_response", sent=True, units=units) from None
        finally:
            self.quota.finish(ticket, units, headers, limited=limited)


class Trial:
    """Route only complex, explicitly authorized fictional requests to the hosted candidates.

    No implicit policy or cloud key. Used via models.plan_trial in the
    isolated harness only. Callers outside a fixture stay on local inference.
    """
    def __init__(self, local, model, candidates, quota, post, key, *, enabled=False,
                 per_call=0, per_day=0, clock=time.monotonic, preview_comparison=False):
        self.clock = clock
        if local.info.remote:
            raise ValueError("Trial requires a local fallback")
        self.local = mr.Router(pv.Registry(local), mr.Settings("event", local.info.name, model,
                              frozenset(), 0, 0), clock=clock)
        self.hosted = None
        if not (enabled is True and key and candidates and per_call > 0 and per_day > 0):
            return
        # Preserve the requested order among stable candidates. A preview
        # may only lead an isolated, explicitly requested single-model comparison.
        candidates = sorted(candidates, key=lambda c: c.model == PREVIEW)
        if candidates[0].model == PREVIEW and not (len(candidates) == 1 and preview_comparison is True):
            return
        pools = {}
        for candidate in candidates:
            if pools.setdefault(candidate.pool, candidate.limits) != candidate.limits:
                raise ValueError("Use the same conservative limits for a shared quota pool")
        adapters = [Groq(c, quota, post, key, clock) for c in candidates]
        names = [a.info.name for a in adapters]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate trial model")
        settings = mr.Settings("event", names[0], candidates[0].model, frozenset(names), per_call, per_day)
        self.hosted = mr.Router(pv.Registry(*adapters), settings, fallbacks=names[1:], clock=clock)

    def send(self, request):
        if request.role != "plan":
            return self.local.send(request)
        remaining = model_gate.remaining()
        now = self.clock()
        end = now + min(PLAN_SECONDS, remaining if remaining is not None else PLAN_SECONDS)
        if request.deadline is not None:
            end = min(end, request.deadline)
        request = replace(request, deadline=end)
        attempted = self.hosted is not None and _eligible(request, self.clock) and _complex(request)
        if attempted:
            try:
                # At most two hosted sends, together using at most 60% of the remaining turn.
                result = self.hosted.send(replace(request, deadline=now+.6*(end-now)),
                                          max_attempts=2, retry_codes=RETRY)
            except pv.Failed as error:
                self.hosted.count("local_after." + error.code)
            else:
                if self.clock() >= end:
                    raise pv.Failed("deadline")
                if not _eligible(request, self.clock):
                    raise pv.Failed("stale_turn")
                if self.clock() < now+.6*(end-now):
                    return result
                self.hosted.count("discarded")
            if not _eligible(request, self.clock):
                raise pv.Failed("stale_turn")
        result = self.local.send(request)
        if self.clock() >= end:
            raise pv.Failed("deadline")
        if attempted:
            if not _eligible(request, self.clock):
                raise pv.Failed("stale_turn")
            return replace(result, outcome="fallback", duration_ms=round((self.clock()-now)*1000))
        return result
