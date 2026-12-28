"""The connector to the hospital system (services/hospital; design in docs/HOSPITAL_SYSTEM.md).

With HOSPITAL_API_URL set, Vocura runs connected: the hospital's doctors are its clinics, the hospital's open slots
are the only times it offers, and each booking is written to the hospital system inside the caller's turn, under
an idempotency key, before Vocura commits its own copy. Vocura's clinics and slots tables become a working copy
that `follow` keeps current from the hospital's change feed, so a slot booked in the hospital system stops being
offered within a few seconds. Without the URL nothing here runs and Vocura uses its own two clinics.
"""
import asyncio
import contextvars
import copy
import logging
import os
import time

import httpx
import psycopg
from psycopg.types.json import Jsonb

import hindi
import tracing
import leader
import model_gate
import permission
import runtime_trace

WAITLIST_LOCK = 870049
PREFIX = "h-"  # Vocura clinic id of a hospital doctor: h-<doctor code>
VISIT_TYPES = {"Follow-up": "follow-up", "referral": "referral"}


class Refused(Exception):
    """The hospital system answered no (slot taken, unknown patient, locked). Nothing was written there."""

    def __init__(self, error):
        super().__init__(error)
        self.error = error


class Disabled(Exception):
    """The hospital switched the Vocura integration off. Nothing was written there."""


class Unreachable(Exception):
    """No answer or an error: a write may or may not have happened."""


class NotSent(Unreachable):
    """The hospital stopped answering a moment ago, so this request was not even sent. Nothing can have happened."""


NOT_SENT = "hospital not answering"


transport = None  # tests put an httpx.MockTransport here


def connected():
    return bool(os.environ.get("HOSPITAL_API_URL"))


# Every request tells the hospital why it was made (X-Vocura-Source): "call" while answering a caller, "messages" for
# patient messages, "sync" for the catalogue and change feed, "desk" for staff screens. The hospital keeps its own log
# of what Vocura did (its Integrations page); desk reads are left out of it, as the screens poll every few seconds.
source = contextvars.ContextVar("hospital_source", default="sync")
# Set once this context has sent the hospital anything but a read. A caller turn that has asked the hospital to change
# something keeps its transaction for the rest of the turn (main.run_turn), so that change is never made twice.
wrote = contextvars.ContextVar("hospital_wrote", default=False)


def request(method, path, key=None, **kwargs):
    if method == "GET":
        return outside(("GET", path, str(key or ""), repr(sorted((kwargs.get("params") or {}).items()))),
                       lambda: send(method, path, key, **kwargs))
    return send(method, path, key, **kwargs)


answered = contextvars.ContextVar("hospital_answered", default=None)     # what the hospital said in this turn (main.run_turn)


def outside(asked, fetch):
    """A question to the hospital that changes nothing, asked with no lock held. In a caller's turn it works as for the
    model: the turn is rolled back, which frees the call's row and the database connection, the hospital is asked, and
    the turn runs again with the answer. So it is also asked once, however often the turn runs, and one date of birth is
    never counted twice. After a change was sent the turn may not run again, and it is asked in place."""
    known = answered.get()
    if known is None:
        return fetch()
    if asked not in known:
        if wrote.get() or rehearsing.get():
            return fetch()
        import model_memory
        raise model_memory.NeedModel("hospital", asked, fetch)
    if isinstance(known[asked], Exception):
        raise known[asked]
    return copy.deepcopy(known[asked])


def check(path, body):
    """A question that is sent as a POST because it holds private details, and changes nothing the turn depends on."""
    return outside(("POST", path, "", repr(sorted(body.items()))), lambda: send("POST", path, json=body, changes=False))


def read(path, origin="desk", **params):
    """A read for the staff desk (appointment book, messages, patient search) or for patient messages."""
    return send("GET", path, params={k: v for k, v in params.items() if v is not None}, origin=origin)


CARDS = {}  # hospital patient id -> (expires, {"id", "name", "mrn"})


def patient_card(patient):
    """Name and MRN of a hospital patient, for staff screens; cached for five minutes. None if unavailable."""
    cached = CARDS.get(patient)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    try:
        found = read(f"/patients/{int(patient)}")
    except (Refused, Disabled, Unreachable):
        return None
    card = {"id": found["id"], "name": found["name"], "mrn": found["mrn"]}
    CARDS[patient] = (time.monotonic() + 300, card)
    return card


def patient_cards(patients):
    """{patient id: card} for a whole list in one request: a day's calls must not mean one request for each caller."""
    patients = {int(p) for p in patients if p}
    now = time.monotonic()
    missing = sorted(p for p in patients if CARDS.get(p, (0,))[0] <= now)
    for start in range(0, len(missing), 500):
        try:
            found = read("/patients/names", ids=",".join(map(str, missing[start:start + 500])))
        except (Refused, Disabled, Unreachable):
            break
        CARDS.update({card["id"]: (now + 300, card) for card in found})
    return {p: CARDS[p][1] for p in patients if p in CARDS}


# HTTPX clients are thread-safe. Reuse the connection pool for the configured hospital.
# Keep injected test transports scoped to their fixture.
from functools import lru_cache


@lru_cache(maxsize=1)
def hospital_client(url, timeout):
    return httpx.Client(base_url=url,timeout=timeout,limits=httpx.Limits(max_connections=24,max_keepalive_connections=8))


class Rehearsal(BaseException):
    """A rehearsed turn (ahead.py) reached something it may not do. Not an Exception, so nothing answers for it."""


rehearsing = contextvars.ContextVar("hospital_rehearsing", default=False)
PUBLIC_PATHS = ("/departments", "/doctors", "/slots", "/changes")


# A hospital that stops answering costs every caller who needs it the full timeout, and the turns they hold delay everybody
# else. After three requests in a row without any answer the next ones fail at once, and one at a time asks again. An error
# the hospital does answer with is quick and says nothing about the others, so it does not count.
BREAKER = model_gate.Breaker(float(os.environ.get("HOSPITAL_BREAKER_SECONDS", "5")))


def ask(client, *request, **kwargs):
    if not BREAKER.allow():
        raise NotSent("no answer to the last requests")
    try:
        response = client.request(*request, **kwargs)
    except httpx.HTTPError:
        BREAKER.failed()
        raise
    except BaseException:
        BREAKER.cancel_trial()
        raise
    BREAKER.succeeded()
    return response


about_to_wait = contextvars.ContextVar("hospital_about_to_wait", default=None)     # called before a change is sent (main.Place)


def send(method, path, key=None, origin=None, changes=True, **kwargs):
    """One request to the hospital, timed under the caller turn that made it (tracing.py)."""
    began, outcome = time.monotonic(), "ok"
    try:
        return _send(method, path, key, origin, changes, **kwargs)
    except Exception as exc:
        outcome = type(exc).__name__
        raise
    finally:
        tracing.hospital(method, path, began, outcome)


def _send(method, path, key, origin, changes, **kwargs):
    if rehearsing.get() and (method != "GET" or not path.startswith(PUBLIC_PATHS)):
        raise Rehearsal(method)
    before = wrote.get()
    if method != "GET" and changes:
        wrote.set(True)
        if about_to_wait.get():
            about_to_wait.get()()
    headers = {"Authorization": "Bearer " + os.environ.get("HOSPITAL_API_KEY", ""), "X-Vocura-Source": origin or source.get()}
    if key:
        headers["Idempotency-Key"] = str(key)
    if tracing.current():
        headers["X-Trace-Id"] = tracing.current()
    try:
        url = os.environ["HOSPITAL_API_URL"].rstrip("/") + "/api/v1"
        timeout = float(os.environ.get("HOSPITAL_TIMEOUT","5"))
        with runtime_trace.waiting("hospital"):
            if transport is None:
                response = ask(hospital_client(url,timeout),method,path,headers=headers,**kwargs)
            else:
                with httpx.Client(base_url=url,transport=transport,timeout=timeout) as client:
                    response = client.request(method,path,headers=headers,**kwargs)
    except NotSent:
        wrote.set(before)
        raise
    except httpx.HTTPError as exc:
        raise Unreachable(type(exc).__name__) from exc
    try:
        body = response.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if response.status_code == 403 and error == "integration_disabled":
        raise Disabled()
    if response.status_code == 429 and method == "GET":
        raise Unreachable("Hospital read throttled")
    if response.status_code in (404, 409, 422, 429) and error:
        raise Refused(error)
    if response.status_code >= 300 or body is None:
        raise Unreachable(f"HTTP {response.status_code}")
    return body


# ------------------------------------------------------------------ working copy

def prepare(db):
    """At startup: the clinics in use are the hospital's when connected, Vocura's own otherwise."""
    db.execute("INSERT INTO hospital_link DEFAULT VALUES ON CONFLICT DO NOTHING")
    if connected():
        db.execute("UPDATE clinics SET active=false WHERE source='local' AND active")
    else:
        db.execute("UPDATE clinics SET active=(source='local') WHERE active<>(source='local')")
    remember_names(db)


def remember_names(db):
    """Hindi replies name hospital departments, doctors and places the way the hospital spells them in Hindi."""
    names = set()
    for row in db.execute("""SELECT department, department_hi, clinician, clinician_hi, location, location_hi,
            preparation, preparation_hi FROM clinics WHERE source='hospital'"""):
        for english, hindi_text in zip(row[::2], row[1::2]):
            if english and not hindi.DEVANAGARI.search(hindi_text or ""):
                names.add(english)
            elif english and hindi_text:
                hindi.VALUES[english] = hindi_text
                hindi.VALUES[english.lower()] = hindi_text
    hindi.NAMES = names
    import specialties      # it reads modules that use this one
    specialties.refresh(db)


def sync_catalogue(db):
    import specialties
    departments = {d["id"]: d for d in request("GET", "/departments")}
    known_as = specialties.codes(departments.values())
    doctors = request("GET", "/doctors")
    if not doctors:         # a hospital always has doctors: keep the ones we know and ask again, instead of offering nobody
        raise Unreachable("no doctors in the answer")
    for doctor in doctors:
        d = departments[doctor["department_id"]]
        db.execute("""INSERT INTO clinics(id,department,clinician,hours,source,active,department_code,department_hi,
                clinician_hi,his_doctor,location,location_hi,preparation,preparation_hi,clinician_gender,
                qualification,languages,room,treats,treats_hi)
            VALUES (%s,%s,%s,'{}','hospital',true,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (id) DO UPDATE SET department=excluded.department, clinician=excluded.clinician,
                source='hospital', active=true, department_code=excluded.department_code,
                department_hi=excluded.department_hi, clinician_hi=excluded.clinician_hi, his_doctor=excluded.his_doctor,
                location=excluded.location, location_hi=excluded.location_hi, preparation=excluded.preparation,
                preparation_hi=excluded.preparation_hi, clinician_gender=excluded.clinician_gender,
                qualification=excluded.qualification, languages=excluded.languages, room=excluded.room,
                treats=excluded.treats, treats_hi=excluded.treats_hi""",
            (PREFIX + doctor["code"], d["name"], doctor["name"], known_as[d["id"]], d["name_hi"], doctor["name_hi"],
             doctor["id"], d["location"], d["location_hi"], d["preparation"], d["preparation_hi"],
             doctor.get("gender"), doctor.get("qualification") or None, doctor.get("languages") or None,
             doctor.get("room") or None, d.get("treats") or None, d.get("treats_hi") or None))
    working = [PREFIX + doctor["code"] for doctor in doctors]
    db.execute("UPDATE clinics SET active=(id=ANY(%s)) WHERE active<>(id=ANY(%s))", (working, working))
    # Reminders and the staff console read what to bring and where to go from reminder_guides.
    db.execute("""INSERT INTO reminder_guides(clinic,visit_type,documents,preparation,location,approved_by)
        SELECT c.id, t.kind,
            CASE t.kind WHEN 'referral' THEN 'Photo ID, appointment confirmation and referral letter'
                WHEN 'Follow-up' THEN 'Photo ID, appointment confirmation and previous visit summary'
                ELSE 'Photo ID and appointment confirmation' END,
            c.preparation, c.location, 'hospital system'
        FROM clinics c CROSS JOIN (VALUES ('New visit'),('Follow-up'),('referral'),('General visit')) t(kind)
        WHERE c.source='hospital'
        ON CONFLICT (clinic,visit_type) DO UPDATE SET preparation=excluded.preparation, location=excluded.location""")
    remember_names(db)


def store_slots(db, rows):
    """rows: (hospital slot id, hospital doctor id, starts, status)."""
    # A slot changed twice since the last read (booked, then cancelled) keeps only its latest state: one upsert
    # cannot touch the same row twice.
    rows = list({row[0]: row for row in rows}.values())
    if not rows:
        return
    ids, doctors, starts, statuses = map(list, zip(*rows))
    db.execute("""INSERT INTO slots(starts,clinic,his_id,his_status)
        SELECT r.starts::timestamp, c.id, r.his_id, r.status
        FROM unnest(%s::bigint[],%s::int[],%s::text[],%s::text[]) r(his_id,doctor,starts,status)
        JOIN clinics c ON c.his_doctor=r.doctor
        ON CONFLICT (clinic,starts) DO UPDATE SET his_id=excluded.his_id, his_status=excluded.his_status""",
               (ids, doctors, starts, statuses))


def sync_slots(db):
    """Read every slot of the next three weeks. The hospital answers with the change-feed position its snapshot
    was read at, so following the feed from there misses nothing."""
    data = request("GET", "/slots", params={"status": "any"})
    store_slots(db, [(s["id"], s["doctor_id"], s["starts"], s["status"]) for s in data["slots"]])
    db.execute("UPDATE hospital_link SET cursor=%s, full_sync_at=now()", (data["cursor"],))


def follow_changes(db):
    cursor = db.execute("SELECT cursor FROM hospital_link").fetchone()[0]
    while True:
        data = request("GET", "/changes", params={"after": cursor, "limit": 500})
        if data["reset"]:
            return sync_slots(db)
        store_slots(db, [(c["slot_id"], c["doctor_id"], c["starts"], c["slot_status"]) for c in data["changes"]])
        cursor = data["cursor"]
        db.execute("UPDATE hospital_link SET cursor=%s", (cursor,))
        if len(data["changes"]) < 500:
            return


def step(full=False):
    """One sync pass: the change feed, or everything again every five minutes (and after a restart)."""
    with psycopg.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(870047)")  # one sync at a time; not the audit lock (870042)
        db.execute("INSERT INTO hospital_link DEFAULT VALUES ON CONFLICT DO NOTHING")
        stale = db.execute("""SELECT full_sync_at IS NULL OR full_sync_at<now()-interval '5 minutes'
            FROM hospital_link""").fetchone()[0]
        try:
            with db.transaction():
                if full or stale:
                    # A full refresh writes clinics then slots. A waiting-list
                    # move writes slots then checks a clinic foreign key, after
                    # a hospital write. Serialize before taking either row lock.
                    db.execute("SELECT pg_advisory_xact_lock(%s)", (WAITLIST_LOCK,))
                    sync_catalogue(db)
                    sync_slots(db)
                else:
                    follow_changes(db)
            db.execute("UPDATE hospital_link SET enabled=true, problem=NULL, synced_at=now()")
        except Disabled:
            db.execute("UPDATE hospital_link SET enabled=false, problem='integration_disabled', synced_at=now()")
        except Unreachable as exc:
            db.execute("UPDATE hospital_link SET problem=%s", (str(exc),))


async def follow():
    while True:
        try:
            await asyncio.to_thread(step)
        except (psycopg.Error, Refused, KeyError, ValueError):
            logging.exception("Hospital sync failed")
        try:
            import booking_check
            await asyncio.to_thread(booking_check.after_a_crash)
            await asyncio.to_thread(booking_check.settle_open)
        except (Unreachable, Refused, Disabled):
            pass                        # asked again in the next round
        except (psycopg.Error, KeyError, ValueError):
            logging.exception("Unanswered bookings could not be checked")
        leader.passed(follow)
        await asyncio.sleep(2)


follow.every = 2


def switched_off(db):
    """True while the hospital has the Vocura integration switched off: booking requests go to staff."""
    return connected() and not db.execute("SELECT coalesce(bool_and(enabled), true) FROM hospital_link").fetchone()[0]


def mark_off(db):
    db.execute("UPDATE hospital_link SET enabled=false, problem='integration_disabled'")


# ------------------------------------------------------------------ writes

in_turn = contextvars.ContextVar("hospital_in_turn", default=None)      # (call id, turn id) while a caller's turn runs


def noting(operation, **data):
    """Note on a connection of its own what is about to be sent. If this process dies between the hospital's yes and our
    commit, the note is what is left, and booking_check asks the hospital what became of it."""
    if in_turn.get():
        with psycopg.connect(autocommit=True) as db:
            db.execute("""INSERT INTO open_writes(call_id,turn_id,operation,data) VALUES (%s,%s,%s,%s)
                ON CONFLICT (call_id,turn_id,operation) DO UPDATE SET data=excluded.data, at=clock_timestamp()""",
                       (*in_turn.get(), operation, Jsonb(data)))


def noted(db):
    """This turn is about to commit with the outcome in it: the note has done its work."""
    if in_turn.get():
        db.execute("DELETE FROM open_writes WHERE call_id=%s AND turn_id=%s", in_turn.get())


def book(db, ref, op, call):
    """Write booking `ref` (inserted, not yet committed) to the hospital system as the identified caller's
    appointment. Raises Refused or Disabled (nothing written there) or Unreachable (unknown)."""
    slot, patient, visit = db.execute("""SELECT s.his_id, c.his_patient, b.visit_type FROM bookings b
        JOIN slots s ON s.clinic=b.clinic AND s.starts=b.starts, calls c WHERE b.ref=%s AND c.id=%s""",
                                      (ref, call)).fetchone()
    if patient is None:
        raise Refused("patient_not_identified")
    if permission.to_book(db, call) != "yes":       # the last word, whatever was said on the way here
        raise Refused("permission_needed")
    from control import gate
    gate.require("book")
    clinic, starts = db.execute("SELECT clinic, starts FROM bookings WHERE ref=%s", (ref,)).fetchone()
    terms = gate.digest(call, "his-book", patient, op, clinic, starts, slot, VISIT_TYPES.get(visit, "new"))
    noting("book", key=str(op), clinic=clinic, slot=str(starts), terms=terms)
    made = request("POST", "/appointments", key=op,
                   json={"slot_id": slot, "patient_id": patient, "visit_type": VISIT_TYPES.get(visit, "new")})
    from waitlist import matches_receipt
    intent = dict(key=str(op), clinic=clinic, slot=str(starts), terms=terms)
    if not matches_receipt(db, call, op, made, intent=intent):
        raise Unreachable("Hospital booking receipt does not establish the agreed terms")
    db.execute("UPDATE bookings SET his_appointment=%s WHERE ref=%s", (made["id"], ref))
    db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (slot,))
    return made


def refused(db, clinic, starts, error):
    if error == "slot_taken":
        db.execute("UPDATE slots SET his_status='booked' WHERE clinic=%s AND starts=%s", (clinic, starts))


def find(op):
    """The hospital's appointment made under idempotency key `op`, if any (for a turn whose answer was lost)."""
    found = request("GET", "/appointments", params={"idempotency_key": str(op)})
    if (not isinstance(found,list) or len(found)>1
            or (found and (not isinstance(found[0],dict) or not found[0].get("id")))):
        raise Unreachable("Unverifiable hospital operation receipt")
    return found[0] if found else None
