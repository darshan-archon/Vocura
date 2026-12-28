"""Operator-supervised, consented adult volunteers only. Local PCM WAV, no network.
Example: python -B tests/v3_volunteers.py selftest
See docs/VOCURA_3_VOICE_EVALUATION.md before collecting anything.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import secrets
import statistics
import subprocess
import unicodedata
import wave

STAGES = ("speech_end","asr_final","screen_done","decision_start","dispatch","first_token",
          "generation_done","tts_start","first_generated","published","received","audible","completed")
PROMPTS = [
    ("en", "May I see Dr Anil Rao next Monday, actually make that Friday morning?", {"doctor":"Dr Anil Rao","date":"Friday"}),
    ("hi", "नेत्र रोग विभाग का समय बता दीजिए।", {"department":"नेत्र रोग विभाग"}),
    ("mixed", "Mujhe Friday ko General Medicine mein appointment chahiye.", {"date":"Friday","department":"General Medicine"}),
    ("en", "One moment. I need to check my diary.", {}),
    ("hi", "अभी नहीं।", {}),
    ("mixed", "Nahi, eleven thirty, 11:30 nahi, 12:30.", {"number":"12:30"}),
    ("hi", "सोमवार को सुबह, या फिर...", {"date":"सोमवार"}),
    ("mixed", "Main English mein bolun? Is there a lift?", {}),
]


def normalize(s):
    s = unicodedata.normalize("NFC",s.casefold())
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s).split())


def distance(ref, hyp):
    # Stable tie order substitution, deletion, insertion. Do not normalize away script changes.
    prev = [(j,0,0,j) for j in range(len(hyp)+1)]
    for i,a in enumerate(ref,1):
        row = [(i,0,i,0)]
        for j,b in enumerate(hyp,1):
            if a==b:
                row.append(prev[j-1])
            else:
                def inc(t,k):
                    return (t[0]+1,*(t[n]+int(n==k) for n in (1,2,3)))
                row.append(min([inc(prev[j-1],1),inc(prev[j],2),inc(row[-1],3)],key=lambda t:t[0]))
        prev=row
    return prev[-1]


def score(items, outputs):
    stats=defaultdict(Counter)
    times=defaultdict(list)
    for row in items:
        if row["id"] not in outputs:
            continue
        pred=outputs[row["id"]]
        ref,hyp=map(normalize,(row["reference"],pred["hypothesis"]))
        if not ref:
            raise ValueError("Independent reference required")
        for key in (row["language"],row["language"]+"/"+row["condition"]):
            c=stats[key]
            e,s,d,i=distance(ref.split(),hyp.split())
            c.update(n=1,errors=e,substitutions=s,deletions=d,insertions=i,empty=int(not hyp),
                     words=len(ref.split()),chars=len(ref),char_errors=distance(ref,hyp)[0])
            if pred.get("language") is not None:
                c.update(lid_scored=1,lid_correct=int(pred["language"]==row["language"]))
            for entity,value in row["entities"].items():
                c[entity+"_total"]+=1
                c[entity+"_match"]+=int(" "+normalize(value)+" " in " "+hyp+" ")
            # Optional observer timestamps from one monotonic clock. No guessed audible marker.
            trace=pred.get("trace_ms",{})
            a,b=trace.get("speech_end"),trace.get("audible")
            if a is not None and b is not None:
                if not 0<=a<=b or not math.isfinite(b):
                    raise ValueError("Invalid timing")
                times[key].append(b-a)
    results={}
    for key,c in stats.items():
        t=sorted(times[key])
        results[key]=dict(c,wer=c["errors"]/c["words"],cer=c["char_errors"]/c["chars"],
            audible_ms=dict(n=len(t),median=statistics.median(t),p90=t[math.ceil(.9*len(t))-1],
                p95=t[math.ceil(.95*len(t))-1],maximum=max(t)) if t else None)
    return results


def test():
    assert normalize("  हिन्दी? ")=="हिन्दी"
    assert distance(["x","y"],["z","y","w"])==(2,1,0,1)
    assert distance(["x","y"],["y"])==(1,0,1,0)
    r=score([{"id":"u","language":"mixed","condition":"quiet","reference":"एक test 19","entities":{"number":"19"}}],
            {"u":{"hypothesis":"एक test 90","trace_ms":{"speech_end":2,"audible":32}}})["mixed"]
    assert r["wer"]==1/3 and not r["number_match"] and r["audible_ms"]["median"]==30
    print("PASS synthetic scoring, no recording")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("init","decode","score","erase","selftest"))
    parser.add_argument("--vault",type=Path)
    parser.add_argument("--id")
    parser.add_argument("--adult-recording-consent",action="store_true")
    args=parser.parse_args()
    if args.action=="selftest":
        return test()
    if not args.vault or not args.vault.is_absolute() or not args.vault.is_dir():
        raise SystemExit("Use an existing private encrypted local directory outside the repository")
    root=args.vault.resolve(strict=True)
    if Path(__file__).resolve().parents[1] in (root,*root.parents) or str(root).startswith("\\\\"):
        raise SystemExit("Do not use repository or network storage")
    new=args.action=="init"
    pid=secrets.token_hex(8) if new else args.id or ""
    if not re.fullmatch("[0-9a-f]{16}",pid):
        raise SystemExit("Invalid volunteer ID")
    folder=root/pid
    if folder.resolve()!=folder or folder.is_symlink():
        raise SystemExit("No redirection allowed")
    def write(name,value):
        with (folder/name).open("x",encoding="utf8") as file:
            json.dump(value,file,ensure_ascii=False,indent=2)
    def read(name):
        return json.loads((folder/name).read_text("utf8"))
    now=datetime.now(timezone.utc)
    if new:
        if not args.adult_recording_consent:
            raise SystemExit("NOT RUN: recording consent required")
        folder.mkdir(mode=0o700)
        write("consent.json",dict(id=pid,adult_opt_in=True,expires=(now+timedelta(days=7)).isoformat()))
        write("reference.json",[dict(id=f"u{i:02d}",language=lang,prompt=text,reference="",entities=fields,
                                    condition="quiet") for i,(lang,text,fields) in enumerate(PROMPTS)])
        print("Session ID",pid)
        return
    if not folder.is_dir() or any(p.is_symlink() or not p.is_file() or p.resolve().parent!=folder for p in folder.iterdir()):
        raise SystemExit("Unexpected directory contents")
    consent=read("consent.json")
    # Withdrawal may already have cleared consent. Check the folder ID
    # for deletion, but never require new recording consent to erase data.
    if consent.get("id")!=pid or (args.action!="erase" and consent.get("adult_opt_in") is not True):
        raise SystemExit("Consent record missing")
    if args.action=="erase":
        files=list(folder.iterdir())
        if not all(re.fullmatch(r"(?:consent|reference|output|result)\.json|u[0-9]{2}\.wav",p.name) for p in files):
            raise SystemExit("Unrecognized file, manual review required")
        for p in sorted(files,key=lambda p:p.name=="consent.json"):
            p.unlink()
        folder.rmdir()
        return
    if datetime.fromisoformat(consent["expires"])<=now:
        raise SystemExit("Expired. Erase session.")
    items=read("reference.json")
    if args.action=="decode":
        ids=[]
        for row in items:
            uid=row["id"]
            if not re.fullmatch(r"u[0-9]{2}",uid) or uid in ids:
                raise ValueError("Invalid utterance ID")
            path=folder/(uid+".wav")
            if path.is_file():
                with wave.open(str(path),"rb") as clip:
                    if clip.getparams()[:3]!=(1,2,16000) or not 1<=clip.getnframes()<=30*16000:
                        raise ValueError("Use 16 kHz mono signed PCM16, at most 30 seconds")
                if not row["reference"].strip():
                    raise ValueError("Write the verbatim reference before decoding")
                ids.append(uid)
        if not ids:
            raise SystemExit("NOT RUN: no approved files")
        source=subprocess.check_output(["docker","inspect","vocura-voice-1","--format",
            '{{range .Mounts}}{{if eq .Destination "/models"}}{{.Source}}{{end}}{{end}}'],text=True).strip()
        if not source:
            raise SystemExit("No local models")
        args=["docker","run","--pull=never","--rm","--log-driver=none","--network","none",
            "-v",source+":/models:ro","-v",str(Path(__file__).resolve().parents[1]/"services/voice")+":/app:ro",
            "-w","/app","-e","STT_PROVIDER=local","-e","SPEECH_MODELS=/models",
            "-e","LOCAL_HINDI_MODEL=indic","-e","HF_HUB_OFFLINE=1"]
        for uid in ids:
            args.extend(["-v",str(folder/(uid+".wav"))+":/"+uid+".wav:ro"])
        result=subprocess.run([*args,"-i","vocura-voice:latest","python","-B","-",*ids],
                              input=DECODER.encode(),capture_output=True,timeout=300)
        if result.returncode:
            raise SystemExit("Local decoder failed. Audio and logs withheld.")
        write("output.json",json.loads(result.stdout.splitlines()[-1]))
    else:
        write("result.json",score(items,read("output.json")))


DECODER="""
import asyncio,json,sys,time,wave
from livekit import rtc
from local_speech import LocalRecognizer,load_models
async def run():
    rec=LocalRecognizer("en-IN",load_models()[0])
    outputs={}
    for uid in sys.argv[1:]:
        with wave.open("/"+uid+".wav","rb") as clip:
            data=clip.readframes(clip.getnframes())
        frame=rtc.AudioFrame(data,16000,1,len(data)//2)
        start=time.perf_counter()
        event=await rec.recognize([frame])
        outputs[uid]=dict(hypothesis=event.alternatives[0].text if event.alternatives else "",
                          decode_ms=round(1000*(time.perf_counter()-start)),language=None)
    print(json.dumps(outputs))
asyncio.run(run())
"""


if __name__=="__main__":
    main()
