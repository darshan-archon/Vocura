"""What went wrong in the owner's calls of 26 December 2026, with invented details."""
from unittest.mock import patch
from uuid import uuid4

import doctor_choice
import main
import speech_rules
import triage
from reception import extract
from test_demo_call import DemoCase, said
from test_reception_event import DOB


class RealCallCase(DemoCase):
    def offered(self):
        return self.one("SELECT clinic, offered FROM calls WHERE id=%s")

    def eyes(self, text="I need an eye appointment"):
        self.begin()
        self.say(text)
        return self.identify(day=None)


class DoctorNameTests(RealCallCase):
    def test_a_title_that_was_written_wrong(self):
        for text in ("डॉटर नेहा शाह", "डॉक्टर् नेहा शाह", "डाक्टर नेहा शाह"):
            with self.subTest(text):
                self.eyes()
                self.say(text)
                self.say("the earliest")
                self.assertIn("Dr Neha Shah", self.last)

    def test_a_daughter_stays_a_daughter(self):
        for text in ("मेरी डॉटर नेहा शाह", "मेरी डॉटर को दिखाना है", "डॉटर को बुखार है", "my daughter Neha"):
            self.assertEqual(extract.titled(self.db, text), text)

    def test_a_name_that_sounds_alike_is_asked_about(self):
        for text in ("Dr. Nihasha", "डॉटर निहासा", "Doctor Neha Sha"):
            with self.subTest(text):
                self.eyes()
                self.assertEqual(self.say(text), "Did you mean Dr Neha Shah?")
                self.assertEqual(self.made(), [])
                self.say("yes")
                self.assertNotIn("confirmed", self.last)
                self.say("the earliest")
                self.assertIn("Dr Neha Shah", self.last)
                self.assertEqual(self.made(), [])

    def test_a_no_does_not_choose(self):
        self.eyes()
        self.say("Dr. Nihasha")
        self.say("no")
        self.assertNotIn("Neha", str(self.memory()))

    def test_other_names_are_not_guessed(self):
        for text in ("Dr Banerjee", "Dr Kumar", "Dr Who", "doctor please", "Dr Anil Rao", "Nihasha"):
            with self.subTest(text):
                self.assertIsNone(extract.sounds_like(self.db, text))


class OnlyDoctorTests(RealCallCase):
    def general(self):
        self.eyes()
        self.db.execute("UPDATE clinics SET active=false WHERE id='h-iyer'")
        self.addCleanup(lambda: self.db.execute("UPDATE clinics SET active=true WHERE id='h-iyer'"))
        self.say("General medicine")
        self.say("the earliest")

    def test_the_only_doctor_is_not_repeated_for_ever(self):
        self.general()
        self.assertIn("Dr Anil Rao", self.last)
        self.assertIn("only doctor in General Medicine", self.say("another doctor"))
        self.assertNotIn("only doctor", self.say("Thank you."))
        self.assertIn("Dr Neha Shah", self.say("डॉक्टर् नेहा शाह"))

    def test_a_yes_to_the_only_doctor_is_an_offer_and_no_booking(self):
        self.general()
        self.say("another doctor")
        self.say("yes")
        self.assertIn("Dr Anil Rao", self.last)
        self.assertIn("Say yes confirm to book", self.last)
        self.assertEqual(self.made(), [])


class NotKnownTests(RealCallCase):
    def test_a_wish_for_a_lady_doctor_is_answered(self):
        for text, known in (("A lady doctor please.", "whether a doctor is a woman or a man"),
                            ("I want a female doctor on Monday", "whether a doctor is a woman or a man")):
            with self.subTest(text):
                self.eyes()
                self.assertIn(known, self.say(text))
                self.assertEqual("Say yes confirm" in self.last, "Monday" in text, self.last)
                self.assertEqual(self.made(), [])
        self.assertIn(known, self.say("is there a lady doctor please"))
        self.assertIn("Say yes confirm to book", self.say("yes confirm"))  # not booked: the offer is read out again first
        self.begin("hi-IN")
        self.say("मुझे आँखों के डॉक्टर को दिखाना है")
        self.assertIn("यह जानकारी मेरे पास नहीं है", self.say("महिला डॉक्टर चाहिए"))
        self.assertIn("मोबाइल", self.last)
        self.assertEqual(self.made(), [])

    def test_a_forgotten_number(self):
        for text, known in (("I don't remember which number I gave.", "the number the patient uses now"),
                            ("मुझे याद नहीं कौन सा नंबर दिया था।", "अभी का नंबर"), ("yaad nahi kaun sa number diya tha", "uses now|अभी का नंबर")):
            with self.subTest(text):
                self.begin("hi-IN" if "याद" in text else "en-IN")
                self.say("आँखों के लिए अपॉइंटमेंट चाहिए" if "याद" in text else "I need an eye appointment")
                self.assertRegex(self.say(text), known)


class AfterBookingTests(RealCallCase):
    def test_is_it_booked(self):
        self.eyes()
        self.say("the earliest")
        for text in ("did that go through?", "Is it booked?", "am I all set?"):
            self.assertNotIn("is confirmed", self.say(text), text)  # an offer is no booking
        self.assertEqual(self.made(), [])
        self.say("the earliest")
        self.say("yes confirm")
        for text in ("did that go through?", "Is it booked?", "So, is my appointment confirmed now?", "ho gaya kya"):
            with self.subTest(text):
                self.assertRegex(self.say(text), "is confirmed|पुष्टि")
        self.assertEqual(len(self.made()), 1)

    def test_is_it_booked_in_hindi(self):
        self.begin("hi-IN")
        self.say("आँखों के लिए अपॉइंटमेंट चाहिए")
        self.identify(day=None)
        self.say("सबसे पहला समय")
        self.say("हाँ, पक्का कर दीजिए")
        self.assertEqual(len(self.made()), 1, self.last)
        for text in ("क्या अपॉइंटमेंट बुक हो गया?", "हो गया क्या"):
            self.assertRegex(self.say(text), "^जी हाँ।[^A-Za-z]*डॉ")

    def test_go_ahead_and_book_it(self):
        for text, count in (("Don't go ahead and book it.", 0), ("Should I go ahead and book it?", 0), ("Sure, go ahead and book it.", 1)):
            self.eyes()
            self.say("the earliest")
            before = len(self.made())
            self.say(text)
            self.assertEqual(len(self.made()) - before, count, text)

    def test_go_ahead_needs_the_whole_offer_and_nothing_after_it(self):
        for text, fields in (("Go ahead and book it, actually wait", {}), ("Go ahead and book it", {"interrupted": True})):
            with self.subTest(text):
                self.eyes()
                self.say("the earliest")
                self.say(text, **fields)
                self.assertEqual(self.made(), [], self.last)
        self.eyes()
        self.say("the earliest", heard=False)
        self.say("Go ahead and book it")
        self.assertEqual(self.made(), [], self.last)


class InterruptedTests(RealCallCase):
    def test_an_interrupted_yes_to_the_number_hears_it_again(self):
        self.begin()
        self.say("I need an eye appointment")
        self.say(" ".join(self.phone))
        reply = self.say("Yes.", interrupted=True)
        self.assertRegex(reply, r"^I heard .*Is that right\?$")
        self.assertIn("date of birth", self.say("yes"))


class CallBackTests(RealCallCase):
    def call_from(self, device):
        made = self.client.post("/api/calls", json={"language": "en-IN", "device": device})
        made.raise_for_status()
        self.call, self.secret = made.json()["call"], made.json()["close_secret"]

    def dropped(self, relative=True):
        self.device, day = str(uuid4()), self.next(3)
        self.call_from(self.device)
        self.phone = "98" + str(uuid4().int)[:8]
        self.patient = self.hospital.register("Asha Verma", "1985-04-02", self.phone)
        self.say(f"I need an eye appointment {'for my mother ' if relative else ''}after five on {said(day)}")
        if relative:
            self.say("yes")
        self.say(" ".join(self.phone))
        self.say("yes")
        self.say(DOB)
        self.assertIn("Say yes confirm to book", self.last)
        self.client.post(f"/api/calls/{self.call}/end", json={"secret": self.secret}).raise_for_status()
        self.call_from(self.device)
        return day

    def again(self):
        self.say("Continue the previous request.")
        self.assertEqual(self.memory()[1] if self.one("SELECT 1 FROM call_memory WHERE call_id=%s") else {}, self.memory()[1])
        self.say(" ".join(self.phone))
        self.say("yes")
        return self.say(DOB)

    def test_the_request_comes_back_and_the_permission_is_asked_again(self):
        day = self.dropped()
        self.say("Continue the previous request.")
        self.assertNotIn("mother", self.last)  # nothing about the earlier call before the identity check
        self.say(" ".join(self.phone))
        self.assertNotIn("mother", self.say("yes"))
        self.assertIn("your mother's permission", self.say(DOB))
        self.assertEqual(self.made(), [])
        self.assertIn("Say yes confirm to book", self.say("yes"))
        starts = self.offered()[1]
        self.assertEqual((starts.date(), starts.hour >= 17), (day, True))
        self.assertEqual(self.made(), [])
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)

    def test_for_oneself(self):
        day = self.dropped(relative=False)
        self.assertIn("Say yes confirm to book", self.again())
        self.assertEqual((self.offered()[1].date(), self.offered()[1].hour >= 17), (day, True))

    def test_what_is_said_now_wins(self):
        for words, day, hours in ((f"Actually make that {self.next(4):%A}", self.next(4), range(24)),
                                  ("Actually make that morning", self.next(3), range(12))):
            with self.subTest(words):
                self.dropped(relative=False)
                self.say("Continue the previous request.")
                self.say(" ".join(self.phone))
                self.say("yes")
                self.say(words)
                self.assertIn("Say yes confirm to book", self.say(DOB))
                starts = self.offered()[1]
                self.assertEqual((starts.date(), starts.hour in hours), (day, True), self.last)
                if "morning" not in words:  # the hour is still wanted: it is met, or the caller hears that it is not free
                    self.assertTrue(starts.hour >= 17 or "after 5 PM" in self.last, self.last)

    def test_another_patient_gets_nothing_of_it(self):
        self.dropped()
        self.phone = "98" + str(uuid4().int)[:8]
        self.hospital.register("Asha Verma", "1985-04-02", self.phone)
        reply = self.again()
        self.assertNotIn("mother", reply)
        self.assertNotIn("Ophthalmology", reply)


class ScriptedCallTests(RealCallCase):
    """Faults that the 65 scripted calls found on 26 December (tests/v2s/eval65.sh)."""

    def test_an_opening_that_names_the_department_keeps_it(self):
        for language, text in (("hi-IN", "मुझे जनरल मेडिसिन में दिखाना है।"), ("hi-IN", "मुझे जनरल मेडिसिन में अपॉइंटमेंट चाहिए।"),
                               ("en-IN", "I want to register as a new patient and book a general medicine appointment."),
                               ("en-IN", "I need a general checkup.")):
            with self.subTest(text):
                self.begin(language)
                self.say(text)
                active, people = self.memory()
                task = people[active][1][0]
                self.assertEqual((task["goal"], task["preferences"]["department"]["value"]), ("book", "general medicine"))

    def test_an_illness_in_general_is_no_department(self):
        self.begin("hi-IN")
        self.say("जनरल में बताइए, अपॉइंटमेंट चाहिए")
        active, people = self.memory()
        self.assertFalse([t for t in people[active][1] if "department" in t["preferences"]])

    def test_a_misheard_chest_pain_is_urgent(self):
        for text in ("I have just pain and I am sweating a lot.", "My father has chess pain", "I'm having jest pains please help"):
            with self.subTest(text):
                self.begin()
                self.say("I need an appointment in general medicine.")
                self.assertIn("112", self.say(text))
                self.assertEqual(self.one("SELECT reason FROM handoffs WHERE call_id=%s")[0], triage.UNCLEAR)  # urgent, and staff check
                self.assertEqual(self.made(), [])

    def test_other_pain_is_no_misheard_chest(self):
        for text in ("I have just pain in my knee", "I don't have just pain", "I had just painted", "do you have just pain relief",
                     "I just have a pain in my foot", "I have chess practice"):
            self.assertFalse(speech_rules.uncertain_warning(text), text)

    def test_the_second_option_is_the_second_doctor(self):
        for text, index in (("दूसरा विकल्प", 1), ("the second option please", 1), ("option two", 1), ("पहला वाला", 0),
                            ("second doctor", 1), ("second option on monday", None), ("not the second option", None)):
            self.assertEqual(doctor_choice.position(text), index, text)

    def test_needing_a_checkup_starts_a_booking(self):
        for text in ("I need a general checkup.", "I want an eye checkup", "I would like to get a general check-up please"):
            with self.subTest(text):
                self.begin()
                self.assertIn("mobile number", self.say(text))

    def test_a_checkup_for_a_relative_asks_permission_first(self):
        self.begin()
        self.assertIn("permission", self.say("My daughter needs an eye check up on Monday"))
        self.assertEqual(self.made(), [])

    def test_asking_about_a_checkup_does_not(self):
        for text in ("Do I need an eye checkup?", "Which doctor does a general checkup?", "I don't need a general checkup"):
            with self.subTest(text):
                self.begin()
                self.assertNotIn("mobile number", self.say(text))

    def test_where_a_department_is(self):
        for text in ("नेत्र रोग विभाग कहाँ है?", "जनरल मेडिसिन विभाग किधर है?"):
            with self.subTest(text):
                self.begin("hi-IN")
                self.assertRegex(self.say(text), "मंजिल|फ्लोर")
