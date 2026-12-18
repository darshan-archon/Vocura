"""Matched long Hindi and English code-switching study on public samples only."""
import argparse
import json
import math
import os

from check_indian_speech import CACHE, english, evaluate, fixtures, mix
from overlap_audio import expand


def pairs():
    # The first four test recordings were used for choosing the filter.
    public = [p for p in fixtures() if p[0]["id"].startswith("mix-") and p[0]["split"] == "test"][4:12]
    readers = list(english())
    for index, (case, speech) in enumerate(public):
        competing = readers[(index * 5 + 7) % 16][1]
        for condition, data in [("mixover", mix(speech, competing, 5)), ("mixclean", speech)]:
            for label, pcm in [("raw", data), ("expanded", expand(data))]:
                yield dict(case, id=condition + "-" + case["id"] + "-" + label, split=label), pcm


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmed-free-only", action="store_true", help="Permit requests for missing scores")
    args = parser.parse_args()
    samples = list(pairs())
    seconds = sum(math.ceil(len(a) / 32000) for _, a in samples)
    print(seconds, "seconds rounded per request")
    if len(samples) != 32 or seconds > 960 or not all(8 * 32000 <= len(a) < 30 * 32000 for _, a in samples):
        raise SystemExit("Unexpected fixture count or duration")
    key = os.environ.get("VOCURA_FREE_STT_KEY") if args.confirmed_free_only else None
    directory = CACHE / "heldoverlap-v1"
    results = evaluate(samples, key, directory)
    print(json.dumps(results, indent=2))
    for condition in ("mixover", "mixclean"):
        counts = []
        for case, _ in samples:
            if case["id"].startswith(condition + "-"):
                counts.append(json.loads((directory / (case["id"] + ".json")).read_text())["scores"]["errors"])
        print(condition, "change in errors per pair", [b - a for a, b in zip(counts[::2], counts[1::2])])


if __name__ == "__main__":
    main()
