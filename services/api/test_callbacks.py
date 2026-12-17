"""Call-back requests have one owner, real states and tries, a trail, and only "reached" completes them (callbacks.py).
Post-visit follow-ups count tries that did not reach the patient instead of closing (visits.close_callback)."""
import os
from uuid import uuid4

from accounts import create
from test_escalation import ReceptionApiCase


class CallbackTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.db.execute("TRUNCATE callback_requests CASCADE")
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.other = ("desk-" + uuid4().hex[:8], "fixture-password")
        create(self.db, self.other[0], "receptionist", self.other[1])

    def post(self, path, body=None, auth=None):
        return self.client.post("/api/staff/callbacks" + path, json=body or {}, auth=auth or self.desk)

    def open_one(self):
        made = self.post("", {"phone": "98765 43210", "reason": "Asked about report collection"})
        self.assertEqual(made.status_code, 200, made.text)
        return made.json()["id"]

    def item(self, request_id, view="open"):
        listed = self.client.get("/api/staff/callbacks", params={"view": view}, auth=self.desk).json()
        return next((i for i in listed if i["id"] == request_id), None)

    def test_a_note_never_completes_a_call_back(self):
        request_id = self.open_one()
        self.assertEqual(self.post(f"/{request_id}/notes", {"note": "Rang, will try again"}).status_code, 200)
        self.assertEqual(self.item(request_id)["state"], "assigned")
        self.assertEqual([t["action"] for t in self.item(request_id)["trail"]], ["requested", "assigned", "noted"])

    def test_tries_that_miss_the_caller_count_and_then_close_as_unreachable(self):
        request_id = self.open_one()
        first = self.post(f"/{request_id}/attempts", {"result": "no_answer"}).json()
        self.assertEqual(first, {"state": "attempted", "attempts": 1})
        item = self.item(request_id)
        self.assertFalse(item["due"])  # the next try waits
        self.post(f"/{request_id}/attempts", {"result": "left_message", "note": "Voicemail"})
        last = self.post(f"/{request_id}/attempts", {"result": "busy"}).json()
        self.assertEqual(last, {"state": "unreachable", "attempts": 3})
        self.assertIsNone(self.item(request_id))  # no longer open
        closed = self.item(request_id, "closed")
        self.assertEqual((closed["state"], closed["phone"]), ("unreachable", None))  # number cleared on close
        self.assertEqual(self.post(f"/{request_id}/attempts", {"result": "reached"}).status_code, 409)

    def test_only_reaching_the_caller_completes_it(self):
        request_id = self.open_one()
        done = self.post(f"/{request_id}/attempts", {"result": "reached", "note": "Told them the counter hours"}).json()
        self.assertEqual(done["state"], "completed")
        closed = self.item(request_id, "closed")
        self.assertEqual((closed["outcome"], closed["closedBy"]), ("reached", self.desk[0]))

    def test_one_owner_at_a_time_and_passing_it_on(self):
        request_id = self.open_one()
        self.assertEqual(self.post(f"/{request_id}/claim", auth=self.other).status_code, 409)
        self.assertEqual(self.post(f"/{request_id}/attempts", {"result": "no_answer"}, auth=self.other).status_code, 409)
        passed = self.post(f"/{request_id}/claim", {"to": self.other[0]})
        self.assertEqual(passed.json(), {"owner": self.other[0]})
        self.assertEqual(self.post(f"/{request_id}/attempts", {"result": "reached"}, auth=self.other).json()["state"],
                         "completed")

    def test_cancel_and_a_wrong_number(self):
        first, second = self.open_one(), self.open_one()
        self.assertEqual(self.post(f"/{first}/cancel", {"note": "Caller rang back and was helped"}).json(),
                         {"state": "cancelled"})
        self.assertEqual(self.post(f"/{second}/attempts", {"result": "wrong_number"}).json()["state"], "unreachable")

    def test_staff_sign_in_is_needed_and_numbers_are_checked(self):
        self.assertEqual(self.client.get("/api/staff/callbacks").status_code, 401)
        self.assertEqual(self.post("", {"phone": "12345 67890"}).status_code, 422)  # not a mobile number


class FollowUpTriesTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.ref = "R-" + uuid4().hex[:8]
        starts = self.db.execute("""INSERT INTO slots(starts) VALUES
            (date_trunc('day', now()::timestamp) + interval '400 days' + %s * interval '1 second') RETURNING starts""",
                                 (uuid4().int % 10**7,)).fetchone()[0]
        self.db.execute("INSERT INTO bookings(ref, call_id, starts) VALUES (%s,%s,%s)", (self.ref, self.call, starts))
        self.db.execute("INSERT INTO visits(ref, visit_day, status, follow_up) VALUES (%s, current_date, 'Completed', 'Requested')",
                        (self.ref,))
        self.db.execute("INSERT INTO followups(ref, owner) VALUES (%s,%s)", (self.ref, self.desk[0]))

    def close(self, outcome):
        reply = self.client.post(f"/api/staff/visits/{self.ref}/callback/close", json={"outcome": outcome}, auth=self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_a_message_left_is_a_try_not_a_handled_callback(self):
        self.assertEqual(self.close("Left message"), {"followUp": "Requested", "attempts": 1})
        self.assertEqual(self.db.execute("SELECT follow_up FROM visits WHERE ref=%s", (self.ref,)).fetchone()[0], "Requested")
        self.close("Unable to reach patient")
        third = self.close("Unable to reach patient")
        self.assertEqual(third["followUp"], "Handled")
        outcome = self.db.execute("SELECT outcome FROM followups WHERE ref=%s", (self.ref,)).fetchone()[0]
        self.assertEqual(outcome, "Not reached after 3 tries")
        kinds = [k for k, in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq", (self.call,))]
        self.assertEqual(kinds.count("followup.attempted"), 3)

    def test_reaching_the_patient_handles_it(self):
        self.assertEqual(self.close("Reached patient")["followUp"], "Handled")
