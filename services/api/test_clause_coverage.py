"""A two-part question gets both parts answered or neither silently dropped (remediation, 21 Dec)."""
import os
from unittest import TestCase
from unittest.mock import patch

import enquiry
import test_hospital_desk
from test_hospital_link import ConnectedCase


class MissedTopics(TestCase):
    def test_finds_the_clause_no_reader_answered(self):
        self.assertEqual(enquiry.missed_topics("consultation fee kitna hai aur payment UPI se ho jayega?",
                                               ["payment_methods"]), ["consultation_fee"])
        self.assertEqual(enquiry.missed_topics("Does parking accept UPI? Also, where should I take the reports?",
                                               [], ["parking_payment"]), ["report_collection"])

    def test_leaves_answered_negated_and_single_questions_alone(self):
        self.assertEqual(enquiry.missed_topics("Where is the canteen, and till what time is the pharmacy open?",
                                               ["canteen", "pharmacy"]), [])
        self.assertEqual(enquiry.missed_topics("where is parking and I don't want to book", ["parking"]), [])
        self.assertEqual(enquiry.missed_topics("Where is the pharmacy?", ["pharmacy"]), [])
        self.assertEqual(enquiry.missed_topics("where is parking and can you cancel my booking", ["parking"]), [])


class BothPartsAnswered(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def test_fee_and_payment(self):
        reply = self.spoken("What is the consultation fee and can I pay by UPI?")["reply"]
        self.assertIn("500", reply)
        self.assertIn("UPI", reply)

    def test_parking_payment_and_reports(self):
        reply = self.spoken("Does parking accept UPI? Also, where should I take the reports?")["reply"]
        self.assertIn("parking", reply.lower())
        self.assertRegex(reply.lower(), r"report|collection")


class RepeatRereadsTheSameGuide(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def test_say_that_again_repeats_the_answer_not_an_abstention(self):
        first = self.spoken("When is the OPD open?")["reply"]
        again = self.spoken("say that again")["reply"]
        self.assertIn("Monday", first)
        self.assertIn("Monday", again)


class ListedDoctorsAreRemembered(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def test_he_after_two_doctors_names_both(self):
        listed = self.spoken("Which doctors are in General Medicine?")["reply"]
        self.assertIn("Rao", listed)
        reply = self.spoken("Is he available tomorrow?")["reply"]
        self.assertIn("Rao", reply)
        self.assertIn(" or ", reply)

    def test_pehle_wale_is_the_first_listed_doctor(self):
        self.spoken("General medicine mein kaun kaun se doctor hain?")
        reply = self.spoken("Unme se pehle wale doctor kal available hain kya?")["reply"]
        self.assertNotIn("मोबाइल", reply)
        self.assertNotIn("mobile", reply)
        self.assertRegex(reply, r"राव|Rao|उपलब्ध|खाली|समय|opening")
        self.assertIsNone(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone())


class RelativeAsBackground(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def test_the_question_about_the_relative_is_answered(self):
        reply = self.spoken("I'm bringing my grandfather for his first appointment. He uses a walking frame. "
                            "What's the easiest way into the building?")["reply"]
        self.assertIn("step-free", reply)
        self.assertNotIn("patient's details", reply)

    def test_whose_details_still_gets_the_relative_rule(self):
        reply = self.spoken("I want to book an appointment for my mother, whose details should I give?")["reply"]
        self.assertNotIn("step-free", reply)
