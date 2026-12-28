"""Call-back requests have one owner, real states and tries, a trail, and only "reached" completes them (callbacks.py).
Post-visit follow-ups count tries that did not reach the patient instead of closing (visits.close_callback)."""
import os
from uuid import uuid4

import call_summary
import callbacks
import retention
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

    def test_a_message_without_a_number_is_read_and_a_number_must_be_called(self):
        message = callbacks.leave(self.db, None, "en-IN", "Sister Mary was wonderful")
        self.assertIsNone(self.item(message)["phone"])
        self.assertEqual(self.post(f"/{message}/attempts", {"result": "read"}).json()["state"], "completed")
        self.assertEqual(self.post(f"/{self.open_one()}/attempts", {"result": "read"}).status_code, 422)

    def test_a_promise_to_call_back_is_on_the_list_and_told_in_the_summary(self):
        self.db.execute("""INSERT INTO handoffs(call_id, reason, ended_at) VALUES (%s,'Caller requested staff', now())""", (self.call,))
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
        story = lambda: call_summary.summaries(self.db, [self.call])[str(self.call)]
        resolve = lambda **more: self.client.post(f"/api/staff/handoffs/{self.call}/resolve", auth=self.desk,
                                                  json={"note": "Calling them back", "call_back": True, **more})
        self.assertEqual(resolve().status_code, 422)      # no number on the call, so nothing was closed or promised
        self.assertIsNone(self.db.execute("SELECT resolved_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0])
        self.db.execute("INSERT INTO hospital_sessions(call_id, stage, purpose, phone) VALUES (%s,'done','book','9876500021')", (self.call,))
        waiting = next(h for h in self.client.get("/api/staff/handoffs", auth=self.desk).json() if h["call"] == str(self.call))
        self.assertEqual(waiting["number"], "98******21")
        self.assertEqual(resolve().status_code, 200)
        row = next(i for i in self.client.get("/api/staff/callbacks", auth=self.desk).json() if i["call"] == str(self.call))
        self.assertEqual((row["owner"], row["phone"], row["state"]), (self.desk[0], "9876500021", "assigned"))
        self.assertIn("patient", row)       # who it is, when we know
        self.assertEqual(story()["next"], {"text": "Call them back. It is on the home page.", "todo": True})
        self.post(f"/{row['id']}/attempts", {"result": "no_answer"}).raise_for_status()
        self.assertEqual(story()["next"]["text"], "Try calling them again.")
        self.post(f"/{row['id']}/attempts", {"result": "reached"}).raise_for_status()
        self.assertIn("called them back", story()["did"][-1]["text"])
        self.assertFalse(story()["next"]["todo"])

    def dial(self, caller):
        """A call over the phone line, as the bridge reports it."""
        answer = self.client.post("/api/calls", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                  json={"channel": "phone", "language": "en-IN", "caller": caller})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.call = answer.json()["call"]
        return lambda: self.client.post(f"/api/calls/{self.call}/end", json={"secret": answer.json()["close_secret"]}).raise_for_status()

    def card(self):
        return next(h for h in self.client.get("/api/staff/handoffs", auth=self.desk).json() if h["call"] == self.call)

    def test_an_urgent_phone_caller_who_is_cut_off_can_be_rung_though_they_gave_no_number(self):
        hang_up = self.dial("+919876500047")
        self.turn("I have severe chest pain and cannot breathe")
        self.assertEqual((self.card()["urgency"], self.card()["number"]), ("Urgent", "98******47"))       # while they are on the line
        hang_up()
        self.assertEqual((self.card()["ended"], self.card()["number"]), (True, "98******47"))
        past = next(c for c in self.client.get("/api/staff/calls", auth=self.desk).json()["calls"] if c["call"] == self.call)
        self.assertEqual((past["number"], past["todo"]), ("98******47", True))
        self.assertNotIn("left no number", str(past))
        self.client.post(f"/api/staff/handoffs/{self.call}/resolve", auth=self.desk,
                         json={"note": "Calling them back", "call_back": True}).raise_for_status()
        row = next(i for i in self.client.get("/api/staff/callbacks", auth=self.desk).json() if i["call"] == self.call)
        self.assertEqual((row["phone"], row["urgent"], row["owner"]), ("9876500047", True, self.desk[0]))
        said = str(self.db.execute("SELECT array_agg(data::text) FROM call_events WHERE call_id=%s", (self.call,)).fetchone())
        self.assertNotIn("9876500047", said)

    def test_the_number_they_ring_from_comes_before_one_they_said_and_only_the_phone_line_may_give_it(self):
        self.db.execute("INSERT INTO hospital_sessions(call_id, stage, purpose, phone) VALUES (%s,'done','book','9876500021')", (self.call,))
        self.assertEqual(callbacks.number_for(self.db, self.call), "9876500021")
        self.db.execute("UPDATE calls SET line_number='9876500047' WHERE id=%s", (self.call,))
        self.assertEqual(callbacks.number_for(self.db, self.call), "9876500047")
        self.assertEqual(self.client.post("/api/calls", json={"caller": "9876500047"}).status_code, 422)
        self.assertEqual(self.client.post("/api/calls", json={"channel": "phone", "caller": "9876500047"}).status_code, 403)

    def test_what_the_phone_network_sends_as_a_number(self):
        for given, kept in (("+919876500047", "9876500047"), ("09876500047", "9876500047"), ("02227500047", "2227500047"),
                            ("anonymous", None), ("", None), ("+14155550147", None), ("1800123456", None)):
            self.assertEqual(callbacks.line_digits(given), kept, given)

    def test_a_landline_and_any_finished_call_can_be_rung_back_once(self):
        hang_up = self.dial("02227500047")
        path = f"/api/staff/calls/{self.call}/callback"
        self.assertEqual(self.client.post(path, auth=self.desk).status_code, 409)          # still talking
        read = lambda: self.client.get(f"/api/staff/calls/{self.call}/transcript", auth=self.desk).json()["number"]
        self.assertIsNone(read())
        hang_up()
        self.assertEqual(read(), "22******47")
        self.assertEqual(self.client.post(path).status_code, 401)
        self.client.post(path, auth=self.desk).raise_for_status()
        self.assertEqual(self.client.post(path, auth=self.other).status_code, 409)
        self.assertIsNone(read())
        row = next(i for i in self.client.get("/api/staff/callbacks", auth=self.desk).json() if i["call"] == self.call)
        self.assertEqual(row["phone"], "2227500047")

    def test_the_calling_number_is_kept_for_a_day(self):
        self.dial("9876500047")()
        for age, kept in (("20 hours", "9876500047"), ("25 hours", None)):
            self.db.execute("UPDATE calls SET closed_at=now()-%s::interval WHERE id=%s", (age, self.call))
            retention.sweep(self.db)
            self.assertEqual(callbacks.line_number(self.db, self.call), kept)

    def test_a_missed_caller_keeps_only_their_number_until_staff_ring_them(self):
        self.db.execute("INSERT INTO handoffs(call_id, reason, ended_at) VALUES (%s,'Caller requested staff', now())", (self.call,))
        self.db.execute("UPDATE calls SET opened_at=now()-interval '4 hours', closed_at=now()-interval '3 hours' WHERE id=%s", (self.call,))
        self.db.execute("""INSERT INTO hospital_sessions(call_id, stage, purpose, phone, name, born)
            VALUES (%s,'done','book','9876500021','Asha Rao','1990-02-03')""", (self.call,))
        self.db.execute("UPDATE hospital_sessions SET last_phone='9876500033',born_part='4 April' WHERE call_id=%s",
                        (self.call,))
        retention.sweep(self.db)
        self.assertEqual(self.db.execute("SELECT last_phone,born_part FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), (None, None))
        kept = lambda: self.db.execute("SELECT phone, name, born FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(kept(), ("9876500021", None, None))
        self.db.execute("UPDATE handoffs SET resolved_at=now() WHERE call_id=%s", (self.call,))
        retention.sweep(self.db)
        self.assertIsNone(kept())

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
