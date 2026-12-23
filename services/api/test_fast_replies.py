"""Lines with nothing to screen skip the safety model (natural.plain_reply).

Measured on real calls before this change: "Thank you", "11 AM", a spoken mobile number and "Where can I park my car?"
each waited 4 to 11 seconds for the model. Anything with a symptom or worry in it must still be screened."""
from unittest.mock import patch

from hindi import normalize_turn
import natural
from test_escalation import ReceptionApiCase

NOTHING_TO_SCREEN = ["Thank you", "11 AM", "Okay, thank you so much", "9876543210", "tomorrow morning at 10:30",
                     "nine eight seven six five four three two one zero", "धन्यवाद", "ठीक है"]
FACILITY = ["Okay. Where can I park my car?", "Is the pharmacy open on Sunday?", "Is there an ATM inside the hospital?",
            "पार्किंग कहाँ है", "ओपीडी का समय क्या है", "canteen kahan hai", "where is the toilet"]
MUST_SCREEN = ["where do i go for chest pain", "what should i take for fever", "my mother fell near the parking",
               "is the pharmacy open i feel dizzy", "thank you my child is not breathing well", "what medicine should i take",
               "I have a headache", "where is the toilet, I am bleeding", "my stomach hurts", "can i park near emergency",
               "मेरे सीने में दर्द है", "pet mein dard hai"]


class FastReplyTests(ReceptionApiCase):
    def test_the_vocabularies_take_only_lines_without_free_speech(self):
        for line in NOTHING_TO_SCREEN:
            self.assertTrue(natural.plain_reply(normalize_turn(line)), line)
        for line in FACILITY:
            self.assertTrue(natural.facility_question(normalize_turn(line)), line)
        for line in MUST_SCREEN:
            words = normalize_turn(line)
            self.assertFalse(natural.plain_reply(words) or natural.facility_question(words), line)

    def test_these_lines_do_not_wait_for_the_safety_model(self):
        self.intent.side_effect = AssertionError("the safety model was asked")
        for line in NOTHING_TO_SCREEN:
            with self.subTest(line=line):
                self.assertIsInstance(self.turn(line), str)
        self.assertEqual(self.intent.call_count, 0)

    def test_a_facility_question_is_screened_and_then_answered(self):
        # "I took too many sleeping pills, where is the pharmacy?" once got directions. Every sentence is screened now.
        self.intent.return_value = "other"
        pick = self.enterContext(patch("knowledge.pick", return_value=1))  # the guide still chooses a passage
        for line in FACILITY:
            with self.subTest(line=line):
                self.intent.reset_mock()
                self.assertNotIn("112", self.turn(line))
                self.intent.assert_called()
        self.assertTrue(pick.called)

    def test_a_worry_still_reaches_the_safety_model(self):
        self.intent.return_value = "staff"
        self.turn("is the pharmacy open i feel dizzy")
        self.assertEqual(self.intent.call_count, 1)
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
