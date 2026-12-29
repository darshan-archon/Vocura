"""Exercise the real admissions, spoken-turn and booking paths with a synthetic hospital."""
import unittest
from datetime import date
from uuid import uuid4

import hindi
import registration_flow as flow
from test_hospital_link import ConnectedCase


class Details(unittest.TestCase):
    def test_fields_in_different_orders(self):
        for sentence in (
            "Hi, I'm Priya Shah, first visit, my mobile is 9865432101, born 14 May 1998.",
            "My name is Priya Shah and my date of birth is 14 May 1998 and my number is 9865432101",
            "9865432101, 14/05/1998, my name is Priya Shah",
            "Mera naam Priya Shah hai aur mobile 9865432101, DOB 14 May 1998",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(flow.details(sentence), ("9865432101", "Priya Shah", date(1998, 5, 14)))

    def test_not_a_registration(self):
        for sentence in ("Book Dr Rao for 14 May 2031", "I'm Ravi Rao, booking for my sister",
                         "I'm not a new patient", "I am feeling dizzy"):
            self.assertEqual(flow.details(sentence), (None, None, None), sentence)

    def test_hindi_prompts(self):
        for line in [flow.REVIEW, flow.BOTH, flow.NAME_BIRTH, flow.REPAIR,
                     "Priya Shah, born 14 May 1998, mobile ending in 2 1 0 1. Is that correct?",
                     "Born 14 May 1998, mobile ending in 2 1 0 1. Is that correct?"]:
            self.assertNotIn("पुष्टि नहीं हो सकी", hindi.localize(line), line)


class Registration(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.new_call(patient=False)
        self.mobile = "98" + str(uuid4().int)[:8]

    def draft(self):
        return self.db.execute("SELECT stage,name,phone,born,draft_kind FROM hospital_sessions WHERE call_id=%s",
                               (self.call,)).fetchone()

    def test_one_request_one_review_one_confirmation(self):
        initial = len(self.hospital.patients)
        reply = self.turn(f"I'm Priya Shah, new patient, born 14 May 1998, mobile {self.mobile}. Book Dr Anil Rao tomorrow")
        self.assertIn("Priya Shah", reply)
        self.assertIn("1998", reply)
        self.assertNotIn(self.mobile, reply)
        self.assertEqual(initial, len(self.hospital.patients))
        self.assertIn("registered", self.turn("yes"))
        self.assertEqual(initial + 1, len(self.hospital.patients))
        self.assertIsNotNone(self.offered())
        self.assertIn("confirmed", self.turn("yes confirm"))
        self.assertEqual(1, self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0])

    def test_correct_just_year(self):
        first = self.turn("I'm Priya Shah, this is my first visit. Book an eye appointment tomorrow.")
        self.assertIn("date of birth", first)
        reply = self.turn(f"My phone is {self.mobile} and date of birth is 14 May 1998")
        self.assertIn("Priya Shah", reply)
        self.assertIn("1997", self.turn("Actually it's 1997"))
        self.assertEqual(self.draft(), ("confirm_name", "Priya Shah", self.mobile, date(1997, 5, 14), "new"))
        self.assertIn("registered", self.turn("yes"))
        self.assertEqual(self.draft()[-1], None)

    def test_returning_volunteered_both(self):
        patient = self.hospital.register("Tara Shah", "1998-05-14", self.mobile)
        self.turn("I need to see Dr Neha Shah")
        line = self.turn(f"My number is {self.mobile} and I was born 14 May 1998")
        self.assertIn("ending in", line)
        self.assertNotIn("Tara", line)
        self.turn("yes")
        self.assertEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0], patient)
        self.assertIsNotNone(self.offered())

    def test_reject_duplicate_and_never_open_existing(self):
        self.hospital.register("Priya Shah", "1998-05-14", self.mobile)
        size = len(self.hospital.patients)
        self.turn(f"New patient, my name is Priya Shah, born 14 May 1998, mobile {self.mobile}. Book Dr Anil Rao")
        self.turn("yes")
        self.assertEqual(self.draft()[0], "failed")
        self.assertEqual(len(self.hospital.patients), size)
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_answer_combined_question_in_two_turns(self):
        reply = self.turn(f"New patient, mobile {self.mobile}. Book Dr Anil Rao")
        self.assertIn("full name and date of birth", reply)
        self.assertIn("date of birth", self.turn("Kiran Sharma"))
        reply = self.turn("14 May 1998")
        self.assertIn("Kiran Sharma", reply)
        self.assertEqual(self.draft(), ("confirm_name", "Kiran Sharma", self.mobile, date(1998, 5, 14), "new"))
        self.assertIn("registered", self.turn("yes"))

    def test_no_action_after_withdrawal(self):
        size = len(self.hospital.patients)
        self.turn(f"New patient, my name is Priya Shah, born 14 May 1998, mobile {self.mobile}. Book Dr Anil Rao")
        self.turn("never mind")
        self.turn("yes")
        self.assertEqual(len(self.hospital.patients), size)
        self.assertIsNone(self.offered())

    def test_switch_patient_drops_the_draft_only(self):
        self.turn(f"New patient, my name is Priya Shah, born 14 May 1998, mobile {self.mobile}. Book Dr Anil Rao tomorrow")
        self.assertEqual(self.draft()[0], "confirm_name")
        before = self.db.execute("SELECT clinic,preferred_date FROM calls WHERE id=%s", (self.call,)).fetchone()
        reply = self.turn("Actually this is for my mother")
        self.assertEqual(self.draft(), ("phone", None, None, None, None), reply)
        self.assertEqual(self.db.execute("SELECT clinic,preferred_date FROM calls WHERE id=%s", (self.call,)).fetchone(), before)

    def test_saying_no_then_yes_is_not_a_confirmation(self):
        n = len(self.hospital.patients)
        self.turn(f"New patient, my name is Priya Shah, born 14 May 1998, mobile {self.mobile}. Book Dr Anil Rao")
        self.turn("no")
        self.turn("yes")
        self.assertEqual(len(self.hospital.patients), n)
        self.assertIsNone(self.offered())

    def test_unauthenticated_visit_selection_is_never_guessed(self):
        response = self.client.post("/api/calls", json={"appointment_id": 99})
        self.assertEqual(response.status_code, 409)

    def test_no_offer_conflict_with_previous_booking(self):
        self.turn(f"New patient, my name is Priya Shah, born 14 May 1998, mobile {self.mobile}. Book Dr Anil Rao")
        self.turn("yes")
        first_time = self.offered()[1]
        self.assertIn("confirmed", self.turn("yes confirm"))
        self.new_call(patient=False)
        self.turn("Book Dr Neha Shah")
        self.turn(f"My number is {self.mobile} and I was born 14 May 1998")
        self.turn("yes")
        self.assertNotEqual(self.offered()[1], first_time)
