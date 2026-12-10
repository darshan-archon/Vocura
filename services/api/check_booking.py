"""Run inside the API container. Uses an isolated PostgreSQL schema and live Qwen."""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from unittest.mock import patch

import psycopg
import jwt
from fastapi.testclient import TestClient

from main import app

schema = "check_" + uuid4().hex
with psycopg.connect() as db:
    db.execute("CREATE SCHEMA " + schema)

try:
    with patch.dict(os.environ, PGOPTIONS="-c search_path=" + schema), TestClient(app) as client:
        def new_call():
            response = client.post("/api/calls")
            response.raise_for_status()
            token = jwt.decode(response.json()["token"], os.environ["LIVEKIT_API_SECRET"], algorithms=["HS256"])
            return token["video"]["room"]

        def turn(call, text, turn_id=None):
            response = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                   json={"call_id": call, "turn_id": turn_id or str(uuid4()), "text": text})
            response.raise_for_status()
            return response.json()["reply"]

        first, second = new_call(), new_call()
        for call in (first, second):
            assert "Say yes confirm" in turn(call, "Please book the next available general medicine appointment.")
        with psycopg.connect() as db:
            assert db.execute("SELECT count(*) FROM bookings").fetchone()[0] == 0
        key = str(uuid4())
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda call: turn(call, "Yes, confirm.", key), [first, second]))
        assert sum("is confirmed" in r for r in replies) == 1, replies
        assert sum("taken that slot" in r for r in replies) == 1, replies
        for call, reply in zip((first, second), replies):
            assert turn(call, "Yes, confirm.", key) == reply
        with psycopg.connect() as db:
            assert db.execute("SELECT count(*) FROM bookings JOIN events USING(ref)").fetchone()[0] == 1
        assert client.get("/api/staff/session").status_code == 401
        with psycopg.connect() as db:
            number, ref, original = db.execute("SELECT p.patient_no,b.ref,b.starts FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id").fetchone()
        auth = ("staff", os.environ["STAFF_PASSWORD"])
        review = {"reference":ref,"actor":"patient","scope":"reschedule","identity_record":"fixture-patient"}
        assert client.post("/api/staff/access",json=review).status_code == 401
        assert client.post("/api/staff/access",json={**review,"actor":"proxy"},auth=auth).status_code == 422
        def issue_code(data):
            response = client.post("/api/staff/access",json=data,auth=auth)
            response.raise_for_status()
            return response.json()
        grant = issue_code(review)
        returning = new_call()
        assert "patient number" in turn(returning, "Reschedule my appointment")
        assert "could not verify" in turn(returning, "0000 000000")
        assert "Identity verified" in turn(returning, f"{number} {grant['code']}")
        replay = new_call()
        turn(replay,"Reschedule")
        assert "could not verify" in turn(replay, f"{number} {grant['code']}")
        with psycopg.connect() as db:
            proposed = db.execute("SELECT new_slot FROM return_sessions WHERE call_id=%s",(returning,)).fetchone()[0]
            db.execute("INSERT INTO bookings VALUES ('TEST-CONTENDER',%s,%s)",(new_call(),proposed))
        assert "did not change" in turn(returning, "Yes confirm")
        with psycopg.connect() as db:
            assert db.execute("SELECT starts FROM bookings WHERE ref=%s",(ref,)).fetchone()[0] == original
        assert "yes confirm to reschedule" in turn(returning, "Reschedule")
        mutation_key = str(uuid4())
        result = turn(returning, "Yes confirm", mutation_key)
        assert "has been rescheduled" in result
        assert turn(returning, "Yes confirm", mutation_key) == result
        with psycopg.connect() as db:
            assert db.execute("SELECT count(*) FROM appointment_changes WHERE ref=%s",(ref,)).fetchone()[0] == 1
        proxy_review = {**review, "actor": "proxy", "identity_record": "fixture-proxy",
                        "consent_record": "fixture-consent", "scope": "view"}
        for scope in ("view", "reschedule"):
            proxy = issue_code({**proxy_review, "scope": scope})
            proxy_call = new_call()
            turn(proxy_call, "Proxy")
            reply = turn(proxy_call, f"{number} {proxy['code']}")
            assert "Proxy verified" in reply
            if scope == "view":
                assert "view only access" in reply
                assert "viewing only" in turn(proxy_call, "Yes confirm")
            else:
                assert "confirm to reschedule" in reply
            revoke_url = f"/api/staff/access/{proxy['id']}/revoke"
            assert client.post(revoke_url).status_code == 401
            client.post(revoke_url, auth=auth).raise_for_status()
            assert "could not verify" in turn(proxy_call, "Yes confirm")
        expiring = issue_code(review)
        expired_call = new_call()
        turn(expired_call, "Reschedule")
        assert "Identity verified" in turn(expired_call, f"{number} {expiring['code']}")
        with psycopg.connect() as db:
            db.execute("UPDATE caller_access SET expires_at=now() WHERE id=%s", (expiring["id"],))
        assert "could not verify" in turn(expired_call, "Yes confirm")
        with psycopg.connect() as db:
            assert db.execute("SELECT count(*) FROM appointment_changes WHERE ref=%s",(ref,)).fetchone()[0] == 1
        print("PASS: single-use patient grant, scoped proxy access, revocation and expiry before confirmation.")
        grant = issue_code(review)
        wrong_code = "000000" if grant["code"] != "000000" else "111111"
        for _ in range(3):
            other_call = new_call()
            turn(other_call, "Reschedule my appointment")
            assert "could not verify" in turn(other_call, f"{number} {wrong_code}")
        locked = new_call()
        turn(locked, "Reschedule my appointment")
        assert "could not verify" in turn(locked, f"{number} {grant['code']}")
        expired = new_call()
        assert "Say yes confirm" in turn(expired, "Please book the next available general medicine appointment.")
        with psycopg.connect() as db:
            db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 second' WHERE id=%s", (expired,))
        assert "offer expired" in turn(expired, "Yes confirm")
        with psycopg.connect() as db:
            assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (expired,)).fetchone()
        print("PASS: cross-call verification lockout and expired booking rejection.")
        assert client.get("/api/staff/session", auth=("staff", os.environ["STAFF_PASSWORD"])).status_code == 200
        print("PASS: Qwen proposal, explicit confirmation, contention, replay, single dashboard record, staff authorization.")
        intake_call = new_call()
        start = turn(intake_call, "I am a new patient")
        draft = re.search(r"D-\d+", start)
        assert draft and "synthetic preferred name" in start, start
        assert "first consultation or a referral" in turn(intake_call, "Call me Demo")
        assert "assistance on arrival" in turn(intake_call, "first consultation")
        recovery = issue_code({**review, "scope":"intake", "reference":draft[0]})
        resumed = new_call()
        prompt = turn(resumed, "Resume my intake")
        assert "six digit" in prompt, prompt
        assert "assistance on arrival" in turn(resumed, f"{recovery['patient']} {recovery['code']}")
        for phrase, expected in [
            ("no", "arrival assistance not requested"),
            ("yes confirm", "Registration complete"),
            ("Please book the next available general medicine appointment", "confirm to book"),
            ("yes confirm", "appointment is confirmed"),
        ]:
            reply = turn(resumed, phrase)
            assert expected in reply, (expected, reply)
        worried = new_call()
        turn(worried, "Reschedule my appointment")
        reply = turn(worried, "I feel overwhelmed and afraid and I really need someone to help me.")
        assert "requested a staff member" in reply, reply
        with psycopg.connect() as db:
            assert db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (worried,)).fetchone() == ("Urgency or distress",)
            assert db.execute("SELECT failures FROM return_sessions WHERE call_id=%s", (worried,)).fetchone() == (0,)
        print("PASS: live Qwen routing through cross-call intake recovery, scheduling and distress during verification.")
finally:
    with psycopg.connect() as db:
        db.execute("DROP SCHEMA " + schema + " CASCADE")
