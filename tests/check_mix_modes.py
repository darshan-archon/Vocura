"""Offline matched comparisons on pinned public inputs. No audio leaves the machine."""
import json
from collections import Counter

from check_indian_speech import CACHE, cases, fixtures
from compare_sarvam import noisy_mix, SETTINGS


def compare(title, ids, automatic, fixed):
    total = Counter()
    for name in ids:
        a, b = (json.loads(path(name).read_text(encoding="utf-8")) for path in (automatic, fixed))
        if (a["settings"] != dict(SETTINGS,language_code="unknown") or b["settings"] != SETTINGS
                or a["scores"]["words"] != b["scores"]["words"]):
            raise ValueError("Incompatible prior measurements")
        x, y = a["scores"]["errors"], b["scores"]["errors"]
        total.update(dict(words=a["scores"]["words"],auto_errors=x,hindi_errors=y))
        total["better" if y<x else "worse" if y>x else "tied"] += 1
    print(title, len(ids), dict(total))


def main():
    # The original mix-probe-v2 used readers 8..11. The same readers are
    # paired with the four mixed recordings in check_indian_speech.cases.
    overlapping = [c["id"].removesuffix("-overlap") for c,_ in cases()
                   if c["id"].startswith("mix-") and c["split"]=="overlap"]
    noisy = [c["id"] for c,_ in noisy_mix(fixtures()) if c["split"]=="test"]
    if len(overlapping)!=4 or len(noisy)!=24:
        raise ValueError("Unexpected public split")
    compare("Competing reader", overlapping,
            lambda name: CACHE/"mix-probe-v2"/(name+"-auto.json"),
            lambda name: CACHE/"arctic-matched-v1"/(name+"-overlap.json"))
    compare("Noise and phone", noisy,
            lambda name: CACHE/"saaras-v4-codemix-noise10-mulaw-auto"/(name+".json"),
            lambda name: CACHE/"saaras-v4-codemix-noise10-mulaw"/(name+".json"))


if __name__ == "__main__":
    main()
