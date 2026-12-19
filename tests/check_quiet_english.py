"""Paired private-path replay. Use verified L2-ARCTIC archives, no network or patient audio."""
import argparse
from io import BytesIO
from pathlib import Path
from statistics import median
from time import monotonic
from zipfile import ZipFile

from livekit import rtc
import prepare_indian_english as bank
from score_speech import errors, read_pcm
from local_speech import LocalRecognizer, load_models, clear_short_turn


def compare(root, offset):
    bank.CACHE = root
    decoder, _ = load_models(cpu_threads=2)
    rec = LocalRecognizer("en-IN", decoder)
    rec.allow_short = lambda: False
    times = [[], []]
    edits = [0, 0]
    changed = words = eligible = 0
    for i, reader in enumerate(bank.SPEAKERS):
        with ZipFile(bank.verified(reader)) as archive:
            for n in range(offset + 4*i + 1, offset + 4*i + 5):
                key = f"arctic_a{n:04d}"
                ref = archive.read(f"{reader}/transcript/{key}.txt").decode()
                pcm = read_pcm(BytesIO(archive.read(f"{reader}/wav/{key}.wav")))
                f = rtc.AudioFrame(pcm, 16000, 1, len(pcm)//2)
                if not times[0]:
                    rec.decode(f)
                eligible += clear_short_turn(rec._samples(f) / 32768)
                result = {}
                for mode in ((0, 1) if n % 2 else (1, 0)):
                    rec.allow_private_window = lambda enabled=bool(mode): enabled
                    start = monotonic()
                    result[mode] = rec.decode(f).text
                    times[mode].append(monotonic() - start)
                    score = errors(ref, result[mode])
                    edits[mode] += score["errors"]
                changed += result[0] != result[1]
                words += score["words"]
                print(reader, n, *(round(t[-1], 3) for t in times), "same", result[0] == result[1], flush=True)
    print("eligible", eligible, "changed", changed, "words", words, "edits", edits,
          "median seconds", [round(median(t), 3) for t in times])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--offset", type=int, default=0)
    args = cli.parse_args()
    compare(args.root, args.offset)
