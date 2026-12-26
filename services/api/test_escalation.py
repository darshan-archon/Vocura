"""API regressions using real PostgreSQL in a disposable schema and a controlled intent model."""
import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import psycopg
from fastapi.testclient import TestClient
from synthetic_media import SpokenClient

from main import app
import model_gate


class ReceptionApiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = "safety_" + uuid4().hex
        with psycopg.connect() as db:
            db.execute("CREATE SCHEMA " + cls.schema)
        cls.addClassCleanup(cls.drop_schema)
        cls.enterClassContext(patch.dict(os.environ, PGOPTIONS="-c search_path=" + cls.schema))
        cls.client = cls.enterClassContext(SpokenClient(app))

    @classmethod
    def drop_schema(cls):
        with psycopg.connect() as db:
            db.execute("DROP SCHEMA " + cls.schema + " CASCADE")

    def setUp(self):
        self.call = uuid4()
        self.db = self.enterContext(psycopg.connect(autocommit=True))
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.db.execute("TRUNCATE model_memory")  # each test decides what the model says
        # A previous test's offline draft must not open the shared provider
        # circuit for this test's controlled hospital guide or safety model.
        self.enterContext(patch.object(model_gate, "BREAKER", model_gate.Breaker()))
        self.intent = self.enterContext(patch("main.booking_intent", return_value="other"))

    def reviewed_identity(self, reference, record=None):
        record = record or "fixture-" + reference
        supervisor = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        self.client.post("/api/staff/identities", auth=supervisor,
                         json={"reference":reference, "identity_record":record}).raise_for_status()
        return record

    def turn(self, text, key=None):
        response = self.client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                    json={"call_id": str(self.call), "turn_id": str(key or uuid4()), "text": text})
        response.raise_for_status()
        return response.json()["reply"]

    def offer(self):
        self.intent.return_value = "book"
        self.assertIn("confirm to book", self.turn("Book an appointment"))
        self.intent.reset_mock()
        self.intent.return_value = "other"

    def packet(self):
        response = self.client.get("/api/staff/handoffs", auth=(os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"]))
        response.raise_for_status()
        return next(item for item in response.json() if item["call"] == str(self.call))


class ControlledMediaCase(ReceptionApiCase):
    @classmethod
    def setUpClass(cls):
        # These suites drive triage.refresh/inspect_assignment directly with
        # simulated tracks. The live poller would race them against empty rooms.
        cls.enterClassContext(patch("triage.monitor", new_callable=AsyncMock))
        super().setUpClass()


class EscalationTests(ReceptionApiCase):
    def assert_paused(self, reason="Urgency or distress"):
        row = self.db.execute("""SELECT h.reason,c.paused,c.offered FROM calls c
            JOIN handoffs h ON h.call_id=c.id WHERE c.id=%s""", (self.call,)).fetchone()
        self.assertEqual(row, (reason, True, None))

    def test_explicit_distress_interrupts_offer_without_model(self):
        self.offer()
        key = uuid4()
        reply = self.turn("I am terrified and I need help", key)
        self.assertEqual(self.turn("I am terrified and I need help", key), reply)
        self.assert_paused()
        self.assertEqual(self.turn("yes confirm"), "")
        self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.intent.assert_not_called()

    def test_distress_in_question_precedes_guide(self):
        with patch("main.answer_question") as guide:
            self.turn("What do I do? I am terrified and need help")
            guide.assert_not_called()
        self.assert_paused()

    def test_semantic_distress_during_verification_costs_no_attempt(self):
        self.turn("Reschedule my appointment")
        self.intent.return_value = "staff"
        self.turn("My patient number is five three one seven and I feel like something is very wrong")
        self.assertNotIn("five", self.intent.call_args.args[0])
        self.assert_paused()
        self.assertEqual(self.db.execute("SELECT failures FROM return_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), (0,))

    def test_semantic_distress_precedes_confirmed_booking_receipt(self):
        self.offer()
        self.turn("yes confirm")
        self.intent.return_value = "staff"
        self.turn("Everything suddenly feels wrong")
        self.assert_paused()
        self.assertIsNotNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_model_failure_stops_administration(self):
        self.offer()
        self.intent.side_effect = httpx.ReadTimeout("unavailable")
        self.turn("Something is happening to me")
        self.assert_paused("Safety screening unavailable")

    def test_negation_keeps_later_concern(self):
        self.turn("I do not have chest pain but I can’t breathe")
        self.assert_paused()
        self.intent.assert_not_called()

    def test_isolated_negation_gets_contextual_screening(self):
        self.turn("I do not have chest pain")
        self.intent.assert_called_once()
        self.assertEqual(self.db.execute("SELECT paused FROM calls WHERE id=%s", (self.call,)).fetchone(), (False,))

    def test_waiting_caller_can_raise_urgency(self):
        self.turn("A human please")
        self.assert_paused("Caller requested staff")
        self.intent.return_value = "staff"
        self.assertIn("it is urgent", self.turn("Something is very wrong"))      # raised, and they are told so
        self.assert_paused()

    def test_numeric_verification_stays_local(self):
        self.turn("Check my appointment")
        self.intent.reset_mock()
        self.assertIn("could not verify", self.turn("My patient number is one two and my return code is 123456"))
        self.intent.assert_not_called()

    def test_staff_packet_preserves_interrupted_offer_and_reason(self):
        self.offer()
        self.turn("I am terrified")
        self.assertEqual(self.client.get("/api/staff/handoffs").status_code, 401)
        item = self.packet()
        self.assertEqual(item["urgency"], "Urgent")
        self.assertEqual(item["reason"], "Urgency or distress")
        self.assertIn("considering", item["summary"])
        self.assertEqual(set(item["context"]), {"Unconfirmed offer"})

    def test_packet_hides_unverified_identity_and_spoken_code(self):
        self.turn("Check my appointment")
        self.turn("1234 123456")
        self.turn("A human please")
        item = self.packet()
        self.assertEqual(item["urgency"], "Routine")
        self.assertIn("verification", item["summary"])
        self.assertEqual(item["context"], {})
        self.assertNotIn("123456", str(item))

    def test_verified_reschedule_packet_and_replay(self):
        self.offer()
        self.turn("yes confirm")
        reference, number = self.db.execute("""SELECT b.ref,p.patient_no FROM bookings b
            JOIN demo_patients p ON p.origin_call=b.call_id WHERE b.call_id=%s""", (self.call,)).fetchone()
        auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        grant = self.client.post("/api/staff/access", auth=auth, json={"reference": reference,
            "actor": "patient", "identity_record": self.reviewed_identity(reference), "scope": "reschedule"})
        grant.raise_for_status()
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.turn("Reschedule")
        self.turn(f"{number} {grant.json()['code']}")
        key = uuid4()
        self.turn("I need a human", key)
        before = self.packet()
        self.turn("I need a human", key)
        self.assertEqual(self.packet(), before)
        self.assertEqual(before["context"]["Booking reference"], reference)
        self.assertEqual(before["context"]["Authorized access"], "reschedule")
        self.assertIn("Unconfirmed offer", before["context"])
        self.assertEqual(self.db.execute("SELECT new_slot FROM return_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), (None,))

    def test_legacy_handoff_remains_readable(self):
        self.db.execute("INSERT INTO handoffs(call_id,reason) VALUES (%s,'Needs staff assistance')", (self.call,))
        item = self.packet()
        self.assertEqual(item["urgency"], "Needs review")
        self.assertEqual(item["context"], {})
        self.assertIn("not recorded", item["summary"])


if __name__ == "__main__":
    unittest.main()
