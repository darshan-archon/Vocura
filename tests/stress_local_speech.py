"""Offline stress probe. Use the voice environment with the pinned public fixtures.
No provider requests, speaker attribution, medical labels or saved transcripts.
"""
import asyncio
from collections import Counter
import json
import os
import statistics
import time

import numpy as np
from livekit import rtc

from score_speech import errors
from check_acoustics import telephone
from local_speech import LocalRecognizer, load_models

# One Piper voice only. These phrases exercise different actions and negation.
ENGLISH = (
    "Please book the next available appointment.",
    "I need to speak to a nurse.",
    "I'm having trouble breathing.",
    "I don't have chest pain.",
    "Please change my appointment to Friday.",
    "I need help right now.",
    "No, do not cancel it.",
    "Can you tell me where the front desk is?",
)


def degraded(pcm, index):
    # 10 dB target SNR before clipping and the 8 kHz mu-law round trip.
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    noise = np.random.default_rng(861 + index).standard_normal(len(audio))
    scale = np.sqrt(np.mean(audio**2) / (10 * np.mean(noise**2)))
    return telephone(np.clip(np.rint(audio + scale * noise), -32768, 32767).astype("<i2").tobytes())


def synthesize(voice, phrase):
    data = b"".join(chunk.audio_int16_bytes for chunk in voice.synthesize(phrase))
    frame = rtc.AudioFrame(data, voice.config.sample_rate, 1, len(data) // 2)
    return LocalRecognizer._samples(frame).astype("<i2").tobytes()


async def main():
    if os.getenv("LOCAL_HINDI_MODEL") != "indic":
        raise SystemExit("Set LOCAL_HINDI_MODEL=indic")
    from compare_sarvam import fixtures
    cases = fixtures()
    decoder, voices = load_models()
    for group in ("hi", "mix", "en_synthetic"):
        english = group == "en_synthetic"
        samples = ([(text, synthesize(voices["en"], text)) for text in ENGLISH] if english else
                   [(c["reference"], pcm) for c, pcm in cases
                    if c["split"] == "dev" and c["id"].startswith(group + "-")])
        if len(samples) != 8:
            raise ValueError("Unexpected development set")
        rec = LocalRecognizer("en-IN" if english else "hi-IN", decoder)
        try:
            for mode in ("clean", "noisy_mulaw"):
                totals = Counter()
                times = []
                for index, (reference, original) in enumerate(samples):
                    pcm = original if mode == "clean" else degraded(original, index)
                    frame = rtc.AudioFrame(pcm, 16000, 1, len(pcm) // 2)
                    start = time.perf_counter()
                    result = await rec.recognize(buffer=frame)
                    times.append(time.perf_counter() - start)
                    totals.update(errors(reference, result.alternatives[0].text))
                print(json.dumps(dict(group=group, mode=mode, clips=len(samples), **totals,
                                      wer=round(totals["errors"]/totals["words"], 4),
                                      median_seconds=round(statistics.median(times), 3))), flush=True)
        finally:
            await rec.aclose()


if __name__ == "__main__":
    asyncio.run(main())
