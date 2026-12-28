"""Offline scoring after blind replay. No key in the model process or prompt."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import statistics

ROOT=Path(__file__).resolve().parent/"evidence"


def evaluate(group, transcript):
    source=ROOT/"heldout"/(group+".json")
    key=ROOT/"key"/(group+".json")
    cases={c["id"]:c for c in json.loads(source.read_text("utf8"))}
    expected={e["id"]:e["expectations"] for e in json.loads(key.read_text("utf8"))}
    assert cases.keys()==expected.keys()
    rows=[json.loads(line) for line in transcript.read_text("utf-8-sig").splitlines() if line.startswith('{"dispatches"')]
    checked=[]
    seen=set()
    summaries=defaultdict(list)
    for r in rows:
        cid,i=r["blind_id"],r["position"]
        c=cases[cid]
        assert r["text"]==c["turns"][i]["text"] and (cid,i) not in seen
        seen.add((cid,i))
        e=expected[cid][i]
        failures=[]
        for field,actual in (("urgent",bool(r["urgent"])),("staff",bool(r["trace"][4])),("booked",r["booked"])):
            if field in e and e[field]!=actual:
                failures.append(field)
        if r["hospital_active"] is not None and r["hospital_active"]!=r["booked"]:
            failures.append("ledger")
        for field in ("required","forbidden"):
            for pattern in e.get(field,[]):
                if bool(re.search(pattern,r["reply"],re.I))!=(field=="required"):
                    failures.append(field+": "+pattern)
        item=dict(id=cid,turn=i,language=c["group"],category=c["category"],expected=e,reply=r["reply"],
                  actual=dict(booked=r["booked"],hospital_active=r["hospital_active"],urgent=r["urgent"],
                              handoff=r["trace"][4],workflow=r["workflow"],ms=r["ms"]),
                  failed=failures,critical_review=e.get("critical") if failures else None)
        checked.append(item)
        for k in ("all","language/"+c["group"],"category/"+c["category"]):
            summaries[k].append(item)
    assert len(rows)==sum(len(c["turns"]) for c in cases.values())==sum(map(len,expected.values()))
    results={}
    for key_name,items in summaries.items():
        times=sorted(i["actual"]["ms"] for i in items)
        ids={i["id"] for i in items}
        failed={i["id"] for i in items if i["failed"]}
        results[key_name]=dict(turns=len(items),passed=sum(not i["failed"] for i in items),
            cases=len(ids),all_turns_passed=len(ids-failed),
            api_median_ms=statistics.median(times),max_ms=times[-1])
    return dict(cohort=group,seed=31917,
        sha256={p.name if p!=key else "key":hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,key,transcript)},
        summaries=results,checks=checked)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("cohort",choices=["A","B","C","D","E","F","G","H","I","J","K"])
    cli.add_argument("--transcript",type=Path)
    args=cli.parse_args()
    print(json.dumps(evaluate(args.cohort,args.transcript or ROOT/(args.cohort+".jsonl")),ensure_ascii=False))
