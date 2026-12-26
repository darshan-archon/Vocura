"""Report component timings and synthetic outcomes. No network and no new inferences."""
import collections
import json
import math
from pathlib import Path
import statistics
import sys


def stats(values):
    samples = sorted(values)
    return {"count": len(samples), "p50": round(statistics.median(samples), 3),
            "p95": samples[math.ceil(len(samples) * .95)-1], "max": samples[-1]}


def summarize(rows):
    if "accepted" in rows[0]:
        return {**{key: stats([r[key] for r in rows]) for key in ("total_ms","network_ms","validation_ms")},
                "accepted":sum(r["accepted"] for r in rows),
                "timeouts":sum(r["status"]=="timeout" for r in rows),
                "errors":sum(r["status"] not in {"answer","abstain"} for r in rows),
                "tokens":sum(r["tokens"] or 0 for r in rows)}
    by_case = collections.defaultdict(list)
    for row in rows:
        by_case[row["case"]].append(row)
    model = [m for r in rows for m in r["model_calls"]]
    return {"api_ms":stats([r["ms"] for r in rows]),
            "local_requests":len(model), "local_failures":sum(m["failed"] for m in model),
            "local_output_tokens":sum(m["tokens"] or 0 for m in model),
            "max_dispatches":max(r["dispatches"]+r["provider_attempts"] for r in rows)
                if all("provider_attempts" in r for r in rows) else None,
            "approved_mock":sum(r.get("general_result")=="answer" for r in rows),
            "urgent_cases":[k for k,v in by_case.items() if any(r["urgent"] for r in v)],
            "staff_cases":{k:v[-1]["trace"][4] for k,v in by_case.items() if v[-1]["trace"][4]},
            "empty_replies":sum(not r["reply"] for r in rows),
            "active_bookings_at_end":sum(v[-1]["booked"] for v in by_case.values())}


if __name__=="__main__":
    groups = collections.defaultdict(list)
    file = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("v3_followup.jsonl")
    for line in file.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        name = row.get("run","replay")
        if row.get("provider_mode"):
            name += "-" + row["provider_mode"]
        groups[name].append(row)
    print(json.dumps({k:summarize(v) for k,v in groups.items()},indent=2,ensure_ascii=False))
