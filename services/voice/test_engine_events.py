"""The voice worker must accept and refuse exactly the events the API does: both run contracts/v2/fixtures.json."""
import json
import unittest
from pathlib import Path

from engine import events


def read(name):
    """The voice container holds only services/voice, so a synced copy wins over the original."""
    here = Path(__file__).resolve()
    path = here.parent / "engine" / name
    if not path.is_file():
        path = here.parents[2] / "contracts" / "v2" / name
    return json.loads(path.read_text(encoding="utf-8"))


class EngineEventTests(unittest.TestCase):
    def test_the_worker_accepts_and_refuses_the_fixtures(self):
        fixtures = read("fixtures.json")
        for case in fixtures["valid"]:
            with self.subTest(case["name"]):
                self.assertEqual(events.validate(case["event"]), case["event"])
        for case in fixtures["invalid"]:
            with self.subTest(case["name"]):
                with self.assertRaises(events.Invalid) as refused:
                    events.validate(case["event"])
                self.assertEqual(str(refused.exception), case["field"])

    def test_every_playback_event_is_known_and_has_a_fixture(self):
        playback = {kind: rule["sources"] for kind, rule in events.CONTRACT["kinds"].items() if kind.startswith("playback.")}
        self.assertEqual(playback, {"playback." + what: ["voice"] for what in ("started", "completed", "interrupted", "unknown")})
        self.assertEqual({c["event"]["kind"] for c in read("fixtures.json")["valid"]}, set(events.CONTRACT["kinds"]))


if __name__ == "__main__":
    unittest.main()
