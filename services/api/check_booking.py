"""Run inside the API container. Uses FastAPI and an isolated PostgreSQL schema."""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from unittest.mock import patch

import psycopg
import jwt
from fastapi.testclient import TestClient

# Exercise the standalone booking and access flows. Never send these fixture
# requests to a configured hospital, pager or outbound mailer.
with patch.dict(os.environ, DEV_NO_PASSWORD="0", HOSPITAL_API_URL="", PAGER_URL="", REGISTRY_SMTP_HOST=""):
    from main import app, deliver_due_demo_notices

schema = "check_" + uuid4().hex
with psycopg.connect() as db:
    db.execute("CREATE SCHEMA " + schema)

try:
    with patch.dict(os.environ, HOSPITAL_API_URL="", PAGER_URL="", REGISTRY_SMTP_HOST="", MAX_ACTIVE_CALLS="100", MAX_CALLS_PER_MINUTE="100", PGOPTIONS="-c search_path=" + schema), TestClient(app) as client:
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

        with patch.dict(os.environ, MAX_ACTIVE_CALLS="1", QUEUE_MAX="0"):
            admission = client.post("/api/calls").json()
            assert client.post("/api/calls").status_code == 429
            close_url = "/api/calls/" + admission["call"] + "/end"
            assert client.post(close_url,json={"secret":"incorrect"}).status_code == 404
            client.post(close_url,json={"secret":admission["close_secret"]}).raise_for_status()
            assert client.post("/api/calls").status_code == 200
        with patch.dict(os.environ, MAX_CALLS_PER_MINUTE="1", QUEUE_MAX="0"):
            assert client.post("/api/calls").status_code == 429
        hindi=client.post("/api/calls",json={"language":"hi-IN","clinic":"eye"}).json()["call"]
        assert "स्लॉट है" in turn(hindi,"मुझे अपॉइंटमेंट बुक करना है")
        assert "स्टाफ" in turn(hindi,"सीने में दर्द है")
        assert turn(hindi,"हाँ पक्का करें")==""
        print("PASS: Hindi booking offer and urgent interruption before confirmation.")
        print("PASS: active-call limit, rate limit and authorized capacity release.")
        with psycopg.connect() as db:
            day = db.execute("SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date + (8-extract(isodow from now() AT TIME ZONE 'Asia/Kolkata')::int)").fetchone()[0]
        pref = client.post("/api/calls",json={"clinic":"eye","period":"afternoon","preferred_date":str(day),"alias":"Demo name","reason":"New visit"}).json()["call"]
        offer = turn(pref, "Book an appointment")
        assert "Dr Shah" in offer and "02:30 PM" in offer, offer
        clin_lead = (os.environ["SUPERVISOR_LOGIN"],os.environ["SUPERVISOR_PASSWORD"])
        client.put(f"/api/staff/clinics/eye/closures/{day}",auth=clin_lead).raise_for_status()
        assert "expired" in turn(pref,"yes confirm")
        assert "no available slots" in turn(pref,"book an appointment")
        guide = {"document_id":"fixture-guide","version":1,"title":"Demo check-in",
                 "sections":[{"heading":"Synthetic desk","search_terms":"frondel desk","passage":"Use the frondel desk."}]}
        desk_auth=(os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"])
        assert client.post("/api/staff/guides",json=guide,auth=(desk_auth[0],"invalid")).status_code==401
        client.post("/api/staff/guides",json=guide,auth=clin_lead).raise_for_status()
        assert client.post("/api/staff/guides",json=guide,auth=clin_lead).status_code==409
        client.post("/api/staff/guides/fixture-guide/1/withdraw",auth=clin_lead).raise_for_status()
        assert "could not verify" in turn(pref,"Where frondel?")
        print("PASS: authenticated guide publication, immutable version and withdrawal.")
        print("PASS: clinician, date and time preference with closure revalidation.")
        first, second = new_call(), new_call()
        for call in (first, second):
            assert "confirm to book" in turn(call, "Please book the next available general medicine appointment.")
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
        auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        review = {"reference":ref,"actor":"patient","scope":"reschedule","identity_record":"fixture-patient"}
        assert client.post("/api/staff/access",json=review).status_code == 401
        assert client.post("/api/staff/access",json={**review,"actor":"proxy"},auth=auth).status_code == 422
        def issue_code(data):
            response = client.post("/api/staff/access",json=data,auth=auth)
            response.raise_for_status()
            return response.json()
        assert client.post("/api/staff/access",json=review,auth=auth).status_code==403
        client.post("/api/staff/identities",auth=clin_lead,json={"reference":ref,"identity_record":review["identity_record"]}).raise_for_status()
        assert client.post("/api/staff/access",json={**review,"identity_record":"other-patient"},auth=auth).status_code==403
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
        with psycopg.connect() as db:
            db.execute("UPDATE return_sessions SET offer_valid_until=now() WHERE call_id=%s",(returning,))
        assert "did not change" in turn(returning,"Yes confirm")
        assert "yes confirm to reschedule" in turn(returning, "Reschedule")
        reconnect = new_call()
        assert "patient number" in turn(reconnect,"Reschedule")
        resume_grant = issue_code(review)
        assert "previous offer is still available" in turn(reconnect,f"{number} {resume_grant['code']}")
        assert "no pending change" in turn(returning,"yes confirm")
        returning = reconnect
        mutation_key = str(uuid4())
        result = turn(returning, "Yes confirm", mutation_key)
        assert "has been rescheduled" in result
        assert turn(returning, "Yes confirm", mutation_key) == result
        with psycopg.connect() as db:
            assert db.execute("SELECT count(*) FROM appointment_changes WHERE ref=%s",(ref,)).fetchone()[0] == 1
        proxy_review = {**review, "actor": "proxy", "identity_record": "fixture-proxy",
                        "consent_record": "fixture-consent", "scope": "view"}
        for scope in ("view", "reschedule"):
            lead = (os.environ["SUPERVISOR_LOGIN"],os.environ["SUPERVISOR_PASSWORD"])
            record = "fixture-consent-" + scope
            proxy_review["consent_record"] = record
            consent = {"record":record,"scope":scope,"reference":ref,"proxy_identity":"fixture-proxy"}
            assert client.post("/api/staff/access", json=proxy_review, auth=auth).status_code == 403
            assert client.post("/api/staff/consents", json=consent).status_code == 401
            client.post("/api/staff/consents", json=consent, auth=lead).raise_for_status()
            if scope == "view":
                assert client.post("/api/staff/access",json={**proxy_review,"scope":"reschedule"},auth=auth).status_code==403
            assert client.post("/api/staff/access",json={**proxy_review,"identity_record":"different-proxy"},auth=auth).status_code==403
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
            client.post(f"/api/staff/consents/{record}/withdraw", auth=lead).raise_for_status()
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
        visit_grant = issue_code({**review, "scope":"visit"})
        visit = new_call()
        turn(visit, "bill status")
        assert "visit access is active" in turn(visit,f"{number} {visit_grant['code']}")
        assert "no verified" in turn(visit,"report status")
        client.put(f"/api/staff/bookings/{ref}/visit",auth=auth,json={
            "queue_status":"Third in queue","billing_status":"Paid","report_status":"Ready for collection"}).raise_for_status()
        assert turn(visit,"queue status")=="Third in queue"
        assert "Paid" in turn(visit,"bill status")
        assert "Ready for collection" in turn(visit,"report status")
        assert "pending" in turn(visit,"reminder status")
        assert "recorded" in turn(visit,"follow up")
        assert client.get("/api/staff/followups",auth=auth).json()[0]["reference"]==ref
        cancellation_offer = turn(visit,"cancel my appointment")
        assert "confirm to cancel" in cancellation_offer, cancellation_offer
        assert "unchanged" in turn(visit,"no thanks")
        assert "confirm to cancel" in turn(visit,"cancel my appointment")
        assert "been cancelled" in turn(visit,"yes confirm")
        with psycopg.connect() as db:
            assert db.execute("SELECT starts FROM bookings WHERE ref=%s",(ref,)).fetchone()==(None,)
            assert db.execute("SELECT count(*) FROM notice_outbox WHERE ref=%s AND kind='cancellation'",(ref,)).fetchone()==(1,)
        deliver_due_demo_notices()
        deliver_due_demo_notices()
        with psycopg.connect() as db:
            assert db.execute("""SELECT count(*) FROM demo_notification_receipts d JOIN notice_outbox n ON n.seq=d.notice_seq
                WHERE n.ref=%s AND kind='cancellation'""",(ref,)).fetchone()==(1,)
        print("PASS: verified visit status, follow-up, reminder outbox and confirmed cancellation.")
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
        assert "confirm to book" in turn(expired, "Please book the next available general medicine appointment.")
        with psycopg.connect() as db:
            db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 second' WHERE id=%s", (expired,))
        assert "offer expired" in turn(expired, "Yes confirm")
        with psycopg.connect() as db:
            assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (expired,)).fetchone()
        print("PASS: cross-call verification lockout and expired booking rejection.")
        assert client.get("/api/staff/session", auth=(os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])).status_code == 200
        print("PASS: Qwen proposal, explicit confirmation, contention, replay, single dashboard record, staff authorization.")
        intake_call = new_call()
        start = turn(intake_call, "I am a new patient")
        draft = re.search(r"D-\d+", start)
        assert draft and "Please tell me your name" in start, start
        assert "first consultation or a referral" in turn(intake_call, "Call me Demo")
        step = turn(intake_call, "first consultation")
        assert "assistance on arrival" in step, step
        intake_review = {**review, "scope":"intake", "reference":draft[0], "identity_record":"fixture-intake"}
        client.post("/api/staff/identities",auth=clin_lead,json=intake_review).raise_for_status()
        recovery = issue_code(intake_review)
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
