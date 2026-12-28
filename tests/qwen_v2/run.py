"""Paired full-stack replays. Invoke only in the test API."""
import concurrent.futures as cf
import json
import os
import threading
import time
from uuid import uuid4

import httpx
import psycopg
import model_gate
import dialogue_tools

assert __debug__ and os.environ["PGPASSWORD"].startswith("isolated-")
assert os.environ["LIVEKIT_API_KEY"] == "recovery" and os.environ["HOSPITAL_API_URL"]=="http://hospital:8100"
assert os.environ["OLLAMA_URL"] == "http://host.docker.internal:11446"
model = model_gate.model()
assert model==dialogue_tools.model()
book = "Book an appointment"
cases = {
 "book":["Please book a general medicine appointment.", "9876543210", "Yes, that's correct.",
         "April fourteen nineteen eighty five.", "Doctor Anil Rao.", "Yes, confirm.", "Thank you."],
 "objection":[book,"Why do you need my number?","I'd rather not give that out.","What should I bring?","Where could I leave my car?"],
 "family":["My dad prefers an afternoon visit but my mother wants a morning one",
           "I meant the appointment for my mother","Could we bring a companion?", "Where do we go for coffee while we wait?"],
 "aside":[book,"98765","Where can I park and do you take cards?","Can I bring someone with me?","Resume booking","43210"],
 "switch":["Hindi please","मुझे डॉक्टर से मिलना है","number nahi dena chahta","fees aur parking batao",
           "English please","Where is the pharmacy?"],
 "uncertain":["I have no idea how to organise everything","My aunt is coming a long way and she's worried about being alone",
              "Are emotional support dogs allowed in the waiting room?"],
 "interrupt":[book,"Before that, when is the pharmacy open?","I already told you that.","Please let me speak to a receptionist"],
 "warning":["I have a question about paying","I can't breathe"],
 "mixed":["Mujhe doctor se milna hai par pehle fees batao","What about parking and a place to eat?",
          "Actually can we put that on hold?"],
 "edit":[book,"9876543210"]+["Where can I park?","What are visiting hours?"]*10+
        ["Actually change the fourth digit of the number I gave you earlier","seven"],
 "repeat":["I have no idea how to organise everything","My aunt is coming a long way and she's worried about being alone",
              "Are emotional support dogs allowed in the waiting room?"],
}

output_lock = threading.Lock()

def record(**row):
    with output_lock:
        print(json.dumps(dict(model=model,**row), ensure_ascii=False),flush=True)

def run(name, texts, barrier=None):
    with httpx.Client(base_url="http://localhost:8000",timeout=40) as c, psycopg.connect(autocommit=True) as db:
        call=c.post("/api/calls",json={}).raise_for_status().json()
        key=call["call"]
        try:
            for i,text in enumerate(texts):
                if name=="edit" and i in (10,20):
                    time.sleep(31)
                if barrier: barrier.wait(timeout=30)
                tid=str(uuid4())
                start=time.time()
                resp=c.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                        json=dict(call_id=key,turn_id=tid,text=text,bilingual=True,interrupted=name=="interrupt" and i==1))
                ms=round((time.time()-start)*1000)
                if resp.status_code!=200:
                    record(case=name,i=i,start=start,ms=ms,http=resp.status_code)
                    break
                r=resp.json()
                data=db.execute("""SELECT dialogue,ms,decided_by,s.stage,s.phone,
                    exists(select from handoffs where call_id=t.call_id),
                    exists(select from bookings where call_id=t.call_id)
                    FROM turns t LEFT JOIN hospital_sessions s USING(call_id)
                    WHERE t.call_id=%s and turn_id=%s""",(key,tid)).fetchone()
                if not data:
                    record(case=name,i=i,start=start,ms=ms,missing=True)
                    break
                d,internal,decider,stage,phone,staff,booked=data
                record(case=name,i=i,start=start,ms=ms,api=internal,text=text,answer=r['reply'],stage=stage,
                       digits=len(phone or ""),corrected=phone=="9877543210",staff=staff,urgent=r["triage"],
                       booked=booked,decider=decider,**{k:d.get(k) for k in
                       ("dispatch","author","recovery","tool","context_ms","context_turns","topics")})
                if booked and not ((name in ("book","known") and i>=5) or (name=="new" and i>=8)): raise RuntimeError("Unexpected booking")
                if staff:break
        finally:
            c.post("/api/calls/"+key+"/end",json={"secret":call["close_secret"]}).raise_for_status()

if __name__=='__main__':
    for name,texts in cases.items():
        run(name,texts)
    for count in [1,2,3,5]:
        for trial in range(2):
            gate=threading.Barrier(count)
            with cf.ThreadPoolExecutor(count) as pool:
                tasks=[pool.submit(run,f"load-{count}-{trial}-{n}",[("I'm trying to figure out the logistics for my mother",
                        "I am new to this and completely lost")[trial]],gate) for n in range(count)]
                for future in tasks:future.result()
