import asyncio
import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import jwt
from livekit import api

import triage
from accounts import create
from test_escalation import ControlledMediaCase


class TakeoverBindingTests(ControlledMediaCase):
    def setUp(self):
        super().setUp()
        # Three desks with the same rights: whoever accepts an urgent caller first takes the call.
        self.nurse = ("desk-" + uuid4().hex, "fixture-password")
        self.other = ("other-" + uuid4().hex, "fixture-password")
        self.lead = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        for name, _ in (self.nurse, self.other):
            create(self.db, name, "receptionist", "fixture-password")

    def urgent(self, call):
        self.db.execute("INSERT INTO calls(id) VALUES (%s) ON CONFLICT DO NOTHING", (call,))
        self.client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                         json={"call_id": str(call), "turn_id": str(uuid4()), "text": "I have chest pain"}).raise_for_status()

    def accept(self, call, auth):
        return self.client.post(f"/api/staff/handoffs/{call}/accept", auth=auth, headers={"X-Desk-Session":str(call)})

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
        self.assertEqual(claims["sub"], "staff-desk-" + str(self.call))
        self.assertLessEqual(claims["exp"] - time.time(), 60)
        self.assertIs(claims["video"]["canPublishData"], False)
        self.assertTrue(claims["video"]["canSubscribe"])
        self.assertEqual(claims["video"]["canPublishSources"], ["microphone"])
        row, events = self.state(call_b)
        self.assertEqual((row[row_cols(self.db, "accepted_by")], row[row_cols(self.db, "joined_at")]), (None, None))
        self.assertEqual([k for k, _ in events], ["handoff.requested", "handoff.alerted"])
        self.assertEqual(self.accept(call_b, self.other).json()["call"], str(call_b))
        self.assertEqual(self.accept(call_b, self.nurse).status_code, 403)  # someone else has already taken it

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
        self.assertEqual(history[3]["detail"], {})
        self.assertNotIn("staff-desk-" + str(self.call), repr(history))
        self.assertTrue(any(d.get("identity") for k,d in self.state(self.call)[1] if k=="handoff.token_issued"))
        self.assertNotIn(token, repr(history))
        self.assertEqual(self.history(self.call, self.lead), history)

    def test_joined_fallback_and_resolved_are_recorded(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=False)
        room = SimpleNamespace(get_participant=AsyncMock(return_value=SimpleNamespace(
            state=api.ParticipantInfo.ACTIVE, tracks=[track])))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], True))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], True))
        headers = {"X-Desk-Session": str(self.call)}
        self.client.post(f"/api/staff/handoffs/{self.call}/communication", auth=self.nurse, headers=headers,
                         json={"attempt":self.packet()["attempt"],"action":"confirmed"}).raise_for_status()
        self.client.post(f"/api/staff/handoffs/{self.call}/resolve", auth=self.nurse, headers=headers, json={"note": "Took over"}).raise_for_status()
        kinds = [k for k, _ in self.state(self.call)[1]]
        self.assertEqual(kinds, ["handoff.requested", "handoff.alerted", "handoff.accepted", "handoff.token_issued",
                                 "handoff.joined", "handoff.confirmed", "handoff.resolved"])

    def test_timeout_records_fallback_reason(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        self.db.execute("UPDATE handoffs SET accepted_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        room = SimpleNamespace(get_participant=AsyncMock(side_effect=TimeoutError))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], True))
        history = self.history(self.call, self.lead)
        self.assertEqual(history[-1], {"kind": "fallback", "at": history[-1]["at"], "detail": {"reason": "timeout"}})
        self.assertEqual(self.packet()["state"], "Waiting for staff")

    def probe(self, **kwargs):
        room = SimpleNamespace(get_participant=AsyncMock(**kwargs))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], True))

    def hang_up(self, call=None):
        call = call or self.call
        self.db.execute("UPDATE calls SET close_digest=%s WHERE id=%s", (hashlib.sha256(b"fixture").hexdigest(), call))
        return self.client.post(f"/api/calls/{call}/end", json={"secret": "fixture"})

    def kinds(self, call=None):
        return [k for k, _ in self.state(call or self.call)[1]]

    def test_urgent_callers_alert_every_desk_at_once(self):
        self.urgent(self.call)
        history = self.history(self.call, self.lead)
        self.assertEqual([h["kind"] for h in history], ["requested", "alerted"])
        self.assertEqual(history[1]["detail"], {"desks": True})
        for desk in (self.nurse, self.other, self.lead, self.desk()):
            item = next(i for i in self.client.get("/api/staff/handoffs", auth=desk).json() if i["call"] == str(self.call))
            self.assertEqual((item["state"], item["canAccept"]), ("Waiting for staff", True))

    def test_deactivated_responder_puts_the_caller_back_on_every_desk(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        self.db.execute("UPDATE staff_accounts SET active=false WHERE username=%s", (self.nurse[0],))
        self.probe(side_effect=TimeoutError)
        self.assertEqual(self.history(self.call, self.lead)[-1]["detail"], {"reason": "responder_unavailable"})
        self.assertEqual(self.kinds().count("handoff.fallback"), 1)

    def routine_call(self):
        self.turn("A human please")
        self.accept(self.call, self.desk()).raise_for_status()
        self.assertNotIn("handoff.joined", self.kinds())

    def test_routine_microphone_join_survives_hangup(self):
        self.routine_call()
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=False)
        person = SimpleNamespace(state=api.ParticipantInfo.ACTIVE, tracks=[track])
        with patch("main.api.LiveKitAPI") as lk:
            lk.return_value.__aenter__.return_value.room.get_participant = AsyncMock(return_value=person)
            for _ in range(2):
                asyncio.run(triage.inspect_routine(SimpleNamespace(room=lk.return_value.__aenter__.return_value.room), self.call, self.desk()[0]))
                item = self.packet()
                self.assertEqual(item["state"], "Staff microphone connected")
                self.assertEqual([h["kind"] for h in item["history"]].count("joined"), 1)
        self.hang_up().raise_for_status()
        self.assertEqual(self.kinds().count("handoff.joined"), 1)
        self.assertNotIn("handoff.failed", self.kinds())
        self.assertFalse(self.packet()["canAccept"])

    def test_routine_monitor_records_join_without_queue_poll(self):
        self.routine_call()
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=False)
        room = SimpleNamespace(remove_participant=AsyncMock(),get_participant=AsyncMock(return_value=SimpleNamespace(
            state=api.ParticipantInfo.ACTIVE, tracks=[track])))
        for _ in range(2):
            asyncio.run(triage.refresh(SimpleNamespace(room=room)))
        self.hang_up().raise_for_status()
        self.assertEqual(self.kinds().count("handoff.joined"), 1)
        self.assertNotIn("handoff.failed", self.kinds())

    def test_routine_hangup_without_confirmed_microphone_fails_once(self):
        self.routine_call()
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=True)
        person = SimpleNamespace(state=api.ParticipantInfo.ACTIVE, tracks=[track])
        with patch("main.api.LiveKitAPI") as lk:
            lk.return_value.__aenter__.return_value.room.get_participant = AsyncMock(return_value=person)
            self.assertEqual(self.packet()["state"], "Accepted")
        self.hang_up().raise_for_status()
        self.hang_up().raise_for_status()
        self.assertNotIn("handoff.joined", self.kinds())
        self.assertEqual(self.kinds().count("handoff.failed"), 1)

    def test_routine_timeout_records_one_fallback_from_the_queue(self):
        self.turn("A human please")
        self.db.execute("UPDATE handoffs SET requested_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        for _ in range(2):
            asyncio.run(triage.inspect_routine(None,self.call,None))
            self.assertEqual(self.packet()["state"], "Waiting for staff")
        history = self.history(self.call, self.lead)
        self.assertEqual([(h["kind"], h["detail"]) for h in history],
                         [("requested", {"reason": "Caller requested staff"}), ("fallback", {"reason": "timeout"})])

    def test_hang_up_fails_the_open_handoff_once_and_is_not_relabelled(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        self.hang_up().raise_for_status()
        self.hang_up().raise_for_status()  # ending twice records nothing more
        self.db.execute("UPDATE handoffs SET accepted_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        self.probe(side_effect=TimeoutError)  # the monitor must not call a hang-up a timeout
        self.assertEqual(self.kinds(), ["handoff.requested", "handoff.alerted", "handoff.accepted",
                                         "handoff.token_issued", "handoff.failed"])
        self.assertEqual(self.history(self.call, self.nurse)[-1]["detail"], {"reason": "call_closed"})
        for who in (self.nurse, self.lead):
            item = next(i for i in self.client.get("/api/staff/handoffs", auth=who).json() if i["call"] == str(self.call))
            self.assertEqual((item["state"], item["ended"], item["canAccept"], item["canResolve"]), ("Call ended", True, False, True))
        self.assertEqual(self.accept(self.call, self.nurse).status_code, 409)
        # Any desk can write up a caller who hung up.
        self.client.post(f"/api/staff/handoffs/{self.call}/resolve", auth=self.desk(), json={"note": "Caller left"}).raise_for_status()
        self.assertEqual(self.kinds()[-1], "handoff.resolved")

    def test_hang_up_after_staff_joined_is_not_a_failure(self):
        self.urgent(self.call)
        self.accept(self.call, self.nurse).raise_for_status()
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=False)
        self.probe(return_value=SimpleNamespace(state=api.ParticipantInfo.ACTIVE, tracks=[track]))
        self.hang_up().raise_for_status()
        self.assertNotIn("handoff.failed", self.kinds())

    def test_any_desk_pickup_is_accepted_not_failed(self):
        self.urgent(self.call)
        self.accept(self.call, self.lead).raise_for_status()
        self.assertEqual([h["kind"] for h in self.history(self.call, self.lead)],
                         ["requested", "alerted", "accepted", "token_issued"])

    def desk(self):
        return os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"]


def row_cols(db, name):
    return [c.name for c in db.execute("SELECT * FROM handoffs LIMIT 0").description].index(name)
