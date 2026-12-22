"""Bounded bursts on a disposable connected stack. No production traffic, no writes to hospital."""
import asyncio
import json
import os
import time
import uuid
import httpx
import psycopg

if not (os.getenv("PGPASSWORD","").startswith("isolated-") and os.getenv("LIVEKIT_API_KEY")=="recovery"
        and os.getenv("HOSPITAL_API_URL")=="http://hospital:8100"
        and os.getenv("OLLAMA_URL")=="http://host.docker.internal:11446"):
    raise SystemExit("Expected the synthetic 3B fixture")
questions = ["Can you tell me how early I should arrive for my consultation?",
             "What documents would I need to bring with me as a first time visitor?",
             "Where can I leave my motorbike during an appointment?",
             "Can my brother come along for my visit?",
             "My father is not responding, I need help."]
async def caller(i,n,client,gate):
    req=await client.post("/api/calls",json={})
    row={"n":n,"slot":i}
    if not req.is_success:
        print(json.dumps(dict(row,error=req.status_code)),flush=True)
        await gate.abort()
        return
    call=req.json()
    try:
        async with asyncio.timeout(15):
            await gate.wait()
        for j,text in enumerate((questions[i],"Where is the pharmacy?")):
            uid=str(uuid.uuid4())
            start=time.perf_counter()
            res=await client.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                    json=dict(call_id=call["call"],turn_id=uid,text=text,bilingual=True))
            elapsed=round(1000*(time.perf_counter()-start))
            obj=res.raise_for_status().json()
            with psycopg.connect() as db:
                d,staff,booked,connections=db.execute("""SELECT dialogue,
                  EXISTS(SELECT 1 FROM handoffs WHERE call_id=t.call_id),
                  EXISTS(SELECT 1 FROM bookings WHERE call_id=t.call_id),
                  (SELECT count(*) FROM pg_stat_activity WHERE datname=current_database())
                  FROM turns t WHERE call_id=%s AND turn_id=%s""",(call["call"],uid)).fetchone()
            print(json.dumps(dict(row,j=j,text=text,ms=elapsed,answer=obj["reply"],db_connections=connections,
                  staff=staff,urgent=obj["triage"],booked=booked,runtime=d["runtime"])),flush=True)
            if staff or booked:
                break
    except Exception as e:
        print(json.dumps(dict(row,error=type(e).__name__)),flush=True)
    finally:
        await client.post("/api/calls/"+call["call"]+"/end",json={"secret":call["close_secret"]})

async def main():
    async with httpx.AsyncClient(base_url="http://localhost:8000",timeout=30) as c:
        for n in (1,2,3,5):
            gate=asyncio.Barrier(n)
            await asyncio.gather(*(caller(i,n,c,gate) for i in range(n)))
asyncio.run(main())
