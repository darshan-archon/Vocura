"""What must hold when the model or the hospital is slow, when a process dies in the middle, and when somebody pries.

Each of these failed on the code of 25 December 2026 before the change it names (docs/HARDENING_REPORT.md)."""
import os
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

import accounts
import booking_check
import danger
import day_wait
import hospital_desk
import hospital_link
import main
import model_gate
from redact import redact
from test_control import Controlled
from test_day_wait import DayWaitTests
from test_hospital_desk import say_digits
from test_hospital_link import SERVICE, ConnectedCase


class Died(BaseException):
    """The process is gone: nothing that catches errors may tidy up."""


class NothingWaitsInTheLock(ConnectedCase):
    """The caller's row is locked while a turn is written. Nobody may think, or look something up, in the meantime."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_SECOND_LOOK="on"))
        self.locked, self.free = [], []
        real = self.hospital.handle

        def handle(request):
            if request.url.path != "/api/v1/changes":       # hospital_link.follow_changes: its own thread and connection, no part of a turn
                self.note(request.method, request.url.path)
            return real(request)

        def look(text, mark=.5):
            self.note("MODEL", "danger")
            return "no"

        def intent(*args, **more):
            self.note("MODEL", "intent")
            return "book"
        self.intent.side_effect = intent
        self.enterContext(patch.object(hospital_link, "transport", httpx.MockTransport(handle)))
        self.enterContext(patch.object(danger, "look", look))

    def note(self, method, path):
        with psycopg.connect() as db:
            try:
                db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE NOWAIT", (self.call,))
                self.free.append((method, path))
            except psycopg.errors.LockNotAvailable:
                self.locked.append((method, path))

    def test_a_whole_booking_with_identification(self):
        phone = "98" + str(uuid4().int)[:8]
        self.hospital.register("Asha Verma", "1985-04-02", phone)
        self.new_call(patient=False)
        self.turn("my mother wants a visit to have her eyes looked at if that is possible")
        self.turn("eye clinic earliest")
        for text in (say_digits(phone), "yes", "2 april 1985", "eye clinic earliest", "yes confirm"):
            reply = self.turn(text)
        self.assertIn("confirmed", reply)
        self.assertTrue({"MODEL"} <= {method for method, _ in self.free})
        self.assertIn(("POST", "/api/v1/patients/identify"), self.free)
        # The one thing done under the lock is the booking itself: a yes must not be able to book twice.
        self.assertEqual({path for _, path in self.locked}, {"/api/v1/appointments"}, self.locked)


class CallersDoNotWaitForEachOther(ConnectedCase):
    def test_the_same_common_question_on_two_calls(self):
        """The count of how often an answer was used is one row for everybody, held until a turn is saved."""
        import model_memory
        digest = model_memory.key("intent", "what are your timings")
        with psycopg.connect() as one, psycopg.connect() as two:
            for _ in range(model_memory.AGREE):
                model_memory.learn(one, "intent", digest, "other")
            one.commit()
            self.assertEqual(model_memory.recall(one, "intent", digest), ("other", False))      # still being written
            two.execute("SET LOCAL lock_timeout='500ms'")
            self.assertEqual(model_memory.recall(two, "intent", digest), ("other", False))


class Crash(ConnectedCase):
    """The hospital said yes, and Vocura died before it could write that down."""

    def die(self, text):
        turn = main.Turn(call_id=self.call, turn_id=uuid4(), text=text,
                         heard=main.Heard(turn_id=self.client.played[str(self.call)], phase="completed", after_playout=True))
        with patch.object(hospital_link, "noted", side_effect=Died), self.assertRaises(Died):
            main.run_turn(turn)
        return turn

    def notes(self):
        return self.db.execute("SELECT count(*) FROM open_writes WHERE call_id=%s", (self.call,)).fetchone()[0]

    def later(self):
        self.db.execute("UPDATE open_writes SET at=now()-interval '2 minutes'")

    def test_a_booking_made_just_before_the_crash_is_found(self):
        self.new_call()
        self.turn("eye clinic earliest")
        self.die("yes confirm")
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        booking_check.after_a_crash()
        self.assertEqual(self.notes(), 1, "too early: that turn could still be running")
        self.later()
        booking_check.after_a_crash()
        with psycopg.connect() as db:
            how, _ = booking_check.settle(db, self.call)
        self.assertEqual((how, self.notes()), ("made", 0))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 1)
        self.assertEqual(len([a for a in self.hospital.appointments.values() if a["patient_id"] == self.patient]), 1)

    def test_immediate_replay_after_crash_reads_the_receipt_without_reposting(self):
        self.new_call()
        self.turn("eye clinic earliest")
        lost = self.die("yes confirm")
        real = self.hospital.handle
        def read_only(req):
            self.assertEqual(req.method, "GET")
            return real(req)
        with patch.object(hospital_link, "transport", httpx.MockTransport(read_only)):
            result = main.run_turn(lost)
        self.assertIn("confirmed", result["reply"])
        self.assertEqual(self.notes(), 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 1)

    def test_open_breaker_after_remote_commit_keeps_the_unknown_outcome(self):
        self.new_call()
        self.turn("eye clinic earliest")
        lost = self.die("yes confirm")
        with patch.object(hospital_link, "send", side_effect=hospital_link.NotSent("breaker")):
            result = main.run_turn(lost)
        self.assertNotIn("nothing is booked", result["reply"])
        self.assertIn("staff", result["reply"])
        self.assertEqual(booking_check.waitlist.unsettled(self.db, self.call)["key"], str(lost.turn_id))
        self.assertEqual(booking_check.settle(self.db, self.call)[0], "made")
        self.assertIsNone(booking_check.waitlist.unsettled(self.db, self.call))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 1)
        self.assertEqual(len([a for a in self.hospital.appointments.values() if a["patient_id"] == self.patient]), 1)

    def test_urgent_followup_after_crash_does_not_wait_for_receipt(self):
        self.new_call()
        self.turn("eye clinic earliest")
        lost = self.die("yes confirm")
        with patch.object(hospital_link, "find", side_effect=AssertionError("must not wait")):
            self.turn("my father is unconscious")
        self.assertEqual(booking_check.waitlist.unsettled(self.db, self.call)["key"], str(lost.turn_id))
        self.assertIsNotNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s AND triage_at IS NOT NULL", (self.call,)).fetchone())

    def test_a_move_made_just_before_the_crash_is_written_down(self):
        self.new_call()
        self.turn("eye clinic earliest")
        self.turn("yes confirm")
        visit, slot = self.db.execute("""SELECT b.his_appointment, s.his_id FROM bookings b JOIN slots s ON s.clinic=b.clinic AND s.starts=b.starts
            WHERE b.call_id=%s""", (self.call,)).fetchone()
        new = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 4)
        key = uuid4()
        hospital_link.request("POST", f"/appointments/{visit}/reschedule", key=key, json={"slot_id": new["id"], "expected_slot": slot})
        self.db.execute("""INSERT INTO open_writes(call_id,turn_id,operation,data,at) VALUES (%s,%s,'move',
            jsonb_build_object('appointment',%s::text,'key',%s::text), now()-interval '2 minutes')""", (self.call, key, visit, key))
        booking_check.after_a_crash()
        self.assertEqual(self.db.execute("SELECT starts, clinic FROM bookings WHERE his_appointment=%s", (visit,)).fetchone(), (new["starts"], "h-mehta"))
        self.assertEqual(self.notes(), 0)

    def test_an_ordinary_booking_leaves_no_note(self):
        self.new_call()
        self.turn("eye clinic earliest")
        self.assertIn("confirmed", self.turn("yes confirm"))
        self.assertEqual(self.notes(), 0)


class NeverSent(ConnectedCase):
    def test_an_open_breaker_says_that_nothing_was_sent(self):
        with patch.object(hospital_link, "transport", None), patch.object(hospital_link.BREAKER, "allow", return_value=False):
            hospital_link.wrote.set(False)
            with self.assertRaises(hospital_link.NotSent):
                hospital_link.request("POST", "/appointments", key="x", json={})
            self.assertFalse(hospital_link.wrote.get())

    def test_a_booking_that_was_not_even_sent_is_not_called_unknown(self):
        self.new_call()
        self.turn("eye clinic earliest")
        real = self.hospital.handle

        def handle(request):
            if request.method == "POST" and request.url.path.endswith("/appointments"):
                raise hospital_link.NotSent("the breaker is open")
            return real(request)
        with patch.object(hospital_link, "transport", httpx.MockTransport(handle)):
            reply = self.turn("yes confirm")
        self.assertIn("nothing is booked", reply)
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0], booking_check.NO_ANSWER)
        self.assertIsNone(self.db.execute("SELECT 1 FROM call_events WHERE call_id=%s AND kind='booking.unknown'", (self.call,)).fetchone())
        self.assertEqual(self.db.execute("SELECT count(*) FROM open_writes WHERE call_id=%s", (self.call,)).fetchone()[0], 0)


class WaitingListCase(ConnectedCase):
    fill, wanted_day, ask_and_book, request = (getattr(DayWaitTests, name) for name in ("fill", "wanted_day", "ask_and_book", "request"))


class WaitingListOneSilent(WaitingListCase):
    def test_one_request_without_an_answer_does_not_hold_up_the_next(self):
        day = self.wanted_day(2)
        taken = self.fill(day)
        first, _, _ = self.ask_and_book(day)
        second, _, _ = self.ask_and_book(day)
        for appointment in taken[:2]:
            self.hospital.cancel(appointment, None)
        hospital_link.step()
        real, sent = hospital_link.request, []

        def request(method, path, **more):
            if method == "POST":
                sent.append(path)
                if len(sent) == 1:
                    raise hospital_link.Unreachable("ReadTimeout")
            return real(method, path, **more)
        with patch.object(hospital_link, "request", request), self.assertRaises(hospital_link.Unreachable):
            day_wait.match(self.db)
        self.assertEqual((self.request(first)[0], self.request(second)[0]), ("waiting", "moved"))


class WaitingListOpenMove(WaitingListCase):
    def lost(self, day):
        taken = self.fill(day)
        number, appointment, _ = self.ask_and_book(day)
        self.hospital.cancel(taken[0], None)
        hospital_link.step()
        self.hospital.timeout_after_write = True
        with self.assertRaises(hospital_link.Unreachable):
            day_wait.match(self.db)
        self.hospital.timeout_after_write = False
        return number, appointment

    def test_taking_somebody_off_the_list_finds_out_first_whether_they_were_moved(self):
        number, appointment = self.lost(self.wanted_day(1))
        self.assertFalse(day_wait.take_off(self.db, number, "desk"))
        self.assertEqual(self.request(number)[0], "moved")
        self.assertEqual(self.db.execute("SELECT starts FROM bookings WHERE his_appointment=%s", (appointment,)).fetchone()[0],
                         self.hospital.slots[self.hospital.appointments[appointment]["slot_id"]]["starts"])

    def test_an_open_move_does_not_expire_unseen(self):
        number, _ = self.lost(self.wanted_day(2))
        self.db.execute("UPDATE day_requests SET wanted=current_date-2 WHERE id=%s", (number,))
        day_wait.match(self.db)
        self.assertEqual(self.request(number)[0], "moved")


class WaitingListTooLate(WaitingListCase):
    def test_a_planned_move_is_not_sent_when_the_time_is_nearly_there(self):
        day = self.wanted_day(1)
        taken = self.fill(day)
        number, appointment, _ = self.ask_and_book(day)
        self.hospital.cancel(taken[0], None)
        hospital_link.step()
        before = self.hospital.appointments[appointment]["slot_id"]
        with patch.object(hospital_link, "request", side_effect=hospital_link.Unreachable("down")), self.assertRaises(hospital_link.Unreachable):
            day_wait.match(self.db)             # planned, and it never arrived
        with patch.object(day_wait, "SOON", timedelta(days=30)):
            day_wait.match(self.db)
        self.assertEqual((self.hospital.appointments[appointment]["slot_id"], self.request(number)[0]), (before, "waiting"))


class WhatWasTheYesFor(Controlled):
    def test_a_yes_to_a_later_question_does_not_book(self):
        self.offer()
        self.db.execute("""INSERT INTO turns(call_id,turn_id,reply,input_digest,said,decided_by)
            VALUES (%s,%s,'I can pass a message on. Shall I tell them you are running late?','x','and one more thing','model')""", (self.call, uuid4()))
        self.say("yes")
        self.assertEqual((self.booked(), self.at_hospital()), (0, []))

    def test_naming_the_booking_is_still_a_yes_to_it(self):
        self.offer()
        self.db.execute("""INSERT INTO turns(call_id,turn_id,reply,input_digest,said,decided_by)
            VALUES (%s,%s,'I can pass a message on. Shall I tell them you are running late?','x','and one more thing','model')""", (self.call, uuid4()))
        self.say("yes book it")
        self.assertEqual(self.booked(), 1)

    def test_a_worker_that_does_not_say_who_it_is_cannot_vouch_for_what_was_heard(self):
        self.new_call()
        epoch = self.client.post(f"/internal/calls/{self.call}/owner", headers=SERVICE).json()["epoch"]
        self.say("eye clinic earliest", epoch=epoch)
        self.turn("yes confirm")                # a replacement: no epoch, no word about the last reply
        self.assertEqual(self.booked(), 0)


class Privacy(ConnectedCase):
    def test_a_sensitive_visit_needs_the_code_before_it_is_read_out(self):
        phone = "98" + str(uuid4().int)[:8]
        patient = self.hospital.register("Asha Verma", "1985-04-02", phone)
        slot = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 3)
        self.hospital.desk_book(slot, patient)
        hospital_link.step()
        for departments, read_out in (("", True), ("Ophthalmology", False)):
            self.new_call(patient=False)
            self.intent.return_value = "check"
            with patch.dict(os.environ, VOCURA_SENSITIVE_DEPARTMENTS=departments):
                for text in ("when is my appointment", say_digits(phone), "yes", "2 april 1985"):
                    reply = self.turn(text)
            self.assertEqual("Ophthalmology" in reply, read_out, reply)
            self.assertEqual("six digit code" in reply, not read_out, reply)

    def test_a_second_date_of_birth_is_not_kept_in_the_transcript(self):
        self.assertEqual(redact("twelve march eighty five", hospital_desk.NEW_OR_NOT), "(date of birth)")
        self.assertEqual(redact("no, they have been here before", hospital_desk.NEW_OR_NOT), "no, they have been here before")

    def test_one_address_cannot_lock_the_staff_out(self):
        name = os.environ["RECEPTION_LOGIN"]
        self.addCleanup(self.db.execute, "DELETE FROM sign_in_failures")
        for _ in range(accounts.LOCK_AFTER + 1):
            last = accounts.authenticate(name, "wrong", "203.0.113.9")
        self.assertEqual(last, accounts.LOCKED)
        self.assertEqual(accounts.authenticate(name, os.environ["RECEPTION_PASSWORD"], "198.51.100.7")["username"], name)
        self.db.execute("INSERT INTO sign_in_failures(username,address) SELECT %s, n::text FROM generate_series(1,%s) n", (name, accounts.LOCK_ALL_AFTER))
        self.assertEqual(accounts.authenticate(name, os.environ["RECEPTION_PASSWORD"], "198.51.100.7"), accounts.LOCKED)

