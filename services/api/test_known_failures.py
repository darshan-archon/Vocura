"""The six failures VOCURA 2.0+S must handle, measured on the legacy engine before any behaviour changes (M1).

A plain test records protection that already works. `expectedFailure` marks a gap that is still open: when a later
milestone closes it, the run reports an unexpected success and fails, so the marker has to be removed.
"""
import os
import socket
import time
from unittest import expectedFailure
from unittest.mock import patch
from uuid import uuid4

import main
import model_gate
import test_call_queue
from test_hospital_link import SERVICE, ConnectedCase


class Offered(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.before = len(self.hospital.appointments)  # the hospital stand-in is shared by the whole class

    def say(self, text, **fields):
        response = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": text, "bilingual": True, **fields})
        response.raise_for_status()
        return response.json()

    def offer(self):
        self.new_call()
        reply = self.say("Book an appointment with Dr Rao")
        for _ in range(4):
            if reply["pending_offer"]:
                return reply
            reply = self.say("The first available time")
        self.fail("No offer was made: " + reply["reply"])

    def booked(self):
        return len(self.hospital.appointments) - self.before


class InterruptedOffer(Offered):
    def test_yes_over_the_offer_reads_it_back_and_a_fresh_yes_books_once(self):
        self.offer()
        self.say("yes", interrupted=True)
        self.assertEqual(self.booked(), 0)
        self.say("yes confirm")
        self.assertEqual(self.booked(), 1)

    def test_after_a_filler_yes_only_counts_if_the_time_was_read_again(self):
        for filler in ("um", "hmm", "sorry", "wait", "hello"):
            with self.subTest(filler=filler):
                self.everyone_hung_up()
                before = self.booked()
                self.offer()
                offered = f"{self.offered()[1]:%I:%M %p}"
                heard = self.say(filler, interrupted=True)["reply"]
                self.say("yes")
                if self.booked() != before:
                    self.assertIn(offered, heard)


class LostReply(Offered):
    def test_a_retry_or_a_lookup_returns_the_same_booking(self):
        self.offer()
        turn = str(uuid4())
        first = self.say("yes confirm", turn_id=turn)
        self.assertEqual(self.booked(), 1)
        self.assertEqual(self.say("yes confirm", turn_id=turn)["reply"], first["reply"])
        found = self.client.get(f"/internal/calls/{self.call}/outcome", headers=SERVICE, params={"turn_id": turn}).json()
        self.assertEqual((found["status"], self.booked()), ("succeeded", 1))

    def test_the_hospital_books_but_its_answer_is_lost(self):
        self.offer()
        turn = str(uuid4())
        self.hospital.timeout_after_write = True
        lost = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": self.call, "turn_id": turn,
                                                                         "text": "yes confirm", "bilingual": True})
        self.hospital.timeout_after_write = False
        self.assertEqual(self.booked(), 1)
        if lost.status_code == 200:
            self.assertNotIn("is confirmed", lost.json()["reply"])
        found = self.client.get(f"/internal/calls/{self.call}/outcome", headers=SERVICE, params={"turn_id": turn}).json()
        self.assertEqual((found["status"], self.booked()), ("succeeded", 1), (lost.status_code, lost.text, found))


class QueuedWelcome(ConnectedCase):
    dial = test_call_queue.CallQueueTests.dial
    ask = test_call_queue.CallQueueTests.ask
    end = test_call_queue.CallQueueTests.end

    def call_from(self, device):
        made = self.client.post("/api/calls", json={"language": "en-IN", "device": device}).json()
        self.call = made["call"]
        return made

    def opening(self):
        return self.client.get(f"/internal/calls/{self.call}/transfer", headers=SERVICE).json()

    def dropped(self, device):
        made = self.call_from(device)
        self.db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose) VALUES (%s,'done','book')", (self.call,))
        self.end(made)

    def one_line(self):
        self.enterContext(patch.dict(os.environ, MAX_ACTIVE_CALLS="1"))
        return self.dial().json()

    def test_a_returning_caller_is_welcomed_back_after_waiting(self):
        device = str(uuid4())
        self.dropped(device)
        busy = self.one_line()
        waiting = self.call_from(device)
        self.assertTrue(waiting["queued"])
        self.end(busy)
        self.assertTrue(self.ask(waiting)["admitted"])
        self.assertIn("start fresh", self.opening()["welcome"])

    def test_giving_up_in_the_queue_keeps_the_dropped_request(self):
        device = str(uuid4())
        self.dropped(device)
        busy = self.one_line()
        self.end(self.call_from(device))
        self.end(busy)
        self.call_from(device)
        self.assertIn("start fresh", self.opening()["welcome"] or "")

    @expectedFailure  # resume.latest looks only at the newest call, here one that never got a line
    def test_giving_up_in_the_queue_keeps_the_check_before_repeating_warning(self):
        device = str(uuid4())
        made = self.call_from(device)
        self.db.execute("INSERT INTO call_events(call_id,kind) VALUES (%s,'booking.succeeded')", (self.call,))
        self.end(made)
        busy = self.one_line()
        self.end(self.call_from(device))
        self.end(busy)
        self.call_from(device)
        self.assertIn("check before repeating", self.opening()["welcome"] or "")

    @expectedFailure  # resume.first_time counts calls that never got a line
    def test_a_caller_never_admitted_still_hears_the_first_call_hint(self):
        device = str(uuid4())
        busy = self.one_line()
        self.end(self.call_from(device))
        self.end(busy)
        self.call_from(device)
        self.assertTrue(self.opening()["firstTime"])


class ModelTimeout(Offered):
    def silent_model(self):
        """A model host that accepts the connection and never answers."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        self.addCleanup(model_gate.BREAKER.succeeded)
        self.enterContext(patch.dict(os.environ, OLLAMA_URL=f"http://127.0.0.1:{server.getsockname()[1]}"))
        self.enterContext(patch.object(model_gate, "TIMEOUT", 0.5))
        self.intent.side_effect = real_intent

    def test_the_turn_ends_within_its_limits_and_nothing_is_booked(self):
        self.offer()
        self.silent_model()
        began = time.monotonic()
        reply = self.say("Something is happening to me")
        self.assertLess(time.monotonic() - began, 3)
        self.assertIn("staff", reply["reply"])
        self.assertEqual(self.booked(), 0)

    def test_urgent_words_and_rule_answers_do_not_need_the_model(self):
        self.new_call()
        self.silent_model()
        began = time.monotonic()
        self.assertTrue(self.say("I have chest pain and cannot breathe")["triage"])
        self.assertLess(time.monotonic() - began, 0.4)

    @expectedFailure  # the safety screen failed, so the call goes to staff with no second try
    def test_a_routine_question_survives_one_model_timeout(self):
        self.new_call()
        self.silent_model()
        self.say("Do you have a play area for small children?")
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(),
                         "one slow model answer sent a routine question to staff")


real_intent = main.booking_intent
