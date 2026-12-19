"""Quiet public research audio only. No cloud keys, patient data or transcript logs."""
import argparse
import json
from pathlib import Path
from time import monotonic

from livekit import rtc

import prepare_indian_english as bank
from check_indian_speech import english
from local_speech import LocalRecognizer, load_models
from score_speech import errors, read_pcm


def clips(root):
    bank.CACHE = root
    for case, pcm in english():
        yield "en", pcm, case["reference"]
    sample = root / "sample"
    for group in ("hi", "mix"):
        cases = json.loads((sample / (group + ".json")).read_text(encoding="utf8"))
        for case in [c for c in cases if c["split"] == "test"][:6]:
            yield group, read_pcm(sample / (case["id"] + ".audio")), case["reference"]


def run(root):
    decoder, _ = load_models(cpu_threads=2)
    if not isinstance(decoder, dict):
        raise SystemExit("Set LOCAL_HINDI_MODEL=indic")
    rec = LocalRecognizer("en-IN", decoder)
    for i, (group, pcm, ref) in enumerate(clips(root)):
        frame = rtc.AudioFrame(pcm, 16000, 1, len(pcm)//2)
        if i == 0:
            rec.decode(frame, detect_hindi=True)
        start = monotonic()
        result = rec.decode(frame, detect_hindi=True)
        elapsed = monotonic() - start
        score = errors(ref, result.text)
        print(group, i, result.language, round(elapsed, 3), score["errors"], score["words"],
              len(result.text.split()), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    run(cli.parse_args().root)
