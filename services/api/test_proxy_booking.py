"""Booking for a relative: the caller is asked for the patient's permission, and a yes to that opens a new booking only."""
import unittest
from unittest.mock import patch

import waitlist
from reception import proxy
from test_demo_call import DemoCase
from test_reception_event import DOB

ASK = "Do you have your mother's permission to make this appointment?"
STAFF = "Would you like me to ask our staff to help?"


class ProxyCase(DemoCase):
    def ask(self, language="en-IN", text="I need an eye appointment for my mother"):
        self.begin(language)
        return self.say(text)

    def answers(self):
        return [tuple(row) for row in self.db.execute("""SELECT data->>'relation', data->>'answer' FROM call_events
            WHERE call_id=%s AND kind='proxy.answered' ORDER BY seq""", (self.call,)).fetchall()]

    def state(self):
        return self.one("SELECT proxy FROM call_runtime WHERE call_id=%s")[0]

    def staff(self):
        return self.one("SELECT count(*) FROM handoffs WHERE call_id=%s")[0]

    def no_record_opened(self):
        self.assertIsNone(self.one("SELECT his_patient FROM calls WHERE id=%s")[0])
        self.assertEqual(self.made(), [])


class ProxyTests(ProxyCase):
    def test_it_is_asked_before_any_detail_and_recorded(self):
        self.assertTrue(self.ask().endswith(ASK), self.last)
        self.assertEqual(self.answers(), [])
        self.assertIn("mobile number", self.say("yes, she has"))
        self.assertEqual(self.answers(), [("mother", "yes")])
        self.assertEqual([one["state"] for one in self.state().values()], ["yes"])
        self.assertIn("Say yes confirm to book", self.identify())
        self.assertEqual(self.made(), [])
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)

    def test_the_caller_is_not_asked_about_themselves(self):
        self.begin()
        self.assertNotIn("permission", self.say("I need an eye appointment"))
        self.assertIn("mobile number", self.last)

    def test_hindi(self):
        for text, yes in (("मुझे अपनी माँ के लिए आँखों के डॉक्टर का अपॉइंटमेंट चाहिए", "हाँ, अनुमति है"),
                          ("mummy ke liye eye doctor ka appointment chahiye", "haan ji")):
            with self.subTest(text):
                reply = self.ask("hi-IN", text)
                self.assertTrue(reply.endswith("क्या आपकी माँ ने यह अपॉइंटमेंट लेने की अनुमति दी है?"), reply)
                self.assertIn("मोबाइल नंबर", self.say(yes))
                self.assertEqual(self.answers(), [("mother", "yes")])

    def test_a_refusal_offers_staff_and_books_nothing(self):
        for language, text, no, yes, line in (
                ("en-IN", "I need an eye appointment for my mother", "no, she doesn't know about it", "yes please", STAFF),
                ("en-IN", "I need an eye appointment for my mother", "no", "yes", STAFF),
                ("hi-IN", "माँ के लिए आँखों के डॉक्टर का अपॉइंटमेंट चाहिए", "नहीं", "हाँ", "क्या मैं हमारे स्टाफ से मदद के लिए कहूँ?")):
            with self.subTest(no):
                self.ask(language, text)
                self.assertTrue(self.say(no).endswith(line), self.last)
                self.assertEqual(self.answers(), [("mother", "no")])
                self.no_record_opened()
                self.assertEqual(self.staff(), 0)
                self.say(yes)
                self.assertEqual(self.staff(), 1)
                self.no_record_opened()

    def test_staff_declined(self):
        self.ask()
        self.say("no")
        self.assertNotIn("staff", self.say("no thanks"))
        self.assertEqual(self.staff(), 0)
        self.no_record_opened()

    def test_an_unclear_answer_is_asked_once_more_then_staff_are_offered(self):
        self.ask()
        self.assertIn("permission", self.say("I think so, maybe"))
        self.assertNotEqual(self.last, ASK)
        self.assertTrue(self.say("not sure").endswith(STAFF), self.last)
        self.assertEqual(self.answers(), [("mother", "unclear")])
        self.no_record_opened()

    def test_a_denial_said_at_any_time_ends_the_booking(self):
        self.ask(text="I need an eye appointment for my mother, but she hasn't given me permission")
        self.assertTrue(self.last.endswith(STAFF), self.last)
        self.no_record_opened()
        self.ask()
        self.identify()
        self.assertTrue(self.say("actually she did not give me permission").endswith(STAFF), self.last)
        self.assertIsNone(self.one("SELECT offered FROM calls WHERE id=%s")[0])
        self.say("yes confirm")
        self.assertEqual(self.made(), [])

    def test_the_yes_to_permission_never_books(self):
        """Even with an offer in the columns, that yes is about something else."""
        self.ask()
        self.identify()
        self.db.execute("UPDATE call_runtime SET proxy='{}' WHERE call_id=%s", (self.call,))
        with patch.object(waitlist, "book", side_effect=AssertionError("wrote")):
            self.assertTrue(self.say("yes confirm").endswith(ASK), self.last)
            self.assertIn("Say yes confirm to book", self.say("yes confirm"))
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)

    def test_only_an_answer_to_the_question_counts(self):
        self.ask()
        self.say("yes", interrupted=True)
        self.assertEqual(self.answers(), [])
        self.assertTrue(self.last.endswith(ASK), self.last)  # asked again, and only the next answer counts
        self.assertIn("mobile number", self.say("yes"))

    def test_a_question_or_a_change_beside_it_keeps_it_open(self):
        self.ask()
        self.assertIn("lobby", self.say("where do I park?"))
        reply = self.say("and after five please")
        self.assertIn("after 5 PM", reply)
        self.assertTrue(reply.endswith(ASK), reply)
        self.assertEqual(self.answers(), [])
        self.assertIn("mobile number", self.say("yes"))

    def test_it_is_asked_for_each_person(self):
        self.ask()
        self.say("yes")
        self.assertIn("your father's permission", self.say("no wait, this one is for my father, with Dr Rao"))
        self.say("yes")
        self.assertEqual(self.answers(), [("mother", "yes"), ("father", "yes")])

    def test_a_visit_that_turns_out_to_be_for_a_relative(self):
        self.begin()
        self.say("Book an appointment with Dr Rao")
        self.say(" ".join(self.phone))
        self.assertIn("your mother's permission", self.say("actually this is for my mother"))
        self.assertIn("mobile number", self.say("yes"))

    def test_it_opens_no_existing_record(self):
        """The patient's own code is still needed, also to hear about a visit that exists."""
        for said in ("check my mother's appointment", "cancel my mother's appointment", "move my mother's appointment",
                     "check my mother's report"):
            with self.subTest(said):
                self.ask()
                self.identify()
                self.say("yes confirm")
                self.assertNotRegex(self.say(said), "Dr |Your next|visit on|cancelled|moved")
                self.begin()  # and also without a booking first
                self.say(said)
                reply = self.identify()
                self.assertIn("six digit code", reply)
                self.assertNotRegex(reply, "Dr |Your next|visit on")

    def test_an_urgent_answer_goes_to_staff(self):
        self.ask()
        self.say("yes but she can't breathe")
        self.assertEqual(self.one("SELECT reason FROM handoffs WHERE call_id=%s")[0], "Urgency or distress")
        self.no_record_opened()


class AnswerTests(unittest.TestCase):
    def test_answers(self):
        for text, answer in {
                "yes": "yes", "Yes, I do.": "yes", "yes she knows": "yes", "she has given me permission": "yes", "she asked me to": "yes",
                "of course": "yes", "haan": "yes", "haan ji unki permission hai": "yes", "हाँ": "yes", "जी हाँ, अनुमति है": "yes",
                "उन्होंने अनुमति दी है": "yes", "yes, and make it Monday": "yes",
                "no": "no", "no she doesn't": "no", "she doesn't know": "no", "not yet": "no", "I haven't asked her": "no",
                "yes but she doesn't know": "no", "yes, I don't have her permission": "no", "nahi": "no", "नहीं, अनुमति नहीं है": "no",
                "unko nahi pata": "no", "without her permission": "no",
                "maybe": None, "I think so": None, "yes, I think so": None, "शायद": None, "why?": None, "Monday": None,
                "do I need permission?": None, "will she get permission": None, "what permission": None, "": None}.items():
            with self.subTest(text):
                self.assertEqual(proxy.answer(text), answer)

    def test_a_denial_without_the_question(self):
        for text in ("my mother hasn't given me permission to book for her", "she did not give me permission", "I don't have her permission",
                     "she doesn't know I am booking", "unhone permission nahi di", "माँ ने अनुमति नहीं दी है"):
            self.assertTrue(proxy.denied(text), text)
        for text in ("no", "I have permission", "she doesn't know which doctor", "do I need permission to park", "nahi, Monday"):
            self.assertFalse(proxy.denied(text), text)


if __name__ == "__main__":
    unittest.main()
