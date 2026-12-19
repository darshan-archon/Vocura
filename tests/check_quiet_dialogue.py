"""Offline QA of two uncut, public, non-clinical Hindi conversations.
Pass the directory holding the pinned DataHive CC BY 4.0 MP3s. No network,
saved text, patient API or speaker mixing. See docs/HINGLISH_TURNS.md.
"""
import asyncio
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
import sys
import time

import av
from livekit import rtc
from livekit.agents import vad
from livekit.plugins import silero
import numpy as np

from local_speech import LocalRecognizer, load_models
from worker import SPEECH_PAUSE


FILES = {
    "hi_000008.mp3": "babb6ec4c0463f54f4281948f1124582631b9e4024139c572c9fde21851ced32",
    "hi_000004.mp3": "dd958fecc41bf9f5cad4841ffbf26b70b786d0c6388ba7366d5025510946a854",
}


def stereo(path):
    if sha256(path.read_bytes()).hexdigest() != FILES[path.name]:
        raise ValueError("Unexpected evaluation file")
    resampler = av.AudioResampler(format="s16p", layout="stereo", rate=16000)
    with av.open(str(path)) as source:
        frames = [chunk.to_ndarray() for frame in source.decode(audio=0)
                  for chunk in resampler.resample(frame)]
        frames.extend(chunk.to_ndarray() for chunk in resampler.resample(None))
    return np.concatenate(frames, axis=1)


async def segments(samples, *, pause=SPEECH_PAUSE):
    detector = silero.VAD.load(min_silence_duration=pause)
    stream = detector.stream()
    try:
        for start in range(0, len(samples), 1600):
            block = samples[start:start+1600]
            stream.push_frame(rtc.AudioFrame(block.tobytes(), 16000, 1, len(block)))
        stream.end_input()
        return [rtc.combine_audio_frames(event.frames) async for event in stream
                if event.type == vad.VADEventType.END_OF_SPEECH and event.frames]
    finally:
        await stream.aclose()


def compare(decoder, turns):
    # Same warm models, changing only the probe window. Alternate order
    # within each pair. No transcript or speaker data in the report.
    import local_speech
    current = local_speech.language_window
    rec = LocalRecognizer("hi-IN", decoder)
    durations = [[], []]
    stats = Counter()
    for i, frame in enumerate(turns):
        results = []
        for variant in (i % 2, 1 - i % 2):
            window = current if variant else (lambda samples, normal: normal)
            with patch.object(local_speech, "language_window", window):
                start = time.monotonic()
                result = rec.decode(frame, detect_hindi=True)
                durations[variant].append(time.monotonic() - start)
            results.append((result.text, result.language))
            if variant:
                stats["empty"] += int(not result.text)
                stats[result.language] += 1
        stats["changed"] += int(results[0] != results[1])
    if not turns:
        raise RuntimeError("No voice segments")
    print(len(turns), dict(stats), flush=True)
    for label, values in zip(("baseline", "candidate"), durations):
        print(label, "p50/p95/sum seconds",
              np.round([*np.percentile(values, [50, 95]), sum(values)], 3), flush=True)


async def run(root):
    decoder, _ = load_models(cpu_threads=2)
    if not isinstance(decoder, dict):
        raise SystemExit("Set LOCAL_HINDI_MODEL=indic")
    for name in FILES:
        turns = []
        for samples in stereo(root / name):
            turns.extend(await segments(samples))
        print(name, len(turns), flush=True)
        if "--mixed" in sys.argv[2:]:
            if "mix" not in decoder:
                raise ValueError("Prepare the pinned weights and set VOCURA_LOCAL_HINGLISH=1")
            counts = Counter()
            rec = LocalRecognizer("hi-IN", decoder)
            for frame in turns:
                data = rec.decode(frame, detect_hindi=True)
                counts[data.language] += 1
                if not data.text:
                    counts["empty"] += 1
                    counts["empty under 1.5s"] += int(frame.duration < 1.5)
            print(dict(counts), flush=True)
        else:
            compare(decoder, turns)


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1])))
