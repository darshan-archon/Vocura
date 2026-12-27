from uuid import uuid4
from unittest.mock import patch

from test_escalation import ReceptionApiCase


class IntakeTests(ReceptionApiCase):
    def stage(self):
        return self.db.execute("SELECT stage FROM intake WHERE call_id=%s", (self.call,)).fetchone()

    def start(self):
        self.assertIn("Please tell me your name", self.turn("I am a new patient"))
        self.assertIn("first consultation or a referral", self.turn("Call me Demo"))

    def test_back_and_visit_type_edit(self):
        self.start()
        self.turn("referral")
        self.turn("yes")
        self.assertIn("assistance",self.turn("go back"))
        self.assertIn("referral",self.turn("change my visit type"))
        self.assertEqual(self.stage(),("visit",))
        self.assertIn("assistance",self.turn("first consultation"))

    def test_registration_to_booking_reuses_one_record(self):
        self.start()
        self.assertIn("assistance", self.turn("referral"))
        self.assertIn("arrival assistance requested", self.turn("yes"))
        key = uuid4()
        reply = self.turn("yes confirm", key)
        self.assertIn("Registration complete", reply)
        self.assertEqual(self.turn("yes confirm", key), reply)
        self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.offer()
        self.assertIn("appointment is confirmed", self.turn("yes confirm"))
        self.assertEqual(self.db.execute("""SELECT count(*) FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id
            JOIN intake i ON i.call_id=b.call_id WHERE i.stage='complete' AND i.arrival_support
            AND i.visit_type='referral' AND b.call_id=%s""", (self.call,)).fetchone(), (1,))

    def test_incomplete_answers_and_interruption_preserve_stage(self):
        self.start()
        self.turn("maybe")
        self.assertEqual(self.stage(), ("visit",))
        with patch("main.answer_question", return_value="Visit guide") as guide:
            self.assertEqual(self.turn("What should I bring?"), "Visit guide")
            guide.assert_called_once()
        self.assertEqual(self.stage(), ("visit",))
        self.turn("first consultation")
        self.assertEqual(self.stage(), ("support",))

    def test_correction_and_cancel_do_not_create_patient(self):
        self.start()
        self.turn("referral")
        self.turn("no")
        self.turn("change details")
        self.assertEqual(self.stage(), ("name",))
        self.turn("cancel")
        self.assertIsNone(self.stage())
        self.assertIsNone(self.db.execute("SELECT patient_no FROM demo_patients WHERE origin_call=%s",
                                          (self.call,)).fetchone())

    def test_possible_duplicate_reaches_staff(self):
        self.turn("I am not a new patient")
        self.assertIsNone(self.stage())
        self.assertIn("record lookup", self.packet()["reason"])

    def test_distress_during_intake_preserves_safe_handoff_context(self):
        self.start()
        self.turn("referral")
        self.turn("I'm terrified")
        item = self.packet()
        self.assertEqual(item["urgency"], "Urgent")
        self.assertEqual(item["context"], {"Intake stage": "support", "Visit type": "referral"})
        self.assertEqual(self.turn("yes confirm"), "")
