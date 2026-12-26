"""Run with disposable Vocura / hospital databases on an internal Docker network."""
import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

if (not os.environ.get("PGDATABASE","").startswith("synthetic_v3_")
        or os.getenv("PGHOST") != "db" or os.getenv("HOSPITAL_API_URL") != "http://synthetic-hospital:8001"):
    raise SystemExit("Disposable, isolated Vocura lab required")

import hospital_link
import main

headers = {"X-Service-Token":os.environ["SERVICE_TOKEN"]}
with TestClient(main.app) as client, psycopg.connect(autocommit=True) as db:
    hospital_link.step(full=True)
    patient = hospital_link.send("POST","/patients", json={"full_name":"Test Visitor","date_of_birth":"1990-03-12",
        "phone":"9"+str(uuid4().int)[:9],"language":"en"})["id"]
    made = client.post("/api/calls",json={"language":"en-IN"})
    made.raise_for_status()
    call = made.json()["call"]
    # Snapshot of an already identified patient, no identity test here.
    db.execute("UPDATE calls SET his_patient=%s WHERE id=%s",(patient,call))
    epoch = client.post(f"/internal/calls/{call}/owner",headers=headers).json()["epoch"]
    def say(text, heard=None, phase="completed", key=None):
        uid = key or str(uuid4())
        body = dict(call_id=call,turn_id=uid,text=text,owner_epoch=epoch)
        if heard:
            body["heard"] = dict(turn_id=heard,phase=phase,after_playout=phase=="completed")
        r = client.post("/internal/turn",headers=headers,json=body)
        r.raise_for_status()
        print(r.json()["reply"])
        return uid
    first = say("eye clinic earliest")
    again = say("yes confirm", first, "substituted")
    assert db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",(call,)).fetchone()==(0,)
    assert not hospital_link.send("GET",f"/patients/{patient}/appointments")
    yes = say("yes confirm", again)
    say("yes confirm", again, key=yes)
    booked = db.execute("SELECT his_appointment,his_patient FROM bookings WHERE call_id=%s AND cancelled_at IS NULL",(call,)).fetchall()
    appointments = hospital_link.send("GET",f"/patients/{patient}/appointments")
    assert len(appointments)==1 and appointments[0]["status"]=="booked"
    assert booked==[(appointments[0]["id"],patient)]
    assert db.execute("SELECT count(*) FROM open_writes WHERE call_id=%s",(call,)).fetchone()==(0,)
    print("one matching active booking, retry deduplicated, no outstanding writes")
