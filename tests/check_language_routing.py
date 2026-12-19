"""Quiet public research audio only. No cloud keys, patient data or transcript logs."""
import argparse
import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
from time import monotonic

from livekit import rtc

import prepare_indian_english as bank
from check_indian_speech import english
from local_speech import LocalRecognizer, load_models
from score_speech import errors, read_pcm


def clips(root, all_mixed=False, *, english_only=False):
    bank.CACHE = root
    for case, pcm in english():
        yield "en", pcm, case["reference"]
    if english_only:
        return
    sample = root / "sample"
    for group in ("hi", "mix"):
        cases = json.loads((sample / (group + ".json")).read_text(encoding="utf8"))
        selected = [c for c in cases if c["split"] == "test"]
        if group != "mix" or not all_mixed:
            selected = selected[:6]
        for case in selected:
            yield group, read_pcm(sample / (case["id"] + ".audio")), case["reference"]


def run(root, language="en-IN", all_mixed=False, *, paired_english=False):
    decoder, _ = load_models(cpu_threads=2)
    if not isinstance(decoder, dict):
        raise SystemExit("Set LOCAL_HINDI_MODEL=indic")
    rec = LocalRecognizer(language, decoder)
    for i, (group, pcm, ref) in enumerate(clips(root, all_mixed, english_only=paired_english)):
        frame = rtc.AudioFrame(pcm, 16000, 1, len(pcm)//2)
        if i == 0:
            rec.decode(frame, detect_hindi=True)
        # Compare the switch rule on identical English clips, alternating
        # decode order to avoid giving one version the second run every time.
        variants = (i % 2, 1 - i % 2) if paired_english else (1,)
        for current in variants:
            with nullcontext() if current else patch("local_speech.english_lead", lambda *_: False):
                start = monotonic()
                result = rec.decode(frame, detect_hindi=True)
                elapsed = monotonic() - start
            score = errors(ref, result.text)
            print(group if current else "baseline", i, result.language, round(elapsed, 3),
                  score["errors"], score["words"], len(result.text.split()), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--language", choices=("en-IN", "hi-IN"), default="en-IN",
                     help="Starting recognizer for each clip")
    cli.add_argument("--all-mixed", action="store_true", help="Use the complete CoSHE test split")
    cli.add_argument("--paired-english", action="store_true",
                     help="Compare old/current routing on English clips starting from hi-IN")
    args = cli.parse_args()
    if args.paired_english and (args.all_mixed or args.language != "hi-IN"):
        cli.error("--paired-english requires --language hi-IN and excludes --all-mixed")
    run(args.root, args.language, args.all_mixed, paired_english=args.paired_english)
