"""Exercise the plan adapter with an in-process fake. No network or real model."""
import contextvars
import json
import math
import statistics
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx

import main
import model_memory
import models
from groq_adapter import PLAN_SECONDS, Trial, Candidate
from model_quota import Limits, Quota
from reception import model_router as mr, planner, providers as pv


def compare_plans(trial, target):
    """Use one isolated trial per candidate. Measure planning only. No caller data or model text in reports."""
    cases = (
        ("en-IN", "Actually Monday, and is parking free?", True, planner.Plan("none", ("parking",))),
        ("hi-IN", "शुक्रवार नहीं, सोमवार को आ सकती हूँ।", False, planner.Plan("other_day")),
        ("hi-IN", "Monday instead, aur parking free hai?", True, planner.Plan("none", ("parking",))),
    )
    context = {"relation":"mother", "preferences":{"day":{"value":"Friday"}, "after_local":{"value":"17:00"}}}
    route = trial.local if target == "local" else trial
    hosted = trial.hosted if route is trial else None
    if route is trial.local:
        target = route.settings.llm_model
    elif not hosted or len(hosted.chain) != 1 or hosted.settings.llm_model != target:
        raise ValueError("Use one candidate per comparison")
    before = hosted.counters.copy() if hosted else Counter()
    correct = fallbacks = 0
    elapsed, failures = [], Counter()
    for index, (language, words, asking, expected) in enumerate(cases):
        policy = mr.Policy("event", "public", True, trial.clock(), synthetic=True)
        messages = ({"role":"system", "content":planner.prompt("offer", asking)},
                    {"role":"user", "content":planner.message("offer", context, words)})
        request = pv.Request("plan", messages, planner.schema("offer", asking), planner.TOKENS,
                             call_id=f"practice-{index}", policy=lambda p=policy: p, language=language)
        start = trial.clock()
        try:
            result = route.send(replace(request, deadline=start + PLAN_SECONDS))
            if trial.clock() >= start + PLAN_SECONDS:
                raise pv.Failed("deadline")
            if result.model_version != target or result.outcome == "fallback":
                fallbacks += 1
            elif planner.read(result.value, "offer", asking) == expected:
                correct += 1
        except pv.Failed as exc:
            failures[exc.code] += 1
        except ValueError:
            failures["bad_response"] += 1
        elapsed.append(round((trial.clock()-start)*1000))
    delta = hosted.counters-before if hosted else Counter()
    reasons = {k.removeprefix("local_after."): v for k, v in delta.items() if k.startswith("local_after.")}
    return {"model":target, "cases":len(cases), "correct":correct, "fallbacks":fallbacks,
            "requests":delta["calls"], "reasons":reasons, "errors":dict(failures),
            "median_ms":statistics.median(elapsed), "p95_ms":sorted(elapsed)[math.ceil(.95*len(elapsed))-1]}


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.
        self.clock = lambda: self.now
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.quota = Quota(Path(tmp.name) / "usage", clock=self.clock)
        # Synthetic ceilings for the fake transport, never an account allowance.
        self.limits = Limits(rpm=10, rpd=100, tpm=8000, tpd=200000)
        self.candidates = [Candidate(name, self.limits, price=1) for name in
                           ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")]
        self.auth = mr.Policy("event", "public", True, self.now, synthetic=True)
        self.local = Mock()
        self.local.info = pv.Info("ollama", frozenset(pv.ROLES), ("local",), False, gated=True)
        self.local.units.return_value = 0
        self.local.send.return_value = ('{"about":[]}', 0)
        self.local.keys = ()
        self.schema = {"type":"object", "properties":{"about":{"type":"array", "maxItems":3,
                       "items":{"type":"string", "enum":["parking","hours"]}}},
                       "required":["about"], "additionalProperties":False}
        self.msg = ({"role":"system","content":"Choose topics."},
                    {"role":"user","content":"ASKED: day\nCALL: new\nCALLER: Monday instead, and is parking free?"})
        self.post = Mock(return_value=self.reply())
        self.configure()

    def configure(self, **opts):
        options = dict(enabled=True, clock=self.clock, per_call=100000, per_day=200000)
        options.update(opts)
        self.router = Trial(self.local, "local", self.candidates, self.quota, self.post, "fixture", **options)

    def reply(self, value=None):
        return httpx.Response(200, json={"choices":[{"finish_reason":"stop","message":{
            "content":json.dumps({"about":["parking"]} if value is None else value)}}],
            "usage":{"total_tokens":120}})

    def ask(self, **kw):
        request = pv.Request("plan", self.msg, self.schema, 60, call_id="fiction",
                             policy=lambda: self.auth)
        return self.router.send(replace(request, **kw))

    def test_default_off_and_denials_stay_local(self):
        self.configure(enabled=False)
        self.assertEqual(self.ask().provider, "ollama")
        self.configure()
        for changes in ({"role":"classify"}, {"role":"compose"}, {"policy":None}, {"call_id":""},
                        {"messages":self.msg[:1]+({"role":"user","content":"CALLER: yes"},)}):
            self.assertEqual(self.ask(**changes).provider, "ollama")
        for changes in (dict(stage="identity"),dict(engine="legacy"),dict(consent=False),
                        dict(synthetic=False),dict(authorized_at=1)):
            self.assertEqual(self.ask(policy=lambda: replace(self.auth, **changes)).provider, "ollama")
        self.configure(per_day=0)
        self.assertEqual(self.ask().provider, "ollama")
        self.post.assert_not_called()

    def test_structured_request_and_result(self):
        result = self.ask()
        self.assertEqual(result.value, {"about":["parking"]})
        self.assertEqual(result.model_version, self.candidates[0].model)
        body = self.post.call_args.kwargs["json"]
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        self.assertEqual(body["max_completion_tokens"], 256)
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertNotIn("fiction", str(body))
        self.assertEqual(result.usage["units"], 120)
        self.local.send.assert_not_called()

    def test_hosted_cap_matches_reservation_and_leaves_local_budget_unchanged(self):
        self.assertEqual(planner.TOKENS, 30)
        self.post.return_value = httpx.Response(200, json={"choices":[
            {"finish_reason":"length", "message":{"content":'{"about":[]}'}}]})
        with patch.object(self.quota, "reserve", wraps=self.quota.reserve) as reserve:
            result = self.ask(max_tokens=planner.TOKENS)
        body = self.post.call_args.kwargs["json"]
        framing = len(json.dumps([self.msg, self.schema], ensure_ascii=False).encode()) + 128
        self.assertEqual(reserve.call_args.args[2], framing + body["max_completion_tokens"])
        self.assertEqual(body["max_completion_tokens"], 256)
        self.assertEqual(result.provider, "ollama")
        self.assertEqual(self.local.send.call_args.args[0].max_tokens, 30)

    def test_preview_never_leads_chain_or_runs_alone_by_default(self):
        first, second, preview = self.candidates
        self.candidates = [preview, second, first]
        self.configure()
        self.assertEqual(self.ask().model_version, second.model)
        self.assertEqual(self.router.hosted.chain[-1], "groq/"+preview.model)
        self.candidates = [preview]
        self.configure()
        self.assertEqual(self.ask().provider, "ollama")
        self.post.assert_called_once()

    def test_full_hosted_timeout_drops_late_local_answer(self):
        def timeout(*args, **kwargs):
            self.assertAlmostEqual(kwargs["timeout"], 2.7)
            self.now += kwargs["timeout"]
            raise httpx.ReadTimeout("synthetic timeout")
        def slow_local(request, model, key, timeout):
            self.assertAlmostEqual(timeout, 1.8)
            self.now += 2.5  # simulated slow local response, even if transport ignored its deadline
            return '{"about":["parking"]}', 0
        self.post.side_effect = timeout
        self.local.send.side_effect = slow_local
        with self.assertRaisesRegex(pv.Failed, "deadline"):
            self.ask(max_tokens=planner.TOKENS)
        self.post.assert_called_once()
        self.local.send.assert_called_once()

    def test_shared_pool_429_no_rotation(self):
        self.post.side_effect = [httpx.Response(429, headers={"retry-after":"9"}), self.reply()]
        self.assertEqual(self.ask().provider, "ollama")
        self.assertEqual(self.ask().provider, "ollama")
        self.assertEqual(self.post.call_count, 1)
        self.now += 10
        self.auth = replace(self.auth, authorized_at=self.now)
        self.assertEqual(self.ask().model_version, self.candidates[0].model)

    def test_distinct_pools_only_one_alternate(self):
        self.candidates = [replace(c, pool=c.model) for c in self.candidates]
        self.configure()
        self.post.side_effect = [httpx.Response(429),httpx.Response(429),self.reply()]
        self.assertEqual(self.ask().provider, "ollama")
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.ask().model_version, self.candidates[2].model)

    def test_exhausted_daily_limit_skips_primary(self):
        self.candidates[0] = replace(self.candidates[0], pool="primary", limits=Limits(1,1,8000,8000))
        self.configure()
        self.assertEqual(self.ask().model_version, self.candidates[0].model)
        self.assertEqual(self.ask().model_version, self.candidates[1].model)

    def test_invalid_output_or_timeout_uses_local(self):
        for response in (self.reply({"about":["invented"]}), self.reply({"booking":True}),
                         self.reply({"about":["hours"]*4}), httpx.ReadTimeout("fixture")):
            self.configure()
            self.post.side_effect = [response]
            self.assertEqual(self.ask().provider, "ollama")
        self.assertEqual(self.post.call_count, 4)

    def test_deadline_covers_all_attempts_and_discards_late_result(self):
        def slow(*args, **kw):
            self.assertLessEqual(kw["timeout"], 1)
            self.now += 1.1
            return self.reply()
        self.post.side_effect = slow
        with self.assertRaisesRegex(pv.Failed,"deadline"):
            self.ask(deadline=self.now+1)
        self.local.send.assert_not_called()

    def test_recheck_before_alternate(self):
        self.candidates[0] = replace(self.candidates[0], pool="one")
        self.configure()
        def expired(*args, **kw):
            self.auth = replace(self.auth, stage="digits")
            return httpx.Response(429)
        self.post.side_effect = expired
        with self.assertRaisesRegex(pv.Failed, "stale_turn"):
            self.ask()
        self.assertEqual(self.post.call_count, 1)

    def test_models_ask_needs_explicit_synthetic_context(self):
        with patch.object(models, "dialogue", return_value=self.router.local):
            def ask():
                return models.ask("plan","Choose topics.",self.msg[1]["content"],self.schema,60)
            self.assertEqual(ask(), {"about":[]})
            with models.plan_trial(self.router, "fiction", lambda: self.auth):
                self.assertEqual(ask(), {"about":["parking"]})
                with patch.object(models.router, "send") as screen:
                    screen.return_value.value = {"intent":"book"}
                    self.assertEqual(models.ask("classify","Screen","book","json",96), {"intent":"book"})
                    screen.assert_called_once()
            self.assertEqual(ask(), {"about":[]})
        self.assertEqual(self.post.call_count, 1)

    @unittest.skipUnless(hasattr(main, "EVENT_DESK"), "The event engine is not connected to main.py in this version")
    def test_event_plan_deferred_once_never_reads_or_writes_durable_memory(self):
        db, ready = Mock(), {}
        turn = SimpleNamespace(text="Actually Monday, and is parking free?")
        def plan():
            return main.EVENT_DESK.plan(db, turn, "offer", True, {"relation":"mother"})
        token = model_memory.ready.set(ready)
        self.addCleanup(model_memory.ready.reset, token)
        with models.plan_trial(self.router, "fiction", lambda: self.auth):
            with self.assertRaises(model_memory.NeedModel) as raised:
                plan()
            need = raised.exception
            ready[need.purpose, need.digest] = need.fetch()
            self.assertEqual(plan(), planner.Plan("none", ("parking",)))
        self.assertEqual(db.mock_calls, [])
        self.post.assert_called_once()

    def test_simulated_network_wait_counts_towards_fallback_latency(self):
        def offline(*args, **kwargs):
            self.now += .35
            raise httpx.ConnectError("simulated")
        def local(request, model, key, timeout):
            self.assertAlmostEqual(timeout, 4.15)
            self.now += .45
            return '{"about":[]}', 0
        self.post.side_effect = offline
        self.local.send.side_effect = local
        result = self.ask()
        self.assertEqual((result.outcome, result.duration_ms), ("fallback", 800))
        self.post.assert_called_once()

    def test_revoked_during_success_cannot_deliver_a_stale_plan(self):
        def takeover(*args, **kwargs):
            self.auth = None
            return self.reply()
        self.post.side_effect = takeover
        with self.assertRaisesRegex(pv.Failed, "stale_turn"):
            self.ask()
        self.local.send.assert_not_called()

    def test_429_can_use_one_approved_independent_alternate(self):
        self.candidates[0] = replace(self.candidates[0], pool="primary")
        self.configure()
        self.post.side_effect = [httpx.Response(429), self.reply()]
        answer = self.ask()
        self.assertEqual((answer.model_version, answer.outcome), (self.candidates[1].model, "fallback"))
        self.assertEqual(self.post.call_count, 2)
        self.local.send.assert_not_called()

    def test_unaffordable_or_unauthorized_cannot_rotate(self):
        self.configure(per_call=1)
        self.assertEqual(self.ask().provider, "ollama")
        self.post.assert_not_called()
        for status in (401, 402, 403):
            self.configure()
            self.post.return_value = httpx.Response(status)
            self.assertEqual(self.ask().provider, "ollama")
        self.assertEqual(self.post.call_count, 3)

    def test_abandoned_context_and_unstructured_input_do_not_send(self):
        with models.plan_trial(self.router, "fiction", lambda: self.auth):
            copied = contextvars.copy_context()
        copied.run(models.ask, "plan", "Choose topics.", self.msg[1]["content"], self.schema, 60)
        self.ask(messages=({"role":"user","content":"Actually change it instead"},))
        self.ask(schema={"type":"string"})
        self.post.assert_not_called()

    def test_comparison_uses_matched_prompts_and_never_credits_fallback_to_candidate(self):
        def fake(*args, **kw):
            body = kw["json"]
            self.now += .12
            if body["model"] == self.candidates[1].model:
                raise httpx.ReadTimeout("simulation")
            if "meaning" in body["response_format"]["json_schema"]["schema"]["properties"]:
                return self.reply({"meaning":"other_day"})
            return self.reply()
        self.post.side_effect = fake
        reports = []
        for c in self.candidates:
            self.now += 61  # isolate each model's minute, retaining the shared daily budget
            trial = Trial(self.local, "local", [c], self.quota, self.post, "fixture",
                          enabled=True, per_call=100000, per_day=200000, clock=self.clock,
                          preview_comparison=True)
            reports.append(compare_plans(trial, c.model))
        self.assertEqual([r["correct"] for r in reports], [3, 0, 3])
        self.assertEqual([r["fallbacks"] for r in reports], [0, 3, 0])
        self.assertEqual([r["requests"] for r in reports], [3, 3, 3])
        self.assertEqual(reports[1]["reasons"], {"timeout":3})
        self.assertEqual((reports[0]["median_ms"], reports[0]["p95_ms"]), (120, 120))
        messages = [c.kwargs["json"]["messages"] for c in self.post.call_args_list]
        self.assertEqual([c.kwargs["json"]["reasoning_effort"] for c in self.post.call_args_list],
                         ["low"]*6 + ["none"]*3)
        self.assertEqual(messages[:3], messages[3:6])
        self.assertEqual(messages[:3], messages[6:])
        self.assertIn("after=17:00", messages[0][1]["content"])
        self.local.info = replace(self.local.info, models=("qwen3.5:4b",))
        self.local.send.side_effect = [('{"about":["parking"]}', 0), ('{"meaning":"other_day"}', 0),
                                       ('{"about":["parking"]}', 0)]
        baseline = Trial(self.local, "qwen3.5:4b", [], self.quota, None, None, clock=self.clock)
        local_report = compare_plans(baseline, "local")
        self.assertEqual((local_report["requests"], local_report["correct"]), (0, 3))
        self.assertEqual(local_report["model"], "qwen3.5:4b")
