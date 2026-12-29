"""Exercise the guest booking sequence through the reception HTTP endpoint."""
import os
import re
from unittest.mock import patch

import hospital_fake
from test_hospital_link import ConnectedCase


class DepartmentFirst(ConnectedCase):
    @classmethod
    def setUpClass(cls):
        # Give the stand-in the full demo catalogue before it generates open slots.
        departments = hospital_fake.DEPARTMENTS.copy()
        doctors = hospital_fake.DOCTORS.copy()
        for code, name, hindi, doctor, doctor_hi in (
            ("skin", "Dermatology", "त्वचा रोग", "Meera Kapoor", "मीरा कपूर"),
            ("bone", "Orthopaedics", "हड्डी रोग", "Karan Patel", "करण पटेल"),
            ("child", "Paediatrics", "बाल रोग", "Maya Singh", "माया सिंह"),
            ("ent", "ENT", "ईएनटी", "Rahul Bose", "राहुल बोस"),
        ):
            key = len(departments) + 1
            departments.append(dict(departments[0], id=key, code=code, name=name, name_hi=hindi))
            doctors.append(dict(doctors[0], id=len(doctors) + 1, code=doctor.split()[-1].lower(),
                                name="Dr " + doctor, name_hi="डॉ " + doctor_hi,
                                department_id=key, department_code=code))
        cls.enterClassContext(patch.object(hospital_fake, "DEPARTMENTS", departments))
        cls.enterClassContext(patch.object(hospital_fake, "DOCTORS", doctors))
        super().setUpClass()

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))
        self.intent.return_value = "other"  # do not supply a booking intent for the specialty answer

    def test_generic_request_then_specialty(self):
        for answer, department in (
            ("Dermatologist.", "Dermatology"), ("General Medicine", "General Medicine"),
            ("Eye clinic", "Ophthalmology"), ("Orthopaedics", "Orthopaedics"),
            ("Paediatrician", "Paediatrics"), ("ENT", "ENT"),
        ):
            with self.subTest(answer):
                self.new_call(patient=False)
                first = self.turn("appointment.")
                self.assertIn("department", first.lower())
                self.assertNotRegex(first.lower(), "mobile|patient id|date of birth")
                preview = self.turn(answer)
                self.assertIn(department, preview)
                self.assertEqual(len(re.findall(r"\d+:\d\d", preview)), 1, preview)
                self.assertIn("patient ID", preview)
                self.assertNotIn("Shall I book", preview)
                self.assertIsNone(self.offered())
                self.assertIsNone(self.db.execute("SELECT 1 FROM slot_holds WHERE call_id=%s", (self.call,)).fetchone())

    def test_named_doctor_instead_of_department_keeps_requested_time(self):
        self.new_call(patient=False)
        self.assertIn("department", self.turn("Book an appointment tomorrow at 10:30 AM").lower())
        preview = self.turn("Dr Neha Shah")
        self.assertRegex(preview, r"Dr Neha Shah.*tomorrow at 10:30 AM.*patient ID")
        self.assertIsNone(self.offered())

    def test_hindi_guest_can_answer_with_a_specialty(self):
        self.new_call("hi-IN", patient=False)
        first = self.turn("अपॉइंटमेंट बुक करना है")
        self.assertIn("विभाग", first)
        self.assertNotRegex(first, "मोबाइल|आईडी")
        preview = self.turn("त्वचा रोग")
        self.assertIn("मीरा कपूर", preview)
        self.assertIn("आईडी", preview)
        self.assertIsNone(self.offered())

    def test_a_known_patient_hears_once_about_the_visit_they_already_have(self):
        """Identified first, department after: a second skin visit was booked 45 minutes after the first, without a word."""
        self.new_call()
        self.turn("Book an appointment with Dr Meera Kapoor")
        self.assertIn("confirmed", self.turn("yes confirm"))
        first = self.patient
        self.new_call()
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (first, self.call))      # the same person calls again
        self.assertIn("department", self.turn("appointment.").lower())
        reply = self.turn("Dermatologist.")
        self.assertIn("already a visit booked with Dr Meera Kapoor", reply)
        self.assertIsNotNone(self.offered())            # they may still want a second one, and say so
        self.assertNotIn("already a visit booked", self.turn("Dermatology tomorrow please"))
