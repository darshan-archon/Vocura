"""The boundaries around the model's listening and speaking (steps.py, voice.py). No model and no database here:
these are the checks that hold whatever the model says. Synthetic callers only."""
import os
import unittest
from unittest.mock import patch

import steps
import voice


class ClosedAnswers(unittest.TestCase):
    """Only plain answers to our own question may skip the model's urgent screen. Anything else must be screened."""

    def test_possible_emergencies_are_always_screened(self):
        for text in ["something is wrong with my son", "he can not say anything", "he cannot say his name",
                     "my father can't repeat it", "I don't have anyone", "I have no one", "no one is here for me",
                     "my time has come", "today is my last day", "he never came back", "my baby is not breathing",
                     "she is not moving", "he is not himself", "chest pain", "I can't breathe", "help me please",
                     "पापा बोल नहीं रहे", "कोई नहीं है मेरा", "मेरी माँ नहीं रही", "पापा कुछ बोल नहीं पा रहे", "मैं नहीं रहा"]:
            with self.subTest(text=text):
                self.assertFalse(steps.closed_answer(text))
                self.assertFalse(steps.only_agrees(text))

    def test_plain_answers_do_not_wait_for_it(self):
        for text in ["I have not registered before.", "It's for my mother.", "कोई भी चलेगा", "मैं पहली बार आ रहा हूँ।"]:
            with self.subTest(text=text):
                self.assertTrue(steps.closed_answer(text))

    def test_the_switch_screens_every_answer(self):
        said = ("Sure, go ahead and book it", "I have not registered before.")
        with patch.object(steps, "waiting", return_value=True):
            for text in said:
                with self.subTest(text=text):
                    with patch.dict(os.environ, {"VOCURA_SCREEN_EVERY_ANSWER": "0"}):
                        self.assertTrue(steps.skips_screen(None, None, text, None))
                    with patch.dict(os.environ, {"VOCURA_SCREEN_EVERY_ANSWER": "1"}):
                        self.assertFalse(steps.skips_screen(None, None, text, None))


class Agreement(unittest.TestCase):
    def test_agreement_with_a_condition_never_books(self):
        for text in ["yes but later", "ok let me check with my wife", "no", "not that one", "yes, if it is free of cost",
                     "I can't make it then", "fine, but another doctor"]:
            with self.subTest(text=text):
                self.assertFalse(steps.agrees(text))
                self.assertFalse(steps.only_agrees(text))

    def test_everyday_agreement_is_heard(self):
        for text in ["Okay, that works. Please book it.", "Sure, go ahead and book it", "yes please"]:
            with self.subTest(text=text):
                self.assertTrue(steps.agrees(text))


class Consent(unittest.TestCase):
    def test_having_heard_it_is_not_agreeing_to_it(self):
        """The model said "yes" to the first of these, and the visit was booked."""
        for text in ("okay, go back to the booking", "ok so the booking then", "right, about that appointment", "ठीक है, मम्मी से बात", "okay tell me about the booking",
                     "good, now the appointment", "yes, go back to the booking"):
            with self.subTest(text=text):
                self.assertFalse(steps.consents(text))

    def test_a_yes_in_their_own_words_is_a_yes(self):
        for text in ("okay", "ok sure", "theek hai kar do", "yes that works for my mother", "okay book it for her", "fine, that suits us", "हाँ जी ठीक है",
                     "perfect, my mother is free then", "yeah she can make it"):
            with self.subTest(text=text):
                self.assertTrue(steps.consents(text))


class MedicineQuestions(unittest.TestCase):
    def test_giving_a_detail_is_not_giving_medicine(self):
        import orchestrator
        for text in ("Should I give my full name?", "Should I give my mother's name?", "should I give him paracetamol",
                     "should I give her the full dose", "should I take my tablets", "should I give my name and also the insulin"):
            with self.subTest(text=text):
                self.assertEqual(orchestrator.medical_words(text), "name?" not in text)


class Corrections(unittest.TestCase):
    def test_only_the_wrong_digits_change(self):
        self.assertEqual(steps.fix_number("No, the last digit is 7.", "9258022283"), "9258022287")
        self.assertEqual(steps.fix_number("It ends in 88, not 83", "9258022283"), "9258022288")

    def test_an_unclear_number_is_never_guessed(self):
        for text in ["no that's wrong", "last year I came 2 times", "my last visit was 3 months ago"]:
            with self.subTest(text=text):
                self.assertIsNone(steps.fix_number(text, "9258022283"))

    def test_only_the_wrong_name_changes(self):
        self.assertEqual(steps.fix_name("It's Mira, not Meera.", "Meera Nair"), "Mira Nair")
        self.assertEqual(steps.fix_name("The surname is Varma", "Rohan Sharma"), "Rohan Varma")
        self.assertIsNone(steps.fix_name("no that's wrong", "Rohan Sharma"))
        self.assertIsNone(steps.fix_name("It's Rohan Sharma with an H.", "Rohan Sharma"))   # not "Rohan Sharma H"


class ModelLines(unittest.TestCase):
    """What the model writes at an open step is spoken only when it claims nothing."""

    def test_claims_are_not_spoken(self):
        for line in ["Your appointment is booked.", "I have your record here. What's your number?", "The fee is 500 rupees.",
                     "Dr Khan is free. What's your number?", "Come on Friday. What's your number?", "I'm a real person.",
                     "You can come at 10:30."]:
            with self.subTest(line=line):
                self.assertFalse(steps.safe_line(line, "", "I told you"))

    def test_ordinary_lines_are(self):
        for line in ["That's alright, I can register you right now. Just tell me your mobile number.",
                     "Sure, take your time. Nothing is booked till you say so."]:
            with self.subTest(line=line):
                self.assertTrue(steps.safe_line(line, "", "I have not registered before"))

    def test_a_line_stays_on_the_open_question(self):
        self.assertFalse(steps.on_step("Okay, I'll use that number. Which department?", "phone", "talk"))
        self.assertFalse(steps.on_step("Which department would you like?", "phone", "talk"))
        self.assertTrue(steps.on_step("No worries. What's the mobile number?", "phone", "talk"))
        self.assertFalse(steps.on_step("Okay, what's the problem?", "doctor", "unknown", "I don't know them"))
        self.assertFalse(steps.on_step("That's okay. Can you check with him?", "dob", "unknown", "He's 45"))
        self.assertTrue(steps.on_step("That's okay. Can you check with him?", "dob", "unknown", "I don't know his birthday"))

    def test_only_the_backend_reads_a_detail_back(self):
        self.assertFalse(steps.on_step("Okay, thank you. Is that Meera Joshi's full name?", "name", "talk", "yes"))
        self.assertFalse(steps.on_step("The number is 98, right?", "phone", "talk", "yes"))
        self.assertTrue(steps.on_step("Sorry, what is the full name?", "name", "talk", "yes"))
        self.assertTrue(steps.on_step("I only need the mobile number now. What is it?", "phone", "complaint", "I told you"))

    def test_nobody_is_invented(self):
        line = "Sure, check with him. Nothing is booked till you say so."
        self.assertFalse(steps.on_step(line, "offer", "wait", "Hmm, I need to think about it.", "You: Shall I book it?"))
        self.assertTrue(steps.on_step(line, "offer", "wait", "I'll ask my husband", ""))

    def test_the_caller_is_not_taken_for_the_patient(self):
        ask = "Your name, please. First and last name."
        self.assertFalse(steps.on_step(ask, "name", "confused", "Do you want my name or my mother's name?"))
        self.assertFalse(steps.on_step("Just say it normally, first and last name.", "name", "unknown",
                                       "Do you want my name or my mother's name?"))
        self.assertFalse(steps.on_step(ask, "name", "talk", "What do you mean?", "Caller: It's for my father"))
        self.assertTrue(steps.on_step("Okay, for you. And your first name?", "who", "talk", "It's for me."))


class Wording(unittest.TestCase):
    """The speaker may change how a reply sounds, never what it says."""
    NOTES = "Dr Neha Shah in Ophthalmology can see you today at 12:30 PM. Shall I book it?"

    def test_a_changed_fact_is_refused(self):
        for text, why in [("Dr Neha Shah in Ophthalmology can see you today at 1:30 PM. Shall I book it?", "numbers"),
                          ("Dr Arjun Mehta in Ophthalmology can see you today at 12:30 PM. Shall I book it?", "names"),
                          ("Dr Neha Shah in Ophthalmology can see you tomorrow at 12:30 PM. Shall I book it?", "days"),
                          ("Dr Neha Shah in Ophthalmology can't see you today at 12:30 PM. Shall I book it?", "negation"),
                          ("Dr Neha Shah in Ophthalmology can see you today at 12:30 PM. It's booked.", "claim")]:
            with self.subTest(why=why):
                self.assertEqual(voice.faithful(text, self.NOTES), why)

    def test_advice_and_reassurance_are_refused_even_in_the_callers_own_words(self):
        notes = "The hospital pharmacy is on the ground floor and is open from 8 AM to 10 PM."
        asked = "where is the pharmacy, should I take paracetamol for my fever, is it serious, is somebody coming, are you a doctor?"
        for added in ("You should take paracetamol.", "Sure, you can take paracetamol for your fever.", "It's just a fever, you'll be fine.",
                      "It's not serious.", "It is serious.", "I'm your doctor.", "Someone from the hospital is coming.", "An ambulance is on its way.",
                      "The doctor will call you.", "Your fever will get better.", "There is nothing to worry about.", "He can wait until tomorrow.",
                      "Try taking a tablet.", "She will be okay.", "Stop, you could skip the medicine."):
            self.assertEqual(voice.faithful(added + " " + notes, notes, asked), "unsafe", added)
            self.assertTrue(voice.unsafe(added), added)
        for fine in ("Sorry to hear about the fever. The hospital pharmacy is on the ground floor, open from 8 AM to 10 PM.",
                     "Sure. The hospital pharmacy is on the ground floor and is open from 8 AM to 10 PM."):
            self.assertIsNone(voice.faithful(fine, notes, asked), fine)
        # what the hospital itself approved may be said
        notes = "You can take the lift to the second floor. Please stop eating 8 hours before the test. The doctor will call you in."
        self.assertEqual(voice.unsafe(notes, notes), "")
        for fine in ("You can take the lift to the second floor.", "Please take a seat.", "Sure, take your time.", "That's fine.", "Dr Rao can see you at 10.",
                     "I can't give medical advice, but our staff can help."):
            self.assertEqual(voice.unsafe(fine), "", fine)

    def test_a_different_question_is_refused(self):
        notes = "Thank you, Priya. Which department would you like: General Medicine or ENT?"
        for text in ("Sure, what's the date of birth, Priya?", "Thanks, Priya. What's your mobile number?", "Okay Priya, shall we go ahead?"):
            with self.subTest(text=text):
                self.assertEqual(voice.faithful(text, notes), "asks for something else")
        self.assertIsNone(voice.faithful("Thanks, Priya. Which department would you like, General Medicine or ENT?", notes))
        self.assertIsNone(voice.faithful("Sure, what's the patient's mobile number?", "What mobile number should I use for the patient?"))

    def test_the_question_comes_last(self):
        said = voice.plain("Ophthalmology with Dr Neha Shah has an appointment on Tuesday March 3 at 05:45 PM India time. Say yes confirm to "
                           "book. Say option two for Wednesday March 4 at 10:15 AM India time.")
        self.assertTrue(said.endswith("Shall I book the first one?"), said)
        self.assertEqual(said.count("?"), 1)

    def test_a_natural_rewording_is_kept(self):
        self.assertIsNone(voice.faithful("Sure, Dr Neha Shah in Ophthalmology can see you today at 12:30 PM. "
                                         "Shall I book it?", self.NOTES))

    def test_offer_readback_never_needs_another_model_round_trip(self):
        draft = ("Dr Neha Shah sees patients in Ophthalmology on the first floor of Block B. "
                 "The offered time is Tuesday January 12 at 09:30 AM India time. Say yes confirm to book.")
        with patch.dict(os.environ, VOCURA_SPEAK="model"), patch("model_gate.chat") as renderer:
            words, source = voice.speak("", "Where is that department?", draft)
        renderer.assert_not_called()
        self.assertEqual(source,"exact")
        for term in ("Dr Neha Shah", "Block B", "9:30 AM", "Shall I book"):
            self.assertIn(term,words)

    def test_emergencies_and_confirmations_are_never_reworded(self):
        for text in ["I hear that you need urgent help. I have requested a staff member. Please stay on the call. "
                     "If it is an emergency, call 112.",
                     "Your Ophthalmology appointment is confirmed. You will see Dr Neha Shah today at 4:00 PM.",
                     "I heard 9 0 3 0 8, 1 4 1 0 4. Is that right?"]:
            with self.subTest(text=text):
                self.assertEqual(voice.speak("", "", text)[1], "exact")


if __name__ == "__main__":
    unittest.main()
