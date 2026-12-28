"""The model is asked outside the caller's transaction, in priority order, within one budget per turn, and not at all
while it keeps failing (model_gate.py, model_memory.NeedModel, main.run_turn)."""
import os
import threading
import time
from unittest.mock import patch

import httpx
import psycopg

import hospital_link
import model_gate
import model_memory
from test_escalation import ReceptionApiCase


def fresh_breaker():
    model_gate.BREAKER.succeeded()


class ModelOutsideTransactionTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        fresh_breaker()

    def test_the_call_row_is_free_while_the_model_thinks(self):
        seen = {}

        def model(text):
            # From another connection, the caller's row can be locked at once: the turn holds no lock or transaction.
            with psycopg.connect(autocommit=True) as other:
                other.execute("SET lock_timeout = '500ms'")    # a rehearsal (ahead.py) may hold it for a few milliseconds
                with other.transaction():
                    other.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE", (self.call,))
                seen["idle"] = other.execute("""SELECT count(*) FROM pg_stat_activity
                    WHERE datname=current_database() AND state LIKE 'idle in transaction%%'
                    AND query ILIKE '%%FROM calls WHERE id=%%FOR UPDATE%%'""").fetchone()[0]
            return "other"

        self.intent.side_effect = model
        reply = self.turn("my relative Asha has felt unwell since round Ravi")
        self.assertEqual(self.intent.call_count, 1)  # asked once, answer reused when the turn ran again
        self.assertEqual(seen["idle"], 0)
        self.assertTrue(reply)
        decided = self.db.execute("SELECT decided_by FROM turns WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertEqual(decided, "model")

    def test_a_model_failure_outside_still_sends_the_caller_to_staff(self):
        self.intent.side_effect = httpx.ConnectError("down")
        reply = self.turn("my aunt has been feeling a bit odd since the weekend")
        self.assertIn("staff", reply)
        reason = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertEqual(reason, "Safety screening unavailable")

    def test_deterministic_urgent_words_never_wait_for_the_model(self):
        self.intent.side_effect = AssertionError("the model must not be asked")
        reply = self.turn("I have severe chest pain and cannot breathe")
        self.assertIn("112", reply)

    def test_after_a_hospital_write_the_model_is_not_asked_at_all(self):
        """The turn may not run again, and the call may not stay locked while the model thinks."""
        fetched = {}
        ready = model_memory.ready.set(fetched)
        wrote = hospital_link.wrote.set(True)
        try:
            with self.assertRaises(model_gate.Busy):
                model_memory.ask(self.db, "intent", "a new sentence for memory", lambda: self.fail("asked while locked"))
        finally:
            hospital_link.wrote.reset(wrote)
            model_memory.ready.reset(ready)

    def test_without_a_hospital_write_the_turn_is_asked_to_step_out(self):
        ready = model_memory.ready.set({})
        wrote = hospital_link.wrote.set(False)
        try:
            with self.assertRaises(model_memory.NeedModel):
                model_memory.ask(self.db, "intent", "another new sentence", lambda: "other")
        finally:
            hospital_link.wrote.reset(wrote)
            model_memory.ready.reset(ready)


class PerCallLimitTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        fresh_breaker()

    def fill(self, count, decided="rules", minutes_ago=0):
        self.db.execute("""INSERT INTO turns(call_id, turn_id, reply, decided_by, at)
            SELECT %s, gen_random_uuid(), 'x', %s, now() - make_interval(mins => %s) FROM generate_series(1, %s)""",
                        (self.call, decided, minutes_ago, count))

    def test_too_many_turns_a_minute_are_answered_from_the_rules_only(self):
        self.fill(25)
        self.intent.side_effect = AssertionError("no model while the call is over its turn rate")
        self.assertIn("one request at a time", self.turn("my cousin wants to know about the canteen on sunday"))

    def test_the_turn_rate_never_holds_back_an_urgent_caller(self):
        self.fill(25)
        self.assertIn("112", self.turn("I have severe chest pain"))

    def test_after_the_model_budget_free_speech_goes_to_staff(self):
        self.fill(40, decided="model", minutes_ago=5)
        self.intent.side_effect = AssertionError("no model after the call's budget")
        self.turn("my relative Meena has felt unwell since round Arjun")
        reason = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertEqual(reason, "Safety screening unavailable")


class GateTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        fresh_breaker()
        self.addCleanup(fresh_breaker)

    def test_the_safety_screen_is_served_before_a_guide_lookup(self):
        places = model_gate.Places(1)
        self.assertTrue(places.acquire(blocking=False))
        order = []

        def wait(priority, name):
            if places.acquire(timeout=5, priority=priority):
                order.append(name)
                time.sleep(0.05)
                places.release()

        guide = threading.Thread(target=wait, args=(model_gate.GUIDE, "guide"))
        guide.start()
        time.sleep(0.05)  # the guide lookup asked first
        screen = threading.Thread(target=wait, args=(model_gate.SCREEN, "screen"))
        screen.start()
        time.sleep(0.05)
        places.release()
        guide.join(5)
        screen.join(5)
        self.assertEqual(order, ["screen", "guide"])

    def test_a_waiter_that_gives_up_lets_the_next_one_in(self):
        places = model_gate.Places(1)
        self.assertTrue(places.acquire(blocking=False))
        self.assertFalse(places.acquire(timeout=0.05))
        self.assertEqual(places.queued(), 0)
        places.release()
        self.assertTrue(places.acquire(timeout=0.05, priority=model_gate.GUIDE))

    def test_repeated_failures_open_the_breaker_and_a_trial_closes_it(self):
        with patch.object(model_gate, "BREAKER_SECONDS", 0.2), patch.dict(os.environ, OLLAMA_URL="http://model"), \
                patch.object(model_gate.httpx, "post", side_effect=httpx.ConnectError("refused")) as post:
            for _ in range(model_gate.BREAKER_FAILURES):
                with self.assertRaises(httpx.ConnectError):
                    model_gate.chat({"model": "m", "messages": []})
            calls = post.call_count
            with self.assertRaises(model_gate.Unavailable):
                model_gate.chat({"model": "m", "messages": []})
            self.assertEqual(post.call_count, calls)  # failed at once, the model host was not asked
            self.assertEqual(model_gate.BREAKER.state(), "open")
            time.sleep(0.25)
            post.side_effect = None
            post.return_value = httpx.Response(200, json={})
            model_gate.chat({"model": "m", "messages": []})  # the trial request answers
            self.assertEqual(model_gate.BREAKER.state(), "closed")

    def test_a_failed_trial_opens_the_breaker_again(self):
        with patch.object(model_gate, "BREAKER_SECONDS", 0.1), patch.dict(os.environ, OLLAMA_URL="http://model"), \
                patch.object(model_gate.httpx, "post", side_effect=httpx.ReadTimeout("slow")):
            for _ in range(model_gate.BREAKER_FAILURES):
                with self.assertRaises(httpx.ReadTimeout):
                    model_gate.chat({"model": "m", "messages": []})
            time.sleep(0.15)
            with self.assertRaises(httpx.ReadTimeout):
                model_gate.chat({"model": "m", "messages": []})
            self.assertEqual(model_gate.BREAKER.state(), "open")

    def test_a_timeout_cut_short_by_the_turn_budget_does_not_count_against_the_model(self):
        with patch.dict(os.environ, OLLAMA_URL="http://model"), \
                patch.object(model_gate.httpx, "post", side_effect=httpx.ReadTimeout("budget")):
            for _ in range(model_gate.BREAKER_FAILURES + 1):
                with model_gate.turn_budget(1.0), self.assertRaises(httpx.ReadTimeout):
                    model_gate.chat({"model": "m", "messages": []})
        self.assertEqual(model_gate.BREAKER.state(), "closed")

    def test_one_turn_shares_one_budget(self):
        with patch.dict(os.environ, OLLAMA_URL="http://model"), \
                patch.object(model_gate.httpx, "post", return_value=httpx.Response(200, json={})) as post:
            with model_gate.turn_budget(2.0):
                model_gate.chat({"model": "m", "messages": []})
                self.assertLessEqual(post.call_args.kwargs["timeout"], 2.0)
            with model_gate.turn_budget(0.1):
                with self.assertRaises(model_gate.Busy):
                    model_gate.chat({"model": "m", "messages": []})

    def test_a_busy_model_screen_waits_no_longer_than_the_turn_budget(self):
        taken = [model_gate.PLACES.acquire(blocking=False) for _ in range(10)]
        try:
            began = time.monotonic()
            with model_gate.turn_budget(0.5), self.assertRaises(model_gate.Busy):
                model_gate.chat({"model": "m", "messages": []})
            self.assertLess(time.monotonic() - began, 1.0)
        finally:
            for ok in taken:
                if ok:
                    model_gate.PLACES.release()

    def test_metrics_report_waits_and_the_breaker(self):
        snap = model_gate.snapshot()
        for key in ("requests", "answered", "busy", "failed", "fast_failed", "breaker", "wait_p95_s", "queued"):
            self.assertIn(key, snap)
