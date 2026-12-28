"""Browser callers wait in line for a free reception line instead of being turned away (call_queue.py)."""
import os
from unittest.mock import patch

import call_queue
import calls
from test_escalation import ReceptionApiCase


class CallQueueTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, MAX_ACTIVE_CALLS="1", MAX_CALLS_PER_MINUTE="50", QUEUE_MAX="3"))
        self.db.execute("DELETE FROM call_queue")
        self.db.execute("UPDATE calls SET closed_at=now() WHERE closed_at IS NULL")

    def dial(self, channel="web"):
        return self.client.post("/api/calls",headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}, json={"language": "en-IN", "channel": channel})

    def ask(self, made):
        response = self.client.post(f"/api/calls/{made['call']}/wait", json={"secret": made["close_secret"]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def end(self, made):
        self.client.post(f"/api/calls/{made['call']}/end", json={"secret": made["close_secret"]}).raise_for_status()

    def test_urgent_click_racing_admission_is_recorded_once(self):
        first, held = self.dial().json(), self.dial().json()
        self.end(first)
        self.assertTrue(self.ask(held)["admitted"])
        path = f"/api/calls/{held['call']}/urgent"
        for _ in range(2):
            result = self.client.post(path, json={"secret": held["close_secret"]})
            self.assertTrue(result.json()["admitted"])
        self.assertEqual(self.db.execute("""SELECT kind FROM call_events WHERE call_id=%s
            AND kind='handoff.alerted'""", (held["call"],)).fetchall(), [("handoff.alerted",)])
        self.end(held)
        for action in ("urgent", "wait"):
            response = self.client.post(f"/api/calls/{held['call']}/{action}", json={"secret":held["close_secret"]})
            self.assertNotIn("token", response.json())

    def test_multiple_priority_callers_never_promised_first_place(self):
        self.enterContext(patch.dict(os.environ, URGENT_RESERVE_LINES="0"))
        self.dial()
        for index in range(2):
            item = self.dial().json()
            reply = self.client.post(f"/api/calls/{item['call']}/urgent", json={"secret":item["close_secret"]}).json()
            self.assertEqual(reply["position"], index + 1)
            self.assertIn("112", reply["message"])
            self.assertNotIn("next in line", reply["message"])

    def test_callers_wait_in_order_and_take_the_line_when_it_frees(self):
        first = self.dial().json()
        self.assertIn("token", first)
        second, third = self.dial().json(), self.dial().json()
        self.assertEqual((second["queued"], second["position"]), (True, 1))
        self.assertNotIn("token", second)
        self.assertEqual(third["position"], 2)
        self.assertEqual(self.ask(third), {"waiting": True, "position": 2, "minutes": third["minutes"]})
        self.assertEqual(self.ask(second)["position"], 1)

        self.end(first)
        self.assertEqual(self.ask(third)["position"], 2)  # not its turn: the caller ahead gets the free line
        admitted = self.ask(second)
        self.assertTrue(admitted["admitted"])
        self.assertTrue(admitted["token"])
        self.assertTrue(self.ask(second)["admitted"])  # asking again is harmless
        self.assertEqual(self.ask(third)["position"], 1)
        waited = self.db.execute("""SELECT q.admitted_at IS NOT NULL, c.opened_at >= q.enqueued_at
            FROM call_queue q JOIN calls c ON c.id=q.call_id WHERE q.call_id=%s""", (second["call"],)).fetchone()
        self.assertEqual(waited, (True, True))  # the call's 15 minutes start when it is admitted

    def test_phone_callers_wait_too_and_a_full_queue_is_turned_away_with_112(self):
        self.dial()
        held = self.dial("phone").json()  # the phone bridge holds the caller (services/voice/phone.py)
        self.assertEqual((held["queued"], held["position"]), (True, 1))
        for _ in range(2):
            self.assertTrue(self.dial().json()["queued"])
        refused = self.dial("phone")
        self.assertEqual((refused.status_code, refused.headers["Retry-After"]), (429, "60"))
        self.assertIn("112", refused.json()["detail"])

    def test_a_phone_caller_on_the_hold_loop_has_longer_between_asks(self):
        self.dial()
        held = self.dial("phone").json()
        self.db.execute("UPDATE call_queue SET heartbeat_at=now()-interval '30 seconds' WHERE call_id=%s", (held["call"],))
        self.assertTrue(self.ask(held)["waiting"])  # 30 s is one turn of the hold loop, not a hang-up

    def test_an_urgent_caller_goes_first_on_a_kept_line_and_straight_to_staff(self):
        first = self.dial().json()
        routine, urgent = self.dial().json(), self.dial().json()
        said = self.client.post(f"/api/calls/{urgent['call']}/urgent", json={"secret": urgent["close_secret"]}).json()
        self.assertIn("112", said["message"])
        self.assertTrue(said["admitted"])  # one line is kept for urgent callers beyond MAX_ACTIVE_CALLS
        self.assertTrue(said["token"])
        handoff = self.db.execute("SELECT reason, triage_at IS NOT NULL FROM handoffs WHERE call_id=%s",
                                  (urgent["call"],)).fetchone()
        self.assertEqual(handoff, ("Urgency or distress", True))
        state = self.client.get(f"/internal/calls/{urgent['call']}/transfer",
                                headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}).json()
        self.assertTrue(state["urgentLine"])
        self.assertIn("112", state["welcome"])
        self.assertEqual(self.ask(routine)["position"], 1)  # the routine caller still waits for a normal line
        self.end(first)
        self.assertTrue(self.ask(routine)["waiting"])  # the urgent call is on a line until it ends
        self.end(urgent)
        self.assertTrue(self.ask(routine)["admitted"])

    def test_urgent_callers_wait_first_when_even_the_kept_lines_are_busy(self):
        self.enterContext(patch.dict(os.environ, URGENT_RESERVE_LINES="0"))
        self.dial()
        routine, urgent = self.dial().json(), self.dial().json()
        said = self.client.post(f"/api/calls/{urgent['call']}/urgent", json={"secret": urgent["close_secret"]}).json()
        self.assertEqual((said["waiting"], said["position"]), (True, 1))
        self.assertEqual(self.ask(routine)["position"], 2)

    def test_a_waiting_caller_can_ask_for_a_call_back_instead(self):
        self.dial()
        waiting, behind = self.dial().json(), self.dial().json()
        refused = self.client.post(f"/api/calls/{waiting['call']}/callback",
                                   json={"secret": waiting["close_secret"], "phone": "12345"})
        self.assertEqual(refused.status_code, 422)
        made = self.client.post(f"/api/calls/{waiting['call']}/callback",
                                json={"secret": waiting["close_secret"], "phone": "+91 98765 43210"})
        self.assertEqual(made.status_code, 200, made.text)
        self.assertIn("112", made.json()["message"])
        self.assertEqual(self.ask(waiting), {"ended": True, "reason": "callback"})
        self.assertEqual(self.ask(behind)["position"], 1)
        row = self.db.execute("SELECT source, phone, state FROM callback_requests WHERE call_id=%s",
                              (waiting["call"],)).fetchone()
        self.assertEqual(row, ("queue", "9876543210", "queued"))

    def test_many_callers_asking_at_once_never_take_the_same_line_twice(self):
        from concurrent.futures import ThreadPoolExecutor
        from fastapi.testclient import TestClient
        from main import app
        self.enterContext(patch.dict(os.environ, MAX_ACTIVE_CALLS="3", QUEUE_MAX="20"))
        holders = [self.dial().json() for _ in range(3)]
        waiting = [self.dial().json() for _ in range(8)]
        for made in holders:
            self.end(made)

        def ask(made):
            client = TestClient(app)
            return client.post(f"/api/calls/{made['call']}/wait", json={"secret": made["close_secret"]}).json()

        admitted = 0
        for _ in range(4):  # several rounds of everyone asking at once
            with ThreadPoolExecutor(8) as pool:
                admitted = sum(1 for answer in pool.map(ask, waiting) if answer.get("admitted"))
        self.assertEqual(admitted, 3)
        active = self.db.execute("""SELECT count(*) FROM call_queue WHERE state='admitted'
            AND call_id = ANY(%s)""", ([m["call"] for m in waiting],)).fetchone()[0]
        self.assertEqual(active, 3)

    def test_a_caller_who_stops_asking_or_waits_too_long_leaves_the_line(self):
        self.dial()
        gone, slow, staying = self.dial().json(), self.dial().json(), self.dial().json()
        self.db.execute("UPDATE call_queue SET heartbeat_at=now()-interval '30 seconds' WHERE call_id=%s", (gone["call"],))
        self.db.execute("UPDATE call_queue SET enqueued_at=now()-interval '6 minutes' WHERE call_id=%s", (slow["call"],))
        self.assertEqual(self.ask(staying)["position"], 1)
        self.assertEqual(self.ask(slow), {"ended": True, "reason": "expired"})
        closed = self.db.execute("SELECT count(*) FROM calls WHERE id = ANY(%s) AND closed_at IS NOT NULL",
                                 ([gone["call"], slow["call"]],)).fetchone()[0]
        self.assertEqual(closed, 2)

    def test_the_most_at_once_counts_calls_that_overlapped(self):
        """Two that overlapped and one after them is two at once, and a lost connection stops counting."""
        self.db.execute("UPDATE calls SET opened_at=now()-interval '2 days', closed_at=now()-interval '2 days'")
        start = "date_trunc('day', now() AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'"
        span = f"least(now() - {start}, interval '1 hour')"
        for begin, end in ((.1, .3), (.2, .4), (.5, .6)):
            self.db.execute(f"""INSERT INTO calls(id, opened_at, closed_at)
                VALUES (gen_random_uuid(), {start} + {span} * %s, {start} + {span} * %s)""", (begin, end))
        seen = call_queue.lines(self.db)
        self.assertEqual((seen["mostToday"], seen["inUse"]), (2, 0))

    def test_leaving_the_line_and_what_staff_see(self):
        self.dial()
        waiting, leaving = self.dial().json(), self.dial().json()
        self.end(leaving)
        self.assertEqual(self.ask(waiting)["position"], 1)
        line = self.client.get("/api/staff/line", auth=(os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"]))
        self.assertEqual({key: line.json()[key] for key in ("waiting", "urgentWaiting", "lines", "reserve", "inUse")},
                         {"waiting": 1, "urgentWaiting": 0, "lines": 1, "reserve": 2, "inUse": 1})
        shown = {row["call"] for row in calls.history(self.db)}
        self.assertNotIn(leaving["call"], shown)  # never reached reception: not a call on the Calls page
