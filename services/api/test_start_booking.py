"""A symptom and a wish to be seen, in the caller's own words, starts the booking with the department and day they said."""
import os
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import orchestrator
from test_hospital_link import ConnectedCase


class StartBooking(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))

    def preference(self):
        return self.db.execute("""SELECT c.department, k.preferred_date, k.period FROM calls k
            LEFT JOIN clinics c ON c.id=k.clinic WHERE k.id=%s""", (self.call,)).fetchone()

    def say(self, text, screen="clinical"):
        with mock.patch("main.booking_intent", return_value=screen):
            return self.turn(text)

    def test_the_day_they_ask_for_is_kept(self):
        self.new_call(patient=False)
        reply = self.say("My eyes have been blurry since Monday, can I see someone tomorrow morning?")
        self.assertRegex(reply, r"Ophthalmology .*tomorrow at .* AM.*patient ID or registered mobile number")
        self.assertIsNone(self.offered())
        tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
        self.assertEqual(self.preference(), ("Ophthalmology", tomorrow, "morning"))

    def test_how_long_it_has_hurt_is_not_the_day_they_want(self):
        self.new_call(patient=False)
        self.say("My eyes have been blurry since Monday, can I see someone?")
        self.assertIsNone(self.preference()[1])

    def test_someone_already_identified_is_not_asked_for_a_number_again(self):
        self.new_call()
        self.assertNotIn("mobile number", self.say("My eyes are blurry, can I see someone?"))

    def test_ordinary_words_are_not_dates(self):
        for text, left in (("can i come in for friday", "friday"), ("सुबह नौ से दस के बीच दिखाना है", "सुबह")):
            self.assertIn(left, orchestrator.SINCE.sub(" ", text))


if __name__ == "__main__":
    import unittest
    unittest.main()
