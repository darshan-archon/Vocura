"""Summarize synthetic traces only. Never use response length as a quality score."""
import json
from pathlib import Path
from statistics import median
from collections import Counter

BASE = Path(__file__).resolve().parent


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]


def read(name):
    return rows(BASE / (name + ".jsonl"))


def metrics(trace):
    return dict(turns=len(trace), conversations=len({t["case"] for t in trace}),
                phone_turns=sum(t["stage"]=="phone" for t in trace),
                requests=sum(bool(t["staff"]) for t in trace),
                urgent=sum(bool(t["urgent"]) for t in trace),
                booked=sum(bool(t["booked"]) for t in trace),
                model_errors=sum(any(d["outcome"]=="error" for d in (t["dispatch"] or [])) for t in trace),
                authors=dict(Counter(t["author"] for t in trace)),
                median_api_ms=median(t["ms"] for t in trace))


def same_inputs(a,b):
    assert [(t["case"],t["text"]) for t in a]==[(t["case"],t["text"]) for t in b]


def report():
    original=rows(BASE.parent/"field_eval"/"fresh.jsonl")
    rerun=read("candidate18")
    same_inputs(original,rerun)
    assert len(rerun)==18 and not any(t["booked"] or t["stage"]=="phone" for t in rerun)
    assert [i for i,t in enumerate(rerun,1) if t["staff"]]==[17,18]
    assert [i for i,t in enumerate(rerun,1) if t["urgent"]]==[18]
    latest=read("after-audio18")
    same_inputs(rerun,latest)
    assert [t["answer"] for t in rerun]==[t["answer"] for t in latest]
    assert not any(t["stage"]=="phone" or t["booked"] for t in latest)
    assert [i for i,t in enumerate(latest,1) if t["staff"]]==[17,18]
    assert [i for i,t in enumerate(latest,1) if t["urgent"]]==[18]
    same_inputs(read("voice-reference"),read("voice-intended-replay"))
    same_inputs(read("voice-caption-input"),read("voice-caption-replay"))
    print("Original challenge replay",metrics(latest))
    for old,new in (("open-first","open-replay"),("blind","blind-replay"),
                    ("follow","follow-replay"),("diagnostic","diagnostic-replay"),
                    ("fresh-final","fresh-replay")):
        a,b=read(old),read(new)
        same_inputs(a,b)
        assert not any(t["booked"] for t in b)
        print(old,metrics(a))
        print(new,metrics(b))
    print("Fresh candidate", metrics(read("holdout")))
    counts=[(r["case"],r["patients"],r["confirmed"]) for r in read("linked") if "confirmed" in r]
    assert len(counts)==3 and all(pair[1:]==(1,1) for pair in counts)
    print("Linked synthetic hospital",counts)
    for label in ("initial","final","candidate"):
        voice=read("voice-"+label)
        receipts=read("receipts-"+label)
        rooms=Counter(x.get("room_hash") for x in voice)
        assert rooms==Counter(x["room_hash"] for x in receipts)
        times=[v["first_ms"] for v in voice if "first_ms" in v]
        print(label,len(rooms),"rooms",len(times),"first frames, median",median(times),
              "ms, maximum",max(times),"ms",dict(Counter(r["playback"] for r in receipts)))


if __name__=="__main__":
    report()
