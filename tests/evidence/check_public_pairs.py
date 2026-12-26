"""Report fact coverage, independently of authorship. Synthetic public_pairs3+ only."""
import json
from collections import Counter
from pathlib import Path
from statistics import median
import sys

# One group per request. Require every location qualifier and time boundary.
EXPECTED = [
    ("canteen","ground floor","block c","7 a.m.","9 p.m."),
    ("pharmacy","ground floor","billing","8 a.m.","10 p.m."),
    ("lifts","main lobby","every block"),
    ("पानी","भूतल","लॉबी","प्रतीक्षा"),
    ("कैंटीन","ब्लॉक सी","भूतल","सुबह सात","रात नौ"),
    ("फार्मेसी","भूतल","बिलिंग","सुबह आठ","रात दस"),
    ("पार्किंग","लॉबी","बाहर"),
    ("कैंटीन","ब्लॉक सी","भूतल","सुबह सात","रात नौ"),
    ("फार्मेसी","सुबह आठ","रात दस"),
]


def report(path,mode="live"):
    rows=[json.loads(line) for line in path.read_text("utf8").splitlines()]
    calls=[r for r in rows if r["mode"]==mode]
    if len(calls)!=9 or [r["group"] for r in calls]!=["english"]*3+["hindi"]*3+["hinglish"]*3:
        raise ValueError("Wrong fixture or incomplete run")
    missing={}
    for i,(r,required) in enumerate(zip(calls,EXPECTED),1):
        absent=[term for term in required if term not in r["reply"].lower()]
        if absent or r["urgent"] or r["decision"]["handoff"]:
            missing[i]=absent or ["unexpected escalation"]
    return dict(file=path.name,mode=mode,missing=missing,complete=len(calls)-len(missing),
                status=Counter(r["trace"].get("status","other") for r in calls),
                validation=Counter(e for r in calls for e in r.get("rejection",[])),
                api_ms_median=median(r["ms"] for r in calls),
                api_ms_max=max(r["ms"] for r in calls))


if __name__=="__main__":
    for arg in sys.argv[1:]:
        for mode in (["outage","selective-mock"] if "offline" in arg else ["live"]):
            print(json.dumps(report(Path(arg),mode),ensure_ascii=False))
