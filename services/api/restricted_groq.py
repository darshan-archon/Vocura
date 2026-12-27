"""Restricted Groq transport. No call, caller text, transcript or hospital tools.
One instance and HTTP pool per API lifespan. Limits are per process.
"""
import asyncio
import json
import logging
import math
import re
import os
import time
from collections import Counter, deque
from dataclasses import dataclass, field

import httpx

from general_answers import CONCEPTS, delay, unique
import model_router
import public_dialogue
import workflow_dialogue

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
MODELS = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
MAX_BYTES = 8192
log = logging.getLogger("vocura.groq")


@dataclass(frozen=True)
class Config:
    key: str = field(repr=False)
    model: str = MODELS[0]
    seconds: float = 1.8
    tokens: int = 256
    concurrency: int = 2
    rpm: int = 8
    requests: int = 32
    policy: str = "definitions"

    def __post_init__(self):
        if (self.model not in MODELS or self.policy not in {"definitions","fallback","selective"} or not self.key or len(self.key) > 512
                or not self.key.isascii() or not self.key.isprintable() or " " in self.key
                or not .1 <= self.seconds <= 1.8 or not 64 <= self.tokens <= 384
                or not 1 <= self.concurrency <= 4 or not 1 <= self.rpm <= 60
                or not 1 <= self.requests <= 1000):
            raise ValueError("Invalid restricted provider configuration")


def configured(env=None, *, live_test=False):
    env = os.environ if env is None else env
    if env.get("VOCURA_ROTATED_TEST_KEY") != "1" or env.get("VOCURA_GROQ_EGRESS_APPROVED") != "1":
        return None
    if live_test:
        if env.get("VOCURA_GROQ_LIVE_TEST") != "1":
            return None
    elif env.get("VOCURA_GROQ_ENABLED", "false").lower() != "true":
        return None
    try:
        return Config(env.get("GROQ_API_KEY", ""), env.get("GROQ_MODEL", MODELS[0]),
                      float(env.get("VOCURA_GROQ_TIMEOUT_SECONDS", "1.8")),
                      int(env.get("VOCURA_GROQ_MAX_OUTPUT_TOKENS", "256")),
                      int(env.get("VOCURA_GROQ_CONCURRENCY", "2")),
                      int(env.get("VOCURA_GROQ_RPM", "8")),
                      int(env.get("VOCURA_GROQ_REQUEST_LIMIT", "32")),
                      env.get("VOCURA_GROQ_POLICY", "definitions"))
    except (TypeError, ValueError, OverflowError):
        log.warning("Restricted provider disabled: missing or invalid configuration")
        return None


def payload(config, concept, lang):
    if isinstance(concept,workflow_dialogue.Inquiry):
        return concept.payload(config,lang)
    if isinstance(concept,public_dialogue.Brief):
        return public_dialogue.payload(config,concept,lang)
    question, choices = model_router.context(concept, lang)
    approved = choices[-1]
    props = {name: {"type": "string", "enum": choices} for name, choices in (
        ("concept", [concept]), ("language", [lang]), ("status", ["answer", "abstain"]),
        ("answer", [*choices, ""]))}
    schema = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    system = ("For " + concept + " in " + lang +
              " return status answer and copy this reviewed answer exactly, or abstain with an empty answer. " + approved)
    if len(choices) > 1:
        system = ("You are a hospital receptionist. In " + lang + ", select the clearest spoken answer to the "
                  "specific question. Prefer only the detail requested. Preserve the facts and all qualifiers. "
                  "If not supported, abstain with an empty answer. Approved source: " + approved)
    return {"model": config.model, "stream": False, "max_completion_tokens": config.tokens,
            "reasoning_effort": "low", "temperature": 0,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "reviewed_definition", "strict": True, "schema": schema}},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": question}]}


@dataclass(frozen=True)
class Outcome:
    status: str
    text: str = ""
    tokens: int | None = None
    network_ms: float = 0
    validation_ms: float = 0
    http: int = 0
    completion_tokens: int | None = None
    quota_pause: int = 0


def quota_pause(headers, tokens):
    """Conservative local admission from Groq's RPD and TPM response headers.
    Stop before the next request, never delay the current caller or retry it.
    Ignore unparseable data. A server 429 still takes precedence.
    """
    pause=0
    for kind,minimum,cap in (("requests",1,86400),("tokens",tokens,60)):
        left=headers.get("x-ratelimit-remaining-"+kind,"")
        if not re.fullmatch(r"[0-9]{1,12}",left) or int(left)>=minimum:
            continue
        value=headers.get("x-ratelimit-reset-"+kind,"")
        parts=re.fullmatch(r"(?:(\d{1,3})h)?(?:(\d{1,4})m)?(?:(\d{1,6}(?:\.\d{1,6})?)s)?(?:(\d{1,6})ms)?",value)
        if not parts or not value:
            continue
        h,m,s,ms=(float(part or 0) for part in parts.groups())
        wait=math.ceil(h*3600+m*60+s+ms/1000)
        if wait:
            pause=max(pause,min(wait,cap))
    return pause


def validate(raw, concept, lang, config):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    choice, = data["choices"]
    message = choice["message"]
    usage = data["usage"]
    used = usage["total_tokens"]
    completion = usage["completion_tokens"]
    if (data["model"] != config.model or choice["finish_reason"] not in ("stop","length")
            or data.get("error") is not None or message.get("role") != "assistant"
            or any(message.get(k) is not None for k in ("function_call", "tool_calls", "refusal", "audio"))
            or type(used) is not int or type(completion) is not int or not 0 < completion <= config.tokens
            or not completion <= used <= config.tokens + 2048 or type(message["content"]) is not str):
        raise ValueError("invalid envelope")
    # A valid envelope can still contain a cut-off reply. Never speak it
    # or replay the generation, even if the partial JSON happens to parse.
    if choice["finish_reason"]=="length":
        return "truncated","",used,completion
    try:
        obj = json.loads(message["content"], object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return "invalid","",used,completion
    if isinstance(concept,workflow_dialogue.Inquiry):
        try:
            return "answer",concept.validate(obj,lang),used,completion
        except ValueError:
            return "invalid","",used,completion
    if isinstance(concept,public_dialogue.Brief):
        try:
            line=public_dialogue.render(concept,lang,obj)
        except ValueError:
            # Tokens were billed even when a valid envelope held unsafe prose.
            return "invalid","",used,completion
        return "answer",line,used,completion
    _, allowed = model_router.context(concept, lang)
    for status, text in [*(("answer", line) for line in allowed), ("abstain", "")]:
        if obj == dict(status=status, concept=concept, language=lang, answer=text):
            return status, text, used, completion
    raise ValueError("invalid proposition")


class Provider:
    def __init__(self, config, *, transport=None, clock=time.monotonic, budget=None):
        self.budget = budget
        self.simulated = isinstance(transport, httpx.MockTransport)
        self.config = config
        self.clock = clock
        self.client = httpx.AsyncClient(transport=transport, trust_env=False, verify=True,
            follow_redirects=False, limits=httpx.Limits(max_connections=config.concurrency,
                max_keepalive_connections=config.concurrency, keepalive_expiry=15))
        self.inflight = self.sent = self.failures = 0
        self.until = 0
        self.recent = deque()
        self.outcomes = Counter()

    @property
    def state(self):
        if self.until > self.clock():
            return "open"
        return "half_open" if self.until else "closed"

    async def close(self):
        await self.client.aclose()

    def report(self, result):
        self.outcomes[result.status] += 1
        log.info("provider=groq model=%s outcome=%s http=%d network_ms=%.2f validation_ms=%.2f tokens=%s breaker=%s",
                 self.config.model, result.status, result.http, result.network_ms, result.validation_ms,
                 result.tokens, self.state)
        return result

    async def ask(self, concept, lang, seconds, *, reservation=None):
        # Atomic on the owning event loop up to first await. No waiting queue.
        cfg = self.config
        if not self.simulated and (self.budget is None or not reservation):
            return self.report(Outcome("guard"))
        if isinstance(concept,(public_dialogue.Brief,workflow_dialogue.Inquiry)):
            if (concept.stage and not workflow_dialogue.enabled() or not public_dialogue.enabled() or not concept.safe() or cfg.policy!="selective"
                    or lang not in ("en-IN","hi-IN") or not math.isfinite(seconds) or seconds<.05):
                return self.report(Outcome("ineligible"))
        elif ((concept, lang) not in CONCEPTS and (cfg.policy == "definitions"
                or concept not in model_router.SHORT or lang not in ("en-IN", "hi-IN"))
                or not math.isfinite(seconds) or seconds < .05):
            return self.report(Outcome("ineligible"))
        now = self.clock()
        while self.recent and now-self.recent[0] >= 60:
            self.recent.popleft()
        if self.state == "open" or self.until and self.inflight:
            return self.report(Outcome("breaker"))
        if self.sent >= cfg.requests or len(self.recent) >= cfg.rpm:
            return self.report(Outcome("quota"))
        if self.inflight >= cfg.concurrency:
            return self.report(Outcome("busy"))
        probe = bool(self.until)
        self.recent.append(now)
        self.sent += 1
        self.inflight += 1
        status, text, tokens, code, retry = "invalid", "", None, 0, 0
        started = time.perf_counter()
        checked = completion = None
        pause = 0
        try:
            limit = min(seconds, cfg.seconds)
            timeout = httpx.Timeout(connect=min(.45, limit), read=limit, write=min(.4, limit), pool=min(.1, limit))
            async with asyncio.timeout(limit):
                body = payload(cfg, concept, lang)
                if len(json.dumps(body, ensure_ascii=False).encode()) > 4096:
                    raise ValueError("payload limit")
                async with self.client.stream("POST", ENDPOINT, json=body,
                        headers={"Authorization": "Bearer " + cfg.key, "Accept-Encoding": "identity"},
                        timeout=timeout) as response:
                    code = response.status_code
                    if code in (200,429):
                        # Budget.load and validate bound prompt usage at 2048.
                        # A free completion allowance alone cannot fund another
                        # full request. Account for other local in-flight work.
                        pause=quota_pause(response.headers,(2048+cfg.tokens)*self.inflight)
                    if code != 200:
                        status = {400: "bad_request", 401: "authentication", 403: "forbidden", 404: "model",
                                  429: "rate_limit"}.get(code, "upstream" if code >= 500 else "http")
                        if code==400 and response.headers.get("content-encoding","identity").lower()=="identity":
                            # A constrained generation can fail on one turn. Inspect
                            # only the machine code. Never log or return failed output.
                            error_body=bytearray()
                            async for chunk in response.aiter_bytes():
                                if len(error_body)+len(chunk)>MAX_BYTES:
                                    break
                                error_body.extend(chunk)
                            else:
                                try:
                                    error=json.loads(error_body)["error"]["code"]
                                except (ValueError,KeyError,TypeError,RecursionError):
                                    error=None
                                if error in ("json_validate_failed","failed_generation"):
                                    status="generation_failed"
                        if code == 429:
                            # Honour both signals, even across replicas. Do
                            # not retry a caller turn or sleep in the media path.
                            header=response.headers.get("retry-after","").strip()
                            if re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}",header):
                                retry=max(1,math.ceil(float(header)))
                            else:
                                retry=delay(header) if header or not pause else pause
                            retry=min(86400,max(retry,pause))
                    elif (response.headers.get("content-type", "").split(";")[0].strip().lower() == "application/json"
                          and response.headers.get("content-encoding", "identity").lower() == "identity"):
                        buf = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(buf)+len(chunk) > MAX_BYTES:
                                raise ValueError("body too large")
                            buf.extend(chunk)
                        checked = time.perf_counter()
                        status, text, tokens, completion = validate(buf, concept, lang, cfg)
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except (httpx.TimeoutException, TimeoutError):
            status = "timeout"
        except httpx.HTTPError:
            status = "connection"
        except (KeyError, ValueError, AttributeError, TypeError, RecursionError, OverflowError):
            status = "invalid"
        except Exception:
            status = "transport"  # never propagate transport exceptions or log credentials
        finally:
            self.inflight -= 1
            now = self.clock()
            if status in ("answer", "abstain"):
                if self.until <= now:
                    self.failures = self.until = 0
            elif status != "cancelled":
                self.failures += 1
                if code in (400, 401, 403, 404) and status!="generation_failed":
                    self.until = math.inf
                elif retry or self.failures >= 3 or probe:
                    self.until = max(self.until, now + (retry or 30))
            if pause:
                self.until=max(self.until,now+pause)
            if status == "cancelled":
                self.report(Outcome(status))
        end = time.perf_counter()
        return self.report(Outcome(status, text if status == "answer" else "", tokens,
                                   round(1000*((checked or end)-started), 3),
                                   round(1000*(end-(checked or end)), 3), code, completion, pause))
