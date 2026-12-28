import unittest
from pathlib import Path

from providers import MODEL_FILES, ProviderError, check_startup, model_directory, provider_capabilities

ROOT = Path("/models")
ALL = {ROOT} | {ROOT / name for name in MODEL_FILES}


class StartupValidationTests(unittest.TestCase):
    def test_no_global_facility_bias(self):
        from cloud_speech import hospital_words
        terms=hospital_words(["Rao","Rao","Shah"])
        self.assertEqual(terms,["schedule","reschedule","repeat","Rao","Shah"])
        self.assertNotIn("Parking",hospital_words())

    def check(self, env, present=ALL):
        return check_startup(env, exists=lambda path: path in present)

    def test_default_is_sarvam_and_needs_a_key(self):
        self.assertEqual(self.check({"SARVAM_API_KEY": "k"}), "sarvam")
        with self.assertRaises(ProviderError) as caught:
            self.check({})
        self.assertIn("SARVAM_API_KEY", str(caught.exception))
        self.assertIn("STT_PROVIDER=local", str(caught.exception))

    def test_indic_hindi_model_is_explicit_and_required_only_when_selected(self):
        from prepare_models import INDIC_SHA256
        from providers import INDIC_FILES
        self.assertEqual(set(INDIC_FILES), set(INDIC_SHA256))
        env = {"STT_PROVIDER":"local", "LOCAL_HINDI_MODEL":"indic"}
        with self.assertRaisesRegex(ProviderError, "with-indic"):
            self.check(env)
        self.assertEqual(self.check(env, ALL | {ROOT / "indic-hi" / name for name in INDIC_FILES}), "local")
        with self.assertRaisesRegex(ProviderError, "LOCAL_HINDI_MODEL"):
            self.check({**env, "LOCAL_HINDI_MODEL":"unknown"})
        self.assertEqual(self.check({"STT_PROVIDER":"sarvam", "SARVAM_API_KEY":"dummy",
                                     "LOCAL_HINDI_MODEL":"indic"}, set()), "sarvam")

    def test_blank_key_counts_as_missing(self):
        with self.assertRaises(ProviderError):
            self.check({"STT_PROVIDER": "sarvam", "SARVAM_API_KEY": "  "})

    def test_unknown_provider_names_the_choices(self):
        with self.assertRaises(ProviderError) as caught:
            self.check({"STT_PROVIDER": "whisper", "SARVAM_API_KEY": "k"})
        self.assertIn("sarvam or local", str(caught.exception))

    def test_local_needs_no_sarvam_key_when_models_are_present(self):
        self.assertEqual(self.check({"STT_PROVIDER": "local"}), "local")
        self.assertEqual(self.check({"STT_PROVIDER": " Local "}), "local")

    def test_local_with_missing_directory_names_the_fix(self):
        with self.assertRaises(ProviderError) as caught:
            self.check({"STT_PROVIDER": "local"}, present=set())
        message = str(caught.exception)
        self.assertIn("python prepare_models.py --output", message)
        self.assertIn(str(ROOT), message)

    def test_local_with_missing_files_lists_them(self):
        present = ALL - {ROOT / "whisper-small/model.bin", ROOT / "hi_IN-pratham-medium.onnx"}
        with self.assertRaises(ProviderError) as caught:
            self.check({"STT_PROVIDER": "local"}, present=present)
        message = str(caught.exception)
        self.assertIn("whisper-small/model.bin", message)
        self.assertIn("hi_IN-pratham-medium.onnx", message)
        self.assertNotIn("en_US-lessac-medium.onnx", message)
        self.assertIn("python prepare_models.py --output", message)

    def test_models_directory_comes_from_speech_models(self):
        self.assertEqual(model_directory({}), Path("/models"))
        self.assertEqual(model_directory({"SPEECH_MODELS": "/data/m"}), Path("/data/m"))
        with self.assertRaises(ProviderError) as caught:
            check_startup({"STT_PROVIDER": "local", "SPEECH_MODELS": "/data/m"}, exists=lambda path: False)
        self.assertIn("/data/m", str(caught.exception).replace("\\", "/"))


class CapabilityTests(unittest.TestCase):
    def test_only_the_local_recognizer_is_documented_final_only(self):
        self.assertFalse(provider_capabilities("local")["interim_results"])
        self.assertTrue(provider_capabilities("sarvam")["interim_results"])


if __name__ == "__main__":
    unittest.main()
