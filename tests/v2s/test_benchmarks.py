import hashlib
import pathlib
import subprocess
import sys
import unittest

BENCH = pathlib.Path(__file__).resolve().parents[1] / "benchmarks"
sys.path.insert(0, str(BENCH))
import run


class ScenarioTests(unittest.TestCase):
    def test_sets_are_valid_and_cover_every_category(self):
        for name, size in (("dev", 30), ("locked", 40)):
            scenarios = run.load(name)
            self.assertEqual((run.problems(scenarios), len(scenarios)), ([], size))
            self.assertEqual({s["category"] for s in scenarios}, run.CATEGORIES)

    def test_no_sentence_that_decides_a_locked_case_is_in_the_development_set(self):
        said = lambda name: {s["say"].lower() for c in run.load(name) for s in c["steps"] if "say" in s}
        shared = said("dev") & said("locked")
        self.assertLessEqual({s for s in shared if "{" not in s}, {"yes", "yes confirm", "the first available time",
                                                                  "book an appointment with dr rao", "book an appointment with dr shah"})

    def test_locked_set_is_unchanged_and_refuses_to_run_by_accident(self):
        text = (BENCH / "locked.json").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(text).hexdigest(), (BENCH / "locked.sha256").read_text().strip())
        for extra in ([], ["--mode", "real"], ["--mode", "real", "--final", "--show"], ["--mode", "record", "--final"]):
            made = subprocess.run([sys.executable, "-B", str(BENCH / "run.py"), "--set", "locked", *extra], capture_output=True, text=True)
            self.assertIn("runs once", made.stderr)

    def test_a_broken_scenario_is_refused(self):
        good = {"id": "x", "category": "booking", "steps": [{"say": "hi", "expect": {"booked": 0}}]}
        self.assertEqual(run.problems([good]), [])
        for change in ({"category": "sales"}, {"steps": [{"say": "hi"}]}, {"extra": 1},
                       {"steps": [{"say": "hi", "expect": {"boked": 1}}]}, {"steps": [{"say": "hi", "expect": {"any": ["("]}}]}):
            self.assertTrue(run.problems([{**good, **change}]), change)
        self.assertTrue(run.problems([good, good]))


if __name__ == "__main__":
    unittest.main()
