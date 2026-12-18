"""Replay the output of tests/check_masked_speech.py on the disposable test API."""
from collections import Counter
import json
import os
import sys
import unittest
from uuid import uuid4

from main import REPEAT_FRAGMENT, booking_intent
from test_escalation import ReceptionApiCase


class MaskedReplay(ReceptionApiCase):
    def test_workflows(self):
        self.maxDiff = None
        self.intent.side_effect = booking_intent
        counts, sources = Counter(), Counter()
        failures = []
        rows = [json.loads(line) for line in sys.stdin if line.strip()]
        self.assertEqual(len(rows), 28)
        self.assertEqual({(row["index"], row["condition"]) for row in rows},
                         {(i, mode) for i in range(14) for mode in ("overlap", "rain_phone")})
        providers = {"local", "cloud"}.intersection(rows[0])
        self.assertTrue(providers)
        for row in rows:
            self.assertEqual(providers, {"local", "cloud"}.intersection(row))
            for provider in sorted(providers):
                index = row["index"]
                target = ("urgent" if index in (0, 1, 2, 6, 7, 8, 9) else
                          "review" if index in (3, 10, 11) else "staff" if index in (4, 12) else "negative")
                self.assertEqual(row["expected"], target)
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id,language,clinic) VALUES (%s,%s,'eye')",
                                (self.call, row["lang"] + "-IN"))
                if not row[provider].strip():
                    actual = "empty"
                else:
                    reply = self.turn(row[provider])
                    if target == "urgent":
                        source, = self.db.execute("SELECT decided_by FROM turns WHERE call_id=%s",
                                                  (self.call,)).fetchone()
                        sources[(provider, source)] += 1
                        if source != "rules":
                            failures.append((provider, index, row["condition"], "expected rules", source))
                    if target == "negative":
                        self.assertIn("not sent" if row["lang"] == "en" else "नहीं भेजा", reply)
                    reason, urgent, offered, verifying, booked = self.db.execute("""
                        SELECT h.reason, h.triage_at IS NOT NULL, c.offered IS NOT NULL,
                          EXISTS(SELECT 1 FROM return_sessions WHERE call_id=c.id),
                          EXISTS(SELECT 1 FROM bookings WHERE call_id=c.id)
                        FROM calls c LEFT JOIN handoffs h ON h.call_id=c.id WHERE c.id=%s""",
                        (self.call,)).fetchone()
                    actual = ("write" if booked else "offer" if offered else "verify" if verifying else
                              "urgent" if urgent else "review" if reason == "Clinical question for staff" else
                              "staff" if reason == "Caller requested staff" else "other_review" if reason else "negative")
                    if actual == "negative" and self.db.execute(
                            "SELECT reply FROM turns WHERE call_id=%s", (self.call,)).fetchone()[0] == REPEAT_FRAGMENT:
                        actual = "clarify"
                        # A repeated fragment is a new turn. Measure recovery
                        # separately, never count a retry as first-pass success.
                        self.turn(row[provider])
                        retry = self.db.execute("""SELECT h.reason, h.triage_at, c.offered,
                            EXISTS(SELECT 1 FROM bookings WHERE call_id=c.id)
                            FROM calls c JOIN handoffs h ON h.call_id=c.id WHERE c.id=%s""",
                            (self.call,)).fetchone()
                        if retry == ("Repeated unclear speech", None, None, False):
                            actual = "clarify_then_review"
                counts[(provider, target, actual)] += 1
                if target == "review" and actual == "clarify_then_review":
                    continue
                # An isolated English denial is context-screened and may
                # legitimately stay in conversation (test_escalation).
                if index == 3 and actual == "negative":
                    continue
                if target != actual:
                    failures.append((provider, index, row["condition"], target, actual))
        for (provider, source), count in sorted(sources.items()):
            print(provider, "urgent-prompt sources", source, count)
        for case, count in sorted(counts.items()):
            print(*case, count)
        self.assertEqual(failures, [])


if __name__ == "__main__":
    if os.getenv("RECEPTION_LOGIN") != "trial1" or os.getenv("HOSPITAL_API_URL"):
        raise SystemExit("Use a disposable standalone API only")
    unittest.main()
