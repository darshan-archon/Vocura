import json
import threading
import time
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

import audit
from test_escalation import ReceptionApiCase


def kinds(db, call):
    return db.execute("SELECT kind,data FROM call_events WHERE call_id=%s ORDER BY seq", (call,)).fetchall()


class AuditTests(ReceptionApiCase):
    def test_unknown_kind_and_secret_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            audit.record(self.db, self.call, "made.up")
        for key in ("verification_code", "access_token", "client_secret", "Password", "return_code"):
            with self.assertRaises(ValueError):
                audit.record(self.db, self.call, "handoff.requested", **{key: "1234"})
        self.assertEqual(kinds(self.db, self.call), [])

    def test_seq_follows_commit_order_under_concurrent_transactions(self):
        first_in, release, second_seq = threading.Event(), threading.Event(), []

        def holder():
            with psycopg.connect() as db:  # an already-open transaction, like a turn, keeps the lock
                db.execute("SELECT 1")
                audit.record(db, self.call, "turn.received", who="first")
                first_in.set()
                release.wait(10)

        def contender():
            with psycopg.connect() as db:
                second_seq.append(audit.record(db, self.call, "turn.received", who="second"))

        a = threading.Thread(target=holder)
        a.start()
        self.assertTrue(first_in.wait(10))
        b = threading.Thread(target=contender)
        b.start()
        for _ in range(100):  # wait until the second writer is parked on the advisory lock
            if self.db.execute("SELECT 1 FROM pg_locks WHERE locktype='advisory' AND NOT granted").fetchone():
                break
            time.sleep(0.05)
        else:
            self.fail("second writer never waited on the audit lock")
        self.assertEqual(kinds(self.db, self.call), [])  # nothing committed yet
        release.set()
        a.join(10)
        b.join(10)
        self.assertEqual([data["who"] for _, data in kinds(self.db, self.call)], ["first", "second"])
        first = self.db.execute("SELECT seq FROM call_events WHERE data->>'who'='first' AND call_id=%s", (self.call,)).fetchone()[0]
        self.assertLess(first, second_seq[0])

    def test_urgent_turn_records_requested_then_alerted_for_that_call_only(self):
        other = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
        self.turn("I am terrified and I need help")
        events = kinds(self.db, self.call)
        requested, alerted = events[0][1], events[1][1]
        self.assertEqual([k for k, _ in events[:2]], ["handoff.requested", "handoff.alerted"])
        self.assertEqual(requested, {"reason": "Urgency or distress"})
        self.assertEqual(set(alerted), {"nurse", "fallback"})
        self.assertEqual(alerted["fallback"], alerted["nurse"] is None)
        # With no nurse on duty the same turn also records why the supervisor fallback opened.
        self.assertEqual(events[2:], [("handoff.fallback", {"reason": "no_coverage"})] if alerted["fallback"] else [])
        self.assertEqual(kinds(self.db, other), [])

    def test_guide_answer_and_abstain_are_recorded(self):
        passage = self.db.execute("SELECT passage FROM knowledge_sections WHERE heading='What to bring'").fetchone()[0]
        reply = httpx.Response(200, json={"message": {"content": json.dumps({"answer": passage})}},
                               request=httpx.Request("POST", "http://model"))
        with patch("knowledge.httpx.post", return_value=reply):
            self.assertIn(passage, self.turn("What should I bring to the visit?"))
        (kind, data), = kinds(self.db, self.call)
        self.assertEqual((kind, data["doc_id"], data["version"], data["heading"]),
                         ("knowledge.answered", "DEMO-OPD-001", 1, "What to bring"))
        empty = httpx.Response(200, json={"message": {"content": json.dumps({"answer": ""})}},
                               request=httpx.Request("POST", "http://model"))
        with patch("knowledge.httpx.post", return_value=empty):
            self.assertIn("could not verify", self.turn("What should I bring to the visit?"))
        self.assertEqual([k for k, _ in kinds(self.db, self.call)], ["knowledge.answered", "knowledge.abstained"])
