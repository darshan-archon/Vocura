import asyncio
import os
import unittest
from unittest import mock

try:
    import worker
except ImportError:  # needs the voice requirements (livekit, numpy); run in the voice venv
    worker = None


@unittest.skipIf(worker is None, "voice requirements not installed")
class PreloadedModelTests(unittest.TestCase):
    def test_local_providers_reuse_the_preloaded_models(self):
        decoder, voices = object(), {"en": object(), "hi": object()}
        first = asyncio.run(worker.speech_providers("local", "hi-IN", (decoder, voices)))
        second = asyncio.run(worker.speech_providers("local", "en-IN", (decoder, voices)))
        for stt_, tts_ in (first, second):
            self.assertIs(stt_.decoder, decoder)
            self.assertIs(tts_.voices, voices)
        self.assertEqual((first[0].language, first[1].language), ("hi", "hi"))
        self.assertEqual((second[0].language, second[1].language), ("en", "en"))
        self.assertFalse(first[0].capabilities.interim_results)

    def test_prewarm_is_registered_and_loads_nothing_for_sarvam(self):
        class Proc:
            userdata = {}
        self.assertIs(worker.server.setup_fnc, worker.prewarm)
        with mock.patch.dict(os.environ, {"STT_PROVIDER": "sarvam", "SARVAM_API_KEY": "dummy", "VOCURA_AUDIO_CHECKS": "0"}):
            worker.prewarm(Proc)
        self.assertEqual(Proc.userdata, {})


if __name__ == "__main__":
    unittest.main()
