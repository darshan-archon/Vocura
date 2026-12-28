"""Disposable PostgreSQL schemas only. No live provider."""
import asyncio
import json
import os
from unittest.mock import patch
from uuid import uuid4

import psycopg
import httpx

from provider_budget import Budget
from restricted_groq import Config, Outcome
from test_hospital_link import ConnectedCase
import test_restricted_groq as suites


class BudgetTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("TRUNCATE groq_control, groq_attempts")
        self.b = Budget(50, 10, 8, 6, 2)

    def reserve(self, b=None):
        return asyncio.run((b or self.b).reserve("fixture"))

    def done(self, ticket, status, http=0):
        self.assertTrue(asyncio.run(self.b.finish(ticket, Outcome(status, http=http))))

    def test_missing_limit_and_mismatch(self):
        self.assertIsNone(Budget.load(Config("test"), {}))
        self.reserve()
        self.assertEqual(self.reserve(Budget(100,10,8,6,2))[1],"policy_mismatch")

    def test_concurrent_crash_expiry_and_spend_cap(self):
        async def run():
            return await asyncio.gather(*(self.b.reserve("fixture") for _ in range(6)))
        results = asyncio.run(run())
        self.assertEqual(sum(t is not None for t,_ in results), 2)
        self.db.execute("UPDATE groq_attempts SET expires=clock_timestamp()-interval '1 second'")
        for _ in range(3):
            self.done(self.reserve()[0],"answer")
        self.assertEqual(self.reserve()[1],"quota")
        self.assertEqual(self.b.status()["usage"][0]["expired"],2)

    def test_quota_notice_survives_late_success_on_other_worker(self):
        first,second=self.reserve()[0],self.reserve()[0]
        self.assertTrue(asyncio.run(self.b.finish(first,Outcome("answer",http=200,quota_pause=864))))
        self.done(second,"answer",200)
        self.assertEqual(self.reserve()[1],"breaker")
        self.assertGreater(self.b.status()["cooldown_seconds"],850)
        self.assertEqual(self.b.status()["requests"],2)

    def test_rate_window(self):
        b = Budget(100,10,8,1,2)
        self.done(self.reserve(b)[0],"answer")
        self.assertEqual(self.reserve(b)[1],"quota")
        self.db.execute("UPDATE groq_attempts SET started=now()-interval '61 seconds'")
        self.assertIsNotNone(self.reserve(b)[0])

    def test_late_success_does_not_reset_operator_lock(self):
        for code in (400,401,403,404):
            self.db.execute("TRUNCATE groq_control, groq_attempts")
            t, u = self.reserve()[0], self.reserve()[0]
            self.done(t,"authentication",code)
            self.done(u,"answer")
            self.assertEqual(self.reserve()[1],"breaker")
            self.assertEqual(self.b.status()["breaker"],"operator_required")

    def test_outage_half_open_and_recovery(self):
        for status, code in (("rate_limit",429), ("upstream",503), ("timeout",0),
                             ("invalid",200), ("connection",0)):
            self.db.execute("TRUNCATE groq_control, groq_attempts")
            for _ in range(1 if code==429 else 3):
                self.done(self.reserve()[0],status,code)
            self.assertEqual(self.reserve()[1],"breaker")
            self.assertGreater(self.b.status()["cooldown_seconds"],0)
            self.db.execute("UPDATE groq_control SET blocked_until=now()-interval '1 second'")
            probe = self.reserve()[0]
            self.assertEqual(self.reserve()[1],"busy")
            self.done(probe,"answer")
            self.assertIsNotNone(self.reserve()[0])


class Pipeline(ConnectedCase):
    # Use the same entry points, with a real ledger and two independent DB connections.
    start, send, post = (getattr(suites.Routing,k) for k in ("start","send","post"))

    def setUp(self):
        import main
        import os
        import restricted_groq as groq
        super().setUp()
        self.db.execute("TRUNCATE groq_control, groq_attempts")
        self.enterContext(patch.dict(os.environ,VOCURA_CONTROL="on",VOCURA_CONVERSATION_ENGINE="unified",
                                     VOCURA_SPEAK="model"))
        self.intent.return_value = "other"
        self.sent = []
        self.respond = suites.fixture
        self.provider = groq.Provider(Config(str(uuid4())),transport=httpx.MockTransport(self.post),
                                      budget=Budget(10,10,4,4,1))
        self.enterContext(patch.object(main.app.state,"groq",self.provider))
        self.addCleanup(self.client.portal.call,self.provider.close)
        self.start()

    def test_real_reservation_mock_bytes_and_replay(self):
        import restricted_groq as groq
        uid = str(uuid4())
        wire = []
        self.respond = lambda req: wire.append(req.content) or suites.fixture(req)
        self.send(turn_id=uid).raise_for_status()
        self.send(turn_id=uid).raise_for_status()
        self.start()
        self.send().raise_for_status()
        self.assertEqual(wire, [json.dumps(groq.payload(self.provider.config,"triangle","en-IN"),
                                           ensure_ascii=False,separators=(",",":")).encode()])
        self.assertEqual(self.db.execute("SELECT outcome FROM groq_attempts").fetchall(),[("answer",)])

        # Verify aggregation and serialization at the authenticated staff surface.
        self.assertIn(self.client.get("/api/staff/runtime").status_code, (401, 403))
        auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        response = self.client.get("/api/staff/runtime", auth=auth)
        response.raise_for_status()
        self.assertNotIn(self.provider.config.key, response.text)
        shared = response.json()["groq"]["shared"]
        self.assertEqual(shared["breaker"], "closed")
        self.assertEqual(len(shared["usage"]), 1)
        entry = shared["usage"][0]
        self.assertEqual((entry["reservations"], entry["active"], entry["reserved_micro_usd"]), (1, 0, 10))

    def test_no_egress_on_failed_reservation_or_database_recheck(self):
        with patch.object(Budget,"reserve",side_effect=psycopg.OperationalError()):
            self.send().raise_for_status()
        self.start()
        with patch.object(psycopg.AsyncConnection,"connect",side_effect=psycopg.OperationalError()):
            self.send().raise_for_status()
        self.assertFalse(self.sent)
        self.assertTrue(self.send("my father is unconscious").json()["triage"])

