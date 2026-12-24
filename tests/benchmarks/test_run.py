"""The parts of the benchmark that need no lab: python -m unittest discover -s tests/benchmarks"""
import json
import pathlib
import tempfile
import unittest

import run
import sheet


class SettingsTests(unittest.TestCase):
    def test_the_options_decide_the_engine_and_not_the_container(self):
        self.assertEqual(run.settings("legacy"), {"ENGINE": "legacy", "NATURAL": False})
        self.assertEqual(run.settings("event"), {"ENGINE": "event", "NATURAL": False})
        self.assertEqual(run.settings("event", True), {"ENGINE": "event", "NATURAL": True})
        self.assertEqual((run.settings("shadow")["ENGINE"], run.settings("shadow")["NATURAL"]), ("shadow", False))

    def test_only_legacy_has_the_files_without_a_name(self):
        names = [run.candidate(*of) for of in (("legacy", False), ("event", False), ("event", True))]
        self.assertEqual(names, ["", "-event", "-natural"])
        with self.assertRaises(ValueError):
            run.candidate("legacy", True)

    def test_a_conversation_is_worse_if_it_fails_at_another_step(self):
        known = {"D1": ["3 any"]}
        self.assertEqual(run.worse({"D1": ["3 any"], "D2": []}, known), [])
        self.assertEqual(run.worse({"D1": ["4 any"]}, known), ["D1"])
        self.assertEqual(run.worse({"D2": ["1 staff"]}, known), ["D2"])


class SheetTests(unittest.TestCase):
    def folder(self, *answers):
        where = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        for candidate, how in zip(sheet.CANDIDATES, answers):
            (where / f"transcript-dev-{candidate}.json").write_text(
                json.dumps({"answers": how, "conversations": {"D1": [["Hello", "Hi."]]}}), encoding="utf-8")
        return where

    def test_real_answers_make_a_sheet(self):
        where = self.folder("real", "real", "real")
        sheet.write(where, "dev")
        self.assertEqual(sorted(json.loads((where / "key-dev.json").read_text())["D1"].values()), sorted(sheet.CANDIDATES))

    def test_replayed_answers_are_not_mixed_with_real_ones(self):
        where = self.folder("real", "replay", "real")
        with self.assertRaises(SystemExit):
            sheet.write(where, "dev")
        self.assertFalse((where / "sheet-dev.csv").exists())


if __name__ == "__main__":
    unittest.main()
