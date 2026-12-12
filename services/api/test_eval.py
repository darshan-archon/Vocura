import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import check_eval


class EvalSelection(unittest.TestCase):
    def invoke(self, *args):
        out = io.StringIO()
        with patch("sys.argv", ["check_eval.py", *args]), redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(check_eval.main(), 0)
        return json.loads(out.getvalue())

    def test_list_includes_live_and_restart_cases(self):
        rows = self.invoke("--list", "--case", "V-", "--case", "F")
        self.assertEqual({r["case"] for r in rows},
                         {"V-01", "V-02", "V-03"} | {f"F-0{i}" for i in range(8)})

    def test_live_selection_keeps_prerequisite(self):
        rows = self.invoke("--case", "V-01")["rows"]
        self.assertEqual([r["outcome"] for r in rows], ["NOT RUN"])
        self.assertIn("LiveKit", rows[0]["observation"])

    def test_rejects_unmatched_filter_even_with_valid_filter(self):
        with self.assertRaises(SystemExit) as exc:
            self.invoke("--case", "V-01", "--case", "invalid")
        self.assertEqual(exc.exception.code, 2)
