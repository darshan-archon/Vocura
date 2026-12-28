from unittest.mock import patch

from test_escalation import ReceptionApiCase


class ReceptionJourneyTests(ReceptionApiCase):
    def test_unspecified_intent_does_not_offer_booking(self):
        self.assertIn(self.turn("Hello there"), {"How can I help you today?", "Hello! How can I help you today?"})

    def test_availability_and_selection_follow_spoken_clinic(self):
        reply = self.turn("Is Dr Shah available?")
        self.assertIn("Dr Shah", reply)
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertIn("Dr Shah", self.turn("Book an appointment with Dr Shah"))
        self.assertIn("offered time", self.turn("option two instead"))
        self.assertIn("eye clinic", self.turn("yes confirm"))
        self.turn("yes confirm")
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 1)

    def test_hinglish_interrupts_verification(self):
        self.turn("Check my appointment")
        self.assertIn("need urgent help", self.turn("Mujhe saans nahi aa rahi"))
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.db.execute("SELECT failures FROM return_sessions WHERE call_id=%s", (self.call,)).fetchone()[0], 0)

    def test_hindi_eye_clinic_through_confirmation(self):
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
        self.assertIn("डॉ शाह", self.turn("क्या डॉक्टर शाह उपलब्ध हैं?"))
        offer = self.turn("डॉक्टर शाह के साथ अपॉइंटमेंट बुक करें")
        self.assertIn("डॉ शाह", offer)
        self.assertNotIn("पुष्टि नहीं हो सकी", offer)
        self.assertIn("नेत्र क्लिनिक", self.turn("हाँ पुष्टि करें"))

    def test_availability_today_does_not_read_next_week(self):
        reply = self.turn("Is Dr Shah free today?")
        self.assertEqual(reply, "There are no available slots for those preferences.")

    def test_unknown_doctor_clears_old_offer(self):
        self.offer()
        self.intent.return_value = "book"
        self.assertIn("Please choose", self.turn("Book an appointment with Dr Smith"))
        self.intent.return_value = "other"
        self.turn("yes confirm")
        self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_public_parking_question_during_verification(self):
        self.turn("Check my appointment")
        with patch("main.answer_question", return_value="Approved parking directions") as guide:
            self.assertEqual(self.turn("Where is parking?"), "Approved parking directions")
            guide.assert_called_once()
        self.assertEqual(self.db.execute("SELECT failures,access_id FROM return_sessions WHERE call_id=%s",
                                        (self.call,)).fetchone(), (0, None))

    def test_unlisted_department_never_offers_general_medicine(self):
        self.intent.return_value = "book"
        self.assertIn("Please choose", self.turn("Book a cardiology appointment"))
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
