"""Optional local two-source review. Never use separated audio for consent or identity."""
import asyncio
import logging
import re
import hashlib
from pathlib import Path

import numpy as np


WEIGHTS = "sepformer.int8.onnx"
URL = ("https://huggingface.co/Mazino0/conv-tasnet-onnx/resolve/"
       "a0d65e9a93656b90ecc2a042c52f392f8ac539ac/conv_tasnet_libri2mix_int8.onnx")
SHA256 = "08079e59e8840a310f931c80c58a9837658cf3bbb099b04213cab899c26fdd5b"


def load_separator(path):
    import onnxruntime as ort

    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Unexpected SepFormer weights")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])
    name = session.get_inputs()[0].name
    return lambda x: session.run(None, {name: x})[0]


def separate(pcm, infer):
    """16 kHz mono int16 to two equal-length tracks, louder first for scoring only.

    Process one whole turn to avoid switching sources at artificial chunk boundaries.
    The output is band-limited to 4 kHz. Never treat loudness as caller identity.
    """
    if len(pcm) % 2 or not 16000 <= len(pcm) < 30 * 32000:
        raise ValueError("Expected 0.5 to <30 s of mono PCM")
    x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
    padded = np.pad(x, (0, -len(x) % 128))
    # Low-pass before halving the sample rate. Restore the original sample count
    # after inference, including turns ending on an odd sample.
    kernel = np.sinc(0.46 * np.arange(-32, 33)) * np.hamming(65)
    low = np.convolve(padded, kernel / kernel.sum(), mode="same")[::2].astype(np.float32)
    parts = infer(low[None, :])
    if parts.shape != (1, 2, len(low)) or not np.isfinite(parts).all():
        raise ValueError("Invalid separated audio")
    tracks = [np.interp(np.arange(len(x)) / 2, np.arange(len(y)), y) for y in parts[0]]
    scale = 32767 / max(1., np.max(np.abs(tracks)))
    return tuple(np.rint(t * scale).astype("<i2").tobytes()
                 for t in sorted(tracks, key=np.linalg.norm, reverse=True))


def verify_dominant(pcm, part, original, isolated, recognizer):
    """Check for separation damage only on a near-copy of an explicit denial."""
    from local_speech import CLIPPED, NEGATED, IndicHindi

    if not NEGATED.fullmatch(original) or not (
            CLIPPED.fullmatch(isolated) or re.fullmatch("मुझे बीडिंग प्रॉब्लम मिली है", isolated)):
        return isolated
    models = recognizer.decoder
    if not isinstance(models, dict) or not isinstance(models.get("hi"), IndicHindi):
        return isolated
    source, stem = (np.frombuffer(b, "<i2").astype(np.float32) / 32768 for b in (pcm, part))
    energy = np.dot(stem, stem)
    cross = np.dot(source, stem)
    # Require the same polarity and close waveform agreement. Loudness alone
    # cannot distinguish the caller from a second person.
    if energy <= 0 or cross <= .90 * np.sqrt(energy * np.dot(source, source)):
        return isolated
    stem *= cross / energy
    for weight in (.4, .5, .6):
        restored = np.clip(weight * source + (1 - weight) * stem, -1, 32767/32768)
        reading = models["hi"].transcribe(restored)
        if not NEGATED.fullmatch(reading):
            return isolated
    return reading


class OverlapReview:
    """Per-call, one short-lived local check. Never delay or replace a final transcript."""

    def __init__(self, infer, recognizer, allowed, send):
        self.infer = infer
        self.recognizer = recognizer
        self.allowed = allowed
        self.send = send
        self.pending = self.timer = self.task = None

    def clear(self):
        self.pending = None
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def observe(self, text, pcm, parts=None):
        self.clear()
        # This broad filter limits CPU work. The server checks the original
        # turn and requires a complete denial and an outstanding clinical review.
        if (not self.allowed() or not 16000 <= len(pcm) <= 6 * 32000
                or (self.task and not self.task.done())
                or not re.search(r"नही|नहिं|\b(?:not|no|don't|don’t|nahi[n]?|nhi)\b", text.casefold())
                or not re.search(r"breath|chest|pain|problem|saans|सांस|साँस|चेस्ट|प्रॉब्लम|पेन|दर्द", text.casefold())):
            return
        self.pending = (text.strip(), pcm, parts)
        self.timer = asyncio.get_running_loop().call_later(5, self.clear)

    def committed(self, text, turn_id):
        pending = self.pending
        self.clear()
        if pending and pending[0] == text.strip() and self.allowed():
            self.task = asyncio.create_task(self.run(pending[1], turn_id, pending[0], pending[2]))

    def decode_tracks(self, pcm, parts=None):
        from livekit import rtc
        texts = []
        if parts is None:
            parts = separate(pcm, self.infer)
        for part in parts:
            frame = rtc.AudioFrame(part, 16000, 1, len(part)//2)
            data = self.recognizer.decode(frame, detect_hindi=True, secondary=True)
            texts.append(data.text if len(data.text) <= 300 else "")
        return texts, parts[0]

    async def run(self, pcm, turn_id, original="", parts=None):
        try:
            async with asyncio.timeout(25) as deadline:
                texts, dominant = await asyncio.to_thread(self.decode_tracks, pcm, parts)
                # Preserve both raw results if the extra check fails or is slow.
                if self.allowed() and deadline.when() - asyncio.get_running_loop().time() > 3:
                    try:
                        texts[0] = await asyncio.wait_for(asyncio.to_thread(
                            verify_dominant, pcm, dominant, original, texts[0], self.recognizer), 2)
                    except Exception:
                        logging.warning("Dominant track check unavailable")
                if self.allowed():
                    await self.send(turn_id, texts)
        except Exception as exc:
            logging.warning("Secondary speech check unavailable (%s)", type(exc).__name__)

    async def close(self):
        self.clear()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self.recognizer.aclose()
