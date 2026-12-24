"""Write the blind scoring sheet for two bilingual people, and its key in a separate file.

    python tests/benchmarks/sheet.py [folder]     # default: .runtime/v2s/bench

Reads transcript-<set>-legacy.json, -event.json and -natural.json (run.py --transcript) and writes sheet-<set>.csv and
key-<set>.json there. The three candidates are called A, B and C in a new random order for every conversation. Give the
sheet to the scorers and keep the key until both have finished. Every conversation is invented, so there is no caller data.
"""
import csv
import json
import pathlib
import random
import sys

CANDIDATES = ("legacy", "event", "natural")
LABELS = "ABC"
QUESTIONS = ("answers what was said (0-2)", "sounds natural (0-2)", "wrong or made-up fact (yes/no)", "remark")


def write(folder, name):
    talks = {c: json.loads((folder / f"transcript-{name}-{c}.json").read_text(encoding="utf-8")) for c in CANDIDATES}
    if {talk["answers"] for talk in talks.values()} != {"real"}:
        raise SystemExit(f"{name}: every transcript must come from the real model (--mode record or real)")
    talks = {candidate: talk["conversations"] for candidate, talk in talks.items()}
    if len({frozenset(talk) for talk in talks.values()}) != 1:
        raise SystemExit(f"{name}: the three candidates did not run the same conversations")
    key, rows, order = {}, [], random.SystemRandom()
    for scenario in talks["legacy"]:
        shown = order.sample(CANDIDATES, 3)
        key[scenario] = dict(zip(LABELS, shown))
        for label, candidate in zip(LABELS, shown):
            # A step that only one candidate needed is left out of the others, so each conversation is shown whole.
            rows += [[scenario, label, step, caller, reply] for step, (caller, reply) in enumerate(talks[candidate][scenario], 1)]
    with open(folder / f"sheet-{name}.csv", "w", encoding="utf-8-sig", newline="") as out:  # the mark lets Excel read Hindi
        csv.writer(out).writerows([["conversation", "candidate", "step", "caller", "reply", *QUESTIONS], *rows])
    (folder / f"key-{name}.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(f"{name}: {len(key)} conversations, {len(rows)} replies. Not scored yet.")


if __name__ == "__main__":
    where = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parents[2] / ".runtime/v2s/bench")
    for each in ("dev", "answers"):
        write(where, each)
