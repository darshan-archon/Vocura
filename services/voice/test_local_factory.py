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
            for mode in ("local","hybrid"):
                self.assertFalse(worker.streaming_controls(mode,tts_))
            self.assertFalse(worker.streaming_controls("sarvam",tts_))
            self.assertTrue(worker.streaming_controls("sarvam",mock.Mock(voices=voices,ears=object())))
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

    def test_private_window_is_opt_in_and_keeps_all_samples_and_search(self):
        from livekit import rtc
        from local_speech import LocalRecognizer, PRIVATE_FRAMES, private_frames
        model = mock.Mock()
        model.transcribe.return_value = ([], mock.Mock(language="en"))
        rec = LocalRecognizer("en-IN", {"en":model})
        rec.allow_short = lambda: False
        tone = b"\x01\x20" * 12000
        frame = rtc.AudioFrame(bytes(8000) + tone, 16000, 1, 16000)
        with mock.patch("local_speech.reuse_first_window", return_value=model) as window:
            rec.decode(frame)
            window.assert_not_called()
            rec.allow_private_window = lambda: True
            rec.decode(rtc.AudioFrame(bytes(32000),16000,1,16000))
            window.assert_not_called()
            rec.decode(frame)
            window.assert_called_once_with(model, short=True, frames=600)
            self.assertEqual(private_frames(48001), PRIVATE_FRAMES)
            self.assertGreaterEqual(private_frames(48000), 600)
            a, kw = model.transcribe.call_args
            self.assertEqual(len(a[0]), 16000)
            self.assertEqual(kw["beam_size"], 3)
            self.assertTrue(kw["word_timestamps"])
            model.detect_language.assert_not_called()

    def test_switch_preserves_existing_cloud_policy(self):
        from local_speech import LocalRecognizer
        cloud = mock.Mock(language_code="hi-IN", hindi_until=42)
        with mock.patch.dict("os.environ", VOCURA_HYBRID_AUTO_EN="0"):
            rec = LocalRecognizer("hi-IN", {}, cloud=cloud)
            rec.set_language("en-IN")
            self.assertIsNone(rec.cloud)
            rec.set_language("hi-IN")
            self.assertIs(rec.cloud, cloud)
            self.assertEqual(cloud.hindi_until, 0)
            offline = LocalRecognizer("en-IN", {})
            offline.set_language("hi-IN")
            self.assertIsNone(offline.cloud)

    def test_both_decoders_retained_for_language_switching(self):
        models = {"hi": object(), "en": object()}, {"en": object(), "hi": object()}
        userdata = {"local_models": models, "classifier": True}
        decoder, voices = worker.take_models(userdata, "hi-IN")
        self.assertEqual(userdata, {"classifier": True})
        self.assertIs(decoder, models[0])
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


class SpeechWindowTests(unittest.TestCase):
    def test_features_are_turn_and_padding_specific(self):
        from unittest.mock import Mock
        from local_speech import TurnFeatures
        import numpy as np
        x = np.ones(16000)
        extract = Mock(sampling_rate=16000)
        features = object()
        view = TurnFeatures(extract, x, features)
        self.assertEqual(view.sampling_rate, 16000)
        self.assertIs(view(x, chunk_length=None), features)
        extract.assert_not_called()
        self.assertIsNot(view(x.copy()), features)
        self.assertIsNot(view(x, chunk_length=10), features)
        self.assertEqual(extract.call_count, 2)

    def test_boundaries_are_lossless(self):
        import numpy as np
        from local_speech import speech_windows
        for n in (16000,112000,112001,176000,176001,377777,960000):
            x=np.arange(n,dtype=np.int16)
            windows=list(speech_windows(x))
            self.assertTrue(all(16000<=len(w)<=112000 for w in windows))
            np.testing.assert_array_equal(np.concatenate(windows),x)

    def test_eight_second_opening_keeps_the_negation_and_one_final_turn(self):
        from livekit import rtc
        from local_speech import LocalRecognizer
        frame=rtc.AudioFrame(bytes(8*32000),16000,1,8*16000)
        rec=LocalRecognizer("hi-IN",{"hi":object(),"mix":object()})
        decode=rec.decode
        with mock.patch.dict(os.environ,VOCURA_LONG_MIXED="1"), mock.patch.object(
                rec,"decode",side_effect=[mock.Mock(text="बुक करना",language="hi"),
                                         mock.Mock(text="नहीं है",language="hi")]) as part:
            self.assertEqual(decode(frame,detect_hindi=True).text,"बुक करना नहीं है")
            self.assertEqual(part.call_count,2)

    def test_quiet_gap(self):
        import numpy as np
        from local_speech import speech_windows
        x=np.ones(220000)
        x[90000:94400]=0
        self.assertIn(len(next(speech_windows(x))),range(90000,94400))

    def test_default_long_public_opening_preserves_the_whole_utterance(self):
        import local_speech
        from livekit import rtc
        frame=rtc.AudioFrame(bytes(12*32000),16000,1,12*16000)
        rec=local_speech.LocalRecognizer("hi-IN",{"hi":object(),"mix":object()})
        decode=rec.decode
        for phrases in (("मुझे सांस","नहीं आ रही"),("appointment","नहीं चाहिए")):
            responses=[local_speech.stt.SpeechData(language="hi",text=p) for p in phrases]
            with mock.patch.dict(os.environ), mock.patch.object(rec,"decode",side_effect=responses), mock.patch.object(
                    local_speech,"speech_windows",side_effect=lambda samples:(samples[:96000],samples[96000:])):
                os.environ.pop("VOCURA_LONG_MIXED",None)
                self.assertEqual(decode(frame,detect_hindi=True).text," ".join(phrases))

    def test_private_or_secondary_audio_never_uses_windows(self):
        import local_speech
        from livekit import rtc
        frame=rtc.AudioFrame(bytes(12*32000),16000,1,12*16000)
        class FakeHindi:
            def transcribe(self,audio):
                return "नमस्ते"
        with mock.patch.dict(os.environ,VOCURA_LONG_MIXED="1"), mock.patch.object(
                local_speech,"IndicHindi",FakeHindi), mock.patch.object(
                local_speech,"speech_windows",side_effect=AssertionError("unexpected split")):
            rec=local_speech.LocalRecognizer("hi-IN",{"hi":FakeHindi(),"mix":None})
            rec.collecting_digits=lambda:True
            rec.decode(frame,detect_hindi=True)
            rec.collecting_digits=lambda:False
            rec.allow_mixed=lambda:False
            rec.decode(frame,detect_hindi=True)
            rec.decode(frame,detect_hindi=True,secondary=True)


if __name__ == "__main__":
    unittest.main()
