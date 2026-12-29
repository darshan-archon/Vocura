"""Patients choose a time in conversation, then confirm it once."""
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import doctor_choice
import account
import hospital_link
import public_schedule
import spoken_time
from speech_rules import surface
from test_hospital_link import ConnectedCase


class SpokenSelection(unittest.TestCase):
    def test_unique_and_ambiguous_times_in_public_answer(self):
        starts = ["2026-12-29T10:30:00", "2026-12-29T16:00:00"]
        for text, indices in (
            ("Book the morning one", [0]), ("Book 10:30", [0]), ("Book the 4 pm slot", [1]),
            ("I'll take the evening one", [1]), ("shaam wala book kar do", [1]),
            ("सुबह वाला बुक कर दो", [0]), ("शाम का स्लॉट बुक करें", [1]), ("book 11:30", []),
            ("yes", None), ("do not book 10:30", None), ("book 4 but not Friday", None),
            ("cancel the 10:30 one", None), ("book the evening one for my mother", None),
            ("book 4 I can't breathe", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(public_schedule.time_choice(surface(text), starts), indices)
        self.assertEqual(public_schedule.time_choice("book the morning one", [starts[0]] * 2), [0, 1])

    def test_exact_time_outweighs_earliest(self):
        rows = [("a",), ("b",)]
        mornings = {"a": [datetime(2026, 12, 29, 9)], "b": [datetime(2026, 12, 29, 10, 30)]}
        with patch("waitlist.choices", side_effect=lambda db, key, *a, **k: mornings[key]):
            self.assertEqual(doctor_choice.earliest(None, rows, None, "morning"), rows[0])
            self.assertEqual(doctor_choice.earliest(None, rows, None, "morning", spoken_time.clock("10:30 am")), rows[1])

    def test_public_evenings_exclude_early_afternoon(self):
        slots = [datetime(2026, 12, 29, hour) for hour in (12, 13, 16, 17)]
        with patch("waitlist.choices", return_value=slots):
            self.assertEqual(public_schedule.openings(None, "clinic", None, "evening"), [slots[2]])

    def test_do_not_autopick_for_qualified_requests(self):
        for text in ("book a female doctor", "book the same doctor", "which doctor can i see",
                     "not an eye appointment", "बुक नहीं करना है", "lady doctor ka appointment"):
            self.assertFalse(doctor_choice.direct_booking(text), text)


class EfficientBooking(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))
        self.tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)

    def test_guest_hears_matching_public_time_before_identity_without_reserving_it(self):
        self.new_call(patient=False)
        reply = self.turn("Book an appointment with Dr Rao tomorrow at 10:30 AM")
        self.assertRegex(reply, r"Dr Anil Rao in General Medicine .*tomorrow at 10:30 AM.*mobile")
        self.assertNotIn("Shall I book", reply)
        self.assertIsNone(self.offered())
        self.assertFalse(self.db.execute("SELECT 1 FROM slot_holds WHERE call_id=%s", (self.call,)).fetchone())
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.turn("Yes")
        self.assertIsNone(self.offered())

    def test_preview_respects_another_callers_hold_and_stale_schedule(self):
        self.new_call()
        self.turn("Book an appointment with Dr Rao tomorrow morning")
        self.assertEqual(self.offered()[1].strftime("%H:%M"), "09:30")
        self.new_call(patient=False)
        reply = self.turn("Book an appointment with Dr Rao tomorrow morning")
        self.assertIn("tomorrow at 10:00 AM", reply)
        with patch("public_schedule.current", return_value=False):
            self.assertEqual(public_schedule.booking_preview(self.db, self.call, "en-IN"), "")

    def test_guest_preview_is_localized_in_hindi(self):
        self.new_call("hi-IN", patient=False)
        reply = self.turn("मुझे कल सुबह 10:30 बजे डॉ अनिल राव से मिलना है")
        self.assertIn("अनिल राव", reply)
        self.assertIn("10:30", reply)
        self.assertNotIn("पुष्टि नहीं हो सकी", reply)
        self.assertIsNone(self.offered())

    def test_direct_request_offers_a_time_without_an_extra_doctor_menu(self):
        self.new_call()
        reply = self.turn("Book an eye appointment tomorrow morning")
        self.assertIn("Ophthalmology with", reply)
        self.assertNotIn("Which doctor", reply)
        self.assertNotIn("option two", reply.lower())
        self.assertEqual(self.offered()[1].date(), self.tomorrow)
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("confirmed", self.turn("Yes"))

    def test_decline_or_another_slot_changes_offer_and_still_needs_consent(self):
        for request, refusal in (("Book a visit with Dr Iyer tomorrow morning", "No."),
                                 ("Book an eye appointment tomorrow morning", "Another time please")):
            with self.subTest(request=request):
                self.new_call()
                first = self.turn(request)
                self.assertEqual(first.count(" AM"), 1, first)
                clinic, before, _ = self.offered()
                alternative = self.turn(refusal)
                self.assertEqual(alternative.count(" AM"), 1, alternative)
                current, after, _ = self.offered()
                self.assertEqual((current, after.date()), (clinic, before.date()))
                self.assertGreater(after, before)
                self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
                self.assertIn("confirmed", self.turn("Yes"))
                self.assertEqual(self.db.execute("SELECT starts FROM bookings WHERE call_id=%s",
                                                 (self.call,)).fetchall(), [(after,)])

    def test_hindi_decline_and_ambiguous_alternative_do_not_consent(self):
        self.new_call("hi-IN")
        self.turn("मुझे कल सुबह डॉ अनिल राव से मिलना है")
        before = self.offered()[1]
        reply = self.turn("नहीं।")
        self.assertTrue(self.offered(), reply)
        self.assertGreater(self.offered()[1], before)
        self.assertNotIn("दूसरा विकल्प", reply)
        self.turn("पहला या दूसरा")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_a_caller_who_wants_a_certain_kind_of_doctor_is_asked(self):
        for said in ("I want to see a specific eye specialist", "Book an eye appointment with a female doctor"):
            with self.subTest(said):
                self.new_call()
                self.assertIn("Which doctor", self.turn(said))
                self.assertIsNone(self.offered())

    def test_recognized_patient_hears_one_natural_offer_and_can_retry(self):
        patient = self.hospital.register("Sita Verma", "1985-04-02", "97" + str(uuid4().int)[:8])
        subject = str(uuid4())
        account.keep(self.db, subject, patient, self.hospital.patients[patient]["mrn"], "code")
        with patch("v4.visitor", return_value={"subject": subject}):
            self.call = self.client.post("/api/calls", json={}, headers={"Authorization": "Bearer temporary"}).json()["call"]
        key = uuid4()
        request = "Book an appointment with Dr Rao tomorrow at 10:00 AM"
        offer = self.turn(request, key)
        self.assertIn("Dr Anil Rao", offer)
        self.assertIn("10:00", offer)
        self.assertIn("Shall I book", offer)
        self.assertNotRegex(offer, "Say yes|Option two|birth|patient ID|mobile number")
        self.assertEqual(self.turn(request, key), offer)
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("confirmed", self.turn("yes"))

    def test_website_choice_keeps_exact_doctor_day_clock_english_and_hindi(self):
        for language, request in (
            ("en-IN", f"Book an appointment with Dr Anil Rao on {self.tomorrow:%d %B} at 10:30 AM"),
            ("hi-IN", f"मुझे {self.tomorrow.day} " +
             "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()[self.tomorrow.month - 1] +
             " को सुबह 10:30 बजे डॉ अनिल राव से मिलना है"),
        ):
            with self.subTest(language=language):
                self.everyone_hung_up()
                self.new_call(language)
                reply = self.turn(request)
                self.assertTrue(self.offered(), reply)
                clinic, start, _ = self.offered()
                self.assertEqual((clinic, start.date(), start.hour, start.minute), ("h-rao", self.tomorrow, 10, 30))
                self.assertNotIn("Option two", reply)

    def test_public_time_to_booking_does_not_change_slot(self):
        self.new_call(patient=False)
        self.intent.return_value = "other"
        reply = self.turn("Is Dr Rao available tomorrow morning?")
        self.assertIn("Rao", reply)
        self.assertIsNone(self.db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIsNone(self.offered())
        self.intent.return_value = "book"
        reply = self.turn("Book the morning one")
        chosen = self.db.execute("SELECT clinic,preferred_date,wanted_time FROM calls WHERE id=%s", (self.call,)).fetchone()
        self.assertEqual(chosen, ("h-rao", self.tomorrow, "at 09:30"), reply)
        self.assertFalse(self.offered())

    def test_correcting_only_the_day_keeps_the_doctor_and_gets_fresh_consent(self):
        self.new_call()
        self.turn("Book an appointment with Dr Iyer tomorrow morning")
        original = self.offered()
        self.assertEqual(original[0], "h-iyer")
        self.turn("Actually make it the day after tomorrow")
        revised = self.offered()
        self.assertEqual(revised[0], original[0])
        self.assertEqual(revised[1].date(), self.tomorrow + timedelta(days=1))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("confirmed", self.turn("Yes"))

    def test_repeat_doctor_uses_only_the_linked_patients_last_completed_visit(self):
        self.new_call()
        slot = next(s["id"] for s in self.hospital.slots.values() if s["doctor_id"] == 4 and s["status"] == "open")
        visit = self.hospital.desk_book(slot, self.patient)
        self.hospital.appointments[visit]["status"] = "completed"
        hospital_link.step()
        with patch("recognition.linked_patient", return_value=self.patient):
            reply = self.turn("Book the same doctor as last time tomorrow evening")
        self.assertIn("Dr Arjun Mehta", reply)
        self.assertEqual(self.offered()[1], datetime.combine(self.tomorrow, spoken_time.FROM_EVENING))

    def test_no_history_lookup_for_a_relative_or_unlinked_caller(self):
        self.new_call()
        with patch("hospital_link.request") as lookup, patch("recognition.linked_patient", return_value=None):
            self.assertFalse(doctor_choice.recall_previous(self.db, self.call, "Book my previous doctor"))
            lookup.assert_not_called()
        with patch("recognition.linked_patient") as linked:
            for words in ("book the same doctor for my mother", "not the same doctor", "book his previous doctor"):
                self.assertFalse(doctor_choice.recall_previous(self.db, self.call, words), words)
            linked.assert_not_called()
