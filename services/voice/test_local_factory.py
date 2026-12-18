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

    def test_local_hindi_prompt_and_english_decoder_are_separate(self):
        from livekit import rtc
        from local_speech import LocalRecognizer
        hi, en = mock.Mock(), mock.Mock()
        part = mock.Mock(no_speech_prob=.1, text="एक appointment", words=[mock.Mock(probability=.86)])
        noise = mock.Mock(no_speech_prob=.9, text="discard this")
        hi.transcribe.return_value = ([noise, part], mock.Mock(language="hi"))
        en.transcribe.return_value = ([], mock.Mock(language="en"))
        models = {"hi": hi, "en": en}
        frame = rtc.AudioFrame(bytes(32000),16000,1,16000)
        self.assertEqual(LocalRecognizer("hi-IN",models).decode(frame).text, "एक appointment")
        en.transcribe.assert_not_called()
        kwargs = hi.transcribe.call_args.kwargs
        self.assertEqual(kwargs["temperature"],0.0)
        self.assertEqual(kwargs["language"],"hi")
        for cue in ("confirm", "emergency", "help", "urgent", "दर्द", "सांस", "पुष्टि"):
            self.assertNotIn(cue, kwargs["initial_prompt"].lower())
        self.assertFalse(LocalRecognizer("en-IN",models).decode(frame).text)
        self.assertNotIn("initial_prompt", en.transcribe.call_args.kwargs)
        self.assertEqual(en.transcribe.call_args.kwargs["beam_size"],3)

    def test_indic_stream_has_no_carryover_and_no_whisper_second_guess(self):
        from livekit import rtc
        from local_speech import LocalRecognizer, IndicHindi
        decoder = IndicHindi.__new__(IndicHindi)
        decoder.model = mock.Mock()
        streams = [mock.Mock(), mock.Mock()]
        for stream, value in zip(streams, ("मेरे सीने में दर्द है", "")):
            stream.result.text = value
        decoder.model.create_stream.side_effect = streams
        english = mock.Mock()
        stt = LocalRecognizer("hi-IN", {"hi": decoder, "en": english})
        frame = rtc.AudioFrame(bytes(32000),16000,1,16000)
        self.assertEqual(stt.decode(frame).text, "मेरे सीने में दर्द है")
        self.assertEqual(stt.decode(frame).text, "")
        self.assertEqual(decoder.model.create_stream.call_count, 2)
        self.assertEqual(decoder.model.decode_stream.call_count, 2)
        english.transcribe.assert_not_called()

    def test_prewarm_is_registered_and_loads_nothing_for_sarvam(self):
        class Proc:
            userdata = {}
        self.assertIs(worker.server.setup_fnc, worker.prewarm)
        with mock.patch.dict(os.environ, {"STT_PROVIDER": "sarvam", "SARVAM_API_KEY": "dummy", "VOCURA_AUDIO_CHECKS": "0"}):
            worker.prewarm(Proc)
        self.assertEqual(Proc.userdata, {})


if __name__ == "__main__":
    unittest.main()
