import threading
import time
from unittest.mock import patch
from uuid import uuid4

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

    def test_feed_order_is_commit_order_and_writing_an_event_waits_for_nobody(self):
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
        b.join(5)
        self.assertFalse(b.is_alive(), "the second writer waited for the first one's transaction")
        self.assertEqual([data["who"] for _, data in kinds(self.db, self.call)], ["second"])
        release.set()
        a.join(10)
        rows = dict(self.db.execute("SELECT data->>'who', pos FROM call_events WHERE call_id=%s", (self.call,)).fetchall())
        self.assertLess(rows["second"], rows["first"])      # a reader that had already seen "second" still finds "first"

    def test_urgent_turn_records_requested_then_alerted_for_that_call_only(self):
        other = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
        self.turn("I am terrified and I need help")
        events = kinds(self.db, self.call)
        requested, alerted = events[0][1], events[1][1]
        self.assertEqual([k for k, _ in events[:2]], ["handoff.requested", "handoff.alerted"])
        self.assertEqual(requested, {"reason": "Urgency or distress"})
        self.assertEqual(alerted, {"desks": True})  # every desk rings at once
        self.assertEqual(events[2:], [])
        self.assertEqual(kinds(self.db, other), [])

    def test_guide_answer_and_abstain_are_recorded(self):
        from test_knowledge import Model
        passage = self.db.execute("SELECT passage FROM knowledge_sections WHERE heading='What to bring'").fetchone()[0]
        with patch("knowledge.httpx.post", side_effect=Model("What to bring")):
            self.assertIn(passage, self.turn("What should I bring to the visit?"))
        (kind, data), = kinds(self.db, self.call)
        self.assertEqual((kind, data["doc_id"], data["version"], data["heading"]),
                         ("knowledge.answered", "DEMO-OPD-001", 2, "What to bring"))
        with patch("knowledge.httpx.post", side_effect=Model("Unavailable section")):
            self.assertIn("could not verify", self.turn("What should I bring to the visit?"))
        self.assertEqual([k for k, _ in kinds(self.db, self.call)], ["knowledge.answered", "knowledge.abstained"])
