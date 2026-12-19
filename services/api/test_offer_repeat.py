from unittest.mock import patch

from test_escalation import ReceptionApiCase


class Offer:
    language = "en-IN"

    def chosen(self):
        self.assertIn("option two" if self.language == "en-IN" else "दूसरा विकल्प", self.turn("Book an appointment"))
        reply = self.turn("option two" if self.language == "en-IN" else "दूसरा विकल्प")
        return reply, self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]

    def bookings(self):
        return self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]

    def expire(self):
        self.db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 minute' WHERE id=%s", (self.call,))


class OfferRepeatTests(Offer, ReceptionApiCase):
    def test_what_time_repeats_selected_option_without_booking(self):
        reply, second = self.chosen()
        for phrase in ("What time?", "repeat", "say that again", "What time is it?", "When is it?"):
            self.assertEqual(self.turn(phrase), reply)
        self.assertEqual(self.bookings(), 0)
        self.assertIn("confirmed", self.turn("yes confirm"))
        self.assertEqual(second, self.db.execute("SELECT starts FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0])

    def test_expired_offer_is_cleared_not_repeated(self):
        self.chosen()
        self.expire()
        reply = self.turn("What time?")
        self.assertIn("expired", reply)
        self.assertIn("next available appointment", reply)
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(self.bookings(), 0)

    def test_questions_without_offer_still_reach_knowledge(self):
        from unittest.mock import patch
        with patch("main.answer_question", return_value="guide") as guide:
            self.assertEqual(self.turn("What time does the clinic open?"), "guide")
            self.assertEqual(self.turn("what time"), "guide")
            self.assertEqual(guide.call_count, 2)


class HindiOfferRepeatTests(Offer, ReceptionApiCase):
    language = "hi-IN"

    def setUp(self):
        super().setUp()
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))

    def test_hindi_phrases_repeat_selected_option_without_booking(self):
        reply, second = self.chosen()
        self.assertNotIn("पुष्टि नहीं हो सकी", reply)
        with patch("main.booking_intent", side_effect=AssertionError("unexpected model on exact repeat")):
            for phrase in ("कितने बजे?", "कितने बजे", "समय क्या है", "फिर से बताइए", "फिर से बताइय", "फिर से बताइये"):
                self.assertEqual(self.turn(phrase), reply)
        self.assertEqual(self.bookings(), 0)

    def test_hindi_expired_offer(self):
        self.chosen()
        self.expire()
        reply = self.turn("कितने बजे?")
        self.assertIn("समाप्त", reply)
        self.assertNotIn("पुष्टि नहीं हो सकी", reply)
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(self.bookings(), 0)
