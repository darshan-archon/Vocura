"""Chooses a provider for a model role: settings, the policy gate, spend, health and bounded fallback.

No answers are cached here. model_memory keeps that job; `identity` gives the key material.
"""
import contextlib
import hashlib
import json
import os
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from reception import providers

ENGINES = ("legacy", "shadow", "event")
PRIVATE_STAGES = frozenset({"identity", "digits", "codes"})
AUTH_SECONDS = 5  # a server authorisation older than this is not fresh enough to send on
MAX_ATTEMPTS = 3  # sends for one request, over all keys and providers
MIN_SECONDS = 0.3
BREAKER_FAILURES, BREAKER_SECONDS = 3, 15
PRIVACY = frozenset({"private_stage", "unknown_stage", "no_consent", "stale_authorization"})
NOT_CHARGED = frozenset({"rate_limited", "quota_exhausted", "auth"})
NEXT_KEY = NOT_CHARGED


@dataclass(frozen=True)
class Policy:
    """Current facts about the call. The defaults deny."""
    engine: str = None
    stage: str = None
    consent: bool = False
    authorized_at: float = None  # router clock
    synthetic: bool = False  # set only by the trusted demo fixture, never from caller text


def micro(env, name):
    try:
        value = Decimal(env.get(name) or "0") * 1_000_000
        if value.is_finite() and value >= 0 and value == int(value):
            return int(value)
    except InvalidOperation:
        pass
    raise SystemExit(f"{name} must be a non-negative amount with at most six decimals.")


@dataclass(frozen=True)
class Settings:
    engine: str
    llm_provider: str
    llm_model: str
    remote: frozenset
    per_call: int
    per_day: int

    @classmethod
    def read(cls, env=os.environ, registry=None):
        engine = env.get("V2S_ENGINE") or "legacy"
        if engine not in ENGINES:
            raise SystemExit("V2S_ENGINE must be legacy, shadow or event.")
        names = (env.get("V2S_REMOTE_SERVICES") or "none").split(",")
        remote = frozenset() if names == ["none"] else frozenset(name.strip() for name in names)
        for name in remote:
            if not registry.get(name) or not registry.get(name).info.remote:
                raise SystemExit("V2S_REMOTE_SERVICES must be none or a list of registered remote providers.")
        chosen = env.get("V2S_LLM_PROVIDER") or "ollama"
        adapter = registry.get(chosen)
        if not adapter:
            raise SystemExit("V2S_LLM_PROVIDER is not a registered provider.")
        if adapter.info.remote and chosen not in remote:
            raise SystemExit("V2S_LLM_PROVIDER is remote but V2S_REMOTE_SERVICES does not enable it.")
        model = env.get("V2S_LLM_MODEL") or adapter.info.models[0]
        if model not in adapter.info.models:
            raise SystemExit("V2S_LLM_MODEL is not a model of V2S_LLM_PROVIDER.")
        return cls(engine, chosen, model, remote, micro(env, "V2S_MAX_REMOTE_COST_PER_CALL"),
                   micro(env, "V2S_MAX_REMOTE_COST_PER_DAY"))


def cache_identity(provider, model_version, prompt_version, schema, language, evidence_version):
    material = [provider, model_version, prompt_version, schema, language, evidence_version]
    return hashlib.sha256(json.dumps(material, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class MemoryLedger:
    """The ledger interface: estimate, reserve, settle, release. Amounts are integer micro-units.

    One process only; docs/v2s/M4-WIRING.md has the table that replaces it."""

    def __init__(self, today=date.today):
        self.today, self.lock = today, threading.Lock()
        self.rows = {}  # request id -> [call id, day, amount, settled]
        self.overrun = 0  # billed above what was reserved; any at all stops further remote calls

    def estimate(self, info, units):
        return info.price * units

    def _total(self, column, value):
        return sum(row[2] for row in self.rows.values() if row[column] == value)

    def reserve(self, request_id, call_id, amount, call_limit, day_limit):
        """reserved, duplicate (already held or settled: do not send again) or over_budget."""
        with self.lock:
            if request_id in self.rows:
                return "duplicate"
            day = self.today()
            if self.overrun or self._total(0, call_id) + amount > call_limit \
                    or self._total(1, day) + amount > day_limit:
                return "over_budget"
            self.rows[request_id] = [call_id, day, amount, False]
            return "reserved"

    def settle(self, request_id, amount):
        """Record the actual charge and return how far it went past the reservation."""
        with self.lock:
            row = self.rows.get(request_id)
            if not row or row[3]:
                return 0
            excess = max(0, amount - row[2])
            self.overrun += excess
            row[2], row[3] = amount, True
            return excess

    def release(self, request_id):
        with self.lock:
            if request_id in self.rows and not self.rows[request_id][3]:
                del self.rows[request_id]

    def spent(self, call_id=None):
        with self.lock:
            return sum(row[2] for row in self.rows.values() if call_id in (None, row[0]))


class Health:
    """Failures in a row open the circuit; after the cool-down one trial request decides."""

    def __init__(self, clock):
        self.clock, self.lock = clock, threading.Lock()
        self.failures, self.opened_at, self.trial = 0, None, False

    def state(self):
        if self.opened_at is None:
            return "closed"
        return "half_open" if self.trial or self.clock() - self.opened_at >= BREAKER_SECONDS else "open"

    def allow(self):
        with self.lock:
            if self.opened_at is None:
                return True
            if self.trial or self.clock() - self.opened_at < BREAKER_SECONDS:
                return False
            self.trial = True
            return True

    def succeeded(self):
        with self.lock:
            self.failures, self.opened_at, self.trial = 0, None, False

    def failed(self):
        with self.lock:
            self.failures += 1
            if self.trial or self.failures >= BREAKER_FAILURES:
                self.opened_at, self.trial = self.clock(), False

    def cancel(self):
        with self.lock:
            self.trial = False


class Router:
    def __init__(self, registry, settings, *, fallbacks=(), ledger=None, clock=time.monotonic):
        unknown = [name for name in fallbacks if not registry.get(name)]
        if unknown:
            raise SystemExit("A fallback provider is not registered.")
        self.registry, self.settings, self.clock = registry, settings, clock
        self.ledger = ledger or MemoryLedger()
        self.chain = list(dict.fromkeys((settings.llm_provider, *fallbacks)))
        self.health = {name: Health(clock) for name in registry.adapters}
        self.counters, self._lock = Counter(), threading.Lock()

    def count(self, name, by=1):
        with self._lock:
            self.counters[name] += by

    def state(self, name):
        return self.health[name].state()

    def model(self, name):
        if name == self.settings.llm_provider:
            return self.settings.llm_model
        return self.registry.get(name).info.models[0]

    def identity(self, request, provider=None):
        name = provider or self.settings.llm_provider
        return cache_identity(name, self.model(name), request.prompt_version, request.schema, request.language,
                              request.evidence_version)

    def check_ready(self):
        """The local providers in the chain whose model is missing. A remote one is no substitute."""
        return [name for name in self.chain if not self.registry.get(name).info.remote
                and not self.registry.get(name).ready(self.model(name))]

    def denial(self, info, request):
        """Why this request may not leave the machine now, or None."""
        if not info.remote:
            return None
        if info.name not in self.settings.remote:
            return "remote_disabled"
        if self.settings.engine == "shadow":
            return "engine_denied"
        try:
            policy = request.policy()
            if policy.stage in PRIVATE_STAGES:
                return "private_stage"
            if policy.stage != "public":
                return "unknown_stage"
            if policy.engine not in ("legacy", "event"):
                return "engine_denied"
            if policy.consent is not True:
                return "no_consent"
            if policy.authorized_at is None or not 0 <= self.clock() - policy.authorized_at <= AUTH_SECONDS:
                return "stale_authorization"
            if not (self.settings.per_call and self.settings.per_day):
                return "no_budget"
        except Exception:
            return "unknown_stage"
        return None

    def send(self, request, *, max_attempts=MAX_ATTEMPTS, retry_codes=None):
        """Optionally narrow the retry policy for a group of equivalent providers."""
        limit = min(MAX_ATTEMPTS, max_attempts)
        began, attempts, failure, denied = self.clock(), 0, None, None
        claim = {"held": False, "sent": False}  # the bare request id, taken before the first remote send
        try:
            for name in self.chain:
                adapter = self.registry.get(name)
                info = adapter.info
                if request.role not in info.roles or request.language not in info.languages:
                    continue
                if info.remote and failure == "not_ready":
                    continue
                keys = adapter.keys if info.needs_key else (None,)
                for index, key in enumerate(keys):
                    if attempts >= limit:
                        break
                    spare = index + 1 < len(keys) and attempts + 1 < limit
                    try:
                        value, units, cost = self._attempt(adapter, request, index, key, claim, spare)
                    except providers.Failed as error:
                        if error.code == "duplicate_request":
                            raise
                        if retry_codes is not None and error.code not in retry_codes:
                            raise
                        if error.sent:
                            attempts += 1
                        if error.sent or error.code in ("busy", "circuit_open"):
                            failure = failure if failure == "not_ready" else error.code
                        else:
                            denied = error.code
                        if error.code not in NEXT_KEY:
                            break
                        continue
                    outcome = "ok" if failure is None else "fallback"
                    if failure is not None:
                        self.count("fallbacks")
                    return providers.Result(value, name, self.model(name), {"units": units, "cost_micro": cost},
                                            round((self.clock() - began) * 1000), outcome)
            raise providers.Failed(failure or denied or "unsupported") from None
        finally:
            if claim["held"] and not claim["sent"]:
                with contextlib.suppress(Exception):
                    self.ledger.release(request.request_id)

    def _reserve(self, request_id, request, amount):
        state = self.ledger.reserve(request_id, request.call_id, amount, self.settings.per_call, self.settings.per_day)
        if state != "reserved":
            raise providers.Failed("duplicate_request" if state == "duplicate" else "no_budget")

    def _settle(self, held, cost):
        excess = self.ledger.settle(held, cost)
        self.count("cost_micro", cost)
        if excess:
            self.count("overrun_micro", excess)

    def _attempt(self, adapter, request, index, key, claim, spare_key):
        info, health, held, sent = adapter.info, self.health[adapter.info.name], None, False
        timeout = None if request.deadline is None else request.deadline - self.clock()
        if timeout is not None and timeout < MIN_SECONDS:
            raise providers.Failed("deadline")
        if not info.gated and not health.allow():
            raise providers.Failed("circuit_open")
        try:
            try:
                estimate = adapter.units(request)
                amount = self.ledger.estimate(info, estimate)
                # Reserve first, then read the policy last: nothing that can block sits between it and the send.
                if info.remote and self.denial(info, request) is None:
                    if info.price and request.max_tokens <= 0:
                        raise providers.Failed("unbounded")  # no upper bound to reserve
                    if not claim["held"]:
                        self._reserve(request.request_id, request, 0)
                        claim["held"] = True
                    attempt_id = f"{request.request_id}:{info.name}:{index}"
                    self._reserve(attempt_id, request, amount)
                    held = attempt_id
                reason = self.denial(info, request)
                if reason:
                    raise providers.Failed(reason)
                sent = True
                content, units = adapter.send(request, self.model(info.name), key, timeout)
                claim["sent"] = claim["sent"] or info.remote
                if type(units) is not int or units < 0:
                    units = None  # the provider did not say: bill the estimate
                try:
                    value = content if request.role == "warm" else providers.parse(request, content)
                except providers.Failed as error:
                    error.units = units
                    raise
            except providers.Failed as error:
                sent = error.sent
                if error.sent:
                    claim["sent"] = claim["sent"] or info.remote
                    self.count("calls")
                    if spare_key and error.code in NEXT_KEY:
                        health.cancel()  # one key's limit says nothing about the provider
                    elif not info.gated:
                        health.failed()
                    if held:
                        if error.code in NOT_CHARGED:
                            self.ledger.release(held)
                        else:  # it may have been billed
                            self._settle(held, amount if error.units is None else info.price * error.units)
                else:
                    health.cancel()
                    if held:
                        self.ledger.release(held)
                    if error.code in PRIVACY:
                        self.count("privacy_denials")
                    if info.remote and error.code != "circuit_open":
                        self.count("denied." + error.code)
                raise
            self.count("calls")
            health.succeeded()
            cost = amount if units is None else info.price * units
            if held:
                self._settle(held, cost)
            return value, estimate if units is None else units, cost
        except providers.Failed:
            raise
        except Exception:
            # The ledger or an adapter broke. What was sent stays reserved.
            health.cancel()
            if sent:
                claim["sent"] = claim["sent"] or info.remote
            elif held:
                with contextlib.suppress(Exception):
                    self.ledger.release(held)
            raise providers.Failed("unavailable", sent=sent) from None
