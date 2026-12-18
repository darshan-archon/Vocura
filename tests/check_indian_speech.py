"""Matched public-only speech study. Never use clinical recordings or save text."""
import argparse
from collections import defaultdict
import hashlib
import io
import json
import math
import os
import time
from zipfile import ZipFile

import numpy as np

from compare_sarvam import ROOT, evaluate, fixtures, summarize
from prepare_indian_english import CACHE, SPEAKERS, verified
from score_speech import errors, read_pcm
from check_acoustics import telephone


def english():
    # Four different sentences per reader, chosen before decoding.
    for index, speaker in enumerate(SPEAKERS):
        with ZipFile(verified(speaker)) as archive:
            for number in range(1 + index * 4, 5 + index * 4):
                name = f"arctic_a{number:04d}"
                text = archive.read(f"{speaker}/transcript/{name}.txt").decode().strip()
                audio = read_pcm(io.BytesIO(archive.read(f"{speaker}/wav/{name}.wav")))
                yield {"id": f"en-{speaker}-{number}", "reference": text}, audio


def mix(primary, background, db):
    """Match RMS over the whole clip. Preserve relative levels without clipping."""
    signal = np.frombuffer(primary, "<i2").astype(float)
    other = np.resize(np.frombuffer(background, "<i2").astype(float), signal.size)
    rms = np.linalg.norm(other)
    if not rms:
        raise ValueError("Silent interference")
    combined = signal + other * (np.linalg.norm(signal) / rms * 10 ** (-db / 20))
    combined *= 32767 / max(32767, np.max(np.abs(combined)))
    return np.rint(combined).astype("<i2").tobytes()


def rain():
    raw = (ROOT / ".runtime/esc/1-17367-A-10.wav").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "d732acd2e0c7c40405968010f49f250740c86998fc416eff2ed5330fc8c89dea":
        raise ValueError("Unverified ESC-50 audio")
    return read_pcm(io.BytesIO(raw))


def cases():
    readers = list(english())
    public = fixtures()
    selected = readers.copy()
    for group in ("hi", "mix"):
        selected.extend([(c, p) for c, p in public if c["split"] == "test"
                         and c["id"].startswith(group + "-")][:4])
    noise = rain()
    for i, (case, original) in enumerate(selected):
        competing = readers[(i + 4) % len(readers)][1]
        for condition, pcm in (("clean", original), ("rain_phone", telephone(mix(original, noise, 10))),
                               ("overlap", mix(original, competing, 5))):
            yield dict(case, id=case["id"] + "-" + condition, split=condition), pcm


def local(clips):
    from livekit import rtc
    from local_speech import load_models, LocalRecognizer
    if os.environ.get("LOCAL_HINDI_MODEL") != "indic":
        raise ValueError("Use LOCAL_HINDI_MODEL=indic")
    decoder, _ = load_models()
    recs = {lang: LocalRecognizer(lang + "-IN", decoder) for lang in ("hi", "en")}
    results = defaultdict(list)
    for index, (case, pcm) in enumerate(clips):
        group = case["id"].split("-")[0]
        frame = rtc.AudioFrame(pcm, 16000, 1, len(pcm)//2)
        start = time.monotonic()
        result = recs["en" if group == "en" else "hi"].decode(frame, detect_hindi=group == "en")
        elapsed = time.monotonic() - start
        results[group + "_" + case["split"]].append(
            dict(scores=errors(case["reference"], result.text), elapsed=round(elapsed, 3)))
        if index % 6 == 5:
            print(index+1, "complete", flush=True)
    return summarize(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["local", "scores", "confirmed-free-only"], default="local")
    mode = parser.parse_args().mode
    clips = list(cases())
    seconds = sum(math.ceil(len(p)/32000) for _, p in clips)
    print(len(clips), "clips,", seconds, "rounded seconds", flush=True)
    if len(clips) != 72 or seconds > 840 or any(not 0 < len(p) < 960000 for _, p in clips):
        raise SystemExit("Check public sample selection and budget")
    if mode == "local":
        report = local(clips)
        for row in report.values():
            row["median_decode_seconds"] = row.pop("median_request_seconds")
    else:
        key = os.environ.get("VOCURA_FREE_STT_KEY") if mode == "confirmed-free-only" else None
        report = {}
        for auto in (True, False):
            subset = [(case, p) for case, p in clips if case["id"].startswith("en-") == auto]
            report.update(evaluate(subset, key, CACHE / "arctic-matched-v1", auto=auto))
    print(json.dumps(report, indent=2))
