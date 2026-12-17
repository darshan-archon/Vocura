"""Browser callers wait in line for a free reception line instead of being turned away (call_queue.py)."""
import os
from unittest.mock import patch

import calls
from test_escalation import ReceptionApiCase


class CallQueueTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, MAX_ACTIVE_CALLS="1", MAX_CALLS_PER_MINUTE="50", QUEUE_MAX="3"))
        self.db.execute("DELETE FROM call_queue")
        self.db.execute("UPDATE calls SET closed_at=now() WHERE closed_at IS NULL")

    def dial(self, channel="web"):
        return self.client.post("/api/calls", json={"language": "en-IN", "channel": channel})

    def ask(self, made):
        response = self.client.post(f"/api/calls/{made['call']}/wait", json={"secret": made["close_secret"]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def end(self, made):
        self.client.post(f"/api/calls/{made['call']}/end", json={"secret": made["close_secret"]}).raise_for_status()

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

    def test_the_phone_line_and_a_full_queue_are_still_turned_away(self):
        self.dial()
        self.assertEqual(self.dial("phone").status_code, 429)
        for _ in range(3):
            self.assertTrue(self.dial().json()["queued"])
        refused = self.dial()
        self.assertEqual((refused.status_code, refused.headers["Retry-After"]), (429, "60"))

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

    def test_leaving_the_line_and_what_staff_see(self):
        self.dial()
        waiting, leaving = self.dial().json(), self.dial().json()
        self.end(leaving)
        self.assertEqual(self.ask(waiting)["position"], 1)
        line = self.client.get("/api/staff/line", auth=(os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"]))
        self.assertEqual(line.json()["waiting"], 1)
        shown = {row["call"] for row in calls.history(self.db)}
        self.assertNotIn(leaving["call"], shown)  # never reached reception: not a call on the Calls page
