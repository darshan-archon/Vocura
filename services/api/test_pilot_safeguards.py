"""Safeguards for running with real staff: sign-in lockout, the model's time budget, and the health check."""
import os
from unittest.mock import patch

import httpx

import model_gate
from main import booking_intent
from test_escalation import ReceptionApiCase


class SignInLockoutTests(ReceptionApiCase):
    def staff(self, password, login=None):
        return self.client.get("/api/staff/session", auth=(login or os.environ["RECEPTION_LOGIN"], password),
                               headers={"X-Vocura-Client": "console"})

    def test_five_wrong_passwords_lock_the_account_even_for_the_right_one(self):
        for _ in range(5):
            self.assertEqual(self.staff("not-the-password").status_code, 401)
        locked = self.staff(os.environ["RECEPTION_PASSWORD"])
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(locked.headers["Retry-After"], "900")
        # The other account is not affected.
        other = self.staff(os.environ["SUPERVISOR_PASSWORD"], os.environ["SUPERVISOR_LOGIN"])
        self.assertEqual(other.status_code, 200)
        # After the window the right password works again and clears the count.
        self.db.execute("UPDATE sign_in_failures SET at = at - interval '16 minutes'")
        self.assertEqual(self.staff(os.environ["RECEPTION_PASSWORD"]).status_code, 200)

    def test_a_right_password_clears_earlier_mistakes(self):
        for _ in range(4):
            self.staff("not-the-password")
        self.assertEqual(self.staff(os.environ["RECEPTION_PASSWORD"]).status_code, 200)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sign_in_failures").fetchone()[0], 0)

    def test_unknown_names_are_counted_the_same_way(self):
        for _ in range(5):
            self.assertEqual(self.staff("x", "no.such.person").status_code, 401)
        self.assertEqual(self.staff("x", "no.such.person").status_code, 429)

    def test_health_check_reports_the_database(self):
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True})


class ModelBudgetTests(ReceptionApiCase):
    def test_a_busy_model_sends_screening_to_staff_instead_of_waiting(self):
        self.intent.side_effect = booking_intent  # the real classifier, with every place at the model taken
        taken = [model_gate.PLACES.acquire(blocking=False) for _ in range(10)]
        try:
            with patch.object(model_gate, "WAIT", 0.05), patch.dict(os.environ, OLLAMA_URL="http://127.0.0.1:9"):
                with self.assertRaises(model_gate.Busy):
                    model_gate.chat({"model": "m", "messages": []})
                reply = self.turn("my mother has been feeling odd since yesterday")
        finally:
            for ok in taken:
                if ok:
                    model_gate.PLACES.release()
        self.assertTrue(self.db.execute("SELECT count(*) FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0])
        self.assertTrue(reply)

    def test_requests_ask_the_model_to_stay_loaded_and_use_the_budget(self):
        with patch.object(model_gate.httpx, "post", return_value=httpx.Response(200, json={})) as post, \
                patch.dict(os.environ, OLLAMA_URL="http://model"):
            model_gate.chat({"model": "m", "messages": []})
        self.assertEqual(post.call_args.kwargs["json"]["keep_alive"], model_gate.KEEP_ALIVE)
        self.assertEqual(post.call_args.kwargs["timeout"], model_gate.TIMEOUT)


class RetentionTests(ReceptionApiCase):
    def test_old_transcripts_lose_their_words_and_keep_what_happened(self):
        import audit
        import retention
        self.turn("Where is the parking?")
        audit.record(self.db, self.call, "booking.succeeded", ref="R-1")
        self.db.execute("""INSERT INTO handoffs(call_id, reason, summary, resolution)
            VALUES (%s, 'Caller asked for a person', 'Caller said her name is Asha', 'Called back')""", (self.call,))
        self.db.execute("UPDATE calls SET welcome='Welcome back, Asha', intake_alias='Asha' WHERE id=%s", (self.call,))
        recent = self.db.execute("SELECT count(*) FROM turns WHERE call_id=%s AND said IS NOT NULL", (self.call,)).fetchone()[0]
        self.assertEqual(retention.sweep(self.db, 30), 0)  # a call from today is kept whole
        self.db.execute("UPDATE calls SET opened_at = now() - interval '31 days' WHERE id=%s", (self.call,))
        self.assertEqual(retention.sweep(self.db, 30), 1)
        self.assertEqual(retention.sweep(self.db, 30), 0)  # nothing left to clear
        said, reply = self.db.execute("SELECT max(said), max(reply) FROM turns WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual((said, reply, recent), (None, "", 1))
        handoff = self.db.execute("SELECT reason, summary, resolution FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(handoff, ("Caller asked for a person", retention.REMOVED, retention.REMOVED))
        self.assertEqual(self.db.execute("SELECT welcome, intake_alias FROM calls WHERE id=%s", (self.call,)).fetchone(),
                         (None, ""))
        kinds = {k for k, in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s", (self.call,))}
        self.assertIn("booking.succeeded", kinds)  # what happened is kept
