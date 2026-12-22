"""Shadow memory over real legacy turns: the M3 reference journey, corrections, lost answers and isolation."""
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import psycopg

from reception import extract, memory_manager, orchestrator
from test_reception_shadow import ShadowCase


class MemoryJourneyTests(ShadowCase):
    def memory(self):
        with psycopg.connect() as db:
            return memory_manager.load(db, self.call)

    def current(self):
        subject, task = memory_manager.active_task(self.memory())
        return subject["relation"], task and task["goal"], task and memory_manager.wanted(task)

    def nothing_booked(self):
        self.assertEqual(self.booked(), 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM booking_attempts WHERE call_id=%s", (self.call,)).fetchone()[0], 0)
        self.assertEqual(self.hospital.appointments, self.before)

    def setUp(self):
        super().setUp()
        self.new_call()
        self.before = dict(self.hospital.appointments)

    def test_the_mother_parking_hindi_changed_day_journey(self):
        self.say("I need an eye appointment for my mother tomorrow after five")
        relation, goal, first = self.current()
        self.assertEqual((relation, goal, first["after_local"]), ("mother", "book", "17:00"))
        self.assertIn("department", first)
        self.say("where can I park?")
        self.say("हिंदी में बोलिए")
        self.say("कल नहीं, परसों")
        relation, goal, wanted = self.current()
        self.assertEqual((relation, goal), ("mother", "book"))
        self.assertGreater(wanted["day"], first["day"])
        self.assertEqual({**wanted, "day": first["day"]}, first)  # everything else survived the detour and the language
        self.nothing_booked()

    def test_a_correction_drops_the_offer(self):
        self.offer()
        self.assertTrue(memory_manager.active_task(self.memory())[1]["offer"])
        key, _ = self.say("actually the day after tomorrow")
        offer = memory_manager.active_task(self.memory())[1]["offer"]
        live = self.state()["offer"]
        self.assertEqual(self.checks(key)["correction"], ("dropped", "dropped", True))
        if offer:  # legacy made a new one at once
            self.assertEqual((offer["id"], offer["revision"]), (live["offer_id"], live["offer_revision"]))

    def test_a_booking_completes_its_task(self):
        self.offer()
        key, reply = self.say("yes book it")
        self.assertIn("appointment is confirmed", reply)
        tasks = self.memory()["subjects"]["s1"]["tasks"]
        self.assertEqual([(t["goal"], t["status"], t["offer"]) for t in tasks], [("book", "completed", None)])
        self.assertEqual(tasks[0]["outcome"], {"operation_id": str(key), "result": "completed"})

    def test_memory_is_the_same_after_a_repeated_turn(self):
        key = uuid4()
        self.turn("eye clinic tomorrow morning earliest", key)
        before = self.memory()
        self.turn("eye clinic tomorrow morning earliest", key)
        self.assertEqual(self.memory(), before)

    def test_silence_and_unrelated_speech_write_nothing(self):
        self.offer()
        self.before = dict(self.hospital.appointments)
        for text in ("um", "the weather is nice", "hello hello"):
            self.say(text)
        self.nothing_booked()

    def test_a_yes_for_somebody_else_completes_the_task_that_held_the_offer(self):
        self.say("I need an appointment for my mother")
        self.offer_here()
        key, reply = self.say("yes book it for me")
        self.assertIn("appointment is confirmed", reply)
        done = [(s["relation"], t["outcome"]["operation_id"]) for s in self.memory()["subjects"].values()
                for t in s["tasks"] if t["status"] == "completed"]
        self.assertEqual(done, [("mother", str(key))])

    def offer_here(self):
        key, reply = self.say("eye clinic tomorrow morning earliest")
        self.assertIn("yes confirm to book", reply)
        self.assertEqual(self.current()[0], "mother")
        self.played(key)

    def test_a_turn_that_arrives_late_changes_nothing(self):
        self.offer()
        after = self.memory()
        with psycopg.connect() as db:
            newer, _ = memory_manager.merge(memory_manager.load(db, self.call), after["turn"] + 2, [])
            memory_manager.save(db, self.call, newer)
        self.say("Friday instead")
        self.assertEqual(self.memory(), newer)

    def test_a_slow_memory_loses_no_events(self):
        slow = lambda *args: time.sleep(0.6) or []
        with patch.object(orchestrator, "LIMIT", 0.5), patch.object(extract, "proposals", slow), \
                self.assertLogs(level="WARNING") as logs:
            key, _ = self.say("eye clinic tomorrow morning earliest")
        self.assertIn("offer.made", self.kinds(key))
        self.assertIn("offer", self.checks(key))
        self.assertIn("Shadow memory not recorded (TimeoutError)", " ".join(logs.output))

    def test_a_very_long_turn_is_not_read(self):
        self.offer()
        with patch.object(extract, "proposals") as read:
            self.say("hello " * 200)
        read.assert_not_called()
        offer = memory_manager.active_task(self.memory())[1]["offer"]
        self.assertEqual(offer and offer["revision"], self.state()["offer"] and 2)  # only a new reading may be live

    def test_a_memory_failure_loses_neither_the_turn_nor_its_events(self):
        with patch.object(extract, "proposals", side_effect=RuntimeError("Asha Verma")), self.assertLogs(level="WARNING") as logs:
            key, reply = self.say("eye clinic tomorrow morning earliest")
        self.assertIn("yes confirm to book", reply)
        self.assertIn("offer.made", self.kinds(key))
        self.assertIn("Shadow memory not recorded (RuntimeError)", " ".join(logs.output))
        self.assertNotIn("Asha", " ".join(logs.output))
        self.assertEqual(self.rows("call_memory"), 0)


if __name__ == "__main__":
    unittest.main()
