"""Process-local Ollama fault injection with a synthetic DB and the real turn API."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
import threading
import time
import uuid

if not (os.getenv("PGPASSWORD","").startswith("isolated-") and os.getenv("LIVEKIT_API_KEY")=="recovery"
        and os.getenv("HOSPITAL_API_URL")=="http://hospital:8100"
        and os.getenv("OLLAMA_URL")=="http://host.docker.internal:11446"
        and os.getenv("VOCURA_MODEL")=="qwen2.5:3b" and sys.argv[1] in ("slow","refused")):
    raise SystemExit("Disposable local 3B fixture required")

class Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        time.sleep(3)
        self.close_connection=True
    def log_message(self,*args):
        pass

# The stub is bound only to this container's loopback. Only this Python
# process sees these environment values. Other services continue operating.
listener=ThreadingHTTPServer(("127.0.0.1",0),Sink)
os.environ.update(OLLAMA_URL="http://127.0.0.1:"+str(listener.server_port),
                  MODEL_TIMEOUT_SECONDS="1",MODEL_TURN_SECONDS="3",MODEL_WAIT_SECONDS="1")
if sys.argv[1]=="slow":
    threading.Thread(target=listener.serve_forever,daemon=True).start()
else:
    listener.server_close()

from fastapi.testclient import TestClient
import psycopg
import main

with TestClient(main.app) as c, psycopg.connect(autocommit=True) as db:
    for text in ["Can someone help me figure out what to do about an unusual problem with my visit?",
                 "Where is the pharmacy and what time does it close?",
                 "My father has collapsed and is not responding.",
                 "I'd like to speak to a human receptionist."]:
        created=c.post("/api/calls",json={})
        created.raise_for_status()
        call=created.json()
        cid=call["call"]
        try:
            uid=str(uuid.uuid4())
            payload=dict(call_id=cid,turn_id=uid,text=text,bilingual=True)
            start=time.perf_counter()
            def send():
                r=c.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},json=payload)
                r.raise_for_status()
                return r.json()
            result=send()
            ms=round((time.perf_counter()-start)*1000)
            again=send()
            count,distinct=db.execute("SELECT count(*),count(DISTINCT reply) FROM turns WHERE call_id=%s",(cid,)).fetchone()
            d=db.execute("SELECT dialogue FROM turns WHERE call_id=%s AND turn_id=%s",(cid,uid)).fetchone()[0]
            row=dict(fault=sys.argv[1],text=text,ms=ms,answer=result["reply"],urgent=result["triage"],
                     same=again["reply"]==result["reply"],replay=again["reply"],turns=count,
                     handoffs=db.execute("SELECT count(*) FROM handoffs WHERE call_id=%s",(cid,)).fetchone()[0],
                     bookings=db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",(cid,)).fetchone()[0],
                     spans=d.get("runtime",{}).get("spans",[]))
            print(json.dumps(row),flush=True)
            # A paused non-emergency handoff suppresses speech on replay.
            # Check the original stored result even when audio must stay silent.
            stored=db.execute("SELECT reply FROM turns WHERE call_id=%s AND turn_id=%s",(cid,uid)).fetchone()
            paused=db.execute("SELECT paused FROM calls WHERE id=%s",(cid,)).fetchone()[0]
            silent=paused and not row["urgent"] and row["handoffs"]==1 and row["replay"]==""
            if (count!=1 or distinct!=1 or stored!=(row["answer"],) or not (row["same"] or silent)
                    or row["bookings"] or row["handoffs"]>1):
                raise AssertionError("Replay or operation invariant failed")
        finally:
            c.post("/api/calls/"+cid+"/end",json={"secret":call["close_secret"]}).raise_for_status()
