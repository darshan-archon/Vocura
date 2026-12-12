import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import jwt
from livekit import api

import triage
from accounts import create
from test_escalation import ReceptionApiCase


class TakeoverBindingTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.nurse = ("nurse-" + uuid4().hex, "fixture-password")
        self.other = ("other-" + uuid4().hex, "fixture-password")
        self.lead = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        for name, _ in (self.nurse, self.other):
            create(self.db, name, "triage_nurse", "fixture-password")
        self.client.put("/api/staff/triage-duty", auth=self.lead, json={"nurse": self.nurse[0]}).raise_for_status()

    def urgent(self, call):
        self.db.execute("INSERT INTO calls(id) VALUES (%s) ON CONFLICT DO NOTHING", (call,))
        self.client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                         json={"call_id": str(call), "turn_id": str(uuid4()), "text": "I have chest pain"}).raise_for_status()

    def accept(self, call, auth):
        return self.client.post(f"/api/staff/handoffs/{call}/accept", auth=auth)

    def state(self, call):
        return (self.db.execute("SELECT * FROM handoffs WHERE call_id=%s", (call,)).fetchone(),
                self.db.execute("SELECT kind,data FROM call_events WHERE call_id=%s ORDER BY seq", (call,)).fetchall())

    def history(self, call, auth):
        item = next(i for i in self.client.get("/api/staff/handoffs", auth=auth).json() if i["call"] == str(call))
        return item["history"]

    def test_concurrent_urgent_calls_stay_bound_to_their_own_call(self):
        call_b = uuid4()
        self.urgent(self.call)
        with ThreadPoolExecutor(2) as pool:  # B arrives while the nurse accepts A
            arriving = pool.submit(self.urgent, call_b)
            granted = pool.submit(self.accept, self.call, self.nurse)
            arriving.result()
            response = granted.result()
        response.raise_for_status()
        body = response.json()
        claims = jwt.decode(body["token"], options={"verify_signature": False})
        self.assertEqual(body["call"], str(self.call))
        self.assertEqual(claims["video"]["room"], str(self.call))
        self.assertEqual(claims["sub"], "staff-nurse-" + str(self.call))
        self.assertLessEqual(claims["exp"] - time.time(), 60)
        self.assertIs(claims["video"]["canPublishData"], False)
        self.assertTrue(claims["video"]["canSubscribe"])
        self.assertEqual(claims["video"]["canPublishSources"], ["microphone"])
        row, events = self.state(call_b)
        self.assertEqual((row[row_cols(self.db, "accepted_by")], row[row_cols(self.db, "joined_at")]), (None, None))
        self.assertEqual([k for k, _ in events], ["handoff.requested", "handoff.alerted"])
        self.assertEqual(self.accept(call_b, self.other).status_code, 403)
        self.assertEqual(self.state(call_b), (row, events))
        self.assertEqual(self.accept(call_b, self.nurse).json()["call"], str(call_b))

    def test_closed_call_refuses_grant(self):
        self.urgent(self.call)
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
        self.assertEqual(self.accept(self.call, self.nurse).status_code, 409)
        self.assertNotIn("handoff.token_issued", [k for k, _ in self.state(self.call)[1]])

    def test_history_is_ordered_and_carries_no_secrets(self):
        self.urgent(self.call)
        token = self.accept(self.call, self.nurse).json()["token"]
        self.accept(self.call, self.nurse).raise_for_status()  # a retry re-issues but is not accepted twice
        history = self.history(self.call, self.nurse)
        self.assertEqual([h["kind"] for h in history],
                         ["requested", "alerted", "accepted", "token_issued", "token_issued"])
        self.assertEqual(history[2]["detail"], {"by": self.nurse[0]})
        self.assertEqual(history[3]["detail"], {"identity": "staff-nurse-" + str(self.call)})
        self.assertNotIn(token, repr(history))
        self.assertEqual(self.history(self.call, self.lead), history)

    def test_joined_fallback_and_resolved_are_recorded(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=False)
        room = SimpleNamespace(get_participant=AsyncMock(return_value=SimpleNamespace(
            state=api.ParticipantInfo.ACTIVE, tracks=[track])))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], False))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], False))
        self.client.post(f"/api/staff/handoffs/{self.call}/resolve", auth=self.nurse, json={"note": "Took over"}).raise_for_status()
        kinds = [k for k, _ in self.state(self.call)[1]]
        self.assertEqual(kinds, ["handoff.requested", "handoff.alerted", "handoff.accepted", "handoff.token_issued",
                                 "handoff.joined", "handoff.resolved"])

    def test_timeout_records_fallback_reason(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        self.db.execute("UPDATE handoffs SET triage_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        room = SimpleNamespace(get_participant=AsyncMock(side_effect=TimeoutError))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], False))
        history = self.history(self.call, self.lead)
        self.assertEqual(history[-1], {"kind": "fallback", "at": history[-1]["at"], "detail": {"reason": "timeout"}})
        self.assertEqual(self.client.get("/api/staff/handoffs", auth=self.lead).json()[0]["state"], "Fallback open")


def row_cols(db, name):
    return [c.name for c in db.execute("SELECT * FROM handoffs LIMIT 0").description].index(name)
