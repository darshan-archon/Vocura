"""Local-only selection boundaries. The real model is exercised separately."""
from unittest import TestCase
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np

from hinglish import MixedSpeech, public_reading
from local_speech import LocalRecognizer, IndicHindi


class MixedTests(TestCase):
    def setUp(self):
        self.hi = Mock(spec=IndicHindi)
        self.hi.transcribe.return_value = "कल डॉक्टर का अपॉइंटमेंट चाहिए"
        self.mix = Mock()
        self.mix.transcribe.return_value = "कल doctor का appointment चाहिए"
        self.models = {"en": Mock(), "hi": self.hi, "mix": self.mix}
        self.samples = np.zeros(64000, np.float32)

    def test_local_bilingual_on_public_opening_only(self):
        rec = LocalRecognizer("hi-IN", self.models)
        with patch.object(rec, "_samples", return_value=self.samples):
            self.assertEqual(rec.decode(None, detect_hindi=True).text, self.mix.transcribe.return_value)
            self.assertEqual(rec.decode(None).text, self.hi.transcribe.return_value)
            self.models["en"].detect_language.return_value = ("hi", .95, [])
            rec.allow_short = lambda: False
            self.assertEqual(rec.decode(None, detect_hindi=True, secondary=True).text, self.hi.transcribe.return_value)
            rec.allow_mixed = lambda: False
            self.assertEqual(rec.decode(None, detect_hindi=True).text, self.hi.transcribe.return_value)
        self.mix.transcribe.assert_called_once()

    def test_keep_prior_cues_and_short_turns(self):
        for text in ("मुझे सांस नहीं आ रही", "चेस्ट पेन है", "मुझे स्टाफ चाहिए", "कल बुक मत करना",
                     "मेरा मोबाइल नंबर है", "पुष्टि करना चाहता हूं", "अचानक सिर दर्द है", "जीभ सूज रही है"):
            self.hi.transcribe.return_value = text
            self.assertIsNone(public_reading(self.mix, self.samples, self.hi.transcribe.return_value))
        rec = LocalRecognizer("hi-IN", self.models)
        rec.allow_short = lambda: False
        self.models["en"].detect_language.return_value = ("hi", .95, [])
        self.hi.transcribe.return_value = "कल डॉक्टर का अपॉइंटमेंट चाहिए"
        for n in (32000, 31*16000):
            with patch.object(rec, "_samples", return_value=np.zeros(n)):
                rec.decode(None, detect_hindi=True)
        self.mix.transcribe.assert_not_called()

    def test_invalid_reading_or_failure_uses_standard_path(self):
        for text in ("", "booking", "I confirm the appointment", "my number 12345", "<unk> book appointment",
                     "I do not want to book"):
            self.mix.transcribe.return_value = text
            self.assertIsNone(public_reading(self.mix, self.samples, self.hi.transcribe.return_value))
        self.mix.transcribe.side_effect = RuntimeError("sample must not be logged")
        with self.assertLogs(level="WARNING") as log:
            self.assertIsNone(public_reading(self.mix, self.samples, self.hi.transcribe.return_value))
        self.assertNotIn("sample", str(log.output))

    def test_fallback_reuses_the_original_turn_only(self):
        rec = LocalRecognizer("hi-IN", self.models)
        rec.allow_short = lambda: False
        self.models["en"].detect_language.return_value = ("hi", .95, [])
        self.mix.transcribe.return_value = ""
        self.hi.transcribe.side_effect = ["पहली बात", "दूसरी बात"]
        with patch.object(rec, "_samples", return_value=self.samples):
            for expected in ("पहली बात", "दूसरी बात"):
                self.assertEqual(rec.decode(None, detect_hindi=True).text, expected)
        self.assertEqual(self.hi.transcribe.call_count, 2)

    def test_reject_corrupt_files_before_initialization(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tokens.txt").write_bytes(b"unexpected bytes")
            with self.assertRaisesRegex(ValueError, "checksum"):
                MixedSpeech(root)
