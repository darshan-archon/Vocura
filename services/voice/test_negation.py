import unittest
from unittest.mock import AsyncMock, Mock, patch
import numpy as np

from local_speech import recover_clipped


class AcousticEvidence(unittest.TestCase):
    def setUp(self):
        self.samples = np.linspace(-.5,.5,32000,dtype=np.float32)
        self.infer = Mock(side_effect=lambda b:np.stack([b,b*.1],axis=1))
        self.original = "मुझे ब्रीदिंग प्रॉब्लम मिली है"
        self.negative = "मुझे ब्रीदिंग प्रॉब्लम नहीं है"

    def test_only_complete_repeated_acoustic_evidence_can_recover(self):
        decoder = Mock(return_value=self.negative)
        received = []
        result = recover_clipped(self.original,self.samples,decoder,self.infer,save_parts=received.append)
        self.assertEqual(len(received), 1)
        self.assertEqual([len(track) for track in received[0]], [64000, 64000])
        self.assertEqual(result,self.negative)
        self.assertEqual(decoder.call_count,3)
        self.assertNotEqual(len(decoder.call_args_list[0].args[0]),len(decoder.call_args_list[1].args[0]))

    def test_no_rewrite_of_a_clear_or_mixed_warning(self):
        decoder = Mock(return_value=self.negative)
        for words in ("मुझे ब्रीदिंग प्रॉब्लम है", "मुझे सांस नहीं आ रही है",
                      self.original+" लेकिन पापा बेहोश हैं", self.negative, "I can't breathe", "yes confirm"):
            self.assertEqual(recover_clipped(words,self.samples,decoder,self.infer),words)
        decoder.assert_not_called()
        self.infer.assert_not_called()

    def test_dominant_track_requires_waveform_and_unanimous_denial(self):
        from local_speech import IndicHindi
        from speaker_split import verify_dominant
        model = Mock(spec=IndicHindi)
        rec = Mock(decoder={"hi":model})
        raw = (self.samples * 32768).astype("<i2").tobytes()
        clipped = "मुझे बीडिंग प्रॉब्लम मिली है"
        positive = "मुझे ब्रीदिंग प्रॉब्लम है"
        model.transcribe.return_value = self.negative
        for part, source, words in ((raw, self.negative, positive), (raw, positive, clipped),
                                    (raw[::-1], self.negative, clipped), (bytes(len(raw)), self.negative, clipped)):
            self.assertEqual(verify_dominant(raw, part, source, words, rec), words)
        model.transcribe.assert_not_called()
        self.assertEqual(verify_dominant(raw, raw, self.negative, clipped, rec), self.negative)
        self.assertEqual(model.transcribe.call_count, 3)
        model.transcribe.side_effect = [self.negative, positive]
        self.assertEqual(verify_dominant(raw, raw, self.negative, clipped, rec), clipped)

    def test_fast_retry_only_for_a_clipped_syllable(self):
        decoder = Mock(return_value=self.negative)
        self.assertEqual(recover_clipped("मुझे ब्रीदिंग प्रॉब्लम मिल है",self.samples,decoder,self.infer),self.negative)
        self.assertEqual(decoder.call_count,3)
        self.infer.assert_not_called()

    def test_muffled_audio_requires_two_complete_warnings(self):
        alert = "मुझे साँस नहीं आ रही है"
        for words in ("मुझे साफ नहीं आ रही है", "मुझे बिंग प्रॉब्लम है", "ब प्रॉ है", "मुे बीडिंग प्रॉब्लम ल"):
            self.assertEqual(recover_clipped(words,self.samples,Mock(return_value=alert),self.infer),alert)
            self.assertEqual(recover_clipped(words,self.samples,Mock(return_value=self.negative),self.infer),words)
            mixed = Mock(side_effect=[alert, self.negative, ""])
            self.assertEqual(recover_clipped(words,self.samples,mixed,self.infer),words)
        for words in ("मुझे बिलिंग प्रॉब्लम है", "मुझे साफ नहीं आ रही है लेकिन पापा बेहोश हैं"):
            self.assertEqual(recover_clipped(words,self.samples,Mock(return_value=alert),self.infer),words)

    def test_short_l_sound_needs_all_three_rechecks(self):
        clipped = "मुझे ब्रीदिंग प्रॉब्लम ल है"
        self.assertEqual(recover_clipped(clipped, self.samples, Mock(return_value=self.negative), self.infer),
                         self.negative)
        self.assertEqual(recover_clipped(clipped, self.samples,
                         Mock(return_value="मुझे ब्रीदिंग प्रॉब्लम है"), self.infer), clipped)
        self.assertEqual(recover_clipped(clipped + " पापा बेहोश हैं", self.samples,
                         Mock(return_value=self.negative), self.infer), clipped + " पापा बेहोश हैं")

    def test_disagreement_retains_original(self):
        for readings in ([self.negative,"मुझे सांस नहीं आ रही है"],
                         [self.negative,self.negative,"",""], ["नहीं है"], [""]):
            self.assertEqual(recover_clipped(self.original,self.samples,Mock(side_effect=readings),self.infer),
                             self.original)


class LocalRecognitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_secondary_check_keeps_other_speaker_even_on_retry_failure(self):
        from speaker_split import OverlapReview
        clipped = "मुझे बीडिंग प्रॉब्लम मिली है"
        original = "मुझे बीडिंग प्रॉब्लम नहीं है"
        warning = "I cannot breathe"
        for retry, expected in (([original], original), (RuntimeError(), clipped)):
            send = AsyncMock()
            review = OverlapReview(None, None, lambda:True, send)
            review.decode_tracks = Mock(return_value=([clipped, warning], b""))
            with patch("speaker_split.verify_dominant", side_effect=retry):
                await review.run(b"", "turn", original)
            send.assert_awaited_once_with("turn", [expected, warning])

    async def test_cloud_and_private_transcripts_never_reinterpreted(self):
        from livekit import rtc
        from local_speech import LocalRecognizer, IndicHindi
        raw = "मुझे ब्रीदिंग प्रॉब्लम मिली है"
        decoder = Mock(spec=IndicHindi)
        decoder.transcribe.return_value = raw
        frame = rtc.AudioFrame(bytes(64000),16000,1,32000)
        for cloud, allowed in ((AsyncMock(),True),(None,False),(None,True)):
            if cloud:
                cloud.recognize.return_value = raw
            rec = LocalRecognizer("hi-IN",{"hi":decoder},cloud=cloud)
            rec.observe = Mock()
            rec.recheck = lambda:allowed
            rec.separator = Mock()
            with patch("local_speech.recover_clipped",side_effect=TimeoutError()) as retry:
                event = await rec.recognize(buffer=frame)
                self.assertEqual(event.alternatives[0].text,raw)
                self.assertEqual(retry.call_count,int(allowed and cloud is None))
            await rec.aclose()
