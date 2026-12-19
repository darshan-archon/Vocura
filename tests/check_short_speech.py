"""Report short public audio accuracy and CPU decode time. No transcript logging.

See docs/SHORT_SPEECH.md. A baseline directory is optional and must contain
trusted versions of local_speech.py and hinglish.py from this project.
"""
import argparse
import asyncio
from collections import Counter
from contextlib import nullcontext
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

import prepare_indian_english as bank
from check_quiet_dialogue import segments
from local_speech import IndicHindi, LocalRecognizer, load_models
from score_speech import read_pcm, errors


def read_pairs(path):
    for row in json.loads((path / "pairs.json").read_text(encoding="utf8")):
        data = (path / row["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha"]:
            raise ValueError("Unexpected fixture digest")
        yield row["reference"], read_pcm(BytesIO(data))


def english(root):
    bank.CACHE = root
    for reader in bank.SPEAKERS:
        with ZipFile(bank.verified(reader)) as archive:
            for key in sorted(archive.namelist()):
                if not key.endswith(".txt") or "/transcript/" not in key:
                    continue
                ref = archive.read(key).decode().strip()
                if 2 <= len(ref.split()) <= 3:
                    wav = key.replace("/transcript/", "/wav/").replace(".txt", ".wav")
                    yield ref, read_pcm(BytesIO(archive.read(wav)))


def load(path):
    spec = spec_from_file_location("baseline_" + path.stem, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def run(root, before):
    models, _ = load_models(cpu_threads=2)
    if "mix" not in models:
        raise RuntimeError("Enable the optional local Hinglish model")
    readers = {"current": (LocalRecognizer("hi-IN", models), nullcontext)}
    if before:
        old = load(before / "local_speech.py")
        # Share the same warmed models, including identical type checks.
        old.IndicHindi = IndicHindi
        legacy = load(before / "hinglish.py")
        readers["baseline"] = (old.LocalRecognizer("hi-IN", models),
                               lambda: patch.dict(sys.modules, hinglish=legacy))
    for name, pairs in (("Indian English", english(root)), ("Hindi dialogue", read_pairs(root / "indian-short")),
                        ("Hindi read", read_pairs(root / "short-hi"))):
        results = {key: Counter() for key in readers}
        times = {key: [] for key in readers}
        for i, (ref, data) in enumerate(pairs):
            frames = await segments(np.frombuffer(bytes(6400) + data + bytes(64000), "<i2"))
            for key in list(readers)[::1 if i % 2 else -1]:
                reader, context = readers[key]
                with context():
                    start = time.perf_counter()
                    words = " ".join(reader.decode(f, detect_hindi=True).text for f in frames)
                    elapsed = time.perf_counter() - start
                if frames:
                    times[key].append(elapsed)
                score = errors(ref, words)
                results[key].update(clips=1, segments=len(frames), undetected=int(not frames),
                                    words=score["words"], errors=score["errors"], empty=score["empty"],
                                    exact=int(not score["errors"]))
        for key, counts in results.items():
            print(name, key, dict(counts), "decode p50/p95/sum s",
                  np.round([*np.percentile(times[key], [50, 95]), sum(times[key])], 3), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.root, args.before))
