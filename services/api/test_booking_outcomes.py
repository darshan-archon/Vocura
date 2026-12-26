"""Uncertain booking outcomes: atomic attempts, lost responses, reconciliation through the outcome endpoint."""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

import waitlist
from main import app
from test_escalation import ReceptionApiCase

TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
UNCONFIRMED = "I could not confirm the outcome of that request."


class Outcomes(ReceptionApiCase):
    def post(self, text, key, call=None, client=None):
        return (client or self.client).post("/internal/turn", headers=TOKEN,
            json={"call_id": str(call or self.call), "turn_id": str(key), "text": text})

    def outcome(self, key, call=None, client=None):
        response = (client or self.client).get(f"/internal/calls/{call or self.call}/outcome",
                                               params={"turn_id": str(key)}, headers=TOKEN)
        response.raise_for_status()
        return response.json()

    def count(self, table="bookings", call=None):
        column = "call_id"
        return self.db.execute(f"SELECT count(*) FROM {table} WHERE {column}=%s", (call or self.call,)).fetchone()[0]

    def messages(self):
        return self.db.execute("SELECT count(*) FROM visit_messages").fetchone()[0]

    def state(self):
        return self.count(), self.messages(), self.count("turns"), self.attempts()

    def events(self, call=None):
        return [kind for (kind,) in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq",
                                                    (call or self.call,))]

    def attempts(self, call=None):
        return self.db.execute("SELECT coalesce(turn_id,op_id),kind,status,ref,error FROM booking_attempts WHERE call_id=%s ORDER BY created_at",
                               (call or self.call,)).fetchall()

    def ref(self):
        return self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]

    def written(self, real):
        def run(db, write):
            result = real(db, write)
            raise TimeoutError("response lost before commit")
        return run


class BookingOutcomeTests(Outcomes):
    def test_success_records_attempt_events_and_notifications(self):
        self.offer()
        key, before = uuid4(), self.messages()
        reply = self.post("yes confirm", key).json()["reply"]
        ref = self.ref()
        self.assertEqual(self.attempts(), [(key, "book", "succeeded", ref, None)])
        self.assertEqual(self.events(), ["booking.pending", "booking.succeeded", "notification.queued"])
        self.assertEqual(self.messages(), before + 2)
        self.assertEqual(self.outcome(key), {"status": "succeeded", "reply": reply})
        self.assertIn(ref, reply)

    def test_definite_rejection_is_failed_and_spoken(self):
        self.offer()
        before = self.messages()
        other = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
        self.db.execute("INSERT INTO bookings(ref,call_id,starts) SELECT 'V-TAKEN00001',%s,offered FROM calls WHERE id=%s",
                        (other, self.call))
        key = uuid4()
        reply = self.post("yes confirm", key).json()["reply"]
        self.assertIn("another patient has taken that slot", reply)
        self.assertEqual(self.count(), 0)
        self.assertEqual([row[1:3] for row in self.attempts()], [("book", "failed")])
        self.assertEqual(self.outcome(key), {"status": "failed", "reply": reply})
        self.assertIn("booking.failed", self.events())
        self.assertEqual(self.messages(), before)

    def test_failure_before_the_write_rolls_back_everything(self):
        self.offer()
        key, untouched = uuid4(), self.state()
        with patch("waitlist.perform", side_effect=TimeoutError("scheduler timeout")):
            self.assertEqual(self.post("yes confirm", key).status_code, 503)
        self.assertEqual(self.state(), untouched)
        self.assertIsNotNone(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        failure = self.db.execute("SELECT data FROM call_events WHERE call_id=%s AND kind='booking.unknown'",
                                  (self.call,)).fetchone()[0]
        self.assertNotIn("scheduler timeout", str(failure))
        self.assertEqual(failure["reason"], "booking_transaction_failed")
        outcome = self.outcome(key)
        self.assertEqual(outcome["status"], "unknown")
        self.assertIn("not confirmed yet. Shall I try again?", outcome["reply"])
        self.assertEqual(self.events(), ["booking.unknown"])
        self.outcome(key)
        self.assertEqual(self.events(), ["booking.unknown"])  # only the 503 path records it; lookups are read-only
        self.assertIn("confirmed", self.post("yes confirm", key).json()["reply"])  # same turn id retries cleanly
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.outcome(key)["status"], "succeeded")
        self.assertEqual(self.events(), ["booking.unknown", "booking.pending", "booking.succeeded", "notification.queued"])

    def test_timeout_after_the_write_but_before_commit_leaves_nothing(self):
        self.offer()
        key, untouched = uuid4(), self.state()
        with patch("waitlist.perform", self.written(waitlist.perform)):
            self.assertEqual(self.post("yes confirm", key).status_code, 503)
        self.assertEqual(self.state(), untouched)
        self.assertEqual(self.db.execute("SELECT count(*) FROM booking_updates").fetchone()[0],
                         self.db.execute("SELECT count(*) FROM bookings").fetchone()[0])
        self.assertEqual(self.outcome(key)["status"], "unknown")
        self.assertIn("offered time", self.post("yes confirm", uuid4()).json()["reply"])
        self.assertEqual(self.count(), 0)  # no receipt for the lost turn
        self.assertIn("confirmed", self.post("yes confirm", uuid4()).json()["reply"])  # a new turn books exactly once
        self.assertEqual(self.count(), 1)

    def test_response_lost_after_commit_is_reconciled_without_a_second_booking(self):
        self.offer()
        key = uuid4()
        reply = self.post("yes confirm", key).json()["reply"]  # the caller never hears this
        ref = self.ref()
        before = (self.messages(), self.count("booking_attempts"))
        self.assertEqual(self.outcome(key), {"status": "succeeded", "reply": reply})
        self.assertEqual(self.post("yes confirm", key).json()["reply"], reply)
        again = self.post("yes confirm", uuid4()).json()["reply"]
        self.assertEqual(again, f"Your appointment is booked. Your reference is {ref}.")
        self.assertEqual(self.count(), 1)
        self.assertEqual((self.messages(), self.count("booking_attempts")), before)
        self.assertEqual(self.events(), ["booking.pending", "booking.succeeded", "notification.queued"])  # lookups write nothing

    def test_outcome_without_a_booking_and_authorisation(self):
        key = uuid4()
        reply = self.post("hello", key).json()["reply"]
        self.assertEqual(self.outcome(key), {"status": "none", "reply": reply})
        path = f"/internal/calls/{self.call}/outcome"
        self.assertEqual(self.client.get(path, params={"turn_id": str(key)}).status_code, 422)
        self.assertEqual(self.client.get(path, params={"turn_id": str(key)}, headers={"X-Service-Token": "wrong"}).status_code, 403)
        self.assertEqual(self.client.get(f"/internal/calls/{uuid4()}/outcome", params={"turn_id": str(key)}, headers=TOKEN).status_code, 404)

    def test_turn_in_flight_is_pending(self):
        self.offer()
        with psycopg.connect() as db:
            db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE", (self.call,))  # a turn is mid-transaction
            outcome = self.outcome(uuid4())
        self.assertEqual(outcome["status"], "pending")
        self.assertIn("still being processed", outcome["reply"])

    def test_notification_failure_rolls_back_the_booking_with_it(self):
        self.offer()
        key, untouched = uuid4(), self.state()
        notices = self.db.execute("SELECT count(*) FROM notice_outbox").fetchone()[0]
        with patch("waitlist.notify_booking", side_effect=RuntimeError("outbox down")):
            self.assertEqual(self.post("yes confirm", key).status_code, 503)
        self.assertEqual(self.state(), untouched)  # no booking, visit_messages, turn or attempt
        self.assertEqual(self.db.execute("SELECT count(*) FROM notice_outbox").fetchone()[0], notices)
        self.assertEqual(self.events(), ["booking.unknown"])
        self.assertEqual(self.outcome(key)["status"], "unknown")
        self.assertIn("confirmed", self.post("yes confirm", key).json()["reply"])
        self.assertEqual((self.count(), self.messages()), (1, untouched[1] + 2))

    def test_outcome_lookup_is_read_only_and_never_waits_on_the_audit_lock(self):
        self.offer()
        key, lost = uuid4(), uuid4()
        self.post("yes confirm", key)
        events = self.db.execute("SELECT count(*) FROM call_events").fetchone()[0]
        with psycopg.connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(870042)")  # a booking or audit write is mid-commit
            self.assertEqual(self.outcome(key)["status"], "succeeded")
            self.assertEqual(self.outcome(lost)["status"], "unknown")
        self.assertEqual(self.db.execute("SELECT count(*) FROM call_events").fetchone()[0], events)
        self.assertEqual(self.db.execute("SELECT count(*) FROM call_events WHERE call_id=%s AND kind IN ('booking.unknown','booking.reconciled')", (self.call,)).fetchone()[0], 0)

    def test_two_calls_confirming_one_slot_book_it_once(self):
        self.offer()
        second = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (second,))
        self.db.execute("""UPDATE calls SET offered=a.offered,offer_expires_at=a.offer_expires_at
            FROM calls a WHERE a.id=%s AND calls.id=%s""", (self.call, second))
        self.assertIn("Say yes confirm to book", self.post("repeat that", uuid4(), second).json()["reply"])     # a time nobody read out cannot be agreed to
        shared = uuid4()
        before = self.messages()
        keys = {self.call: shared, second: shared}
        with ThreadPoolExecutor(2) as pool:
            futures = {call: pool.submit(self.post, "yes confirm", key, call) for call, key in keys.items()}
            replies = {call: future.result().json()["reply"] for call, future in futures.items()}
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=ANY(%s)", ([self.call, second],)).fetchone()[0], 1)
        winners = [call for call, reply in replies.items() if "confirmed" in reply]
        losers = [call for call, reply in replies.items() if "another patient has taken that slot" in reply]
        self.assertEqual((len(winners), len(losers)), (1, 1))
        self.assertEqual([self.outcome(keys[call], call)["status"] for call in (winners[0], losers[0])], ["succeeded", "failed"])

        for call, reply in replies.items():
            self.assertEqual(self.post("yes confirm", shared, call).json()["reply"], reply)
            self.assertEqual(self.count("booking_attempts", call), 1)
        self.assertEqual(self.messages(), before + 2)
        self.assertEqual(self.count(call=winners[0]), 1)
        self.assertEqual(self.count(call=losers[0]), 0)

    def test_legacy_booking_attempt_survives_schema_replay(self):
        self.offer()
        key = uuid4()
        reply = self.post("yes confirm", key).json()["reply"]
        # Model a populated pre-migration row, which stored the confirming turn in op_id.
        self.db.execute("UPDATE booking_attempts SET turn_id=NULL,op_id=%s WHERE call_id=%s", (key, self.call))
        with TestClient(app) as restarted:
            self.assertEqual(self.outcome(key, client=restarted), {"status": "succeeded", "reply": reply})
            self.assertEqual(self.post("yes confirm", key, client=restarted).json()["reply"], reply)
        self.assertEqual(self.count(), 1)

    def test_outcome_survives_an_api_restart(self):
        self.offer()
        key = uuid4()
        reply = self.post("yes confirm", key).json()["reply"]
        with TestClient(app) as restarted:  # lifespan re-runs schema.sql on the same schema
            self.assertEqual(self.outcome(key, client=restarted), {"status": "succeeded", "reply": reply})
            self.assertEqual(self.post("yes confirm", key, client=restarted).json()["reply"], reply)
            lost = uuid4()
            self.assertEqual(self.outcome(lost, client=restarted)["status"], "unknown")
        self.assertEqual(self.count(), 1)

    def test_hindi_callers_hear_hindi_for_every_outcome(self):
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
        self.intent.return_value = "book"
        self.turn("Book an appointment")
        key = uuid4()
        with patch("waitlist.perform", side_effect=TimeoutError):
            self.post("yes confirm", key)
        replies = [self.outcome(key)["reply"]]
        with psycopg.connect() as db:
            db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE", (self.call,))
            replies.append(self.outcome(uuid4())["reply"])
        self.post("yes confirm", key)
        replies += [self.outcome(key)["reply"], self.post("yes confirm", uuid4()).json()["reply"]]
        for reply in replies:
            self.assertNotIn("इस उत्तर की हिंदी भाषा में पुष्टि नहीं हो सकी", reply)
            self.assertNotRegex(re.sub(r"V-[A-F0-9]{10}", "", reply), "[A-Za-z]")
        self.assertRegex(replies[-1], r"बुक है।.*V-[A-F0-9]{10}")


class ChangeOutcomeTests(Outcomes):
    """Reschedule and waitlist accept: a lost response never changes or books twice."""

    def setUp(self):
        super().setUp()
        self.offer()
        self.post("yes confirm", uuid4())
        self.booked = self.ref()
        self.auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])

    def verified_call(self, action, scope):
        grant = self.client.post("/api/staff/access", auth=self.auth, json={"reference": self.booked, "actor": "patient",
            "scope": scope, "identity_record": self.reviewed_identity(self.booked)})
        grant.raise_for_status()
        data = grant.json()
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.turn(action)
        return self.turn(f"{data['patient']} {data['code']}")

    def slot(self):
        return self.db.execute("SELECT starts FROM bookings WHERE ref=%s", (self.booked,)).fetchone()[0]

    def test_reschedule_with_lost_response_changes_once(self):
        original = self.slot()
        self.assertIn("confirm to reschedule", self.verified_call("Reschedule", "reschedule"))
        key = uuid4()
        reply = self.post("yes confirm", key).json()["reply"]  # lost
        moved = self.slot()
        self.assertNotEqual(moved, original)
        self.assertEqual(self.outcome(key), {"status": "succeeded", "reply": reply})
        self.assertEqual([row[1:3] for row in self.attempts()], [("reschedule", "succeeded")])
        before = (self.messages(), self.count("appointment_changes"))
        self.assertEqual(self.post("yes confirm", key).json()["reply"], reply)
        again = self.post("yes confirm", uuid4()).json()["reply"]
        self.assertEqual(again, reply)  # same slot, same reference, no pending change message
        self.assertEqual((self.slot(), self.messages(), self.count("appointment_changes")), (moved, *before))
        self.assertEqual(self.count("booking_attempts"), 1)

    def test_reschedule_failure_before_commit_keeps_the_appointment(self):
        original = self.slot()
        self.verified_call("Reschedule", "reschedule")
        key = uuid4()
        with patch("waitlist.perform", self.written(waitlist.perform)):
            self.assertEqual(self.post("yes confirm", key).status_code, 503)
        self.assertEqual(self.slot(), original)
        self.assertEqual((self.count("appointment_changes"), self.attempts()), (0, []))
        self.assertEqual(self.outcome(key)["status"], "unknown")
        self.assertIn("rescheduled", self.post("yes confirm", key).json()["reply"])
        self.assertNotEqual(self.slot(), original)

    def test_reschedule_rejection_is_failed(self):
        self.verified_call("Reschedule", "reschedule")
        target = self.db.execute("SELECT new_slot FROM return_sessions WHERE call_id=%s", (self.call,)).fetchone()[0]
        taker = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (taker,))
        self.db.execute("INSERT INTO bookings(ref,call_id,starts) VALUES ('V-TAKEN00002',%s,%s)", (taker, target))
        key = uuid4()
        reply = self.post("yes confirm", key).json()["reply"]
        self.assertIn("no longer available", reply)
        self.assertEqual(self.outcome(key), {"status": "failed", "reply": reply})
        self.assertEqual(self.count("appointment_changes"), 0)

    def test_revoked_access_does_not_leak_a_stored_reply(self):
        self.verified_call("Reschedule", "reschedule")
        key = uuid4()
        self.post("yes confirm", key)
        self.db.execute("UPDATE caller_access SET revoked=true WHERE used_by=%s", (self.call,))
        outcome = self.outcome(key)
        self.assertEqual(outcome["status"], "succeeded")
        self.assertEqual(outcome["reply"], "This request requires current verification.")

    def test_waitlist_accept_with_lost_response_books_once(self):
        other = uuid4()  # a patient with no booking joins the waitlist on a fresh call
        self.call = other
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
        patient = self.db.execute("INSERT INTO demo_patients(origin_call) VALUES(%s) RETURNING patient_no", (other,)).fetchone()[0]
        self.db.execute("UPDATE calls SET registry_patient=%s,registry_mode=NULL WHERE id=%s", (patient, other))
        self.assertIn("Waitlist offer from", self.turn("join waitlist"))
        self.assertIn("Accept by", self.turn("waitlist status"))
        key = uuid4()
        reply = self.post("accept waitlist offer", key).json()["reply"]  # lost
        ref = self.ref()
        self.assertIn(ref, reply)
        self.assertEqual(self.outcome(key), {"status": "succeeded", "reply": reply})
        self.assertEqual([row[1:3] for row in self.attempts()], [("waitlist", "succeeded")])
        before = self.messages()
        self.assertEqual(self.post("accept waitlist offer", uuid4()).json()["reply"],
                         f"Your appointment is booked. Your reference is {ref}.")
        self.assertEqual((self.count(), self.messages()), (1, before))


class RegistryBookingAttemptTests(Outcomes):
    def test_registry_booking_records_an_attempt_with_a_generated_op(self):
        owner, ticket, token = uuid4(), uuid4(), token_hex(32)
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (owner,))
        patient = self.db.execute("INSERT INTO demo_patients(origin_call) VALUES (%s) RETURNING patient_no", (owner,)).fetchone()[0]
        from registry import hashed
        self.db.execute("""INSERT INTO registry_requests(id,secret_hash,mode,full_name,name_key,birth_date,
            email,state,patient_no) VALUES(%s,%s,'lookup','Demo','demo','2000-01-01','','verified',%s)""",
            (ticket, hashed(token), patient))
        def act(**body):
            return self.client.post(f"/api/registry/requests/{ticket}/appointments", headers={"X-Registry-Token": token}, json=body)
        slot = act(action="view", clinic="eye").json()["slots"][0]
        self.assertEqual(act(action="book", clinic="eye", slot=slot).status_code, 200)
        self.assertEqual([row[1:3] for row in self.attempts(owner)], [("book", "succeeded")])
        self.assertEqual(act(action="book", clinic="eye", slot=slot).status_code, 200)  # existing booking: no new write
        self.assertEqual(self.count("booking_attempts", owner), 1)
