"""Booking for somebody else (on_behalf): what is already on their record is not told, and staff see who is calling."""
from datetime import date, datetime, timedelta
import os
import re
from zoneinfo import ZoneInfo
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import call_summary
import hindi
import hospital_link
import model_gate
import more_visits
import on_behalf
import orchestrator
import permission
from test_hospital_link import ConnectedCase

INDIA = ZoneInfo("Asia/Kolkata")


class DangerTests(TestCase):
    """A short answer is not asked about twice; anything that could be danger still is."""
    def test_short_answers(self):
        for said in ("he is my father", "He's my husband.", "why do you ask?", "no, the other one", "वो मेरे पिता हैं", "woh mere papa hain"):
            self.assertTrue(orchestrator.small_answer(said), said)
        for said in ("he is my father and he fell", "my father is not moving", "she is gone", "he is not here", "my son, my son", "no no no",
                     "I want him to wake", "why is she cold", "वो मेरे पिता हैं गिर गए", "my father is not", "he's not", "वो नहीं"):
            self.assertFalse(orchestrator.small_answer(said), said)

    def test_talk_about_the_conversation(self):
        for said in ("I didn't get that", "can I say it in Hindi?", "What did you say?", "one minute please", "let me ask him", "I'm not sure",
                     "unse pooch kar batata hoon", "एक मिनट रुकिए", "फिर से बोलिए", "samajh nahi aaya", "sorry, can you say that again"):
            self.assertTrue(orchestrator.about_talking(said), said)
        for said in ("please don't tell him", "don't tell them I said that", "I can't speak", "I could not speak", "I did it", "he can not hear me",
                     "I didn't hear him", "she is not getting up again", "I don't want to say", "tell me how to do it", "मैं बोल नहीं रहा",
                     "I can not say it", "hold him", "please hold her", "wait he fell", "I took it again", "उनको मत बताना", "say it is over", "I forgot to breathe"):
            self.assertFalse(orchestrator.about_talking(said), said)


class WordingTests(ConnectedCase):
    def test_who_the_patient_is_when_said_in_passing(self):
        for said, who in {
                "it's for my son": "son", "Book an appointment for my elder daughter": "daughter", "my father needs an eye doctor": "father",
                "my mom has knee pain": "mother", "for a friend": "friend", "for my mother-in-law please": "mother-in-law",
                "my wife's appointment": "wife", "it's for my neighbour": "neighbour", "my son's date of birth is 3 March 2016": "son",
                "not for my son, it's for my daughter": "daughter", "मेरी माँ के घुटने में दर्द है": "mother", "बेटे को दिखाना है": "son",
                "मेरी पत्नी के लिए अपॉइंटमेंट चाहिए": "wife", "mere papa ke liye doctor chahiye": "father", "पिताजी को आँख के डॉक्टर को दिखाना है": "father",
                "it's for myself": "self", "अपने लिए चाहिए": "self", "book it for someone else": "other", "it is for her": "other",
                "किसी और के लिए है": "other"}.items():
            self.assertEqual(on_behalf.spoken(said), who, said)

    def test_people_who_are_not_the_patient(self):
        for said in ("I need an eye doctor", "the child specialist please", "book me with the child doctor", "my husband will drive me",
                     "my husband's number is 98765 43210", "माँ का नंबर है", "मेरे पति ने कहा था", "can you do that for me", "किसी और दिन",
                     "another doctor please", "yes", "मुझे दिखाना है", ""):
            self.assertIsNone(on_behalf.spoken(said), said)

    def test_the_answer_to_our_question(self):
        for said, who in {"He's my father": "father", "my neighbour": "neighbour", "mother": "mother", "I'm his wife": "of:wife",
                          "I am the patient's daughter": "of:daughter", "मैं उनका बेटा हूँ": "of:son", "मेरी सास हैं": "mother-in-law",
                          "main unki beti hoon": "of:daughter", "I'm calling for my uncle": "uncle", "it's me": "self", "मेरे लिए": "self",
                          "I'd rather not say": "unsaid", "tomorrow morning": "unsaid", "what?": "unsaid"}.items():
            self.assertEqual(on_behalf.answered(said), who, said)

    def test_what_staff_read_is_the_callers_word(self):
        self.assertEqual(on_behalf.words({"1": "son"}), "Says they are calling for their son.")
        self.assertEqual(on_behalf.words({"1": "son", "2": "mother-in-law"}), "Says they are calling for their son and their mother in law.")
        self.assertEqual(on_behalf.words({"1": "of:wife"}), "Says they are the patient's wife.")
        self.assertIn("did not say how they are related", on_behalf.words({"1": "unsaid"}))
        for quiet in ({}, None, {"1": "self"}, {"1": "named"}):
            self.assertEqual(on_behalf.words(quiet), "")


class CallTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("DELETE FROM slot_holds")
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off",
                                     MAX_ACTIVE_CALLS="200", MAX_CALLS_PER_MINUTE="200"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("no model")))
        self.phone = "98" + str(uuid4().int)[:8]
        self.asha = self.hospital.register("Asha Verma", "1985-04-02", self.phone)
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.make(slot["id"], self.asha, "new", "front desk", None)        # with Dr Anil Rao, before this call

    def say(self, text):
        self.intent.return_value = "book" if any(w in text for w in ("book", "need", "दिखाना", "चाहिए")) else "other"
        reply = self.turn(text)
        self.assertNotIn("इस उत्तर", reply)
        return reply

    def identified(self, request, language="en-IN"):
        """The reply to a date of birth that matched."""
        self.new_call(language, patient=False)
        for text in (request, self.phone, "yes"):
            self.say(text)
        return self.say("2 April 1985")

    def relation(self):
        return self.db.execute("SELECT relations->>%s FROM calls WHERE id=%s", (str(self.asha), self.call)).fetchone()[0]

    def silent(self, *replies):
        for reply in replies:
            for told in ("already", "Asha", "पहले से", "Dr Anil Rao on"):
                self.assertNotIn(told, reply)

    def test_somebody_booking_for_themselves_still_hears_about_the_visit_they_have(self):
        reply = self.identified("I need to book Dr Anil Rao")
        self.assertIn("Thank you, Asha.", reply)
        self.assertIn("There is already a visit booked with Dr Anil Rao", reply)

    def test_a_relation_said_in_passing_is_not_asked_for_again(self):
        reply = self.identified("I need to book Dr Anil Rao for my mother")
        self.silent(reply)
        self.assertNotIn("who is the patient to you", reply)
        self.assertIn("Say yes confirm to book", reply)
        self.assertEqual(self.relation(), "mother")

    def test_somebody_else_is_asked_once_who_they_are(self):
        reply = self.identified("I need to book Dr Neha Shah for someone else")
        self.assertEqual(reply, "Thank you. And who is the patient to you?")
        self.assertEqual(call_summary.summaries(self.db, [self.call])[self.call]["now"], "Saying who the patient is to them")
        reply = self.say("she's my neighbour")
        self.silent(reply)
        self.assertEqual(self.relation(), "neighbour")
        self.assertIn("six digit code", reply)              # a neighbour's word is not the patient's permission
        self.assertIsNone(self.offered())
        self.assertIn("Nobody has checked this", self.wanted())
        self.assertIn("does not match", self.say("000000" if self.code() != "000000" else "111111"))
        reply = self.say(self.code())
        self.silent(reply)
        self.assertIn("Say yes confirm to book", reply)
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertIn("Says they are calling for their neighbour. Confirmed with a code sent to the patient's phone.", self.wanted())

    def wanted(self):
        return call_summary.summaries(self.db, [self.call])[self.call]["wanted"]

    def code(self):
        return re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]

    def test_not_hearing_the_question_is_not_an_answer(self):
        self.identified("I need to book Dr Neha Shah for someone else")
        self.assertEqual(self.say("I didn't get that"), on_behalf.ASK)
        self.say("he is my father")
        self.assertEqual(self.relation(), "father")
        self.assertIsNotNone(self.offered())

    def test_no_answer_means_a_code_from_the_patient(self):
        for said in ("I'd rather not say", "tomorrow morning please", "umm", "no"):
            self.identified("I need to book Dr Anil Rao for someone else")
            reply = self.say(said)
            self.silent(reply)
            self.assertNotIn("who is the patient to you", reply, said)
            self.assertIn("six digit code", reply, said)
            self.assertIsNone(self.offered(), said)
            self.say(self.code())
            self.assertIsNotNone(self.offered(), said)
            self.assertEqual(self.relation(), "unsaid", said)
            if "tomorrow" in said:
                self.assertEqual(self.db.execute("SELECT preferred_date FROM calls WHERE id=%s", (self.call,)).fetchone()[0], datetime.now(INDIA).date() + timedelta(days=1))

    def offered(self):
        return self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]

    def test_a_child_is_booked_by_a_parent_and_nobody_else(self):
        self.hospital.patients[self.asha]["date_of_birth"] = date(2016, 4, 2)
        for request, answer, offered in (("I need to book Dr Neha Shah for my daughter", None, True),
                                         ("I need to book Dr Neha Shah for my niece", None, False),
                                         ("I need to book Dr Neha Shah", "I'm her mother", True),
                                         ("I need to book Dr Neha Shah", "I'd rather not say", False),
                                         ("I need to book Dr Neha Shah", "it's me", False)):
            self.new_call("en-IN", patient=False)
            for text in (request, self.phone, "yes"):
                self.say(text)
            reply = self.say("2 April 2016")
            if answer:
                self.assertEqual(reply, "Thank you. " + on_behalf.ASK)
                reply = self.say(answer)
            self.assertEqual(self.offered() is not None, offered, (request, answer, reply))
            self.assertEqual("A parent or guardian has to book" in reply, not offered, reply)
            if offered:
                self.assertIn("is confirmed", self.say("yes confirm"))
                self.assertIn("Nobody has checked this with the patient.", self.wanted())
            else:
                self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0], permission.REASON)

    def test_a_sensitive_department_needs_the_patient_even_for_family(self):
        with patch.dict(os.environ, {"VOCURA_SENSITIVE_DEPARTMENTS": "General Medicine"}):
            self.assertIn("six digit code", self.identified("I need to book Dr Anil Rao for my mother"))
            self.assertIn("Say yes confirm", self.identified("I need to book Dr Anil Rao"))

    def test_a_hospital_can_ask_family_for_the_code_too(self):
        with patch.dict(os.environ, {"VOCURA_FAMILY_BOOKING": "code"}):
            self.assertIn("six digit code", self.identified("I need to book Dr Anil Rao for my mother"))

    def test_the_hospital_is_never_written_to_without_permission(self):
        """Whatever way a conversation got there."""
        self.identified("I need to book Dr Neha Shah")
        before = len(self.hospital.appointments)
        on_behalf.keep(self.db, self.call, self.asha, "friend")
        with self.assertRaises(hospital_link.Refused) as refused, self.db.transaction():
            ref = self.db.execute("""INSERT INTO bookings(ref,call_id,clinic,starts) SELECT 'V-TEST',id,clinic,offered FROM calls
                WHERE id=%s RETURNING ref""", (self.call,)).fetchone()[0]
            hospital_link.book(self.db, ref, "k", self.call)
        self.assertEqual(refused.exception.error, "permission_needed")
        self.assertIn("six digit code", self.say("yes confirm"))
        self.assertEqual(len(self.hospital.appointments), before)

    def test_visits_somebody_else_has_are_told_only_with_their_code(self):
        reply = self.identified("when is my mother's appointment")
        self.silent(reply)
        self.assertIn("six digit code", reply)
        self.assertIn("Dr Anil Rao", self.say(self.code()))
        self.assertIn("Dr Anil Rao", self.identified("when is my appointment"))

    def test_the_rules(self):
        for relation, child, code, sensitive, expected in (
                (None, False, False, False, "yes"), ("self", False, False, True, "yes"), ("wife", False, False, False, "yes"),
                ("of:son", False, False, False, "yes"), ("friend", False, False, False, "code"), ("unsaid", False, False, False, "code"),
                ("uncle", False, False, False, "code"), ("employer", False, False, False, "code"), ("friend", False, True, False, "yes"),
                ("wife", False, False, True, "code"), ("wife", False, True, True, "yes"), ("other", False, False, False, "ask"),
                ("named", False, False, False, "yes"), ("named", False, False, True, "code"), ("son", True, False, False, "yes"),
                ("of:guardian", True, False, False, "yes"), ("mother", True, False, False, "yes"), ("grandson", True, False, False, "person"),
                ("neighbour", True, True, False, "person"), ("daughter", True, False, True, "person"), (None, True, False, False, "ask"),
                ("named", True, False, False, "ask"), ("self", True, False, False, "person"), ("unsaid", True, False, False, "person")):
            self.assertEqual(permission.rule(relation, child, code, sensitive), expected, (relation, child, code, sensitive))
        for name in ("Obstetrics and Gynaecology", "Psychiatry", "स्त्री रोग", "Sexual Health", "De-addiction"):
            self.assertTrue(permission.is_sensitive(name), name)
        for name in ("General Medicine", "Dermatology", "Paediatrics", "Orthopaedics", "ENT", None):
            self.assertFalse(permission.is_sensitive(name), name)

    def test_in_hindi(self):
        reply = self.identified("मुझे किसी और के लिए Dr Anil Rao को दिखाना है", "hi-IN")
        self.assertIn("मरीज़ आपके कौन हैं", reply)
        reply = self.say("वो मेरी सास हैं")
        self.silent(reply)
        self.assertEqual(self.relation(), "mother-in-law")
        self.assertIsNotNone(self.offered())

    def test_it_was_for_them_after_all(self):
        self.identified("I need to book Dr Anil Rao for someone else")
        self.assertIn("There is already a visit booked with", self.say("oh sorry, it's me"))

    def test_a_busy_time_does_not_say_why(self):
        for request, told in (("I need to book Dr Neha Shah", True), ("I need to book Dr Neha Shah for my mother", False)):
            self.identified(request)
            with patch("hospital_link.book", side_effect=hospital_link.Refused("patient_double_booked")):
                reply = self.say("yes confirm")
            self.assertEqual("another appointment" in reply, told, reply)
            self.assertRegex(reply, "Say yes confirm to book|Shall I book")
            kept = self.db.execute("SELECT reply FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (self.call,)).fetchone()[0]
            self.assertIn("Say yes confirm to book", kept)      # what a Hindi call is translated from
            self.assertNotIn("इस उत्तर", hindi.localize(kept))

    def test_what_to_bring_does_not_name_the_department_of_another_visit(self):
        self.identified("I need to book Dr Neha Shah for my mother")
        self.assertNotIn("General Medicine", self.say("what should she bring?"))

    def test_another_request_is_not_taken_for_the_answer(self):
        self.identified("I need to book Dr Anil Rao for someone else")
        self.assertNotIn("Say yes confirm to book", self.say("cancel my appointment"))
        self.assertIsNone(self.offered())

    def test_each_patient_on_a_call_has_their_own(self):
        self.identified("I need to book Dr Neha Shah")
        self.assertIn("is confirmed", self.say("yes confirm"))
        rohan = self.hospital.register("Rohan Verma", "2016-03-03", self.phone)
        self.say("also book my son with Dr Kavita Iyer")
        self.assertIn("date of birth", self.say("same number"))
        reply = self.say("3 March 2016")
        self.assertNotIn("who is the patient to you", reply)
        kept = self.db.execute("SELECT relations FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
        self.assertEqual(kept.get(str(rohan)), "son", (kept, reply))
        self.assertNotIn(str(self.asha), kept)
        self.assertEqual(len(more_visits.booked(self.db, self.call)), 1)
