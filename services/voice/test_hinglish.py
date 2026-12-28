"""Local-only selection boundaries. The real model is exercised separately."""
from unittest import TestCase
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np

from hinglish import MixedSpeech, public_reading
from local_speech import LocalRecognizer, IndicHindi, _load_mixed


class MixedStartupTests(TestCase):
    def test_mixed_encoder_alignment_preserves_input_and_short_latency(self):
        for size,lead,tail in [(47999,0,7680),(48000,2560,25600)]:
            decoder=MixedSpeech.__new__(MixedSpeech)
            decoder.model=Mock()
            decoder.model.is_ready.return_value=False
            audio=np.ones(size,np.float32)
            decoder.transcribe(audio)
            stream=decoder.model.create_stream.return_value
            rate,samples=stream.accept_waveform.call_args.args
            self.assertEqual(rate,16000)
            np.testing.assert_array_equal(samples,np.pad(audio,(lead,tail)))
            stream.input_finished.assert_called_once()

    def test_low_contention_speech_threads(self):
        from hinglish import speech_threads
        for setting,expected in (("1",1),("2",2),("4",2),("",2)):
            with patch.dict("os.environ",VOCURA_DECODER_THREADS=setting):
                self.assertEqual(speech_threads(),expected)

    def test_decoder_selection_and_rollback(self):
        with patch("hinglish.CHECKSUMS",{}), patch("sherpa_onnx.OnlineRecognizer.from_transducer") as create:
            for setting,expected in (("1","modified_beam_search"),("0","greedy_search")):
                with patch.dict("os.environ",VOCURA_MIXED_BEAM=setting):
                    MixedSpeech(Path("."))
                self.assertEqual(create.call_args.kwargs["decoding_method"],expected)
                self.assertEqual(create.call_args.kwargs["max_active_paths"],4)

    @patch("time.sleep")
    @patch("hinglish.MixedSpeech")
    def test_retry_one_transient_read_before_fallback(self, load, sleep):
        model = object()
        load.side_effect = [OSError(5, "read failed"), model]
        self.assertIs(_load_mixed(Path("/models")), model)
        sleep.assert_called_once_with(0.5)
        load.reset_mock()
        load.side_effect = OSError(5, "still unavailable")
        with self.assertRaises(OSError):
            _load_mixed(Path("/models"))
        self.assertEqual(load.call_count, 2)

    @patch("hinglish.MixedSpeech")
    def test_do_not_retry_missing_unreadable_or_untrusted_weights(self, load):
        for error in (ValueError(), FileNotFoundError(), PermissionError(), NotADirectoryError()):
            load.reset_mock()
            load.side_effect = error
            with self.assertRaises(type(error)):
                _load_mixed(Path("/models"))
            load.assert_called_once()


class MixedTests(TestCase):
    def setUp(self):
        self.hi = Mock(spec=IndicHindi)
        self.hi.transcribe.return_value = "कल डॉक्टर का अपॉइंटमेंट चाहिए"
        self.mix = Mock()
        self.mix.transcribe.return_value = "कल doctor का appointment चाहिए"
        self.models = {"en": Mock(), "hi": self.hi, "mix": self.mix}
        self.models["en"].feature_extractor.return_value = np.zeros((80, 40), np.float32)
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

    def test_english_start_detects_hindi_once_and_obeys_privacy(self):
        rec = LocalRecognizer("en-IN", self.models)
        rec.allow_short = lambda: False
        self.models["en"].detect_language.return_value = ("hi", .95, [])
        with patch.object(rec, "_samples", return_value=self.samples):
            self.assertEqual(rec.decode(None, detect_hindi=True).text, self.mix.transcribe.return_value)
            self.hi.transcribe.assert_called_once()
            self.assertEqual(rec.language, "en")
            self.hi.transcribe.return_value = "मुझे सांस नहीं आ रही है और appointment चाहिए"
            self.assertEqual(rec.decode(None, detect_hindi=True).text, self.hi.transcribe.return_value)
            self.hi.transcribe.return_value = "कल डॉक्टर का अपॉइंटमेंट चाहिए"
            rec.allow_mixed = lambda: False
            self.assertEqual(rec.decode(None, detect_hindi=True).text, self.hi.transcribe.return_value)
            rec.allow_mixed = lambda: True
            rec.collecting_digits = lambda: True
            self.assertEqual(rec.decode(None, detect_hindi=True).text, self.hi.transcribe.return_value)
        self.mix.transcribe.assert_called_once()

    def test_only_complete_public_greetings_and_directions_skip_other_decoders(self):
        rec=LocalRecognizer("hi-IN",self.models)
        rec.public_turn=lambda: True
        rec.allow_short=lambda: False
        self.models["en"].detect_language.return_value=("hi",.96,[])
        with patch.object(rec,"_samples",return_value=self.samples):
            for value in ("हैलो हैलो","फार्मेसी कहाँ है","शौचालय कहां हैं",
                          "कैंटीन कहाँ स्थित है","कैटीन कहाँ स्थित है","फ़ॉार्मेसी कहाँ है","दवा की दुकान कब बंद होती है","फ़ार्मेसी कब तक खुली रहती है"):
                self.hi.transcribe.return_value=value
                self.assertEqual(rec.decode(None,detect_hindi=True).text,value)
            self.mix.transcribe.assert_not_called()
            self.models["en"].detect_language.assert_not_called()
            rec.allow_mixed=lambda: False
            for value in ("हैलो मुझे दर्द है","लिफ्ट कहाँ है सांस नहीं आ रही","लिफ्ट ३ कहाँ है"):
                self.hi.transcribe.return_value=value
                rec.decode(None,detect_hindi=True)
            self.assertEqual(self.models["en"].detect_language.call_count,3)
            rec.collecting_digits=lambda: True
            self.hi.transcribe.return_value="हैलो हैलो"
            rec.decode(None,detect_hindi=True)
            self.assertEqual(self.models["en"].detect_language.call_count,4)

    def test_long_public_facility_retains_every_word_without_redecoding(self):
        rec=LocalRecognizer("hi-IN",self.models)
        rec.public_turn=lambda:True
        self.models["en"].detect_language.return_value=("hi",.96,[])
        with patch.object(rec,"_samples",return_value=np.zeros(96000,np.float32)):
            for phrase in ("गाड़ी की पार्किंग कहाँ है","कैंटीन कहाँ पर आती है","हारमेसी की कितनी बजाव प्राप्त होती है",
                           "दवा की दुकान दोपहर से तक खुलती है","हारमेसी कितनी बजावो रही हैं",
                           "रिसेप्शन के लिए विजिटर पार्किंग लोकेशन कहाँ है",
                           "कैं्टींग कब खुलती है","पार्किंग कितने समय में खुलता है","अस्पताल में दवा की दुकान किधर है",
                           "पार्किंग का शुल्क कितना है","शुल्क कितना है","थार्मेसी की कितनी बजाव प्राप्त होती है",
                           "फ़ार्मेसी की कितनी बजाव प्राप्त होती है",
                           "फ़ार्मेसी की बात पर आप फ़ार्मेसी की कितनी बजा प्राप्त होती है"):
                self.hi.transcribe.return_value=phrase
                self.assertEqual(rec.decode(None,detect_hindi=True).text,phrase)
            self.mix.transcribe.assert_not_called()
            self.models["en"].detect_language.assert_not_called()
            rec.allow_mixed=lambda:False
            for phrase in ("पार्किंग का शुल्क कितना है सीने में दर्द है","धन्यवाद अलविदा",
                           "पार्किंग का शुल्क कितना है ७","कैंटीन की बात पर आप फार्मेसी कितने बजे खुलती है"):
                self.hi.transcribe.return_value=phrase
                rec.decode(None,detect_hindi=True)
            self.assertEqual(self.models["en"].detect_language.call_count,4)

    def test_administrative_followup_keeps_native_reading_without_whisper(self):
        rec=LocalRecognizer("hi-IN",self.models)
        rec.allow_mixed=lambda:False
        rec.public_turn=lambda:True
        rec.allow_short=lambda:False
        self.models["en"].detect_language.return_value=("hi",.96,[])
        with patch.object(rec,"_samples",return_value=self.samples):
            for phrase in ("फ़र्स्ट वाले डॉक्टर प्लीज़","दूसरा डॉक्टर","दोबारा बताइए",
                           "फ़ोन नंबर क्यों चाहिए","धन्यवाद अलविदा",
                           "मुझे अपनी अपॉइंटमेंट का समय बदलना है","मुझे अपॉइंटमेंट चाहिए","धन्यराध अलविदा"):
                self.hi.transcribe.return_value=phrase
                self.assertEqual(rec.decode(None,detect_hindi=True).text,phrase)
            self.models["en"].detect_language.assert_not_called()
            for phrase in ("हाँ पक्का","पहला डॉक्टर नहीं","दोबारा बताइए सांस नहीं आ रही",
                           "मुझे अपॉइंटमेंट चाहिए सांस नहीं आ रही","मेरा अपॉइंटमेंट विशेल करना है","धन्यराध अलविदा नहीं"):
                self.hi.transcribe.return_value=phrase
                self.assertEqual(rec.decode(None,detect_hindi=True).text,phrase)
            self.assertEqual(self.models["en"].detect_language.call_count,6)
            self.assertEqual(self.hi.transcribe.call_count,14)

    def test_late_privacy_change_discards_bilingual_reading(self):
        rec = LocalRecognizer("en-IN", self.models)
        rec.allow_short = lambda: False
        self.models["en"].detect_language.return_value = ("hi", .95, [])

        def enter_verification(audio):
            rec.collecting_digits = lambda: True
            return "कल doctor का appointment चाहिए"

        self.mix.transcribe.side_effect = enter_verification
        with patch.object(rec, "_samples", return_value=self.samples):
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
        from livekit import rtc
        # 31 seconds now uses multiple windows by default. Test both
        # the legacy single-decode limit and the long-window upper limit.
        for n,windowing in ((15999,"1"),(31*16000,"0"),(60*16000+1,"1")):
            frame=rtc.AudioFrame(bytes(n*2),16000,1,n)
            with patch.dict("os.environ",VOCURA_LONG_MIXED=windowing):
                rec.decode(frame, detect_hindi=True)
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

    def test_short_switch_needs_clear_words_and_never_supplies_consent(self):
        short = self.samples[:28000]
        for text in ("Yes please", "that's right", "I do", "go ahead", "I agree", "one two", "confirm it", "book it",
                     "cancel it", "नमस्ते yes", "staff", "my number 82", "I don't"):
            self.mix.transcribe.return_value = text
            self.assertIsNone(public_reading(self.mix, short, "प्लीज रिपीट"), text)
        self.mix.transcribe.return_value = "Please repeat"
        self.assertEqual(public_reading(self.mix, short, "प्लीज रिपीट"), "Please repeat")

    def test_brief_code_switch_preserves_native_anchors_and_rejects_consent(self):
        short = self.samples[:45000]
        original = "मुझे स्किन दिखाना"
        self.mix.transcribe.return_value = "मुझे skin दिखाना"
        self.assertEqual(public_reading(self.mix, short, original), "मुझे skin दिखाना")
        for text in ("दिखाना skin मुझे", "मुझे confirm दिखाना", "मुझे book दिखाना",
                     "मुझे skin 123", "मुझे skin <unk>", "मुझे skin नहीं दिखाना"):
            self.mix.transcribe.return_value = text
            self.assertIsNone(public_reading(self.mix, short, original), text)

    def test_short_hindi_uses_the_original_and_no_new_model_for_native_cues(self):
        for text in ("आप कैसे हैं", "अभी नहीं", "कल सुबह", "मुझे चाहिए"):
            value = public_reading(self.mix, self.samples[:27500], text)
            self.assertEqual(value or text, text)
        self.mix.transcribe.assert_not_called()

    def test_count_in_a_narrative_cannot_supply_credentials_or_scheduling_fields(self):
        text = "the club had 12 members when we moved to the city"
        self.mix.transcribe.return_value = text
        self.assertEqual(public_reading(self.mix, self.samples, "हमारे क्लब में लोग थे"), text)
        for replacement in ("12 appointments", "12 mg", "Friday at 12", "12 tomorrow", "12 years", "12 45", "001234", "code 12", "12:30", "12.4",
                            "12 years of age", "12 percent", "no 12", "12 visits tomorrow"):
            self.mix.transcribe.return_value = text.replace("12", replacement)
            self.assertIsNone(public_reading(self.mix, self.samples, "क्लब में लोग थे"), replacement)

    def test_complete_hindi_warnings_and_greetings_keep_the_existing_reading(self):
        for phrase in ("मेरे सीने में दर्द है", "मुझे सांस नहीं आ रही है", "हैलो हैलो", "कल सुबह"):
            self.assertEqual(public_reading(self.mix, self.samples, phrase), phrase)
        self.mix.transcribe.assert_not_called()

    def test_full_administrative_hindi_needs_no_second_decoder(self):
        from hinglish import DIRECT_HINDI
        for phrase in ("मुझे जनरल मेडिसिन में अपॉइंटमेंट चाहिए",
                       "मेरा अपॉंटमेंट री शेड्यूल करना है",
                       "जनरल मेडिसिन में अपॉइंटमेंट बुक करना है"):
            self.assertEqual(public_reading(self.mix,self.samples,phrase),phrase)
            for suffix in (" नहीं", " कल", " छाती में दर्द", " cancel"):
                self.assertIsNone(DIRECT_HINDI.fullmatch(phrase+suffix))
        self.mix.transcribe.assert_not_called()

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
