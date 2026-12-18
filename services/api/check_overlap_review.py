"""Replay six synthetic denial checks from check_separation.py against a disposable API."""
import json
import os
import sys
import unittest
from uuid import uuid4

from test_escalation import ReceptionApiCase


class OverlapReplay(ReceptionApiCase):
    def test_upgrades(self):
        rows = [json.loads(line) for line in sys.stdin if line.strip()]
        self.assertEqual(sorted((r["index"], r["condition"]) for r in rows), [
            (10,"overlap"), (10,"rain_phone"), (11,"overlap"), (11,"rain_phone"),
            (11,"warning0"), (11,"warning7")])
        for row in rows:
            with self.subTest(index=row["index"], condition=row["condition"]):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id,language) VALUES (%s,'hi-IN')", (self.call,))
                key = uuid4()
                self.turn(row["cloud"],key)
                self.assertEqual(self.packet()["urgency"], "Needs review")
                url = f"/internal/calls/{self.call}/overlap-check"
                result = self.client.post(url, headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                                          json={"turn_id":str(key), "tracks":row["tracks"]})
                result.raise_for_status()
                warning = row["condition"].startswith("warning")
                self.assertEqual(result.json(), {"upgraded":warning})
                self.assertEqual(self.packet()["urgency"], "Urgent" if warning else "Needs review")
                self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",
                                                 (self.call,)).fetchone(), (0,))
        self.intent.assert_not_called()


if __name__ == "__main__":
    if os.getenv("RECEPTION_LOGIN") != "trial1" or os.getenv("HOSPITAL_API_URL"):
        raise SystemExit("Use a disposable standalone API only")
    unittest.main()
