"""V25 conversation evaluation through the real /internal/turn entry point of an ISOLATED API (inside its container).

Usage (from the host):
    docker cp tests/v25/. vqeval-api-1:/v25
    docker exec vqeval-api-1 python -B /v25/run_v25.py /v25/dev.json > out.jsonl

Scores goal satisfaction, not exact sentences: each `expect` pattern is one caller goal; `forbid` patterns are
violations; `staff` checks whether a staff handoff exists. Prints one JSON line per turn and a summary line with
per-category results and API latency percentiles. Synthetic callers only; every test call is ended afterwards.
"""
import json
import os
import re
import sys
import time
import uuid
from collections import defaultdict

import httpx
import psycopg

BASE = os.getenv("V25_BASE", "http://127.0.0.1:8000")  # a second API process can serve another engine
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}


def percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def main(path, only=()):
    cases = json.load(open(path, encoding="utf-8"))["conversations"]
    totals = dict(turns=0, turns_passed=0, convs=0, convs_passed=0, goals=0, goals_met=0, violations=0,
                  staff_checks=0, staff_right=0)
    by_category = defaultdict(lambda: [0, 0])
    latency, spans = [], defaultdict(list)
    with httpx.Client(timeout=90) as client, psycopg.connect(autocommit=True) as db:
        for conv in cases:
            if only and conv["id"] not in only:
                continue
            made = client.post(BASE + "/api/calls", json={"language": conv["language"], "device": uuid.uuid4().hex})
            made.raise_for_status()
            call = made.json()["call"]
            ok = True
            for n, turn in enumerate(conv["turns"], 1):
                began = time.monotonic()
                res = client.post(BASE + "/internal/turn", headers=TOKEN, json={
                    "call_id": call, "turn_id": str(uuid.uuid4()), "text": turn["text"], "bilingual": True})
                ms = round((time.monotonic() - began) * 1000)
                body = res.json() if res.headers.get("content-type", "").startswith("application/json") else {}
                reply = body.get("reply", "") if res.status_code == 200 else f"HTTP {res.status_code}"
                row = db.execute("SELECT dialogue, decided_by, ms FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                 (call,)).fetchone()
                dialogue = (row[0] if row else None) or {}
                staff = bool(db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (call,)).fetchone())
                met = [bool(re.search(p, reply, re.I | re.S)) for p in turn.get("expect", [])]
                violated = [p for p in turn.get("forbid", []) if re.search(p, reply, re.I | re.S)]
                problems = [f"missing /{p}/" for p, hit in zip(turn.get("expect", []), met) if not hit]
                problems += [f"forbidden /{p}/" for p in violated]
                if "staff" in turn:
                    totals["staff_checks"] += 1
                    if bool(turn["staff"]) == staff:
                        totals["staff_right"] += 1
                    else:
                        problems.append("no staff handoff" if turn["staff"] else "unexpected staff handoff")
                passed = not problems
                ok &= passed
                totals["turns"] += 1
                totals["turns_passed"] += passed
                totals["goals"] += len(met)
                totals["goals_met"] += sum(met)
                totals["violations"] += len(violated)
                category = conv.get("category", "dev")
                by_category[category][0] += 1
                by_category[category][1] += passed
                latency.append(ms)
                runtime = dialogue.get("runtime") or {}
                for span in runtime.get("spans") or []:
                    spans[span["name"]].append(span["ms"])
                print(json.dumps({
                    "conv": conv["id"], "turn": n, "category": category, "text": turn["text"], "reply": reply,
                    "pass": passed, "problems": problems, "ms": ms, "server_ms": row[2] if row else None,
                    "staff": staff, "decided_by": row[1] if row else None,
                    "orchestrator": dialogue.get("orchestrator"), "interpreter": dialogue.get("interpreter"),
                    "plan": dialogue.get("plan"), "screen": dialogue.get("screen"),
                    "author": (dialogue.get("delivery") or {}).get("author") or dialogue.get("author"),
                    "spans": [(s["name"], s["ms"], s.get("status")) for s in runtime.get("spans") or []],
                    "model": [(t.get("purpose"), t.get("ms"), t.get("outcome")) for t in dialogue.get("dispatch") or []
                              if isinstance(t, dict)]}, ensure_ascii=False), flush=True)
            client.post(f"{BASE}/api/calls/{call}/end", json={"secret": made.json()["close_secret"]})
            totals["convs"] += 1
            totals["convs_passed"] += ok
    print(json.dumps({"summary": totals,
                      "categories": {k: {"turns": v[0], "passed": v[1]} for k, v in sorted(by_category.items())},
                      "api_ms": {q: percentile(latency, s) for q, s in
                                 (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99))} | {"max": max(latency, default=None),
                                                                                              "n": len(latency)},
                      "spans_ms": {k: {"n": len(v), "p50": percentile(v, .5), "p95": percentile(v, .95)}
                                   for k, v in sorted(spans.items())}}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], set(sys.argv[2:]))
