import os
import threading
import unittest
from contextlib import contextmanager
from types import SimpleNamespace

from reception import model_router as mr
from reception import providers as pv


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class Transport:
    """Records every send. `script` holds (status, content, units) tuples or exceptions, used in order."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def __call__(self, name, request, model, key, timeout):
        self.calls.append((name, key))
        step = self.script.pop(0) if self.script else (200, '{"intent":"other"}', 10)
        if isinstance(step, Exception):
            raise step
        return step


ENV = {"V2S_REMOTE_SERVICES": "cloud,spare", "V2S_MAX_REMOTE_COST_PER_CALL": "1",
       "V2S_MAX_REMOTE_COST_PER_DAY": "2", "V2S_LLM_PROVIDER": "cloud", "V2S_LLM_MODEL": "fake-1"}


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.stage, self.consent = "public", True
        self.age, self.engine = 0, "event"

    def policy(self):
        return mr.Policy(self.engine, self.stage, self.consent, self.clock.now - self.age)

    def build(self, *script, env=None, spare=False, price=1, keys=("k1",)):
        self.wire = Transport(*script)
        registry = pv.Registry(pv.FakeRemote("cloud", self.wire, price=price, keys=keys),
                               pv.FakeRemote("spare", self.wire, price=price))
        settings = mr.Settings.read(ENV if env is None else env, registry)
        self.router = mr.Router(registry, settings, fallbacks=("spare",) if spare else (), clock=self.clock)
        return self.router

    def request(self, role="classify", **extra):
        extra.setdefault("schema", "json")
        return pv.Request(role, ({"role": "user", "content": "hello"},), max_tokens=8, policy=self.policy, **extra)

    def code(self, request=None):
        with self.assertRaises(pv.Failed) as caught:
            self.router.send(request or self.request())
        return caught.exception.code


class Roles(Base):
    def test_each_role_returns_a_typed_result(self):
        self.build()
        for role in pv.ROLES[:-1]:
            result = self.router.send(self.request(role))
            self.assertEqual((result.value, result.provider, result.model_version, result.outcome),
                             ({"intent": "other"}, "cloud", "fake-1", "ok"))
            self.assertEqual(result.usage, {"units": 10, "cost_micro": 10})
            self.assertGreaterEqual(result.duration_ms, 0)
        self.assertEqual(self.router.counters["calls"], 5)
        self.assertEqual(self.router.counters["cost_micro"], 50)

    def test_warm_is_local_only(self):
        self.build()
        self.assertEqual(self.code(self.request("warm")), "unsupported")
        self.assertEqual(self.wire.calls, [])

    def test_an_unknown_role_is_refused(self):
        with self.assertRaises(ValueError):
            pv.Request("diagnose")

    def test_swapping_the_provider_changes_no_calling_code(self):
        self.build()
        first = self.router.send(self.request())
        self.build(env={**ENV, "V2S_LLM_PROVIDER": "spare"})
        second = self.router.send(self.request())
        self.assertEqual((first.provider, second.provider), ("cloud", "spare"))
        self.assertEqual(first.value, second.value)


class Denials(Base):
    def assert_denied(self, code, **build):
        self.build(**build)
        self.assertEqual(self.code(), code)
        self.assertEqual(self.wire.calls, [])
        self.assertEqual(self.router.counters["calls"], 0)
        self.assertEqual(self.router.ledger.spent(), 0)

    def test_remote_services_none(self):
        self.wire = Transport()
        registry = pv.Registry(pv.OllamaLocal(Gate(Busy())), pv.FakeRemote("cloud", self.wire))
        self.router = mr.Router(registry, mr.Settings.read({}, registry), fallbacks=("cloud",), clock=self.clock)
        self.assertEqual(self.code(), "busy")
        self.assertEqual(self.wire.calls, [])
        self.assertEqual(self.router.counters["denied.remote_disabled"], 1)

    def test_zero_budget(self):
        for key in ("V2S_MAX_REMOTE_COST_PER_CALL", "V2S_MAX_REMOTE_COST_PER_DAY"):
            self.assert_denied("no_budget", env={**ENV, key: "0"})

    def test_private_and_unknown_stages(self):
        for stage in ("identity", "digits", "codes"):
            self.stage = stage
            self.assert_denied("private_stage")
            self.assertEqual(self.router.counters["privacy_denials"], 1)
        for stage in ("something_new", "", None):
            self.stage = stage
            self.assert_denied("unknown_stage")

    def test_consent_authorisation_and_engine(self):
        self.consent = False
        self.assert_denied("no_consent")
        self.consent, self.age = True, 60
        self.assert_denied("stale_authorization")
        self.age, self.engine = 0, "shadow"
        self.assert_denied("engine_denied")

    def test_shadow_settings_deny_whatever_the_policy_says(self):
        self.assert_denied("engine_denied", env={**ENV, "V2S_ENGINE": "shadow"})

    def test_a_policy_without_an_engine_denies(self):
        self.build()
        bare = lambda: mr.Policy(stage="public", consent=True, authorized_at=self.clock.now)
        self.assertEqual(self.code(pv.Request("classify", max_tokens=8, policy=bare)), "engine_denied")
        self.assertEqual(self.wire.calls, [])

    def test_a_failing_policy_source_denies(self):
        self.build()
        self.assertEqual(self.code(pv.Request("classify", policy=lambda: 1 / 0)), "unknown_stage")
        self.assertEqual(self.wire.calls, [])

    def test_the_stage_turning_private_after_planning_stops_the_send(self):
        self.build()
        request = self.request()
        self.stage = "identity"
        self.assertEqual(self.code(request), "private_stage")
        self.assertEqual(self.wire.calls, [])

    def test_the_stage_turning_private_stops_the_next_key_and_fallback(self):
        def flip(*args):
            self.stage = "identity"
            return (429, "", 0)
        self.build(keys=("k1", "k2"), spare=True)
        self.wire = flip
        self.router.registry.get("cloud").transport = flip
        after = Transport()
        self.router.registry.get("spare").transport = after
        self.assertEqual(self.code(), "rate_limited")
        self.assertEqual(after.calls, [])
        self.assertEqual(self.router.counters["calls"], 1)

    def test_an_expired_deadline_sends_nothing(self):
        self.build()
        self.assertEqual(self.code(self.request(deadline=self.clock.now)), "deadline")
        self.assertEqual(self.wire.calls, [])


class Faults(Base):
    def test_codes_carry_no_provider_text(self):
        for step, code in ((TimeoutError("secret text"), "timeout"), ((429, "secret text", 0), "rate_limited"),
                           ((402, "secret text", 0), "quota_exhausted"), ((401, "", 0), "auth"),
                           ((500, "secret text", 0), "unavailable"), ((200, "secret text{", 3), "bad_response"),
                           (RuntimeError("secret text"), "unavailable")):
            self.build(step)
            with self.assertRaises(pv.Failed) as caught:
                self.router.send(self.request())
            self.assertEqual((caught.exception.code, str(caught.exception)), (code, code))
            self.assertIsNone(caught.exception.__cause__)
            self.assertTrue(caught.exception.__suppress_context__)

    def test_uncertain_charges_are_kept_and_refusals_are_not(self):
        for step, spent in ((TimeoutError(), None), ((200, "{", 3), 3), ((429, "", 0), 0), ((402, "", 0), 0)):
            self.build(step)
            if spent is None:
                spent = self.router.registry.get("cloud").units(self.request())
            self.code()
            self.assertEqual(self.router.ledger.spent(), spent, step)

    def test_keys_fail_over(self):
        self.build((402, "", 0), keys=("k1", "k2"))
        self.assertEqual(self.router.send(self.request()).outcome, "fallback")
        self.assertEqual(self.wire.calls, [("cloud", "k1"), ("cloud", "k2")])
        self.assertEqual(self.router.counters["fallbacks"], 1)

    def test_provider_fallback_is_bounded(self):
        self.build((500, "", 0), spare=True)
        self.assertEqual(self.router.send(self.request()).provider, "spare")
        self.build(*[(429, "", 0)] * 9, keys=("a", "b", "c", "d", "e"), spare=True)
        self.assertEqual(self.code(), "rate_limited")
        self.assertEqual(len(self.wire.calls), mr.MAX_ATTEMPTS)

    def test_breaker_opens_half_opens_and_recovers(self):
        self.build(*[TimeoutError()] * 4)
        for _ in range(3):
            self.assertEqual(self.code(), "timeout")
        self.assertEqual(self.code(), "circuit_open")
        self.assertEqual((len(self.wire.calls), self.router.state("cloud")), (3, "open"))
        self.clock.now += 16
        self.assertEqual(self.router.state("cloud"), "half_open")
        self.assertEqual(self.code(), "timeout")  # the trial fails: open again
        self.assertEqual(self.code(), "circuit_open")
        self.clock.now += 16
        self.assertEqual(self.router.send(self.request()).outcome, "ok")
        self.assertEqual(self.router.state("cloud"), "closed")

    def test_a_denied_trial_does_not_stick_the_breaker(self):
        self.build(*[TimeoutError()] * 3)
        for _ in range(3):
            self.code()
        self.clock.now += 16
        self.stage = "identity"
        self.assertEqual(self.code(), "private_stage")
        self.stage = "public"
        self.assertEqual(self.router.send(self.request()).outcome, "ok")


    def test_a_request_id_is_sent_and_billed_once(self):
        for script, build in (((), {"spare": True}), (((429, "", 0),), {"keys": ("k1", "k2")})):
            self.build(*script, **build)
            request = self.request(request_id="same")
            self.router.send(request)
            sent, spent = len(self.wire.calls), self.router.ledger.spent()
            self.assertEqual(self.code(request), "duplicate_request")
            self.assertEqual((len(self.wire.calls), self.router.ledger.spent()), (sent, spent))

    def test_a_request_id_that_never_left_may_be_sent_later(self):
        self.build()
        request = self.request(request_id="same")
        self.stage = "identity"
        self.assertEqual(self.code(request), "private_stage")
        self.stage = "public"
        self.assertEqual(self.router.send(request).outcome, "ok")

    def test_a_raising_ledger_never_sticks_the_breaker(self):
        for method in ("reserve", "settle"):
            self.build(*[TimeoutError()] * 3)
            for _ in range(3):
                self.code()
            self.clock.now += 16
            real = getattr(self.router.ledger, method)

            def broken(*args):
                raise RuntimeError("secret")
            setattr(self.router.ledger, method, broken)
            held = self.router.ledger.spent()
            self.assertEqual(self.code(), "unavailable")
            if method == "settle":  # it was sent, so the reservation stays
                self.assertGreater(self.router.ledger.spent(), held)
            setattr(self.router.ledger, method, real)
            self.clock.now += 16
            self.assertEqual(self.router.send(self.request()).outcome, "ok", method)

    def test_an_exhausted_first_key_does_not_keep_the_circuit_open(self):
        self.build(*[TimeoutError()] * 3, (429, "", 0), keys=("k1", "k2"))
        for _ in range(3):
            self.code()
        self.clock.now += 16
        self.assertEqual(self.router.send(self.request()).outcome, "fallback")
        self.assertEqual((self.wire.calls[-1], self.router.state("cloud")), (("cloud", "k2"), "closed"))

    def test_spending_past_the_reservation_blocks_further_remote_calls(self):
        self.build((200, "1", 5_000_000))
        self.router.send(self.request())
        self.assertEqual(self.router.ledger.spent(), 5_000_000)
        self.assertGreater(self.router.ledger.overrun, 0)
        self.assertGreater(self.router.counters["overrun_micro"], 0)
        self.assertEqual(self.code(self.request(call_id="another")), "no_budget")
        self.assertEqual(len(self.wire.calls), 1)

    def test_missing_units_bill_the_estimate(self):
        for units in (None, -1, "many"):
            self.build((200, "1", units))
            result = self.router.send(self.request())
            estimate = self.router.registry.get("cloud").units(self.request())
            self.assertEqual((result.usage["cost_micro"], self.router.ledger.spent()), (estimate, estimate))

    def test_the_estimate_covers_the_schema_and_needs_a_reply_limit(self):
        self.build()
        adapter = self.router.registry.get("cloud")
        schema = {"type": "string", "enum": ["a" * 100]}
        self.assertGreater(adapter.units(self.request(schema=schema)), adapter.units(self.request()) + 100)
        self.assertEqual(self.code(pv.Request("classify", policy=self.policy)), "unbounded")
        self.assertEqual(self.wire.calls, [])


class Spend(unittest.TestCase):
    def test_reserve_settle_release_are_idempotent(self):
        ledger = mr.MemoryLedger()
        self.assertEqual(ledger.reserve("a", "c", 60, 100, 100), "reserved")
        self.assertEqual(ledger.reserve("a", "c", 60, 100, 100), "duplicate")
        self.assertEqual(ledger.reserve("b", "c", 60, 100, 100), "over_budget")
        for _ in range(2):
            ledger.settle("a", 30)
        ledger.release("a")  # settled money stays spent
        self.assertEqual(ledger.spent("c"), 30)
        self.assertEqual(ledger.reserve("b", "c", 60, 100, 100), "reserved")
        ledger.release("b")
        ledger.release("b")
        self.assertEqual(ledger.spent("c"), 30)

    def test_the_default_budget_is_zero(self):
        settings = mr.Settings.read({}, pv.Registry(pv.OllamaLocal(None)))
        self.assertEqual((settings.per_call, settings.per_day, settings.remote), (0, 0, frozenset()))
        self.assertEqual(mr.MemoryLedger().reserve("a", "c", 1, settings.per_call, settings.per_day), "over_budget")

    def test_concurrent_reservations_never_overspend(self):
        ledger, got = mr.MemoryLedger(), []
        start = threading.Barrier(40)

        def one(n):
            start.wait()
            got.append(ledger.reserve(str(n), str(n % 4), 10, 50, 100))
        threads = [threading.Thread(target=one, args=(n,)) for n in range(40)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((got.count("reserved"), ledger.spent()), (10, 100))


class Startup(unittest.TestCase):
    def test_unknown_values_refuse_to_start(self):
        registry = pv.Registry(pv.OllamaLocal(None), pv.FakeRemote("cloud", None))
        for key, value in (("V2S_ENGINE", "turbo"), ("V2S_LLM_PROVIDER", "nobody"), ("V2S_LLM_MODEL", "llama9"),
                           ("V2S_REMOTE_SERVICES", "nobody"), ("V2S_REMOTE_SERVICES", "ollama"),
                           ("V2S_LLM_PROVIDER", "cloud"),  # remote provider that is not enabled
                           ("V2S_MAX_REMOTE_COST_PER_CALL", "-1"), ("V2S_MAX_REMOTE_COST_PER_DAY", "lots"),
                           ("V2S_MAX_REMOTE_COST_PER_DAY", "NaN"), ("V2S_MAX_REMOTE_COST_PER_DAY", "0.0000001")):
            with self.subTest(key=key, value=value), self.assertRaises(SystemExit):
                mr.Settings.read({key: value}, registry)

    def test_money_is_integer_micro_units(self):
        settings = mr.Settings.read({"V2S_MAX_REMOTE_COST_PER_CALL": "0.25"}, pv.Registry(pv.OllamaLocal(None)))
        self.assertEqual(settings.per_call, 250_000)


class Identity(unittest.TestCase):
    def test_any_part_of_the_identity_changes_the_digest(self):
        base = ["ollama", "qwen3.5:4b", "intent-v1", "json", "en-IN", "e1"]
        digests = {mr.cache_identity(*base)}
        for i, other in enumerate(["cloud", "qwen2.5:3b", "intent-v2", {"type": "integer"}, "hi-IN", "e2"]):
            digests.add(mr.cache_identity(*base[:i], other, *base[i + 1:]))
        self.assertEqual(len(digests), 7)
        self.assertEqual(mr.cache_identity(*base), mr.cache_identity(*base))


class Busy(Exception):
    pass


class Unavailable(Exception):
    pass


class HttpTimeout(Exception):
    pass


class Gate:
    """Stands in for model_gate, whose queue, budget and breaker stay the authority for the local model."""
    SCREEN, GUIDE = 0, 1
    Busy, Unavailable = Busy, Unavailable
    OPTIONS = {}
    fits = staticmethod(lambda messages, answer: True)

    def __init__(self, *script):
        self.script, self.calls, self.budgets, self.warmed = list(script), [], [], []
        self.httpx = SimpleNamespace(TimeoutException=HttpTimeout, get=self.tags)
        self.os = SimpleNamespace(environ={"OLLAMA_URL": "local"})
        self.installed = ["qwen3.5:4b"]

    def tags(self, url, timeout, verify=True):
        self.verified = verify
        return SimpleNamespace(raise_for_status=lambda: None,
                               json=lambda: {"models": [{"name": n} for n in self.installed]})

    def remaining(self):
        return None

    @contextmanager
    def turn_budget(self, seconds):
        self.budgets.append(seconds)
        yield

    def chat(self, body, verify=True, priority=0):
        self.calls.append((body, priority))
        step = self.script.pop(0) if self.script else (200, "1")
        if isinstance(step, Exception):
            raise step
        status, content = step
        return SimpleNamespace(status_code=status, json=lambda: {"message": {"content": content},
                               "prompt_eval_count": 4, "eval_count": 2})

    def warm(self, model):
        self.warmed.append(model)


class Local(Base):
    def local(self, *script, env=None, remote=False):
        self.gate = Gate(*script)
        self.wire = Transport()
        registry = pv.Registry(pv.OllamaLocal(self.gate, verify=lambda: "trust"), pv.FakeRemote("cloud", self.wire))
        env = env or ({**ENV, "V2S_REMOTE_SERVICES": "cloud", "V2S_LLM_PROVIDER": "ollama",
                       "V2S_LLM_MODEL": "qwen3.5:4b"} if remote else {})
        self.router = mr.Router(registry, mr.Settings.read(env, registry),
                                fallbacks=("cloud",) if remote else (), clock=self.clock)

    def test_it_sends_through_the_gate(self):
        self.local((200, '{"intent":"book"}'))
        result = self.router.send(self.request(deadline=self.clock.now + 3))
        self.assertEqual((result.value, result.model_version), ({"intent": "book"}, "qwen3.5:4b"))
        self.assertEqual(result.usage, {"units": 6, "cost_micro": 0})
        body, priority = self.gate.calls[0]
        self.assertEqual((body["format"], body["options"]["num_predict"], priority, self.gate.budgets),
                         ("json", 8, Gate.SCREEN, [3]))
        self.router.send(self.request("select_evidence"))
        self.assertEqual(self.gate.calls[1][1], Gate.GUIDE)

    def test_plain_text_and_warm(self):
        self.local((200, "Which clinic?"))
        self.assertEqual(self.router.send(self.request("clarify", schema=None)).value, "Which clinic?")
        self.router.send(self.request("warm", schema=None))
        self.assertEqual(self.gate.warmed, ["qwen3.5:4b"])

    def test_gate_refusals_keep_their_meaning_and_count_no_call(self):
        for error, code in ((Busy(), "busy"), (Unavailable(), "circuit_open")):
            self.local(error)
            self.assertEqual(self.code(), code)
            self.assertEqual(self.router.counters["calls"], 0)

    def test_the_router_adds_no_second_breaker(self):
        self.local(*[HttpTimeout()] * 5)
        for _ in range(5):
            self.assertEqual(self.code(), "timeout")
        self.assertEqual((len(self.gate.calls), self.router.state("ollama")), (5, "closed"))

    def test_a_missing_local_model_is_not_permission_for_remote(self):
        self.local((404, ""), remote=True)
        self.assertEqual(self.code(), "not_ready")
        self.assertEqual(self.wire.calls, [])
        self.gate.installed = []
        self.assertEqual(self.router.check_ready(), ["ollama"])  # reported, not fatal
        self.gate.installed = ["qwen3.5:4b"]
        self.assertEqual(self.router.check_ready(), [])
        self.assertEqual(self.gate.verified, "trust")

    def test_a_busy_local_model_may_use_an_allowed_fallback(self):
        self.local(Busy(), remote=True)
        self.assertEqual(self.router.send(self.request()).provider, "cloud")
        self.assertEqual(self.router.counters["fallbacks"], 1)

    def test_identity_follows_the_provider(self):
        self.local(remote=True)
        self.assertNotEqual(self.router.identity(self.request()), self.router.identity(self.request(), "cloud"))


if __name__ == "__main__":
    unittest.main()
