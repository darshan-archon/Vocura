import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from livekit import api

import triage
from accounts import create
from test_escalation import ControlledMediaCase


class NurseRoutingTests(ControlledMediaCase):
    def setUp(self):
        super().setUp()
        self.nurse = ("nurse-" + uuid4().hex, "fixture-password")
        self.lead = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        create(self.db, self.nurse[0], "triage_nurse", self.nurse[1])
        self.duty(self.nurse[0]).raise_for_status()
        self.accept = f"/api/staff/handoffs/{self.call}/accept"
        self.resolve = f"/api/staff/handoffs/{self.call}/resolve"

    def duty(self, name):
        return self.client.put("/api/staff/triage-duty", auth=self.lead, json={"nurse": name})

    def test_assigned_nurse_only_and_patient_status(self):
        self.turn("I have chest pain")
        self.assertEqual(self.packet()["assignedNurse"], self.nurse[0])
        self.assertEqual(self.packet()["state"], "Waiting for triage nurse")
        self.assertEqual(self.client.post(self.accept, auth=self.desk).status_code, 403)
        self.assertEqual(self.client.post(self.accept, auth=self.lead).status_code, 403)
        self.assertEqual(self.client.get("/api/staff/access", auth=self.nurse).status_code, 403)
        other = ("other-" + uuid4().hex, "fixture-password")
        create(self.db, other[0], "triage_nurse", other[1])
        self.assertEqual(self.client.post(self.accept, auth=other).status_code, 403)
        # Another nurse sees the urgent caller on the shared desk but cannot take a call assigned to someone else.
        seen = next(i for i in self.client.get("/api/staff/handoffs", auth=other).json() if i["call"] == str(self.call))
        self.assertFalse(seen["canAccept"])
        self.assertEqual(self.client.put("/api/staff/triage-duty", auth=self.nurse,
                                        json={"nurse": other[0]}).status_code, 403)
        self.duty(other[0]).raise_for_status()
        self.client.post(self.accept, auth=self.nurse).raise_for_status()
        self.assertEqual(self.packet()["state"], "Nurse accepted")
        self.assertEqual(self.client.post(f"/api/calls/{self.call}/transfer", json={"secret":"wrong"}).status_code, 404)
        self.assertEqual(self.client.post(self.resolve, auth=self.nurse, json={"note":"early"}).status_code, 409)

    def test_no_coverage_falls_back_immediately_and_can_be_resolved(self):
        self.duty(None).raise_for_status()
        self.turn("I have chest pain")
        self.assertEqual(self.packet()["state"], "Fallback open")
        self.assertEqual(self.client.post(self.accept, auth=self.nurse).status_code, 403)
        self.client.post(self.accept, auth=self.lead).raise_for_status()
        self.client.post(self.resolve, auth=self.lead, json={"note":"Reached caller"}).raise_for_status()
        self.assertEqual(self.client.post(self.accept, auth=self.lead).status_code, 404)

    def test_upgrade_routes_once_and_does_not_extend_deadline(self):
        self.turn("A human please")
        self.client.post(self.accept, auth=self.desk).raise_for_status()
        self.turn("I have chest pain")
        self.assertEqual(self.packet()["owner"], None)
        before = self.db.execute("SELECT triage_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.duty(None).raise_for_status()
        self.turn("I have chest pain")
        after = self.db.execute("SELECT triage_at,assigned_nurse FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(after, (*before, self.nurse[0]))

    def check_audio(self, muted):
        track = SimpleNamespace(type=api.TrackType.AUDIO, source=api.TrackSource.MICROPHONE, muted=muted)
        room = SimpleNamespace(get_participant=AsyncMock(return_value=SimpleNamespace(
            state=api.ParticipantInfo.ACTIVE, tracks=[track])))
        asyncio.run(triage.inspect_assignment(SimpleNamespace(room=room), self.call, self.nurse[0], self.nurse[0], False))

    def test_connected_loss_reconnect_then_fallback(self):
        self.turn("I have chest pain")
        self.client.post(self.accept, auth=self.nurse).raise_for_status()
        self.check_audio(False)
        self.db.execute("UPDATE handoffs SET triage_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        self.check_audio(True)
        self.assertEqual(self.packet()["state"], "Connection lost")
        self.assertEqual(self.turn("book an appointment"), "")
        self.check_audio(False)
        self.assertEqual(self.packet()["state"], "Triage nurse joined")
        self.check_audio(True)
        self.db.execute("UPDATE handoffs SET lost_at=now()-interval '1 minute' WHERE call_id=%s", (self.call,))
        self.check_audio(False)  # a late microphone cannot reclaim the nurse assignment
        self.assertEqual(self.packet()["state"], "Fallback open")
        self.assertEqual(self.client.post(self.accept, auth=self.nurse).status_code,403)

    def test_accepted_with_muted_audio_releases_claim_to_supervisors(self):
        self.turn("I have chest pain")
        self.client.post(self.accept, auth=self.nurse).raise_for_status()
        self.db.execute("UPDATE handoffs SET triage_at=now()-interval '2 minutes' WHERE call_id=%s", (self.call,))
        self.check_audio(True)
        self.assertEqual(self.packet()["state"], "Fallback open")
        self.assertEqual(self.client.post(self.accept, auth=self.nurse).status_code, 403)
        self.client.post(self.accept, auth=self.lead).raise_for_status()
        self.assertEqual(self.packet()["owner"], self.lead[0])
