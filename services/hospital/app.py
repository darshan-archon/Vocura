"""The hospital system: the hospital's own records, front-office screens and the API connected systems use.

Vocura is one such connected system. It sees only what this API returns, the same way it would work with any
hospital's software, and it can be switched off on the Integrations screen."""
import asyncio
import hashlib
import hmac
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from seed import extend_slots, seed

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
    seed(db)
    extend_slots(db)
    key = os.environ.get("INTEGRATION_KEY")
    if key:  # The Vocura connection; its on/off setting survives restarts.
        db.execute("""INSERT INTO integrations(name,key_hash) VALUES ('vocura',%s)
            ON CONFLICT (name) DO UPDATE SET key_hash=excluded.key_hash""", (digest(key),))


async def open_new_days():
    while True:
        await asyncio.sleep(3600)
        try:
            with connect() as db:
                extend_slots(db)
        except psycopg.Error:
            pass


@asynccontextmanager
async def lifespan(app):
    if not os.environ.get("PGOPTIONS"):  # tests run in their own schema of an existing database
        ensure_database()
    with connect() as db:
        prepare(db)
    task = asyncio.create_task(open_new_days())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Hospital system", lifespan=lifespan)


class ApiError(Exception):
    def __init__(self, status, error, **extra):
        self.status, self.body = status, {"error": error, **extra}


@app.exception_handler(ApiError)
async def api_error(request, exc):
    return JSONResponse(exc.body, exc.status)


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
    db.execute("INSERT INTO messages(patient_id,phone,kind,body,source) VALUES (%s,%s,%s,%s,%s)",
               (patient_id, phone, kind, body, source))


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
                "cancelled": f"{doctor} ({department}) के साथ {time} का आपका अपॉइंटमेंट रद्द हो गया है।"}[kind]
        body = f"{hospital_name('hi')}: {text} संदर्भ {a['reference']}।"
    else:
        text = {"confirmation": f"your appointment with {doctor} ({department}) is confirmed for {time}.",
                "rescheduled": f"your appointment with {doctor} ({department}) has moved to {time}.",
                "cancelled": f"your appointment with {doctor} ({department}) on {time} is cancelled."}[kind]
        body = f"{hospital_name()}: {text} Ref {a['reference']}."
    send(db, a["patient_id"], kind, body, source)


def set_slot(db, slot_id, status, appointment_id=None):
    db.execute("UPDATE slots SET status=%s WHERE id=%s", (status, slot_id))
    db.execute("INSERT INTO changes(slot_id,slot_status,appointment_id) VALUES (%s,%s,%s)", (slot_id, status, appointment_id))


def book(db, slot_id, patient_id, visit_type, source, key=None):
    """Book an open slot. Returns the new appointment id, or raises ApiError for a slot that is not open."""
    slot = db.execute("SELECT status, starts FROM slots WHERE id=%s FOR UPDATE", (slot_id,)).fetchone()
    if not slot:
        raise ApiError(404, "unknown_slot")
    if slot[0] != "open" or slot[1] <= now():
        raise ApiError(409, "slot_taken")
    if not db.execute("SELECT 1 FROM patients WHERE id=%s", (patient_id,)).fetchone():
        raise ApiError(404, "unknown_patient")
    clash = db.execute("""SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
        AND a.status IN ('booked','arrived') AND s.starts=%s""", (patient_id, slot[1])).fetchone()
    if clash:
        raise ApiError(409, "patient_double_booked")
    appointment_id = db.execute("""INSERT INTO appointments(slot_id,patient_id,visit_type,source,idempotency_key)
        VALUES (%s,%s,%s,%s,%s) RETURNING id""", (slot_id, patient_id, visit_type, source, key)).fetchone()[0]
    set_slot(db, slot_id, "booked", appointment_id)
    notify(db, appointment_id, "confirmation", source)
    return appointment_id


def move(db, appointment_id, slot_id, source):
    row = db.execute("""SELECT a.status, a.slot_id, s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE a.id=%s FOR UPDATE OF a""", (appointment_id,)).fetchone()
    if not row:
        raise ApiError(404, "unknown_appointment")
    if row[0] != "booked" or row[2] <= now():
        raise ApiError(409, "not_changeable")
    target = db.execute("SELECT status, starts FROM slots WHERE id=%s FOR UPDATE", (slot_id,)).fetchone()
    if not target:
        raise ApiError(404, "unknown_slot")
    if target[0] != "open" or target[1] <= now():
        raise ApiError(409, "slot_taken")
    db.execute("UPDATE appointments SET slot_id=%s, updated_at=now() WHERE id=%s", (slot_id, appointment_id))
    set_slot(db, row[1], "open", appointment_id)
    set_slot(db, slot_id, "booked", appointment_id)
    notify(db, appointment_id, "rescheduled", source)


def cancel(db, appointment_id, source):
    row = db.execute("""SELECT a.status, a.slot_id, s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE a.id=%s FOR UPDATE OF a""", (appointment_id,)).fetchone()
    if not row:
        raise ApiError(404, "unknown_appointment")
    if row[0] != "booked" or row[2] <= now():
        raise ApiError(409, "not_changeable")
    db.execute("UPDATE appointments SET status='cancelled', updated_at=now() WHERE id=%s", (appointment_id,))
    set_slot(db, row[1], "open", appointment_id)
    notify(db, appointment_id, "cancelled", source)


def name_key(name):
    return " ".join(name.lower().split())


def register(db, full_name, date_of_birth, phone, sex, language, via):
    """Register a patient, or return the existing record for the same person on the same phone."""
    existing = db.execute("""SELECT id, mrn FROM patients WHERE phone=%s AND date_of_birth=%s
        AND lower(regexp_replace(full_name, '\\s+', ' ', 'g'))=%s""", (phone, date_of_birth, name_key(full_name))).fetchone()
    if existing:
        return existing[0], existing[1], False
    patient_id, mrn = db.execute("""INSERT INTO patients(mrn,full_name,date_of_birth,sex,phone,language,registered_via)
        VALUES (nextval('mrn_numbers')::text,%s,%s,%s,%s,%s,%s) RETURNING id, mrn""",
        (" ".join(full_name.split()), date_of_birth, sex, phone, language, via)).fetchone()
    spaced = " ".join(mrn)
    body = (f"{hospital_name('hi')} में आपका स्वागत है। आपका मरीज नंबर (MRN) {spaced} है।" if language == "hi"
            else f"Welcome to {hospital_name()}. Your patient number (MRN) is {spaced}.")
    send(db, patient_id, "registration", body, via)
    return patient_id, mrn, True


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


def replay(db, key, action):
    """A write already done under this key is answered exactly as before."""
    if not key:
        raise ApiError(400, "idempotency_key_required")
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
    row = db.execute("SELECT action, status, body FROM idempotent_writes WHERE key=%s", (key,)).fetchone()
    if row and row[0] != action:
        raise ApiError(422, "idempotency_key_reused")
    return row and JSONResponse(row[2], row[1])


def answer(db, key, action, status, body):
    db.execute("INSERT INTO idempotent_writes(key,action,status,body) VALUES (%s,%s,%s,%s)", (key, action, status, Jsonb(body)))
    return JSONResponse(body, status)


def attempt(db, key, action, write):
    """Run a write under an idempotency key; a refusal (slot taken) is remembered too, so a retry gets it again."""
    done = replay(db, key, action)
    if done:
        return done
    try:
        with db.transaction():
            status, body = write()
    except ApiError as refused:
        return answer(db, key, action, refused.status, refused.body)
    return answer(db, key, action, status, body)


@api.get("/departments")
def departments():
    with connect(row_factory=dict_row) as db:
        return db.execute("SELECT * FROM departments ORDER BY id").fetchall()


@api.get("/doctors")
def doctors():
    with connect(row_factory=dict_row) as db:
        return db.execute("""SELECT d.id, d.code, d.name, d.name_hi, d.department_id, dp.code AS department_code,
            d.qualification, d.room, d.languages FROM doctors d JOIN departments dp ON dp.id=d.department_id
            ORDER BY d.id""").fetchall()


@api.get("/slots")
def slots(doctor: int | None = None, start: datetime | None = Query(None, alias="from"),
          end: datetime | None = Query(None, alias="to"), status: Literal["open", "booked", "blocked", "any"] = "open"):
    start = start or now()
    end = end or start + timedelta(days=21)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cursor = db.execute("SELECT coalesce(max(seq),0) FROM changes").fetchone()[0]
        rows = db.execute("""SELECT id, doctor_id, starts, status FROM slots WHERE starts>=%s AND starts<%s
            AND (%s::int IS NULL OR doctor_id=%s) AND (%s='any' OR status=%s) ORDER BY starts, doctor_id""",
            (start, end, doctor, doctor, status, status)).fetchall()
    return {"cursor": cursor, "slots": [{"id": i, "doctor_id": d, "starts": s.isoformat(), "status": st} for i, d, s, st in rows]}


@api.get("/changes")
def changes(after: int = 0, limit: int = Query(500, le=2000)):
    with connect() as db:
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
    with connect() as db:
        rows = db.execute("SELECT id, split_part(full_name,' ',1) FROM patients WHERE phone=%s ORDER BY id",
                          (phone_digits(phone),)).fetchall()
    # First names only: enough to tell family members apart, never a full record.
    return {"patients": [{"id": i, "first_name": n} for i, n in rows]}


class Verify(BaseModel):
    date_of_birth: date


@api.post("/patients/{patient_id}/verify")
def verify(patient_id: int, body: Verify):
    with connect() as db:
        born = db.execute("SELECT date_of_birth FROM patients WHERE id=%s FOR UPDATE", (patient_id,)).fetchone()
        if not born:
            raise ApiError(404, "unknown_patient")
        failures = db.execute("""SELECT count(*) FROM verification_failures WHERE patient_id=%s
            AND at>now()-interval '15 minutes'""", (patient_id,)).fetchone()[0]
        if failures >= 3:
            raise ApiError(429, "locked", retry_after_minutes=15)
        if born[0] == body.date_of_birth:
            return {"verified": True}
        db.execute("INSERT INTO verification_failures(patient_id) VALUES (%s)", (patient_id,))
        return {"verified": False, "attempts_left": 2 - failures}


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
            patient_id, mrn, created = register(db, body.full_name, body.date_of_birth, body.phone, body.sex,
                                                body.language, "voice reception")
            return (201 if created else 200), {"id": patient_id, "mrn": mrn, "created": created}
        if key:
            return attempt(db, "patients:" + key, "register", write)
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
        return attempt(db, key and "appointments:" + key, "book", write)


@api.get("/appointments")
def find_appointment(idempotency_key: str):
    with connect() as db:
        row = db.execute("SELECT id FROM appointments WHERE idempotency_key=%s", (idempotency_key,)).fetchone()
        return [appointment(db, row[0])] if row else []


@api.get("/patients/{patient_id}/appointments")
def patient_appointments(patient_id: int, upcoming: bool = True):
    with connect() as db:
        ids = db.execute("""SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
            AND (NOT %s OR (a.status IN ('booked','arrived') AND s.starts>=%s)) ORDER BY s.starts""",
                         (patient_id, upcoming, now() - timedelta(hours=2))).fetchall()
        return [appointment(db, i) for (i,) in ids]


class Move(BaseModel):
    slot_id: int


@api.post("/appointments/{appointment_id}/reschedule")
def reschedule(appointment_id: int, body: Move, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            move(db, appointment_id, body.slot_id, "voice reception")
            return 200, appointment(db, appointment_id)
        return attempt(db, key and "reschedule:" + key, "reschedule", write)


@api.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(appointment_id: int, key: str | None = Header(None, alias="Idempotency-Key")):
    with connect() as db:
        def write():
            cancel(db, appointment_id, "voice reception")
            return 200, appointment(db, appointment_id)
        return attempt(db, key and "cancel:" + key, "cancel", write)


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
    with connect() as db:
        ids = db.execute("""SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.patient_id=%s
            AND a.status='completed' AND s.starts>%s ORDER BY s.starts DESC LIMIT 5""",
                         (patient_id, now() - timedelta(days=60))).fetchall()
    return [appointment_status(i) for (i,) in ids]


class Message(BaseModel):
    patient_id: int
    kind: Literal["verification"]
    body: str = Field(min_length=1, max_length=300)


@api.post("/messages", status_code=201)
def message(body: Message):
    with connect() as db:
        if not db.execute("SELECT 1 FROM patients WHERE id=%s", (body.patient_id,)).fetchone():
            raise ApiError(404, "unknown_patient")
        send(db, body.patient_id, body.kind, body.body, "voice reception")
    return {"sent": True}


app.include_router(api)


@app.get("/health")
def health():
    return {"ok": True}


try:  # The front-office screens (step 3) mount here when present.
    import views  # noqa: E402
    views.mount(app)
except ImportError:
    pass
