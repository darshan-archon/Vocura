"""How long each step of a call took (step_times): the steps add up, and what was not measured is not shown as 0."""
from datetime import datetime, timedelta, timezone
import json
import time
from uuid import uuid4

import runtime_trace
import step_times
from test_hospital_link import SERVICE, ConnectedCase

NOON = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
SPOKEN = {"media": {"heard_ms": 300, "turn_ms": 1100, "send_ms": 1450, "playout_ms": 1600},
          "runtime": {"spent": {"model": 900, "hospital": 40}}, "wording_ms": 400}


class SumTests(ConnectedCase):
    def test_the_steps_add_up_to_the_wait(self):
        found = step_times.turn(SPOKEN, 1400)
        self.assertEqual(found, {"hearing": 300, "pause": 800, "model": 900, "hospital": 40, "wording": 400, "backend": 110, "voice": 150, "total": 2700})
        self.assertEqual(sum(v for k, v in found.items() if k != "total"), found["total"])

    def test_what_was_not_measured_is_left_out(self):
        self.assertEqual(step_times.turn(None, None), {})
        self.assertEqual(step_times.turn({"runtime": {}}, 200), {})                         # a turn from before this was measured
        typed = step_times.turn({"runtime": {"spent": {"model": 0, "hospital": 0}}}, 200)
        self.assertEqual(typed, {"model": 0, "hospital": 0, "wording": 0, "backend": 200})  # typed: nothing was heard or spoken
        self.assertNotIn("hearing", step_times.turn({"media": {"turn_ms": 1100}}, None))

    def test_staff(self):
        def events(*pairs):
            return [("handoff." + kind, NOON + timedelta(seconds=s)) for kind, s in pairs]
        self.assertEqual(step_times.staff([]), {})
        self.assertEqual(step_times.staff(events(("requested", 0), ("failed", 9))), {})
        self.assertEqual(step_times.staff(events(("requested", 0), ("accepted", 7), ("joined", 9))), {"pickup": 7.0, "connect": 2.0})
        # accepted, never got through, and taken again: the first pick-up counts, and it did not connect
        self.assertEqual(step_times.staff(events(("requested", 0), ("accepted", 7), ("fallback", 37), ("accepted", 50), ("joined", 51))), {"pickup": 7.0})

    def test_usual_and_slow(self):
        rows = [{"total": n} for n in range(1, 11)]
        self.assertEqual(step_times.spread(rows, ("total", "voice")), {"total": {"average": 5.5, "usual": 5.5, "slow": 9, "n": 10}})
        self.assertEqual(step_times.spread([{"total": 5}], ("total",)), {"total": {"average": 5, "usual": 5, "slow": 5, "n": 1}})

    def test_the_averages_add_up_too(self):
        other = {**SPOKEN, "media": {**SPOKEN["media"], "playout_ms": 1950}, "wording_ms": 0}
        found = step_times.spread([step_times.turn(SPOKEN, 1400), step_times.turn(other, 1400)], (*step_times.STEPS, "total"))
        self.assertEqual(sum(v["average"] for k, v in found.items() if k != "total"), found["total"]["average"])


class CallTests(ConnectedCase):
    def test_a_turn_keeps_what_it_waited_for(self):
        self.new_call(patient=False)
        turn = str(uuid4())
        with runtime_trace.delivery():
            with runtime_trace.waiting("hospital"):
                time.sleep(0.02)
            kept = runtime_trace.snapshot(type("T", (), {"call_id": uuid4(), "turn_id": uuid4()}), "m")["spent"]
        self.assertGreaterEqual(kept["hospital"], 20)
        self.assertEqual(kept["model"], 0)
        body = {"call_id": self.call, "turn_id": turn, "text": "I need to see Dr Neha Shah", "bilingual": True}
        self.assertEqual(self.client.post("/internal/turn", headers=SERVICE, json=body).status_code, 200)
        said = self.client.post(f"/internal/calls/{self.call}/playback", headers=SERVICE, json={
            "turn_id": turn, "phase": "started", "media": SPOKEN["media"]})
        self.assertEqual(said.json(), {"updated": True})
        found = step_times.of_call(self.db, self.call)
        self.assertEqual(len(found["turns"]), 1)
        self.assertEqual(found["turns"][0]["total"], 2700)
        self.assertEqual(set(found["steps"]), {*step_times.STEPS, "total"})
        self.assertNotIn("Neha", json.dumps(found))
        self.assertGreaterEqual(step_times.recent()["turns"]["total"]["n"], 1)

    def test_only_staff_read_it(self):
        self.new_call(patient=False)
        for path in (f"/api/staff/calls/{self.call}/times", "/api/staff/times"):
            self.assertIn(self.client.get(path, cookies={}).status_code, (401, 403), path)
