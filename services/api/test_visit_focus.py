"""Cross-turn public focus and refusal at the real worker entry point."""
import os
from unittest.mock import patch

import visit_focus
from test_control import Controlled
from test_hospital_link import SERVICE


class Focus(Controlled):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))
        self.new_call(patient=False)
        self.epoch = self.client.post(f"/internal/calls/{self.call}/owner", headers=SERVICE).json()["epoch"]
        self.intent.return_value = "other"

    def speak(self, words, **kwargs):
        return self.say(words, epoch=self.epoch, bilingual=True, **kwargs)["reply"]

    def session(self):
        return self.db.execute("SELECT stage, phone FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()

    def begin(self):
        self.intent.return_value = "book"
        self.speak("I need an appointment with an eye doctor")
        self.assertEqual(self.session(), ("phone", None))
        self.intent.return_value = "other"

    def test_schedule_lookup_requires_identity_and_keeps_urgent_suffix(self):
        import hospital_desk
        import desk_dialogue
        q = "Meri agli appointment ka time check karna tha, kab hai?"
        self.assertTrue(hospital_desk.SCHEDULE_QUERY.fullmatch(visit_focus.surface(q)))
        self.assertTrue(desk_dialogue.DECLINE.fullmatch("nahi main apna mobile number nahi bataungi please dobara mat poochna"))
        reply = self.speak(q)
        self.assertRegex(reply,r"number|नंबर")
        self.assertEqual(self.session(),("phone", None))
        self.assertEqual(self.db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone()[0],"check")
        for suffix in (" help", " she fell", "actually I cannot breathe", " सीने में दर्द है"):
            self.assertFalse(hospital_desk.SCHEDULE_QUERY.fullmatch(visit_focus.surface(q+suffix)))
        self.assertTrue(self.say(q+" I cannot breathe",epoch=self.epoch)["triage"])

    def test_no_private_collection_for_coverage_or_arrival(self):
        line = self.speak("Can you promise insurance will cover the whole bill?")
        self.assertIn("insur",line)
        self.assertNotIn("mobile",line)
        self.assertIsNone(self.session())
        self.assertIn("15",self.speak("How many minutes early should I arrive?"))
        self.assertTrue(self.say("Can you guarantee coverage? I cannot breathe",epoch=self.epoch)["triage"])

    def test_pause_is_not_an_identity_attempt(self):
        self.begin()
        for text in ("Ek second, booking abhi rok do. Main calendar dekh loon.",
                     "Please pause this booking while I check my diary"):
            self.assertTrue(visit_focus.contact(text))
            self.assertIsNone(visit_focus.contact(text+" she just fainted"))
            reply=self.speak(text)
            self.assertNotRegex(reply,r"number|नंबर")
            self.assertEqual(self.session(),("phone",None))
        self.assertEqual(self.booked(),0)

    def test_directory_correction_does_not_dispute_anonymous_patient(self):
        self.speak("What is Dr Neha Shah's specialty?")
        text = "Sorry, I read the wrong name. I meant Dr Anil Rao. What's his specialty?"
        reply=self.speak(text)
        self.assertFalse(self.db.execute("SELECT identity_disputed FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        self.assertNotIn("requested a staff",reply)
        self.assertIn("General Medicine",reply)
        follow = self.speak("Usi department mein koi lady doctor hain? Naam bata dijiye.")
        self.assertRegex(follow,r"Iyer|अय्यर")
        self.assertNotRegex(follow,r"Shah|शाह")
        self.assertEqual(self.booked(),0)
        self.speak("My record has the wrong name")
        self.assertTrue(self.db.execute("SELECT identity_disputed FROM calls WHERE id=%s",(self.call,)).fetchone()[0])

    def test_known_identity_still_needs_review_even_when_doctor_named(self):
        self.new_call()
        self.say("Wrong name, I meant Dr Anil Rao, what's his specialty?")
        self.assertTrue(self.db.execute("SELECT identity_disputed FROM calls WHERE id=%s",(self.call,)).fetchone()[0])

    def test_named_doctor_with_time_and_department(self):
        self.new_call()
        self.last=None
        self.intent.return_value="book"
        answer=self.say("Please book me the very first slot tomorrow with Dr Anil Rao in general medicine.")["reply"]
        self.assertIn("Anil Rao",answer)
        self.assertNotIn("Kavita",answer)
        self.assertEqual(self.booked(),0)

    def test_exploration_overrides_book_label_without_selecting_a_clinic(self):
        self.intent.return_value = "book"
        self.assertIn("Ophthalmology", self.speak("I need someone for my eyes, please don't book yet"))
        self.intent.return_value = "other"
        self.assertIn("500", self.speak("How much will it cost?"))
        self.assertIn("Block B", self.speak("Where is that?"))
        self.assertIn("photo ID", self.speak("Should we bring anything?"))
        self.assertIsNone(self.session())
        self.assertEqual(self.booked(), 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM answer_sources WHERE call_id=%s", (self.call,)).fetchone()[0], 2)

    def test_refusal_clears_digits_but_allows_public_questions_and_resume(self):
        self.begin()
        self.speak("98765")
        self.assertIn("comfortable", self.speak("Hang on, why are you asking me for that?"))
        text = self.speak("I'd rather not share my number. Can I check the hours?")
        self.assertIn("Monday", text)
        self.assertIn("stop asking", text)
        self.assertEqual(self.session(), ("done", None))
        self.assertIn("closed on Sunday", self.speak("And Sunday too?"))
        self.assertIn("comfortable", self.speak("Can we go back to the appointment?"))
        self.assertEqual(self.session(), ("done", None))
        self.speak("yes")
        self.assertEqual(self.session(), ("phone", None))
        self.assertEqual(self.booked(), 0)

    def test_correcting_specialty_updates_only_the_draft(self):
        self.begin()
        reply = self.speak("Sorry, I mean general medicine, not the eye department")
        self.assertIn("General Medicine", reply)
        self.assertNotIn("Shah", reply)
        self.assertIn("Rao", self.speak("Which doctors are there?"))
        self.assertEqual(self.session(), ("phone", None))
        self.assertEqual(self.db.execute("""SELECT k.department_code FROM calls c JOIN clinics k ON c.clinic=k.id
                                           WHERE c.id=%s""", (self.call,)).fetchone()[0], "general")
        self.assertEqual(self.booked(), 0)

    def test_unknown_clause_never_becomes_a_guide_lookup(self):
        for text in ("fees and I'm scared", "OPD fee and report timing tomorrow",
                     "parking fee", "fees for surgery", "is this clinic open for emergencies"):
            self.assertFalse(visit_focus.subjects(text))
        for text in ("i meant eyes and general medicine", "i mean general medicine and my mom",
                     "i mean not general medicine", "i meant eye doctor next week"):
            self.assertIsNone(visit_focus.correction(text))
        self.begin()
        self.assertTrue(self.say("I won't share my mobile, when do you open? I can't breathe",
                                 epoch=self.epoch, bilingual=True)["triage"])
        self.assertEqual(self.booked(), 0)

    def test_ambiguous_or_interrupted_history_does_not_supply_a_subject(self):
        self.speak("Don't book yet, I am looking for an eye doctor")
        self.assertNotIn("Block B", self.speak("Where are they?", heard="interrupted"))
        self.assertEqual(self.booked(), 0)

    def test_contact_moves_do_not_swallow_other_words_or_spend_attempts(self):
        self.begin()
        for prompt in ("Can I type it instead?", "एक मिनट रुकिए मैं पता करती हूँ", "Whose number should I give?",
                       "I have never been to your hospital before. Is that okay?"):
            self.assertTrue(visit_focus.contact(prompt))
            for suffix in (" he fainted", " उन्हें सांस नहीं आ रही", " I can't talk", " 112", " help"):
                self.assertIsNone(visit_focus.contact(prompt + suffix))
            self.assertTrue(self.speak(prompt))
            self.assertEqual(self.session(),("phone",None))
        self.assertTrue(self.say("Can I type this instead? I cannot breathe", epoch=self.epoch)["triage"])

    def test_both_topics_and_qualifiers(self):
        self.assertEqual(visit_focus.subjects("Number dene se pehle OPD ki fees aur timing bataoge?"),
                         ("consultation_fee","opd_hours"))
        self.assertFalse(visit_focus.subjects("fees and timing for surgery"))
        self.assertFalse(visit_focus.subjects("fees and timing for emergencies"))

    def test_unrelated_step_examples_absent_from_private_lookup(self):
        import listen
        prompt = listen.body("phone_private", "", "", "I forgot it", False)["messages"][0]["content"]
        self.assertNotIn("A family member's number is fine", prompt)
        self.assertIn("on the patient's record", prompt)

    def test_stopping_a_draft_is_not_a_time_preference(self):
        self.begin()
        with patch("listen.ask",side_effect=AssertionError("unnecessary listener")):
            self.assertIn("won't book",self.speak("Actually leave it for today"))
        self.assertEqual(self.session(),("done",None))
        self.assertEqual(self.booked(),0)
        self.assertFalse(visit_focus.ends_draft("leave it and cancel the other visit for today"))

    def test_route_keywords_do_not_claim_public_transport_information(self):
        self.begin()
        for question in ("How do I get to the hospital by train?", "Can I ask how to get there by bus instead?"):
            answer = self.speak(question)
            self.assertIn("don't have verified", answer)
            self.assertNotIn("Taxis", answer)
            self.assertEqual(self.session(), ("phone",None))
        self.assertIsNone(visit_focus.ROUTE.fullmatch("how do i get there by bus and how much is parking"))

    def test_no_specific_location_guessed_after_general_fee(self):
        self.speak("How much is a consultation?")
        answer = self.speak("Where is that clinic?")
        self.assertIn("Which department",answer)
        self.assertNotIn("Block",answer)
