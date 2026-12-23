"""A caller who says what is wrong is told who sees it and can go on to a time, in both languages."""
import unittest

import turn_plan

ROWS = [("h-rao", "General Medicine", "Dr Anil Rao", "general", None), ("h-iyer", "General Medicine", "Dr Kavita Iyer", "general", None),
        ("h-singh", "Orthopaedics", "Dr Vikram Singh", "bone", None), ("h-nair", "Orthopaedics", "Dr Priya Nair", "bone", None),
        ("h-bose", "ENT", "Dr Rahul Bose", "ent", None), ("h-verma", "Dermatology", "Dr Sana Verma", "skin", None),
        ("h-das", "Paediatrics", "Dr Ira Das", "child", None)]


def read(text, **context):
    plan = turn_plan.read_words(text, ROWS, context)
    return [(g.kind, g.subject) for g in plan.goals], turn_plan.needs_model(plan)


class ProblemSaid(unittest.TestCase):
    def test_a_plain_complaint_names_the_department(self):
        for text, code in (("my ear hurts", "ent"), ("I have pain in my ear", "ent"), ("मेरे कान में दर्द है", "ent"),
                           ("I have knee pain", "bone"), ("मेरे घुटने में दर्द है", "bone"), ("mere ghutne mein dard hai", "bone"),
                           ("I have an itchy rash", "skin"), ("मुझे बुखार है", "general"), ("I have a fever", "general"),
                           ("मुझे खांसी जुकाम है", "general"), ("बच्चे को बुखार है", "child"), ("मुझे खुजली हो रही है", "skin")):
            with self.subTest(text=text):
                self.assertEqual(read(text), ([("directory", "dept:" + code)], False))

    def test_a_headache_is_left_to_the_booking_question_in_both_languages(self):
        for text in ("I have a headache", "मुझे सिर में दर्द है", "सिर दर्द हो रहा है", "mujhe sar mein dard hai"):
            with self.subTest(text=text):
                self.assertEqual(read(text), ([], False))       # nobody guesses a department from "head"

    def test_anything_added_to_the_complaint_is_not_settled_by_words(self):
        for text in ("मेरे घुटने में बहुत तेज़ दर्द है", "I have knee pain since I fell", "I have severe pain in my ear",
                     "is knee pain serious?", "my chest hurts"):
            with self.subTest(text=text):
                self.assertNotIn("directory", [kind for kind, _ in read(text)[0]])

    def test_a_time_after_the_doctors_asks_who_is_free_then(self):
        for text in ("yes tomorrow morning", "हाँ कल सुबह", "haan kal subah", "tomorrow morning please"):
            with self.subTest(text=text):
                plan = turn_plan.read_words(text, ROWS, {"listed": ["h-singh", "h-nair"]})
                self.assertEqual([(g.kind, g.subject, g.period, bool(g.day)) for g in plan.goals],
                                 [("availability", "dept:bone", "morning", True)])
        for context in ({}, {"listed": ["h-singh", "h-bose"]}, {"listed": ["h-singh"], "workflow": "book"}):
            with self.subTest(context=context):
                self.assertEqual(read("yes tomorrow morning", **context)[0], [])

    def test_a_person_is_a_phrase_away(self):
        import safety
        for text in ("can someone talk to me about it?", "could a nurse speak to me", "I want to talk to someone"):
            with self.subTest(text=text):
                self.assertTrue(safety.wants_a_person(text.lower().rstrip("?")))
        self.assertFalse(safety.wants_a_person("can someone tell me the timings"))

    def test_the_doctor_and_day_just_discussed_carry_on(self):
        about = {"kind": "availability", "day": "2026-12-24", "period": "morning", "clinics": ["h-rao"]}
        for text, last in (("And in the afternoon?", about), ("what about the afternoon?", about),
                           ("और दोपहर में?", {"kind": "info", "subject": "documents"})):
            with self.subTest(text=text):
                goal, = turn_plan.read_words(text, ROWS, {"last": last, "about": about, "listed": ["h-rao", "h-iyer"]}).goals
                self.assertEqual((goal.kind, goal.subject, goal.day, goal.period),
                                 ("availability", "doctor:h-rao", "2026-12-24", "afternoon"))
        goal, = turn_plan.read_words("And that doctor in the afternoon?", ROWS,
                                     {"last": {"kind": "info", "subject": "documents"}, "about": about,
                                      "listed": ["h-rao", "h-iyer"]}).goals
        self.assertEqual((goal.kind, goal.ref, goal.day, goal.period), ("availability", "pronoun", "2026-12-24", "afternoon"))

    def test_with_the_doctor_is_not_bringing_someone(self):
        for text in ("डॉक्टर अनिल राव के साथ अपॉइंटमेंट चाहिए", "dr anil rao ke saath appointment chahiye"):
            with self.subTest(text=text):
                self.assertEqual(read(text)[0], [("book", "appointment")])
        self.assertEqual(read("क्या माँ के साथ आ सकता हूँ?")[0], [("info", "companions")])

    def test_a_price_with_nothing_named_is_the_consultation_fee(self):
        for text in ("how much will it cost?", "how much does the doctor charge?", "कितना खर्चा आएगा?", "कितने पैसे लगेंगे?", "kitna lagega"):
            with self.subTest(text=text):
                self.assertEqual(read(text)[0], [("info", "consultation_fee")])
        self.assertEqual(read("how much will it cost?", last={"kind": "info", "subject": "documents"})[0],
                         [("info", "consultation_fee")])
        self.assertEqual(read("how much is it?", last={"kind": "info", "subject": "parking"})[0], [("info", "parking")])

    def test_a_wish_to_be_seen_is_a_booking_however_it_is_put(self):
        for text in ("I'd like to see Dr Anil Rao tomorrow", "I want to see Dr Rao", "I need to see a skin doctor",
                     "my mother needs to see an eye doctor", "my father wants to see Dr Rao", "I'd like to come in tomorrow",
                     "could you fit me in with Dr Rao tomorrow?", "I wanted to get my eyes checked", "I'd like a checkup",
                     "I'm looking to see an orthopaedic doctor this week", "get me a slot with Dr Rao",
                     "डॉक्टर अनिल राव को कल दिखाना है", "मुझे चेकअप कराना है", "dr rao se milna hai kal"):
            with self.subTest(text=text):
                self.assertIn("book", turn_plan.read_words(text, ROWS, {}).kinds())

    def test_wanting_to_know_or_look_at_something_is_not_a_booking(self):
        for text in ("I'd like to know who Dr Rao is", "I'd like to ask when Dr Rao is free", "Can I see my report?",
                     "I'd like to see the price list", "I want to see where the pharmacy is", "which doctor should I see?",
                     "I am seeing Dr Rao tomorrow", "Dr Rao is my doctor", "my mother prefers Dr Rao"):
            with self.subTest(text=text):
                self.assertNotIn("book", turn_plan.read_words(text, ROWS, {}).kinds())
        self.assertEqual(read("I'd like to know who Dr Rao is")[0], [("directory", "doctor:h-rao")])


if __name__ == "__main__":
    unittest.main()
