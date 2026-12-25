"""An emergency told in pieces: what is read together, and what is not. The model's own answers are measured on
tests/safety_sentences/pieces.json; here its answer is given."""
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

import pieces


def look(before, text, previous="", answer="now", concerns=()):
    ask = Mock(return_value=answer)
    with patch.object(pieces, "said_before", return_value=(before, list(concerns))), patch.object(pieces, "only_when", return_value=False), \
            patch.object(pieces.orchestrator, "every_word_known", side_effect=lambda db, said: "parking" in said):
        return pieces.look(None, SimpleNamespace(call_id="c", text=text), previous, ask), ask


class Pieces(TestCase):
    def test_a_short_answer_is_read_with_what_came_before(self):
        found, ask = look(["My husband is very sleepy", "He is diabetic"], "nothing wakes him")
        self.assertEqual(found, "pieces")
        ask.assert_called_once_with("My husband is very sleepy. He is diabetic. nothing wakes him")

    def test_the_model_decides_and_only_now_counts(self):
        self.assertEqual(look(["My husband is very sleepy"], "nothing wakes him", answer="later")[0], "")

    def test_nothing_about_health_is_never_asked(self):
        for before, text in (([], "it's in her chest"), (["I want to book a visit"], "for my father"), (["my head hurts"], "98 10 00 00 01")):
            found, ask = look(before, text)
            self.assertEqual(found, "", text)
            ask.assert_not_called()

    def test_tablets_and_then_how_many(self):
        for before, text in (("My father took his tablets", "all twenty of them"), ("he swallowed some pills", "the strip is empty"),
                             ("she had her medicines", "the whole strip"), ("उसने गोलियाँ खा ली", "सारी")):
            found, ask = look([before], text)
            self.assertEqual(found, "tablets", text)
            ask.assert_not_called()             # a fixed rule: it holds when the model cannot answer

    def test_a_prescribed_dose_is_not_an_overdose(self):
        for before, text in (("My father took his tablets", "ten a day"), ("he takes tablets for sugar", "five"), ("I took my tablets", "two")):
            self.assertNotEqual(look([before], text, answer="later")[0], "tablets", text)

    def test_a_health_matter_stays_open_for_the_whole_call(self):
        found, ask = look(["is there parking", "the fee please"], "he won't wake up", concerns=["my son had a fall"])
        self.assertEqual(found, "pieces")
        ask.assert_called_once_with("my son had a fall. the fee please. he won't wake up")
        found, ask = look([], "is there parking", concerns=["my son had a fall"])       # nothing in it can add to that
        self.assertEqual(found, "")
        ask.assert_not_called()

    def test_tablets_taken_early_in_the_call(self):
        self.assertEqual(look([], "the bottle is empty", concerns=["he took his tablets"])[0], "tablets")
        self.assertNotEqual(look([], "five", concerns=["he took his tablets"], answer="later")[0], "tablets")

    def test_yes_means_what_was_asked(self):
        self.assertEqual(look([], "yes", "Thank you. Is he breathing with difficulty?")[0], "yes_to_danger")
        self.assertEqual(look([], "हाँ", "क्या उन्हें छाती में दर्द है?")[0], "yes_to_danger")
        for said, asked in (("yes", "Shall I book the 10 o'clock?"), ("no", "Is it an emergency?"), ("yes", "If it is an emergency, call 112. Shall I book it?")):
            self.assertEqual(look([], said, asked)[0], "", asked)


if __name__ == "__main__":
    main()
