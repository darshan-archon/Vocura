"""Local decode overlap for hesitant private turns. No change to VAD boundaries."""
import asyncio
import logging

import numpy as np
from livekit import rtc
from livekit.agents.vad import VADEventType


class DecodeAhead:
    """Observe the recognition adapter's existing VAD stream, one per call.

    Do only the local computation early. The ordinary StreamAdapter still
    receives the unmodified VAD events and submits one complete recording.
    """
    def __init__(self, detector, recognizer):
        self.detector = detector
        self.recognizer = recognizer

    def stream(self):
        return _Stream(self.detector.stream(), self.recognizer)


async def _local(recognizer, frame):
    try:
        return await asyncio.to_thread(recognizer.decode, frame)
    except Exception:
        logging.debug("Early local recognition unavailable")
        return None


def same_speech(prefix, final):
    """Any additional signal, sample change or different format requires full decoding."""
    if (prefix.sample_rate != final.sample_rate or prefix.num_channels != final.num_channels
            or final.duration < prefix.duration or final.duration - prefix.duration > 1.15):
        return False
    head = np.frombuffer(prefix.data, dtype=np.int16)
    data = np.frombuffer(final.data, dtype=np.int16)
    tail = data[head.size:]
    return (np.array_equal(data[:head.size], head)
            and not np.any((tail > 16) | (tail < -16)))


class _Stream:
    def __init__(self, stream, recognizer):
        self.stream = stream
        self.recognizer = recognizer
        self.frames = []
        self.task = self.prefix = None

    def __getattr__(self, name):
        return getattr(self.stream, name)

    async def __aiter__(self):
        rec = self.recognizer
        async for event in self.stream:
            if event.type == VADEventType.START_OF_SPEECH:
                self.frames = list(event.frames) if rec.language == "en" and rec.collecting_digits() else []
            elif event.type == VADEventType.INFERENCE_DONE and self.frames:
                self.frames.extend(event.frames)
                if len(self.frames) > 260 or not rec.collecting_digits() or rec.language != "en":
                    self.frames.clear()
                elif getattr(event, "raw_accumulated_silence", 0) >= .62:
                    self.prefix = rtc.combine_audio_frames(self.frames)
                    self.frames.clear()
                    self.task = asyncio.create_task(_local(rec, self.prefix))
            elif event.type == VADEventType.END_OF_SPEECH:
                self.frames.clear()
                # The adapter consumes END and awaits recognize() before
                # requesting the next event. Nothing survives that boundary.
                if self.task and rec.collecting_digits() and rec.language == "en":
                    rec.pending_decode = (self.prefix, self.task)
                try:
                    yield event
                finally:
                    self.discard()
                continue
            yield event

    def discard(self):
        self.recognizer.pending_decode = None
        self.frames.clear()
        if self.task is not None:
            self.task.cancel()
        self.task = self.prefix = None

    async def aclose(self):
        self.discard()
        await self.stream.aclose()
