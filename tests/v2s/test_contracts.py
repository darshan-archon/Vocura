import contextlib
import io
import json
import pathlib
import sys
import unittest

V2 = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "v2"
sys.path.insert(0, str(V2))
import sync

KINDS = json.loads((V2 / "events.json").read_text(encoding="utf-8"))["kinds"]


class ContractTests(unittest.TestCase):
    def test_the_copies_in_both_services_match(self):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = sync.main(True)
        self.assertEqual(code, 0, said.getvalue())

    def test_the_readme_names_every_kind(self):
        text = (V2 / "README.md").read_text(encoding="utf-8")
        self.assertEqual([k for k in KINDS if k not in text and not (k.startswith("playback.") and "playback.*" in text)], [])

    def test_the_sequences_use_every_kind(self):
        sequences = json.loads((V2 / "sequences.json").read_text(encoding="utf-8"))["sequences"]
        used = {event["kind"] for s in sequences for event in s["events"] if "kind" in event}
        self.assertEqual(used, set(KINDS))


if __name__ == "__main__":
    unittest.main()
