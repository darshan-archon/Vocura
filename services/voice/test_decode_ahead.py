"""Private digit decoding can overlap silence but cannot submit a partial turn."""
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock
from livekit import rtc
from livekit.agents import stt
from livekit.agents.vad import VADEventType as Event
from decode_ahead import DecodeAhead, same_speech
from local_speech import LocalRecognizer


def pcm(count, value=0, rate=16000):
    return rtc.AudioFrame(value.to_bytes(2, "little", signed=True) * count, rate, 1, count)


class EarlySpeechTests(IsolatedAsyncioTestCase):
    def test_signal_and_format_changes_invalidate_result(self):
        first = pcm(12000, 512)
        self.assertTrue(same_speech(first, rtc.combine_audio_frames([first, pcm(8000)])))
        for frame in [pcm(12000, 511), pcm(12000, 512, 48000), pcm(8000, 512),
                      rtc.combine_audio_frames([first, pcm(23000)]),
                      rtc.combine_audio_frames([first, pcm(8000, -32768)])]:
            self.assertFalse(same_speech(first, frame))

    async def capture(self, *, continued=False, private=True, failure=False):
        recognizer = LocalRecognizer("en-IN", {})
        recognizer.collecting_digits = lambda: private
        first = pcm(16000, 320)
        rest = pcm(12000, 500 if continued else 0)
        prior = [first, pcm(10000)]
        complete = rtc.combine_audio_frames(prior + [rest])

        def decode(frame):
            if failure and frame.duration < complete.duration:
                raise RuntimeError("Early decode failed")
            return stt.SpeechData(language="en", text="complete" if frame.duration == complete.duration else "early")

        recognizer.decode = Mock(side_effect=decode)
        async def chunks():
            yield SimpleNamespace(type=Event.START_OF_SPEECH, frames=[first])
            yield SimpleNamespace(type=Event.INFERENCE_DONE, frames=prior[1:], raw_accumulated_silence=.7)
            await asyncio.sleep(.01)
            yield SimpleNamespace(type=Event.END_OF_SPEECH, frames=[complete])

        stream = DecodeAhead(SimpleNamespace(stream=chunks), recognizer).stream()
        replies = []
        async for e in stream:
            if e.type == Event.END_OF_SPEECH:
                result = await recognizer._recognize_impl(e.frames[0])
                replies.append(result.alternatives[0].text)
            else:
                self.assertIsNone(recognizer.pending_decode)
        await stream.aclose()
        self.assertIsNone(recognizer.pending_decode)
        return replies, recognizer.decode.call_count

    async def test_silence_can_reuse_local_work(self):
        self.assertEqual(await self.capture(), (["early"], 1))

    async def test_continuation_gets_one_complete_result(self):
        self.assertEqual(await self.capture(continued=True), (["complete"], 2))

    async def test_failed_early_decode_retries_full_audio(self):
        self.assertEqual(await self.capture(failure=True), (["complete"], 2))

    async def test_not_collecting_skips_speculation(self):
        self.assertEqual(await self.capture(private=False), (["complete"], 1))
