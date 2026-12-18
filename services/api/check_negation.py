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
        deadline = os.getenv("VOCURA_REPLAY_DEADLINE") == "1"
        late = 0
        mismatch = []
        rows = [json.loads(line) for line in sys.stdin if line.strip()]
        self.assertEqual(len(rows),68)
        self.assertEqual(len({(r["index"],r["codec"]) for r in rows}),68)
        for row in rows:
            for version in ("original","text"):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id, language) VALUES (%s,'hi-IN')",(self.call,))
                text = row[version]
                # Conservative estimate from offline wall time. Real scheduling
                # and call-state checks can still change the live outcome.
                if deadline and version == "text" and row["elapsed"] >= 2.5:
                    text = row["original"]
                    late += 1
                if text:
                    self.turn(text)
                result = self.db.execute("""SELECT triage_at IS NOT NULL FROM handoffs
                        WHERE call_id=%s""",(self.call,)).fetchone()
                level = "urgent" if result and result[0] else "review" if result else "other"
                counts[version,row["target"],level] += 1
                if version=="text" and level!=row["target"]:
                    mismatch.append((row["index"],row["codec"],row["target"],level))
                self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        if deadline:
            print("Replays at or beyond the 2.5 s retry limit", late, flush=True)
        print(dict(counts),mismatch,flush=True)
        self.assertFalse(mismatch)


if __name__ == "__main__":
    if os.getenv("RECEPTION_LOGIN")!="trial1" or os.getenv("HOSPITAL_API_URL"):
        raise SystemExit("Use a disposable standalone API only")
    unittest.main()
