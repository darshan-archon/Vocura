import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from livekit import api

import triage
from accounts import create
from test_escalation import ControlledMediaCase


class UrgentRoutingTests(ControlledMediaCase):
    """One desk role: an urgent caller rings every desk at once and the first to accept takes the call."""

    def setUp(self):
        super().setUp()
        self.first = ("desk-" + uuid4().hex, "fixture-password")
        self.second = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        create(self.db, self.first[0], "receptionist", self.first[1])
        self.accept = f"/api/staff/handoffs/{self.call}/accept"
        self.resolve = f"/api/staff/handoffs/{self.call}/resolve"

    def test_first_desk_to_accept_takes_the_call_and_the_caller_hears_staff(self):
        self.turn("I have chest pain")
        packet = self.packet()
        self.assertEqual((packet["state"], packet["canAccept"]), ("Waiting for staff", True))
        self.assertNotIn("assignedNurse", packet)
        self.assertEqual(self.client.get(f"/internal/calls/{self.call}/transfer",
                                         headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}).json()["status"],
                         "Waiting for staff")
        self.client.post(self.accept, auth=self.first).raise_for_status()
        self.assertEqual(self.packet()["state"], "Staff accepted")
        refused = self.client.post(self.accept, auth=self.desk)
        self.assertEqual((refused.status_code, refused.json()["detail"]), (403, "Someone else has already taken this call"))
        seen = next(i for i in self.client.get("/api/staff/handoffs", auth=self.second).json() if i["call"] == str(self.call))
        self.assertFalse(seen["canAccept"])
        self.assertEqual(self.client.post(self.accept, auth=self.first).status_code, 409)  # unbound second tab
        self.assertEqual(self.client.post(f"/api/calls/{self.call}/transfer", json={"secret":"wrong"}).status_code, 404)
        self.assertEqual(self.client.post(self.resolve, auth=self.first, json={"note":"early"}).status_code, 409)

    def test_any_desk_can_take_and_close_an_urgent_call(self):
        self.turn("I have chest pain")
        self.client.post(self.accept, auth=self.desk).raise_for_status()
        self.check_audio(False, self.desk[0])
        self.assertEqual(self.client.post(self.resolve, auth=self.desk, json={"note":"Mic only"}).status_code, 409)
        def phase():
            return self.client.get(f"/internal/calls/{self.call}/transfer",
                                   headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}).json()["phase"]
        self.assertEqual(phase(), "checking_audio")
        self.client.post(self.accept.replace("/accept", "/communication"), auth=self.desk,
                         json={"attempt": self.packet()["attempt"], "action":"confirmed"}).raise_for_status()
        self.assertEqual(phase(), "connected")
        self.client.post(self.resolve, auth=self.desk, json={"note":"Reached caller"}).raise_for_status()
        self.assertEqual(self.client.post(self.accept, auth=self.second).status_code, 404)

    def test_upgrade_routes_once_and_does_not_extend_deadline(self):
        self.turn("A human please")
        self.client.post(self.accept, auth=self.desk).raise_for_status()
        self.turn("I have chest pain")
        self.assertEqual(self.packet()["owner"], None)
        before = self.db.execute("SELECT triage_at, fallback_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.turn("I have chest pain")
        after = self.db.execute("SELECT triage_at, fallback_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(after, before)
        self.assertEqual(self.db.execute("""SELECT count(*) FROM call_events WHERE call_id=%s AND kind='handoff.alerted'""",
                                         (self.call,)).fetchone()[0], 1)

    def check_audio(self, muted, who=None):
        who = who or self.first[0]
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=muted)
        room = SimpleNamespace(get_participant=AsyncMock(return_value=SimpleNamespace(
            state=api.ParticipantInfo.ACTIVE, tracks=[track])))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, None, who, True))

    def test_connected_loss_reconnect_then_back_on_every_desk(self):
        self.turn("I have chest pain")
        self.client.post(self.accept, auth=self.first).raise_for_status()
        self.check_audio(False)
        self.assertEqual(self.packet()["state"], "Staff joined")
        self.db.execute("UPDATE handoffs SET accepted_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        self.check_audio(True)
        self.assertEqual(self.packet()["state"], "Connection lost")
        self.assertEqual(self.turn("book an appointment"), "")
        self.check_audio(False)
        self.assertEqual(self.packet()["state"], "Staff joined")
        self.check_audio(True)
        self.db.execute("UPDATE handoffs SET lost_at=now()-interval '1 minute' WHERE call_id=%s", (self.call,))
        self.check_audio(False)  # a late microphone cannot reclaim the call once it went back to every desk
        packet = self.packet()
        self.assertEqual((packet["state"], packet["owner"], packet["canAccept"]), ("Waiting for staff", None, True))
        self.client.post(self.accept, auth=self.second).raise_for_status()
        self.assertEqual(self.packet()["owner"], self.second[0])

    def test_only_confirmed_absence_shortens_urgent_grace(self):
        self.turn("I have chest pain")
        self.client.post(self.accept,auth=self.first).raise_for_status()
        self.check_audio(False)
        self.check_audio(True)
        self.db.execute("UPDATE handoffs SET lost_at=now()-interval '6 seconds' WHERE call_id=%s", (self.call,))
        self.check_audio(True)
        self.assertEqual(self.packet()["owner"], self.first[0])
        def probe(error):
            room = SimpleNamespace(get_participant=AsyncMock(side_effect=error))
            asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, None, self.first[0], True))
        probe(TimeoutError())
        self.assertEqual(self.packet()["owner"], self.first[0])
        probe(api.TwirpError(triage.TwirpErrorCode.NOT_FOUND, "left", status=404))
        self.assertIsNone(self.packet()["owner"])
        self.assertTrue(self.packet()["canAccept"])

    def test_accepted_with_muted_audio_goes_back_to_every_desk(self):
        self.turn("I have chest pain")
        self.client.post(self.accept, auth=self.first).raise_for_status()
        self.db.execute("UPDATE handoffs SET accepted_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        self.check_audio(True)
        self.assertEqual(self.packet()["state"], "Waiting for staff")
        reason = self.db.execute("""SELECT data->>'reason' FROM call_events WHERE call_id=%s AND kind='handoff.fallback'""",
                                 (self.call,)).fetchone()[0]
        self.assertEqual(reason, "timeout")
        self.client.post(self.accept, auth=self.second).raise_for_status()
        self.assertEqual(self.packet()["owner"], self.second[0])

    def test_reconnect_after_long_conversation_requires_new_confirmation(self):
        self.turn("I have chest pain")
        self.client.post(self.accept,auth=self.first).raise_for_status()
        self.check_audio(False)
        self.db.execute("""UPDATE handoffs SET joined_at=now()-interval '4 minutes',
            confirmed_at=now()-interval '3 minutes' WHERE call_id=%s""",(self.call,))
        self.check_audio(True)
        self.check_audio(False)
        self.assertEqual(self.packet()["state"],"Staff joined")
        self.assertFalse(self.packet()["confirmed"])
