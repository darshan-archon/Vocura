"""Synthetic concurrent turns against the HTTP entry point and disposable PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
import os
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

import model_gate
import model_memory
from test_escalation import ReceptionApiCase


class ConcurrentScreenTests(ReceptionApiCase):
    phrase = "my relative Meena has felt unwell since round Arjun"

    def send(self, call):
        response = self.client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                    json={"call_id": str(call), "turn_id": str(uuid4()), "text": self.phrase})
        response.raise_for_status()
        return response.json()["reply"]

    def pair(self, outcome):
        self.other = other = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
        flight = model_memory._Flight()
        joining = threading.Event()
        wait = flight.done.wait

        def follow(timeout):
            joining.set()
            return wait(timeout)

        def classify(text):
            self.assertTrue(joining.wait(5), "Second call could not join the active screen")
            if isinstance(outcome, Exception):
                raise outcome
            return next(outcome) if hasattr(outcome, "__next__") else outcome

        self.intent.side_effect = classify
        with patch.object(model_memory, "_Flight", return_value=flight), patch.object(flight.done, "wait", follow):
            with ThreadPoolExecutor(2) as pool:
                answers = list(pool.map(self.send, [self.call, other]))
        self.assertEqual(self.intent.call_count, 2 if outcome == "staff" or hasattr(outcome, "__next__") else 1)
        self.intent.side_effect = None
        self.assertFalse(model_memory._flights)
        calls = ([self.call, other],)
        self.assertEqual(self.db.execute("SELECT count(DISTINCT call_id) FROM turns WHERE call_id=ANY(%s)",
                                         calls).fetchone()[0], 2)
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=ANY(%s)", calls).fetchone())
        return answers, self.db.execute("SELECT reason FROM handoffs WHERE call_id=ANY(%s)", calls).fetchall()

    def test_one_inference_is_one_vote_and_the_next_turn_is_independent(self):
        _, handoffs = self.pair("other")
        self.assertFalse(handoffs)
        query = "SELECT agreed FROM model_memory WHERE purpose='intent'"
        self.assertEqual(self.db.execute(query).fetchall(), [(1,)])
        self.turn(self.phrase)
        self.assertEqual(self.db.execute(query).fetchall(), [(2,)])
        self.turn(self.phrase)
        self.assertEqual(self.intent.call_count, 2)

    def test_failure_still_creates_a_request_for_every_call(self):
        replies, handoffs = self.pair(httpx.ReadTimeout("unavailable"))
        self.assertTrue(all("staff" in reply for reply in replies))
        self.assertEqual(handoffs, [("Safety screening unavailable",)] * 2)
        self.assertFalse(self.db.execute("SELECT 1 FROM model_memory").fetchone())

    def test_staff_classification_is_applied_to_both_calls(self):
        _, handoffs = self.pair("staff")
        self.assertEqual(handoffs, [("Urgency or distress",)] * 2)

    def test_one_independent_warning_does_not_trigger_two_alerts(self):
        _, handoffs = self.pair(iter(["staff", "other"]))
        self.assertEqual(handoffs, [("Urgency or distress",)])
        self.assertEqual(model_memory.summary(self.db)["ready"], 0)

    def test_admin_intent_never_confirms_another_callers_booking(self):
        replies, handoffs = self.pair("book")
        self.assertTrue(all("confirm to book" in reply for reply in replies))
        self.assertFalse(handoffs)
        self.assertTrue(self.turn("yes confirm"))
        booked = self.db.execute("SELECT call_id FROM bookings WHERE call_id=ANY(%s)",
                                 ([self.call, self.other],)).fetchall()
        self.assertEqual(booked, [(self.call,)])

    def test_greetings_only_bypass_model_when_exact(self):
        for phrase in ("hello", "hi", "नमस्ते"):
            self.turn(phrase)
        self.intent.assert_not_called()
        self.assertIn("112", self.turn("hello I cannot breathe"))
        self.intent.assert_not_called()

    def test_same_normalized_words_are_insufficient_for_sharing(self):
        ready = model_memory.ready.set({})
        self.addCleanup(model_memory.ready.reset, ready)

        def need(text, purpose="intent"):
            with self.assertRaises(model_memory.NeedModel) as caught:
                model_memory.ask(self.db, purpose, text, lambda: "other")
            return caught.exception

        first = need(self.phrase)
        variant = need(self.phrase + "?")
        self.assertEqual(first.digest, variant.digest)
        self.assertNotEqual(first.flight_key, variant.flight_key)
        self.assertIsNone(need(self.phrase, "passage").flight_key)
        for answer in ("book", "other"):
            model_memory.learn(self.db, "intent", first.digest, answer)
        self.assertIsNone(need(self.phrase).flight_key)

    def test_fresh_warning_beats_a_racing_cached_other(self):
        digest = model_memory.key("intent", self.phrase)
        for _ in range(2):
            model_memory.learn(self.db, "intent", digest, "other")
        ready = model_memory.ready.set({("intent", digest): "staff"})
        self.addCleanup(model_memory.ready.reset, ready)
        self.assertEqual(model_memory.ask(self.db, "intent", self.phrase, None), "staff")
        self.assertEqual(model_memory.recall(self.db, "intent", digest), (None, True))

    def test_follower_has_its_own_deadline(self):
        key = ("test", b"key")
        def classify():
            with model_gate.turn_budget(0), self.assertRaises(model_gate.Busy):
                model_memory.screen(key, None)
            return "staff"
        self.assertEqual(model_memory.screen(key, classify), "staff")
        self.assertFalse(model_memory._flights)


class QueueTimeTests(unittest.TestCase):
    def test_rate_limit_never_counts_as_progress_and_repeated_refusal_opens_breaker(self):
        queue = model_gate.Places(1)
        breaker = model_gate.Breaker()
        with patch.object(model_gate, "PLACES", queue), patch.object(model_gate, "BREAKER", breaker), \
                patch.dict(os.environ, OLLAMA_URL="http://model"), \
                patch.object(model_gate.httpx, "post", return_value=httpx.Response(429)) as post:
            before = model_gate.snapshot()
            for _ in range(model_gate.BREAKER_FAILURES):
                self.assertEqual(model_gate.chat({}).status_code, 429)
            with self.assertRaises(model_gate.Unavailable):
                model_gate.chat({})
            self.assertEqual(post.call_count, model_gate.BREAKER_FAILURES)
            self.assertEqual(model_gate.snapshot()["answered"], before["answered"])
            self.assertEqual(queue.last_success, 0)
            self.assertEqual(queue.used, 0)

    def test_success_can_extend_a_wait_only_up_to_the_budget(self):
        queue = model_gate.Places(1)
        queue.acquire()
        now = [100.0]
        waits = []

        def wake(timeout):
            waits.append(timeout)
            now[0] += min(3, timeout)
            queue.last_success = now[0]

        with patch.object(model_gate.time, "monotonic", side_effect=lambda: now[0]), \
                patch.object(queue.cond, "wait", wake):
            self.assertFalse(queue.acquire(timeout=8, idle_limit=4))
        self.assertEqual(waits, [4, 4, 2])
        self.assertEqual(queue.queued(), 0)

    def test_spurious_wake_does_not_extend_a_stalled_queue(self):
        queue = model_gate.Places(1)
        queue.acquire()
        now = [100.0]
        waits = []

        def wake(timeout):
            waits.append(timeout)
            now[0] += min(3, timeout)

        with patch.object(model_gate.time, "monotonic", side_effect=lambda: now[0]), \
                patch.object(queue.cond, "wait", wake):
            self.assertFalse(queue.acquire(timeout=8, idle_limit=4))
        self.assertEqual(waits, [4, 1])
        self.assertEqual(queue.queued(), 0)
