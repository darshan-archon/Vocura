"""Bounded synthetic comparison. Offline by default. No patient input or app volumes."""
from contextlib import ExitStack
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

QUESTIONS = [
    ("en-IN","What is the consultation fee?","consultation_fee",["500","after"]),
    ("en-IN","When does the eye department open?","department_eye",["friday","9","5"]),
    ("hi-IN","कैंटीन कहाँ है?","canteen",["ब्लॉक","भूतल"]),
    ("en-IN","Can I pay by UPI?","payment_methods",["upi"]),
]


def inside(mode):
    if not (os.getenv("PGHOST")=="db" and os.environ["PGDATABASE"].startswith("synthetic_v3_")):
        raise SystemExit("Synthetic DB required")
    import httpx
    import psycopg
    from fastapi.testclient import TestClient
    from uuid import uuid4
    import main, model_gate, hospital_link, restricted_groq as groq
    from provider_budget import Budget
    from hospital_fake import Hospital
    from test_model_router import fixture

    hospital=Hospital()
    hospital.enabled=True
    hospital_link.transport=hospital.transport
    def local(body,timeout,verify,work):
        print("OLLAMA "+json.dumps(body),flush=True)
        answer=json.loads(input())
        if "message" not in answer:
            raise httpx.ReadTimeout("Model unavailable")
        return httpx.Response(200,json=answer,request=httpx.Request("POST","http://localhost/api/chat"))
    model_gate.post=local
    real=mode=="live"
    if real:
        os.environ["GROQ_API_KEY"]=input().strip()
    with TestClient(main.app) as client, psycopg.connect(autocommit=True) as db:
        hospital_link.step(full=True)
        provider=None
        if real:
            provider=main.app.state.groq
            if not provider or provider.simulated or provider.config.model!=groq.MODELS[0]:
                raise SystemExit("Live configuration unavailable")
        elif mode!="local":
            def respond(req):
                if os.getenv("VOCURA_GROQ_DIALOGUE")=="1" and mode!="outage":
                    import dialogue_trial
                    return dialogue_trial.fixture(req)
                return httpx.Response(503) if mode=="outage" else fixture(req)
            cfg=groq.Config(str(uuid4()),policy="fallback" if mode=="fallback" else "selective",requests=9 if os.getenv("VOCURA_GROQ_DIALOGUE")=="1" else 4)
            provider=groq.Provider(cfg,transport=httpx.MockTransport(respond),budget=Budget.load(cfg))
            main.app.state.groq=provider
        dialogue=os.getenv("VOCURA_GROQ_DIALOGUE")=="1"
        if dialogue:
            import dialogue_trial
            dialogue_trial.exercise(client,db,hospital,provider,mode)
            if provider and not real:
                client.portal.call(provider.close)
            return
        for lang,text,topic,facts in QUESTIONS:
            opened=client.post("/api/calls",json={"language":lang,"device":str(uuid4())}).raise_for_status().json()
            call=opened["call"]
            headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]}
            epoch=client.post(f"/internal/calls/{call}/owner",headers=headers).raise_for_status().json()["epoch"]
            uid=str(uuid4())
            start=time.monotonic()
            ans=client.post("/internal/turn",headers=headers,json=dict(call_id=call,turn_id=uid,
                            owner_epoch=epoch,text=text,bilingual=True)).raise_for_status().json()
            elapsed=round(1000*(time.monotonic()-start))
            meta=db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(uid,)).fetchone()[0]
            if hospital.writes or db.execute("SELECT count(*) FROM bookings").fetchone()[0]:
                raise RuntimeError("Unexpected transaction")
            trace=meta.get("provider_trace") or {}
            good=bool(ans["reply"]) and not ans.get("triage") and all(x in ans["reply"].lower() for x in facts)
            usage=provider.budget.status() if provider else {}
            if isinstance(usage.get("last_live_answer"),datetime):
                usage["last_live_answer"]=usage["last_live_answer"].isoformat()
            print("SAMPLE "+json.dumps(dict(mode=mode,question=text,language=lang,topic=topic,
                response=ans["reply"],fact_check=good,subject_match=topic in (meta.get("topics") or []),
                decision=meta.get("decision"),ms=elapsed,eligible=meta.get("provider_eligible"),
                trace=trace,route=meta.get("route_reason"),usage=usage),default=int),flush=True)
            if real and (not trace.get("validated") or trace.get("http")!=200 or not good):
                raise SystemExit("First unvalidated live turn. No automatic retry.")
        if provider and not real:
            client.portal.call(provider.close)


def run(target,live,dialogue=False,interactive=False):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import v3_lab as lab
    key=os.environ.pop("GROQ_API_KEY","")
    if not live:
        key=""
    if live and (not key or not all(os.getenv(k)=="1" for k in
            ("VOCURA_GROQ_EGRESS_APPROVED","VOCURA_ROTATED_TEST_KEY","VOCURA_GROQ_LIVE_TEST"))):
        raise SystemExit("Rotated key, egress approval and explicit live opt-in required")
    extended=dialogue and interactive and not live and os.getenv("V3_AUDIO_EXCHANGE")=="1"
    recovery=dialogue and os.getenv("V3_REPLAY_DIALOGUE")=="recovery"
    target_case=os.getenv("V3_REPLAY_DIALOGUE")
    focused=dialogue and target_case in ("provider_recheck","phone_recheck","fee_recheck")
    modes=["local","fallback","outage","selective-mock"]+(["live"] if live else [])
    if dialogue:
        modes=["outage"]+(["live"] if live else ["selective-mock"])
    with target.open("x",encoding="utf8") as out, ExitStack() as stack:
        lab.docker("network","create","--internal",lab.LAB)
        stack.callback(lab.docker,"network","rm",lab.LAB)
        if live:
            lab.docker("network","create",lab.LAB+"-wan")
            stack.callback(lab.docker,"network","rm",lab.LAB+"-wan")
        lab.docker("run","--pull=never","-d","--rm","--network",lab.LAB,"--name",lab.LAB+"-db",
            "--network-alias","db","--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",lab.DB)
        stack.callback(lab.stop,lab.LAB+"-db")
        lab.ready(lab.LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
        audio=dialogue and os.getenv("V3_AUDIO_EXCHANGE")=="1"
        if audio:
            mount=lab.docker("inspect","vocura-voice-1","--format",
                '{{range .Mounts}}{{if eq .Destination "/models"}}{{.Source}}{{end}}{{end}}',
                capture_output=True,text=True).stdout.strip()
            if not mount:
                raise SystemExit("Missing voice models")
            lab.docker("run","--pull=never","-d","--rm","--network",lab.LAB,"--network-alias","media",
                       "--name",lab.LAB+"-media","livekit/livekit-server:v1.13.11","--dev","--bind","0.0.0.0")
            stack.callback(lab.stop,lab.LAB+"-media")
            voice=stack.enter_context(subprocess.Popen(["docker","run","--rm","--pull=never","-i",
                "--network",lab.LAB,"-v",mount+":/models:ro","-v",str(lab.ROOT/"services/voice")+":/app:ro",
                "-w","/app","-e","PYTHONPATH=/app","-e","SPEECH_MODELS=/models","-e","HF_HUB_OFFLINE=1",
                "-e","LOCAL_HINDI_MODEL=indic","-e","STT_PROVIDER=local","-e","OMP_NUM_THREADS=2",
                "-v",str(Path(__file__).resolve().with_name("voice_exchange.py"))+":/speech.py:ro",
                lab.IMAGES["voice"],"python","-Bu","/speech.py"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                text=True,encoding="utf8"))
            if not any(line.strip()=="READY" for line in voice.stdout):
                raise RuntimeError("Speech bridge unavailable")
            modes=modes[-1:]
        for arm in modes:
            env=lab.FIXTURE | lab.OFFLINE | dict(PGDATABASE=lab.database(),VOCURA_MODEL="qwen2.5:3b",
                 VOCURA_LISTEN="model",VOCURA_SPEAK="model",VOCURA_SECOND_LOOK="on",
                 HOSPITAL_API_URL="http://hospital.test",HOSPITAL_API_KEY="test-hospital-key",
                 GROQ_MODEL="openai/gpt-oss-20b",VOCURA_GROQ_MAX_MICRO_USD="2000",
                 VOCURA_GROQ_RESERVE_MICRO_USD="500",VOCURA_GROQ_POLICY="selective",
                 VOCURA_GROQ_REQUEST_LIMIT="4",VOCURA_GROQ_CONCURRENCY="1",VOCURA_GROQ_RPM="4")
            extra=[]
            if dialogue:
                extra=["-v",str(Path(__file__).resolve().with_name("dialogue_trial.py"))+":/dialogue_trial.py:ro"]
                env.update(VOCURA_GROQ_DIALOGUE="1",VOCURA_GROQ_MAX_MICRO_USD="4500",
                           VOCURA_GROQ_REQUEST_LIMIT="9",VOCURA_GROQ_RPM="9")
            if recovery:
                extra+=["-v",str(Path(__file__).resolve().with_name("dialogue_recovery.json"))+":/replay.json:ro"]
                env.update(V3_REPLAY_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1")
            if focused:
                env["V3_PROVIDER_CASE"]=target_case
                extra+=["-v",str(Path(__file__).resolve().with_name("provider_recheck.json"))+":/replay.json:ro"]
                env.update(V3_REPLAY_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1")
            if dialogue and os.getenv("V3_REPLAY_DIALOGUE")=="speech_check":
                extra+=["-v",str(Path(__file__).resolve().with_name("speech_check.json"))+":/replay.json:ro"]
                env.update(V3_REPLAY_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1")
            if dialogue and os.getenv("V3_REPLAY_DIALOGUE") in ("workflow","fresh_booking"):
                fixture_file="dialogue_booking.json" if os.getenv("V3_REPLAY_DIALOGUE")=="workflow" else "dialogue_fresh_booking.json"
                extra+=["-v",str(Path(__file__).resolve().with_name(fixture_file))+":/replay.json:ro"]
                env.update(V3_REPLAY_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1")
            if dialogue and os.getenv("V3_REPLAY_DIALOGUE") in {"1","pairs"}:
                filename="dialogue_pairs.json" if os.getenv("V3_REPLAY_DIALOGUE")=="pairs" else "dialogue_replay.json"
                extra+=["-v",str(Path(__file__).resolve().with_name(filename))+":/replay.json:ro"]
                env["V3_REPLAY_DIALOGUE"]="1"
            if interactive and (arm=="live" or audio):
                env["V3_FRESH_PUBLIC"]="1"
            if extended:
                env.update(V3_EXTENDED="1",VOCURA_GROQ_WORKFLOW="1")
            if audio:
                env["V3_AUDIO_EXCHANGE"]="1"
            if arm=="live":
                extra+=["--network",lab.LAB+"-wan"]
                env.update(VOCURA_GROQ_ENABLED="true",VOCURA_ROTATED_TEST_KEY="1",VOCURA_GROQ_EGRESS_APPROVED="1")
            command=["docker","run","--rm","--pull=never","-i","--network",lab.LAB,*extra,"-v",
                     str(lab.ROOT/"services/api")+":/app:ro","-w","/app","-e","PYTHONPATH=/app",
                     "-v",str(Path(__file__).resolve())+":/compare.py:ro",
                     *(part for k,v in env.items() for part in ("-e",f"{k}={v}")),
                     lab.IMAGES["api"],"python","-Bu","/compare.py","--inside",arm]
            with subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    text=True,encoding="utf8") as proc:
                if arm=="live":
                    proc.stdin.write(key+"\n")
                    proc.stdin.flush()
                count=0
                token_counts=[]
                local_ms=[]
                for line in proc.stdout:
                    if line.startswith("VOICE ") and audio:
                        voice.stdin.write(line[6:])
                        voice.stdin.flush()
                        event=next((r[6:] for r in voice.stdout if r.startswith("AUDIO ")),None)
                        if not event:
                            raise RuntimeError("Audio exchange failed")
                        proc.stdin.write(event)
                        proc.stdin.flush()
                    if line.startswith("CALLER ") and interactive and (arm=="live" or audio):
                        print(line.strip(),flush=True)
                        proc.stdin.write(json.dumps(input())+"\n")
                        proc.stdin.flush()
                    if line.startswith("OLLAMA "):
                        local_start=time.monotonic()
                        data=json.loads(line[7:])
                        if data["model"]!="qwen2.5:3b":
                            raise ValueError("Unexpected model")
                        data.update(stream=False)
                        data.pop("keep_alive",None)
                        req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(data).encode(),
                                                   headers={"Content-Type":"application/json"})
                        try:
                            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=9) as conn:
                                answer=json.load(conn)
                        except OSError:
                            answer={}
                        local_ms.append(round(1000*(time.monotonic()-local_start)))
                        token_counts.append([answer.get("prompt_eval_count"),answer.get("eval_count")])
                        proc.stdin.write(json.dumps(answer)+"\n")
                        proc.stdin.flush()
                    if line.startswith("SAMPLE "):
                        count+=1
                        row=json.loads(line[7:])
                        if interactive and (arm=="live" or audio):
                            print(row["question"],row["reply"],row["composition"],flush=True)
                        row["local_tokens"]=token_counts
                        row["local_ms"]=local_ms
                        local_ms=[]
                        token_counts=[]
                        print(json.dumps(row,ensure_ascii=False),file=out,flush=True)
                if proc.wait()!=0 or count!=(15 if (extended or recovery) else 3 if focused and target_case=="phone_recheck" else 2 if focused and target_case=="fee_recheck" else 5 if focused else 9 if dialogue else len(QUESTIONS)):
                    raise SystemExit("Incomplete arm "+arm)
                print(arm,count,flush=True)


if __name__=="__main__":
    if sys.argv[1:2]==["--inside"]:
        inside(sys.argv[2])
    else:
        import argparse
        parser=argparse.ArgumentParser()
        parser.add_argument("output",type=Path)
        parser.add_argument("--live",action="store_true")
        parser.add_argument("--dialogue",action="store_true")
        parser.add_argument("--interactive",action="store_true")
        args=parser.parse_args()
        run(args.output,args.live,args.dialogue,args.interactive)
