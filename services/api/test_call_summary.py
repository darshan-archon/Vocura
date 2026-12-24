"""What staff read about a call (call_summary, step_times, staff_callback): recorded facts only, and the routes that carry them."""
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
import time
import unittest
from uuid import uuid4

from fastapi import HTTPException
import psycopg

import audit
import call_summary
import calls
import main
import retention
import staff_callback
import step_times
from test_hospital_link import ConnectedCase

NOON = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 24, 12)
VISIT = "2026-12-28T10:30:00"
ENDED = {"urgent": False, "joined": False, "ended": True, "resolved": False, "owner": None, "reason": "Caller requested staff",
         "note": None, "said": None, "reach": True}


def build(**rows):
    return call_summary.build("c", now=NOW, **rows)


def texts(summary, kind=None):
    return [d["text"] for d in summary["did"] if kind in (None, d["kind"])]


class SummaryTests(unittest.TestCase):
    def test_a_booking_is_told_from_its_event_and_the_catalogue(self):
        found = build(turns=["Hello", "I need an eye doctor"], goals=[("book", "mother")],
                      events=[("booking.succeeded", {"operation": "book", "slot": VISIT, "ref": "A1"})],
                      bookings={"A1": {"doctor": "Dr Shah", "department": "Ophthalmology", "starts": datetime(2026, 12, 28, 10, 30), "cancelled": False}})
        self.assertEqual(found["wanted"], "Wanted to book a visit for their mother.")
        self.assertEqual(texts(found, "done"), ["Booked Dr Shah (Ophthalmology) for Mon 28 Dec, 10:30 am"])
        self.assertEqual(found["next"], {"text": "The visit is on Mon 28 Dec, 10:30 am.", "todo": False})

    def test_an_offer_or_an_unclear_booking_is_never_told_as_done(self):
        offered = build(live=True, turns=["eye doctor please now"], offer={"doctor": "Dr Shah", "starts": datetime(2026, 12, 28, 10, 30)})
        self.assertEqual((texts(offered, "done"), offered["now"]), ([], "Deciding on Dr Shah, Mon 28 Dec, 10:30 am"))
        unclear = build(events=[("booking.unknown", {"operation": "book"})])
        self.assertEqual(texts(unclear, "done"), [])
        self.assertTrue(unclear["next"]["todo"])
        self.assertIn("Check the hospital book", unclear["next"]["text"])

    def test_nothing_recorded_is_said_to_be_so(self):
        self.assertEqual(build()["wanted"], "What they need is not recorded.")
        self.assertEqual(build(turns=["(date of birth)", "Hello, hi, yes"])["wanted"], "What they need is not recorded.")
        self.assertEqual(build(live=True)["wanted"], "Has not said what they need yet.")
        self.assertEqual(build(turns=["My knee hurts a lot."])["wanted"], "They said “My knee hurts a lot”.")

    def test_a_call_that_ended_before_staff_answered(self):
        self.assertTrue(build(handoff=ENDED)["next"]["todo"])
        nobody = build(handoff={**ENDED, "reach": False})
        self.assertEqual((nobody["next"], texts(nobody)), ({"text": "Read the call. We have no number.", "todo": True},
                                                          ["Asked for a person. The call ended before staff answered, and we have no number"]))
        promised = build(handoff={**ENDED, "resolved": True, "note": "Calling them back"},
                         ring={"state": "assigned", "owner": "arun.demo", "attempts": 0, "closed_by": None})
        self.assertIn("Arun will call them back", texts(promised, "open"))
        self.assertTrue(promised["next"]["todo"])

    def test_a_closed_call_back_leaves_nobody_to_call(self):
        for state, left in (("completed", "Nothing left to do."), ("unreachable", "Nothing left to do."),
                            ("attempted", "Try calling them again."), ("cancelled", "Call them back. The call ended before staff answered.")):
            with self.subTest(state):
                found = build(handoff=ENDED, ring={"state": state, "owner": "arun.demo", "attempts": 1, "closed_by": "arun.demo"})
                self.assertEqual(found["next"]["text"], left)

    def test_every_unclear_booking_is_matched_with_its_own_outcome(self):
        first, second = ("booking.unknown", {"op": "1", "operation": "book"}), ("booking.unknown", {"op": "2", "operation": "book"})
        saved = ("booking.reconciled", {"op": "1", "ref": "A1"})
        other = ("booking.succeeded", {"op": "3", "operation": "book", "slot": VISIT, "ref": "A1"})
        again = ("booking.succeeded", {"op": "1", "operation": "book", "slot": VISIT, "ref": "A1"})
        refused = ("booking.failed", {"op": "1", "operation": "book"})
        move, moved = ("hospital.change_unconfirmed", {"operation": "move", "visit": 7}), ("hospital.rescheduled", {"visit": 7})
        elsewhere, cancelled = ("hospital.rescheduled", {"visit": 8}), ("hospital.cancelled", {"visit": 7})
        old = ("hospital.change_unconfirmed", {"operation": "move"})  # before the visit was recorded
        for unclear, events in ((True, [first]), (True, [first, other]), (True, [first, second, saved]), (False, [first, saved]),
                                (False, [first, again]), (True, [first, refused]), (True, [move]), (True, [move, saved]),
                                (True, [move, other]), (False, [move, moved]), (True, [moved, move]),
                                (True, [move, elsewhere]), (False, [move, elsewhere, cancelled]), (True, [old, elsewhere])):
            with self.subTest(events):
                found = build(events=events)
                self.assertEqual("Check the hospital book" in found["next"]["text"], unclear, found)
                self.assertEqual(call_summary.unclear(events), unclear)


class StepTests(unittest.TestCase):
    def test_the_steps_add_up_to_the_wait(self):
        found = step_times.turn({"ms": 1400, "model": [{"ms": 900}], "hospital": [{"ms": 40}]},
                                {"stt_ms": 300, "turn_end_ms": 1100, "api_ms": 1450, "first_audio_ms": 2700})
        self.assertEqual(found, {"hearing": 300, "pause": 800, "model": 900, "hospital": 40, "backend": 510, "voice": 150, "total": 2700})
        self.assertEqual(sum(ms for step, ms in found.items() if step != "total"), found["total"])

    def test_overlapping_requests_never_exceed_the_time_there_was(self):
        found = step_times.turn({"ms": 1000, "model": [{"ms": 800}, {"ms": 700}], "hospital": [{"ms": 50}]}, None)
        self.assertEqual(found, {"model": 1000, "hospital": 0, "backend": 0})

    def test_what_was_not_measured_is_left_out(self):
        self.assertEqual(step_times.turn(None, None), {})
        self.assertNotIn("total", step_times.turn({"ms": 100}, {"stt_ms": 1, "turn_end_ms": 5}))

    def test_staff_times_follow_the_first_attempt(self):
        def events(*pairs):
            return [("handoff." + kind, NOON + timedelta(seconds=s)) for kind, s in pairs]
        self.assertEqual(step_times.staff(events(("requested", 0), ("failed", 9))), {})
        self.assertEqual(step_times.staff(events(("requested", 0), ("accepted", 7), ("joined", 9))), {"pickup": 7.0, "connect": 2.0})
        self.assertEqual(step_times.staff(events(("requested", 0), ("accepted", 7), ("fallback", 37), ("accepted", 50), ("joined", 51))), {"pickup": 7.0})


class RecordedCase(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.new_call()
        self.user = os.environ["RECEPTION_LOGIN"]

    def hand_off(self, phone=None):
        self.db.execute("INSERT INTO handoffs(call_id,reason,ended_at) VALUES (%s,'Caller requested staff',now())", (self.call,))
        self.db.execute("UPDATE calls SET closed_at=now(),his_patient=NULL WHERE id=%s", (self.call,))
        self.db.execute("DELETE FROM hospital_sessions WHERE call_id=%s", (self.call,))
        if phone:
            self.db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose,phone) VALUES (%s,'done','book',%s)", (self.call, phone))


class RecordedTests(RecordedCase):
    def test_the_brief_of_a_real_booking(self):
        self.turn("book eye clinic tomorrow morning earliest")
        self.assertIn("Deciding on", call_summary.briefs([self.call])[str(self.call)]["now"])
        self.turn("yes book it")
        brief = call_summary.briefs([self.call])[str(self.call)]
        self.assertEqual(set(brief), {"wanted", "did", "now", "todo"})
        self.assertTrue(texts(brief, "done")[0].startswith("Booked Dr "), brief)
        with psycopg.connect() as db:
            row = next(item for item in calls.history(db) if item["call"] == str(self.call))
            self.assertEqual(row["did"], brief["did"])
            self.assertEqual(calls.transcript(db, self.call)["summary"]["did"], brief["did"])
            self.assertGreaterEqual(calls.today(db)["booked"], 1)

    def test_a_promised_call_back_needs_a_number_and_belongs_to_who_promised(self):
        self.hand_off()
        with self.assertRaises(HTTPException) as refused, psycopg.connect() as db:
            staff_callback.promise(db, self.call, self.user)
        self.assertEqual(refused.exception.status_code, 422)
        self.assertEqual(staff_callback.masked(self.db, [str(self.call)]), {})
        with psycopg.connect() as db:
            staff_callback.promise(db, self.call, self.user, "98123 45678")
        self.assertEqual(self.db.execute("SELECT phone,owner,state,source FROM callback_requests WHERE call_id=%s", (self.call,)).fetchall(),
                         [("9812345678", self.user, "assigned", "staff")])
        self.assertTrue(call_summary.briefs([self.call])[str(self.call)]["todo"])

    def test_half_a_number_is_no_number(self):
        self.hand_off("98123")
        self.assertEqual(call_summary.summaries(self.db, [self.call])[str(self.call)]["next"]["text"], "Read the call. We have no number.")

    def test_the_number_they_gave_is_used_and_shown_masked(self):
        self.hand_off("9812345678")
        self.assertEqual(staff_callback.masked(self.db, [str(self.call)]), {str(self.call): "98******78"})
        with psycopg.connect() as db:
            staff_callback.promise(db, self.call, self.user)
        self.assertEqual(self.db.execute("SELECT count(*) FROM callback_requests WHERE call_id=%s AND phone='9812345678'", (self.call,)).fetchone()[0], 1)

    def test_a_mistyped_number_is_refused_not_replaced(self):
        self.hand_off("9812345678")
        for typed in ("12345", "98123", "", "call her son"):
            with self.subTest(typed), self.assertRaises(HTTPException) as refused, psycopg.connect() as db:
                staff_callback.promise(db, self.call, self.user, typed)
            self.assertEqual(refused.exception.status_code, 422)
        self.assertEqual(self.db.execute("SELECT count(*) FROM callback_requests WHERE call_id=%s", (self.call,)).fetchone()[0], 0)

    def test_the_recap_says_what_was_answered_and_nothing_the_caller_said(self):
        audit.record(self.db, self.call, "knowledge.answered", doc_id="none", version=1, heading="Visiting hours")
        self.assertEqual(call_summary.recap(self.db, self.call, "en"), {"asked": ["Visiting hours"], "staff": None, "unclear": False})
        audit.record(self.db, self.call, "booking.unknown", op=str(uuid4()), operation="book", reason="timeout")
        self.hand_off()
        found = call_summary.recap(self.db, self.call, "hi")
        self.assertEqual((found["staff"], found["unclear"]), ("asked", True))

    def test_times_of_a_call_and_of_the_last_days(self):
        self.turn("what are the visiting hours")
        self.db.execute("""UPDATE turn_traces SET api=api||'{"ms":400,"model":[],"hospital":[]}',
            voice='{"stt_ms":100,"turn_end_ms":500,"api_ms":420,"first_audio_ms":1000}' WHERE call_id=%s""", (self.call,))
        found = step_times.of_call(self.db, self.call)
        self.assertEqual([(t["n"], t["total"]) for t in found["turns"]], [(1, 1000)])
        self.assertGreaterEqual(step_times.recent(self.db, 7)["turns"]["total"]["n"], 1)


class KeptNumberTests(RecordedCase):
    def test_an_open_card_keeps_its_number_and_nothing_else(self):
        self.hand_off("9812345678")
        self.db.execute("UPDATE hospital_sessions SET name='Asha Verma',born='1985-04-02',code_digest='x',request='my knee' WHERE call_id=%s", (self.call,))
        self.db.execute("UPDATE calls SET closed_at=now()-interval '3 hours' WHERE id=%s", (self.call,))
        retention.sweep(self.db)
        self.assertEqual(staff_callback.masked(self.db, [str(self.call)]), {str(self.call): "98******78"})
        self.assertEqual(self.db.execute("SELECT name,born,code_digest,request,intro,candidates FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone(), (None,) * 6)
        self.assertIn("Call them back", call_summary.summaries(self.db, [self.call])[str(self.call)]["next"]["text"])
        self.db.execute("UPDATE handoffs SET resolved_at=now() WHERE call_id=%s", (self.call,))
        retention.sweep(self.db)
        self.assertEqual(staff_callback.masked(self.db, [str(self.call)]), {})


class RouteTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.new_call()
        self.secret = uuid4().hex
        self.db.execute("UPDATE calls SET close_digest=%s,opened_at=now(),his_patient=NULL WHERE id=%s",
                        (hashlib.sha256(self.secret.encode()).hexdigest(), self.call))

    def end(self):
        answer = self.client.post(f"/api/calls/{self.call}/end", json={"secret": self.secret})
        answer.raise_for_status()
        return answer.json()

    def card(self):
        answer = self.client.get("/api/staff/handoffs", auth=self.desk)
        answer.raise_for_status()
        return next(item for item in answer.json() if item["call"] == str(self.call))

    def test_the_card_says_what_happened_and_resolving_can_promise_a_call(self):
        self.db.execute("INSERT INTO handoffs(call_id,reason) VALUES (%s,'Caller requested staff')", (self.call,))
        self.assertIsNone(self.card()["number"])
        self.assertEqual(self.card()["brief"]["now"], "Waiting for staff to pick up")
        self.assertEqual(self.end()["recap"], {"asked": [], "staff": "asked", "unclear": False})
        path = f"/api/staff/handoffs/{self.call}/resolve"
        body = {"note": "Calling them back", "call_back": True}
        self.assertEqual(self.client.post(path, json=body, auth=self.desk).status_code, 422)
        self.assertTrue(self.card()["canResolve"])  # the refusal closed nothing
        self.client.post(path, json={**body, "phone": "9812345678"}, auth=self.desk).raise_for_status()
        self.assertEqual(self.db.execute("SELECT owner,phone FROM callback_requests WHERE call_id=%s", (self.call,)).fetchall(),
                         [(self.desk[0], "9812345678")])

    def test_hanging_up_while_staff_promise_a_call_does_not_deadlock(self):
        self.db.execute("INSERT INTO handoffs(call_id,reason,ended_at) VALUES (%s,'Caller requested staff',now())", (self.call,))
        body = {"note": "Calling them back", "call_back": True, "phone": "9812345678"}
        with psycopg.connect() as ending, ThreadPoolExecutor(1) as pool:
            ending.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE", (self.call,))  # what /end does first
            saving = pool.submit(self.client.post, f"/api/staff/handoffs/{self.call}/resolve", json=body, auth=self.desk)
            time.sleep(0.5)
            ending.execute("SET lock_timeout='2s'")
            ending.execute("UPDATE handoffs SET ended_at=now() WHERE call_id=%s", (self.call,))  # and then
            ending.commit()
            saving.result(10).raise_for_status()

    def test_a_call_that_reception_ended_still_owes_the_page_its_recap(self):
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
        self.assertIn("recap", self.end())
        self.db.execute("UPDATE calls SET closed_at=now()-interval '3 minutes' WHERE id=%s", (self.call,))
        self.assertEqual(self.end(), {"ended": True})

    def test_the_times_need_a_sign_in(self):
        for path in ("/api/staff/times", f"/api/staff/calls/{self.call}/times"):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.client.get(path, auth=self.desk).raise_for_status()
        self.assertEqual(self.client.get(f"/api/staff/calls/{uuid4()}/times", auth=self.desk).status_code, 404)


if __name__ == "__main__":
    unittest.main()
