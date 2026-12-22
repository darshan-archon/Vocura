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

    def test_ambiguous_segments_and_unmatched_text_are_not_timed(self):
        t=MediaTrace()
        for n in range(20):
            t.segment("identical",stt_ms=n)
            t.begin(str(n),"other")
        t.begin("a","identical")
        self.assertLessEqual(len(t.pending),8)
        self.assertNotIn("stt_ms",t.receipt("a","completed"))
