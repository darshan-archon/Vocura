"""Booking for a relative: the caller is asked for the patient's permission, and a yes to that opens a new booking only."""
import unittest
from datetime import datetime, time
from unittest.mock import patch

import hospital_link
import waitlist
from reception import proxy
from test_demo_call import DemoCase, said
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


class NoButYesTests(unittest.TestCase):
    """"No, she HAS given it" corrects the desk. A real refusal must never turn into a yes."""

    def test_a_correction_is_a_yes(self):
        for text in ("No, my mother has given me permission to make the appointment.", "no she has given permission",
                     "No no, she gave me permission", "No, I have her permission", "my mother has given me permission",
                     "नहीं, माँ ने अनुमति दी है", "nahi, mummy ne permission di hai"):
            with self.subTest(text):
                self.assertEqual(proxy.answer(text), "yes")
                self.assertTrue(proxy.says_so(text))
                self.assertFalse(proxy.denied(text))

    def test_a_refusal_stays_a_no(self):
        for text in ("no", "No, she has not given me permission", "no permission given", "No, I have no permission",
                     "No, I don't have permission", "no she hasn't given permission", "no one has given me permission",
                     "nobody has given me permission", "no, she never gave permission", "no permission has been given",
                     "No, my brother has given permission, not my mother", "नहीं, अनुमति नहीं दी है", "नहीं दी है", "nahi di hai permission",
                     "permission nahi di hai", "no, she has refused permission", "neither has given me permission"):
            with self.subTest(text):
                self.assertNotEqual(proxy.answer(text), "yes")
                self.assertFalse(proxy.says_so(text))

    def test_a_doubt_is_no_yes(self):
        for text in ("no, I think she has given permission", "no, she will give me permission later", "no, has she given permission?",
                     "no, if she has given permission", "no, she had given permission but took it back"):
            with self.subTest(text):
                self.assertNotEqual(proxy.answer(text), "yes")


class HindiYesTests(unittest.TestCase):
    def test_a_clear_yes(self):
        import natural
        for text in ("हाँ पक्का कर दीजिए", "हां पक्का कर दो", "जी हाँ पक्का कीजिए", "हाँ पुष्टि कर दीजिए", "पक्का कर दीजिए", "haan pakka karein", "haan ji confirm kar do"):
            with self.subTest(text):
                self.assertEqual(natural.offer_reply(text), "yes confirm")

    def test_everything_else_books_nothing(self):
        import natural
        for text in ("नहीं पक्का मत कीजिए", "पक्का नहीं है", "हाँ पक्का मत कीजिए", "हाँ लेकिन पक्का मत कर दीजिए", "क्या पक्का है", "पक्का", "हाँ पक्का कर दीजिए मंगलवार को",
                     "haan pakka mat karo", "pakka nahi", "kya pakka karein", "haan pakka kar do lekin kal", "अभी पक्का नहीं कर सकता"):
            with self.subTest(text):
                self.assertNotEqual(natural.offer_reply(text), "yes confirm")


class NewPersonTests(ProxyCase):
    """Somebody the hospital has never seen: registered, offered, the day changed, and booked once."""

    def register(self, name="Amy", born="the third of May two thousand and fifteen"):
        self.assertIn("mobile number", self.last)
        self.say(" ".join(self.phone))
        self.assertIn("full name", self.say("yes"))
        self.assertIn(name, self.say(name))
        self.assertIn("date of birth", self.say("yes"))
        self.assertIn("date of birth as 3 May 2015", self.say(born))
        return self.say("yes")

    def arrive(self, text, relative=False):
        self.begin(known=False)
        self.say(text)
        if relative:
            self.assertIn("permission", self.last)
            self.say("yes")
        return self.register()

    def booked(self, day=None):
        self.assertIn("is confirmed", self.say("yes confirm"), self.last)
        self.assertEqual(len(self.made()), 1)
        if day:
            self.assertEqual(self.made()[0]["starts"].date(), day)

    def test_themselves(self):
        self.assertIn("Which day would you like to come?", self.arrive("I need an eye appointment"))
        self.assertIn("Say yes confirm to book", self.say("Tuesday"))
        self.booked()

    def test_the_request_is_heard_beside_a_question_without_a_full_stop(self):
        # Speech recognition left it out in a real call on 26 December.
        day = self.next(3)
        self.begin(known=False)
        reply = self.say(f"I need an eye appointment for my mother after five on {day:%A} the {day.day}th of {day:%B} is parking free")
        self.assertIn("arking", reply)
        self.assertIn("permission", reply)
        self.say("yes")
        offer = self.register("Shyam Sundar")
        self.assertIn("Say yes confirm to book", offer)
        self.assertNotIn("Which doctor", offer)
        starts = self.one("SELECT offered FROM calls WHERE id=%s")[0]
        self.assertEqual((starts.date(), starts.hour >= 17), (day, True))
        self.booked(day)

    def test_where_the_break_is(self):
        from reception import extract
        for text, want in {
                "I need an eye appointment on Wednesday is parking free": "I need an eye appointment on Wednesday. is parking free",
                "I want to book an appointment what documents should I bring": "I want to book an appointment. what documents should I bring",
                "is parking free I need an eye appointment on Monday": "is parking free? I need an eye appointment on Monday",
                "mujhe eye appointment chahiye parking free hai kya": "mujhe eye appointment chahiye. parking free hai kya",
                "मुझे आँखों का अपॉइंटमेंट चाहिए पार्किंग फ्री है क्या": "मुझे आँखों का अपॉइंटमेंट चाहिए. पार्किंग फ्री है क्या"}.items():
            with self.subTest(text):
                self.assertEqual(extract.split_run_on(text), want)
        for text in ("I need an eye appointment on Wednesday. Is parking free?", "is parking free", "I need an eye appointment which is on Monday",
                     "what documents do I need for the appointment", "I want to know what documents I need", "yes", "Shyam Sundar",
                     "I need an appointment is Dr Shah free on Wednesday", "मुझे कल अपॉइंटमेंट चाहिए आँखों का"):
            with self.subTest(text):
                self.assertEqual(extract.split_run_on(text), text)

    def test_the_department_is_chosen_after_registering_and_the_day_changed(self):
        reply = self.arrive("I need to book an appointment for my daughter", relative=True)
        self.assertIn("epartment", reply)
        day, other = self.next(1), self.next(3)
        self.assertIn("Say yes confirm to book", self.say("Eye clinic but I want an appointment on the next Monday."))
        self.assertIn("Say yes confirm to book", self.say("No, no, can we make it Wednesday?"))
        self.assertIn(self.one("SELECT offered FROM calls WHERE id=%s")[0].isoweekday(), (3,))
        self.booked()

    def test_the_request_survives_lost_words(self):
        self.arrive("I need to book an appointment for my daughter", relative=True)
        self.say("Eye clinic on Monday")
        for text in ("No, no, can we make it Wednesday?", "Yes, go back to the risk quest.", "Wednesday 10 a.m.", "Did I drop something?",
                     "Another option.", "And that the"):
            with self.subTest(text):
                self.assertNotIn(self.say(text), ("How can I help you today?", "Would you like to go back to your request?"))
                self.assertEqual(self.made(), [])
                self.assertEqual(self.staff(), 0)
        if "Say yes confirm to book" not in self.last:
            self.assertIn("Say yes confirm to book", self.say("Wednesday please"))
        self.booked()

    def test_the_owner_said_no_but_meant_yes(self):
        self.ask()
        self.say("Um")
        self.assertTrue(self.say("E-E-E-E-E").endswith(STAFF), self.last)
        self.assertIn("mobile number", self.say("No, my mother has given me permission to make the appointment."))
        self.assertEqual(self.answers()[-1], ("mother", "yes"))
        self.assertIn("Say yes confirm to book", self.identify())

    def test_hindi(self):
        self.begin("hi-IN", known=False)
        self.say("मुझे आँखों के डॉक्टर का अपॉइंटमेंट चाहिए")
        self.say(" ".join(self.phone)); self.say("हाँ"); self.say("अमित शर्मा"); self.say("हाँ")
        self.assertIn("3 मई 2000", self.say("तीन मई दो हज़ार"))
        self.assertIn("आप किस दिन आना चाहेंगे?", self.say("हाँ"))
        self.say("बुधवार")
        self.assertIsNotNone(self.one("SELECT offered FROM calls WHERE id=%s")[0], self.last)
        self.say("हाँ, पक्का कर दीजिए")
        self.assertEqual(len(self.made()), 1, self.last)


if __name__ == "__main__":
    unittest.main()


class DayTests(ProxyCase):
    """The day is asked before any time is offered, and nothing is offered later than two weeks ahead."""
    ASK = "Which day would you like to come? I can book up to two weeks ahead, until "

    def arrive(self, text="I need an eye appointment"):
        self.begin()
        self.say(text)
        return self.identify(day=None)

    def slot(self):
        return self.one("SELECT offered FROM calls WHERE id=%s")[0]

    def test_no_time_is_offered_before_the_day(self):
        self.assertIn(self.ASK, self.arrive())
        self.assertIsNone(self.slot())
        self.assertIn("Say yes confirm to book", self.say("Wednesday"))
        self.assertEqual(self.slot().date(), self.next(3, after=1))
        self.assertNotIn("ption two", self.last)
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)

    def test_a_day_already_said_is_not_asked_again(self):
        self.assertNotIn(self.ASK, self.arrive(f"I need an eye appointment on {said(self.next(3))}"))
        self.assertEqual(self.slot().date(), self.next(3))

    def test_the_earliest_needs_no_day(self):
        for text in ("I need the earliest eye appointment", "Book the next available eye appointment"):
            with self.subTest(text):
                self.assertNotIn(self.ASK, self.arrive(text))
                self.assertIsNotNone(self.slot())
        for text in ("any day is fine", "the earliest", "you choose", "as soon as possible"):
            with self.subTest(text):
                self.arrive()
                self.assertIn("Say yes confirm to book", self.say(text))

    def test_a_yes_is_no_day_and_books_nothing(self):
        self.arrive()
        self.assertIn("Which day", self.say("yes"))
        self.say("yes confirm")
        self.assertEqual(self.made(), [])

    def test_unclear_twice_gets_the_first_free_time(self):
        self.arrive()
        self.assertIn("Which day should I look at?", self.say("And that the"))
        self.assertIn("I will take the first free time.", self.say("Center D.A.M."))
        self.assertIsNotNone(self.slot())
        self.assertEqual(self.made(), [])

    def test_two_weeks_is_the_limit(self):
        last, beyond = self.day(14), self.day(15)
        for number, day in ((900001, last), (900002, beyond), (900003, self.day(20))):
            for doctor in (1, 2, 3):
                self.hospital.slots[number * 10 + doctor] = {"id": number * 10 + doctor, "doctor_id": doctor, "status": "open",
                                                             "starts": datetime.combine(day, time(15, 45))}
        hospital_link.step(full=True)
        self.arrive()
        self.assertIn("only up to two weeks ahead", self.say(f"on {said(beyond)}"))
        self.assertIsNone(self.slot())
        self.assertIn("only up to two weeks ahead", self.say(f"what about {said(self.day(20))}"))
        self.say("yes confirm")
        self.assertEqual(self.made(), [])
        self.assertIn("Say yes confirm to book", self.say(f"{said(last)} after 3 pm"))
        self.assertEqual(self.slot(), datetime.combine(last, time(15, 45)))

    def test_the_exact_hour(self):
        self.arrive()
        day = self.next(3, after=1)
        for text, clock in (("Wednesday 10 a.m.", time(10)), ("at 11 am", time(11)), ("10:30 am please", time(10, 30))):
            with self.subTest(text):
                self.say(text)
                self.assertEqual(self.slot(), datetime.combine(day, clock))
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(self.made()[0]["starts"], datetime.combine(day, time(10, 30)))

    def test_free_days_are_named(self):
        self.arrive()
        self.assertIn("The next days with free times in Ophthalmology are", self.say("Which days are free?"))
        self.assertTrue(self.last.endswith("or say the earliest."))
        self.assertIsNone(self.slot())

    def test_another_option_is_the_next_time(self):
        self.arrive()
        self.say("Wednesday")
        first = self.slot()
        self.say("Another option.")
        second = self.slot()
        self.assertGreater(second, first)
        self.say("And that the")  # a garbled word keeps the time, but the yes must follow the offer
        self.assertEqual(self.slot(), second)
        self.assertEqual(self.made(), [])

    def test_a_question_beside_it_keeps_the_day_question(self):
        self.arrive()
        self.assertRegex(self.say("Where is the pharmacy?"), "pharmacy.*Which day")


class PlainTests(ProxyCase):
    natural = False

    def test_plain_replies_are_as_before(self):
        self.begin()
        self.say("I need an eye appointment")
        self.assertIn("Say yes confirm to book", self.identify(day=None))


class HourTests(unittest.TestCase):
    def test_an_hour_to_look_for(self):
        from reception import extract
        for text, clock in (("Wednesday 10 a.m.", "10:00"), ("at ten", "10:00"), ("11 baje", "11:00"), ("सुबह 10 बजे", "10:00"), ("at 5", "17:00"),
                            ("before 10 am", None), ("not at 10 am", None), ("after 10 am", None), ("10 baje ke baad", None),
                            ("98765 43210", None), ("I am 45", None), ("at 98 76", None)):
            with self.subTest(text):
                self.assertEqual(extract.exact_hour(text), clock)
