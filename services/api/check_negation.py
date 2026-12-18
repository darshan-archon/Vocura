"""Replay check_negation.py results in the offline disposable API."""
import json
import os
import sys
import unittest
from collections import Counter
from uuid import uuid4

from test_escalation import ReceptionApiCase


class NegationReplay(ReceptionApiCase):
    def test_alerts(self):
        counts = Counter()
        mismatch = []
        rows = [json.loads(line) for line in sys.stdin if line.strip()]
        self.assertEqual(len(rows),68)
        self.assertEqual(len({(r["index"],r["codec"]) for r in rows}),68)
        for row in rows:
            for version in ("original","text"):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id, language) VALUES (%s,'hi-IN')",(self.call,))
                if row[version]:
                    self.turn(row[version])
                result = self.db.execute("""SELECT triage_at IS NOT NULL FROM handoffs
                        WHERE call_id=%s""",(self.call,)).fetchone()
                level = "urgent" if result and result[0] else "review" if result else "other"
                counts[version,row["target"],level] += 1
                if version=="text" and level!=row["target"]:
                    mismatch.append((row["index"],row["codec"],row["target"],level))
                self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        print(dict(counts),mismatch,flush=True)
        self.assertFalse(mismatch)


if __name__ == "__main__":
    if os.getenv("RECEPTION_LOGIN")!="trial1" or os.getenv("HOSPITAL_API_URL"):
        raise SystemExit("Use a disposable standalone API only")
    unittest.main()
