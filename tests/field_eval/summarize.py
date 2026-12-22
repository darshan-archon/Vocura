"""Recompute synthetic counts without averaging over different builds, rooms or failure modes."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import json
import math

HERE=Path(__file__).resolve().parent

def rows(name):
    return [json.loads(l) for l in (HERE/(name+".jsonl")).read_text(encoding="utf-8-sig").splitlines()]

def distribution(vals):
    x=sorted(v for v in vals if isinstance(v,(int,float)))
    if not x:
        return {"n":0}
    d={"n":len(x),"median":median(x),"max":max(x)}
    if len(x)>=20:
        d.update(p90=x[math.ceil(.90*len(x))-1],p95=x[math.ceil(.95*len(x))-1])
    return d

def rooms(name):
    records=rows(name)
    ok=[r for r in records if "error" not in r]
    return dict(attempted_rooms=len({(r["trial"],r["group"]) for r in records}),
                error_rows=sum("error" in r for r in records),answered=len(ok),
                holds=sum(r["hold"] for r in ok),recordings=len({r["pcm"] for r in ok}),
                first_ms=distribution(r.get("first_ms") for r in ok))

def timing(name):
    receipts=rows(name)
    return dict(playback=Counter(r.get("playback","missing") for r in receipts),
                authors=Counter(r.get("author","missing") for r in receipts),
                api_ms=distribution(r.get("api_ms") for r in receipts),
                **{key:distribution(r.get("media",{}).get(key) for r in receipts)
                   for key in ("vad_ms","endpoint_ms","stt_ms","first_pcm_ms","send_ms","playout_ms")},
                **{name:distribution(s["ms"] for r in receipts for s in r.get("runtime",{}).get("spans",[])
                                      if s["name"]==name) for name in ("model_queue","inference","public_read")})

def run():
    prev,now=rows("baseline"),rows("candidate")
    assert [(r["case"],r["text"]) for r in prev]==[(r["case"],r["text"]) for r in now]
    assert rows("receiptsB")==rows("rollback-data")==rows("rollforward-data")
    for name in ("baseline","candidate","unseen","replay","fresh"):
        a=rows(name)
        print(name,len(a),"staff",sum(r["staff"] for r in a),"urgent",sum(r["urgent"] for r in a),
              "ms",distribution(r["ms"] for r in a),"calls to model",sum(len(r["dispatch"] or []) for r in a))
    for name in ("rtc","observed","repair","final","series"):
        if not (HERE/(name+".jsonl")).exists():
            continue
        print(name,rooms(name))
    for name in ("delivery","series-receipts"):
        if (HERE/(name+".jsonl")).exists():
            print(name,timing(name))
    for n in (1,2,3,5):
        a=[r for r in rows("burst") if r["n"]==n]
        print("API",n,distribution(r.get("ms") for r in a),
              "errors",sum("error" in r for r in a),"urgent",[r["ms"] for r in a if r.get("urgent")])
    if (HERE/"series.jsonl").exists() and (HERE/"series-receipts.jsonl").exists():
        by_pcm=defaultdict(list)
        responses=defaultdict(list)
        for row in rows("series-receipts"):
            responses[row["room_hash"]].append(row)
        for r in rows("series"):
            if "error" not in r:
                by_pcm[r["pcm"]].append(r)
        for _,pair in by_pcm.items():
            if len(pair)!=2:
                print("incomplete",pair[0]["ref"])
                continue
            a,b=pair
            transcript=[responses[x["room_hash"]][x["index"]].get("said")
                        if len(responses[x["room_hash"]])==4 else None for x in pair]
            print(a["group"],a["index"],"same stored words",
                  transcript[0]==transcript[1] if all(transcript) and "(phone number)" not in transcript else None,
                  "same caption",a["caption"].strip()==b["caption"].strip(),a["first_ms"],b["first_ms"])
    if (HERE/"stage-stats.jsonl").exists():
        stats=[svc for row in rows("stage-stats") for svc in row["services"] if svc["service"]=="voice"]
        print("voice samples",{k:distribution(x[k] for x in stats) for k in ("used_mib","cpu_pct")})

if __name__=="__main__":
    run()
