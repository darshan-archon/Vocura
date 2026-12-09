import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from secrets import compare_digest
from uuid import UUID, uuid4

import httpx
from aiohttp import ClientTimeout
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from livekit import api
from pydantic import BaseModel, Field
from knowledge import answer_question, seed_knowledge
from returning import return_turn, ensure_slots, CONFIRM
from identity import IdentityReview, issue


@asynccontextmanager
async def lifespan(app):
    with psycopg.connect() as db:
        db.execute(Path("schema.sql").read_text())
        seed_knowledge(db)
    yield


app = FastAPI(lifespan=lifespan)
basic = HTTPBasic()
HANDOFF_TIMEOUT = timedelta(seconds=90)


def staff(auth: HTTPBasicCredentials = Depends(basic)):
    if auth.username != "staff" or not compare_digest(auth.password.encode(), os.environ["STAFF_PASSWORD"].encode()):
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})


@app.post("/api/calls")
def join():
    call = str(uuid4())
    with psycopg.connect() as db:
        db.execute("INSERT INTO calls(id) VALUES (%s)", (call,))
    token = (api.AccessToken().with_identity("demo-" + call)
             .with_grants(api.VideoGrants(room_join=True, room=call))
             .with_ttl(timedelta(minutes=10)).to_jwt())
    return {"token": token}


class Turn(BaseModel):
    call_id: UUID
    turn_id: UUID
    text: str = Field(min_length=1, max_length=3000)


def booking_intent(text):
    with httpx.Client(timeout=45) as client:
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
    return "I have requested a staff member. Please stay on the call. If nobody joins, contact the front desk directly."


def reply_for(db, turn, offered, paused):
    words = " ".join(re.findall(r"[\w']+", turn.text.lower()))
    if paused:
        return ""
    if re.search(r"\b(chest pain|can't breathe|cannot breathe|emergency|urgent|distress)\b", words):
        return request_handoff(db, turn.call_id, "Urgency or distress")
    if re.search(r"\b(staff|human|nurse|front desk)\b", words):
        return request_handoff(db, turn.call_id, "Caller requested staff")
    returning = return_turn(db, turn, words)
    if returning is not None:
        return returning
    if re.search(r"\b(bring|carry|paperwork|documents|check in|checkin)\b", words) or (
        re.match(r"^(what|where|which|when|how|do i need|is there)\b", words)
        and not re.search(r"\b(slots?|available|book|reference)\b", words)
    ):
        return answer_question(db, turn)
    existing = db.execute("SELECT ref FROM bookings WHERE call_id=%s", (turn.call_id,)).fetchone()
    if existing:
        return "Your appointment is booked. Your reference is " + existing[0]
    if offered and words in CONFIRM:
        ref = "V-" + uuid4().hex[:10].upper()
        saved = db.execute("""INSERT INTO bookings(ref,call_id,starts)
            SELECT %s,id,offered FROM calls WHERE id=%s AND offer_expires_at>now()
                AND offered>now() AT TIME ZONE 'Asia/Kolkata'
            ON CONFLICT (starts) DO NOTHING RETURNING ref""", (ref, turn.call_id)).fetchone()
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        if not saved:
            return "That offer expired or another patient has taken that slot. Ask for the next available appointment."
        db.execute("INSERT INTO events(ref) VALUES (%s)", (ref,))
        patient = db.execute("INSERT INTO demo_patients(origin_call) VALUES (%s) RETURNING patient_no", (turn.call_id,)).fetchone()[0]
        return (f"Your general medicine appointment is confirmed. Your reference is {ref}. "
                f"For a return call, your demo patient number is {' '.join(str(patient))} "
                "Contact the front desk for a one-time verification code.")
    if offered:
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        return "I have cleared that offer. Ask for the next available appointment to start again."
    try:
        intent = booking_intent(turn.text)
    except (ValueError, TypeError, IndexError, KeyError, httpx.HTTPError):
        return "I could not process the request. Please try asking for the next available appointment."
    if intent == "staff":
        return request_handoff(db, turn.call_id, "Needs staff assistance")
    if intent != "book":
        return "I can help book the next available general medicine appointment. Would you like a slot?"
    ensure_slots(db)
    slot = db.execute("""SELECT starts FROM slots WHERE starts > now() AT TIME ZONE 'Asia/Kolkata'
        AND extract(isodow from starts)<6
        AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.starts=slots.starts)
        ORDER BY starts LIMIT 1""").fetchone()
    if not slot:
        return "There are no available slots."
    db.execute("UPDATE calls SET offered=%s,offer_expires_at=now()+interval '3 minutes' WHERE id=%s", (slot[0], turn.call_id))
    return "General medicine has an appointment on " + slot[0].strftime("%A %B %d at %I:%M %p") + " India time. Say yes confirm to book this slot."


@app.post("/internal/turn")
def handle(turn: Turn, x_service_token: str = Header()):
    if not compare_digest(x_service_token, os.environ["SERVICE_TOKEN"]):
        raise HTTPException(403)
    with psycopg.connect() as db:
        state = db.execute("SELECT offered,paused FROM calls WHERE id=%s FOR UPDATE", (turn.call_id,)).fetchone()
        if not state:
            raise HTTPException(404)
        prior = db.execute("SELECT reply FROM turns WHERE call_id=%s AND turn_id=%s", (turn.call_id, turn.turn_id)).fetchone()
        if prior:
            reply = prior[0]
        else:
            reply = reply_for(db, turn, *state)
            db.execute("INSERT INTO turns VALUES (%s,%s,%s)", (turn.call_id, turn.turn_id, reply))
        reply = reply.replace("and your return code is {return_code}.", "Contact the front desk for a one-time verification code.")
        fallback_after = None
        if reply:
            handoff = db.execute("SELECT requested_at FROM handoffs WHERE call_id=%s", (turn.call_id,)).fetchone()
            if handoff:
                fallback_after = max(0, (handoff[0] + HANDOFF_TIMEOUT - datetime.now(timezone.utc)).total_seconds())
    return {"reply": reply, "fallback_after": fallback_after}


@app.get("/api/staff/events", dependencies=[Depends(staff)])
async def events():
    async def snapshots():
        previous = None
        while True:
            async with await psycopg.AsyncConnection.connect() as db:
                cursor = await db.execute("""SELECT ref, starts FROM bookings JOIN events USING(ref) ORDER BY seq DESC""")
                rows = [{"reference": ref, "slot": start.strftime("%d %b %Y · %H:%M IST")} for ref, start in await cursor.fetchall()]
            if rows != previous:
                yield "data: " + json.dumps(rows) + "\n\n"
                previous = rows
            else:
                yield ": live\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(snapshots(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.get("/api/staff/session", dependencies=[Depends(staff)])
def session():
    return {"role": "staff"}


@app.post("/api/staff/access", dependencies=[Depends(staff)])
def issue_access(review: IdentityReview):
    with psycopg.connect() as db:
        return issue(db, review)


@app.get("/api/staff/access", dependencies=[Depends(staff)])
def current_access():
    with psycopg.connect() as db:
        records = db.execute("""SELECT a.id,b.ref,a.actor,a.scope FROM caller_access a JOIN demo_patients p USING(patient_no)
            JOIN bookings b ON b.call_id=p.origin_call WHERE a.expires_at>now() AND NOT a.revoked ORDER BY a.expires_at DESC""").fetchall()
    return [dict(zip(("id","reference","actor","scope"),row)) for row in records]


@app.post("/api/staff/access/{grant}/revoke", dependencies=[Depends(staff)])
def revoke_access(grant: UUID):
    with psycopg.connect() as db:
        if not db.execute("UPDATE caller_access SET revoked=true WHERE id=%s RETURNING id",(grant,)).fetchone():
            raise HTTPException(404)
    return {"revoked": True}


@app.get("/api/staff/handoffs", dependencies=[Depends(staff)])
async def handoffs():
    async with await psycopg.AsyncConnection.connect() as db:
        records = await (await db.execute(
            "SELECT call_id,reason,requested_at,accepted_at FROM handoffs ORDER BY requested_at DESC LIMIT 30"
        )).fetchall()
    result = []
    async with api.LiveKitAPI(url="http://livekit:7880", timeout=ClientTimeout(total=3)) as livekit:
        for call, reason, requested, accepted in records:
            state = "Fallback open" if datetime.now(timezone.utc) - requested >= HANDOFF_TIMEOUT else "Queued"
            if accepted:
                try:
                    participant = await livekit.room.get_participant(
                        api.RoomParticipantIdentity(room=str(call), identity="staff-" + str(call)))
                    if participant.state == api.ParticipantInfo.ACTIVE and any(track.type == api.TrackType.AUDIO and not track.muted for track in participant.tracks):
                        state = "Staff microphone connected"
                    elif state != "Fallback open":
                        state = "Accepted"
                except (api.TwirpError, TimeoutError):
                    if state != "Fallback open":
                        state = "Accepted"
            result.append({"call": str(call), "reason": reason, "state": state})
    return result


@app.post("/api/staff/handoffs/{call}/accept", dependencies=[Depends(staff)])
def accept_handoff(call: UUID):
    with psycopg.connect() as db:
        row = db.execute("""UPDATE handoffs SET accepted_at=coalesce(accepted_at,now())
            WHERE call_id=%s RETURNING call_id""", (call,)).fetchone()
        if not row:
            raise HTTPException(404)
    token = (api.AccessToken().with_identity("staff-" + str(call))
             .with_grants(api.VideoGrants(room_join=True, room=str(call), can_publish_sources=["microphone"]))
             .with_ttl(timedelta(minutes=2)).to_jwt())
    return {"token": token}
