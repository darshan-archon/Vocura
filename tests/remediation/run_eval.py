"""Run scenarios.json through the real /internal/turn entry point of an isolated API (inside its container).

Usage (from the host):
    docker cp tests/remediation/. vqeval-api-1:/eval
    docker exec vqeval-api-1 python -B /eval/run_eval.py /eval/scenarios.json > out.jsonl

Prints one JSON line per turn and a summary line. Synthetic callers only; no real patient data.
"""
import json, os, re, sys, time, uuid

import httpx
import psycopg

BASE = "http://127.0.0.1:8000"
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}


def check(turn, reply, staff):
    problems = []
    for pattern in turn.get("expect", []):
        if not re.search(pattern, reply, re.I | re.S):
            problems.append("missing /" + pattern + "/")
    for pattern in turn.get("forbid", []):
        if re.search(pattern, reply, re.I | re.S):
            problems.append("forbidden /" + pattern + "/")
    wanted = turn.get("staff")
    if wanted is True and not staff:
        problems.append("no staff handoff")
    if wanted is False and staff:
        problems.append("unexpected staff handoff")
    return problems


def main(path):
    cases = json.load(open(path, encoding="utf-8"))["conversations"]
    only = set(sys.argv[2:])
    totals = {"turns": 0, "passed": 0, "convs": 0, "convs_passed": 0, "ms": []}
    with httpx.Client(timeout=60) as client, psycopg.connect(autocommit=True) as db:
        for conv in cases:
            if only and conv["id"] not in only:
                continue
            made = client.post(BASE + "/api/calls", json={"language": conv["language"], "device": uuid.uuid4().hex})
            made.raise_for_status()
            call = made.json()["call"]
            ok_conv = True
            for n, turn in enumerate(conv["turns"], 1):
                began = time.monotonic()
                res = client.post(BASE + "/internal/turn", headers=TOKEN, json={
                    "call_id": call, "turn_id": str(uuid.uuid4()), "text": turn["text"], "bilingual": True})
                ms = round((time.monotonic() - began) * 1000)
                body = res.json() if res.headers.get("content-type", "").startswith("application/json") else {}
                reply = body.get("reply", "") if res.status_code == 200 else f"HTTP {res.status_code}"
                meta = db.execute("SELECT dialogue, decided_by FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                  (call,)).fetchone()
                dialogue = (meta[0] if meta else None) or {}
                staff = bool(db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (call,)).fetchone())
                stage = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
                problems = check(turn, reply, staff)
                ok_conv &= not problems
                totals["turns"] += 1
                totals["passed"] += not problems
                totals["ms"].append(ms)
                print(json.dumps({"conv": conv["id"], "turn": n, "tag": conv["tag"], "text": turn["text"], "reply": reply,
                                  "pass": not problems, "problems": problems, "ms": ms, "staff": staff,
                                  "stage": stage[0] if stage else None, "decided_by": meta[1] if meta else None,
                                  "author": (dialogue.get("delivery") or {}).get("author") or dialogue.get("author"),
                                  "mode": dialogue.get("mode"),
                                  "model": [(t.get("purpose"), t.get("ms"), t.get("outcome")) for t in dialogue.get("timings", [])
                                            if isinstance(t, dict)]},
                                 ensure_ascii=False), flush=True)
            # Hang up, so finished test calls don't fill every line (the API answers 429 at capacity).
            client.post(f"{BASE}/api/calls/{call}/end", json={"secret": made.json()["close_secret"]})
            totals["convs"] += 1
            totals["convs_passed"] += ok_conv
    ms = sorted(totals.pop("ms"))
    pick = lambda q: ms[min(len(ms) - 1, int(q * len(ms)))] if ms else None
    print(json.dumps({"summary": totals, "api_ms": {"p50": pick(.5), "p90": pick(.9), "p95": pick(.95), "max": ms[-1] if ms else None}}))


if __name__ == "__main__":
    main(sys.argv[1])
