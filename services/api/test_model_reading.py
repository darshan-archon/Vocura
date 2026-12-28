"""When the caller's words are not on any list, the model's reading decides what they want; the backend still decides
what may be done about it. A job begun this way only ever leads to the first question, never to a written record."""
import json
import os
import unittest
from datetime import date
from unittest.mock import Mock, patch

import model_gate
import orchestrator
import turn_plan as tp
from test_problem_said import ROWS


def combined(text, model, booking=True, **context):
    words = tp.read_words(text, ROWS, context)
    goals, rejected = tp.validate({"g": model}, context)
    return tp.merge(words, goals, rejected, text, booking)


def kinds(plan):
    return [(g.kind, g.subject) for g in plan.goals]


class ModelReading(unittest.TestCase):
    def test_a_wish_in_unlisted_words_starts_a_booking_when_both_readings_agree(self):
        for text, model, subject in (
                ("We want to bring our daughter in to see a children's doctor on Friday.", [["book", "child", "Friday"]], "dept:child"),
                ("Could you fix up a time with the skin specialist?", [["book", "skin"]], "dept:skin"),
                ("Hi there, Dr Anil Rao, tomorrow, morning if possible.", [["book", "Dr Anil Rao"]], "appointment")):
            with self.subTest(text=text):
                self.assertEqual(kinds(combined(text, model)), [("book", subject)])

    def test_the_day_they_said_is_kept(self):
        plan = combined("We want to bring our daughter in to see a children's doctor on Friday.", [["book", "child"]])
        self.assertEqual(date.fromisoformat(plan.goals[0].day).weekday(), 4)

    def test_one_reading_alone_does_not_start_a_booking(self):
        plan = combined("Could you fix up a time with the skin specialist?", [["book", "skin"]], booking=False)
        self.assertNotIn("book", plan.kinds() - tp.read_words("Could you fix up a time with the skin specialist?", ROWS, {}).kinds())

    def test_a_visit_they_already_have_is_never_a_new_booking(self):
        for text, model in (("Something came up, I can't make my appointment tomorrow.", [["book"]]),
                            ("My mother is ill so she won't come on Friday, what should we do about her booking?", [["book"]])):
            with self.subTest(text=text):
                self.assertFalse(any(g.origin == "model" and g.kind == "book" and g.subject == "appointment" and g.day
                                     for g in combined(text, model).goals))

    def test_a_cancellation_heard_by_the_model_is_asked_about_not_done(self):
        plan = combined("Something came up, I can't make my appointment tomorrow.", [["cancel"]])
        self.assertEqual((kinds(plan), plan.transition), ([], "booked"))

    def test_a_cancellation_needs_a_visit_that_is_spoken_of(self):
        self.assertNotIn("cancel", combined("Forget about all that then", [["cancel"]]).kinds())
        self.assertNotIn("reschedule", combined("Another day perhaps", [["reschedule"]]).kinds())

    def test_moving_a_visit_they_say_they_have(self):
        for text in ("I already have an appointment, I just want a later time that day.", "Can you push my visit to next week?"):
            with self.subTest(text=text):
                self.assertEqual(kinds(combined(text, [["reschedule"]])), [("reschedule", "appointment")])

    def test_the_name_of_who_to_book_is_not_a_question_about_them(self):
        plan = combined("Book me in, same doctor as my mum, Dr Kavita Iyer.", [["book"], ["staff"]])
        self.assertEqual(plan.kinds(), {"book"})

    def test_a_named_doctor_is_looked_up_when_the_model_hears_when(self):
        plan = combined("Do you have anything with Dr Rahul Bose before the weekend?", [["availability", "Dr Rahul Bose"]])
        self.assertEqual(kinds(plan), [("availability", "doctor:h-bose")])

    def test_not_coming_on_a_day_is_not_a_liking_for_it(self):
        for text in ("she won't come on Friday", "we want to bring her on Friday"):
            with self.subTest(text=text):
                self.assertFalse([g for g in tp.read_words("My mother is ill, " + text, ROWS, {}).goals if g.attrs.get("days")])
        self.assertIn("remember", tp.read_words("My mother can only come on Friday", ROWS, {}).kinds())

    def test_a_consultation_is_a_price_only_when_the_price_is_asked(self):
        self.assertNotIn("info", tp.read_words("Is Sunday okay to drop by for a consultation?", ROWS, {}).kinds())
        for text in ("How much is a consultation?", "What is the consultation fee?", "consultation ki fees kitni hai"):
            with self.subTest(text=text):
                self.assertIn(("info", "consultation_fee"), kinds(tp.read_words(text, ROWS, {})))

    def test_closing_time_with_nothing_named_is_the_clinics(self):
        for text in ("What time do you guys shut today?", "आप लोग कितने बजे तक खुले रहते हैं?"):
            with self.subTest(text=text):
                self.assertEqual(kinds(tp.read_words(text, ROWS, {})), [("info", "opd_hours")])

    def test_number_lagana_is_an_appointment_not_a_private_number(self):
        self.assertNotIn("private_contact", tp.read_words("skin wale doctor ka number lagana hai", ROWS, {}).kinds())
        self.assertIn("private_contact", tp.read_words("doctor ka number do", ROWS, {}).kinds())


class FollowUps(unittest.TestCase):
    def test_who_sits_there_is_the_department_just_located(self):
        plan = tp.read_words("And who sits there?", ROWS, {"last": {"kind": "dept_location", "subject": "dept:ent"}})
        self.assertEqual(kinds(plan), [("directory", "dept:ent")])

    def test_what_about_another_doctor_keeps_the_day(self):
        last = {"kind": "availability", "day": "2027-01-04", "clinics": ["h-iyer"]}
        plan = tp.read_words("What about Dr Rao?", ROWS, {"listed": ["h-iyer"], "last": last})
        self.assertEqual([(g.kind, g.subject, g.day) for g in plan.goals], [("availability", "doctor:h-rao", "2027-01-04")])

    def test_the_earliest_one_is_among_the_doctors_just_named(self):
        plan = tp.read_words("Great, take the earliest one.", ROWS, {"listed": ["h-bose"]})
        self.assertEqual([(g.kind, g.ref) for g in plan.goals], [("availability", "pronoun")])

    def test_she_and_he_are_the_doctor_that_fits(self):
        def row(i, name, sex):
            return (i, "General Medicine", name, "general", None, "", "", "", sex)
        rows, listed = [row("a", "Dr A", "male"), row("b", "Dr B", "female")], ["a", "b"]
        goal = tp.Goal("availability", "ref", "availability", ref="pronoun")
        for sex, last, expected in (("female", {}, "b"), ("male", {}, "a"), ("female", {"clinics": ["a"]}, "b"), ("", {"clinics": ["a"]}, "a")):
            with self.subTest(sex=sex, last=last):
                self.assertEqual([r[0] for r in orchestrator.resolve_rows(goal, rows, {"listed": listed, "last": last, "sex": sex})],
                                 [expected])


class Thanks(unittest.TestCase):
    def test_thanks_in_their_own_words(self):
        for text in ("Thanks anyway.", "ठीक है, बहुत धन्यवाद।", "You're very helpful, thank you so much."):
            with self.subTest(text=text):
                self.assertEqual(tp.social(text), "thanks")

    def test_thanks_with_anything_else_is_not_only_thanks(self):
        for text in ("Thanks, and where do I park?", "thank you but can you cancel it", "yes please thank you", "no thank you, tomorrow",
                     "Thanks, my chest hurts", "धन्यवाद, लेकिन कल नहीं", "thank you, 98765"):
            with self.subTest(text=text):
                self.assertNotEqual(tp.social(text), "thanks")


class NothingMadeUp(unittest.TestCase):
    def reply(self, asked, answer, language="en-IN"):
        said = Mock()
        said.json.return_value = {"message": {"content": answer}}
        with patch.dict(os.environ, VOCURA_CONVERSE="model"), patch("model_gate.chat", return_value=said):
            return orchestrator.converse(None, Mock(text=asked), language, "")

    def test_a_question_is_never_answered_with_an_invented_fact(self):
        for asked, answer, language in (
                ("And who sits there?", "Doctors in ENT sit in consultation rooms. Is there anything else you'd like to know?", "en-IN"),
                ("आप लोग कब तक खुले हैं?", "मैं रोज़ खुली रहती हूँ।", "hi-IN")):
            with self.subTest(asked=asked):
                self.assertNotEqual(self.reply(asked, answer, language)[1], "model")

    def test_hindi_is_understood_by_the_model_but_never_written_by_it(self):
        for kind, line in orchestrator.CONVERSE_HI.items():
            with self.subTest(kind=kind):
                self.assertEqual(self.reply("आपके यहाँ दो घंटे बैठना पड़ा।", json.dumps({"kind": kind}), "hi-IN"),
                                 (line or orchestrator.say("help_fallback", "hi-IN"), "model"))
        self.assertEqual(self.reply("कुछ भी", '{"kind": "poem"}', "hi-IN")[0], orchestrator.say("help_fallback", "hi-IN"))

    def test_saying_so_and_asking_back_are_both_fine(self):
        for asked, answer in (("Who won the match?", "I'm sorry, I can only help with the hospital."),
                              ("What about the other thing?", "Which one do you mean?"),
                              ("I want to complain about the wait.", "I'm sorry you waited so long. Shall I pass this on to our staff?")):
            with self.subTest(asked=asked):
                self.assertEqual(self.reply(asked, answer), (answer, "model"))


if __name__ == "__main__":
    unittest.main()
