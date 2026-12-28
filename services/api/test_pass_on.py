"""A caller tells the hospital something: a complaint, thanks, a lost thing. "Shall I pass it on?" and a yes must do it."""
import os
from unittest.mock import patch

import model_gate
import pass_on
from hindi import localize
from test_hospital_link import ConnectedCase

GUARD = "Your parking guard shouted at my son."


class PassOn(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_CONVERSE="model", VOCURA_SPEAK="off"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no other model in this test")))
        self.kind = self.enterContext(patch("pass_on.sort", return_value="complaint"))
        self.words = self.enterContext(patch("orchestrator.converse", return_value=(
            "I'm sorry. Would you like me to pass this on to our staff?", "model")))
        self.intent.return_value = "other"
        self.db.execute("UPDATE calls SET closed_at=now() WHERE closed_at IS NULL")
        self.new_call()

    def listed(self):
        return self.db.execute("SELECT phone, reason, state FROM callback_requests WHERE call_id=%s", (self.call,)).fetchall()

    def test_a_yes_takes_a_number_and_leaves_what_was_said_for_staff(self):
        self.assertIn("pass this on", self.turn(GUARD))          # not the way to the car park
        self.assertEqual(self.listed(), [])                      # nothing until they agree
        self.assertTrue(self.turn("Yes please.").endswith(pass_on.ASK_NUMBER))
        self.assertIn("I heard 9 8 2 0 0, 1 1 1 2 2.", self.turn("98200 11122"))
        self.assertEqual(self.listed(), [("9820011122", GUARD, "queued")])
        self.turn("sorry, it is 98200 11123")                    # put right after the read-back
        self.assertEqual(self.listed(), [("9820011123", GUARD, "queued")])

    def test_a_phone_caller_is_not_asked_for_the_number_they_are_calling_from(self):
        self.db.execute("UPDATE calls SET channel='phone', line_number='9820011144' WHERE id=%s", (self.call,))
        self.turn(GUARD)
        said = self.turn("yes")
        self.assertIn("on the number you are calling from", said)
        self.assertNotIn(pass_on.ASK_NUMBER, said)
        self.assertRegex(localize(said), "जिस नंबर से बात कर रहे हैं")
        self.assertEqual(self.listed(), [("9820011144", GUARD, "queued")])
        self.turn("actually call me on 98200 11123")             # another number is still taken
        self.assertEqual(self.listed(), [("9820011123", GUARD, "queued")])

    def test_the_number_is_hidden_in_the_transcript(self):
        for said in (GUARD, "yes", "98200 11122"):
            self.turn(said)
        said = self.db.execute("SELECT string_agg(said, ' ') FROM turns WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertNotIn("98200", said)
        self.assertNotIn("11122", said.replace(" ", ""))

    def test_a_no_leaves_nothing(self):
        self.turn(GUARD)
        self.assertIn("No problem", self.turn("No, it's fine."))
        self.assertEqual(self.listed(), [])

    def test_no_number_still_reaches_staff_and_is_not_asked_for_again(self):
        for refusal in ("I'd rather not give my number", "no"):
            with self.subTest(refusal=refusal):
                self.new_call()
                self.turn(GUARD)
                self.turn("yes")
                self.assertIn("without a number", self.turn(refusal))
                self.assertEqual(self.listed(), [(None, GUARD, "queued")])

    def test_half_a_number_is_asked_for_once_more_only(self):
        self.turn(GUARD)
        self.turn("yes")
        self.assertIn("all ten digits", self.turn("98200"))
        self.assertIn("without a number", self.turn("98200"))
        self.assertEqual(len(self.listed()), 1)

    def test_thanks_never_asks_for_a_number(self):
        self.kind.return_value = "praise"
        self.words.return_value = ("That's lovely. How can I help?", "model")       # a reply that forgot to offer
        self.assertTrue(self.turn("I want to thank the doctor who treated my mother.").endswith(pass_on.SHALL_I))
        self.assertIn("passed it on", self.turn("yes"))
        self.assertEqual(self.listed()[0][0], None)

    def test_an_offer_to_speak_to_someone_brings_a_person(self):
        self.words.return_value = ("I understand. Would you like to speak to someone about this?", "model")
        self.turn("I was charged twice last month and I am not happy.")
        self.assertIn("staff", self.turn("yes"))
        self.assertIsNotNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_a_question_or_another_kind_goes_the_ordinary_way(self):
        self.assertIn("parking", self.turn("Where is the parking?").lower())
        self.kind.assert_not_called()
        self.kind.return_value = "other"
        self.assertNotIn("pass this on", self.turn("I parked near the parking lot last week."))

    def test_a_question_instead_of_a_number_is_answered(self):
        self.turn(GUARD)
        self.turn("yes")
        self.assertIn("4 to 6", self.turn("What are the visiting hours?"))
        self.assertEqual(self.listed(), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
