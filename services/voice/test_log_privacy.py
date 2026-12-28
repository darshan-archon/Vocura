"""What a caller said must not reach the voice log, even when the speech library itself writes the line."""
import logging
import unittest

import worker  # noqa: F401  (importing it sets the filter)


class LogPrivacyTests(unittest.TestCase):
    def test_the_speech_librarys_own_warnings_lose_the_callers_words(self):
        with self.assertLogs("livekit.agents", "WARNING") as seen:
            logging.getLogger("livekit.agents").warning("skipping reply to user input", extra={"lk.pii.user_input": "my chest hurts", "job_id": "AJ_1"})
        self.assertNotIn("my chest hurts", str(vars(seen.records[0])))
        self.assertEqual(seen.records[0].job_id, "AJ_1")


if __name__ == "__main__":
    unittest.main()
