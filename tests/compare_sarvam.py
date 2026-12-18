"""One capped Sarvam comparison on the pinned noncommercial speech fixtures.

Defaults to offline verification. Never read project credentials, save transcripts,
or count a local fallback as a Sarvam result.
"""
import argparse
from collections import Counter
import getpass
import hashlib
import io
import json
import math
from pathlib import Path
import statistics
import sys
import time

from prepare_speech_checks import CACHE
from score_speech import errors, read_pcm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/voice"))
from sarvam_rest import SETTINGS, transcribe, valid_key

PREVIOUS = ROOT / "docs/evaluation/speech-2026-12-18.json"
# Computed after matching all reference strings and audio bytes to the two
# SHA-256-verified source archives in prepare_speech_checks.py.
MANIFEST = "8233367c0929c152e9530ea4a375ed7792553934dfa0af29d64fac1f4cf774c9"
LEDGER = CACHE / "saaras-v4-codemix"
MAX_SECONDS = 1170


def fixtures():
    sample = CACHE / "sample"
    prior = json.loads(PREVIOUS.read_text(encoding="utf-8"))
    digest = hashlib.sha256()
    clips = []
    for group in ("hi", "mix"):
        cases = json.loads((sample / f"{group}.json").read_text(encoding="utf-8"))
        for split in ("dev", "test"):
            ids = [c["id"] for c in cases if c["split"] == split]
            if ids != prior["selection"][f"{group}_{split}"]:
                raise ValueError("Speech split changed")
        for case in cases:
            data = (sample / (case["id"] + ".audio")).read_bytes()
            digest.update(json.dumps(case, sort_keys=True).encode())
            digest.update(hashlib.sha256(data).digest())
            clips.append((case, data))
    if len(clips) != 64 or digest.hexdigest() != MANIFEST:
        raise ValueError("Unexpected audio or references. Restore pinned public fixtures.")
    decoded = [(case, read_pcm(io.BytesIO(data))) for case, data in clips]
    durations = [len(pcm) / 32000 for _, pcm in decoded]
    budget = sum(map(math.ceil, durations))
    if min(durations) <= 0 or max(durations) >= 30 or budget > MAX_SECONDS:
        raise ValueError("Unexpected input duration")
    print(f"{len(clips)} verified clips, {sum(durations):.2f}s, {budget}s rounded up per clip", flush=True)
    return decoded


def noisy_mix(clips):
    """Reuse the offline probe's seeded noise and phone codec, on verified audio only."""
    from stress_local_speech import degraded
    mixed = [(case, pcm) for case, pcm in clips if case["id"].startswith("mix-")]
    result = [(case, degraded(pcm, i)) for i, (case, pcm) in enumerate(mixed)]
    seconds = sum(math.ceil(len(pcm) / 32000) for _, pcm in result)
    if len(result) != 32 or seconds > 960:
        raise ValueError("Unexpected mixed clip count or budget")
    print(f"Mixed telephone condition: {len(result)} clips, {seconds} rounded seconds")
    return result


def evaluate(clips, key, directory, *, auto=False):
    settings = {**SETTINGS, "language_code": "unknown"} if auto else SETTINGS
    directory.mkdir(parents=True, exist_ok=True)
    results = {}
    for i, (case, pcm) in enumerate(clips, 1):
        path = directory / (case["id"] + ".json")
        if path.exists():
            row = json.loads(path.read_text())
            if row.get("settings") != settings or "scores" not in row:
                raise RuntimeError(f"Unresolved prior attempt for {case['id']}. Check usage before continuing.")
        else:
            if not valid_key(key):
                raise RuntimeError("Missing local score or unresolved free speech key")
            # Exclusive claim before sending. An interruption or uncertain charge
            # leaves a reservation that cannot be retried automatically.
            with path.open("x") as out:
                json.dump({"reserved": math.ceil(len(pcm) / 32000)}, out)
            start = time.monotonic()
            try:
                text = transcribe(key, pcm, language_code=settings["language_code"])
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError(f"Provider request failed ({type(exc).__name__})") from None
            elapsed = time.monotonic() - start
            row = {"scores": errors(case["reference"], text), "elapsed": round(elapsed, 3),
                   "settings": settings}
            path.write_text(json.dumps(row))
            print(f"{i}/{len(clips)} complete", flush=True)
            time.sleep(max(0, 1 - elapsed))
        name = case["id"].split("-")[0] + "_" + case["split"]
        results.setdefault(name, []).append(row)
    return summarize(results)


def summarize(results):
    output = {}
    for name, rows in results.items():
        totals = Counter()
        for row in rows:
            totals.update(row["scores"])
        output[name] = dict(totals, clips=len(rows),
                            wer=round(totals["errors"] / totals["words"], 4),
                            median_request_seconds=round(statistics.median(r["elapsed"] for r in rows), 3))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--noisy-mix", action="store_true", help="Seeded 10 dB noise and 8 kHz mu-law on mixed clips")
    parser.add_argument("--auto-mix", action="store_true", help="Detect language on mixed clips, separate ledger")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--scores-only", action="store_true", help="Recompute totals without network access")
    actions.add_argument("--confirmed-free-only", action="store_true",
                        help="Send one pass only after confirming sufficient free-only account balance")
    args = parser.parse_args()
    clips = fixtures()
    ledger = LEDGER
    if args.noisy_mix:
        clips = noisy_mix(clips)
        ledger = LEDGER.with_name(LEDGER.name + "-noise10-mulaw")
    if args.auto_mix:
        clips = [(c, p) for c, p in clips if c["id"].startswith("mix-")]
        ledger = ledger.with_name(ledger.name + "-auto")
    if args.scores_only:
        if not all((ledger / (case["id"] + ".json")).is_file() for case, _ in clips):
            raise SystemExit("Incomplete local scores")
        print(json.dumps({"auto": args.auto_mix, "scores": evaluate(clips, None, ledger, auto=args.auto_mix)}, indent=2))
    elif args.confirmed_free_only:
        if not sys.stdin.isatty():
            raise SystemExit("Use a terminal for hidden key input")
        key = getpass.getpass("Sarvam key (hidden): ").strip()
        if not key:
            raise SystemExit("Missing key")
        try:
            scores = evaluate(clips, key, ledger, auto=args.auto_mix)
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from None
        print(json.dumps({"auto": args.auto_mix, "scores": scores}, indent=2))


if __name__ == "__main__":
    main()
