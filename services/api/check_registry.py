"""Exercise registry invariants on the installed API using a disposable database schema."""
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from unittest.mock import patch

import registry_mail
import psycopg
from fastapi.testclient import TestClient
from main import app

schema="registry_check_"+uuid4().hex
with psycopg.connect() as db:
    db.execute("CREATE SCHEMA "+schema)
try:
    with patch.dict(os.environ,PGOPTIONS="-c search_path="+schema,REGISTRY_SMTP_HOST=""),TestClient(app) as client:
        lead=(os.environ["SUPERVISOR_LOGIN"],os.environ["SUPERVISOR_PASSWORD"])
        staff=(os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"])
        def start(name,email="",mode="register",**extra):
            ref=str(uuid4())
            headers={"X-Registry-Token":secrets.token_hex(32)}
            res=client.post(f"/api/registry/requests/{ref}/start",headers=headers,json={
                "full_name":name,"birth_date":"1995-06-17","email":email,"mode":mode,**extra})
            res.raise_for_status()
            return ref,headers,res.json()["state"]
        def mail(t):
            res=client.get("/api/staff/registry/demo-mail/"+t[0],auth=lead)
            res.raise_for_status()
            return res.json()
        def verify(t,code):
            r=client.post("/api/registry/requests/"+t[0]+"/verify",headers=t[1],json={"code":code})
            r.raise_for_status()
            return r.json()
        def decision(t,action,patient=None,candidates=None):
            return client.post("/api/staff/registry/reviews/"+t[0],auth=staff,json={
                "action":action,"note":"Reviewed synthetic source","patient_number":patient,"candidates":candidates or []})
        def turn(call,text):
            res=client.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                    json={"call_id":call,"turn_id":str(uuid4()),"text":text})
            res.raise_for_status()
            return res.json()["reply"]
        def count():
            with psycopg.connect() as db:return db.execute("SELECT count(*) FROM demo_patients").fetchone()[0]
        first=start("Sample One","first@example.test")
        simultaneous=start("Sample One","first@example.test")
        assert count()==0
        assert client.get("/api/staff/registry/demo-mail/"+first[0]).status_code==401
        assert client.get("/api/staff/registry/demo-mail/"+first[0],auth=staff).status_code==403
        args=[(t,mail(t)["code"]) for t in (first,simultaneous)]
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda pair:verify(*pair),args))
        assert sorted(r["state"] for r in results)==["review","verified"] and count()==1
        verified,duplicate=(first,simultaneous) if results[0]["state"]=="verified" else (simultaneous,first)
        number=next(r["patient"] for r in results if r["state"]=="verified")
        decision(duplicate,"existing",number).raise_for_status()
        assert mail(duplicate)["recipient"]=="first@example.test"
        assert verify(duplicate,mail(duplicate)["code"])["patient"]==number
        print("PASS concurrent sign-ups and staff linking keep one patient number")
        lookup=start("Sample One","redirect@example.test","lookup")
        assert mail(lookup)["recipient"]=="first@example.test" and lookup[2]=="waiting"
        code=mail(lookup)["code"]
        wrong="000000" if code!="000000" else "111111"
        assert verify(lookup,wrong)=={"state":"invalid"}
        assert verify(lookup,code)["patient"]==number
        assert client.get("/api/registry/requests/"+lookup[0],headers={"X-Registry-Token":"0"*64}).status_code==404
        unknown=start("Unlisted Nobody",mode="lookup")
        assert unknown[2]==lookup[2] and verify(unknown,"111111")=={"state":"invalid"}
        print("PASS lookup uses contact on file, protects unmatched records, and rejects incorrect proof")
        call=client.post("/api/calls",json={"registry_ref":lookup[0],"registry_token":lookup[1]["X-Registry-Token"]})
        call.raise_for_status()
        cid=call.json()["call"]
        assert "confirm to book" in turn(cid,"Book an appointment")
        assert "confirmed" in turn(cid,"yes confirm")
        assert count()==1
        assert client.post("/api/calls",json={"registry_ref":lookup[0],"registry_token":lookup[1]["X-Registry-Token"]}).status_code==409
        print("PASS verified voice booking uses original patient and a session cannot move to another call")
        distinct=start("Sample Onae","second@example.test")
        assert distinct[2]=="waiting"      # nobody learns of a match before the address is proven
        assert verify(distinct,mail(distinct)["code"])=={"state":"review"}
        assert decision(distinct,"distinct",candidates=[]).status_code==409
        decision(distinct,"distinct",candidates=[number]).raise_for_status()
        assert verify(distinct,mail(distinct)["code"])["patient"]!=number and count()==2
        print("PASS staff can distinguish similar patients without auto-merging")
        legacy=client.post("/api/calls").json()["call"]
        turn(legacy,"Book an appointment");turn(legacy,"yes confirm")
        with psycopg.connect() as db:
            legacy_no=db.execute("SELECT patient_no FROM demo_patients WHERE origin_call=%s",(legacy,)).fetchone()[0]
        old=start("Legacy Example",mode="lookup",patient_number=legacy_no)
        assert client.get("/api/staff/registry/demo-mail/"+old[0],auth=lead).status_code==404
        assert decision(old,"existing",legacy_no).status_code==409
        client.post("/api/staff/registry/profiles",auth=lead,json={"full_name":"Legacy Example","birth_date":"1995-06-17",
            "source":"Synthetic hospital register","email":"legacy@example.test","patient_number":legacy_no}).raise_for_status()
        decision(old,"existing",legacy_no).raise_for_status()
        assert verify(old,mail(old)["code"])["patient"]==legacy_no and count()==3
        locked=start("Legacy Example",mode="lookup",patient_number=legacy_no)
        proof=mail(locked)["code"]
        for _ in range(5):assert verify(locked,"111111" if proof!="111111" else "000000")["state"]=="invalid"
        assert verify(locked,proof)["state"]=="invalid"
        print("PASS legacy enrollment preserves patient identity and repeated bad codes lock verification")
        uid=client.post("/api/calls").json()["call"]
        with patch("main.booking_intent",return_value="other"):
            assert "Patient identification" in turn(uid,"Am I already registered?")
        with patch("main.booking_intent",return_value="book"):
            assert "Patient identification" in turn(uid,"Book an appointment")
        assert "staff member" in turn(uid,"I have chest pain")
        print("PASS voice lookup gates booking while urgent triage still interrupts")
        with patch("registry_mail.smtplib.SMTP") as relay,patch.dict(os.environ,
                REGISTRY_SMTP_HOST="relay.example.test",REGISTRY_MAIL_FROM="reception@example.test"):
            emailed=start("Relay Fixture","relay-test@example.test")
            assert client.get("/api/staff/registry/demo-mail/"+emailed[0],auth=lead).status_code==404
            registry_mail.dispatch()
            transport=relay.return_value.__enter__.return_value
            transport.starttls.assert_called_once()
            sent=transport.send_message.call_args
            assert sent.kwargs["to_addrs"]==["relay-test@example.test"]
            import re
            emailed_code=re.search(r"code is (\d{6})",sent.args[0].get_content())[1]
            assert verify(emailed,emailed_code)["state"]=="verified"
        print("PASS configured relay uses STARTTLS and original recipient; mail-mode codes are private")
finally:
    with psycopg.connect() as db:db.execute("DROP SCHEMA "+schema+" CASCADE")
