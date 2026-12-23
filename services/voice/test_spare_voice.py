"""When the speech service cannot be reached the caller hears a recorded line at once, not silence."""
import asyncio
import time
import unittest
from types import SimpleNamespace

from livekit.agents import APIConnectionError, APIStatusError, tts

import spare_voice


class Cloud(tts.TTS):
    """A voice that fails the way it is told to, and counts how often it was asked."""

    def __init__(self, error=None):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=spare_voice.RATE, num_channels=1)
        self.error, self.asked = error, 0

    def synthesize(self, text, *, conn_options=tts.fallback_adapter.DEFAULT_FALLBACK_API_CONNECT_OPTIONS):
        return _Said(tts=self, input_text=text, conn_options=conn_options)


class _Said(tts.ChunkedStream):
    async def _run(self, output):
        self._tts.asked += 1
        if self._tts.error:
            raise self._tts.error
        output.initialize(request_id="x", sample_rate=spare_voice.RATE, num_channels=1, mime_type="audio/pcm")
        output.push(b"\1\0" * spare_voice.RATE)
        output.flush()


async def seconds(voice):
    total = 0
    async for piece in voice.synthesize("Your visit is on Monday."):
        total += piece.frame.duration
    return total


def adapter(cloud):
    voice = tts.FallbackAdapter([*cloud, spare_voice.SpareVoice("en-IN")], max_retry_per_tts=0)
    voice.line = spare_voice.Line(voice, cloud)
    return voice


class SpareVoice(unittest.TestCase):
    def test_every_line_is_recorded_in_both_languages(self):
        for key in spare_voice.WORDS:
            seconds = len(spare_voice.load(*key)) / 2 / spare_voice.RATE
            self.assertTrue(1 < seconds < 14, (key, seconds))

    def test_full_line_then_short_one_and_never_twice_in_one_reply(self):
        spare = spare_voice.SpareVoice("en-IN")
        full, short = spare.clips["en-IN", "full"], spare.clips["en-IN", "short"]
        self.assertEqual(spare.line(100), full)
        self.assertLess(len(spare.line(100.4)), len(short))
        self.assertEqual(spare.line(110), short)
        self.assertEqual(spare.line(200), full)
        spare.update_options("hi-IN")
        self.assertEqual(spare.line(210), spare.clips["hi-IN", "short"])

    def test_out_of_reach_goes_straight_to_the_recording(self):
        async def run():
            cloud = [Cloud(APIConnectionError("no route")) for _ in range(6)]
            began = time.monotonic()
            heard = await seconds(adapter(cloud))
            return heard, time.monotonic() - began, max(voice.asked for voice in cloud)
        heard, took, asked = asyncio.run(run())
        self.assertGreater(heard, 5)
        self.assertLess(took, 2)            # it was 12.7 s, and then silence
        self.assertLessEqual(asked, 2)      # once for the reply, once by the test for recovery in the background

    def test_one_blip_uses_the_next_voice(self):
        async def run():
            cloud = [Cloud(APIConnectionError("blip")), Cloud(), Cloud()]
            return await seconds(adapter(cloud))
        self.assertAlmostEqual(asyncio.run(run()), 1.0, 1)

    def test_a_refused_key_is_not_a_lost_line(self):
        voices = [Cloud() for _ in range(4)]
        line = spare_voice.Line(SimpleNamespace(_status=[SimpleNamespace(available=True) for _ in range(5)]), voices)
        for voice in voices:
            line.failed(voice, APIStatusError("out of credit", status_code=402))
        self.assertTrue(all(status.available for status in line.adapter._status))


if __name__ == "__main__":
    unittest.main()
