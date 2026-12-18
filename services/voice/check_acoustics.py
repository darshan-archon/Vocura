"""Optional public ESC-50 replay. Use only for non-commercial research.

Pass the directory of mono WAVs. No audio is sent to the API. Counts are
per recording, and dataset sound tags are not health or emergency labels.
"""
import argparse
import audioop
import json
from collections import Counter
from pathlib import Path
import wave

from acoustics import Classifier, Pattern, WINDOW, LIMITS, HOP
from providers import model_directory


def pcm16(path, *, offline=False):
    with wave.open(str(path)) as wav:
        assert wav.getnchannels() == 1 and wav.getsampwidth() == 2
        rate = wav.getframerate()
        n = wav.getnframes()
        pcm = wav.readframes(n)
        if rate == 16000:
            return pcm
        # The level-only probe needs no native RTC runtime or background
        # threads. Keep the existing resampler for the ESC-50 comparison.
        if offline:
            return audioop.ratecv(pcm, 2, 1, rate, 16000, None)[0]
        from livekit import rtc
        frame = rtc.AudioFrame(pcm, rate, 1, n)
        converter = rtc.AudioResampler(rate, 16000, num_channels=1)
        return bytes(rtc.combine_audio_frames(converter.push(frame) + converter.flush()).data)


def telephone(audio):
    # Isolate narrowband codec effects. No carrier, packet loss or echo simulation.
    narrow = audioop.ratecv(audio,2,1,16000,8000,None)[0]
    decoded = audioop.ulaw2lin(audioop.lin2ulaw(narrow,2),2)
    return audioop.ratecv(decoded,2,1,8000,16000,None)[0]


def evaluate(folder, narrowband=False):
    classifier = Classifier(model_directory() / "yamnet.tflite")
    summary = {}
    for path in sorted(folder.glob("*.wav")):
        audio = pcm16(path)
        if narrowband:
            audio = telephone(audio)
        policy = Pattern()
        category = path.stem.split("-")[-1]
        totals = summary.setdefault(category, Counter())
        totals["clips"] += 1
        seen, cues = set(), set()
        for pos in range(0, len(audio)-WINDOW*2+1, HOP*2):
            scores, db = classifier.measure(audio[pos:pos+WINDOW*2])
            seen.update(label for label, limit in LIMITS.items() if scores.get(label, 0) >= limit)
            cue = policy.sample(scores, db, pos/32000)
            if cue:
                cues.add(cue)
        totals.update(seen)
        totals.update(cues)
    assert summary, "No test audio found"
    return summary


def speech_levels(path, narrowband):
    """Replay one synthetic voice with controlled gain changes. No new recordings."""
    model = Classifier(model_directory() / "yamnet.tflite")
    samples = pcm16(path, offline=True)
    assert len(samples) >= 2 * WINDOW
    # Each half lasts eight seconds. Keep words and timing identical across tests.
    size = 8 * 32000
    normal = (samples * (1 + size // len(samples)))[:size]
    quiet = audioop.mul(normal, 2, .1)
    mute = bytes(size)
    results = {}
    for name, pcm in {"steady": normal + normal, "quiet": quiet + quiet,
                      "drop_20db": normal + quiet, "silence": normal + mute,
                      "brief_drop": normal + quiet[:32000] + normal[32000:]}.items():
        audio = telephone(pcm) if narrowband else pcm
        pattern = Pattern()
        cues = []
        for pos in range(0, len(audio) - WINDOW * 2 + 1, HOP * 2):
            cue = pattern.sample(*model.measure(audio[pos:pos + WINDOW * 2]), pos / 32000)
            if cue:
                cues.append(cue)
        results[name] = cues
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("folder", type=Path, nargs="?")
    group.add_argument("--speech", type=Path, help="Run a gain test with a synthetic speech WAV")
    args = parser.parse_args()
    if args.speech:
        levels = {k: speech_levels(args.speech, narrow) for k, narrow in
                  (("wideband", False), ("mulaw_8khz", True))}
        print(json.dumps(levels, indent=2))
        for result in levels.values():
            for name, cues in result.items():
                assert cues == (["fading_speech"] if name == "drop_20db" else []), (name, cues)
    else:
        print(json.dumps({"wideband":evaluate(args.folder), "mulaw_8khz":evaluate(args.folder, True)},indent=2))
