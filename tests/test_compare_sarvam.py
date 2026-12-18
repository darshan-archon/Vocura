"""No credentials or network. Run with python -m unittest discover -s tests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compare_sarvam as bench


class CompareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.clips = [({"id": "hi-1", "reference": "test word", "split": "test"}, bytes(32000))]

    @patch("compare_sarvam.time.sleep")
    @patch("compare_sarvam.transcribe", return_value="test")
    def test_one_charge_and_no_saved_transcript_or_key(self, send, sleep):
        result = bench.evaluate(self.clips, "fake-key", self.cache)
        self.assertEqual(result["hi_test"]["wer"], 0.5)
        self.assertEqual(result, bench.evaluate(self.clips, None, self.cache))
        self.assertEqual(result, bench.evaluate(self.clips, "fake-key", self.cache))
        send.assert_called_once()
        saved = (self.cache / "hi-1.json").read_text()
        self.assertNotIn("test", saved)
        self.assertNotIn("fake-key", saved)

    @patch("compare_sarvam.time.sleep")
    @patch("compare_sarvam.transcribe", return_value="test")
    def test_auto_scores_cannot_be_mixed_with_fixed_language(self, send, sleep):
        bench.evaluate(self.clips, "fake", self.cache, auto=True)
        self.assertEqual(send.call_args.kwargs["language_code"], "unknown")
        with self.assertRaises(RuntimeError):
            bench.evaluate(self.clips, "fake", self.cache)
        send.assert_called_once()

    @patch("compare_sarvam.transcribe", side_effect=TimeoutError("private"))
    def test_uncertain_attempt_never_resubmitted(self, send):
        for _ in range(2):
            with self.assertRaises(RuntimeError) as failure:
                bench.evaluate(self.clips, "fake-key", self.cache)
            self.assertNotIn("private", str(failure.exception))
        send.assert_called_once()

    @patch("compare_sarvam.transcribe")
    def test_offline_mode_never_submits(self, send):
        with self.assertRaises(RuntimeError):
            bench.evaluate(self.clips, None, self.cache)
        send.assert_not_called()
