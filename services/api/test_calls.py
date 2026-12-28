import os

from psycopg.types.json import Jsonb

import calls
from hospital_desk import ASK_PHONE
from test_hospital_link import ConnectedCase


class CallHistoryTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])

    def transcript(self, call):
        reply = self.client.get(f"/api/staff/calls/{call}/transcript", auth=self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_a_booked_call_has_a_transcript_in_order_with_its_steps(self):
        call = self.new_call()
        self.assertIn("Which doctor", self.turn("eye clinic tomorrow morning"))
        self.turn("Dr Mehta")
        self.turn("yes confirm")
        body = self.transcript(call)
        who = [line["who"] for line in body["lines"]]
        self.assertEqual(who[:2], ["caller", "vocura"])
        self.assertEqual(body["lines"][0]["text"], "eye clinic tomorrow morning")
        booked = next(i for i, line in enumerate(body["lines"]) if line["who"] == "step" and line["text"].startswith("Booked"))
        confirm = max(i for i, line in enumerate(body["lines"]) if line["who"] == "caller")
        self.assertLess(confirm, booked)
        self.assertEqual(body["lines"][-1]["who"], "vocura")
        self.assertTrue(body["recorded"])
        listed = next(c for c in self.client.get("/api/staff/calls", auth=self.desk).json()["calls"] if c["call"] == call)
        self.assertEqual((listed["outcome"], listed["asked"], listed["turns"], listed["handledBy"]),
                         ("Booked", "eye clinic tomorrow morning", 3, "Vocura"))
        self.assertEqual(listed["patient"]["name"], "Asha Verma")

    def test_a_question_answered_from_the_hospitals_own_list_counts_as_answered(self):
        call = self.new_call()
        def came_to(*goals):
            self.db.execute("DELETE FROM turns WHERE call_id=%s", (call,))
            self.db.execute("INSERT INTO turns(call_id,turn_id,said,reply,decided_by,dialogue) VALUES (%s,gen_random_uuid(),'Which doctors do you have?','x','model',%s)",
                            (call, Jsonb({"plan": {"goals": [[kind, "", "", "self", "", state] for kind, state in goals]}})))
            item = next(c for c in calls.history(self.db) if c["call"] == call)
            return item["outcome"], item["tone"], item["did"][0]["text"]
        self.assertEqual(came_to(("directory", "answered")), ("Answered", "done", "Answered their question"))
        self.assertEqual(came_to(("directory", "answered"), ("book", "open"))[:2], ("Nothing booked", "quiet"))

    def test_steps_stay_with_their_turn_when_the_clock_was_set_back(self):
        call = self.new_call()
        for said in ("eye clinic tomorrow morning", "Dr Mehta", "yes confirm"):
            self.turn(said)
        before = [(line["who"], line["text"]) for line in self.transcript(call)["lines"]]
        for back in (2, 60):
            self.db.execute("UPDATE call_events SET at=at-make_interval(secs=>%s) WHERE call_id=%s", (back, call))
            after = [(line["who"], line["text"]) for line in self.transcript(call)["lines"]]
            self.assertEqual(after, before)
        last = len(after) - 1 - [who for who, _ in after][::-1].index("caller")
        self.assertEqual({who for who, _ in after[last + 1:-1]}, {"step"})
        self.assertEqual((after[last][1], after[-1][0]), ("yes confirm", "vocura"))

    def shown(self, call):
        return [(line["who"], line["text"]) for line in self.transcript(call)["lines"]]

    def add(self, call, kind, at="clock_timestamp()", **data):
        self.db.execute(f"INSERT INTO call_events(call_id,kind,at,data) VALUES (%s,%s,{at},%s)", (call, kind, Jsonb(data)))

    def test_a_step_between_two_turns_stands_between_them(self):
        call = self.new_call()
        self.turn("eye clinic tomorrow morning")
        for kind in ("booking.unknown", "handoff.accepted", "handoff.handback"):
            self.add(call, kind, by="Neha")
        self.turn("Dr Mehta")
        self.add(call, "handoff.accepted", by="Ravi")
        steps = ["The booking outcome was unclear: check the hospital book", "Neha picked up", "Neha handed the call back to Vocura"]
        for back in (0, 60):  # also when the clock was set back
            self.db.execute("UPDATE call_events SET at=at-make_interval(secs=>%s) WHERE call_id=%s", (back, call))
            shown = self.shown(call)
            asked = shown.index(("caller", "Dr Mehta"))
            self.assertEqual([text for _, text in shown[asked - 3:asked]], steps)
            self.assertEqual(shown[asked - 4][0], "vocura")
            self.assertEqual(shown[-1], ("step", "Ravi picked up"))

    def test_a_call_that_was_open_during_the_upgrade_keeps_its_order(self):
        call = self.new_call()
        self.turn("eye clinic tomorrow morning")
        self.add(call, "knowledge.abstained")
        old = self.shown(call)
        self.db.execute("UPDATE turns SET last_event=NULL,first_event=NULL,stored_in=NULL WHERE call_id=%s", (call,))
        self.assertEqual(sorted(self.shown(call)), sorted(old))
        self.turn("Dr Mehta")
        shown = self.shown(call)
        self.assertLess(shown.index(("step", "Not in the hospital guide, so Vocura did not guess")), shown.index(("caller", "Dr Mehta")))
        self.assertEqual([row["said"] for row in calls.unanswered(self.db) if row["call"] == call], ["eye clinic tomorrow morning"])

    def test_turns_from_before_the_column_are_ordered_by_time(self):
        call = self.new_call()
        self.turn("eye clinic tomorrow morning")
        self.db.execute("UPDATE turns SET last_event=NULL WHERE call_id=%s", (call,))
        self.db.execute("DELETE FROM call_events WHERE call_id=%s", (call,))
        for text, seconds in (("early", -5), ("late", 60)):
            self.db.execute("INSERT INTO call_events(call_id,kind,at,data) SELECT %s,'knowledge.answered',at+make_interval(secs=>%s),"
                            "jsonb_build_object('heading',%s::text) FROM turns WHERE call_id=%s", (call, seconds, text, call))
        self.assertEqual([line["who"] for line in self.transcript(call)["lines"]], ["step", "caller", "vocura", "step"])

    def test_an_unanswered_question_is_the_one_that_was_asked(self):
        call = self.new_call()
        self.turn("eye clinic tomorrow morning")
        self.db.execute("INSERT INTO call_events(call_id,kind) VALUES (%s,'knowledge.abstained')", (call,))
        self.turn("Dr Mehta")
        for back, known in ((60, True), (0, False)):  # by its turn, then by time as for old rows
            self.db.execute("UPDATE call_events SET at=clock_timestamp()-make_interval(secs=>%s) WHERE kind='knowledge.abstained'", (back,))
            if not known:
                self.db.execute("UPDATE turns SET last_event=NULL WHERE call_id=%s", (call,))
            self.assertEqual([row["said"] for row in calls.unanswered(self.db) if row["call"] == call], ["Dr Mehta"])
    def test_elapsed_time_cannot_move_a_reply_into_a_later_turn(self):
        call = self.new_call()
        self.turn("eye clinic tomorrow morning")
        self.turn("Dr Mehta")
        # Force an estimated completion time beyond the following turn.
        self.db.execute("""UPDATE turns SET ms=30000 WHERE call_id=%s AND at=(
            SELECT min(at) FROM turns WHERE call_id=%s)""",(call,call))
        lines = [x for x in self.transcript(call)["lines"] if x["who"]!="step"]
        self.assertEqual([x["who"] for x in lines],["caller","vocura","caller","vocura"])
        self.assertEqual(lines[1]["ms"],30000)
        self.assertIn("Which doctor",lines[1]["text"])

    def test_private_answers_never_reach_the_transcript(self):
        call = self.new_call(patient=False)
        asked = self.turn("I want to book an appointment")
        self.assertIn(ASK_PHONE.split("?")[0], asked)
        self.turn("9 8 4 5 0 1 2 3 4 5")
        said = [line["text"] for line in self.transcript(call)["lines"] if line["who"] == "caller"]
        self.assertEqual(said[1], "••••••2345")
        self.assertNotIn("98450", repr(self.transcript(call)))

    def test_urgent_calls_show_who_answered_and_the_card_shows_what_was_said(self):
        call = self.new_call()
        self.turn("I have chest pain and cannot breathe")
        card = next(i for i in self.client.get("/api/staff/handoffs", auth=self.desk).json() if i["call"] == call)
        self.assertEqual(card["lastSaid"], ["I have chest pain and cannot breathe"])
        listed = self.client.get("/api/staff/calls", auth=self.desk).json()
        item = next(c for c in listed["calls"] if c["call"] == call)
        self.assertEqual((item["outcome"], item["flags"]), ("Urgent", ["urgent"]))
        self.assertGreaterEqual(listed["today"]["urgent"], 1)
        steps = [line["text"] for line in self.transcript(call)["lines"] if line["who"] == "step"]
        self.assertEqual(steps[0], "Asked for staff: Urgent")

    def test_unknown_calls_and_strangers_are_refused(self):
        self.assertEqual(self.client.get("/api/staff/calls/00000000-0000-0000-0000-000000000000/transcript",
                                         auth=self.desk).status_code, 404)
        self.assertEqual(self.client.get("/api/staff/calls").status_code, 401)
