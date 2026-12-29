"""Reception's fast paths must still reach the normal authorization and booking gates."""
import re
import unittest
from unittest.mock import patch
from uuid import uuid4

import account
import recognition
from test_hospital_link import ConnectedCase, SERVICE


class Numbers(unittest.TestCase):
    def test_private_answers_to_default_question(self):
        for text in ("2410001", "96326", "9632678901", "nine six three two six"):
            self.assertNotIn(text, recognition.transcript(text, "There's a slot tomorrow. " + recognition.ASK))

    def test_patient_ids(self):
        for text in ("My patient ID is 2410001, book tomorrow at 11", "मेरा पेशेंट आईडी २४१०००१ है",
                     "patient id two four one triple zero one", "mrn 24 10 001", "mera patient id hai 2410001"):
            self.assertEqual(recognition.patient_id(text), "2410001", text)
            self.assertNotIn("2410001", recognition.transcript(text))
        for text in ("my number is 9845012345", "my code is 241001", "patient id 241000",
                     "patient id 2410001 mrn 2410002", "my patient ID is lost"):
            self.assertIsNone(recognition.patient_id(text), text)


class Recognized(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.phone = "97" + str(uuid4().int)[:8]
        self.patient = self.hospital.register("Asha Verma", "1985-04-02", self.phone)
        self.mrn = self.hospital.patients[self.patient]["mrn"]
        self.subject = str(uuid4())

    def open(self, headers=None, **values):
        response = self.client.post("/api/calls", json=values, headers=headers or {})
        response.raise_for_status()
        self.call = response.json()["call"]

    def linked(self, **intake):
        account.keep(self.db, self.subject, self.patient, self.mrn, "code")
        with patch("v4.visitor", return_value={"subject": self.subject}):
            self.open({"Authorization": "Bearer temporary"}, **intake)

    def attached(self):
        return self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0]

    def otp(self):
        messages = [m for m in self.hospital.messages if m["patient_id"] == self.patient and m["kind"] == "verification"]
        return re.search(r"\d{6}", messages[-1]["body"])[0]

    def test_linked_booking_is_one_confirmation(self):
        self.linked()
        self.assertIsNone(self.attached())
        answer = self.turn("Book an appointment with Dr Rao tomorrow")
        self.assertEqual(self.attached(), self.patient, answer)
        self.assertIsNotNone(self.offered(), answer)
        self.turn("yes")
        self.assertEqual(self.db.execute("SELECT his_patient FROM bookings WHERE call_id=%s", (self.call,)).fetchone(),
                         (self.patient,))

    def test_same_doctor(self):
        slot = next(s["id"] for s in self.hospital.slots.values() if s["doctor_id"] == 4 and s["status"] == "open")
        prev = self.hospital.desk_book(slot, self.patient)
        self.hospital.appointments[prev]["status"] = "completed"
        self.linked()
        answer = self.turn("Book the same doctor as last time tomorrow evening")
        self.assertIn("Dr Arjun Mehta", answer)
        self.assertEqual(self.offered()[0], "h-mehta")

    def test_same_doctor_and_time(self):
        slot = next(s["id"] for s in self.hospital.slots.values()
                    if s["doctor_id"] == 4 and s["status"] == "open" and s["starts"].strftime("%H:%M") == "10:30")
        prev = self.hospital.desk_book(slot, self.patient)
        self.hospital.appointments[prev]["status"] = "completed"
        self.linked()
        reply = self.turn("Book the same doctor at the same time the day after tomorrow")
        self.assertIsNotNone(self.offered(), reply)
        self.assertEqual((self.offered()[0], self.offered()[1].strftime("%H:%M")), ("h-mehta", "10:30"))

    def test_no_family_autofill(self):
        self.linked()
        answer = self.turn("Book an appointment for my mother tomorrow")
        self.assertIsNone(self.attached(), answer)
        self.assertNotIn("Asha", answer)

    def test_unlink_relink_and_expiry(self):
        self.linked(appointment_id=42)
        self.assertEqual(recognition.selected_visit(self.db, self.call, self.patient), 42)
        self.assertIsNone(recognition.selected_visit(self.db, self.call, self.patient + 1))
        self.assertEqual(recognition.linked_patient(self.db, self.call), self.patient)
        account.keep(self.db, self.subject, self.patient, self.mrn, "code")
        self.assertIsNone(recognition.linked_patient(self.db, self.call))
        self.linked()
        self.db.execute("UPDATE call_accounts SET expires_at=now() WHERE call_id=%s", (self.call,))
        self.assertIsNone(recognition.linked_patient(self.db, self.call))
        self.turn("Book an eye appointment")
        self.assertIsNone(self.attached())

    def test_no_booking_after_expiry(self):
        self.linked()
        self.turn("Book an eye appointment tomorrow")
        self.assertIsNotNone(self.offered())
        self.db.execute("UPDATE call_accounts SET expires_at=now() WHERE call_id=%s", (self.call,))
        self.turn("yes")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertFalse(any(a["patient_id"] == self.patient for a in self.hospital.appointments.values()))

    def test_session_revoked_during_code(self):
        self.linked()
        self.assertIn("code", self.turn("Cancel my appointment"))
        self.db.execute("DELETE FROM account_patients WHERE subject=%s", (self.subject,))
        self.assertIn("another check", self.turn(self.otp()))

    def test_linked_phone_token(self):
        with patch("permission.synthetic_hospital", return_value=True), patch("permission.demo_enabled", return_value=True):
            reply = self.client.post("/api/account/phone", json={"phone": self.phone, "date_of_birth": "1985-04-02"})
            token = reply.json()["token"]
            self.open({"Authorization": "Bearer " + token})
            answer = self.turn("Book an appointment tomorrow")
            self.assertIn("department", answer.lower())
            answer = self.turn("Eye clinic")
            self.assertEqual(self.attached(), self.patient, answer)
            self.client.delete("/api/account/session", headers={"Authorization": "Bearer " + token}).raise_for_status()
            self.assertIsNone(recognition.linked_patient(self.db, self.call))

    def test_synthetic_mrn_without_number(self):
        self.open()
        with patch("permission.synthetic_hospital", return_value=True):
            answer = self.turn("Book an eye appointment, my patient ID is " + self.mrn)
        self.assertEqual(self.attached(), self.patient, answer)
        self.assertIsNotNone(self.offered())
        self.assertNotIn("mobile", answer.lower())
        self.assertFalse(any(m["patient_id"] == self.patient for m in self.hospital.messages))

    def test_demo_unknown_id_does_not_attach(self):
        self.open()
        with patch("permission.synthetic_hospital", return_value=True):
            self.turn("Book an eye appointment tomorrow")
            self.assertIn("mobile", self.turn("Patient ID is 999999999999."))
        self.assertIsNone(self.attached())
        self.assertIsNone(self.offered())

    def test_local_demo_setting_without_hospital_confirmation_still_requires_code(self):
        self.open()
        with patch("permission.demo_enabled", return_value=True), patch("permission.synthetic_hospital", return_value=False):
            self.turn("Book an eye appointment tomorrow")
            self.assertIn("code", self.turn(f"Patient ID is {self.mrn}."))
        self.assertIsNone(self.attached())
        self.assertIsNone(self.offered())

    def test_combined_demo_id_and_mobile(self):
        self.open()
        with patch("permission.synthetic_hospital", return_value=True):
            answer = self.turn(f"Book an eye appointment. My patient ID is {self.mrn} and mobile number is {self.phone}")
        self.assertEqual(self.attached(), self.patient, answer)
        self.assertIsNotNone(self.offered(), answer)
        transcript = self.db.execute("SELECT said FROM turns WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertNotIn(self.mrn, transcript)
        self.assertNotIn(self.phone, transcript)

    def test_phone_id_resend(self):
        self.open(SERVICE, channel="phone", caller="+91" + self.phone)
        self.turn("Book an eye appointment")
        answer = self.turn(self.mrn)
        self.assertIn("code", answer)
        self.assertIsNone(self.db.execute("SELECT patient FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()[0])
        answer = self.turn("resend the code")
        self.assertIn("code", answer)
        self.assertEqual(len([m for m in self.hospital.messages if m["patient_id"] == self.patient]), 2)
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)

    def test_hospital_reset(self):
        self.linked()
        self.hospital.patients[self.patient]["mrn"] = "9999999"
        self.turn("Book an eye appointment")
        self.assertIsNone(self.attached())

    def test_mrn_challenge_rejects_reset(self):
        self.open()
        answer = self.turn("Book an eye appointment, my patient ID is " + self.mrn)
        self.assertIn("code", answer)
        self.hospital.patients[self.patient]["mrn"] = "9999999"
        self.turn(self.otp())
        self.assertIsNone(self.attached())
        self.assertIsNone(self.offered())
        self.assertFalse(self.db.execute("SELECT standing FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_mrn_challenge(self):
        self.open()
        answer = self.turn("Book an eye appointment tomorrow, my patient ID is " + self.mrn)
        self.assertIn("code", answer)
        self.assertIsNone(self.attached())
        self.assertNotIn(self.mrn, self.db.execute("SELECT said FROM turns WHERE call_id=%s", (self.call,)).fetchone()[0])
        code = self.otp()
        self.turn("000000" if code != "000000" else "111111")
        self.assertIsNone(self.attached())
        answer = self.turn(code)
        self.assertEqual(self.attached(), self.patient, answer)
        self.assertIsNotNone(self.offered(), answer)

    def test_wrong_id_never_exposes_a_patient(self):
        self.open()
        self.turn("Book an eye appointment tomorrow")
        answer = self.turn("My patient ID is 9999998")
        self.assertIn("code", answer)
        self.turn("123456")
        self.assertIsNone(self.attached())
        self.assertIsNone(self.offered())

    def test_registered_phone(self):
        self.open(SERVICE, channel="phone", caller="+91" + self.phone)
        answer = self.turn("Book an eye appointment")
        self.assertIn("patient ID", answer)
        answer = self.turn(self.mrn)
        self.assertIn("code", answer)
        self.assertNotIn(self.mrn, str(self.db.execute("SELECT said FROM turns WHERE call_id=%s", (self.call,)).fetchall()))
        self.assertIsNone(self.attached())
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)

    def test_registered_web_guest_can_answer_with_just_id(self):
        self.open()
        self.turn("Book an eye appointment tomorrow")
        self.assertIn("patient ID", self.turn("I'm already registered"))
        self.assertIn("code", self.turn(self.mrn))
        self.assertIsNone(self.attached())
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)
        self.assertIsNotNone(self.offered())

    def test_guest_can_answer_with_bare_id_immediately(self):
        self.open()
        answer = self.turn("Book an eye appointment tomorrow")
        self.assertIn("patient ID or registered mobile number", answer)
        self.assertIn("code", self.turn(self.mrn))
        self.assertIsNone(self.attached())
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)
        self.assertIsNotNone(self.offered())

    def test_visit_check_accepts_patient_id_by_default(self):
        self.open()
        self.assertIn("patient ID or registered mobile", self.turn("Check my appointment"))
        self.assertIn("code", self.turn(self.mrn))
        self.assertIsNone(self.attached())

    def test_ambiguous_id_requires_clarification(self):
        self.open()
        self.hospital.patients[self.patient]["mrn"] = self.phone[:7]
        self.turn("Book an eye appointment tomorrow")
        self.assertIn("last 3 digits", self.turn(self.phone[:7]))
        self.assertFalse(any(m["patient_id"] == self.patient for m in self.hospital.messages))
        self.assertIn("code", self.turn("yes"))
        self.assertIsNone(self.attached())
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)

    def test_ambiguous_mobile_accepts_last_three(self):
        self.open()
        self.turn("Book an eye appointment tomorrow")
        self.assertIn("last 3 digits", self.turn(self.phone[:7]))
        self.assertIn("Is that right", self.turn(self.phone[7:]))
        self.assertIsNone(self.attached())

    def test_guest_mobile_skips_readback_but_needs_dob(self):
        self.open()
        self.turn("Book an eye appointment tomorrow")
        answer = self.turn(self.phone + ".")
        self.assertIn("date of birth", answer)
        self.assertNotIn("Is that right", answer)
        self.assertIsNone(self.attached())
        self.turn("2nd April, 1985.")
        self.assertEqual(self.attached(), self.patient)
        self.assertIsNotNone(self.offered())

    def test_volunteered_mobile_not_asked_twice(self):
        self.open()
        answer = self.turn("Book an eye appointment tomorrow, my mobile number is " + self.phone)
        self.assertIn("date of birth", answer)
        self.assertIsNone(self.attached())

    def test_correct_mobile_before_dob(self):
        self.open()
        self.turn("Book an eye appointment tomorrow")
        self.turn("87" + self.phone[2:])
        answer = self.turn("Sorry my mobile number is " + self.phone)
        self.assertIn("date of birth", answer)
        self.assertIsNone(self.attached())
        self.turn("2nd April, 1985.")
        self.assertEqual(self.attached(), self.patient)

    def test_patient_finds_id_after_giving_mobile(self):
        self.open()
        self.turn("Book an eye appointment tomorrow")
        self.turn(self.phone)
        self.assertIn("code", self.turn("Actually my patient ID is " + self.mrn))
        self.assertIsNone(self.attached())
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)

    def test_volunteering_an_id_during_mobile_prompt(self):
        self.open()
        self.turn("Book Dr Neha Shah tomorrow")
        self.assertIn("patient ID", self.turn("I only have my patient ID"))
        self.assertIn("code", self.turn(self.mrn))
        self.assertIsNone(self.attached())

    def test_hindi_registered_phone(self):
        self.open(SERVICE, channel="phone", caller="+91" + self.phone, language="hi-IN")
        self.assertIn("आईडी", self.turn("नेत्र क्लिनिक में अपॉइंटमेंट बुक करें"))
        self.assertIn("कोड", self.turn(self.mrn))
        self.assertIsNone(self.attached())
        self.turn(self.otp())
        self.assertEqual(self.attached(), self.patient)

    def test_demo_line_and_mrn(self):
        self.open(SERVICE, channel="phone", caller="+91" + self.phone)
        with patch("permission.synthetic_hospital", return_value=True):
            self.turn("Book an eye appointment")
            answer = self.turn(self.mrn)
        self.assertEqual(self.attached(), self.patient, answer)
        self.assertIsNotNone(self.offered())

    def test_forgot_id(self):
        self.open(SERVICE, channel="phone", caller="+91" + self.phone)
        self.turn("Book an eye appointment")
        answer = self.turn("I forgot my patient ID")
        self.assertIn("date of birth", answer)
        self.assertIsNone(self.attached())
        self.turn("2 April 1985")
        self.assertEqual(self.attached(), self.patient)

    def test_change_buttons_target_the_selected_visit_after_verification(self):
        for operation, stage in (("Cancel", "cancel"), ("Move", "move")):
            with self.subTest(operation=operation):
                self.everyone_hung_up()
                slots = [s["id"] for s in self.hospital.slots.values()
                         if s["status"] == "open" and s["doctor_id"] == 1]
                first, selected = [self.hospital.desk_book(slot, self.patient) for slot in slots[:2]]
                self.linked(appointment_id=selected)
                self.assertIn("code", self.turn(operation + " my appointment"))
                answer = self.turn(self.otp())
                self.assertEqual(self.db.execute("SELECT stage,target FROM hospital_sessions WHERE call_id=%s",
                                                 (self.call,)).fetchone(), (stage, selected), answer)
                self.assertEqual(self.hospital.appointments[selected]["status"], "booked")
                if stage == "cancel":
                    self.turn("yes cancel it")
                    self.assertEqual(self.hospital.appointments[selected]["status"], "cancelled")
                self.assertEqual(self.hospital.appointments[first]["status"], "booked")

    def test_switching_from_linked_offer_to_family_discards_authorization(self):
        self.linked()
        self.turn("Book an appointment with Dr Rao tomorrow")
        self.assertIsNotNone(self.offered())
        answer = self.turn("Actually it's for my mother")
        self.assertIsNone(self.attached(), answer)
        self.assertIsNone(self.offered())
        self.assertIsNone(recognition.linked_patient(self.db, self.call))
        self.turn("yes")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_selected_visit_does_not_override_ownership(self):
        foreign = self.hospital.desk_book(next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open"))
        own = self.hospital.desk_book(next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open"), self.patient)
        self.linked(appointment_id=foreign)
        answer = self.turn("Cancel my appointment")
        self.assertIn("code", answer)
        self.assertIn("no longer available", self.turn(self.otp()))
        self.assertEqual(self.hospital.appointments[own]["status"], "booked")
        self.assertEqual(self.hospital.appointments[foreign]["status"], "booked")
