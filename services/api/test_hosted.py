"""Offline only. No transport, credential or quota shared with a running lab."""
import json
import httpx
import tempfile
import unittest
from unittest.mock import patch

import hosted as h
from reception.model_router import Policy

TRANSPORT = h._post
GOOD = Policy(engine="event", stage="public", synthetic=True, consent=True)
SCHEMA = {"type": "object", "properties": {"topic": {"type": "string", "enum": ["parking"]}},
          "required": ["topic"], "additionalProperties": False}
OK = {"choices": [{"finish_reason": "stop", "message": {"content": '{"topic":"parking"}'}}],
      "usage": {"total_tokens": 120}}


class Hosted(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = dict(VOCURA_ENV="development", V2S_HOSTED="1", V2S_HOSTED_SYNTHETIC="1",
                        GROQ_API_KEY="fake", V2S_HOSTED_MODELS="openai/gpt-oss-120b,openai/gpt-oss-20b",
                        V2S_HOSTED_LIMITS="10,100,8000,200000")
        self.enterContext(patch.object(h, "_env", return_value=self.env))
        self.enterContext(patch.object(h, "DB", tmp.name + "/quota.db"))
        self.send = self.enterContext(patch.object(h, "_post", return_value=(200, {}, OK)))

    def ask(self, role="interpret", policy=lambda: GOOD, text="Parking?", schema=SCHEMA):
        return h.ask(role, "Guide", text, schema, call_id="invented", policy=policy)

    def refused(self, code, **kw):
        with self.assertRaises(h.Unavailable) as error:
            self.ask(**kw)
        self.assertEqual(error.exception.code, code)

    def test_settings(self):
        self.assertTrue(h.ready())
        for key in list(self.env):
            value = self.env.pop(key)
            self.assertFalse(h.ready(), key)
            self.env[key] = value
        self.env["V2S_HOSTED_LIMITS"] = "10,100"
        self.assertFalse(h.ready())
        self.send.assert_not_called()

    def test_development_only(self):
        self.env["VOCURA_ENV"] = "production"
        self.assertFalse(h.ready())
        self.refused("denied")
        self.send.assert_not_called()

    def test_transport_with_fake_http(self):
        seen = []
        def reply(request):
            seen.append((str(request.url), json.loads(request.content)["model"]))
            return httpx.Response(200, json=OK)
        real_client = httpx.AsyncClient
        def factory(**kw):
            self.assertEqual(kw.pop("proxy"), "http://groq-relay:8080")
            self.assertFalse(kw["trust_env"] or kw["follow_redirects"])
            return real_client(transport=httpx.MockTransport(reply), **kw)
        with patch.object(httpx, "AsyncClient", factory):
            status, _, data = TRANSPORT({"model":"mock"}, "dummy", h.time.monotonic()+1)
            self.assertEqual((status, data), (200, OK))
        self.assertEqual(seen, [(h.URL, "mock")])

    def test_policy(self):
        for role in ("plan", "classify", "book"):
            self.refused("denied", role=role)
        for field in ("engine", "stage", "consent", "synthetic"):
            from dataclasses import replace
            self.refused("denied", policy=lambda: replace(GOOD, **{field: False}))
        policies = iter([GOOD, Policy()])
        self.refused("denied", policy=lambda: next(policies))
        self.send.assert_not_called()

    def test_success(self):
        for role in h.ROLES:
            self.assertEqual(self.ask(role), {"topic": "parking"})
        self.assertNotIn("parking", json.dumps(h.snapshot()))
        self.assertNotIn("invented", json.dumps(h.snapshot()))
        self.assertTrue(self.send.call_args.args[0]["response_format"]["json_schema"]["strict"])

    def test_shared_quota_and_ready_do_not_spend(self):
        self.env["V2S_HOSTED_LIMITS"] = "1,1,8000,200000"
        self.assertTrue(h.ready())
        self.assertTrue(h.ready())
        self.ask()
        self.assertFalse(h.ready())
        self.refused("quota")
        self.send.assert_called_once()

    def test_retry_after_and_independent_model(self):
        self.env["V2S_HOSTED_LIMITS"] = "10,100,8000,200000;10,100,8000,200000"
        self.send.side_effect = [(429, {"Retry-After":"45"}, {}), (200, {}, OK), (200, {}, OK)]
        self.ask()
        self.ask()
        self.assertEqual([c.args[0]["model"] for c in self.send.call_args_list],
                         [h.MODELS[0], h.MODELS[1], h.MODELS[1]])

    def test_shared_retry_after(self):
        self.send.return_value = 429, {"Retry-After": "30"}, {}
        self.refused("quota")
        self.refused("quota")
        self.assertFalse(h.ready())
        self.send.assert_called_once()

    def test_broken(self):
        for content in ('{', '{"topic":"hallucination"}', '{"topic":"book","topic":"parking"}'):
            self.send.return_value = 200, {}, {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
            self.refused("invalid")
        self.send.return_value = 200, {}, {"choices":[{"finish_reason":"length"}]}
        self.refused("incomplete")

    def test_offline(self):
        self.send.side_effect = httpx.ConnectError("private cause")
        self.refused("network")
        self.assertNotIn("private", str(h.snapshot()))
        self.send.assert_called_once()

    def test_takeover_during_request(self):
        policies = iter([GOOD, GOOD, Policy(stage="staff")])
        self.refused("denied", policy=lambda: next(policies))
        self.send.assert_called_once()

    def test_slow_response_respects_shorter_turn_budget(self):
        import time
        def slow(*args):
            time.sleep(.35)
            return 200, {}, OK
        self.send.side_effect = slow
        with patch.object(h.model_gate, "remaining", return_value=.08):
            start = time.monotonic()
            self.refused("timeout")
            self.assertLess(time.monotonic() - start, .22)
        self.send.assert_called_once()

    def test_expired_and_capped(self):
        with patch.object(h.model_gate, "remaining", return_value=-1):
            self.refused("timeout")
        self.send.assert_not_called()
        start = h.time.monotonic()
        self.ask()
        self.assertLessEqual(self.send.call_args.args[2], start+2.51)

    def test_contact_rejected(self):
        for text in ("9000012345", "12/10/1992", "OTP 123456", "demo@example.invalid"):
            self.refused("denied", text=text)
        self.send.assert_not_called()

    def test_schema(self):
        rule = {"type": "object", "properties": {"changes": {"type": "array", "maxItems": 1,
                "items": SCHEMA}}, "required": ["changes"], "additionalProperties": False}
        self.assertTrue(h._fits({"changes": [{"topic": "parking"}]}, rule))
        for item in ({"topic": "book"}, {}, {"topic": "parking", "extra": True}):
            self.assertFalse(h._fits({"changes": [item]}, rule))
        self.assertFalse(h._fits({"changes": [{"topic":"parking"}]*2}, rule))
