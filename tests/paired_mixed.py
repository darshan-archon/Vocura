"""Offline, paired public openings with either starting language with a trusted previous decoder.

Measure errors only. Model outputs are reused within one frame to reduce CPU work.
"""
import argparse
import asyncio
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np

from check_quiet_dialogue import segments
import hinglish
from local_speech import LocalRecognizer, load_models
from score_speech import errors, read_pcm


async def compare(root, before, english_start):
    spec = spec_from_file_location("before", before / "hinglish.py")
    old = module_from_spec(spec)
    spec.loader.exec_module(old)
    models, _ = load_models(cpu_threads=2)
    if not isinstance(models, dict) or "mix" not in models:
        raise RuntimeError("Paired evaluation requires the pinned local mixed model")
    recognizer = LocalRecognizer("en-IN" if english_start else "hi-IN", models)
    counts = Counter()
    for row in json.loads((root / "mix.json").read_text(encoding="utf8")):
        if row["split"] != "test":
            continue
        pcm = read_pcm(root / (row["id"] + ".audio"))
        frames = await segments(np.frombuffer(bytes(6400) + pcm + bytes(64000), "<i2"))
        texts = {"before": [], "current": []}
        for frame in frames:
            def paired(mixed, samples, original):
                # Both releases use the same transducer weights and padding.
                saved = []
                decode = mixed.transcribe

                def once(audio):
                    if not saved:
                        saved.append(decode(audio))
                    return saved[0]

                with patch.object(mixed, "transcribe", once):
                    candidate = current(mixed, samples, original)
                    # c6db660 used the first Indic reading as-is after an
                    # English-start probe selected Hindi. All other steps
                    # (probe, VAD, local models) are held constant.
                    previous = original if english_start else old.public_reading(mixed, samples, original)
                values.update(current=candidate, before=previous)
                return candidate if candidate and previous else None

            values = {}
            current = hinglish.public_reading
            with patch.object(hinglish, "public_reading", paired):
                result = recognizer.decode(frame, detect_hindi=True).text
            for key, dest in texts.items():
                dest.append(values.get(key) or result)
            counts["changed_segments"] += int(texts["before"][-1] != texts["current"][-1])
        counts.update(clips=1, segments=len(frames))
        for key, dest in texts.items():
            score = errors(row["reference"], " ".join(dest))
            counts[key] += score["errors"]
            counts["blank_" + key] += dest.count("")
        counts["words"] += score["words"]
        print(dict(counts), flush=True)
    if not counts["words"] or not counts["segments"]:
        raise ValueError("No reference words or detected segments in the requested test set")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--english-start", action="store_true")
    args = parser.parse_args()
    asyncio.run(compare(args.root, args.before, args.english_start))
