"""The hospital system: the hospital's own records, front-office screens and the API connected systems use.

Vocura is one such connected system. It sees only what this API returns, the same way it would work with any
hospital's software, and it can be switched off on the Integrations screen."""
import asyncio
import calendar
import hashlib
import hmac
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse, Response
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

import simulate
import sms
import source as his
from seed import TESTS, extend_slots, seed

INDIA = ZoneInfo("Asia/Kolkata")
DATABASE = os.environ.get("HOSPITAL_DB", "hospital")
HERE = Path(__file__).parent


def hospital_name(language="en"):
    return (os.environ.get("HOSPITAL_NAME_HI") or "अस्पताल") if language == "hi" else (os.environ.get("HOSPITAL_NAME") or "Hospital")


def connect(**options):
    return psycopg.connect(dbname=DATABASE, **options)


def now():
    """India wall-clock time, the convention for every slot time."""
    return datetime.now(INDIA).replace(tzinfo=None)


def ensure_database():
    with psycopg.connect(dbname="postgres", autocommit=True) as db:
        if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
            db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def prepare(db):
    db.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
    if his.active():
        his.prepare(db)
    else:
        seed(db)
        extend_slots(db)
    key = os.environ.get("INTEGRATION_KEY")
    if key:  # The Vocura connection; its on/off setting survives restarts.
        db.execute("""INSERT INTO integrations(name,key_hash) VALUES ('vocura',%s)
            ON CONFLICT (name) DO UPDATE SET key_hash=excluded.key_hash""", (digest(key),))


def follow_once():
    """Bring the copy of a connected hospital's database up to date; a problem is kept for the screens and the API."""
    try:
        return his.refresh(connect, his.active())
    except (his.Down, his.MappingError) as exc:
        logging.warning("Hospital database: %s", exc)
        with connect() as db:
            db.execute("""INSERT INTO source_state(one,problem) VALUES (true,%s)
                ON CONFLICT (one) DO UPDATE SET problem=excluded.problem""", (str(exc)[:300],))


async def follow_source():
    while True:
        started = time.monotonic()
        try:
            await asyncio.to_thread(follow_once)
        except Exception:
            logging.exception("Hospital database refresh failed")
        # Never more than a fifth of the time spent reading, however large the hospital is.
        await asyncio.sleep(max(his.active().every, 4 * (time.monotonic() - started)))


def source_problem(db):
    """Why the connected hospital's records cannot be trusted right now, or None."""
    source = his.active()
    if not source:
        return None
    row = db.execute("""SELECT problem, refreshed_at IS NOT NULL AND refreshed_at > now() - %s * interval '1 second'
        FROM source_state""", (max(60, 6 * source.every),)).fetchone()
    return None if row and row[1] else (row and row[0]) or "not read yet"


async def open_new_days():
    while True:
        await asyncio.sleep(3600)
        try:
            with connect() as db:
                if not his.active():
                    extend_slots(db)
                db.execute("DELETE FROM api_log WHERE at < now() - interval '14 days'")
        except psycopg.Error:
            pass


async def run_the_day():
    """The demo front office (simulate.py): today's earlier visits checked in, seen or missed, once a minute."""
    while True:
        try:
            with connect() as db:
                simulate.step(db, now())
        except psycopg.Error:
            pass
        await asyncio.sleep(60)


async def send_texts():
    while True:
        try:
            await asyncio.to_thread(sms.send_due, connect)
        except psycopg.Error:
            pass
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    if sms.ready():
        sms.check()
    if not os.environ.get("PGOPTIONS"):  # tests run in their own schema of an existing database
        ensure_database()
    try:
        with connect() as db:
            prepare(db)
    except his.MappingError as exc:
        raise SystemExit(f"Hospital database: {exc}") from exc
    tasks = [asyncio.create_task(open_new_days())]
    if sms.ready() and not os.environ.get("PGOPTIONS"):
        tasks.append(asyncio.create_task(send_texts()))
    if his.active():
        if not os.environ.get("PGOPTIONS"):
            tasks.append(asyncio.create_task(follow_source()))
    elif not os.environ.get("PGOPTIONS") and os.environ.get("SIMULATE_DAY", "1") != "0":
        tasks.append(asyncio.create_task(run_the_day()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()


app = FastAPI(title="Hospital system", lifespan=lifespan)


class ApiError(Exception):
    def __init__(self, status, error, **extra):
        self.status, self.body = status, {"error": error, **extra}


@app.exception_handler(ApiError)
async def api_error(request, exc):
    return JSONResponse(exc.body, exc.status)


@app.exception_handler(his.Down)
async def source_down(request, exc):
    """Not a refusal: a write may have happened, so nothing is remembered and the same key may be tried again."""
    logging.warning("Hospital database: %s", exc)
    return JSONResponse({"error": "hospital_unavailable"}, 503)


# ---------------------------------------------------------------- records shared by the API and the screens

APPOINTMENT = """SELECT a.id, 'APT-' || a.id AS reference, a.status, a.visit_type, a.source, a.token,
    s.id AS slot_id, s.starts, d.id AS doctor_id, d.name AS doctor, d.name_hi AS doctor_hi, d.room,
    dp.code AS department_code, dp.name AS department, dp.name_hi AS department_hi,
    dp.location, dp.location_hi, dp.preparation, dp.preparation_hi, p.id AS patient_id, p.mrn
    FROM appointments a JOIN slots s ON s.id=a.slot_id JOIN doctors d ON d.id=s.doctor_id
    JOIN departments dp ON dp.id=d.department_id JOIN patients p ON p.id=a.patient_id"""

WEEKDAYS_HI = ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"]
MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]


def appointment(db, appointment_id):
    row = db.cursor(row_factory=dict_row).execute(APPOINTMENT + " WHERE a.id=%s", (appointment_id,)).fetchone()
    if row:
        row["starts"] = row["starts"].isoformat()
    return row


def when(starts, language):
    if language == "hi":
        hour = starts.hour % 12 or 12
        part = "सुबह" if starts.hour < 12 else "दोपहर" if starts.hour < 16 else "शाम"
        return f"{WEEKDAYS_HI[starts.weekday()]} {starts.day} {MONTHS_HI[starts.month - 1]}, {part} {hour}:{starts:%M} बजे"
    return starts.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")


def send(db, patient_id, kind, body, source):
    phone = db.execute("SELECT phone FROM patients WHERE id=%s", (patient_id,)).fetchone()[0]
    return db.execute("INSERT INTO messages(patient_id,phone,kind,body,source) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                      (patient_id, phone, kind, body, source)).fetchone()[0]


def notify(db, appointment_id, kind, source):
    """The SMS every booking change sends, whoever made the change, in the patient's language."""
    a = db.cursor(row_factory=dict_row).execute(APPOINTMENT.replace("p.mrn", "p.mrn, p.language") + " WHERE a.id=%s",
                                                (appointment_id,)).fetchone()
    hi = a["language"] == "hi"
    doctor, department = (a["doctor_hi"], a["department_hi"]) if hi else (a["doctor"], a["department"])
    time = when(a["starts"], a["language"])
    if hi:
        text = {"confirmation": f"{doctor} ({department}) के साथ आपका अपॉइंटमेंट {time} पक्का है।",
                "rescheduled": f"{doctor} ({department}) के साथ आपका अपॉइंटमेंट अब {time} है।",
                "waitlist": f"खुशखबरी! आप जिस दिन का इंतज़ार कर रहे थे, उस दिन जगह खाली हुई है। {doctor} ({department}) के साथ आपका "
                            f"अपॉइंटमेंट अब {time} है। पहले वाला समय छोड़ दिया गया है।",
                "cancelled": f"{doctor} ({department}) के साथ {time} का आपका अपॉइंटमेंट रद्द हो गया है।"}[kind]
        body = f"{hospital_name('hi')}: {text} संदर्भ {a['reference']}।"
    else:
        text = {"confirmation": f"your appointment with {doctor} ({department}) is confirmed for {time}.",
                "rescheduled": f"your appointment with {doctor} ({department}) has moved to {time}.",
                "waitlist": f"Good news! A time opened on the day you asked for. Your appointment with {doctor} "
                            f"({department}) is now {time}, and your earlier time has been released.",
                "cancelled": f"your appointment with {doctor} ({department}) on {time} is cancelled."}[kind]
        body = f"{hospital_name()}: {text} Ref {a['reference']}."
    send(db, a["patient_id"], kind, body, source)


def set_slot(db, slot_id, status, appointment_id=None):
    db.execute("UPDATE slots SET status=%s WHERE id=%s", (status, slot_id))
    db.execute("INSERT INTO changes(slot_id,slot_status,appointment_id) VALUES (%s,%s,%s)", (slot_id, status, appointment_id))


def theirs(db, slot_id, patient_id=None):
    """A slot and a patient in the connected hospital's own ids: ((doctor, slot, starts), patient)."""
    slot = db.execute("""SELECT d.source_id, s.source_id, s.starts FROM slots s JOIN doctors d ON d.id=s.doctor_id
        WHERE s.id=%s""", (slot_id,)).fetchone()
    patient = db.execute("SELECT source_id FROM patients WHERE id=%s", (patient_id,)).fetchone()
    return slot, patient and patient[0]


def ask_source(write, taken):
    """Run a write in the connected hospital's database; `taken` is the answer when it turns the write down."""
    try:
        return write()
    except his.Refused as refused:
        if str(refused) == "integration_disabled":
            raise ApiError(403, "integration_disabled") from refused
        raise ApiError(409, taken) from refused


def note(key, slot_id, patient_id, visit_type):
    if key:  # in a transaction of its own: it must outlive a booking whose answer is lost
        with connect(autocommit=True) as own:
            own.execute("""INSERT INTO source_writes(key,slot_id,patient_id,visit_type) VALUES (%s,%s,%s,%s)
                ON CONFLICT (key) DO UPDATE SET slot_id=excluded.slot_id, patient_id=excluded.patient_id""",
                        (key, slot_id, patient_id, visit_type))


def keep_booking(db, source, made, slot_id, patient_id, key, origin):
    """Our copy of a booking the hospital's database has just made."""
    appointment_id = his.keep_visit(db, source, made, slot_id, patient_id, voice=origin == "voice reception")
    db.execute("UPDATE appointments SET idempotency_key=%s, source=%s WHERE id=%s", (key, origin, appointment_id))
    his.settle(db, slot_id, None, appointment_id)
    notify(db, appointment_id, "confirmation", origin)
    return appointment_id


def recover(db, key):
    """A booking the hospital's database made while its answer to us was lost: find it and copy it now."""
    source = his.active()
    noted = source and db.execute("SELECT slot_id, patient_id FROM source_writes WHERE key=%s", (key,)).fetchone()
    if not noted:
        return None
    slot, patient = theirs(db, *noted)
    made = source.visit(slot[0], slot[2], patient)
    if not made:
        return None
    db.execute("SELECT pg_advisory_xact_lock_shared(%s)", (his.LOCK,))
    return keep_booking(db, source, made, *noted, key, "voice reception")


def book(db, slot_id, patient_id, visit_type, source, key=None):
    """Book an open slot. Returns the new appointment id, or raises ApiError for a slot that is not open."""
    connected = his.active()
    if connected:
        db.execute("SELECT pg_advisory_xact_lock_shared(%s)", (his.LOCK,))
    slot = db.execute("SELECT status, starts FROM slots WHERE id=%s FOR UPDATE", (slot_id,)).fetchone()
    if not slot:
        raise ApiError(404, "unknown_slot")
    if slot[1].date() > now().date() + timedelta(days=21):
        raise ApiError(409, "outside_booking_window")
    if slot[0] != "open" or slot[1] <= now():
        raise ApiError(409, "slot_taken")
    if not db.execute("SELECT 1 FROM patients WHERE id=%s FOR UPDATE", (patient_id,)).fetchone():
        raise ApiError(404, "unknown_patient")
    clash = db.execute("""SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
        AND a.status IN ('booked','arrived') AND s.starts=%s""", (patient_id, slot[1])).fetchone()
    if clash:
        raise ApiError(409, "patient_double_booked")
    if connected:  # the hospital's own database first; our copy only of what it accepted
        place, patient = theirs(db, slot_id, patient_id)
        note(key, slot_id, patient_id, visit_type)
        made = ask_source(lambda: connected.book(*place, patient, visit_type, now()), "slot_taken")
        return keep_booking(db, connected, made, slot_id, patient_id, key, source)
    appointment_id = db.execute("""INSERT INTO appointments(slot_id,patient_id,visit_type,source,idempotency_key)
        VALUES (%s,%s,%s,%s,%s) RETURNING id""", (slot_id, patient_id, visit_type, source, key)).fetchone()[0]
    set_slot(db, slot_id, "booked", appointment_id)
    notify(db, appointment_id, "confirmation", source)
    return appointment_id


def move(db, appointment_id, slot_id, source, reason="patient"):
    connected = his.active()
    if connected:
        db.execute("SELECT pg_advisory_xact_lock_shared(%s)", (his.LOCK,))
    row = db.execute("""SELECT a.status, a.slot_id, s.starts, a.patient_id FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE a.id=%s FOR UPDATE OF a""", (appointment_id,)).fetchone()
    if not row:
        raise ApiError(404, "unknown_appointment")
    if row[0] != "booked" or row[2] <= now():
        raise ApiError(409, "not_changeable")
    target = db.execute("SELECT status, starts FROM slots WHERE id=%s FOR UPDATE", (slot_id,)).fetchone()
    if not target:
        raise ApiError(404, "unknown_slot")
    if target[1].date() > now().date() + timedelta(days=21):
        raise ApiError(409, "outside_booking_window")
    if target[0] != "open" or target[1] <= now():
        raise ApiError(409, "slot_taken")
    db.execute("SELECT id FROM patients WHERE id=%s FOR UPDATE", (row[3],))
    if db.execute("""SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE a.patient_id=%s AND a.id<>%s AND a.status IN ('booked','arrived') AND s.starts=%s""",
        (row[3],appointment_id,target[1])).fetchone():
        raise ApiError(409,"patient_double_booked")
    if connected:
        old, patient = theirs(db, row[1], row[3])
        own = db.execute("SELECT source_id FROM appointments WHERE id=%s", (appointment_id,)).fetchone()[0]
        made = ask_source(lambda: connected.move(own, old, theirs(db, slot_id)[0], patient, now()), "slot_taken")
        db.execute("""UPDATE appointments SET slot_id=%s, source_id=%s, updated_at=now(), written_at=clock_timestamp()
            WHERE id=%s""", (slot_id, his.key(made["id"]) if made else own, appointment_id))
        his.settle(db, row[1], "open", appointment_id)
        his.settle(db, slot_id, None, appointment_id)
        return notify(db, appointment_id, "waitlist" if reason == "waitlist" else "rescheduled", source)
    db.execute("UPDATE appointments SET slot_id=%s, updated_at=now() WHERE id=%s", (slot_id, appointment_id))
    set_slot(db, row[1], "open", appointment_id)
    set_slot(db, slot_id, "booked", appointment_id)
    notify(db, appointment_id, "waitlist" if reason == "waitlist" else "rescheduled", source)


def cancel(db, appointment_id, source):
    connected = his.active()
    if connected:
        db.execute("SELECT pg_advisory_xact_lock_shared(%s)", (his.LOCK,))
    row = db.execute("""SELECT a.status, a.slot_id, s.starts, a.patient_id FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE a.id=%s FOR UPDATE OF a""", (appointment_id,)).fetchone()
    if not row:
        raise ApiError(404, "unknown_appointment")
    if row[0] != "booked" or row[2] <= now():
        raise ApiError(409, "not_changeable")
    if connected:
        place, patient = theirs(db, row[1], row[3])
        own = db.execute("SELECT source_id FROM appointments WHERE id=%s", (appointment_id,)).fetchone()[0]
        ask_source(lambda: connected.cancel(own, *place, patient, now()), "not_changeable")
    db.execute("UPDATE appointments SET status='cancelled', updated_at=now(), written_at=clock_timestamp() WHERE id=%s",
               (appointment_id,))
    if connected:
        his.settle(db, row[1], "open", appointment_id)
    else:
        set_slot(db, row[1], "open", appointment_id)
    notify(db, appointment_id, "cancelled", source)


def name_key(name):
    return " ".join(name.lower().split())


RECORDS_PER_PHONE = int(os.environ.get("VOICE_RECORDS_PER_PHONE_PER_DAY", "5"))


def new_records_allowed(db, phone):
    """Nobody has proved that the number is theirs when a call registers a patient, so one number makes only a few a day."""
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8119))", (phone,))
    if db.execute("""SELECT count(*) FROM patients WHERE phone=%s AND registered_via='voice reception'
            AND created_at>now()-interval '24 hours'""", (phone,)).fetchone()[0] >= RECORDS_PER_PHONE:
        raise ApiError(429, "too_many_registrations")


def register(db, full_name, date_of_birth, phone, sex, language, via):
    """Register a patient, or return the existing record for the same person on the same phone."""
    # Concurrent requests can carry different idempotency keys. Serialize
    # lookup and insert within their transactions, including desk registration.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8119))", (phone,))
    connected = his.active()
    if connected:
        made, created = ask_source(lambda: connected.register(full_name, date_of_birth, phone, sex, language, now()),
                                   "registration_refused")
        patient_id = his.keep_patient(db, connected, made)
        mrn = db.execute("UPDATE patients SET language=%s, registered_via=CASE WHEN %s THEN %s ELSE registered_via END "
                         "WHERE id=%s RETURNING mrn", (language, created, via, patient_id)).fetchone()[0]
        if created:
            welcome(db, patient_id, mrn, language, via)
        return patient_id, mrn, created
    existing = db.execute("""SELECT id, mrn FROM patients WHERE phone=%s AND date_of_birth=%s
        AND lower(regexp_replace(full_name, '\\s+', ' ', 'g'))=%s""", (phone, date_of_birth, name_key(full_name))).fetchone()
    if existing:
        return existing[0], existing[1], False
    patient_id, mrn = db.execute("""INSERT INTO patients(mrn,full_name,date_of_birth,sex,phone,language,registered_via)
        VALUES (nextval('mrn_numbers')::text,%s,%s,%s,%s,%s,%s) RETURNING id, mrn""",
        (" ".join(full_name.split()), date_of_birth, sex, phone, language, via)).fetchone()
    welcome(db, patient_id, mrn, language, via)
    return patient_id, mrn, True


def welcome(db, patient_id, mrn, language, via):
    spaced = " ".join(mrn)
    body = (f"{hospital_name('hi')} में आपका स्वागत है। आपका मरीज नंबर (MRN) {spaced} है।" if language == "hi"
            else f"Welcome to {hospital_name()}. Your patient number (MRN) is {spaced}.")
    send(db, patient_id, "registration", body, via)


# ---------------------------------------------------------------- the API for connected systems

def integration(authorization: str | None = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "missing_key")
    with connect() as db:
        row = db.execute("SELECT name, enabled FROM integrations WHERE key_hash=%s",
                         (digest(authorization.removeprefix("Bearer ")),)).fetchone()
        if not row:
            raise ApiError(401, "unknown_key")
        db.execute("UPDATE integrations SET last_used_at=now() WHERE name=%s", (row[0],))
    if not row[1]:
        raise ApiError(403, "integration_disabled")
    return row[0]


api = APIRouter(prefix="/api/v1", dependencies=[Depends(integration)])


# ---------------------------------------------------------------- the log of what connected systems did

# Each request is kept for 14 days with what it was for, in words staff understand, so hospital IT can see what Vocura
# did and why, on the Integrations screen. A connected system says why it asked (X-Vocura-Source): "call" while a caller
# is on the line, "messages" for patient messages, "sync" to keep its copy of the timetable current, "desk" for its
# staff screens. Desk reads repeat every few seconds and are not kept; the change feed is only timestamped.
ACTIONS = [
    ("GET", r"/(departments|doctors)", "Read departments and doctors"),
    ("GET", r"/slots", "Read open slots"),
    ("GET", r"/patients/lookup", "Looked up a mobile number"),
    ("POST", r"/patients/\d+/verify", "Checked a date of birth"),
    ("POST", r"/patients/recognize", "Checked a patient number"),
    ("POST", r"/patients/identify", "Checked a date of birth"),
    ("POST", r"/patients", "Registered a patient"),
    ("GET", r"/appointments", "Checked a booking outcome"),
    ("POST", r"/appointments", "Booked an appointment"),
    ("GET", r"/patients/\d+/appointments", "Read a patient's appointments"),
    ("POST", r"/appointments/\d+/reschedule", "Moved an appointment"),
    ("POST", r"/appointments/\d+/cancel", "Cancelled an appointment"),
    ("POST", r"/appointments/\d+/complete", "Marked a visit as seen"),
    ("GET", r"/appointments/\d+/status", "Read bill and report status"),
    ("GET", r"/patients/\d+/visits", "Read recent visits"),
    ("POST", r"/messages", "Sent an SMS"),
    ("GET", r"/schedule", "Read the day's book"),
    ("GET", r"/today", "Read today's totals"),
    ("GET", r"/messages", "Read sent SMS"),
    ("GET", r"/activity", "Read staff activity"),
    ("GET", r"/patients", "Searched patients"),
    ("GET", r"/patients/\d+/queue", "Read a patient's place in the queue"),
    ("GET", r"/patients/names", "Read patient names for a staff list"),
    ("GET", r"/patients/care", "Read which reports are ready and who is due back"),
    ("POST", r"/appointments/\d+/recalls", "Note when a patient should be seen again"),
    ("POST", r"/recalls/\d+/cancel", "Take back a reminder to be seen again"),
    ("POST", r"/appointments/\d+/lab", "Record a lab test"),
    ("GET", r"/patients/\d+", "Read a patient's record"),
]
SOURCES = ("call", "messages", "sync", "desk")


def action_of(method, path):
    return next((words for verb, pattern, words in ACTIONS if verb == method and re.fullmatch(pattern, path)), None)


def ids_in(path, body):
    """(patient id, appointment id) a request was about, from its path or its answer."""
    patient = re.match(r"/patients/(\d+)", path)
    visit = re.match(r"/appointments/(\d+)", path)
    patient, visit = (int(patient[1]) if patient else None), (int(visit[1]) if visit else None)
    if isinstance(body, dict):
        patient = patient or body.get("patient_id") or (body.get("id") if path == "/patients" else None)
        visit = visit or (body.get("id") if path == "/appointments" else None)
        found = body.get("patients")
        if isinstance(found, list) and len(found) == 1:
            patient = found[0].get("id")
    return patient, visit


def remember(source, method, path, status, ms, body, trace=None):
    with connect() as db:
        if path == "/changes":
            db.execute("UPDATE integrations SET changes_read_at=now() WHERE name='vocura'")
            return
        patient, visit = ids_in(path, body)
        error = body.get("error") if isinstance(body, dict) and status >= 300 else None
        db.execute("""INSERT INTO api_log(source, method, path, action, status, ms, patient_id, appointment_id, error, trace)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (source, method, re.sub(r"\d+", "{id}", path),
            action_of(method, path) or f"{method} {path}", status, ms, patient, visit, error, trace))


@app.middleware("http")
async def log_api(request: Request, call_next):
    if not request.url.path.startswith("/api/v1/"):
        return await call_next(request)
    started = time.monotonic()
    response = await call_next(request)
    source = request.headers.get("x-vocura-source")
    source = source if source in SOURCES else "other"
    if source == "desk" or response.status_code == 401:
        return response
    trace = request.headers.get("x-trace-id", "")
    trace = trace if re.fullmatch(r"[0-9a-f]{16}", trace) else None
    content = b"".join([chunk async for chunk in response.body_iterator])
    try:
        body = json.loads(content) if content else None
    except ValueError:
        body = None
    path = request.url.path.removeprefix("/api/v1")
    try:
        await asyncio.to_thread(remember, source, request.method, path, response.status_code,
                                round((time.monotonic() - started) * 1000), body, trace)
    except psycopg.Error:
        pass  # the log never stops a request
    return Response(content, response.status_code, headers=dict(response.headers), media_type=response.media_type)


def replay(db, key, action):
    """A write already done under this key is answered exactly as before."""
    if not key:
        raise ApiError(400, "idempotency_key_required")
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
    row = db.execute("SELECT action, status, body FROM idempotent_writes WHERE key=%s", (key,)).fetchone()
    if row and row[0] != action:
        raise ApiError(422, "idempotency_key_reused")
    return row and JSONResponse(row[2], row[1])


def answer(db, key, action, status, body, fingerprint):
    db.execute("INSERT INTO idempotent_writes(key,action,status,body,fingerprint) VALUES (%s,%s,%s,%s,%s)", (key, action, status, Jsonb(body),fingerprint))
    return JSONResponse(body, status)


def attempt(db, key, action, write, payload):
    """Run a write under an idempotency key; a refusal (slot taken) is remembered too, so a retry gets it again."""
    encoded = json.dumps(payload,sort_keys=True,separators=(",",":"),default=str).encode()
    fingerprint = hashlib.sha256(encoded).hexdigest()
    done = replay(db, key, action)
    if done:
        previous = db.execute("SELECT fingerprint FROM idempotent_writes WHERE key=%s",(key,)).fetchone()[0]
        if previous is not None and previous != fingerprint:
            raise ApiError(422, "idempotency_key_reused")
        return done
    try:
        with db.transaction():
            status, body = write()
    except ApiError as refused:
        return answer(db, key, action, refused.status, refused.body, fingerprint)
    return answer(db, key, action, status, body, fingerprint)


def up_to_date(db):
    """An old copy, or one still being read for the first time, must not look current: Vocura offers nothing from it."""
    if source_problem(db):
        raise his.Down("the copy is out of date")


@api.get("/demo-verification")
def demo_verification():
    """The API cannot enable this by itself or use it with a real source."""
    return {"synthetic": os.getenv("VOCURA_ENV") == "development"
            and os.getenv("VOCURA_DEMO_NO_SMS") == "1"
            and not any(os.getenv(k) for k in ("HOSPITAL_SOURCE", "HOSPITAL_SOURCE_URL", "SMS_GATEWAY_URL"))}


@api.get("/departments")
def departments():
    with connect(row_factory=dict_row) as db:
        return db.execute("SELECT * FROM departments ORDER BY id").fetchall()


@api.get("/doctors")
def doctors():
    with connect(row_factory=dict_row) as db:
        return db.execute("""SELECT d.id, d.code, d.name, d.name_hi, d.department_id, dp.code AS department_code,
            d.qualification, d.room, d.languages, d.gender FROM doctors d JOIN departments dp ON dp.id=d.department_id
            WHERE d.active ORDER BY d.id""").fetchall()


@api.get("/slots")
def slots(doctor: int | None = None, start: datetime | None = Query(None, alias="from"),
          end: datetime | None = Query(None, alias="to"), status: Literal["open", "booked", "blocked", "any"] = "open"):
    start = start or now()
    end = end or start + timedelta(days=21)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        up_to_date(db)
        cursor = db.execute("SELECT coalesce(max(seq),0) FROM changes").fetchone()[0]
        rows = db.execute("""SELECT id, doctor_id, starts, status FROM slots WHERE starts>=%s AND starts<%s
            AND (%s::int IS NULL OR doctor_id=%s) AND (%s='any' OR status=%s) ORDER BY starts, doctor_id""",
            (start, end, doctor, doctor, status, status)).fetchall()
    return {"cursor": cursor, "slots": [{"id": i, "doctor_id": d, "starts": s.isoformat(), "status": st} for i, d, s, st in rows]}


@api.get("/changes")
def changes(after: int = 0, limit: int = Query(500, le=2000)):
    with connect() as db:
        up_to_date(db)
        rows = db.execute("""SELECT c.seq, c.slot_id, s.doctor_id, s.starts, c.slot_status FROM changes c
            JOIN slots s ON s.id=c.slot_id WHERE c.seq>%s ORDER BY c.seq LIMIT %s""", (after, limit)).fetchall()
        head = db.execute("SELECT coalesce(max(seq),0) FROM changes").fetchone()[0]
    # A cursor ahead of the feed means the hospital's records were reset: the client should read every slot again.
    return {"cursor": rows[-1][0] if rows else head, "reset": after > head,
            "changes": [{"seq": q, "slot_id": i, "doctor_id": d, "starts": s.isoformat(), "slot_status": st}
                        for q, i, d, s, st in rows]}


def phone_digits(value):
    digits = "".join(c for c in value if c.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


@api.get("/patients/lookup")
def lookup(phone: str):
    source = his.active()
    if source:
        found = source.patients_by_phone(phone_digits(phone)) if len(phone_digits(phone)) == 10 else []
        with connect() as db:
            kept = [(his.keep_patient(db, source, row), his.words(row["name"]).split(" ")[0]) for row in found]
        return {"patients": [{"id": i, "first_name": n} for i, n in sorted(kept)]}
    with connect() as db:
        rows = db.execute("SELECT id, split_part(full_name,' ',1) FROM patients WHERE phone=%s ORDER BY id",
                          (phone_digits(phone),)).fetchall()
    # First names only: enough to tell family members apart, never a full record.
    return {"patients": [{"id": i, "first_name": n} for i, n in rows]}


class PatientNumber(BaseModel):
    mrn: str = Field(pattern=r"^[0-9]{7,12}$", repr=False)
    line: str | None = Field(None, pattern=r"^[0-9]{10}$", repr=False)


@api.post("/patients/recognize")
def recognize(body: PatientNumber):
    """Exact lookup for the authenticated reception service. The identifier is never a proof of identity.
    Return age for child safeguards and a line match, never the date of birth or the registered number."""
    source = his.active()
    with connect() as db:
        if source:
            column = "mrn" if re.search(r"\bmrn\b", source.queries["patients"], re.I) else "id"
            matches = source.rows("patients", f"WHERE q.{column} = :mrn", mrn=body.mrn)
            if len(matches) != 1 or (his.key(matches[0].get("mrn")) or his.key(matches[0]["id"])) != body.mrn:
                return {"patient": None}
            his.keep_patient(db, source, matches[0])
        row = db.execute("""SELECT id, split_part(full_name,' ',1), date_of_birth, phone FROM patients
            WHERE mrn=%s""", (body.mrn,)).fetchone()
    if not row or not row[2]:
        return {"patient": None}
    return {"patient": {"id": row[0], "first_name": row[1], "age": age(row[2]),
                        "same_line": bool(body.line and row[3] == body.line)}}


class Verify(BaseModel):
    date_of_birth: date


@api.post("/patients/{patient_id}/verify")
def verify(patient_id: int, body: Verify):
    with connect() as db:
        born = db.execute("SELECT date_of_birth FROM patients WHERE id=%s FOR UPDATE", (patient_id,)).fetchone()
        if not born:
            raise ApiError(404, "unknown_patient")
        failures, today = db.execute("""SELECT count(*) FILTER (WHERE at>now()-interval '15 minutes'), count(*)
            FROM verification_failures WHERE patient_id=%s AND at>now()-interval '24 hours'""", (patient_id,)).fetchone()
        wait = 15 if failures >= 3 else 0
        if today >= 10:  # the daily limit lifts when the tenth newest wrong answer is a day old
            wait = max(wait, db.execute("""SELECT ceil(extract(epoch FROM at+interval '24 hours'-now())/60)::int
                FROM verification_failures WHERE patient_id=%s ORDER BY at DESC OFFSET 9 LIMIT 1""", (patient_id,)).fetchone()[0])
        if wait:
            raise ApiError(429, "locked", retry_after_minutes=wait)
        if born[0] == body.date_of_birth:
            return {"verified": True}
        db.execute("INSERT INTO verification_failures(patient_id) VALUES (%s)", (patient_id,))
        return {"verified": False, "attempts_left": min(2 - failures, 9 - today)}


class Identify(BaseModel):
    phone: str
    date_of_birth: date


@api.post("/patients/identify")
def identify(body: Identify):
    """Who has this mobile number and this date of birth? The answer, the limits and the work are the same for a number
    nobody has and for a wrong date on one that is taken, so neither can be told from the other."""
    phone = phone_digits(body.phone)
    if len(phone) != 10:
        raise ApiError(422, "invalid_phone")
    source = his.active()
    seen = source.patients_by_phone(phone) if source else ()
    number = hashlib.sha256(phone.encode()).hexdigest()
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8120))", (number,))
        for row in seen:
            his.keep_patient(db, source, row)
        recent, today, tenth = db.execute("""SELECT count(*) FILTER (WHERE at>now()-interval '15 minutes'), count(*),
            (SELECT ceil(extract(epoch FROM at+interval '24 hours'-now())/60)::int FROM phone_failures
             WHERE phone=%s AND at>now()-interval '24 hours' ORDER BY at DESC OFFSET 9 LIMIT 1)
            FROM phone_failures WHERE phone=%s AND at>now()-interval '24 hours'""", (number, number)).fetchone()
        if recent >= 3 or today >= 10:
            raise ApiError(429, "locked", retry_after_minutes=max(15 if recent >= 3 else 0, tenth or 0))
        rows = db.execute("""SELECT id, split_part(full_name,' ',1) FROM patients WHERE phone=%s AND date_of_birth=%s
            ORDER BY id""", (phone, body.date_of_birth)).fetchall()
        if not rows:
            db.execute("DELETE FROM phone_failures WHERE at<now()-interval '2 days'")
            db.execute("INSERT INTO phone_failures(phone) VALUES (%s)", (number,))
    return {"patients": [{"id": i, "first_name": n} for i, n in rows]}


class NewPatient(BaseModel):
    full_name: str = Field(min_length=2, max_length=80)
    date_of_birth: date
    phone: str
    sex: Literal["F", "M", "O"] | None = None
    language: Literal["en", "hi"] = "en"

    @field_validator("phone")
    @classmethod
    def ten_digits(cls, value):
        digits = phone_digits(value)
        if len(digits) != 10:
            raise ValueError("a 10-digit mobile number is required")
        return digits

    @field_validator("date_of_birth")
    @classmethod
    def plausible(cls, value):
        if not date(1900, 1, 1) <= value <= now().date():
            raise ValueError("date of birth is out of range")
        return value


@api.post("/patients")
def new_patient(body: NewPatient, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            new_records_allowed(db, body.phone)
            patient_id, mrn, created = register(db, body.full_name, body.date_of_birth, body.phone, body.sex,
                                                body.language, "voice reception")
            return (201 if created else 200), {"id": patient_id, "mrn": mrn, "created": created}
        if key:
            return attempt(db, "patients:" + key, "register", write, body.model_dump())
        status, data = write()
        return JSONResponse(data, status)


class NewAppointment(BaseModel):
    slot_id: int
    patient_id: int
    visit_type: Literal["new", "follow-up", "referral"] = "new"


@api.post("/appointments")
def new_appointment(body: NewAppointment, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            made = book(db, body.slot_id, body.patient_id, body.visit_type, "voice reception", key)
            return 201, appointment(db, made)
        return attempt(db, key and "appointments:" + key, "book", write, body.model_dump())


@api.get("/appointments")
def find_appointment(idempotency_key: str):
    with connect() as db:
        row = db.execute("SELECT id FROM appointments WHERE idempotency_key=%s", (idempotency_key,)).fetchone()
        found = row[0] if row else recover(db, idempotency_key)
        return [appointment(db, found)] if found else []


def read_again(patient_id, needed=True):
    """The patient's visits as the connected hospital's database has them now. `needed`: an old copy will not do."""
    source = his.active()
    if source:
        try:
            with connect() as db:
                his.refresh_patient(db, source, patient_id)
        except his.Down:
            if needed:
                raise


@api.get("/patients/{patient_id}/appointments")
def patient_appointments(patient_id: int, upcoming: bool = True):
    read_again(patient_id)
    with connect() as db:
        ids = db.execute("""SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
            AND (NOT %s OR (a.status IN ('booked','arrived') AND s.starts>=%s)) ORDER BY s.starts""",
                         (patient_id, upcoming, now() - timedelta(hours=2))).fetchall()
        return [appointment(db, i) for (i,) in ids]


def check_target(db, appointment_id, expected_slot):
    if expected_slot is not None:
        row = db.execute("SELECT slot_id FROM appointments WHERE id=%s FOR UPDATE",(appointment_id,)).fetchone()
        if not row or row[0] != expected_slot:
            raise ApiError(409,"appointment_changed")


class Cancel(BaseModel):
    expected_slot: int


class Move(BaseModel):
    expected_slot: int | None = None
    slot_id: int
    # waitlist: the patient asked for an earlier day and was booked later as a backup; a time on that day opened.
    reason: Literal["patient", "waitlist"] = "patient"


@api.post("/appointments/{appointment_id}/reschedule")
def reschedule(appointment_id: int, body: Move, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            check_target(db, appointment_id, body.expected_slot)
            move(db, appointment_id, body.slot_id, "voice reception", body.reason)
            return 200, appointment(db, appointment_id)
        return attempt(db, key and "reschedule:" + key, "reschedule", write, [appointment_id,body.model_dump()])


@api.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(appointment_id: int, body: Cancel | None = None, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            check_target(db, appointment_id, body.expected_slot if body else None)
            cancel(db, appointment_id, "voice reception")
            return 200, appointment(db, appointment_id)
        return attempt(db, key and "cancel:" + key, "cancel", write, [appointment_id,body.model_dump() if body else None])


@api.post("/appointments/{appointment_id}/complete")
def complete_appointment(appointment_id: int):
    """Staff say the doctor has seen this patient. Asked again, it changes nothing. A connected hospital marks visits in its
    own system. A visit on a later day can be completed only in the synthetic demo, so that a demo need not wait for it."""
    if his.active():
        raise ApiError(409, "completed_in_the_hospital_system")
    with connect() as db:
        row = db.execute("""SELECT a.status, s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id
            WHERE a.id=%s FOR UPDATE OF a""", (appointment_id,)).fetchone()
        if not row:
            raise ApiError(404, "unknown_appointment")
        if row[0] != "completed":
            if row[0] not in ("booked", "arrived"):
                raise ApiError(409, "not_changeable")
            if row[1].date() > now().date() and not demo_verification()["synthetic"]:
                raise ApiError(409, "this_visit_is_on_a_later_day")
            db.execute("UPDATE appointments SET status='completed', updated_at=now() WHERE id=%s", (appointment_id,))
            db.execute("INSERT INTO bills VALUES (%s,500,'payment due') ON CONFLICT DO NOTHING", (appointment_id,))
            db.execute("INSERT INTO desk_activity(actor,action,detail) VALUES ('reception desk','complete',%s)", (f"APT-{appointment_id}",))
        return appointment(db, appointment_id)


# ------------------------------------------------------------------ after the visit: lab reports, and being seen again

TOPICS = {
    "return": {"visit": ("Follow-up visit", "फ़ॉलो-अप विज़िट")},
    "long-term": {"diabetes": ("Diabetes check-up", "डायबिटीज़ की जाँच"), "blood-pressure": ("Blood pressure check-up", "ब्लड प्रेशर की जाँच"),
                  "thyroid": ("Thyroid check-up", "थायरॉइड की जाँच"), "heart": ("Heart check-up", "हृदय की जाँच"),
                  "asthma": ("Asthma check-up", "अस्थमा की जाँच")},
    "vaccine": {"mmr": ("MMR vaccine", "एमएमआर का टीका"), "dtp": ("DTP vaccine", "डीटीपी का टीका"), "polio": ("Polio vaccine", "पोलियो का टीका"),
                "typhoid": ("Typhoid vaccine", "टाइफ़ॉइड का टीका"), "hepatitis-b": ("Hepatitis B vaccine", "हेपेटाइटिस बी का टीका"),
                "flu": ("Flu vaccine", "फ़्लू का टीका")},
}
CAME_EARLY, OVERDUE = timedelta(days=30), timedelta(days=7)     # seen this long before the date counts; still due this long after it


def months_on(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return day.replace(year=year, month=month + 1, day=min(day.day, calendar.monthrange(year, month + 1)[1]))


def next_due(due, every, seen, today):
    """The date a recall is now about, or None when it is over. `seen`: their latest later visit with that doctor."""
    first, turns = due, 0
    while due < today - OVERDUE or (seen and seen >= due - CAME_EARLY):
        if not every:
            return None
        turns += 1
        due = months_on(first, turns * every)       # from the first date, so that the 31st does not drift
    return due


def care_of(db, patients):
    """Reports that became ready in the last two days, and everybody due to be seen again."""
    visit = """a.id, s.starts, p.id, p.full_name, p.mrn, d.id, d.name, d.name_hi FROM {} x JOIN appointments a ON a.id=x.appointment_id
        JOIN slots s ON s.id=a.slot_id JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=s.doctor_id WHERE a.patient_id=ANY(%s)"""
    keys = ("appointment_id", "starts", "patient_id", "patient", "mrn", "doctor_id", "doctor", "doctor_hi")
    found = [{"id": f"lab-{number}", "kind": "report", "label": test, "label_hi": test, "due": ready.astimezone(INDIA).date(), "every_months": None,
              **dict(zip(keys, row))} for number, test, ready, *row in db.execute(
        f"""SELECT x.id, x.test, x.updated_at, {visit.format("lab_orders")}
            AND x.status='ready for collection' AND x.updated_at>now()-interval '2 days' ORDER BY x.id""", (patients,)).fetchall()]
    for number, kind, topic, due, every, seen, *row in db.execute(
            f"""SELECT x.id, x.kind, x.topic, x.due, x.every_months, (SELECT max(t.starts)::date FROM appointments b JOIN slots t ON t.id=b.slot_id
                    WHERE b.patient_id=a.patient_id AND t.doctor_id=s.doctor_id AND b.status='completed' AND t.starts>s.starts), {visit.format("recalls")}
                AND x.cancelled_at IS NULL ORDER BY x.due, x.id""", (patients,)).fetchall():
        due = next_due(due, every, seen, now().date())
        if due:
            label, label_hi = TOPICS[kind].get(topic, (topic, topic))
            found.append({"id": f"recall-{number}", "kind": kind, "label": label, "label_hi": label_hi, "due": due, "every_months": every, **dict(zip(keys, row))})
    return found


class Recall(BaseModel):
    kind: Literal["return", "long-term", "vaccine"]
    topic: str = Field(max_length=30)
    due: date
    every_months: int | None = Field(None, ge=1, le=24)


@api.post("/appointments/{appointment_id}/recalls", status_code=201)
def add_recall(appointment_id: int, body: Recall):
    """The doctor of a finished visit wants to see them again. The same one asked again only changes its date."""
    if body.topic not in TOPICS[body.kind] or (body.every_months and body.kind != "long-term"):
        raise ApiError(422, "unknown_topic")
    if not now().date() < body.due <= now().date() + timedelta(days=731):
        raise ApiError(422, "date_out_of_range")
    with connect() as db:
        row = db.execute("SELECT status, patient_id FROM appointments WHERE id=%s", (appointment_id,)).fetchone()
        if not row:
            raise ApiError(404, "unknown_appointment")
        if row[0] != "completed":
            raise ApiError(409, "visit_not_finished")
        number = db.execute("""INSERT INTO recalls(appointment_id,kind,topic,due,every_months) VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT (appointment_id,kind,topic) WHERE cancelled_at IS NULL DO UPDATE SET due=excluded.due, every_months=excluded.every_months
            RETURNING id""", (appointment_id, body.kind, body.topic, body.due, body.every_months)).fetchone()[0]
        db.execute("INSERT INTO desk_activity(actor,action,detail) VALUES ('reception desk','recall',%s)", (f"APT-{appointment_id}",))
        return next(item for item in care_of(db, [row[1]]) if item["id"] == f"recall-{number}")


@api.post("/recalls/{recall_id}/cancel")
def cancel_recall(recall_id: int):
    with connect() as db:
        if not db.execute("UPDATE recalls SET cancelled_at=coalesce(cancelled_at,now()) WHERE id=%s RETURNING 1", (recall_id,)).fetchone():
            raise ApiError(404, "unknown_recall")
    return {"cancelled": True}


class Lab(BaseModel):
    test: str = Field(max_length=60)
    status: Literal["processing", "ready for collection"]


@api.post("/appointments/{appointment_id}/lab")
def set_lab(appointment_id: int, body: Lab):
    """A lab test of this visit is ordered, or its report is ready. Never the result. A connected hospital's own lab says this."""
    if his.active():
        raise ApiError(409, "reports_are_kept_in_the_hospital_system")
    with connect() as db:
        row = db.execute("SELECT status FROM appointments WHERE id=%s FOR UPDATE", (appointment_id,)).fetchone()
        if not row:
            raise ApiError(404, "unknown_appointment")
        if row[0] != "completed":
            raise ApiError(409, "visit_not_finished")
        known = db.execute("SELECT status FROM lab_orders WHERE appointment_id=%s AND test=%s", (appointment_id, body.test)).fetchone()
        if known and known[0] != body.status:
            db.execute("UPDATE lab_orders SET status=%s, updated_at=now() WHERE appointment_id=%s AND test=%s", (body.status, appointment_id, body.test))
        elif not known:
            if body.test not in TESTS:
                raise ApiError(422, "unknown_test")
            db.execute("INSERT INTO lab_orders(appointment_id,test,status) VALUES (%s,%s,%s)", (appointment_id, body.test, body.status))
    return {"test": body.test, "status": body.status}


@api.get("/appointments/{appointment_id}/receipt/{action}")
def change_receipt(appointment_id: int, action: Literal["cancel","reschedule"],
                   key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128)):
    """Only report a confirmed write which still describes the requested visit."""
    with connect() as db:
        row = db.execute("""SELECT body FROM idempotent_writes
            WHERE key=%s AND action=%s AND status=200""",(action+":"+key,action)).fetchone()
        if not row or row[0].get("id") != appointment_id:
            raise ApiError(404, "change_unconfirmed")
        current = appointment(db, appointment_id)
        if not current or any(current[k] != row[0].get(k) for k in ("patient_id","slot_id","status")):
            raise ApiError(409, "appointment_changed")
        return current


@api.get("/appointments/{appointment_id}/status")
def appointment_status(appointment_id: int):
    with connect(row_factory=dict_row) as db:
        found = appointment(db, appointment_id)
        if not found:
            raise ApiError(404, "unknown_appointment")
        bill = db.execute("SELECT amount, status FROM bills WHERE appointment_id=%s", (appointment_id,)).fetchone()
        lab = db.execute("SELECT test, status FROM lab_orders WHERE appointment_id=%s ORDER BY id", (appointment_id,)).fetchall()
    return {"appointment": found, "bill": bill, "lab": lab}


@api.get("/patients/{patient_id}/visits")
def recent_visits(patient_id: int):
    """Completed visits of the last 60 days, newest first, with bill and lab status: what callers ask about."""
    read_again(patient_id)
    with connect() as db:
        ids = db.execute("""SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
            AND a.status='completed' AND s.starts>%s ORDER BY s.starts DESC LIMIT 5""",
                         (patient_id, now() - timedelta(days=60))).fetchall()
    return [appointment_status(i) for (i,) in ids]


@api.get("/patients/{patient_id}/queue")
def queue_place(patient_id: int):
    """Today's visits still to be seen, soonest first, and for one that has checked in how many are ahead for that doctor.
    Nobody else in the queue is named or counted by anything but their number."""
    read_again(patient_id)
    today = now().date()
    with connect() as db:
        mine = db.execute("""SELECT a.id, a.status, a.token, s.starts, s.doctor_id FROM appointments a JOIN slots s ON s.id=a.slot_id
            WHERE a.patient_id=%s AND a.status IN ('booked','arrived') AND s.starts::date=%s ORDER BY s.starts""",
                          (patient_id, today)).fetchall()
        return [{"appointment": appointment(db, number), "ahead": db.execute("""SELECT count(*) FROM appointments a
            JOIN slots s ON s.id=a.slot_id WHERE a.status='arrived' AND s.doctor_id=%s AND s.starts::date=%s AND a.id<>%s
            AND (coalesce(a.token,2147483647), s.starts) < (coalesce(%s,2147483647), %s)""",
            (doctor, today, number, token, starts)).fetchone()[0] if status == "arrived" else None}
            for number, status, token, starts, doctor in mine]


class Message(BaseModel):
    patient_id: int
    # verification: a one-time code during a call. reminder, follow-up, no-show: outreach a hospital supervisor
    # approved in the connected system (or switched to automatic there).
    kind: Literal["verification", "reminder", "follow-up", "no-show"]
    body: str = Field(min_length=1, max_length=600)


@api.post("/messages", status_code=201)
def message(body: Message, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            # The row lock makes parallel requests count one another's codes.
            if not db.execute("SELECT 1 FROM patients WHERE id=%s FOR UPDATE", (body.patient_id,)).fetchone():
                raise ApiError(404, "unknown_patient")
            if body.kind == "verification":
                hour, today = db.execute("""SELECT count(*) FILTER (WHERE created_at>now()-interval '1 hour'), count(*)
                    FROM messages WHERE patient_id=%s AND kind='verification' AND created_at>now()-interval '24 hours'""",
                    (body.patient_id,)).fetchone()
                if hour >= 5 or today >= 12:
                    raise ApiError(429, "too_many_codes")
            made = send(db, body.patient_id, body.kind, body.body, "voice reception")
            # "sent" is kept for older clients; it means accepted for sending. Delivery is reported by the gateway.
            return 201, {"sent": True, "patient_id": body.patient_id, "message_id": made, "status": "queued"}
        if key:
            return attempt(db, "messages:" + key, "message", write, body.model_dump())
        status, data = write()
        return JSONResponse(data, status)


# ---------------------------------------------------------------- front-office reads for the connected system's staff
# What a front desk needs to recognise a patient: name, MRN, age and language. Never the date of birth, never the
# full phone number, never clinical notes.

def age(born):
    if born is None:
        return None
    today = now().date()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def card(patient_id, name, mrn, born=None, sex=None, language=None, phone=None):
    found = {"id": patient_id, "name": name, "mrn": mrn}
    if born:
        found.update(age=age(born), sex=sex, language=language, phone="•••••• " + phone[-4:])
    elif language:
        found["language"] = language
    return found


def shown(kind, body):
    """A one-time code is for the patient's phone only; staff screens see that one was sent."""
    return "".join("•" if c.isdigit() else c for c in body) if kind == "verification" else body


@api.get("/schedule")
def schedule(day: date | None = None):
    """One day of the appointment book: every doctor's slots, and who is booked in each."""
    day = day or now().date()
    with connect(row_factory=dict_row) as db:
        doctors = db.execute("""SELECT d.id, d.code, d.name, d.name_hi, d.room, dp.code AS department_code,
            dp.name AS department, dp.name_hi AS department_hi, dp.location, dp.location_hi, dp.preparation,
            dp.preparation_hi FROM doctors d JOIN departments dp ON dp.id=d.department_id ORDER BY dp.id, d.id""").fetchall()
        rows = db.execute("""SELECT s.id, s.doctor_id, s.starts, s.status, a.id AS appointment, a.status AS visit,
            a.visit_type, a.source, a.token, p.id AS patient, p.full_name, p.mrn, p.language
            FROM slots s LEFT JOIN appointments a ON a.slot_id=s.id AND a.status<>'cancelled'
            LEFT JOIN patients p ON p.id=a.patient_id WHERE s.starts::date=%s ORDER BY s.starts, s.doctor_id""",
                          (day,)).fetchall()
    by_doctor = {d["id"]: {**d, "slots": []} for d in doctors}
    for r in rows:
        by_doctor[r["doctor_id"]]["slots"].append({
            "id": r["id"], "starts": r["starts"].isoformat(), "status": r["status"],
            "appointment": {"id": r["appointment"], "reference": f"APT-{r['appointment']}", "status": r["visit"],
                            "visit_type": r["visit_type"], "source": r["source"], "token": r["token"],
                            "patient": card(r["patient"], r["full_name"], r["mrn"], language=r["language"])}
            if r["appointment"] else None})
    return {"day": day.isoformat(), "now": now().isoformat(timespec="seconds"),
            "doctors": [d for d in by_doctor.values() if d["slots"]]}


@api.get("/departments/overview")
def departments_overview(day: date | None = None):
    """Each doctor's day by the numbers, the week ahead's fill, and the next free time: how busy each department is."""
    day, at = day or now().date(), now()
    with connect(row_factory=dict_row) as db:
        rows = db.execute("""SELECT d.id, d.code, d.name, d.room, d.qualification, d.languages, dp.code AS department_code,
            dp.name AS department, dp.location,
            count(s.id) FILTER (WHERE s.starts::date=%(day)s AND s.status<>'blocked') AS slots,
            count(a.id) FILTER (WHERE s.starts::date=%(day)s) AS booked,
            count(a.id) FILTER (WHERE s.starts::date=%(day)s AND a.status='arrived') AS waiting,
            count(a.id) FILTER (WHERE s.starts::date=%(day)s AND a.status='completed') AS seen,
            count(a.id) FILTER (WHERE s.starts::date=%(day)s AND a.status='no-show') AS missed,
            count(a.id) FILTER (WHERE s.starts::date=%(day)s AND a.source='voice reception') AS by_voice,
            count(a.id) FILTER (WHERE s.starts::date=%(day)s AND a.visit_type='new') AS new_visits,
            count(s.id) FILTER (WHERE s.starts::date=%(day)s AND s.status='blocked') AS blocked,
            count(s.id) FILTER (WHERE s.starts::date=%(day)s AND s.status='open' AND s.starts>%(at)s) AS free_left,
            count(s.id) FILTER (WHERE s.starts::date>=%(day)s AND s.starts::date<%(day)s+7 AND s.status<>'blocked') AS week_slots,
            count(s.id) FILTER (WHERE s.starts::date>=%(day)s AND s.starts::date<%(day)s+7 AND s.status='booked') AS week_booked,
            min(s.starts) FILTER (WHERE s.status='open' AND s.starts>%(at)s) AS next_free,
            min(s.starts) FILTER (WHERE s.starts::date=%(day)s AND s.status<>'blocked') AS first_slot,
            max(s.starts) FILTER (WHERE s.starts::date=%(day)s AND s.status<>'blocked') AS last_slot
            FROM doctors d JOIN departments dp ON dp.id=d.department_id
            LEFT JOIN slots s ON s.doctor_id=d.id AND s.starts>=least(%(day)s::timestamp, %(at)s::date::timestamp)
                AND s.starts<greatest(%(day)s, %(at)s::date)+21
            LEFT JOIN appointments a ON a.slot_id=s.id AND a.status<>'cancelled'
            WHERE d.active GROUP BY d.id, dp.id ORDER BY dp.id, d.id""", {"day": day, "at": at}).fetchall()
    for row in rows:
        for key in ("next_free", "first_slot", "last_slot"):
            row[key] = row[key] and row[key].isoformat()
    return {"day": day.isoformat(), "now": at.isoformat(timespec="seconds"), "doctors": rows}


@api.get("/departments/history")
def departments_history(days: int = Query(14, ge=7, le=60), until: date | None = None):
    """Each department day by day over the last `days` days up to `until` (today by default): the times on offer, the
    visits booked, how many were seen, missed or cancelled, and how many were booked by voice. Counts only, no patients."""
    until = until or now().date()
    start = until - timedelta(days=days - 1)
    with connect(row_factory=dict_row) as db:
        departments = db.execute("SELECT code, name FROM departments ORDER BY id").fetchall()
        rows = db.execute("""SELECT dp.code, s.starts::date AS day,
            count(DISTINCT s.id) FILTER (WHERE s.status<>'blocked') AS slots,
            count(a.id) FILTER (WHERE a.status<>'cancelled') AS booked,
            count(a.id) FILTER (WHERE a.status='completed') AS seen,
            count(a.id) FILTER (WHERE a.status='no-show') AS missed,
            count(a.id) FILTER (WHERE a.status='cancelled') AS cancelled,
            count(a.id) FILTER (WHERE a.status<>'cancelled' AND a.source='voice reception') AS by_voice,
            count(a.id) FILTER (WHERE a.status<>'cancelled' AND a.visit_type='new') AS new_visits
            FROM slots s JOIN doctors d ON d.id=s.doctor_id JOIN departments dp ON dp.id=d.department_id
            LEFT JOIN appointments a ON a.slot_id=s.id
            WHERE s.starts>=%s AND s.starts<%s::date+1
            GROUP BY dp.code, s.starts::date""", (start, until)).fetchall()
    found = {(row["code"], row["day"]): row for row in rows}
    empty = {"slots": 0, "booked": 0, "seen": 0, "missed": 0, "cancelled": 0, "by_voice": 0, "new_visits": 0}
    return {"from": start.isoformat(), "until": until.isoformat(), "departments": [
        {"code": dp["code"], "name": dp["name"], "days": [
            {"day": (start + timedelta(days=i)).isoformat(),
             **{k: v for k, v in (found.get((dp["code"], start + timedelta(days=i))) or empty).items() if k not in ("code", "day")}}
            for i in range(days)]}
        for dp in departments]}


@api.get("/doctors/{doctor_id}/day")
def doctor_day(doctor_id: int, day: date | None = None):
    """One doctor's patients for a day with what helps before each visit: first visit or returning, earlier missed
    visits, the last visit, lab work from it, money owed, language. No clinical notes, no date of birth, no phone."""
    day = day or now().date()
    with connect(row_factory=dict_row) as db:
        doctor = db.execute("""SELECT d.id, d.name, d.room, d.qualification, dp.name AS department, dp.location
            FROM doctors d JOIN departments dp ON dp.id=d.department_id WHERE d.id=%s""", (doctor_id,)).fetchone()
        if not doctor:
            raise ApiError(404, "unknown_doctor")
        rows = db.execute("""SELECT s.starts, a.id AS appointment, a.status, a.visit_type, a.source, a.token,
            p.id AS patient, p.full_name, p.mrn, p.date_of_birth, p.sex, p.language, p.registered_via,
            (p.created_at AT TIME ZONE 'Asia/Kolkata')::date AS registered_on,
            (SELECT count(*) FROM appointments x JOIN slots y ON y.id=x.slot_id
                WHERE x.patient_id=p.id AND x.status='completed' AND y.starts<s.starts) AS seen_before,
            (SELECT count(*) FROM appointments x JOIN slots y ON y.id=x.slot_id
                WHERE x.patient_id=p.id AND x.status='no-show' AND y.starts<s.starts) AS missed_before,
            (SELECT coalesce(sum(b.amount), 0) FROM bills b JOIN appointments x ON x.id=b.appointment_id
                JOIN slots y ON y.id=x.slot_id
                WHERE x.patient_id=p.id AND b.status='payment due' AND y.starts<s.starts) AS owed,
            last.id AS last_visit, last.starts AS last_starts, last.doctor AS last_doctor, last.department AS last_department
            FROM slots s JOIN appointments a ON a.slot_id=s.id AND a.status<>'cancelled' JOIN patients p ON p.id=a.patient_id
            LEFT JOIN LATERAL (SELECT x.id, y.starts, dr.name AS doctor, dp.name AS department FROM appointments x
                JOIN slots y ON y.id=x.slot_id JOIN doctors dr ON dr.id=y.doctor_id JOIN departments dp ON dp.id=dr.department_id
                WHERE x.patient_id=p.id AND x.status='completed' AND y.starts<s.starts ORDER BY y.starts DESC LIMIT 1) last ON true
            WHERE s.doctor_id=%s AND s.starts::date=%s ORDER BY s.starts""", (doctor_id, day)).fetchall()
        labs = {}
        visits = [r["last_visit"] for r in rows if r["last_visit"]]
        if visits:
            for appointment, test, status in db.execute("""SELECT appointment_id, test, status FROM lab_orders
                    WHERE appointment_id=ANY(%s) ORDER BY id""", (visits,)).fetchall():
                labs.setdefault(appointment, []).append({"test": test, "status": status})
    patients = [{"starts": r["starts"].isoformat(), "appointment": r["appointment"], "reference": f"APT-{r['appointment']}",
                 "status": r["status"], "visit_type": r["visit_type"], "source": r["source"], "token": r["token"],
                 "patient": card(r["patient"], r["full_name"], r["mrn"], language=r["language"]),
                 "age": age(r["date_of_birth"]), "sex": r["sex"], "registered_via": r["registered_via"],
                 "new_to_hospital": r["seen_before"] == 0, "seen_before": r["seen_before"],
                 "missed_before": r["missed_before"], "owed": r["owed"],
                 "last_visit": {"starts": r["last_starts"].isoformat(), "doctor": r["last_doctor"], "department": r["last_department"],
                                "labs": labs.get(r["last_visit"], [])} if r["last_visit"] else None}
                for r in rows]
    return {"day": day.isoformat(), "doctor": doctor, "patients": patients}


@api.get("/today")
def today_counts():
    """What happened at the hospital today, by who did it."""
    with connect() as db:
        row = db.execute("""SELECT
            (SELECT count(*) FROM appointments WHERE source='voice reception' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=%s),
            (SELECT count(*) FROM appointments WHERE source='front desk' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=%s),
            (SELECT count(*) FROM patients WHERE registered_via='voice reception' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=%s),
            (SELECT count(*) FROM messages WHERE source='voice reception' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=%s)""",
                         (now().date(),) * 4).fetchone()
    return dict(zip(("booked_by_voice", "booked_at_desk", "registered_by_voice", "messages_by_voice"), row))


@api.get("/messages/{message_id}")
def message_status(message_id: int):
    """Whether one SMS was delivered: queued until the SMS gateway reports delivered or failed."""
    with connect() as db:
        row = db.execute("SELECT id, kind, status, status_at, created_at FROM messages WHERE id=%s", (message_id,)).fetchone()
    if not row:
        raise ApiError(404, "unknown_message")
    return {"id": row[0], "kind": row[1], "status": row[2], "status_at": row[3] and row[3].isoformat(),
            "created_at": row[4].isoformat()}


class Delivery(BaseModel):
    status: Literal["delivered", "failed"]


@api.post("/messages/{message_id}/delivery")
def message_delivery(message_id: int, body: Delivery):
    """The SMS gateway's delivery receipt. A final state is never changed again."""
    with connect() as db:
        row = db.execute("""UPDATE messages SET status=%s, status_at=now() WHERE id=%s AND status='queued'
            RETURNING id""", (body.status, message_id)).fetchone()
        if not row and not db.execute("SELECT 1 FROM messages WHERE id=%s", (message_id,)).fetchone():
            raise ApiError(404, "unknown_message")
    return {"id": message_id, "status": body.status if row else "unchanged"}


@api.get("/messages")
def sent_messages(limit: int = Query(60, ge=1, le=200), patient: int | None = None):
    with connect() as db:
        rows = db.execute("""SELECT m.id, m.created_at, m.kind, m.body, m.source, p.id, p.full_name, p.mrn, m.status
            FROM messages m LEFT JOIN patients p ON p.id=m.patient_id
            WHERE %s::bigint IS NULL OR m.patient_id=%s ORDER BY m.id DESC LIMIT %s""", (patient, patient, limit)).fetchall()
    return [{"id": i, "at": at.isoformat(), "kind": kind, "body": shown(kind, body), "source": source,
             "patient": card(p, name, mrn) if p else None, "status": status}
            for i, at, kind, body, source, p, name, mrn, status in rows]


@api.get("/activity")
def front_desk_activity(after: int = 0, limit: int = Query(40, ge=1, le=200)):
    """What the hospital's own front desk did, newest first: bookings, arrivals, completions, blocks, switches."""
    with connect() as db:
        rows = db.execute("""SELECT d.id, d.at, d.actor, d.action, d.detail, p.id, p.full_name, p.mrn FROM desk_activity d
            LEFT JOIN appointments a ON d.detail ~ '^APT-[0-9]+' AND a.id=substring(d.detail from '^APT-([0-9]+)')::bigint
            LEFT JOIN patients p ON p.id=a.patient_id OR (a.id IS NULL AND d.action='register' AND p.mrn=substring(d.detail from '[0-9]+'))
            WHERE d.id>%s ORDER BY d.id DESC LIMIT %s""", (after, limit)).fetchall()
    return [{"id": i, "at": at.isoformat(), "actor": actor, "action": action, "detail": detail,
             "patient": card(p, name, mrn) if p else None} for i, at, actor, action, detail, p, name, mrn in rows]


@api.get("/patients")
def find_patients(q: str = Query(min_length=2, max_length=60)):
    """Search by name, MRN or the last digits of the phone number."""
    digits = "".join(c for c in q if c.isdigit())
    source = his.active()
    with connect() as db:
        if source:
            for row in source.search(q):
                his.keep_patient(db, source, row)
        rows = db.execute("""SELECT id, full_name, mrn, date_of_birth, sex, language, phone FROM patients
            WHERE mrn=%s OR (length(%s)>=4 AND phone LIKE '%%' || %s) OR full_name ILIKE %s
            ORDER BY (mrn=%s) DESC, full_name LIMIT 20""", (q.strip(), digits, digits, "%" + " ".join(q.split()) + "%",
                                                            q.strip())).fetchall()
    return [card(*row) for row in rows]


@api.get("/patients/names")
def patient_names(ids: str = Query(pattern=r"^\d+(,\d+)*$", max_length=6500)):
    """Name and MRN of up to 500 patients at once, for a list on a staff screen."""
    if ids.count(",") >= 500 or any(len(i) > 12 for i in ids.split(",")):
        raise ApiError(422, "too_many_or_too_long")
    with connect() as db:
        rows = db.execute("SELECT id, full_name, mrn FROM patients WHERE id=ANY(%s) ORDER BY id",
                          ([int(i) for i in ids.split(",")],)).fetchall()
    return [{"id": i, "name": name, "mrn": mrn} for i, name, mrn in rows]


@api.get("/patients/care")
def patient_care(ids: str = Query(pattern=r"^\d{1,12}(,\d{1,12})*$", max_length=2600)):
    """For up to 200 patients: whose report has just become ready (never the result), and who is due to be seen again."""
    wanted = [int(i) for i in ids.split(",")]
    if len(wanted) > 200:
        raise ApiError(422, "too_many_or_too_long")
    if his.active():
        for patient in wanted:
            read_again(patient, needed=False)
    with connect() as db:
        return care_of(db, wanted)


@api.get("/patients/{patient_id}")
def patient_record(patient_id: int):
    read_again(patient_id, needed=False)
    with connect() as db:
        row = db.execute("""SELECT id, full_name, mrn, date_of_birth, sex, language, phone, registered_via
            FROM patients WHERE id=%s""", (patient_id,)).fetchone()
        if not row:
            raise ApiError(404, "unknown_patient")
        ids = db.execute("""SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
            ORDER BY s.starts DESC LIMIT 12""", (patient_id,)).fetchall()
        care = [item for item in care_of(db, [patient_id]) if item["kind"] != "report"]
    return {**card(*row[:7]), "registered_via": row[7], "care": care, "appointments": [appointment_status(i) for (i,) in ids],
            "messages": sent_messages(limit=12, patient=patient_id)}


app.include_router(api)


@app.get("/health")
def health():
    """For the container health check: the process answers and its database does."""
    try:
        with connect(connect_timeout=3) as db:
            db.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"ok": False}, 503)
    return {"ok": True}


import views  # noqa: E402  (the front-office screens; they use the helpers above)

views.mount(app)
