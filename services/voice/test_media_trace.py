import json
import unittest
from media_trace import MediaTrace


class Isolation(unittest.TestCase):
    def test_delivery_evidence_never_contains_words_or_credentials(self):
        t = MediaTrace()
        t.vad(True)
        t.vad(False)
        t.segment("private", stt_ms=500)
        t.begin("a","private")
        t.answer("a","private answer")
        t.first("some other response",125)
        self.assertNotIn("first_pcm_ms",t.receipt("a","started"))
        t.first("private answer",132)
        info=t.receipt("a","interrupted")
        self.assertEqual((info["stt_ms"], info["first_pcm_ms"]), (500,132))
        self.assertNotIn("private",json.dumps(info))
        self.assertFalse(t.receipt("a","started"))

    def test_the_pause_and_the_listening_are_kept_apart(self):
        t = MediaTrace()
        t.begin("a", "private", {"transcription_delay": 0.31, "end_of_turn_delay": 1.1, "started_speaking_at": 1.0})
        info = t.receipt("a", "started")
        self.assertEqual((info["heard_ms"], info["turn_ms"]), (310, 1100))
        for metrics in (None, {}, {"transcription_delay": None}):       # not measured is not 0
            t.begin("b", "private", metrics)
            self.assertNotIn("heard_ms", t.receipt("b", "completed"))

    def test_ambiguous_segments_and_unmatched_text_are_not_timed(self):
        t=MediaTrace()
        for n in range(20):
            t.segment("identical",stt_ms=n)
            t.begin(str(n),"other")
        t.begin("a","identical")
        self.assertLessEqual(len(t.pending),8)
        self.assertNotIn("stt_ms",t.receipt("a","completed"))
