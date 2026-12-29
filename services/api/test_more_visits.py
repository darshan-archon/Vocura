"""Several visits on one call (more_visits): each for the right person, each confirmed on its own. Fictional patients, in-memory hospital."""
import asyncio
import os
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import active_calls
import call_summary
import hindi
import hospital_desk
import hospital_link
import main
import model_gate
import more_visits
from test_hospital_link import SERVICE, ConnectedCase


class WordingTests(ConnectedCase):
    def test_who_the_next_visit_is_for(self):
        for said in ("yes", "same patient", "yes same person", "haan usi ke liye", "हाँ उन्हीं के लिए", "Asha", "yes please"):
            self.assertIs(more_visits.same_patient(said, "Asha"), True, said)
        for said in ("no", "someone else", "no my son", "it's for my wife", "किसी और के लिए", "जी नहीं", "नहीं, मेरे बेटे के लिए", "not the same", "no it's for Ravi"):
            self.assertIs(more_visits.same_patient(said, "Asha"), False, said)
        for said in ("what?", "yes for my son", "same number", "no, it's for Asha", "वही नंबर"):
            self.assertIsNone(more_visits.same_patient(said, "Asha"), said)

    def test_the_same_number(self):
        for said in ("same number", "the same number", "वही नंबर", "yes same number", "same phone number please", "usi number par", "same as before"):
            self.assertTrue(more_visits.SAME_NUMBER.fullmatch(more_visits.surface(said)), said)
        for said in ("9876543210", "same doctor", "not the same number", "what number"):
            self.assertFalse(more_visits.SAME_NUMBER.fullmatch(more_visits.surface(said)), said)


class NextVisitTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("DELETE FROM slot_holds")
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off",
                                     MAX_ACTIVE_CALLS="200", MAX_CALLS_PER_MINUTE="200"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("no model")))
        self.hindi = False
        self.family()

    def family(self):
        self.phone = "98" + str(uuid4().int)[:8]
        self.asha = self.hospital.register("Asha Verma", "1985-04-02", self.phone)

    def say(self, text):
        self.intent.return_value = "book" if any(w in text for w in ("book", "need", "दिखाना", "चाहिए")) else "other"
        reply = self.turn(text)
        if self.hindi:                  # already in Hindi: nothing in it may be missing a translation
            self.assertNotIn("इस उत्तर", reply)
        elif "is confirmed" not in reply:
            kept = self.db.execute("SELECT reply FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (self.call,)).fetchone()[0]
            self.assertNotIn("इस उत्तर", hindi.localize(kept), kept)        # what a caller who changes to Hindi would hear
        return reply

    def first(self, language="en-IN"):
        """Asha is identified the ordinary way and books with Dr Neha Shah."""
        self.hindi = language == "hi-IN"
        self.new_call(language, patient=False)
        for text in ("Book an appointment with Dr Neha Shah", self.phone, "yes", "2 April 1985"):
            self.say(text)
        self.say("yes confirm")
        self.assertEqual(self.visits(), [(self.asha, 3)])

    def visits(self):
        """[(patient, doctor id)] of this call's bookings, as the hospital holds them."""
        ids = [v["appointment"] for v in more_visits.booked(self.db, self.call)]
        return [(self.hospital.appointments[a]["patient_id"], self.hospital.slots[self.hospital.appointments[a]["slot_id"]]["doctor_id"]) for a in ids]

    def son(self):
        """Then her son, new to the hospital, on the same number with Dr Anil Rao."""
        self.assertIn("just say same number", self.say("also book my son with Dr Anil Rao"))
        self.assertIn("just booked is for Asha", self.say("same number"))
        self.assertIn("date of birth", self.say("no, my son"))
        self.assertIn("new to the hospital", self.say("3 March 2016"))
        self.assertIn("full name", self.say("yes"))
        self.say("Rohan Verma")
        self.assertIn("Dr Anil Rao", self.say("yes"))

    def both(self):
        self.first()
        self.son()
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.rohan = max(self.hospital.patients)
        self.assertEqual(self.visits(), [(self.asha, 3), (self.rohan, 1)])

    def test_a_second_visit_for_the_same_patient_needs_no_second_check(self):
        self.first()
        self.assertIn("Is this one for the same patient?", self.say("I also need to see Dr Anil Rao"))
        self.assertIn("Dr Anil Rao", self.say("yes"))
        self.assertEqual(len(self.visits()), 1)             # offered is not booked
        reply = self.say("yes confirm")
        if "another appointment at that time" in reply:
            reply = self.say("yes confirm")
        self.assertIn("is confirmed", reply)
        self.assertEqual(self.visits(), [(self.asha, 3), (self.asha, 1)])

    def test_two_people_asked_for_are_both_looked_after(self):
        """"My wife and I both need to see him": the first was booked and the other was forgotten."""
        for language, opening, yes, asked in (
                ("en-IN", "My wife and I both need to see Dr Neha Shah", "yes", "the other visit too"),
                ("hi-IN", "मुझे और मेरी पत्नी दोनों को डॉक्टर नेहा शाह को दिखाना है", "हाँ", "दूसरा अपॉइंटमेंट भी")):
            with self.subTest(language):
                self.family()
                self.hindi = language == "hi-IN"
                self.new_call(language, patient=False)
                for text in (opening, self.phone, "yes", "2 April 1985"):
                    self.say(text)
                self.assertIn(asked, self.say("yes confirm"))
                self.assertEqual(len(self.visits()), 1)
                self.say(yes)
                self.assertEqual(hospital_desk.session(self.db, self.call)[0], "phone")     # only started: whose it is comes next
                self.assertEqual(self.db.execute("SELECT c.clinician FROM calls k JOIN clinics c ON c.id=k.clinic WHERE k.id=%s",
                                                 (self.call,)).fetchone()[0], "Dr Neha Shah")
                self.assertEqual(len(self.visits()), 1)

    def test_a_no_to_the_other_visit_starts_nothing(self):
        self.new_call(patient=False)
        for text in ("My wife and I both need to see Dr Neha Shah", self.phone, "yes", "2 April 1985", "yes confirm"):
            self.say(text)
        self.turn("no thank you")
        self.assertFalse(more_visits.under_way(self.db, self.call))
        self.assertEqual(len(self.visits()), 1)

    def test_one_patient_is_not_asked_about_another(self):
        for text in ("मुझे और दर्द हो रहा है", "both my eyes are dry", "दोनों आँखों में जलन है", "I am coming with my wife"):
            self.assertFalse(more_visits.TWO_PEOPLE.search(more_visits.surface(text)), text)

    def test_a_son_who_is_new_is_registered_and_gets_his_own_visit(self):
        self.both()
        self.assertEqual(self.hospital.patients[self.rohan]["full_name"], "Rohan Verma")
        said = self.say("when are my appointments?")
        self.assertRegex(said, r"Asha will see Dr Neha Shah")
        self.assertRegex(said, r"Rohan will see Dr Anil Rao")

    def test_a_son_already_on_the_number_is_still_checked(self):
        rohan = self.hospital.register("Rohan Verma", "2016-03-03", self.phone)
        self.new_call(patient=False)
        for text in ("Book an appointment with Dr Neha Shah", self.phone, "yes", "2 April 1985", "yes confirm"):
            said = self.say(text)
        self.assertIn("is confirmed", said)
        self.say("also book my son with Dr Anil Rao")
        self.assertIn("date of birth", self.say("same number"))
        self.assertNotIn("Shall I book", self.say("4 April 2015"))      # the wrong date opens nothing
        self.assertIn("Dr Anil Rao", self.say("3 March 2016"))
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(self.visits(), [(self.asha, 3), (rohan, 1)])

    def test_a_wife_on_another_number(self):
        other = "97" + str(uuid4().int)[:8]
        meena = self.hospital.register("Meena Verma", "1992-06-02", other)
        self.first()
        self.assertIn("same patient", self.say("I need another appointment with Dr Anil Rao"))
        self.assertIn("just say same number", self.say("no, it's for my wife"))
        for text in (other, "yes", "2 June 1992"):
            said = self.say(text)
        self.assertIn("Dr Anil Rao", said)
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(self.visits(), [(self.asha, 3), (meena, 1)])

    def test_in_hindi(self):
        self.first("hi-IN")
        for text in ("मेरे बेटे को भी दिखाना है, डॉ अनिल राव को", "वही नंबर", "नहीं, मेरे बेटे के लिए", "3 मार्च 2016", "हाँ", "Rohan Verma", "हाँ"):
            self.say(text)
        self.say("हाँ, बुक कर दीजिए")
        self.assertEqual(self.visits(), [(self.asha, 3), (max(self.hospital.patients), 1)])

    def test_is_it_booked_is_answered_for_each(self):
        self.first()
        self.son()
        said = self.say("is it booked?")
        self.assertIn("The earlier visit is booked. You will see Dr Neha Shah", said)
        self.assertIn("The next one is not booked yet.", said)
        self.assertIn("Dr Neha Shah", self.say("when is my appointment?"))
        self.assertIn("is confirmed", self.say("yes confirm"))

    def test_giving_up_the_next_visit_keeps_the_first(self):
        for reach in (("also book my son with Dr Anil Rao",), ("also book my son with Dr Anil Rao", "same number", "no, my son"),
                      ("I need another appointment",)):
            self.first()
            for text in reach:
                self.say(text)
            self.say("never mind")
            self.assertFalse(more_visits.under_way(self.db, self.call), reach)
            self.assertEqual(self.visits(), [(self.asha, 3)])
            self.assertIn("Dr Neha Shah", self.say("when is my appointment?"), reach)

    def lose(self, *, written):
        turn = str(uuid4())
        with patch.object(self.hospital, "timeout_after_write", True) if written else patch.object(
                hospital_link, "send", side_effect=hospital_link.Unreachable("ConnectError")):
            lost = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": self.call, "turn_id": turn, "text": "yes confirm"})
        self.assertEqual(lost.status_code, 503)
        return self.client.get(f"/internal/calls/{self.call}/outcome", params={"turn_id": turn}, headers=SERVICE).json()["reply"]

    def test_a_lost_answer_on_the_second_never_reads_out_the_first(self):
        self.first()
        self.son()
        self.assertNotIn("Dr Neha Shah", self.lose(written=False))
        self.assertEqual(len(self.visits()), 1)
        self.family()
        self.first()
        self.son()
        said = self.lose(written=True)
        self.assertNotIn("Dr Neha Shah", said)
        self.say("is it booked?")
        rohan = max(self.hospital.patients)
        self.assertEqual(self.visits(), [(self.asha, 3), (rohan, 1)])
        self.assertEqual(sum(a["patient_id"] == rohan for a in self.hospital.appointments.values()), 1)

    def test_cancelling_asks_whose_and_sends_the_code_to_that_person(self):
        for name, patient in (("Rohan", "rohan"), ("Asha", "asha")):
            self.family()
            self.both()
            before = len(self.hospital.messages)
            self.assertIn("Is this about Asha or Rohan?", self.say("cancel my appointment"))
            self.assertEqual(len(self.hospital.messages), before)
            self.assertIn("code", self.say(name))
            self.assertEqual({m["patient_id"] for m in self.hospital.messages[before:]}, {getattr(self, patient)})
            self.assertTrue(all(a["status"] == "booked" for a in self.hospital.appointments.values() if a["patient_id"] in (self.asha, self.rohan)))

    def test_one_call_books_no_more_than_the_limit(self):
        self.first()
        with patch.object(more_visits, "MOST", 1):
            reply = self.say("also book my son with Dr Anil Rao")
        self.assertIn("I have booked as many visits as I can on one call", reply)
        self.assertTrue(self.db.execute("SELECT paused FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(self.visits(), [(self.asha, 3)])

    def test_the_screens_show_every_visit_once(self):
        self.first()
        self.son()
        progress = main.call_progress(self.db, self.call)
        self.assertIsNone(progress["booking"])              # the next visit is not booked yet
        self.assertEqual([v["name"] for v in progress["earlier"]], ["Asha"])
        self.assertIn("is confirmed", self.say("yes confirm"))
        progress = main.call_progress(self.db, self.call)
        self.assertFalse(progress["booking"]["cancelled"])
        self.assertEqual(progress["booking"]["name"], "Rohan")
        self.assertEqual([v["name"] for v in progress["earlier"]], ["Asha"])
        self.assertNotEqual(progress["booking"]["reference"], progress["earlier"][0]["reference"])
        with patch("active_calls.connected_call_ids", new_callable=AsyncMock, return_value=[self.call]):
            self.assertEqual(len(asyncio.run(active_calls.active_calls())), 1)
        told = str(call_summary.summaries(self.db, [self.call]))
        self.assertIn("Booked 2 visits", told)
        self.assertIn("Dr Neha Shah for Asha", told)
        self.assertIn("Dr Anil Rao for Rohan", told)
