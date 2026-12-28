"""Recompute summary metrics from the preserved synthetic lab files.

Run from the repository root with python -B -X utf8 tests/evidence/authority_metrics.py
Only synthetic text cases, no service connections, no changes to evidence.
"""
from pathlib import Path
from statistics import median
from math import ceil
import sys
import json

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from v3_blind import evaluate


def percentiles(values):
    times = sorted(v for v in values if v is not None)
    if not times:
        return None
    return dict(n=len(times),p50=median(times),p95=times[ceil(len(times)*.95)-1],
                p99=times[ceil(len(times)*.99)-1],maximum=times[-1])


def span(rows, name):
    if not any(s["name"]==name for r in rows for s in r.get("spans") or []):
        return None
    return percentiles(sum(s["ms"] for s in r["spans"] if s["name"] == name)
                       for r in rows if r.get("spans") is not None)


def stats(rows, calls):
    return dict(n=len(rows),api_ms=percentiles(r["ms"] for r in rows),
        routine_api_ms=percentiles(r["ms"] for r in rows if not r["urgent"]),
        inference_ms=span(rows,"inference"),queue_ms=span(rows,"model_queue"),
        db_admission_ms=span(rows,"db_admission"),call_lock_ms=span(rows,"call_lock"),
        hospital_ms=percentiles(r["spent"]["hospital"] for r in rows if r.get("spent")),
        validation_ms=span(rows,"plan.validate"),model_calls=calls,
        urgent=sum(bool(r["urgent"]) for r in rows),
        no_text=sum(not (r["reply"] or "").strip() for r in rows),
        http_errors=sum(r.get("status",200)!=200 for r in rows),
        screened_unavailable=sum((r.get("screen") or r.get("trace",[None])[0])=="unavailable" for r in rows),
        screen_errors=sum(bool(r.get("screen_error") or r.get("error")) for r in rows),
        inference_timeouts=(sum(s["status"]=="timeout" for r in rows for s in r.get("spans",[]))
                            if all(r.get("spans") is not None for r in rows) else None))


def read(file):
    return json.loads((ROOT/file).read_text(encoding="utf8"))


def cohort(name):
    path=ROOT/(name+".jsonl")
    rows=[json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    check=evaluate(name[0],path)
    assert read(name+"_scores.json")==check,name
    assert len(check["checks"])==len(rows)
    mismatches=[(r["id"],r["turn"]) for r in check["checks"]
                if "urgent" in r["expected"] and r["expected"]["urgent"] != bool(r["actual"]["urgent"])]
    return dict(id=name,sha256=check["sha256"],score=check["summaries"]["all"],
                failed=[[c["id"],c["turn"]] for c in check["checks"] if c["failed"]],
                urgency_differences=mismatches,metrics=stats(rows,sum(r["dispatches"] for r in rows)),
                receipt_checks=[[r["blind_id"],r["receipt_check"],r["booked"],r["hospital_active"],r["allocation"]]
                              for r in rows if r.get("receipt_check")])


if __name__=="__main__":
    if sys.argv[1:]==["--final"]:
        print(json.dumps(dict(cohorts=[cohort(n+"_final_decision") for n in "DEFGHIJK"]),
                         ensure_ascii=False,indent=2))
        raise SystemExit
    result=dict(cohorts=[cohort(n+"_authority") for n in "DEFGHIJ"]+[cohort("K")])
    for mode in ["context_burst","authority_burst","context_sustained","authority_sustained"]:
        stages=read(mode+".json")
        if mode.endswith("sustained"):
            result[mode]=stats([r for stage in stages for r in stage["rows"]],sum(s["dispatches"] for s in stages))
        else:
            result[mode]=[stats(s["rows"],s["dispatches"]) for s in stages]
    print(json.dumps(result,ensure_ascii=False,indent=2))
