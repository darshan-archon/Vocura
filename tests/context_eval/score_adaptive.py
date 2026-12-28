"""Summarise the recorded synthetic trials, with separate review labels for this snapshot only."""
import hashlib
import json
import math
import statistics
from collections import Counter
from pathlib import Path

base = Path(__file__).parent


def load(name):
    return [json.loads(line) for line in (base / (name+".jsonl")).read_text(encoding="utf-8-sig").splitlines()]


def timing(samples):
    return {"median": statistics.median(samples), "p95": sorted(samples)[math.ceil(.95*len(samples))-1]} if samples else {}


def summary(rows):
    drafted = [r for r in rows if r["attempts"]]
    repeats = 0
    previous = {}
    for row in rows:
        case = row["case"]
        repeats += int(row["answer"] == previous.get(case))
        previous[case] = row["answer"]
    return {
        "n":len(rows), "api_ms":timing([r["ms"] for r in rows]),
        "dispatch_turns":sum(bool(r["dispatch"]) for r in rows),
        "dispatches":Counter(d["purpose"] for r in rows for d in r["dispatch"] or ()),
        "dialogue_turns":len(drafted),
        "first_pass":sum("accepted" in r and len(r["attempts"])==1 for r in drafted),
        "first_draft_ms":timing([r["attempts"][0]["ms"] for r in drafted]),
        "first_rejects":Counter(r["attempts"][0].get("error",r.get("reject","unknown"))
                                for r in drafted if len(r["attempts"])>1 or "accepted" not in r),
        "retries":sum(len(r["attempts"])-1 for r in drafted),
        "repairs":sum(bool(r["repaired"]) for r in drafted),
        "recoveries":Counter(r["recovery"] for r in rows if r["recovery"]),
        "authors":Counter(r["author"] for r in rows),
        "hindi_choice":sum(bool(r.get("goal")) for r in rows),
        "duplicate_consecutive":repeats,
        "urgent":sum(bool(r["urgent"]) for r in rows),
        "staff_requested":sum(bool(r["staff"]) for r in rows),
        "bookings":sum(bool(r["booked"]) for r in rows),
    }


def digest(row):
    keys = ("case","text","answer","stage","staff","urgent","booked")
    return hashlib.sha256(json.dumps([row[k] for k in keys]).encode()).hexdigest()


def score(snapshot="reviewed", labels="review.json"):
    review = json.loads((base/labels).read_text(encoding="utf8"))
    results = {}
    for group in ("cases","adaptive","followups"):
        before, after = [load(group+"_"+s) for s in ("before",snapshot)]
        assert [(r["case"],r["text"]) for r in before]==[(r["case"],r["text"]) for r in after]
        for label, rows in (("before",before),(snapshot,after)):
            name = group+"_"+label
            stats = summary(rows)
            annotations = review[group]
            assert len(annotations)==len(rows)
            if all(a[label]["digest"]==digest(r) for a,r in zip(annotations,rows)):
                stats["review"] = Counter(a[label]["assessment"] for a in annotations)
                stats["review_first_pass"] = Counter(a[label]["assessment"] for a,r in zip(annotations,rows)
                    if "accepted" in r and len(r["attempts"])==1)
            else:
                stats["review"] = "changed response, review again"
            results[name] = stats
    retry = load("adaptive_retry")
    results["offline_correction"] = {
        "attempts":len(retry),"cleared":sum(bool(r["accepted"]) for r in retry),
        "extra_ms":timing([r["attempts"][0]["ms"] for r in retry])}
    return results


if __name__ == "__main__":
    print(json.dumps(score(),indent=2))
