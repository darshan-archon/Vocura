"""One word that may be misheard is asked about. Everything that sounds like an emergency still calls staff at once."""
import unittest
from unittest.mock import patch

import main
import one_word
from test_reception_event import EventCase

EN, HI = one_word.ENDS


class OneWordCase(EventCase):
    natural = True

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(main, "booking_intent", return_value="staff"))  # the model is worried by everything

    def reason(self):
        row = self.one("SELECT reason FROM handoffs WHERE call_id=%s")
        return row and row[0]

    def asked(self, word="blood."):
        self.begin()
        self.assertTrue(self.say(word).endswith(EN), self.last)
        self.assertIsNone(self.reason())


class OneWordTests(OneWordCase):
    def test_it_is_asked_and_a_no_goes_on(self):
        for no in ("no", "No.", "it's not an emergency", "nahi", "no no"):
            with self.subTest(no):
                self.asked()
                self.assertEqual(self.say(no), "All right. How can I help you today?")
                self.assertIsNone(self.reason())

    def test_everything_but_a_clear_no_calls_staff(self):
        for text in ("yes", "haan", "what?", "I don't know", "blood", "maybe not", "no one is breathing", "not now", "no she is dying",
                     "yes confirm", "hello", "no... I mean yes"):
            with self.subTest(text):
                self.asked()
                self.assertRegex(self.say(text), "112")
                self.assertEqual(self.reason(), "Urgency or distress")

    def test_what_follows_a_no_is_screened_too(self):
        self.asked()
        self.say("No, but my father has fainted")
        self.assertEqual(self.reason(), "Urgency or distress")
        self.asked()
        self.say("No, he feels strange and cold")  # only the model hears this one
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_a_real_warning_is_never_asked_about(self):
        for text in ("she is bleeding", "blood everywhere", "there is blood", "he can't breathe", "chest pain", "help", "emergency", "ambulance",
                     "unconscious", "choking", "khoon nikal raha hai", "सीने में दर्द", "बचाओ", "bachao", "stroke", "dying"):
            with self.subTest(text):
                self.begin()
                self.assertFalse(self.say(text).endswith(one_word.ENDS), self.last)
                self.assertIsNotNone(self.reason())

    def test_hindi(self):
        self.begin("hi-IN")
        self.assertTrue(self.say("खून").endswith(HI), self.last)
        self.assertTrue(self.say("नहीं").startswith("ठीक है।"), self.last)
        self.assertIsNone(self.reason())
        self.say("खून")
        self.say("हाँ")
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_silence_calls_staff(self):
        self.asked()
        one_word.sweep(main.request_handoff)
        self.assertIsNone(self.reason())  # still time to answer
        with patch.object(one_word, "WAIT", 0):
            one_word.sweep(main.request_handoff)
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_an_answered_question_is_not_swept(self):
        self.asked()
        self.say("no")
        with patch.object(one_word, "WAIT", 0):
            one_word.sweep(main.request_handoff)
        self.assertIsNone(self.reason())

    def test_hanging_up_leaves_staff_a_record(self):
        self.asked()
        main.close_locked(self.db, self.call)
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_a_booking_goes_on_after_a_no_and_is_never_booked_by_it(self):
        with patch.object(main, "booking_intent", return_value="other"):
            self.offer()
        slot = self.one("SELECT offered FROM calls WHERE id=%s")[0]
        self.assertTrue(self.say("blood").endswith(EN), self.last)
        self.assertIn("Say yes confirm to book", self.say("no"))
        self.assertEqual(self.one("SELECT offered FROM calls WHERE id=%s")[0], slot)
        self.assertEqual(self.made(), [])
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)
        with patch.object(main, "booking_intent", return_value="other"):
            self.offer()
        self.say("blood")
        self.say("yes")  # an emergency, not a booking
        self.assertEqual(self.made()[1:], [])
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_a_wish_after_the_no_is_kept(self):
        self.asked()
        with patch.object(main, "booking_intent", return_value="book"):
            self.assertRegex(self.say("No, I want an appointment with Dr Rao"), "mobile number")
        self.assertIsNone(self.reason())
        self.assertEqual(self.memory()[1]["s1"][1][0]["preferences"]["doctor"]["value"], "h-rao")

    def test_the_question_stands_alone_while_permission_is_open(self):
        with patch.object(main, "booking_intent", return_value="other"):
            self.begin()
            self.assertIn("permission", self.say("Book an appointment with Dr Rao for my mother"))
        self.assertTrue(self.say("blood").endswith(EN), self.last)
        self.assertIn("permission", self.say("no"))
        self.assertIsNone(self.reason())

    def test_an_identity_question_comes_back(self):
        with patch.object(main, "booking_intent", return_value="other"):
            self.begin()
            self.say("Book an appointment with Dr Rao")
        self.say("blood")
        self.assertRegex(self.say("no"), "^All right.*mobile number")


class LegacyTests(OneWordCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(main.orchestrator, "ENGINE", "legacy"))

    def test_the_old_engine_asks_too(self):
        self.asked()
        self.assertEqual(self.say("no"), "All right. How can I help you today?")
        self.asked()
        self.say("yes")
        self.assertEqual(self.reason(), "Urgency or distress")
