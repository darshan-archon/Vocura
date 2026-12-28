"""The model's long instructions are read again after Ollama restarts (main.keep_warm)."""
import os
import unittest
from unittest.mock import Mock, patch

import httpx

import main
import model_gate


class KeepWarm(unittest.TestCase):
    def run_checks(self, loaded):
        with patch.dict(os.environ, VOCURA_WARM="1"), patch("main.warm_model") as warm, patch("main.time.sleep"), \
                patch("model_gate.loaded", side_effect=loaded):
            main.keep_warm(rounds=len(loaded))
        return warm.call_count

    def test_warmed_at_start_and_again_only_when_the_model_is_gone(self):
        self.assertEqual(self.run_checks([True, True, True]), 1)
        self.assertEqual(self.run_checks([True, False, True]), 2)

    def test_what_counts_as_loaded(self):
        with patch.dict(os.environ, OLLAMA_URL="http://ollama", VOCURA_MODEL="qwen2.5:3b"), patch("model_gate.httpx.Client") as client:
            get = client.return_value.__enter__.return_value.get
            get.return_value = Mock(json=lambda: {"models": [{"name": "qwen2.5:3b"}]})
            self.assertTrue(model_gate.loaded())
            get.return_value = Mock(json=lambda: {"models": []})
            self.assertFalse(model_gate.loaded())
            get.side_effect = httpx.ConnectError("stopped")     # nothing to warm until it is back
            self.assertTrue(model_gate.loaded())


if __name__ == "__main__":
    unittest.main()
