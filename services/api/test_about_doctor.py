"""Questions about a doctor, in and out of a booking.

From a real call: "which department is she from?" got "continue, ask a question or pause here?", "what does he check?" got
the next free slot, and "tell me about him" got "what mobile number should I use?"."""
import os
import re
from unittest import mock
from uuid import uuid4

import doctor_facts
import hospital_desk
import orchestrator
import steps
import turn_plan as tp
from test_hospital_link import SERVICE, ConnectedCase


class Case(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))
        self.fact = "not_known"
        self.enterContext(mock.patch.object(doctor_facts, "_ask", lambda text, name: self.fact))

    def say(self, text, screen="other", interrupted=False):
        with mock.patch("main.booking_intent", return_value=screen):
            answer = self.client.post("/internal/turn", headers=SERVICE, json={
                "call_id": str(self.call), "turn_id": str(uuid4()), "text": text, "interrupted": interrupted, "bilingual": False})
            self.assertEqual(answer.status_code, 200, answer.text)
            return answer.json()["reply"]

    def chosen(self):
        return self.db.execute("""SELECT CASE WHEN c.doctor_choice='named' THEN k.clinician END FROM calls c
            LEFT JOIN clinics k ON k.id=c.clinic WHERE c.id=%s""", (self.call,)).fetchone()[0]

    def stage(self):
        row = hospital_desk.session(self.db, self.call)
        return row[0] if row else None


class TheCallThatFailed(Case):
    def test_every_question_in_it_is_answered(self):
        self.new_call(patient=False)
        self.assertIn("mobile number", self.say("I'd like to see Dr Arjun Mehta", "book"))
        for text, wanted in (
                ("Actually, which department is she from?", "Dr Arjun Mehta is an eye specialist in Ophthalmology."),
                ("Which department is Dr. Arjun Mehta from?", "Dr Arjun Mehta is an eye specialist in Ophthalmology."),
                ("What? Dr. Anil Rao.", "Dr Anil Rao is a general physician in General Medicine."),
                ("What does he?", "What would you like to know about him?"),
                ("What does he check?", "Dr Anil Rao looks after adults"),
                ("Tell me about him.", "Dr Anil Rao"),
                ("No, I want to know about Dr. Arjun Mehta.", "Dr Arjun Mehta is an eye specialist in Ophthalmology.")):
            with self.subTest(text):
                reply = self.say(text)
                self.assertIn(wanted, reply)
                self.assertNotRegex(reply, "mobile number|pause here|next free")
        self.assertEqual((self.chosen(), self.stage()), ("Dr Arjun Mehta", "phone"))   # talking about Dr Rao chose nobody

    def test_a_yes_said_over_the_reply_brings_the_open_question_back(self):
        self.new_call(patient=False)
        self.say("I'd like to see Dr Arjun Mehta", "book")
        self.assertIn("mobile number", self.say("yes", interrupted=True))
        self.assertEqual(self.stage(), "phone")

    def test_in_hindi_it_is_brought_back_in_hindi(self):
        self.new_call(patient=False)
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
        self.say("मुझे डॉक्टर अर्जुन मेहता से मिलना है", "book")
        self.assertIn("मोबाइल नंबर", self.say("हाँ।", interrupted=True))


class Facts(Case):
    def ask(self, text, fact="not_known"):
        self.fact = fact
        return self.say(text)

    def test_what_the_hospital_publishes_is_said(self):
        self.new_call(patient=False)
        self.ask("Tell me about Dr Anil Rao")
        self.assertIn("MBBS", self.ask("What is his qualification?"))
        self.assertIn("English and Hindi", self.ask("Does he speak Marathi?", "languages"))
        self.assertIn("ground floor of Block A", self.ask("Where does he sit?"))
        self.assertRegex(self.ask("Which days does he come?"), r"usually sees patients on \w+day")

    def test_what_it_does_not_publish_is_not_made_up(self):
        self.new_call(patient=False)
        self.ask("Tell me about Dr Anil Rao")
        for text in ("Is he any good?", "How many operations has he done?", "How old is he?"):
            with self.subTest(text):
                reply = self.ask(text)
                self.assertIn("I don't have that detail", reply)
                self.assertNotIn("when he is free", reply)

    def test_what_a_department_sees_is_not_a_diagnosis(self):
        for english, hindi in doctor_facts.TREATS.values():
            self.assertNotRegex(english, r"\byou\b|\bshould\b|\btake\b|\bcure")
            self.assertRegex(hindi, r"[ऀ-ॿ]")

    def test_a_doctor_of_another_department_is_named_for_the_problem(self):
        self.new_call(patient=False)
        reply = self.ask("Does Dr Rao see eye problems?", "treats")
        self.assertIn("General Medicine", reply)
        self.assertIn("Dr Neha Shah", reply)

    def test_he_has_a_fever_is_about_the_patient(self):
        self.new_call(patient=False)
        self.ask("Tell me about Dr Neha Shah")
        self.assertIn("General Medicine", self.ask("He has a fever."))

    def test_when_he_is_free_is_still_a_time(self):
        self.new_call(patient=False)
        self.ask("Tell me about Dr Anil Rao")
        self.assertRegex(self.ask("Is he free tomorrow?"), r"\d+:\d\d")

    def test_in_hindi(self):
        self.new_call(patient=False)
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
        self.assertIn("नेत्र रोग विभाग", self.ask("डॉक्टर नेहा शाह कौन हैं?"))
        self.assertIn("देखती हैं", self.ask("वो क्या देखती हैं?"))
        self.assertIn("हिंदी", self.ask("उनके बारे में और बताइए"))
        self.assertIn("जानकारी मेरे पास नहीं है", self.ask("Wo kitne saal se doctor hain?"))


class TheVisitIsWithHim(Case):
    def test_booking_him_books_the_doctor_talked_about(self):
        for text in ("Okay, book me with him", "I'd like to see him", "Can I meet that doctor please, book it"):
            with self.subTest(text):
                self.new_call(patient=False)
                self.say("Tell me about Dr Arjun Mehta")
                self.say(text, "book")
                self.assertEqual((self.chosen(), self.stage()), ("Dr Arjun Mehta", "phone"))

    def test_the_booking_says_who_it_is_with_when_the_talk_was_about_someone_else(self):
        self.new_call(patient=False)
        self.say("I'd like to see Dr Arjun Mehta", "book")
        self.assertIn("Your booking is still with Dr Arjun Mehta", self.say("Who is Dr Anil Rao?"))

    def test_seeing_an_admitted_relative_is_not_seeing_the_doctor(self):
        self.new_call(patient=False)
        self.say("Tell me about Dr Neha Shah")
        self.say("My aunt is admitted, can I see her?")
        self.assertIsNone(self.chosen())


class Reading(Case):
    def goals(self, text, doctor="rao"):
        rows = orchestrator.catalogue(self.db)
        focus = next(r[0] for r in rows if doctor in r[0])
        return [(g.kind, g.prop) for g in tp.read_words(text, rows, {"doctor": focus}).goals]

    def test_asking_about_a_doctor(self):
        for text in ("What sort of patients does he take?", "Do you know anything about him?", "What's her speciality?",
                     "Does Dr Shah see children?", "Which department does Dr Rao work in?", "उनका अनुभव कितना है?",
                     "Dr Mehta kis cheez ke doctor hain?", "unke baare mein aur bataiye", "What kind of doctor is that doctor?"):
            with self.subTest(text):
                self.assertEqual(self.goals(text), [("directory", "about")])

    def test_asking_when(self):
        for text in ("Is he in today?", "When is Dr Rao available?", "Does he work on Sundays?", "Can he see me?"):
            with self.subTest(text):
                self.assertEqual(self.goals(text), [("availability", "availability")])

    def test_what_his_visit_costs_is_the_fee(self):
        self.assertEqual(self.goals("What is his fee?"), [("info", "cost")])

    def test_degrees_are_read_as_words(self):
        self.assertEqual(doctor_facts.studies("MBBS, DNB (Ophthalmology)"), "MBBS and DNB in Ophthalmology")


if __name__ == "__main__":
    import unittest
    unittest.main()
