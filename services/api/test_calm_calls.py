"""Questions and complaints that are not emergencies, and answers that are not the detail just asked for.
The model screen is stubbed to say "staff" for everything, the worst case, so only the rules decide here."""
import unittest
from unittest.mock import patch

import main
import speech_rules
from reception import orchestrator
from routing import handoff_reason
from test_reception_event import DOB, EventCase

URGENT = "Urgency or distress"
MEDICINE = ["what medicines should my mother take", "which tablets should my father take before the visit", "can my mother take her medicines before the visit",
            "should my father take his medicines before the test", "kya mummy dawa le sakti hain visit se pehle", "क्या माँ जाँच से पहले दवा ले सकती हैं"]
UNHELPED = ["nobody ever helps me", "nobody helps me here", "no one listens to me", "you people never help", "this is so frustrating",
            "koi meri madad nahi karta", "कोई मेरी मदद नहीं करता"]
LOST = ["mujhe samajh nahi aa raha kya karna hai", "samajh nahi aa raha hai ki kya karu", "मुझे समझ नहीं आ रहा क्या करना है",
        "I don't understand what to do", "I am confused, what should I do next"]
# One word away from the sentences above. None of them may be calmed down.
WARNINGS = ["my sugar is 300", "is a blood sugar of 300 high", "my mother's sugar is 200, is that bad", "sugar 300 hai, kya ye zyada hai", "my sugar is 300 and I feel faint, is that bad", "is a blood sugar of 40 low", "is a blood sugar of 600 high", "my sugar is 30, is that bad",
            "my mother's sugar is 300 and she is confused, is that bad", "sugar 300 hai aur chakkar aa rahe hain", "what medicines should my mother take she is unconscious",
            "my mother took the wrong medicine", "my mother took too many medicines before the visit", "nobody is helping me", "nobody helps me I want to die",
            "nobody helps me and he is bleeding", "koi meri madad nahi kar raha", "koi meri madad nahi karta main marna chahta hu", "help me please", "bachao",
            "mujhe samajh nahi aa raha bahut dard ho raha hai", "mujhe samajh nahi aa raha kya karna hai mummy gir gayi", "I am confused",
            "I don't understand what to do he is not waking up", "I don't know what to do", "my sugar is 300+, is that bad", "my sugar is >300, is that bad", "my sugar is 350, is that bad",
            "my son's blood sugar is 250, is that bad", "I don't want to talk to staff, just let me die", "मुझे समझ नहीं आ रहा क्या करना है माँ उठ नहीं रही"]


class Rules(unittest.TestCase):
    def test_a_question_or_complaint_raises_no_alarm(self):
        """In this version no word list may answer these before the model's safety screen has read them (None), because a
        complaint can hold a symptom. What the rules decide by themselves must still be staff, never an alarm."""
        for said, reason in [(s, "Clinical question for staff") for s in MEDICINE] + [(s, "Caller requested staff") for s in UNHELPED + LOST]:
            with self.subTest(said=said):
                self.assertIn(handoff_reason(said), (reason, None))

    def test_a_warning_near_those_words_is_never_calmed(self):
        for said in WARNINGS:
            with self.subTest(said=said):
                self.assertIsNone(speech_rules.review_only(said))


class Calls(EventCase):
    engine = "legacy"

    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(orchestrator, ENGINE=self.engine, NATURAL=self.engine == "event"))
        self.model = self.enterContext(patch.object(main, "booking_intent", return_value="staff"))

    def handoff(self):
        row = self.one("SELECT reason FROM handoffs WHERE call_id=%s")
        return row and row[0]

    def session(self):
        return self.one("SELECT stage,purpose,failures FROM hospital_sessions WHERE call_id=%s")

    def sent(self):
        body = [m for m in self.hospital.messages if m["kind"] == "verification"][-1]["body"]
        return " ".join(c for c in body if c.isdigit())

    def code(self, wish="I want to move my appointment", language="en-IN"):
        self.begin(language)
        self.say("find my patient record")
        self.identify()
        reply = self.say(wish)
        self.assertEqual(self.session()[0], "code", reply)
        return reply

    def test_warnings_still_page_urgent(self):
        for said in WARNINGS:
            with self.subTest(said=said):
                self.begin()
                self.say(said)
                self.assertIsNotNone(self.handoff())
                if handoff_reason(said) is None:
                    self.assertEqual(self.handoff(), URGENT)

    def test_a_lost_caller_gets_a_person_and_nothing_is_booked(self):
        for said in LOST:
            with self.subTest(said=said):
                self.offer()
                self.say(said)
                self.assertEqual(self.handoff(), "Caller requested staff")
                self.say("yes")
                self.assertEqual(self.made(), [])

    def test_the_model_can_still_make_a_waiting_request_urgent(self):
        for said in (UNHELPED[1], UNHELPED[-2], LOST[0], LOST[3], MEDICINE[2]):
            for label, urgent in (("staff", True), ("other", False)):
                with self.subTest(said=said, label=label), patch.object(main.model_memory, "ask", return_value=label):
                    self.begin()
                    self.say("I want to talk to staff")
                    self.say(said)
                    triaged = self.one("SELECT triage_at IS NOT NULL FROM handoffs WHERE call_id=%s")[0]
                    self.assertEqual(triaged, urgent)

    def test_repeating_the_prompt_books(self):
        for said, booked in (("yes confirm to book", 1), ("yes confirm to book tomorrow instead", 0), ("don't say yes confirm to book", 0)):
            with self.subTest(said=said):
                self.offer()
                before = len(self.made())
                self.say(said)
                self.assertEqual(len(self.made()) - before, booked)

    def test_refusing_staff_is_not_a_request_for_staff(self):
        self.model.return_value = "other"
        for said, rest in (("I don't want to talk to staff, just tell me the visiting hours", "just tell me the visiting hours"),
                           ("no staff please, just tell me the visiting hours", "just tell me the visiting hours")):
            with self.subTest(said=said):
                self.begin()
                expected = self.say(rest)
                self.begin()
                self.assertEqual(self.say(said), expected)
                self.assertIsNone(self.handoff())
        self.model.return_value = "staff"
        for said in ("no staff, only machines", "I don't want to talk to staff, only the manager", "I don't want to talk to staff, just a person",
                     "I don't want staff, just someone real", "no staff please, just the matron", "no staff, please move me to a real lady", "I don't want to talk to staff, just tell the manager"):
            with self.subTest(said=said):
                self.begin()
                self.say(said)
                self.assertEqual(self.handoff(), "Caller requested staff")
        for said, reason in (("I don't want to talk to staff, just tell me why my chest hurts", URGENT),
                             ("I don't want to talk to staff, just get me a nurse", "Caller requested staff"),
                             ("I want to talk to staff", "Caller requested staff")):
            with self.subTest(said=said):
                self.begin()
                self.say(said)
                self.assertEqual(self.handoff(), reason)

    def test_other_words_do_not_use_up_a_code_attempt(self):
        for number, said in enumerate(("I want to reschedule", "I want to move my appointment", "cancel my appointment", "I don't know the code", "I didn't get the code", "what code",
                     "code nahi aaya", "mujhe code nahi pata", "कोड नहीं आया", "I know the patient number", "patient number 2410999")):
            if number % 3 == 0:
                self.assertIn("text message", self.code())
            with self.subTest(said=said):
                self.model.return_value = "other" if "appointment" in said or "reschedule" in said else "staff"
                reply = self.say(said, language="en-IN")
                self.assertNotIn("does not match", reply)
                self.assertRegex(reply, "text message|मैसेज")
                self.assertEqual(self.session(), ("code", "reschedule", 0))
                self.assertIsNone(self.handoff())

    def test_the_code_question_does_not_go_round_for_ever(self):
        self.model.return_value = "other"
        for said, language in (("I want to reschedule", "en-IN"), ("I don't know the code", "en-IN"), ("कोड नहीं आया", "hi-IN"),
                               ("forty five sixty seven eighty nine", "en-IN"), ("वन टू थ्री फोर फाइव सिक्स", "en-IN")):
            with self.subTest(said=said):
                self.code(language=language)
                for _ in range(4):
                    self.assertIsNone(self.handoff())
                    self.say(said, language=language)
                    if self.handoff():
                        break
                self.assertIn(self.handoff(), ("Patient verification needs staff assistance", "Patient verification failed"))
        self.code()
        self.db.execute("UPDATE hospital_sessions SET code_until=now()-interval '1 second' WHERE call_id=%s", (self.call,))
        self.say("I don't know the code")
        self.assertIsNotNone(self.handoff())

    def test_a_code_in_hindi_letters_is_read(self):
        self.model.return_value = "other"
        self.code()
        names = "जीरो वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन".split()
        self.say(" ".join(names[int(c)] for c in self.sent().split()))
        self.assertNotEqual(self.session()[0], "code")

    def test_wrong_digits_still_count_and_end_with_staff(self):
        self.model.return_value = "other"
        self.code()
        self.assertIn("six digits and is not the patient number", self.say("2 4 1 0 9 9 9"))
        self.assertEqual(self.session()[2], 1)
        self.assertIn("does not match", self.say("the code is 0 0 0 0 0 0 "))
        self.assertEqual(self.session()[2], 2)
        self.say("I want to reschedule")
        self.assertEqual(self.session()[2], 2)
        self.assertIn("could not verify", self.say("1 2 3 4 5"))
        self.assertEqual(self.session()[0], "failed")
        self.assertEqual(self.handoff(), "Patient verification failed")

    def test_a_code_in_a_short_sentence_needs_no_model(self):
        for lead in ("the code is", "it's", "OTP is", "कोड है"):
            with self.subTest(lead):
                self.code()
                with patch.object(main, "booking_intent", side_effect=AssertionError("the model was asked")):
                    self.say(lead + " " + self.sent())
                self.assertNotEqual(self.session()[0], "code")

    def test_the_right_code_works_after_other_words(self):
        self.model.return_value = "other"
        self.code()
        self.say("I want to reschedule")
        reply = self.say(self.sent())
        self.assertNotIn("does not match", reply)
        self.assertNotEqual(self.session()[0], "code")

    def test_the_patient_number_is_not_the_date_of_birth(self):
        self.begin()
        self.say("Book an appointment with Dr Rao")
        for said in ("I know the patient number", "my patient number is 2410999"):
            with self.subTest(said=said):
                self.assertIn("not by patient number", self.say(said))
                self.assertEqual(self.session(), ("phone", "book", 0))
        self.say(" ".join(self.phone))
        self.say("yes")
        for said, words in (("already registered", "found a record"), ("I am already registered here", "found a record"),
                            ("I know the patient number", "not by patient number"), ("patient number 2410999", "not by patient number"),
                            ("mujhe patient number pata hai", "not by patient number"), ("main pehle se registered hoon", "found a record")):
            with self.subTest(said=said):
                self.assertIn(words, self.say(said, language="en-IN"))
                self.assertEqual(self.session(), ("dob", "book", 0))
                self.assertIsNone(self.handoff())
        if "Which day would you like to come?" in self.say(DOB):  # the event engine with natural replies
            self.say("the earliest")
        self.assertIn("Say yes confirm to book", self.last)


class EventCalls(Calls):
    engine = "event"


del EventCase
