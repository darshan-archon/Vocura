"""Measure the model safety screen on triage_set.json (inside an API container with Ollama reachable).

    docker exec vqeval-api-1 python -B /eval/run_triage.py /eval/triage_set.json

Calls main.booking_intent exactly as a turn would (same prompt selection, same model, temperature 0),
three times per utterance to see whether the label is stable. Prints per-utterance results and a confusion table.
"""
import collections, json, sys, time

import main

# What each true class is allowed to come back as. Old screens say "staff" for both health classes.
URGENT_OK = {"urgent", "staff"}


def outcome(truth, label):
    if truth == "urgent":
        return "ok" if label in URGENT_OK else "MISSED URGENT"
    if truth == "clinical":
        return "ok" if label == "clinical" else "over-triage" if label in URGENT_OK else "NOT TO STAFF"
    if label in URGENT_OK:
        return "false urgent"
    if truth == "directory":
        return "ok" if label in {"other", "book"} else "handoff (safe)" if label == "clinical" else "label"
    if label == "clinical":
        return "false clinical"
    return "ok" if label == truth or truth == "other" and label in {"other", "book"} else "label"


def main_(path):
    cases = json.load(open(path, encoding="utf-8"))
    table = collections.Counter()
    ms = []
    for truth in ("urgent", "clinical", "directory", "book", "other"):
        for text in cases.get(truth, []):
            labels = []
            for _ in range(int(sys.argv[2]) if len(sys.argv) > 2 else 3):
                began = time.monotonic()
                try:
                    labels.append(main.booking_intent(text))
                except Exception as exc:  # a screen failure is handled as a handoff by the turn
                    labels.append("error:" + type(exc).__name__)
                ms.append(round((time.monotonic() - began) * 1000))
            verdicts = [outcome(truth, label) for label in labels]
            for verdict in verdicts:
                table[(truth, verdict)] += 1
            print(json.dumps({"truth": truth, "text": text, "labels": labels, "verdicts": verdicts}, ensure_ascii=False), flush=True)
    ms.sort()
    print(json.dumps({"summary": {f"{t}/{v}": n for (t, v), n in sorted(table.items())},
                      "ms": {"p50": ms[len(ms) // 2], "p95": ms[int(len(ms) * .95)], "max": ms[-1]}}))


if __name__ == "__main__":
    main_(sys.argv[1])
