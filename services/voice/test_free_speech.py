"""Exercise the hybrid speech path without provider credentials or network."""
import asyncio
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from free_speech import FreeSpeech
from providers import check_startup, provider_capabilities, ProviderError
from sarvam_rest import Rejected, transcribe

PCM = bytes(32000)


class HybridTests(unittest.IsolatedAsyncioTestCase):
    async def test_cloud_language_hint_is_per_result(self):
        from sarvam_rest import Transcript
        recognizer=FreeSpeech(self.env,language_code="unknown")
        with patch("free_speech.transcribe",side_effect=[Transcript("  spoken words here  ","te"),"normal words here"]):
            first=await recognizer.recognize(PCM)
            self.assertEqual(first,"spoken words here")
            self.assertEqual(first.language_hint,"te")
            self.assertIsNone(getattr(await recognizer.recognize(PCM),"language_hint",None))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {"VOCURA_FREE_STT_DB": str(Path(tmp.name) / "budget.sqlite"),
                    "VOCURA_FREE_STT_SECONDS": "6", "VOCURA_FREE_STT_KEY": "first",
                    "VOCURA_FREE_STT_KEY_2": "second"}

    async def test_only_short_blank_utterances_request_a_repair_without_rewriting_text(self):
        from livekit import rtc
        from livekit.agents import stt
        from local_speech import LocalRecognizer
        from unittest.mock import Mock

        rec = LocalRecognizer("hi-IN", {})
        repair = Mock()
        rec.on_blank = lambda: repair
        for duration, words in ((1, ""), (1, "नमस्ते"), (.4, ""), (5, "")):
            n = int(duration * 16000)
            rec.decode = Mock(return_value=stt.SpeechData(language="hi", text=words))
            result = await rec.recognize(buffer=rtc.AudioFrame(bytes(2*n), 16000, 1, n))
            self.assertEqual(result.alternatives[0].text, words)
        repair.assert_called_once_with()

    @patch("free_speech.transcribe")
    async def test_recent_hindi_only_hints_the_next_long_automatic_turn(self, send):
        send.side_effect = ["मुझे doctor चाहिए", "English again", "ठीक है", "yes", "ठीक है", "hello"]
        cloud = FreeSpeech(self.env | {"VOCURA_FREE_STT_SECONDS":"80"}, language_code="unknown")
        for size in [1,9,9,1,9]:
            await cloud.recognize(PCM*size)
        cloud.hindi_until = 0
        await cloud.recognize(PCM*9)
        self.assertEqual([c.kwargs["language_code"] for c in send.call_args_list],
                         ["unknown","hi-IN","unknown","unknown","unknown","unknown"])
        self.assertLessEqual(send.call_args_list[0].kwargs["timeout"],2)
        self.assertGreater(send.call_args_list[1].kwargs["timeout"],2)
        self.assertEqual(cloud.language_code,"unknown")

    @patch("free_speech.transcribe",return_value="मेरी booking बताएं")
    async def test_private_gap_clears_hint_without_an_upload(self, send):
        cloud = FreeSpeech(self.env | {"VOCURA_FREE_STT_SECONDS":"30"}, language_code="unknown")
        await cloud.recognize(PCM)
        cloud.allowed = lambda: False
        self.assertIsNone(await cloud.recognize(PCM*9))
        cloud.allowed = lambda: True
        await cloud.recognize(PCM*9)
        self.assertEqual(send.call_count,2)
        self.assertEqual(send.call_args.kwargs["language_code"],"unknown")

    async def test_privacy_checked_for_every_attempt(self):
        from unittest.mock import AsyncMock
        cloud = FreeSpeech(self.env)
        cloud.authorize = AsyncMock(side_effect=[True, False])
        with patch("free_speech.transcribe", side_effect=Rejected(402)) as send:
            self.assertIsNone(await cloud.recognize(PCM))
            self.assertEqual(send.call_count, 1)
            self.assertEqual(cloud.authorize.await_count, 2)

    def test_only_identical_features_are_reused_per_utterance(self):
        from unittest.mock import Mock
        import numpy as np
        from local_speech import reuse_first_window
        model = Mock()
        x = np.zeros((2,4))
        decoder = reuse_first_window(model)
        decoder.encode(x)
        decoder.encode(x.copy())
        self.assertEqual(model.encode.call_count,1)
        x[0,0] = 1
        decoder.encode(x)
        reuse_first_window(model).encode(x)
        self.assertEqual(model.encode.call_count,3)

    def test_no_shortcut_on_continuous_audio_silence_or_long_input(self):
        from local_speech import clear_short_turn
        import numpy as np
        silence = np.zeros(16000,dtype=np.float32)
        burst = np.tile(np.array([.2,-.2],dtype=np.float32),8000)
        self.assertTrue(clear_short_turn(np.concatenate((silence,burst))))
        self.assertFalse(clear_short_turn(silence))
        self.assertFalse(clear_short_turn(burst))
        self.assertFalse(clear_short_turn(np.concatenate((burst*.1,burst))))
        self.assertFalse(clear_short_turn(np.tile(np.concatenate((silence,burst)),5)))

    def test_short_window_is_private_to_one_decode_and_can_fall_back(self):
        import numpy as np
        from local_speech import reuse_first_window, SHORT_FRAMES
        from unittest.mock import Mock
        features = np.zeros((80,3000), dtype=np.float32)
        model = Mock()
        handle = reuse_first_window(model,short=True)
        result = handle.encode(features)
        self.assertEqual(model.encode.call_args.args[0].shape, (80,SHORT_FRAMES))
        self.assertIs(handle.encode(features.copy()),result)
        self.assertEqual(model.encode.call_count,1)
        handle.encode(features+1)
        self.assertEqual(model.encode.call_args.args[0].shape, (80,3000))
        reuse_first_window(model).encode(features)
        self.assertIs(model.encode.call_args.args[0],features)
        model.encode.side_effect = [ValueError("fixed length"),"full"]
        handle = reuse_first_window(model,short=True)
        self.assertEqual(handle.encode(features),"full")
        self.assertIs(model.encode.call_args.args[0],features)

    @patch("free_speech.transcribe", return_value="test")
    async def test_long_hindi_expansion_is_opt_in_and_cloud_only(self, send):
        from overlap_audio import expand
        raw = (b"\x00\x07" * 16000 + b"\x00\x30" * 16000) * 4
        processed = expand(raw)
        self.assertEqual(len(processed), len(raw))
        self.assertNotEqual(raw, processed)
        for flag, language, pcm, wanted in (("1", "hi-IN", raw, processed), ("0", "hi-IN", raw, raw),
                                            ("1", "unknown", raw, raw), ("1", "hi-IN", PCM, PCM)):
            cloud = FreeSpeech(self.env | {"VOCURA_HI_EXPANSION": flag, "VOCURA_FREE_STT_SECONDS": "50"},
                               language_code=language)
            self.assertEqual(await cloud.recognize(pcm), "test")
            self.assertEqual(send.call_args.args[1], wanted)
        self.assertEqual(send.call_count, 4)

    def test_requires_local_models(self):
        env = {"STT_PROVIDER": "hybrid", "LOCAL_HINDI_MODEL": "indic"}
        with self.assertRaises(ProviderError):
            check_startup(env, exists=lambda p: "indic-hi" not in str(p))
        self.assertEqual(check_startup(env, exists=lambda p: True), "hybrid")
        self.assertFalse(provider_capabilities("hybrid")["interim_results"])

    @patch("sarvam_rest.http.client.HTTPSConnection")
    async def test_unresolved_key_spends_nothing(self, connect):
        for value in ("${SARVAM_API_KEY}", "$KEY", "%KEY%", "'key'", "bad\nheader", " "):
            with self.assertRaisesRegex(ValueError, "credential"):
                transcribe(value, PCM)
            cloud = FreeSpeech(self.env | {"VOCURA_FREE_STT_KEY":value})
            self.assertIsNone(await cloud.recognize(PCM))
        connect.assert_not_called()
        self.assertFalse(Path(self.env["VOCURA_FREE_STT_DB"]).exists())

    @patch("free_speech.transcribe", side_effect=[Rejected(403), "recovered"])
    async def test_forbidden_stays_local_across_calls_without_switching_keys(self, send):
        import time
        now = time.time()
        with patch("free_speech.time.time", return_value=now), self.assertLogs(level="WARNING") as logs:
            self.assertIsNone(await FreeSpeech(self.env).recognize(PCM))
            self.assertIsNone(await FreeSpeech(self.env).recognize(PCM))
        self.assertIn("HTTP 403", str(logs.output))
        self.assertNotIn("first", str(logs.output))
        send.assert_called_once()
        with patch("free_speech.time.time", return_value=now+301):
            self.assertEqual(await FreeSpeech(self.env).recognize(PCM), "recovered")
        self.assertEqual([c.args[0] for c in send.call_args_list], ["first", "first"])

    @patch("free_speech.transcribe")
    async def test_fail_closed(self, send):
        for change in ({"VOCURA_FREE_STT_SECONDS": v} for v in ("0", "-1", "invalid")):
            self.assertIsNone(await FreeSpeech(self.env | change).recognize(PCM))
        self.assertIsNone(await FreeSpeech({"SARVAM_API_KEY": "other"}).recognize(PCM))
        for pcm in (b"", PCM * 30):
            self.assertIsNone(await FreeSpeech(self.env).recognize(pcm))
        with self.assertLogs(level="WARNING"):
            self.assertIsNone(await FreeSpeech(self.env | {"VOCURA_FREE_STT_DB": self.env["VOCURA_FREE_STT_DB"] + "/bad"}).recognize(PCM))
        send.assert_not_called()

    @patch("free_speech.transcribe", return_value="appointment")
    async def test_cap_is_shared_and_rounds_up(self, send):
        env = self.env | {"VOCURA_FREE_STT_SECONDS": "3"}
        async def attempt():
            return await FreeSpeech(env).recognize(PCM + b"00")
        pair = await asyncio.gather(attempt(), attempt())
        self.assertCountEqual(pair, ["appointment", None])
        self.assertIsNone(await attempt())
        self.assertEqual(send.call_count, 1)

    @patch("free_speech.transcribe", side_effect=[Rejected(402), "hello", "again"])
    async def test_only_confirmed_exhaustion_switches_key(self, send):
        cloud = FreeSpeech(self.env)
        self.assertEqual(await cloud.recognize(PCM), "hello")
        self.assertEqual(await cloud.recognize(PCM), "again")
        self.assertEqual([c.args[0] for c in send.call_args_list], ["first", "second", "second"])

    @patch("free_speech.transcribe", side_effect=Rejected(402))
    async def test_both_exhausted(self, send):
        cloud = FreeSpeech(self.env)
        for _ in range(2):
            self.assertIsNone(await cloud.recognize(PCM))
        self.assertEqual(send.call_count, 2)

    @patch("free_speech.transcribe")
    async def test_no_retry_on_failure(self, send):
        for failure in (TimeoutError(), Rejected(429), Rejected(500), Rejected(401), ValueError("secret")):
            send.side_effect = failure
            # Give each injected fault its own account so cooldowns cannot mask the next case.
            cloud = FreeSpeech(self.env | {"VOCURA_FREE_STT_KEY":str(id(failure))})
            with self.assertLogs(level="WARNING") as log:
                self.assertIsNone(await cloud.recognize(PCM))
            self.assertNotIn("secret", str(log.output))
            self.assertIsNone(await cloud.recognize(PCM))
            send.assert_called_once()
            send.reset_mock()

    @patch("free_speech.transcribe", side_effect=[Rejected(402), "backup", "again"])
    async def test_new_call_skips_recently_exhausted_key_without_spending_budget(self, send):
        env = self.env | {"VOCURA_FREE_STT_SECONDS":"3"}
        self.assertEqual(await FreeSpeech(env).recognize(PCM), "backup")
        self.assertEqual(await FreeSpeech(env).recognize(PCM), "again")
        self.assertEqual([c.args[0] for c in send.call_args_list], ["first", "second", "second"])

    @patch("free_speech.transcribe", side_effect=[TimeoutError(), "recovered"])
    async def test_timeout_shared_across_calls_then_recovers(self, send):
        with patch("free_speech.time.time", return_value=100):
            with self.assertLogs(level="WARNING"):
                self.assertIsNone(await FreeSpeech(self.env).recognize(PCM))
            self.assertIsNone(await FreeSpeech(self.env).recognize(PCM))
            self.assertEqual(send.call_count, 1)
        with patch("free_speech.time.time", return_value=131):
            self.assertEqual(await FreeSpeech(self.env).recognize(PCM), "recovered")
        self.assertEqual([c.args[0] for c in send.call_args_list], ["first","first"])

    @patch("free_speech.transcribe", side_effect=[Rejected(429), "restored"])
    async def test_other_workers_pause_after_rate_limit_then_recover(self, send):
        with patch("free_speech.time.time", return_value=100):
            with self.assertLogs(level="WARNING"):
                self.assertIsNone(await FreeSpeech(self.env).recognize(PCM))
            self.assertIsNone(await FreeSpeech(self.env).recognize(PCM))
            self.assertEqual(send.call_count, 1)
        with patch("free_speech.time.time", return_value=131):
            self.assertEqual(await FreeSpeech(self.env).recognize(PCM), "restored")
        self.assertEqual([c.args[0] for c in send.call_args_list], ["first", "first"])

    @patch("free_speech.transcribe")
    async def test_private_turn_and_nonpersistent_counter_never_upload(self, send):
        self.assertIsNone(await FreeSpeech(self.env | {"VOCURA_FREE_STT_DB":":memory:"}).recognize(PCM))
        self.assertIsNone(await FreeSpeech(self.env).recognize(b"x"))
        cloud = FreeSpeech(self.env)
        cloud.allowed = lambda: False
        self.assertIsNone(await cloud.recognize(PCM))
        # The staff member joined while the SQLite reservation was in flight.
        allowed = iter([True, False])
        cloud.allowed = lambda: next(allowed)
        self.assertIsNone(await cloud.recognize(PCM))
        send.assert_not_called()

    @patch("free_speech.transcribe", side_effect=["...", "yes\0confirm", "a"*3001, "मुझे help चाहिए"])
    async def test_auto_mixed_english_interface_uses_one_transcript_or_local(self, send):
        from livekit import rtc
        from livekit.agents import stt
        import worker
        models = object(), {"en": object(), "hi": object()}
        with patch.dict(os.environ, self.env | {"VOCURA_HYBRID_AUTO_EN":"1"}):
            en, _ = await worker.speech_providers("hybrid", "en-IN", models)
            hi, _ = await worker.speech_providers("hybrid", "hi-IN", models)
            offline, _ = await worker.speech_providers("local", "en-IN", models)
        self.assertIsNone(offline.cloud)
        self.assertEqual(hi.cloud.language_code, "hi-IN")
        frame = rtc.AudioFrame(PCM, 16000, 1, 16000)
        with patch.object(en, "decode", return_value=stt.SpeechData(language="en", text="local")) as decode:
            for expected in ["local"]*3 + ["मुझे help चाहिए"]:
                event = await en.recognize(buffer=frame)
                self.assertEqual([a.text for a in event.alternatives], [expected])
            self.assertEqual(decode.call_count, 3)
            self.assertEqual(bytes(decode.call_args.args[0].data), PCM)
        self.assertEqual(send.call_args.kwargs["language_code"], "unknown")

    def test_hindi_language_probe_only_shortens_padding(self):
        from local_speech import language_window
        self.assertEqual(language_window(24000, 3000), 600)
        self.assertEqual(language_window(64001, 3000), 700)
        self.assertEqual(language_window(16 * 16000, 3000), 1800)
        self.assertEqual(language_window(31 * 16000, 3000), 3000)
        for seconds in range(2, 28):
            self.assertGreaterEqual(language_window(seconds * 16000, 3000), 100 * (seconds + 2))

    def test_local_time_readback_requires_agreement_and_whole_phrases(self):
        from local_speech import local_time_readback
        from unittest.mock import Mock, patch

        turn = "ई विल गो ओवर ट मारो आफ्टरनून"
        with patch("local_speech.reuse_first_window") as window:
            decode = window.return_value.transcribe
            for phrase in ("हाँ", turn+" नहीं", "नौ आठ "+turn, turn+" सांस नहीं आ रही", "कल"):
                self.assertIsNone(local_time_readback(phrase, bytes(32000), None))
            decode.assert_not_called()
            for candidate in ("Yes", "Tomorrow morning", "Tomorrow afternoon I cannot breathe", "Not tomorrow afternoon"):
                decode.return_value = ([Mock(no_speech_prob=.02, text=candidate)],None)
                self.assertIsNone(local_time_readback(turn, bytes(32000), None))
            decode.return_value = ([Mock(no_speech_prob=.02, text="I'll go over tomorrow afternoon.")], None)
            for phrase in (turn, "ल गो ओवर ट मारो आफ्टरनून", "ई विल गो ओवर टमारो आफ्टरनून"):
                self.assertEqual(local_time_readback(phrase, bytes(32000), None), "I'll go over tomorrow afternoon.")
            decode.side_effect = RuntimeError()
            self.assertIsNone(local_time_readback(turn,bytes(32000),None))

    def test_mixed_evidence_keeps_the_selected_decoder(self):
        from local_speech import english_lead
        for guess, confidence, scores in [
                ("en",.79, [("en",.79), ("hi",.01), ("ur",.01)]),
                ("hi",.91, [("hi",.91)]), ("en",.84, []), ("en",.84, [("en",.84)]),
                ("en",.82, [("en",.82), ("hi",.10), ("ur",.05)])]:
            self.assertFalse(english_lead(guess,confidence,scores))

    async def test_public_probe_is_reversible_and_declines_weak_evidence(self):
        from livekit import rtc
        from local_speech import LocalRecognizer, IndicHindi
        from unittest.mock import Mock
        import numpy as np

        hi, en = Mock(spec=IndicHindi), Mock()
        hi.transcribe.return_value = "हिंदी"
        en.feature_extractor.return_value = np.zeros((80,101), dtype=np.float32)
        en.transcribe.return_value = ([], Mock(language="en"))
        en.detect_language.side_effect = [
            ("ur", .65, [("hi", .33), ("en", .01)]),
            ("ur", .65, [("hi", .2), ("en", .1)]),
            # Compare the shorter probe with the ordinary window. Only
            # the latter can authorize a change on short turns.
            ("en", .99, []), ("en", .85, []),
            ("en", .86, []), ("en", .98, []), ValueError(),
            ("en", .84, [("en",.84), ("hi",.03), ("ur",.04)]),
            ("en", .85, [("en",.85), ("hi",.05), ("ur",.03)]),
            ("en", .84, [("en",.84), ("hi",.03), ("ur",.04)]),
            ("en", .85, [("en",.85), ("hi",.05), ("ur",.03)])]
        rec = LocalRecognizer("en-IN", {"hi":hi,"en":en})
        frame = rtc.AudioFrame(bytes(64000),16000,1,32000)
        rec.public_turn = lambda: True

        async def language():
            return (await rec.recognize(buffer=frame)).alternatives[0].language
        self.assertEqual(await language(),"hi")
        self.assertEqual(await language(),"en")
        rec.set_language("hi-IN")
        self.assertEqual(await language(),"hi")
        self.assertEqual(await language(),"en")
        self.assertEqual(await language(),"hi")
        self.assertEqual(await language(),"hi")
        frame = rtc.AudioFrame(bytes(128000),16000,1,64000)
        self.assertEqual(await language(),"en")
        rec.public_turn = lambda: False
        self.assertEqual(await language(),"hi")
        self.assertEqual(en.detect_language.call_count,11)

    async def test_auto_fallback_routes_hindi_only_on_explicit_detection(self):
        from livekit import rtc
        from local_speech import LocalRecognizer, IndicHindi
        from unittest.mock import Mock
        hi = Mock(spec=IndicHindi)
        hi.transcribe.return_value = "मुझे मदद चाहिए"
        import numpy as np
        en = Mock()
        en.feature_extractor.return_value = np.zeros((80,101),dtype=np.float32)
        en.transcribe.return_value = ([], Mock(language="en"))
        en.detect_language.side_effect = [("hi", .91, []), ("en", .92, []), ValueError()]
        cloud = FreeSpeech({})
        rec = LocalRecognizer("en-IN", {"hi":hi, "en":en}, cloud=cloud)
        frame = rtc.AudioFrame(PCM, 16000, 1, 16000)
        result = await rec.recognize(buffer=frame)
        self.assertEqual([a.text for a in result.alternatives], ["मुझे मदद चाहिए"])
        en.transcribe.assert_not_called()
        for _ in range(2):
            await rec.recognize(buffer=frame)
        cloud.allowed = lambda: False
        await rec.recognize(buffer=frame)
        self.assertEqual(en.detect_language.call_count, 3)
        self.assertEqual(en.detect_language.call_args.kwargs["features"].shape,(80,100))
        self.assertEqual(en.transcribe.call_count, 3)
        hi.transcribe.assert_called_once()

    @patch("free_speech.TURN_TIMEOUT", 0.02)
    async def test_deadline_and_cancellation(self):
        cloud = FreeSpeech(self.env)
        async def blocked(*args, **kwargs):
            await asyncio.Event().wait()
        with patch("free_speech.asyncio.to_thread", blocked):
            with self.assertLogs(level="WARNING"):
                self.assertIsNone(await cloud.recognize(PCM))
            self.assertFalse(cloud.keys)
            pending = asyncio.create_task(FreeSpeech(self.env).recognize(PCM))
            await asyncio.sleep(0)
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending

    @patch("sarvam_rest.http.client.HTTPSConnection")
    def test_wav_and_mixed_script_settings(self, https):
        conn = https.return_value
        reply = conn.getresponse.return_value
        reply.status = 200
        reply.read.return_value = b'{"transcript":"ok"}'
        self.assertEqual(transcribe("dummy", PCM), "ok")
        self.assertEqual(https.call_args.args, ("api.sarvam.ai",))
        verb, path, body, headers = conn.request.call_args.args
        self.assertEqual((verb, path), ("POST", "/speech-to-text"))
        for value in (b"codemix", b"saaras:v4", b"hi-IN"):
            self.assertIn(value, body)
        with wave.open(io.BytesIO(body[body.index(b"RIFF"):])) as wav:
            self.assertEqual(wav.getparams()[:4], (1, 2, 16000, 16000))
        self.assertEqual(headers["api-subscription-key"], "dummy")
        reply.status = 302
        with self.assertRaises(Rejected):
            transcribe("dummy", PCM)
        self.assertEqual(conn.close.call_count, 2)

    @patch("free_speech.TURN_TIMEOUT", 30)  # the real limits can pass on a busy machine
    @patch("free_speech.SHORT_TIMEOUT", 30)
    @patch("free_speech.transcribe", side_effect=["appointment", " ", Rejected(402), Rejected(402)])
    async def test_worker_falls_back_on_same_frame(self, send):
        from livekit import rtc
        from livekit.agents import stt
        import worker
        from local_speech import LocalSpeech
        models = object(), {"en": object(), "hi": object()}
        with patch.dict(os.environ, self.env | {"VOCURA_HYBRID_AUTO_EN":"0"}):
            hi, voice = await worker.speech_providers("hybrid", "hi-IN", models)
            en, _ = await worker.speech_providers("hybrid", "en-IN", models)
            local, _ = await worker.speech_providers("local", "hi-IN", models)
        self.assertIsInstance(voice, LocalSpeech)
        self.assertIsNone(en.cloud)
        self.assertIsNone(local.cloud)
        frame = rtc.AudioFrame(PCM, 16000, 1, 16000)
        with patch.object(hi, "decode", return_value=stt.SpeechData(language="hi", text="offline")) as decode:
            for expected in ("appointment", "offline", "offline", "offline"):
                event = await hi.recognize(buffer=frame)
                self.assertEqual(event.type, stt.SpeechEventType.FINAL_TRANSCRIPT)
                self.assertEqual([x.text for x in event.alternatives], [expected])
            self.assertEqual(decode.call_count, 3)
            self.assertEqual(bytes(decode.call_args.args[0].data), PCM)
            self.assertEqual(send.call_count, 4)
