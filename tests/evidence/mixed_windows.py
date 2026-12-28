"""Offline CoSHE comparison in the mounted evaluation voice image.

Reference transcripts are accessed only by the scorer. No caller traffic,
network, recording writes, or changes to worker/model files.
"""
import argparse
from collections import Counter
from time import monotonic
from unittest.mock import patch

import numpy as np
import sherpa_onnx
import local_speech
from human_load import recordings, errors, rtc


def windows(samples, variant):
    if variant not in ("late", "reserve"):
        raise ValueError(variant)
    while len(samples) > 7 * 16000:
        start, limit, keep = (64000, 108800, 16000) if variant == "late" else (48000, 96000, 48000)
        end = min(limit, (len(samples)-keep)//160*160)
        levels = np.abs(samples[start:end].astype(np.float64)).reshape(-1,160).mean(axis=1)
        cut = start + 160*(int(np.convolve(levels,np.ones(16),mode="valid").argmin())+8)
        yield samples[:cut]
        samples = samples[cut:]
    yield samples


def replay(variant):
    create = sherpa_onnx.OnlineRecognizer.from_transducer

    def build(**kwargs):
        if variant == "beam8":
            kwargs["max_active_paths"] = 8
        return create(**kwargs)

    with patch.object(sherpa_onnx.OnlineRecognizer, "from_transducer", build):
        models, _ = local_speech.load_models(cpu_threads=1)
    if "mix" not in models:
        raise RuntimeError("Mixed decoder unavailable")
    rec = local_speech.LocalRecognizer("hi-IN",models)
    split = local_speech.speech_windows
    if variant in ("late", "reserve"):
        split = lambda x: windows(x,variant)
    total = Counter()
    with patch.object(local_speech,"speech_windows",split):
        for index,(reference,pcm) in enumerate(recordings("mix")):
            start=monotonic()
            result=rec.decode(rtc.AudioFrame(pcm,16000,1,len(pcm)//2),detect_hindi=True)
            counts=errors(reference,result.text)
            total.update(counts)
            print(index,counts["errors"],round(monotonic()-start,2),flush=True)
    print(dict(total))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("variant",choices=("current","late","reserve","beam8"))
    replay(parser.parse_args().variant)
