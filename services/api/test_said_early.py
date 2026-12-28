"""What a caller says before it is asked for, and visits that already exist. No database and no model."""
import unittest
from unittest.mock import patch

import redact
import steps
import turn_plan

ROWS = [("h-DOC-1", "General Medicine", "Dr Anil Rao", "general", "डॉ अनिल राव"),
        ("h-DOC-3", "Ophthalmology", "Dr Meera Shah", "eye", "डॉ मीरा शाह")]


class NameSaidEarly(unittest.TestCase):
    def named(self, *texts):
        with patch.object(steps.doctor_choice, "catalogue", return_value=ROWS):
            return steps.patient_named(None, list(texts))

    def test_the_name_is_kept(self):
        for text, name in (("It is for Charan.", "Charan"), ("I need an appointment for Charan Reddy.", "Charan Reddy"),
                           ("The patient's name is Asha", "Asha"), ("चरण के लिए।", "चरण"), ("यह चरण रेड्डी के लिए है", "चरण रेड्डी")):
            self.assertEqual(self.named(text), name, text)

    def test_the_latest_name_wins(self):
        self.assertEqual(self.named("It is for Charan.", "Sorry, it is for Asha."), "Asha")

    def test_other_things_a_visit_is_for_are_not_names(self):
        for text in ("I want to book an appointment for Monday.", "It is for my mother.", "for Dr Rao", "for Ophthalmology",
                     "It is for General Medicine", "It is for tomorrow", "for Cardiology", "मेरी माँ के लिए", "कल के लिए",
                     "सीने में दर्द के लिए", "जांच के लिए", "डॉक्टर के लिए", "दवाई के लिए"):
            self.assertIsNone(self.named(text), text)

    def test_the_caller_is_not_the_patient_when_someone_else_is_mentioned(self):
        self.assertIsNone(self.named("My name is Ravi.", "It is for my mother."))

    def test_only_a_bare_name_passes_the_clinical_reading(self):
        with patch.object(steps.doctor_choice, "catalogue", return_value=ROWS):
            self.assertTrue(steps.only_names_someone(None, "चरण के लिए।", "confirm_phone"))
            self.assertTrue(steps.only_names_someone(None, "It is for Charan.", "confirm_phone"))
            for text in ("सीने में दर्द के लिए", "It is for chest pain", "It is for Charan, he is bleeding", "छाले के लिए",
                         "बुखार के लिए", "It is for Charan who fell down"):
                self.assertFalse(steps.only_names_someone(None, text, "confirm_phone"), text)
            self.assertFalse(steps.only_names_someone(None, "It is for Charan.", "offer"))

    def test_the_number_stays_hidden_when_the_name_is_said_with_it(self):
        self.assertTrue(redact.READBACK.match("Okay, for Charan. I heard 6 0 0 0 1, 2 3 4 5 6. Is that right?"))
        self.assertNotIn("23456", redact.redact("no, the last digits are 2 3 4 5 6",
                                                "Okay, for Charan. I heard 6 0 0 0 1, 2 3 4 5 6. Is that right?"))

    def test_yes_in_more_words(self):
        for text in ("हाँ, सही है।", "Yes, that is right.", "yes that's right", "बिल्कुल सही"):
            self.assertTrue(steps.only_agrees(text) or steps.agrees(text), text)
        self.assertFalse(steps.only_agrees("नहीं, सही नहीं है"))


class VisitsThatExist(unittest.TestCase):
    def kinds(self, text):
        plan = turn_plan.read_words(text, ROWS, {})
        return plan.kinds(), plan.transition

    def test_cancel_and_move_whoever_it_belongs_to(self):
        for text, kind in (("My friend has booked an appointment. And I want to cancel it.", "cancel"),
                           ("I want to cancel it.", "cancel"), ("Please cancel my mother's appointment.", "cancel"),
                           ("Cancel his booking please", "cancel"), ("मेरे दोस्त ने अपॉइंटमेंट बुक किया है, उसे कैंसल करना है।", "cancel"),
                           ("We have an appointment tomorrow, can you move it to Friday?", "reschedule"),
                           ("I have a booking and I need to postpone it.", "reschedule")):
            self.assertEqual(self.kinds(text)[0], {kind}, text)

    def test_a_visit_they_already_have_is_not_a_request_for_one(self):
        for text in ("My friend has booked an appointment.", "I already have an appointment.", "She has an appointment."):
            self.assertEqual(self.kinds(text), (set(), "booked"), text)

    def test_asking_for_a_visit_still_books(self):
        for text in ("Can I have an appointment?", "I want to book an appointment.", "Could we have an appointment tomorrow?",
                     "I already have an appointment but I want to book another one."):
            self.assertIn("book", self.kinds(text)[0], text)

    def test_asking_how_cancelling_works_is_a_question(self):
        self.assertEqual(self.kinds("Can I cancel an appointment on the phone?")[0], {"info"})

    def test_cancel_it_stops_the_booking_in_progress(self):
        for text in ("cancel it", "ok cancel it please", "just cancel", "इसे कैंसल कर दो"):
            self.assertTrue(steps.JUST_IT.fullmatch(text), text)
        for text in ("cancel my appointment", "cancel my old visit", "cancel it tomorrow"):
            self.assertFalse(steps.JUST_IT.fullmatch(text), text)


if __name__ == "__main__":
    unittest.main()
