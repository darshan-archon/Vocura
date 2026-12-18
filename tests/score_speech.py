"""Measure the production local recognizer against public human speech.

Run inside the voice image with the extracted sample mounted read-only.
Print counts and timing only, never the utterances or their transcripts.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import statistics
import time
import unicodedata


def tokens(text):
    chars = unicodedata.normalize("NFC", text.casefold())
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in chars).split()


def distance(left, right):
    row = list(range(len(right)+1))
    for i, x in enumerate(left, 1):
        before, row = row, [i]
        for j, y in enumerate(right, 1):
            row.append(min(row[-1]+1, before[j]+1, before[j-1]+(x != y)))
    return row[-1]


def errors(ref, hyp):
    a, b = tokens(ref), tokens(hyp)
    latin = Counter(w for w in a if re.fullmatch("[a-z]+", w))
    return {"words":len(a), "errors":distance(a, b), "empty":int(not b),
            "latin":sum(latin.values()), "matched_latin":sum((latin & Counter(b)).values())}


def read_pcm(path):
    import av
    with av.open(path if hasattr(path, "read") else str(path)) as source:
        converter = av.AudioResampler(format="s16", layout="mono", rate=16000)
        pcm = b"".join(out.to_ndarray().tobytes() for frame in source.decode(audio=0)
                       for out in converter.resample(frame))
        pcm += b"".join(out.to_ndarray().tobytes() for out in converter.resample(None))
    assert pcm
    return pcm


def measure(recognizer, root, key, split, codec):
    from livekit import rtc
    from check_acoustics import telephone

    cases = json.loads((root / (key + ".json")).read_text(encoding="utf-8"))
    counts = Counter()
    timings = []
    seconds = 0
    ids = []
    for case in cases:
        if case["split"] != split:
            continue
        pcm = read_pcm(root / (case["id"]+".audio"))
        if codec == "mulaw":
            pcm = telephone(pcm)
        frame = rtc.AudioFrame(pcm, 16000, 1, len(pcm)//2)
        start = time.monotonic()
        text = recognizer.decode(frame).text
        timings.append(time.monotonic()-start)
        seconds += len(pcm)/32000
        counts.update(errors(case["reference"], text))
        ids.append(case["id"])
        print(f"{key} {split}: {len(ids)} complete", flush=True)
    assert len(ids) == len(set(ids)) == (8 if split == "dev" else 24)
    return {**counts, "ids": ids, "codec": codec, "set": key, "split": split,
            "wer":round(counts["errors"]/counts["words"], 4),
            "audio_seconds":round(seconds, 2), "decode_seconds":round(sum(timings), 2),
            "median_decode_seconds":round(statistics.median(timings), 2)}


if __name__ == "__main__":
    from local_speech import LocalRecognizer, load_models
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--set", choices=("hi", "mix"), action="append")
    p.add_argument("--split", choices=("dev", "test"), action="append")
    p.add_argument("--codec", choices=("original", "mulaw"), default="original")
    p.add_argument("--root", type=Path, default=Path("/sample"))
    args = p.parse_args()
    recognizer = LocalRecognizer("hi-IN", load_models()[0])
    for group in args.set or ["hi", "mix"]:
        for split in args.split or ["dev", "test"]:
            print(json.dumps(measure(recognizer, args.root, group, split, args.codec)), flush=True)
