"""Synthetic, concurrent API turns. Private disposable DB, local Ollama, no hosted requests."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import sys, json, time, os

def inside():
    import main, hospital_link, restricted_groq as groq, httpx, psycopg, model_gate
    from hospital_fake import Hospital
    from provider_budget import Budget
    from fastapi.testclient import TestClient
    import dialogue_trial
    assert os.environ["PGDATABASE"].startswith("synthetic_v3_")
    if os.environ["LAB_SCREEN"]=="reference":
        import workflow_dialogue
        workflow_dialogue.closed_process=lambda *args: False
    fake=Hospital()
    fake.enabled=True
    hospital_link.transport=fake.transport
    headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]}
    def ask(path,**data):
        return client.post(path,headers=headers,json=data).raise_for_status().json()
    with TestClient(main.app) as client, psycopg.connect(autocommit=True) as db:
        hospital_link.step(full=True)
        cfg=groq.Config(str(uuid4()),policy="selective",requests=24)
        provider=groq.Provider(cfg,transport=httpx.MockTransport(dialogue_trial.fixture),budget=Budget.load(cfg))
        main.app.state.groq=provider
        deck=json.loads(Path("/bench/dialogue_fresh_booking.json").read_text())
        lines=list(deck.values())
        lines[0][1]="Could I type my mobile number instead of saying it aloud?"
        lines[1][2]="क्या मैं अपना नंबर लिख सकती हूँ?"
        lines.extend([["Please book a visit tomorrow","Why do you need my phone number?","Can I type my number here?"],
                      ["मुझे कल डॉक्टर से मिलना है","मोबाइल नंबर क्यों चाहिए","क्या मैं अपना नंबर टाइप कर सकती हूँ"]])
        for size in (1,3,5):
            barrier=Barrier(size,timeout=40)
            def conversation(i):
                call=ask("/api/calls",device=str(uuid4()),language="en-IN" if i in (0,3) else "hi-IN")["call"]
                epoch=ask(f"/internal/calls/{call}/owner")["epoch"]
                previous=None
                for n,text in enumerate(lines[i]):
                    uid=str(uuid4())
                    data=dict(call_id=call,owner_epoch=epoch,turn_id=uid,text=text,bilingual=True)
                    if previous:
                        data["heard"]=dict(turn_id=previous,phase="completed",after_playout=True)
                    barrier.wait()
                    t=time.monotonic()
                    result=ask("/internal/turn",**data)
                    elapsed=round(1000*(time.monotonic()-t))
                    previous=uid
                    meta,stage=db.execute("SELECT dialogue,stage FROM turns LEFT JOIN hospital_sessions USING(call_id) WHERE turn_id=%s",(uid,)).fetchone()
                    print("ROW "+json.dumps(dict(arm=os.environ["LAB_SCREEN"],size=size,caller=i,turn=n,ms=elapsed,stage=stage,
                        reply=result["reply"],urgent=result.get("triage"),screen=meta.get("screened_by"),
                        provider=(meta.get("provider_trace") or {}).get("status"))),flush=True)
            with ThreadPoolExecutor(size) as pool:
                list(pool.map(conversation,range(size)))
        assert not fake.writes and not db.execute("select count(*) from bookings").fetchone()[0]
        client.portal.call(provider.close)

def run(path,arm):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import v3_lab as lab
    with ExitStack() as stack, path.open("x",encoding="utf8") as out:
        lab.docker("network","create","--internal",lab.LAB)
        stack.callback(lab.docker,"network","rm",lab.LAB)
        lab.docker("run","--pull=never","-d","--rm","--network",lab.LAB,"--name",lab.LAB+"-db","--network-alias","db","--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",lab.DB)
        stack.callback(lab.stop,lab.LAB+"-db")
        lab.ready(lab.LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
        lab.docker("network","create",lab.LAB+"-host")
        stack.callback(lab.docker,"network","rm",lab.LAB+"-host")
        env=lab.FIXTURE|lab.OFFLINE|dict(PGDATABASE=lab.database(),VOCURA_MODEL="qwen2.5:3b",
            OLLAMA_URL="http://host.docker.internal:11434",VOCURA_LISTEN="model",VOCURA_SPEAK="model",
            MODEL_CONCURRENCY="2",VOCURA_THINK_AHEAD="on",LAB_SCREEN=arm,VOCURA_SECOND_LOOK="on",HOSPITAL_API_URL="http://hospital.test",HOSPITAL_API_KEY="test-hospital-key",
            VOCURA_GROQ_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1",PYTHONPATH="/app:/bench")
        import subprocess
        with subprocess.Popen(["docker","run","--pull=never","--rm","--network",lab.LAB,"--network",lab.LAB+"-host",
            "-v",str(lab.ROOT/"services/api")+":/app:ro","-v",str(Path(__file__).parent.resolve())+":/bench:ro",
            *(p for k,v in env.items() for p in ("-e",f"{k}={v}")),lab.IMAGES["api"],"python","-Bu","/bench/turn_load.py","--inside"],stdout=subprocess.PIPE,text=True) as proc:
            for line in proc.stdout:
                if line.startswith("ROW "):
                    print(line[4:].strip(),file=out,flush=True)
            if proc.wait(): raise RuntimeError("Load trial incomplete")

if __name__=="__main__":
    if sys.argv[1]=="--inside": inside()
    else:
        arm=sys.argv[2] if len(sys.argv)>2 else "candidate"
        if arm not in ("reference","candidate"): raise SystemExit("Unknown arm")
        run(Path(sys.argv[1]),arm)
