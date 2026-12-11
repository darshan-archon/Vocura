import asyncio
import triage
import registry
from registry_mail import delivery_worker
from psycopg.rows import dict_row
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
import hmac
import hashlib
import secrets
import logging
import json
import os
from pathlib import Path
import re
from secrets import compare_digest
from typing import Literal
from uuid import UUID, uuid4

import httpx
from aiohttp import ClientError, ClientTimeout
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from livekit import api
from pydantic import BaseModel, Field
from routing import handoff_reason
from accounts import authenticate, bootstrap
from knowledge import answer_question, seed_knowledge
from returning import return_turn, ensure_slots, CONFIRM
from identity import IdentityReview, issue


def deliver_due_demo_notices():
    with psycopg.connect() as db:
        ids = db.execute("""SELECT seq FROM notice_outbox WHERE status='pending' AND scheduled_for<=now()
            ORDER BY seq LIMIT 100 FOR UPDATE SKIP LOCKED""").fetchall()
        for (seq,) in ids:
            db.execute("INSERT INTO demo_notification_receipts(notice_seq) VALUES(%s) ON CONFLICT DO NOTHING",(seq,))
            db.execute("UPDATE notice_outbox SET status='delivered to demo inbox' WHERE seq=%s",(seq,))


async def run_demo_delivery():
    while True:
        try:
            await asyncio.to_thread(deliver_due_demo_notices)
        except psycopg.Error:
            logging.exception("Demo notice delivery unavailable")
        await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app):
    with psycopg.connect() as db:
        db.execute(Path("schema.sql").read_text())
        db.execute(Path("registry.sql").read_text())
        bootstrap(db)
        seed_knowledge(db)
    delivery = asyncio.create_task(run_demo_delivery())
    routing = asyncio.create_task(triage.monitor())
    mail = asyncio.create_task(delivery_worker())
    try:
        yield
    finally:
        delivery.cancel()
        routing.cancel()
        mail.cancel()
        await asyncio.gather(delivery,routing,mail,return_exceptions=True)


app = FastAPI(lifespan=lifespan)
app.include_router(registry.router)
basic = HTTPBasic()
HANDOFF_TIMEOUT = timedelta(seconds=90)


def operator(auth: HTTPBasicCredentials = Depends(basic)):
    user = authenticate(auth.username, auth.password)
    if user:
        return user
    raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})


def staff(user=Depends(operator)):
    if user["role"] == "triage_nurse":
        raise HTTPException(403, "Reception access required")
    return user


def supervisor(user=Depends(staff)):
    if user["role"] != "supervisor":
        raise HTTPException(403, "Supervisor required")
    return user


class Intake(BaseModel):
    registry_ref: UUID | None = None
    registry_token: str = Field(default="", max_length=128, repr=False)
    registry_mode: Literal["lookup","register"] | None = None
    language: Literal["en-IN","hi-IN"] = "en-IN"
    clinic: str = Field(default="general", max_length=80)
    preferred_date: date | None = None
    period: Literal["any","morning","afternoon"] = "any"
    alias: str = Field(default="",max_length=80)
    reason: Literal["","New visit","Follow-up"] = ""


@app.get("/api/clinics")
def clinics():
    with psycopg.connect() as db:
        return [{"id":i,"label":d+" · "+c} for i,d,c in
                db.execute("SELECT id,department,clinician FROM clinics ORDER BY id DESC")]


@app.post("/api/calls")
def join(intake: Intake = Intake()):
    call = str(uuid4())
    close_secret = secrets.token_urlsafe(32)
    with psycopg.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(870041)")
        active, recent = db.execute("""SELECT count(*) FILTER (WHERE closed_at IS NULL),
            count(*) FILTER (WHERE opened_at>now()-interval '1 minute') FROM calls
            WHERE opened_at>now()-interval '15 minutes'""").fetchone()
        if active >= int(os.getenv("MAX_ACTIVE_CALLS","12")) or recent >= int(os.getenv("MAX_CALLS_PER_MINUTE","20")):
            raise HTTPException(429, "Reception is at capacity. Please try again shortly.", headers={"Retry-After":"60"})
        if not db.execute("SELECT 1 FROM clinics WHERE id=%s",(intake.clinic,)).fetchone():
            raise HTTPException(422,"Unknown clinic")
        db.execute("""INSERT INTO calls(id,opened_at,close_digest,clinic,preferred_date,period,intake_alias,intake_reason,language)
            VALUES (%s,now(),%s,%s,%s,%s,%s,%s,%s)""",
            (call,hashlib.sha256(close_secret.encode()).hexdigest(),intake.clinic,intake.preferred_date,intake.period,intake.alias.strip(),intake.reason,intake.language))
        if intake.registry_ref:
            with db.cursor(row_factory=dict_row) as cur:
                registry.link_call(cur,intake.registry_ref,intake.registry_token,UUID(call),close_secret)
        elif intake.registry_mode:
            db.execute("UPDATE calls SET registry_mode=%s WHERE id=%s",(intake.registry_mode,call))
    token = (api.AccessToken().with_identity("demo-" + call)
             .with_grants(api.VideoGrants(room_join=True, room=call))
             .with_ttl(timedelta(minutes=10)).to_jwt())
    return {"token": token, "rtc_url": os.getenv("PUBLIC_LIVEKIT_URL"), "call": call,"close_secret":close_secret}


class CloseCall(BaseModel):
    secret: str = Field(max_length=128)


@app.post("/api/calls/{call}/end")
def end_call(call: UUID, body: CloseCall):
    with psycopg.connect() as db:
        row = db.execute("""UPDATE calls SET closed_at=coalesce(closed_at,now())
            WHERE id=%s AND close_digest=%s RETURNING id""",
            (call,hashlib.sha256(body.secret.encode()).hexdigest())).fetchone()
        if not row:
            raise HTTPException(404)
    return {"ended": True}


@app.get("/internal/calls/{call}/language")
def call_language(call: UUID, x_service_token: str = Header()):
    if not compare_digest(x_service_token,os.environ["SERVICE_TOKEN"]):
        raise HTTPException(403)
    with psycopg.connect() as db:
        row=db.execute("SELECT language FROM calls WHERE id=%s",(call,)).fetchone()
    if not row:
        raise HTTPException(404)
    return {"language": row[0]}


class Turn(BaseModel):
    call_id: UUID
    turn_id: UUID
    text: str = Field(min_length=1, max_length=3000)


def booking_intent(text):
    with httpx.Client(timeout=10) as client:
        result = client.post(os.environ["OLLAMA_URL"] + "/api/chat", json={
            "model": "qwen3.5:4b", "think": False, "stream": False, "format": "json",
            "options": {"temperature": 0, "num_predict": 96},
            "messages": [
                {"role": "system", "content": 'Classify the user request. Return JSON {"intent":"book"} for requesting an appointment or next slot, {"intent":"staff"} for clinical concerns or distress, otherwise {"intent":"other"}. Never issue instructions.'},
                {"role": "user", "content": text}]})
        result.raise_for_status()
        return json.loads(result.json()["message"]["content"])["intent"]


def request_handoff(db, call_id, reason):
    db.execute("UPDATE calls SET paused=true,offered=NULL WHERE id=%s", (call_id,))
    db.execute("INSERT INTO handoffs(call_id,reason) VALUES (%s,%s) ON CONFLICT DO NOTHING", (call_id, reason))
    if reason == "Urgency or distress":
        triage.assign(db, call_id)
    return "I have requested a staff member. Please stay on the call. If nobody joins, contact the front desk directly."


def reply_for(db, turn, offered, paused, language):
    words = " ".join(re.findall(r"[\w']+", turn.text.lower()))
    reason = handoff_reason(turn.text)
    if paused:
        if reason == "Urgency or distress":
            triage.assign(db, turn.call_id)
        return ""
    if reason:
        message = request_handoff(db, turn.call_id, reason)
        return "मैंने स्टाफ को बुलाया है। कृपया लाइन पर रहें। अगर कोई नहीं जुड़ता है तो फ्रंट डेस्क से संपर्क करें।" if language=="hi-IN" else message
    if language=="hi-IN":
        hindi = turn.text.strip().lower().strip("।.!?")
        if hindi in {"हाँ पक्का करें","हां पक्का करें","हाँ कन्फर्म","हां कन्फर्म","haan confirm","yes confirm"}:
            words = "yes confirm"
        elif any(term in hindi for term in ("अपॉइंटमेंट बुक","अपॉइंटमेंट चाहिए","अपॉइंटमेंट लेना","अपॉइंटमेंट चाहिए","appointment book","appointment chahiye","अपॉइंटमेंट लेना","अगला स्लॉट")):
            words = "book an appointment"
    linked, mode = db.execute("SELECT registry_patient,registry_mode FROM calls WHERE id=%s",(turn.call_id,)).fetchone()
    asked = "lookup" if registry.LOOKUP.search(turn.text.casefold()) else "register" if registry.REGISTER.search(turn.text.casefold()) else None
    if asked and not linked:
        db.execute("UPDATE calls SET registry_mode=%s,offered=NULL WHERE id=%s",(asked,turn.call_id))
    if not linked and (asked or mode):
        return ("रोगी पहचान फ़ॉर्म खोलें और सत्यापन पूरा करें।" if language=="hi-IN" else
                "Please complete Patient identification on this page. Once verified, you can continue booking on this call.")
    if linked and asked:
        return "आपकी पहचान सत्यापित है।" if language=="hi-IN" else "Your patient identity is verified for this call."
    returning = return_turn(db, turn, words)
    if returning is not None:
        return returning
    if re.search(r"\b(bring|carry|paperwork|documents|check in|checkin)\b", words) or (
        re.match(r"^(what|where|which|when|how|do i need|is there)\b", words)
        and not re.search(r"\b(slots?|available|book|reference)\b", words)
    ):
        return answer_question(db, turn)
    owner = db.execute("SELECT origin_call FROM demo_patients WHERE patient_no=%s FOR UPDATE",(linked,)).fetchone()[0] if linked else turn.call_id
    existing = db.execute("SELECT ref,cancelled_at FROM bookings WHERE call_id=%s", (owner,)).fetchone()
    if existing and existing[1]:
        return "This appointment was cancelled."
    if existing:
        return "Your appointment is booked. Your reference is " + existing[0]
    if offered and words in CONFIRM:
        ref = "V-" + uuid4().hex[:10].upper()
        saved = db.execute("""INSERT INTO bookings(ref,call_id,starts)
            SELECT %s,%s,offered FROM calls WHERE id=%s AND offer_expires_at>now()
                AND offered IN (SELECT starts FROM schedulable_slots) AND offered>now() AT TIME ZONE 'Asia/Kolkata'
            ON CONFLICT (starts) DO NOTHING RETURNING ref""", (ref, owner, turn.call_id)).fetchone()
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        if not saved:
            return "That offer expired or another patient has taken that slot. Ask for the next available appointment."
        db.execute("INSERT INTO events(ref) VALUES (%s)", (ref,))
        patient = linked or db.execute("INSERT INTO demo_patients(origin_call) VALUES (%s) RETURNING patient_no", (turn.call_id,)).fetchone()[0]
        if language=="hi-IN":
            return f"आपका अपॉइंटमेंट पक्का हो गया है। आपका रेफरेंस {ref} है। आपका डेमो मरीज नंबर {' '.join(str(patient))} है।"
        return (f"Your appointment is confirmed. Your reference is {ref}. "
                f"For a return call, your demo patient number is {' '.join(str(patient))} "
                "Contact the front desk for a one-time verification code.")
    if offered and words in {"repeat","repeat the offer","what time","say that again"}:
        return "The offered time is " + offered.strftime("%A %B %d at %I:%M %p") + " India time. Say yes confirm to book."
    if offered:
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        return "I have cleared that offer. Ask for the next available appointment to start again."
    try:
        explicit = re.fullmatch(r"(?:please )?book (?:the |an? )?(?:next available )?(?:general medicine )?appointment", words)
        intent = "book" if explicit else booking_intent(turn.text)
    except (ValueError, TypeError, IndexError, KeyError, httpx.HTTPError):
        return "I could not process the request. Please try asking for the next available appointment."
    if intent == "staff":
        return request_handoff(db, turn.call_id, "Urgency or distress")
    if intent != "book":
        return "I can help book the next available general medicine appointment. Would you like a slot?"
    ensure_slots(db)
    slot = db.execute("""SELECT s.starts,c.department,c.clinician FROM schedulable_slots s JOIN clinics c ON c.id=s.clinic
        JOIN calls call ON call.clinic=c.id WHERE call.id=%s AND s.starts>now() AT TIME ZONE 'Asia/Kolkata'
        AND (call.preferred_date IS NULL OR call.preferred_date=s.starts::date)
        AND (call.period='any' OR (call.period='morning')=(s.starts::time<time '12:00'))
        AND NOT EXISTS(SELECT 1 FROM bookings b WHERE b.starts=s.starts) ORDER BY s.starts LIMIT 1""",(turn.call_id,)).fetchone()
    if not slot:
        return "There are no available slots."
    db.execute("UPDATE calls SET offered=%s,offer_expires_at=now()+interval '3 minutes' WHERE id=%s", (slot[0], turn.call_id))
    if language=="hi-IN":
        return f"{slot[1]}, {slot[2]} के पास {slot[0]:%d/%m/%Y} को {slot[0]:%H:%M} बजे भारतीय समय पर स्लॉट है। बुक करने के लिए कहें हाँ पक्का करें।"
    return f"{slot[1]} with {slot[2]} has an appointment on " + slot[0].strftime("%A %B %d at %I:%M %p") + " India time. Say yes confirm to book this slot."


@app.post("/internal/turn")
def handle(turn: Turn, x_service_token: str = Header()):
    if not compare_digest(x_service_token, os.environ["SERVICE_TOKEN"]):
        raise HTTPException(403)
    with psycopg.connect() as db:
        state = db.execute("""SELECT offered,paused,language FROM calls WHERE id=%s AND closed_at IS NULL
            AND (opened_at IS NULL OR opened_at>now()-interval '15 minutes') FOR UPDATE""", (turn.call_id,)).fetchone()
        if not state:
            raise HTTPException(404)
        fingerprint=hmac.digest(os.environ["SERVICE_TOKEN"].encode(), turn.text.strip().encode(), "sha256").hex()
        prior = db.execute("SELECT reply,input_digest,grant_id FROM turns WHERE call_id=%s AND turn_id=%s", (turn.call_id, turn.turn_id)).fetchone()
        if prior:
            if prior[1] and prior[1]!=fingerprint:
                raise HTTPException(409,"Turn ID already used for different text")
            if prior[2] and not db.execute("""SELECT 1 FROM caller_access WHERE id=%s AND used_by=%s
                AND NOT revoked AND expires_at>now()""",(prior[2],turn.call_id)).fetchone():
                return {"reply":"Verification expired. Please request a new code.","fallback_after":None}
            reply = prior[0]
        else:
            reply = reply_for(db, turn, *state)
            db.execute("""INSERT INTO turns(call_id,turn_id,reply,input_digest,grant_id) VALUES (%s,%s,%s,%s,
                (SELECT access_id FROM return_sessions WHERE call_id=%s))""",(turn.call_id,turn.turn_id,reply,fingerprint,turn.call_id))
        reply = reply.replace("and your return code is {return_code}.", "Contact the front desk for a one-time verification code.")
        fallback_after = None
        handoff = db.execute("SELECT requested_at,triage_at FROM handoffs WHERE call_id=%s", (turn.call_id,)).fetchone()
        is_triage = bool(handoff and handoff[1])
        if reply and handoff and not is_triage:
            fallback_after = max(0, (handoff[0] + HANDOFF_TIMEOUT - datetime.now(timezone.utc)).total_seconds())
    return {"reply": reply, "fallback_after": fallback_after, "triage": is_triage}


@app.get("/api/staff/events")
async def events(user=Depends(staff)):
    async def snapshots():
        cursor_id = None
        while True:
            async with await psycopg.AsyncConnection.connect() as db:
                active = await db.execute("SELECT active FROM staff_accounts WHERE username=%s", (user["username"],))
                if not (await active.fetchone())[0]:
                    return
                if cursor_id is None:
                    # Capture the cursor before the snapshot. Replaying an overlapping update is harmless.
                    cursor_id = (await (await db.execute("SELECT coalesce(max(seq),0) FROM booking_updates")).fetchone())[0]
                    cursor = await db.execute("""SELECT ref,starts FROM bookings JOIN events USING(ref)
                        ORDER BY events.seq DESC LIMIT 100""")
                    batch = [{"reference":ref,"slot":start.strftime("%d %b %Y · %H:%M IST") if start else "Cancelled"} for ref,start in await cursor.fetchall()]
                    payload = "data: " + json.dumps(batch) + "\n\n"
                else:
                    cursor = await db.execute("""SELECT seq,ref,starts FROM booking_updates
                        WHERE seq>%s ORDER BY seq LIMIT 100""",(cursor_id,))
                    changes = await cursor.fetchall()
                    payload = ": live\n\n"
                    if changes:
                        cursor_id = changes[-1][0]
                        batch = [{"reference":ref,"slot":start.strftime("%d %b %Y · %H:%M IST") if start else "Cancelled"} for _,ref,start in changes]
                        payload = "event: changes\nid: " + str(cursor_id) + "\ndata: " + json.dumps(batch) + "\n\n"
            yield payload
            await asyncio.sleep(1)
    return StreamingResponse(snapshots(),media_type="text/event-stream",headers={"Cache-Control":"no-store"})


@app.get("/api/staff/bookings/{reference}/history", dependencies=[Depends(staff)])
def appointment_history(reference: str):
    with psycopg.connect() as db:
        rows = db.execute("""SELECT old_slot,new_slot FROM appointment_changes WHERE ref=%s
            ORDER BY changed_at,turn_id""",(reference,)).fetchall()
    return [{"previous":str(old),"current":str(new)} for old,new in rows]


@app.get("/api/staff/session")
def session(user=Depends(operator)):
    return user


@app.post("/api/staff/access", dependencies=[Depends(staff)])
def issue_access(review: IdentityReview, user=Depends(staff)):
    with psycopg.connect() as db:
        return issue(db, review, user["username"])


@app.get("/api/staff/access", dependencies=[Depends(staff)])
def current_access():
    with psycopg.connect() as db:
        records = db.execute("""SELECT a.id,b.ref,a.actor,a.scope FROM caller_access a JOIN demo_patients p USING(patient_no)
            JOIN bookings b ON b.call_id=p.origin_call WHERE a.expires_at>now() AND NOT a.revoked ORDER BY a.expires_at DESC""").fetchall()
    return [dict(zip(("id","reference","actor","scope"),row)) for row in records]


@app.post("/api/staff/access/{grant}/revoke", dependencies=[Depends(staff)])
def revoke_access(grant: UUID, user=Depends(staff)):
    with psycopg.connect() as db:
        if not db.execute("UPDATE caller_access SET revoked=true,revoked_by=coalesce(revoked_by,%s) WHERE id=%s RETURNING id",(user["username"],grant,)).fetchone():
            raise HTTPException(404)
    return {"revoked": True}


class DutyAssignment(BaseModel):
    nurse: str | None


@app.get("/api/staff/triage-duty")
def duty_roster(user=Depends(supervisor)):
    with psycopg.connect() as db:
        rows = db.execute("""SELECT username,on_duty FROM staff_accounts WHERE active AND role='triage_nurse'
            ORDER BY username""").fetchall()
    return {"nurses": [name for name, _ in rows], "assigned": next((n for n, duty in rows if duty), None)}


@app.put("/api/staff/triage-duty")
def set_duty(change: DutyAssignment, user=Depends(supervisor)):
    with psycopg.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(870043)")
        db.execute("UPDATE staff_accounts SET on_duty=false WHERE on_duty")
        if change.nurse is not None and not db.execute("""UPDATE staff_accounts SET on_duty=true WHERE username=%s
                AND role='triage_nurse' AND active RETURNING username""", (change.nurse,)).fetchone():
            raise HTTPException(422, "Choose an active triage nurse")
    return {"assigned": change.nurse}


def call_triage_state(db, call):
    row = db.execute("""SELECT accepted_at,joined_at,fallback_at,resolved_at FROM handoffs
        WHERE call_id=%s AND triage_at IS NOT NULL""", (call,)).fetchone()
    return triage.status(*row) if row else None


@app.post("/api/calls/{call}/transfer")
def patient_transfer(call: UUID, body: CloseCall, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with psycopg.connect() as db:
        row = db.execute("SELECT registry_mode FROM calls WHERE id=%s AND close_digest=%s AND closed_at IS NULL",
                         (call, hashlib.sha256(body.secret.encode()).hexdigest())).fetchone()
        if not row:
            raise HTTPException(404)
        return {"status": call_triage_state(db, call),"registry_mode": row[0]}


@app.get("/internal/calls/{call}/transfer")
def voice_transfer(call: UUID, x_service_token: str = Header()):
    if not compare_digest(x_service_token, os.environ["SERVICE_TOKEN"]):
        raise HTTPException(403)
    with psycopg.connect() as db:
        return {"status": call_triage_state(db, call)}


@app.get("/api/staff/handoffs")
async def handoffs(user=Depends(operator)):
    async with await psycopg.AsyncConnection.connect() as db:
        records = await (await db.execute(
            """SELECT call_id,reason,requested_at,accepted_at,accepted_by,summary,context,triage_at,
                assigned_nurse,joined_at,fallback_at FROM handoffs WHERE resolved_by IS NULL
                AND (%s<>'triage_nurse' OR assigned_nurse=%s)
                ORDER BY (triage_at IS NOT NULL) DESC,requested_at DESC""", (user["role"],user["username"])
        )).fetchall()
    result = []
    async with api.LiveKitAPI(url="http://livekit:7880", timeout=ClientTimeout(total=3)) as livekit:
        for call, reason, requested, accepted, owner, summary, context, urgent_at, nurse, joined, fallback in records:
            if urgent_at:
                result.append({"call": str(call), "reason": reason, "urgency": "Urgent", "context": context,
                               "summary": summary, "owner": owner, "assignedNurse": nurse,
                               "destination": "Supervisor" if fallback else "Triage nurse",
                               "state": triage.status(accepted, joined, fallback, None),
                               "canAccept": triage.may_accept(user, nurse, fallback, owner),
                               "canResolve": bool((fallback and user["role"] == "supervisor") or
                                                  (joined and nurse == user["username"] and not fallback))})
                continue
            state = "Fallback open" if datetime.now(timezone.utc) - requested >= HANDOFF_TIMEOUT else "Queued"
            if accepted:
                try:
                    participant = await livekit.room.get_participant(
                        api.RoomParticipantIdentity(room=str(call), identity="staff-" + str(call)))
                    if participant.state == api.ParticipantInfo.ACTIVE and any(track.type == api.TrackType.AUDIO and not track.muted for track in participant.tracks):
                        state = "Staff microphone connected"
                    elif state != "Fallback open":
                        state = "Accepted"
                except (api.TwirpError, ClientError, TimeoutError):
                    if state != "Fallback open":
                        state = "Accepted"
            if state == "Fallback open":
                async with await psycopg.AsyncConnection.connect() as db:
                    await db.execute("UPDATE handoffs SET fallback_at=now() WHERE call_id=%s AND triage_at IS NULL AND fallback_at IS NULL AND resolved_at IS NULL", (call,))
            priority = {"Urgency or distress": "Urgent", "Needs staff assistance": "Needs review",
                        "Caller requested staff": "Routine"}.get(reason, "Needs review")
            result.append({"call": str(call), "reason": reason, "state": state, "urgency": priority,
                           "owner": owner, "summary": summary, "context": context, "canAccept": True,
                           "canResolve": bool(state == "Fallback open" and user["role"] == "supervisor")})
    return result


@app.post("/api/staff/handoffs/{call}/accept")
def accept_handoff(call: UUID, user=Depends(operator)):
    with psycopg.connect() as db:
        route = db.execute("""SELECT triage_at,assigned_nurse,fallback_at,accepted_by FROM handoffs
            WHERE call_id=%s AND resolved_at IS NULL FOR UPDATE""", (call,)).fetchone()
        if not route:
            raise HTTPException(404)
        urgent_at, nurse, fallback, owner = route
        identity = "staff-" + str(call)
        if urgent_at:
            if not triage.may_accept(user, nurse, fallback, owner):
                raise HTTPException(403, "This handoff belongs to a different responder")
            identity = triage.participant_id(call, fallback)
        elif user["role"] == "triage_nurse":
            raise HTTPException(403, "This call is with reception")
        row = db.execute("""UPDATE handoffs SET accepted_at=coalesce(accepted_at,now()),accepted_by=%s
            WHERE call_id=%s AND resolved_by IS NULL AND (accepted_by IS NULL OR accepted_by=%s OR %s='supervisor') RETURNING call_id""", (user["username"],call,user["username"],user["role"])).fetchone()
        if not row:
            raise HTTPException(404)
    token = (api.AccessToken().with_identity(identity)
             .with_grants(api.VideoGrants(room_join=True, room=str(call), can_publish_sources=["microphone"]))
             .with_ttl(timedelta(minutes=2)).to_jwt())
    return {"token": token, "rtc_url": os.getenv("PUBLIC_LIVEKIT_URL")}

class Consent(BaseModel):
    reference: str = Field(min_length=1, max_length=80)
    proxy_identity: str = Field(min_length=1, max_length=80)
    record: str = Field(min_length=1, max_length=80)
    scope: Literal["view", "reschedule"]


@app.post("/api/staff/consents")
def record_consent(data: Consent, user=Depends(supervisor)):
    fields = [value.strip() for value in (data.record, data.reference, data.proxy_identity)]
    if not all(fields):
        raise HTTPException(422, "All record identifiers are required")
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM bookings WHERE ref=%s", (fields[1],)).fetchone():
            raise HTTPException(404, "Unknown appointment")
        row = db.execute("""INSERT INTO proxy_consents(record,reference,proxy_identity,scope,recorded_by)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING record""",
            (*fields,data.scope,user["username"])).fetchone()
        if not row:
            raise HTTPException(409, "Consent record already exists")
    return {"record": row[0]}


@app.post("/api/staff/consents/{record}/withdraw")
def withdraw_consent(record: str, user=Depends(supervisor)):
    with psycopg.connect() as db:
        updated = db.execute("""UPDATE proxy_consents SET withdrawn_at=now(),withdrawn_by=%s
            WHERE record=%s AND withdrawn_at IS NULL RETURNING record""",(user["username"],record)).fetchone()
        if not updated:
            raise HTTPException(404, "No active consent")
        db.execute("""UPDATE caller_access SET revoked=true, revoked_by=%s
            WHERE consent_id=%s AND NOT revoked""",(user["username"],record))
    return {"withdrawn": True}


class Resolution(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@app.post("/api/staff/handoffs/{call}/resolve")
def resolve_fallback(call: UUID, resolution: Resolution, user=Depends(operator)):
    if user["role"] not in ("triage_nurse", "supervisor"):
        raise HTTPException(403)
    note = resolution.note.strip()
    if not note:
        raise HTTPException(422, "Enter the outcome")
    with psycopg.connect() as db:
        row = db.execute("""UPDATE handoffs SET resolved_by=%s,resolution=%s,resolved_at=now()
            WHERE call_id=%s AND resolved_at IS NULL AND
            ((fallback_at IS NOT NULL AND %s='supervisor') OR (triage_at IS NOT NULL AND fallback_at IS NULL
             AND joined_at IS NOT NULL AND assigned_nurse=%s AND %s='triage_nurse')) RETURNING call_id""",
            (user["username"],note,call,user["role"],user["username"],user["role"])).fetchone()
        if not row:
            raise HTTPException(409, "No open overdue handoff")
    return {"resolved_by": user["username"]}

class GuideSection(BaseModel):
    heading: str = Field(min_length=1, max_length=150)
    search_terms: str = Field(min_length=1, max_length=500)
    passage: str = Field(min_length=1, max_length=3000)


class ReviewedGuide(BaseModel):
    document_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    version: int = Field(ge=1)
    title: str = Field(min_length=1,max_length=180)
    sections: list[GuideSection] = Field(min_length=1,max_length=100)


@app.post("/api/staff/guides")
def publish_guide(guide: ReviewedGuide, user=Depends(supervisor)):
    if len({s.heading for s in guide.sections}) != len(guide.sections):
        raise HTTPException(422,"Section headings must be unique")
    with psycopg.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(guide.document_id,))
        latest = db.execute("SELECT max(version) FROM knowledge_sections WHERE doc_id=%s",(guide.document_id,)).fetchone()[0]
        if latest and guide.version <= latest:
            raise HTTPException(409,"Choose a new version")
        for section in guide.sections:
            db.execute("""INSERT INTO knowledge_sections(doc_id,version,heading,title,status,search_terms,passage,reviewed_by,reviewed_at)
                VALUES (%s,%s,%s,%s,'approved',%s,%s,%s,now())""",
                (guide.document_id,guide.version,section.heading,guide.title,section.search_terms,section.passage,user["username"]))
    return {"version":guide.version}


@app.post("/api/staff/guides/{document_id}/{version}/withdraw")
def withdraw_guide(document_id: str, version: int, user=Depends(supervisor)):
    with psycopg.connect() as db:
        if not db.execute("""UPDATE knowledge_sections SET status='withdrawn',reviewed_by=%s,reviewed_at=now()
            WHERE doc_id=%s AND version=%s RETURNING heading""",(user["username"],document_id,version)).fetchone():
            raise HTTPException(404,"Unknown guide version")
    return {"withdrawn":True}

class VisitUpdate(BaseModel):
    queue_status: str = Field(min_length=1,max_length=140)
    billing_status: str = Field(min_length=1,max_length=140)
    report_status: str = Field(min_length=1,max_length=140)


@app.put("/api/staff/bookings/{reference}/visit")
def update_visit(reference: str, data: VisitUpdate, user=Depends(staff)):
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM bookings WHERE ref=%s AND cancelled_at IS NULL",(reference,)).fetchone():
            raise HTTPException(404)
        db.execute("""INSERT INTO visit_status(ref,queue_status,billing_status,report_status,updated_by)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT(ref) DO UPDATE SET queue_status=excluded.queue_status,
            billing_status=excluded.billing_status,report_status=excluded.report_status,updated_by=excluded.updated_by,updated_at=now()""",
            (reference,data.queue_status,data.billing_status,data.report_status,user["username"]))
    return {"updated": True}


@app.get("/api/staff/followups",dependencies=[Depends(staff)])
def followups():
    with psycopg.connect() as db:
        return [{"reference":ref,"requested_at":when} for ref,when in
                db.execute("SELECT ref,requested_at FROM followups ORDER BY requested_at DESC").fetchall()]

@app.put("/api/staff/clinics/{clinic}/closures/{day}")
def close_clinic_day(clinic: str, day: date, user=Depends(supervisor)):
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM clinics WHERE id=%s",(clinic,)).fetchone():
            raise HTTPException(404)
        db.execute("INSERT INTO clinic_closures VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",(clinic,day,user["username"]))
    return {"closed": True}

class ReviewedIdentity(BaseModel):
    reference: str = Field(min_length=1,max_length=80)
    identity_record: str = Field(min_length=1,max_length=80)


@app.post("/api/staff/identities")
def record_identity(data: ReviewedIdentity,user=Depends(supervisor)):
    record = data.identity_record.strip()
    if not record:
        raise HTTPException(422,"Patient record required")
    with psycopg.connect() as db:
        patient=db.execute("""SELECT p.patient_no FROM demo_patients p JOIN bookings b ON b.call_id=p.origin_call
            WHERE b.ref=%s FOR UPDATE OF p""",(data.reference.strip(),)).fetchone()
        if not patient:
            raise HTTPException(404)
        db.execute("""INSERT INTO patient_identity_records(patient_no,identity_record,verified_by)
            VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",(patient[0],record,user["username"]))
        if not db.execute("SELECT 1 FROM patient_identity_records WHERE patient_no=%s AND identity_record=%s",
                          (patient[0],record)).fetchone():
            raise HTTPException(409,"This identity is already linked to another record")
    return {"reviewed":True}

@app.get("/api/staff/registry/reviews")
def registry_reviews(user=Depends(staff)):
    return registry.reviews()


@app.post("/api/staff/registry/reviews/{ref}")
def review_registry(ref: UUID, decision: registry.Decision, user=Depends(staff)):
    return registry.decide(ref,decision,user["username"])


@app.post("/api/staff/registry/profiles")
def legacy_profile(data: registry.LegacyProfile, user=Depends(supervisor)):
    return registry.enroll(data,user["username"])


@app.get("/api/staff/registry/demo-mail/{ref}")
def registry_demo_mail(ref: UUID, response: Response, user=Depends(supervisor)):
    response.headers["Cache-Control"]="no-store"
    return registry.demo_mail(ref)
