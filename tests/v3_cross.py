"""Executed via v3_cluster; both API replicas and both PostgreSQL databases are disposable."""
import concurrent.futures as futures
import json
import math
import os
import time
from uuid import uuid4

import httpx
import psycopg
import hospital_link as link

assert os.environ["V3_MODE"]=="distributed" and os.getenv("PGHOST")=="db"
assert all(os.environ[n].startswith("synthetic_v3_") for n in ("PGDATABASE","HIS_DB"))
db=psycopg.connect(autocommit=True)
his=psycopg.connect(dbname=os.environ["HIS_DB"],autocommit=True)
A,B=("http://"+n+":8000" for n in ("api","api-b"))
client=httpx.Client(timeout=20,trust_env=False)
headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]}
link.step(full=True)


def log(**data):
    print(json.dumps(data),flush=True)


def new(url, patient=False):
    res=client.post(url+"/api/calls",json={"language":"en-IN","device":str(uuid4())})
    res.raise_for_status()
    cid=res.json()["call"]
    pid=None
    if patient:
        pid=link.send("POST","/patients",json=dict(full_name="Demo Visitor",date_of_birth="1990-03-12",
                      phone="9"+str(uuid4().int)[:9],language="en"))["id"]
        db.execute("UPDATE calls SET his_patient=%s WHERE id=%s",(pid,cid))
    return cid,claim(url,cid),pid


def claim(url,cid):
    r=client.post(url+"/internal/calls/"+cid+"/owner",headers=headers)
    r.raise_for_status()
    return r.json()["epoch"]


def body(c,text,heard=None):
    cid,epoch,_=c
    ans=dict(call_id=cid,owner_epoch=epoch,text=text,turn_id=str(uuid4()),bilingual=True)
    if heard:
        ans["heard"]=dict(turn_id=heard["turn_id"],phase="completed",after_playout=True)
    return ans


def send(url,p):
    r=client.post(url+"/internal/turn",json=p,headers=headers)
    r.raise_for_status()
    return r.json()


def race(*jobs):
    with futures.ThreadPoolExecutor(len(jobs)) as pool:
        pending=[pool.submit(send,url,p) for url,p in jobs]
        return [f.result() for f in pending]


def count(table):
    return db.execute("SELECT count(*) FROM "+table).fetchone()[0]


def verify(c,expected):
    voc=db.execute("SELECT his_appointment, his_patient FROM bookings WHERE call_id=%s AND cancelled_at IS NULL",
                   (c[0],)).fetchall()
    actual=his.execute("SELECT id, patient_id FROM appointments WHERE patient_id=%s AND status='booked'",
                       (c[2],)).fetchall()
    assert len(voc)==expected and voc==actual, (len(voc),len(actual))
    assert db.execute("SELECT count(*) FROM open_writes WHERE call_id=%s",(c[0],)).fetchone()[0]==0
    return len(actual)


def load(n,seconds):
    def one(i):
        url=A if i%2==0 else B
        try:
            c=new(url)
            t=time.monotonic()
            r=send(B if url==A else A,body(c,"what departments are available?"))
            elapsed=round(1000*(time.monotonic()-t),2)
            if not r.get("reply") or r.get("triage"):
                log(invalid=r)
            return (elapsed if r.get("reply") and not r.get("triage") else None)
        except (httpx.HTTPError,KeyError) as exc:
            log(failure=str(exc)[:140])
            return None
    before=count("handoffs")
    start=time.monotonic()
    samples=[]
    active=locks=0
    with futures.ThreadPoolExecutor(n) as pool:
        while True:
            runs=[pool.submit(one,i) for i in range(n)]
            while not all(f.done() for f in runs):
                rows=db.execute("""SELECT count(*),count(*) FILTER(WHERE wait_event_type='Lock')
                                    FROM pg_stat_activity WHERE datname=current_database()""").fetchone()
                active,locks=max(active,rows[0]),max(locks,rows[1])
                time.sleep(.05)
            samples.extend(f.result() for f in runs)
            if time.monotonic()-start>=seconds:
                break
    elapsed=time.monotonic()-start
    good=sorted(s for s in samples if s is not None)
    log(profile="http_departments",concurrency=n,seconds=round(elapsed,3),total=len(samples),
        failed=len(samples)-len(good),successful_per_s=round(len(good)/elapsed,2),
        api_ms={str(q):good[math.ceil(len(good)*q/100)-1] for q in (50,95,99)} if good else {},
        peak_db_sessions=active,peak_waiting_on_lock=locks,handoffs=count("handoffs")-before,samples=good)
    assert len(good)==len(samples) and count("handoffs")==before


if os.getenv("OLD_CALL"):
    stale=(os.environ["OLD_CALL"],int(os.environ["OLD_EPOCH"]),None)
    current=(stale[0],int(os.environ["NEW_EPOCH"]),None)
    assert not send(B,body(stale,"yes confirm"))["reply"]
    assert send(B,body(current,"what departments are available?"))["reply"]
    log(worker_replacement="cross-API stale blocked, new worker answered")

c=new(A,True)
offer=body(c,"eye clinic earliest")
assert "Ophthalmology" in send(A,offer)["reply"]
epoch=claim(B,c[0])
assert epoch>c[1] and not send(A,body(c,"yes confirm",offer))["reply"]
replacement=(c[0],epoch,c[2])
fresh=body(replacement,"eye clinic earliest")
send(B,fresh)
results=race((A,body(c,"yes confirm",offer)),(B,body(replacement,"my father is unconscious")))
assert results[1]["triage"] and not results[0]["reply"]
log(ownership="stale blocked, current urgent",active=verify(c,0))
p=body(new(A),"What is a triangle?")
duplicates=race((A,p),(B,p))
assert all("three straight sides" in r["reply"] for r in duplicates),duplicates
assert count("public_dispatches")==count("groq_attempts")==1
log(replay="provider",attempts=count("groq_attempts"))
u,w=new(A),new(B)
race((A,body(u,"What is a triangle?")),(B,body(w,"What is a triangle?")))
assert count("groq_attempts")==2
send(A,body(new(A),"What is an eclipse?"))
send(B,body(new(B),"What is a triangle?"))
outcomes=db.execute("SELECT outcome FROM groq_attempts ORDER BY started").fetchall()
assert outcomes==[("answer",),("answer",),("rate_limit",)],outcomes
log(shared="single concurrent slot, rate limited across replicas",outcomes=outcomes)
for n in ((1,) if os.getenv("SHORT") else (1,5,10,20)):
    load(n,20 if n==20 else 0)
c=new(A,True)
d=new(B,True)
o=body(c,"eye clinic earliest")
other=body(d,"eye clinic earliest")
ra,rb=race((A,o),(B,other))
assert all("Ophthalmology" in r["reply"] for r in (ra,rb))
slots=db.execute("SELECT offered FROM calls WHERE id IN (%s,%s)",(c[0],d[0])).fetchall()
assert len(slots)==2 and all(x[0] for x in slots)
log(distinct_holds=slots[0]!=slots[1])
yes=body(c,"yes confirm",o)
confirm=send(B,yes)
assert "confirmed" in confirm["reply"].lower(),confirm["reply"]
assert send(A,yes)["reply"]==confirm["reply"]
second=send(B,body(d,"yes confirm",other))
if slots[0]==slots[1]:
    assert "is confirmed" not in second["reply"]
else:
    assert "is confirmed" in second["reply"],second
log(duplicate_and_competing_offers=[verify(c,1),verify(d,int(slots[0]!=slots[1]))])
# Even if Vocura issued disjoint holds, also contend directly at the hospital.
slot=db.execute("SELECT his_id FROM slots WHERE his_status='open' ORDER BY starts DESC LIMIT 1").fetchone()[0]
def contend(pid):
    try:
        return link.send("POST","/appointments",key=str(uuid4()),
                         json=dict(patient_id=pid,slot_id=slot,visit_type="new"))["patient_id"]
    except link.Refused as exc:
        assert exc.error=="slot_taken",exc.error
        return None
with futures.ThreadPoolExecutor(2) as pool:
    wins=list(pool.map(contend,[new(A,True)[2],new(B,True)[2]]))
assert wins.count(None)==1
assert his.execute("SELECT patient_id FROM appointments WHERE slot_id=%s AND status='booked'",
                   (slot,)).fetchall()==[(next(x for x in wins if x),)]
log(hospital_slot_race="1 winner")
c=new(B,True)
offer=body(c,"eye clinic earliest")
assert "Ophthalmology" in send(B,offer)["reply"]
yes=body(c,"yes confirm",offer)
try:
    send(A,yes)
    raise AssertionError("Expected loss of A")
except httpx.TransportError:
    pass
accepted=his.execute("SELECT count(*) FROM appointments WHERE patient_id=%s AND status='booked'",(c[2],)).fetchone()[0]
assert accepted==1
lookup=client.get(B+"/internal/calls/"+c[0]+"/outcome",params=dict(turn_id=yes["turn_id"],voice=True,
                  owner_epoch=c[1]),headers=headers)
lookup.raise_for_status()
log(crash="A lost after hospital commit",hospital=accepted,lookup=lookup.json()["status"],
    journal=count("open_writes"))
if os.getenv("RESTART_HIS")=="1":
    assert count("open_writes")==1
    db.execute("INSERT INTO lab_barrier VALUES ('lost')")
    deadline = time.monotonic()+45
    while db.execute("SELECT phase FROM lab_barrier").fetchone()[0]!="restarted":
        if time.monotonic()>deadline:
            raise TimeoutError("Simulator did not restart")
        time.sleep(.1)
    log(before_retry_after_restart=count("open_writes"))
start=time.monotonic()
r=send(B,yes)
log(replayed_on_B=r.get("reply"),journal=count("open_writes"),ms=round(1000*(time.monotonic()-start)))
assert "nothing is booked" not in r.get("reply","").lower()
if os.getenv("V3_TEST_BREAKER")=="1":
    assert "staff" in r["reply"].lower() and "confirmed" not in r["reply"].lower()
if os.getenv("RESTART_HIS")=="1" and "confirmed" not in r.get("reply","").lower():
    # The surviving process may have tripped its hospital breaker during
    # restart. Require an honest handoff and a durable unresolved key.
    import booking_check
    import waitlist
    assert "staff" in r["reply"].lower() and waitlist.unsettled(db,c[0])["key"]==yes["turn_id"]
    assert db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(c[0],)).fetchone()
    # Simulate an inactive call so the real background repair is eligible.
    db.execute("UPDATE turns SET at=now()-interval '2 minutes' WHERE call_id=%s",(c[0],))
    db.execute("UPDATE call_events SET at=now()-interval '1 minute' WHERE call_id=%s AND kind='booking.unknown'",(c[0],))
    booking_check.settle_open()
    assert waitlist.unsettled(db,c[0]) is None
    log(reconciliation="durable unknown, staff queue, simulated idle, settle_open")
log(crash_recovered=verify(c,1))
