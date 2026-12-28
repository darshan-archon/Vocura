"""The last voice, for when the speech service cannot be reached: recorded lines that need no network.

Without it a reply that could not be spoken was silence: twelve seconds of trying, then nothing, on every turn. The reply
itself is still made and shown on the caller's screen, so that is what the line says. The recordings in `lines/` were
made once with the usual voice (`python spare_voice.py`, which needs a Sarvam key)."""
import asyncio
import logging
import re
import time
import wave
from pathlib import Path

from livekit.agents import APIConnectionError, APIStatusError, tts, utils

LINES = Path(__file__).parent / "lines"
RATE = 22050
AGAIN = 45      # seconds: after the full line, the short one is enough
# The caller's own phone can pick these up, so they must not sound like a symptom: "I have lost my voice" came back as
# the caller's words and was passed to staff as one.
WORDS = {
    ("en-IN", "full"): "Sorry, my sound is not working for a moment. My answer is written on your screen, and you can type "
                       "to me there. In an emergency, please call one one two.",
    ("en-IN", "short"): "Please see your screen for my answer.",
    ("hi-IN", "full"): "माफ़ कीजिए, एक पल के लिए मेरा साउंड काम नहीं कर रहा है। मेरा जवाब आपकी स्क्रीन पर लिखा है, और आप वहीं लिखकर "
                       "बात कर सकते हैं। आपात स्थिति हो तो एक एक दो पर कॉल कीजिए।",
    ("hi-IN", "short"): "मेरा जवाब आपकी स्क्रीन पर लिखा है।",
}


ECHO = 30       # seconds after the recording starts in which the caller's phone may still send it back


def without_echo(text):
    """`text` without the sentences that are this recording coming back. The line about an emergency is never taken out:
    whoever said it, it goes to the safety check."""
    def words(line):
        return re.findall(r"[\w\u0900-\u097f]+", line.lower())
    lines = [" " + " ".join(words(part)) + " " for line in WORDS.values()
             for part in re.split(r"(?<=[.!?।])\s+", line) if not re.search(r"emergency|आपात", part, re.I)]

    def ours(part):
        said = words(part)
        run = next((n for n in range(len(said), 0, -1) for i in range(len(said) - n + 1)
                    if any(f" {' '.join(said[i:i + n])} " in line for line in lines)), 0)
        return run >= 5 and run >= 0.7 * len(said)
    return " ".join(part for part in re.split(r"(?<=[.!?।])\s+", text.strip()) if not ours(part))


def path(language, kind):
    return LINES / f"{language}-{kind}.wav"


def load(language, kind):
    with wave.open(str(path(language, kind))) as clip:
        if (clip.getframerate(), clip.getnchannels(), clip.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Recorded line has the wrong format")
        return clip.readframes(clip.getnframes())


class SpareVoice(tts.TTS):
    """Says one recorded line whatever it is asked to say, once per reply."""

    def __init__(self, language):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=RATE, num_channels=1)
        self.language, self.said, self.asked = language, None, None
        self.substitutions = 0  # scoped to this call, including suppressed follow-up clips
        self.clips = {key: load(*key) for key in WORDS}

    def update_options(self, target_language_code):
        self.language = target_language_code

    def line(self, now):
        """The full line, then the short one; nothing for the later sentences of the same reply."""
        self.substitutions += 1
        silent = self.asked is not None and now - self.asked < 2
        self.asked = now
        if silent:
            return b"\0\0" * (RATE // 20)
        kind = "short" if self.said is not None and now - self.said < AGAIN else "full"
        if kind == "full":
            self.said = now
        return self.clips[self.language, kind]

    def synthesize(self, text, *, conn_options=tts.fallback_adapter.DEFAULT_FALLBACK_API_CONNECT_OPTIONS):
        return _Clip(tts=self, input_text=text, conn_options=conn_options)


class _Clip(tts.ChunkedStream):
    async def _run(self, output):
        output.initialize(request_id=utils.shortuuid(), sample_rate=RATE, num_channels=1, mime_type="audio/pcm")
        output.push(self._tts.line(time.monotonic()))
        output.flush()


class Line:
    """Notices that the speech service is out of reach, so a reply does not try every key and voice in turn first.

    One failure may be a blip. After two in a row that were not an answer from the service (no route, no reply), the
    remaining voices are passed over: the spare line is heard at once, and the adapter keeps testing the others in the
    background and returns to them as soon as one works."""

    IN_A_ROW = 12       # seconds: two failures further apart than this are two blips, not a lost line
    REST = 1800         # seconds before a key that is out of credit is tried again during a call

    def __init__(self, adapter, cloud, spent=None):
        self.adapter, self.cloud, self.missed, self.spent = adapter, cloud, {}, spent
        for voice in cloud:
            voice.on("error", lambda event, voice=voice: self.failed(voice, event.error))
            voice.on("metrics_collected", lambda *_: self.missed.clear())       # one of them has just spoken

    def failed(self, voice, error):
        if isinstance(error, APIStatusError):
            self.missed.clear()             # a refusal is an answer: the service can be reached
            if error.status_code == 402 and self.spent:
                self.rest(self.spent(voice))
            return
        if not isinstance(error, APIConnectionError):
            self.missed.pop(voice, None)
            return
        now = time.monotonic()
        self.missed = {v: at for v, at in self.missed.items() if now - at < self.IN_A_ROW} | {voice: now}
        if len(self.missed) < 2:
            return
        logging.warning("The speech service cannot be reached")
        self.missed.clear()
        for status in self.adapter._status[:len(self.cloud)]:
            status.available = False

    def rest(self, voices):
        """Out of credit: no voice of that key is tried again on this call, not even in the background. The adapter
        would otherwise open a connection to each of them for every reply."""
        for voice in voices:
            status = self.adapter._status[self.cloud.index(voice)]
            status.available = False
            for name in ("recovering_synthesize_task", "recovering_stream_task"):
                setattr(status, name, asyncio.create_task(self.after(getattr(status, name))))

    async def after(self, running):
        try:
            if running is not None and not running.done():
                await asyncio.wait({running})
            await asyncio.sleep(self.REST)
        finally:
            if running is not None:
                running.cancel()            # the call ended: the attempt this one took the place of ends with it


async def record():
    import cloud_speech
    LINES.mkdir(exist_ok=True)
    async with utils.http_context.open():
        for (language, kind), words in WORDS.items():
            _, voice, voices, _ = cloud_speech.speech(language)
            pcm = b"".join([bytes(piece.frame.data) async for piece in voices.newer[0].synthesize(words)])
            with wave.open(str(path(language, kind)), "wb") as clip:
                clip.setnchannels(1)
                clip.setsampwidth(2)
                clip.setframerate(RATE)
                clip.writeframes(pcm)
            print(language, kind, round(len(pcm) / 2 / RATE, 1), "seconds")


if __name__ == "__main__":
    asyncio.run(record())
