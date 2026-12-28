import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import day_wait
import hindi
import hospital_link
from test_hospital_link import ConnectedCase


class DayWaitTests(ConnectedCase):
    """A caller wants a full day: Vocura books the nearest time as a backup and moves them when their day opens."""

    def test_full_sync_holds_waitlist_lock_before_updating_the_catalogue(self):
        from psycopg import connect

        def catalogue(db):
            with connect() as other:
                locked = other.execute("SELECT pg_try_advisory_xact_lock(%s)",
                                       (hospital_link.WAITLIST_LOCK,)).fetchone()[0]
                self.assertFalse(locked)
        with patch.object(hospital_link, "sync_catalogue", side_effect=catalogue) as sync:
            hospital_link.step(full=True)
            sync.assert_called_once()

    def fill(self, day):
        """Book every General Medicine slot on `day` at the front desk; returns those appointment ids."""
        made = [self.hospital.desk_book(s["id"]) for s in list(self.hospital.slots.values())
                if s["starts"].date() == day and s["doctor_id"] in (1, 2) and s["status"] == "open"]
        hospital_link.step()
        return made

    def wanted_day(self, ahead):
        # Each test uses its own day: the fake hospital is shared by the class.
        return datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=ahead)

    def test_repeating_a_backup_time_includes_the_automatic_move(self):
        day = self.wanted_day(1)
        self.fill(day)
        self.new_call()
        self.turn(f"Book a general medicine appointment for {day:%A}")
        self.assertIn("waiting list", self.turn("earliest"))
        for words in ("repeat", "which doctor was that", "could you please repeat that", "maybe"):
            reply = self.turn(words)
            self.assertIn("waiting list", reply)
            self.assertIn("move your appointment", reply)
            self.assertNotIn("इस उत्तर", hindi.localize(reply))
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_evening_and_after_three_are_kept_when_the_day_is_full(self):
        """"After five on Thursday" with Thursday full was offered noon the next day, without a word about it."""
        day = self.wanted_day(4)
        self.fill(day)
        for said in ("in the evening", "after 3 pm"):
            with self.subTest(said):
                self.db.execute("UPDATE calls SET offered=NULL")        # the caller before is not holding the only 4 pm
                self.db.execute("DELETE FROM slot_holds")
                self.new_call()
                reply = self.turn(f"Book an appointment with Dr Anil Rao on {day:%A} {said}")
                self.assertIn(f"has no free time on {day:%A %B %d}", reply)
                offered = self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
                self.assertGreater(offered.date(), day)
                self.assertEqual(offered.hour, 16)
                self.assertNotIn("There is no free time after", reply)
                self.assertNotIn("इस उत्तर", hindi.localize(reply))

    def ask_and_book(self, day):
        self.new_call()
        self.assertIn("Which doctor", self.turn(f"Book a general medicine appointment for {day:%A}"))
        offer = self.turn("earliest")
        self.assertIn(f"has no free time on {day:%A %B %d}", offer)
        self.assertIn(f"keep you on the waiting list for {day:%A %B %d}", offer)
        self.assertNotIn("इस उत्तर", hindi.localize(offer))
        booked = self.turn("yes confirm")
        self.assertIn("appointment is confirmed", booked)
        self.assertIn(f"You are also on the waiting list for {day:%A %B %d}.", booked)
        added = booked[booked.index("You are also"):]  # a Hindi call hears the hospital's Hindi preparation note
        self.assertNotIn("इस उत्तर", hindi.localize(added))
        return self.db.execute("SELECT id, his_appointment, backup FROM day_requests WHERE call_id=%s",
                               (self.call,)).fetchone()

    def request(self, number):
        return self.db.execute("SELECT status, moved_to FROM day_requests WHERE id=%s", (number,)).fetchone()

    def test_a_cancellation_on_the_wanted_day_moves_the_backup_and_texts_the_patient(self):
        day = self.wanted_day(2)
        taken = self.fill(day)
        number, appointment, backup = self.ask_and_book(day)
        self.assertGreater(backup.date(), day)
        self.assertEqual(self.request(number)[0], "waiting")
        self.assertEqual(day_wait.match(self.db), 0)  # nothing has opened yet

        self.hospital.cancel(taken[-1], None)  # someone cancels on the day the caller wanted
        hospital_link.step()
        day_wait.match(self.db)
        status, moved_to = self.request(number)
        self.assertEqual(status, "moved")
        self.assertEqual(moved_to.date(), day)
        slot = self.hospital.slots[self.hospital.appointments[appointment]["slot_id"]]
        self.assertEqual(slot["starts"].date(), day)
        self.assertEqual(self.hospital.messages[-1], {"patient_id": self.patient, "kind": "waitlist"})
        self.assertEqual(self.db.execute("SELECT starts::date FROM bookings WHERE his_appointment=%s",
                                         (appointment,)).fetchone()[0], day)
        kinds = [k for (k,) in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq", (self.call,))]
        self.assertIn("waitlist.joined", kinds)
        self.assertIn("waitlist.moved", kinds)

    def test_a_caller_who_named_a_doctor_is_never_moved_to_another(self):
        day = self.wanted_day(1)
        taken = {self.hospital.slots[self.hospital.appointments[a]["slot_id"]]["doctor_id"]: a for a in self.fill(day)}
        self.assertEqual(set(taken), {1, 2})
        self.new_call()
        self.intent.return_value = "book"
        self.assertIn("Dr Anil Rao has no free time", self.turn(f"Book with Dr Anil Rao on {day:%A}"))
        self.intent.return_value = "other"
        self.assertIn("waiting list", self.turn("yes confirm"))
        number, = self.db.execute("SELECT id FROM day_requests WHERE call_id=%s", (self.call,)).fetchone()
        self.hospital.cancel(taken[2], None)            # Dr Kavita Iyer has a time: not who they asked for
        hospital_link.step()
        day_wait.match(self.db)
        self.assertEqual(self.request(number)[0], "waiting")
        self.hospital.cancel(taken[1], None)            # now Dr Rao has one
        hospital_link.step()
        day_wait.match(self.db)
        self.assertEqual(self.request(number)[0], "moved")
        with patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"):
            reply = self.turn("What time was that?")    # still on the line: told that it moved, not just another day
        self.assertIn("I moved your visit there", reply)
        self.assertIn("Dr Anil Rao", reply)
        self.assertIn(f"{day:%A %B %d}", reply)
        self.assertNotIn("इस उत्तर", hindi.localize(reply))

    def test_a_backup_cancelled_by_the_patient_stops_waiting(self):
        day = self.wanted_day(3)
        taken = self.fill(day)
        number, appointment, _ = self.ask_and_book(day)
        self.hospital.cancel(appointment, None)
        self.hospital.cancel(taken[0], None)
        hospital_link.step()
        day_wait.match(self.db)
        self.assertEqual(self.request(number)[0], "ended")
        self.assertEqual(self.hospital.appointments[appointment]["status"], "cancelled")

    def test_a_free_day_books_it_without_a_waiting_list(self):
        self.new_call()
        day = self.wanted_day(4)
        self.assertIn("Which doctor", self.turn(f"Book a general medicine appointment for {day:%A}"))
        offer = self.turn("earliest")
        self.assertNotIn("waiting list", offer)
        self.assertNotIn("waiting list", self.turn("yes confirm"))
        self.assertIsNone(self.db.execute("SELECT 1 FROM day_requests WHERE call_id=%s", (self.call,)).fetchone())


class LostAnswerTests(ConnectedCase):
    """The hospital moves the visit, but its answer never arrives. Its own hospital, so the days are free again."""
    fill, wanted_day, ask_and_book, request = (getattr(DayWaitTests, name) for name in ("fill", "wanted_day", "ask_and_book", "request"))

    def setUp(self):
        super().setUp()
        # These tests inject failure on one exact dispatch and drive match
        # manually. A background pass must not consume either opening.
        self.enterContext(patch.object(day_wait, "step", return_value=0))

    def moves(self):
        return sum(m == {"patient_id": self.patient, "kind": "waitlist"} for m in self.hospital.messages)

    def test_a_lost_answer_does_not_move_the_patient_twice(self):
        day = self.wanted_day(1)
        taken = self.fill(day)
        number, appointment, _ = self.ask_and_book(day)
        self.hospital.cancel(taken[0], None)
        self.hospital.cancel(taken[1], None)            # two times open, so a second pass has somewhere else to go
        hospital_link.step()
        self.hospital.timeout_after_write = True
        with self.assertRaises(hospital_link.Unreachable):
            day_wait.match(self.db)
        self.hospital.timeout_after_write = False
        first = self.hospital.appointments[appointment]["slot_id"]
        self.assertEqual(self.request(number)[0], "waiting")
        hospital_link.step()                            # the slot now reads as booked here
        day_wait.match(self.db)
        self.assertEqual(self.hospital.appointments[appointment]["slot_id"], first)
        self.assertEqual(self.moves(), 1)
        self.assertEqual(self.request(number), ("moved", self.hospital.slots[first]["starts"]))
        self.assertEqual(self.db.execute("SELECT starts FROM bookings WHERE his_appointment=%s", (appointment,)).fetchone()[0],
                         self.hospital.slots[first]["starts"])

    def test_unconfirmed_move_stays_pending_during_staff_removal(self):
        day = self.wanted_day(1)
        taken = self.fill(day)
        number, appointment, _ = self.ask_and_book(day)
        self.hospital.cancel(taken[0], None)
        hospital_link.step()
        self.hospital.timeout_after_write = True
        try:
            with self.assertRaises(hospital_link.Unreachable):
                day_wait.match(self.db)
        finally:
            self.hospital.timeout_after_write = False
        plan = lambda: self.db.execute("SELECT status,to_slot,tries FROM day_requests WHERE id=%s",
                                       (number,)).fetchone()
        before = plan()
        self.assertIsNotNone(before[1])
        with patch.object(day_wait,"was_made",return_value=None), self.assertRaises(hospital_link.Unreachable):
            with self.db.transaction():
                day_wait.take_off(self.db,number,"synthetic")
        self.assertEqual(plan(),before)
        with self.assertRaises(hospital_link.Unreachable), self.db.transaction():
            self.db.execute("UPDATE slots SET his_id=NULL WHERE his_id=%s",(before[1],))
            day_wait.take_off(self.db,number,"synthetic")
        self.assertEqual(plan(),before)
        with self.db.transaction():
            self.assertFalse(day_wait.take_off(self.db,number,"synthetic"))
        self.assertEqual(plan()[0],"moved")
        self.assertEqual(self.hospital.appointments[appointment]["slot_id"],before[1])

    def test_one_lost_answer_does_not_undo_an_earlier_move(self):
        day = self.wanted_day(2)
        taken = self.fill(day)
        first, _, _ = self.ask_and_book(day)
        second, _, _ = self.ask_and_book(day)
        for appointment in taken[:2]:
            self.hospital.cancel(appointment, None)
        hospital_link.step()
        real, calls = hospital_link.request, []

        def request(method, path, **more):
            if method == "POST" and len(calls) == 1:
                raise hospital_link.Unreachable("ReadTimeout")
            if method == "POST":
                calls.append(path)
            return real(method, path, **more)
        with patch.object(hospital_link, "request", request), self.assertRaises(hospital_link.Unreachable):
            day_wait.match(self.db)
        self.assertEqual((self.request(first)[0], self.request(second)[0]), ("moved", "waiting"))

    def test_a_visit_the_patient_has_moved_since_is_left_alone(self):
        day = self.wanted_day(3)
        taken = self.fill(day)
        number, appointment, backup = self.ask_and_book(day)
        chosen = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["starts"] > backup)
        hospital_link.request("POST", f"/appointments/{appointment}/reschedule", key="their-own-choice", json={"slot_id": chosen["id"]})
        self.hospital.cancel(taken[0], None)
        hospital_link.step()
        day_wait.match(self.db)
        self.assertEqual(self.hospital.appointments[appointment]["slot_id"], chosen["id"])
        self.assertEqual(self.request(number)[0], "ended")


if __name__ == "__main__":
    unittest.main()
