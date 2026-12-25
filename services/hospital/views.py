"""Front-office screens of the hospital system: appointment book, patients, today's queue, billing and lab,
outgoing messages and integrations. Server-rendered, for the hospital's own staff."""
import hashlib
import hmac
import os
import secrets
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from psycopg.rows import dict_row

import app as hospital

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")
NO_PASSWORD = os.environ.get("DEV_NO_PASSWORD") == "1"  # local testing only, as in Vocura


if NO_PASSWORD and os.environ.get("VOCURA_ENV", "development") != "development":
    raise SystemExit("Password-free hospital sign-in is restricted to development")


SESSION_SECONDS = 8 * 60 * 60
# A demonstration without an SMS service: the person playing the patient reads their code on the Messages page.
SHOW_CODES = os.environ.get("DEMO_SHOW_CODES") == "1"
if SHOW_CODES and os.environ.get("VOCURA_ENV", "development") != "development":
    raise SystemExit("DEMO_SHOW_CODES=1 is not allowed outside development: staff could read patients' codes")


WRONG_PASSWORDS = 5  # per login name in 15 minutes
_key = None


def secret():
    """The cookie key: random, shared by every process through the database, and changed by a new desk password."""
    global _key
    if _key is None:
        with hospital.connect() as db:
            db.execute("INSERT INTO desk_key(key) VALUES (%s) ON CONFLICT DO NOTHING", (secrets.token_hex(32),))
            _key = db.execute("SELECT key FROM desk_key").fetchone()[0]
    password = hashlib.sha256(os.environ.get("DESK_PASSWORD", "").encode()).digest()
    return hmac.digest(_key.encode(), password, "sha256")


def signed(name, expires=None):
    payload = name + "." + str(expires if expires is not None else int(time.time()) + SESSION_SECONDS)
    return payload + "." + hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()


def staff(request):
    cookie = request.cookies.get("desk", "")
    try:
        name, deadline, _ = cookie.rsplit(".", 2)
        if int(deadline) > time.time() and hmac.compare_digest(cookie.encode(), signed(name, deadline).encode()):
            return name
    except ValueError:
        pass
    return None


def page(request, template, **context):
    context.update(request=request, user=staff(request), hospital=hospital.hospital_name(),
                   today=hospital.now().date(), path=request.url.path, source=hospital.his.active())
    return templates.TemplateResponse(request, template, context, headers={"Cache-Control":"no-store"})


def log(db, request, action, detail):
    db.execute("INSERT INTO desk_activity(actor,action,detail) VALUES (%s,%s,%s)", (staff(request), action, detail))


def mount(app: FastAPI):
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates.env.filters["time"] = lambda t: t.strftime("%I:%M %p").lstrip("0")
    templates.env.filters["day"] = lambda d: d.strftime("%a %d %b %Y") if d else "Not on record"
    templates.env.filters["age"] = lambda born: hospital.age(born) if born else "?"
    templates.env.filters["ist"] = lambda moment: moment.astimezone(hospital.INDIA)
    templates.env.filters["shown"] = lambda message: message["body"] if SHOW_CODES else hospital.shown(message["kind"], message["body"])

    @app.middleware("http")
    async def sign_in_required(request: Request, call_next):
        open_paths = ("/api/", "/static/", "/health", "/sign-in")
        if not request.url.path.startswith(open_paths) and not staff(request):
            return RedirectResponse("/sign-in", 303)
        # A connected hospital's own software is where its staff work: these screens only show what Vocura sees of it.
        if hospital.his.active() and request.method == "POST" and not request.url.path.startswith(("/api/", "/sign", "/integrations")):
            return HTMLResponse("Make this change in the hospital's own system. This screen only shows a copy.", 409)
        return await call_next(request)

    @app.get("/sign-in", response_class=HTMLResponse)
    def sign_in_page(request: Request, failed: bool = False, locked: bool = False):
        return page(request, "sign_in.html", failed=failed, locked=locked, no_password=NO_PASSWORD,
                    configured=bool(os.environ.get("DESK_PASSWORD")))

    @app.post("/sign-in")
    def sign_in(username: str = Form(...), password: str = Form("")):
        expected = os.environ.get("DESK_PASSWORD")
        if not NO_PASSWORD:
            name = username[:64].replace("\0", "")
            with hospital.connect() as db:
                # One attempt per name at a time, so parallel requests get no extra guesses.
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (name,))
                db.execute("DELETE FROM sign_in_failures WHERE at<now()-interval '15 minutes'")
                if db.execute("SELECT count(*) FROM sign_in_failures WHERE name=%s", (name,)).fetchone()[0] >= WRONG_PASSWORDS:
                    return RedirectResponse("/sign-in?locked=1", 303)
                if not (expected and username == os.environ.get("DESK_LOGIN") and
                        hmac.compare_digest(password.encode(), expected.encode())):
                    db.execute("INSERT INTO sign_in_failures(name) VALUES (%s)", (name,))
                    return RedirectResponse("/sign-in?failed=1", 303)
        response = RedirectResponse("/", 303)
        response.set_cookie("desk", signed(username.strip() or "front.desk"), httponly=True, samesite="strict", max_age=SESSION_SECONDS, secure=os.getenv("VOCURA_TLS")=="1")
        return response

    @app.post("/sign-out")
    def sign_out():
        response = RedirectResponse("/sign-in", 303)
        response.delete_cookie("desk")
        return response

    @app.get("/")
    def home():
        return RedirectResponse("/book", 303)

    # ------------------------------------------------------------ appointment book

    @app.get("/book", response_class=HTMLResponse)
    def book(request: Request, day: date | None = None, department: str = ""):
        day = day or hospital.now().date()
        with hospital.connect(row_factory=dict_row) as db:
            departments = db.execute("SELECT code, name FROM departments ORDER BY id").fetchall()
            doctors = db.execute("""SELECT d.id, d.name, d.room, dp.name AS department FROM doctors d
                JOIN departments dp ON dp.id=d.department_id WHERE (%s='' OR dp.code=%s)
                AND EXISTS(SELECT 1 FROM slots s WHERE s.doctor_id=d.id AND s.starts::date=%s) ORDER BY dp.id, d.id""",
                                 (department, department, day)).fetchall()
            cells = db.execute("""SELECT s.id, s.doctor_id, s.starts, s.status, a.id AS appointment, a.visit_type,
                a.status AS visit_status, a.source, a.created_at > now() - interval '2 minutes' AS fresh, p.id AS patient, p.full_name, p.mrn
                FROM slots s LEFT JOIN appointments a ON a.slot_id=s.id AND a.status<>'cancelled'
                LEFT JOIN patients p ON p.id=a.patient_id
                WHERE s.starts::date=%s AND s.doctor_id=ANY(%s) ORDER BY s.starts""",
                               (day, [d["id"] for d in doctors])).fetchall()
            voice_today = db.execute("""SELECT count(*) AS n FROM appointments WHERE source='voice reception'
                AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date""").fetchone()["n"]
        times = sorted({c["starts"].time() for c in cells})
        grid = {(c["starts"].time(), c["doctor_id"]): c for c in cells}
        booked = sum(1 for c in cells if c["appointment"])
        return page(request, "book.html", day=day, department=department, departments=departments, doctors=doctors,
                    times=times, grid=grid, booked=booked, total=len(cells), voice_today=voice_today,
                    previous=day - timedelta(days=1), following=day + timedelta(days=1), now=hospital.now())

    @app.post("/slots/{slot_id}/{action}")
    def block(request: Request, slot_id: int, action: str):
        with hospital.connect() as db:
            day = db.execute("SELECT starts::date FROM slots WHERE id=%s", (slot_id,)).fetchone()[0]
            change = {"block": ("open", "blocked"), "unblock": ("blocked", "open")}.get(action)
            if change and db.execute("SELECT 1 FROM slots WHERE id=%s AND status=%s FOR UPDATE", (slot_id, change[0])).fetchone():
                hospital.set_slot(db, slot_id, change[1])
                log(db, request, action, f"slot {slot_id}")
        return RedirectResponse(f"/book?day={day}", 303)

    @app.get("/book/new", response_class=HTMLResponse)
    def new_appointment(request: Request, slot: int, q: str = "", patient: int | None = None, error: str = ""):
        with hospital.connect(row_factory=dict_row) as db:
            chosen = db.execute("""SELECT s.id, s.starts, s.status, d.name AS doctor, dp.name AS department
                FROM slots s JOIN doctors d ON d.id=s.doctor_id JOIN departments dp ON dp.id=d.department_id
                WHERE s.id=%s""", (slot,)).fetchone()
            found = search(db, q) if q else []
            picked = db.execute("SELECT * FROM patients WHERE id=%s", (patient,)).fetchone() if patient else None
        return page(request, "new_appointment.html", slot=chosen, q=q, found=found, picked=picked, error=error)

    @app.post("/book/new")
    def create_appointment(request: Request, slot: int = Form(...), patient: int = Form(...), visit_type: str = Form("new")):
        with hospital.connect() as db:
            try:
                with db.transaction():
                    made = hospital.book(db, slot, patient, visit_type, "front desk")
                    log(db, request, "book", f"APT-{made}")
            except hospital.ApiError as refused:
                return RedirectResponse(f"/book/new?slot={slot}&patient={patient}&error={refused.body['error']}", 303)
            day = db.execute("SELECT starts::date FROM slots WHERE id=%s", (slot,)).fetchone()[0]
        return RedirectResponse(f"/book?day={day}#apt-{made}", 303)

    # ------------------------------------------------------------ patients

    def search(db, q):
        digits = "".join(c for c in q if c.isdigit())
        return db.execute("""SELECT id, mrn, full_name, date_of_birth, sex, phone, registered_via FROM patients
            WHERE (%s<>'' AND (phone LIKE '%%'||%s||'%%' OR mrn=%s)) OR full_name ILIKE '%%'||%s||'%%'
            ORDER BY full_name LIMIT 30""", (digits, digits, digits, q.strip())).fetchall()

    @app.get("/patients", response_class=HTMLResponse)
    def patients(request: Request, q: str = ""):
        with hospital.connect(row_factory=dict_row) as db:
            rows = search(db, q) if q else db.execute("""SELECT id, mrn, full_name, date_of_birth, sex, phone, registered_via
                FROM patients ORDER BY created_at DESC LIMIT 30""").fetchall()
        return page(request, "patients.html", q=q, rows=rows)

    @app.post("/patients/new")
    def register(request: Request, full_name: str = Form(...), date_of_birth: date = Form(...), phone: str = Form(...),
                 sex: str = Form("O"), language: str = Form("en"), slot: int | None = Form(None)):
        digits = hospital.phone_digits(phone)
        if len(digits) != 10:
            return RedirectResponse(f"/book/new?slot={slot}&error=phone" if slot else "/patients?error=phone", 303)
        with hospital.connect() as db:
            patient, mrn, _ = hospital.register(db, full_name, date_of_birth, digits, sex, language, "front desk")
            log(db, request, "register", f"MRN {mrn}")
        return RedirectResponse(f"/book/new?slot={slot}&patient={patient}" if slot else f"/patients/{patient}", 303)

    @app.get("/patients/{patient_id}", response_class=HTMLResponse)
    def patient(request: Request, patient_id: int):
        with hospital.connect(row_factory=dict_row) as db:
            record = db.execute("SELECT * FROM patients WHERE id=%s", (patient_id,)).fetchone()
            visits = db.execute(hospital.APPOINTMENT.replace(
                "SELECT a.id,", "SELECT (SELECT status FROM bills WHERE appointment_id=a.id) AS bill, a.id,")
                + " WHERE a.patient_id=%s ORDER BY s.starts DESC", (patient_id,)).fetchall()
            messages = db.execute("SELECT * FROM messages WHERE patient_id=%s ORDER BY id DESC LIMIT 10", (patient_id,)).fetchall()
            family = db.execute("SELECT id, full_name, mrn FROM patients WHERE phone=%s AND id<>%s",
                                (record["phone"], patient_id)).fetchall() if record else []
        return page(request, "patient.html", record=record, visits=visits, messages=messages, family=family, now=hospital.now())

    @app.post("/appointments/{appointment_id}/cancel")
    def desk_cancel(request: Request, appointment_id: int):
        with hospital.connect() as db:
            try:
                with db.transaction():
                    hospital.cancel(db, appointment_id, "front desk")
                    log(db, request, "cancel", f"APT-{appointment_id}")
            except hospital.ApiError:
                pass
            patient = db.execute("SELECT patient_id FROM appointments WHERE id=%s", (appointment_id,)).fetchone()[0]
        return RedirectResponse(f"/patients/{patient}", 303)

    # ------------------------------------------------------------ today's queue

    @app.get("/queue", response_class=HTMLResponse)
    def queue(request: Request):
        with hospital.connect(row_factory=dict_row) as db:
            rows = db.execute(hospital.APPOINTMENT.replace("SELECT a.id,", "SELECT p.full_name, a.id,") +
                              """ WHERE s.starts::date=(now() AT TIME ZONE 'Asia/Kolkata')::date AND a.status<>'cancelled'
                              ORDER BY s.starts, d.id""").fetchall()
        counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("booked", "arrived", "completed", "no-show")}
        return page(request, "queue.html", rows=rows, counts=counts, now=hospital.now())

    @app.post("/queue/{appointment_id}/{action}")
    def queue_action(request: Request, appointment_id: int, action: str):
        with hospital.connect() as db:
            if action == "arrive":
                db.execute("""UPDATE appointments SET status='arrived', updated_at=now(), token=(SELECT coalesce(max(a.token),0)+1
                    FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE s.starts::date=(now() AT TIME ZONE 'Asia/Kolkata')::date)
                    WHERE id=%s AND status='booked'""", (appointment_id,))
            elif action == "complete":
                if db.execute("UPDATE appointments SET status='completed', updated_at=now() WHERE id=%s AND status='arrived' RETURNING id",
                              (appointment_id,)).fetchone():
                    db.execute("INSERT INTO bills VALUES (%s,500,'payment due') ON CONFLICT DO NOTHING", (appointment_id,))
            elif action == "no-show":
                db.execute("UPDATE appointments SET status='no-show', updated_at=now() WHERE id=%s AND status='booked'", (appointment_id,))
            log(db, request, action, f"APT-{appointment_id}")
        return RedirectResponse("/queue", 303)

    # ------------------------------------------------------------ billing and lab

    @app.get("/billing", response_class=HTMLResponse)
    def billing(request: Request):
        with hospital.connect(row_factory=dict_row) as db:
            rows = db.execute(hospital.APPOINTMENT.replace("SELECT a.id,", """SELECT p.full_name, b.amount, b.status AS bill,
                (SELECT json_agg(json_build_object('id', l.id, 'test', l.test, 'status', l.status) ORDER BY l.id)
                 FROM lab_orders l WHERE l.appointment_id=a.id) AS lab, a.id,""").replace(
                "JOIN patients p ON p.id=a.patient_id", "JOIN patients p ON p.id=a.patient_id LEFT JOIN bills b ON b.appointment_id=a.id") +
                """ WHERE a.status='completed' AND s.starts > (now() AT TIME ZONE 'Asia/Kolkata') - interval '10 days'
                ORDER BY s.starts DESC LIMIT 60""").fetchall()
        return page(request, "billing.html", rows=rows)

    @app.post("/billing/{appointment_id}")
    def set_bill(request: Request, appointment_id: int, status: str = Form(...)):
        with hospital.connect() as db:
            db.execute("""INSERT INTO bills VALUES (%s,500,%s) ON CONFLICT (appointment_id)
                DO UPDATE SET status=excluded.status, updated_at=now()""", (appointment_id, status))
            log(db, request, "bill", f"APT-{appointment_id} {status}")
        return RedirectResponse("/billing", 303)

    @app.post("/lab/{order_id}")
    def set_lab(request: Request, order_id: int, status: str = Form(...)):
        with hospital.connect() as db:
            db.execute("UPDATE lab_orders SET status=%s, updated_at=now() WHERE id=%s", (status, order_id))
            log(db, request, "lab", f"order {order_id} {status}")
        return RedirectResponse("/billing", 303)

    # ------------------------------------------------------------ messages and integrations

    @app.get("/messages", response_class=HTMLResponse)
    def messages(request: Request):
        with hospital.connect(row_factory=dict_row) as db:
            rows = db.execute("""SELECT m.*, p.full_name, p.mrn FROM messages m LEFT JOIN patients p ON p.id=m.patient_id
                ORDER BY m.id DESC LIMIT 80""").fetchall()
        return page(request, "messages.html", rows=rows)

    @app.get("/integrations", response_class=HTMLResponse)
    def integrations(request: Request, show: str = ""):
        with hospital.connect(row_factory=dict_row) as db:
            link = db.execute("SELECT * FROM integrations WHERE name='vocura'").fetchone()
            today = db.execute("""SELECT
                (SELECT count(*) FROM appointments WHERE source='voice reception' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date) AS booked,
                (SELECT count(*) FROM appointments WHERE source='front desk' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date) AS desk,
                (SELECT count(*) FROM patients WHERE registered_via='voice reception' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date) AS registered,
                (SELECT count(*) FROM messages WHERE source='voice reception' AND (created_at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date) AS messages,
                (SELECT count(*) FROM idempotent_writes WHERE action IN ('reschedule','cancel') AND (at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date) AS changed""").fetchone()
            history = db.execute("""SELECT * FROM desk_activity WHERE action IN ('integration on','integration off')
                ORDER BY id DESC LIMIT 8""").fetchall()
            # What Vocura did for callers and patient messages, newest first; timetable syncs are summarised.
            log = db.execute("""SELECT l.*, p.full_name, p.mrn FROM api_log l LEFT JOIN patients p ON p.id=l.patient_id
                WHERE l.source<>'sync' AND l.at>now()-interval '2 days' ORDER BY l.id DESC LIMIT %s""",
                (120 if show == "all" else 40,)).fetchall()
            sync = db.execute("""SELECT max(at) FILTER (WHERE path='/slots') AS full_read, count(*) FILTER (WHERE status>=300) AS failed
                FROM api_log WHERE source='sync' AND at>now()-interval '1 day'""").fetchone()
            usage = db.execute("""SELECT count(*) FILTER (WHERE source='call') AS calls, count(*) FILTER (WHERE source='messages') AS messages,
                count(*) FILTER (WHERE status>=300) AS refused, round(avg(ms)) AS ms FROM api_log
                WHERE (at AT TIME ZONE 'Asia/Kolkata')::date=(now() AT TIME ZONE 'Asia/Kolkata')::date AND source<>'sync'""").fetchone()
        return page(request, "integrations.html", link=link, counts=today, history=history, log=log, sync=sync,
                    usage=usage, show=show)

    @app.post("/integrations/vocura")
    def switch(request: Request, enabled: str = Form(...)):
        on = enabled == "on"
        with hospital.connect() as db:
            db.execute("UPDATE integrations SET enabled=%s, changed_by=%s, changed_at=now() WHERE name='vocura'", (on, staff(request)))
            log(db, request, "integration on" if on else "integration off", "Vocura voice reception")
        return RedirectResponse("/integrations", 303)
