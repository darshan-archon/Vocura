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

    def test_only_fixed_indic_rooms_can_release_whisper(self):
        models = {"hi": object(), "en": object()}, {"en": object(), "hi": object()}
        userdata = {"local_models": models, "classifier": True}
        decoder, voices = worker.take_models(userdata, "hi-IN")
        self.assertEqual(userdata, {"classifier": True})
        self.assertEqual(decoder, {"hi": models[0]["hi"]})
        self.assertIs(voices, models[1])
        self.assertIs(worker.take_models({"local_models": models}, "en-IN"), models)
        whisper = object(), voices
        self.assertIs(worker.take_models({"local_models": whisper}, "hi-IN"), whisper)
        self.assertIsNone(worker.take_models({}, "hi-IN"))

    def test_playback_expands_only_spoken_dial_instructions_and_doctor_titles(self):
        from local_speech import for_playback
        self.assertEqual(for_playback("Call 112. Dial 112 now."), "Call one one two. Dial one one two now.")
        self.assertEqual(for_playback("112 पर कॉल करें।"), "एक एक दो पर कॉल करें।")
        self.assertEqual(for_playback("Dr Shah, Room 112."), "Doctor Shah, Room 112.")
        self.assertEqual(for_playback("Call 1123. 1112 डायल"), "Call 1123. 1112 डायल")

    def test_piper_starts_playout_before_later_sentences(self):
        from types import SimpleNamespace
        from local_speech import LocalUtterance
        emitter = mock.Mock()

        def chunks(text):
            yield SimpleNamespace(audio_int16_bytes=b"first")
            emitter.push.assert_called_once_with(b"first")
            yield SimpleNamespace(audio_int16_bytes=b"second")

        voice = SimpleNamespace(synthesize=chunks, config=SimpleNamespace(sample_rate=22050))
        utterance = SimpleNamespace(voice=voice, input_text="First. Second.")
        asyncio.run(LocalUtterance._run(utterance, emitter))
        emitter.initialize.assert_called_once()
        self.assertEqual(emitter.push.call_args_list, [mock.call(b"first"), mock.call(b"second")])

    def test_prewarm_is_registered_and_loads_nothing_for_sarvam(self):
        class Proc:
            userdata = {}
        self.assertIs(worker.server.setup_fnc, worker.prewarm)
        with mock.patch.dict(os.environ, {"STT_PROVIDER": "sarvam", "SARVAM_API_KEY": "dummy", "VOCURA_AUDIO_CHECKS": "0"}):
            worker.prewarm(Proc)
        self.assertEqual(Proc.userdata, {})


if __name__ == "__main__":
    unittest.main()
