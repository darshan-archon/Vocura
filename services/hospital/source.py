"""Plug in the hospital's own database (docs/CONNECT_YOUR_HOSPITAL.md).

Without HOSPITAL_SOURCE this service is the demo hospital. With it, the hospital's own database is the record and this
service is the adapter in front of it: Vocura still talks to the same /api/v1, and nothing in Vocura changes.

    HOSPITAL_SOURCE      a mapping file (sources/*.toml): one SELECT per kind of record, using our column names, and
                         the statements that register, book, move and cancel in the hospital's own tables
    HOSPITAL_SOURCE_URL  the database address, with a login that may do only those things. Never put it in the mapping.

Reads: the timetable and visits of a few weeks are copied here every few seconds; a patient is copied only when they
call, are searched for by staff, or have a visit in that window. Writes: the hospital's database first, in one
transaction of its own, then our copy. A statement that changes no row means somebody else got there first, and the
whole write is undone. A write whose answer was lost is found again (`recover`) instead of being made twice.
"""
import logging
import os
import re
import tomllib
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import bindparam, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

log = logging.getLogger("hospital.source")
LOCK = 8120  # our copy: writes share it, a refresh takes it alone while it applies what it read

# kind of record -> (columns the SELECT must have, columns it may have)
COLUMNS = {
    "departments": ({"id", "name"}, {"code", "name_hi", "location", "location_hi", "preparation", "preparation_hi", "treats", "treats_hi"}),
    "doctors": ({"id", "name", "department_id"}, {"code", "name_hi", "qualification", "room", "languages", "gender"}),
    "slots": ({"doctor_id", "starts", "status"}, {"id", "places"}),
    "sessions": ({"doctor_id", "weekday", "starts", "ends"}, {"minutes", "places"}),
    "leave": ({"doctor_id", "starts", "ends"}, set()),
    "patients": ({"id", "name", "phone", "date_of_birth"}, {"mrn", "sex", "language"}),
    "appointments": ({"id", "doctor_id", "starts", "patient_id", "status"}, {"visit_type", "created", "token"}),
    "bills": ({"appointment_id", "amount", "status"}, set()),
    "labs": ({"id", "appointment_id", "test", "status"}, set()),
}
NEEDED = ("departments", "doctors", "patients", "appointments")
WRITES = {
    "register": {"name", "first_name", "last_name", "date_of_birth", "sex", "phone", "language", "now"},
    "book": {"doctor", "slot", "starts", "ends", "day", "time", "patient", "visit_type", "now"},
    "move": {"appointment", "doctor", "slot", "starts", "ends", "day", "time", "old_doctor", "old_slot", "old_starts",
             "patient", "now"},
    "cancel": {"appointment", "doctor", "slot", "starts", "day", "time", "patient", "now"},
}
# The words we use, and what they mean when the mapping does not say how the hospital writes them.
VALUES = {
    "slot_status": ("open", "booked", "blocked"),
    "appointment_status": ("booked", "arrived", "completed", "cancelled", "no-show"),
    "visit_type": ("new", "follow-up", "referral"),
    "bill_status": ("processing", "payment due", "settled"),
    "lab_status": ("processing", "ready for collection"),
    "sex": ("F", "M", "O"),
    "gender": ("female", "male"),
    "language": ("en", "hi"),
}
LIVE = ("booked", "arrived", "completed", "no-show")


class MappingError(Exception):
    """The mapping file or the database does not fit; the message says what to change, in plain words."""


class Down(Exception):
    """The hospital's database did not answer. A write may or may not have happened there."""


class Refused(Exception):
    """The hospital's database turned a write down. Nothing was changed there."""


def digits(value):
    found = "".join(c for c in str(value or "") if c.isdigit())
    return found[-10:] if len(found) >= 10 else ""


def words(value):
    return " ".join(str(value or "").split())


def moment(value):
    """A visit's time as India wall-clock time, however the database hands it over."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.strip())
    if isinstance(value, datetime):
        if value.tzinfo:
            from zoneinfo import ZoneInfo
            value = value.astimezone(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
        return value.replace(second=0, microsecond=0)
    raise MappingError(f"'{value}' is not a date and time.")


def clock(value):
    if isinstance(value, timedelta):  # MySQL's TIME
        return (datetime.min + value).time()
    if isinstance(value, str):
        return time.fromisoformat(value.strip().zfill(5) if len(value.strip()) < 6 else value.strip().zfill(8))
    return value.time() if isinstance(value, datetime) else value


def born(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else datetime.fromisoformat(str(value).strip()[:10]).date()


def sql(statement, names):
    """The hospital's SQL with only our own :names as values; any other colon ('09:00', ':00') is just text."""
    return text(re.sub(r"(?<![:\w\\]):(\w+)", lambda m: m[0] if m[1] in names else "\\" + m[0], statement))


def key(value):
    return None if value is None else str(value).strip()


# Give up quickly: a caller is on the line.
TIMEOUTS = {
    "postgresql": {"connect_timeout": 4, "options": "-c statement_timeout=8000"},
    "mysql": {"connect_timeout": 4, "read_timeout": 8, "write_timeout": 8},
    "mariadb": {"connect_timeout": 4, "read_timeout": 8, "write_timeout": 8},
    "mssql": {"login_timeout": 4, "timeout": 8},
    "oracle": {"tcp_connect_timeout": 4},
    "sqlite": {"timeout": 8},
}
DRIVERS = {"postgresql": "postgresql+psycopg", "postgres": "postgresql+psycopg", "mysql": "mysql+pymysql",
           "mariadb": "mariadb+pymysql", "mssql": "mssql+pymssql", "sqlserver": "mssql+pymssql", "oracle": "oracle+oracledb"}


class Source:
    def __init__(self, mapping, url):
        self.mapping, self.name = mapping, mapping.get("name") or "the hospital's database"
        self.queries = mapping.get("read") or {}
        self.writes = {action: [s] if isinstance(s, str) else list(s) for action, s in (mapping.get("write") or {}).items()}
        self.every = max(3, int(mapping.get("refresh_seconds", 10)))
        self.back, self.ahead = int(mapping.get("days_back", 14)), int(mapping.get("days_ahead", 21))
        self.check_mapping()
        self.to_ours, self.to_theirs = {}, {}
        for kind, ours in VALUES.items():
            given = (mapping.get("values") or {}).get(kind, {})
            unknown = set(given) - set(ours)
            if unknown:
                raise MappingError(f"[values.{kind}] has '{sorted(unknown)[0]}'. Use only: {', '.join(ours)}.")
            for our in ours:
                theirs = given.get(our, [our])
                theirs = theirs if isinstance(theirs, list) else [theirs]
                self.to_theirs[kind, our] = theirs[0] if theirs else our
                for value in theirs:
                    self.to_ours[kind, str(value).strip().lower()] = our
        self.strange = {}  # (kind, the hospital's word) -> how often: words the mapping does not explain
        address = make_url(url)
        if address.drivername in DRIVERS:
            address = address.set(drivername=DRIVERS[address.drivername])
        family = address.get_backend_name()
        self.engine = create_engine(address, pool_size=4, max_overflow=4, pool_timeout=4, pool_pre_ping=True,
                                    pool_recycle=1800, connect_args=TIMEOUTS.get(family, {}))
        if family == "sqlite":
            import sqlite3
            sqlite3.register_adapter(datetime, lambda at: at.isoformat(" "))
            sqlite3.register_adapter(date, date.isoformat)
            event.listen(self.engine, "connect", lambda db, _: db.execute("PRAGMA foreign_keys=ON"))
        if family == "oracle":
            event.listen(self.engine, "connect", lambda db, _: setattr(db, "call_timeout", 8000))

    # ------------------------------------------------------------ the mapping

    def check_mapping(self):
        for kind in self.queries:
            if kind not in COLUMNS:
                raise MappingError(f"[read] has '{kind}'. Use only: {', '.join(COLUMNS)}.")
        missing = [kind for kind in NEEDED if kind not in self.queries]
        if missing:
            raise MappingError(f"[read] needs a SELECT for {', '.join(missing)}.")
        if ("slots" in self.queries) == ("sessions" in self.queries):
            raise MappingError("[read] needs either 'slots' (a table of times) or 'sessions' (each doctor's weekly hours), not both.")
        for action, statements in self.writes.items():
            if action not in WRITES:
                raise MappingError(f"[write] has '{action}'. Use only: {', '.join(WRITES)}.")
            for statement in statements:
                strange = set(re.findall(r"(?<![:\w]):([a-z]\w*)", statement)) - WRITES[action]
                if strange:
                    raise MappingError(f"[write] {action} uses :{sorted(strange)[0]}. It can use: "
                                       + ", ".join(":" + w for w in sorted(WRITES[action])) + ".")

    def ours(self, kind, value, otherwise):
        if value is None or not str(value).strip():
            return otherwise
        found = self.to_ours.get((kind, str(value).strip().lower()))
        if found is None:
            if (kind, str(value)) not in self.strange:
                log.warning("The mapping does not say what %s '%s' means; reading it as '%s'.", kind, value, otherwise)
            self.strange[kind, str(value)] = self.strange.get((kind, str(value)), 0) + 1
        return found or otherwise

    # ------------------------------------------------------------ reading

    def rows(self, kind, where="", db=None, **params):
        """The hospital's records of one kind as dicts with our column names. `where` filters on those names."""
        if kind not in self.queries:
            return []
        query = self.queries[kind].strip().rstrip(";")
        start = datetime.combine(self.today() - timedelta(days=self.back), time())
        window = {"window_from": start, "window_to": datetime.combine(self.today() + timedelta(days=self.ahead + 1), time())}
        params |= {name: value for name, value in window.items() if re.search(rf":{name}\b", query + where)}
        statement = sql(f"SELECT * FROM ({query}) q {where}", params)
        lists = [bindparam(name, expanding=True) for name, value in params.items() if isinstance(value, list)]
        statement = statement.bindparams(*lists) if lists else statement
        try:
            if db is not None:
                found = db.execute(statement, params).mappings().all()
            else:
                with self.engine.connect() as own:
                    found = own.execute(statement, params).mappings().all()
        except SQLAlchemyError as exc:
            raise Down(f"reading {kind}: {type(exc).__name__}: {str(getattr(exc, 'orig', exc))[:200]}") from exc
        found = [{name.lower(): value for name, value in row.items()} for row in found]
        if found:
            missing = COLUMNS[kind][0] - set(found[0])
            if missing:
                raise MappingError(f"[read] {kind} needs a column called {', '.join(sorted(missing))} "
                                   f"(write: SELECT your_column AS {sorted(missing)[0]}).")
        return found

    def among(self, kind, column, values):
        """Rows whose `column` is one of `values`, asked for in batches."""
        values, found = sorted({key(v) for v in values if v is not None}), []
        for at in range(0, len(values), 300):
            found += self.rows(kind, f"WHERE q.{column} IN :wanted", wanted=values[at:at + 300])
        return found

    @staticmethod
    def today():
        import app
        return app.now().date()

    def timetable(self):
        """{(doctor, starts): (their slot id, status, places)} for the days we copy."""
        found = {}
        if "slots" in self.queries:
            for row in self.rows("slots", "WHERE q.starts >= :window_from AND q.starts < :window_to"):
                found[key(row["doctor_id"]), moment(row["starts"])] = (
                    key(row.get("id")), self.ours("slot_status", row["status"], "blocked"), max(1, int(row.get("places") or 1)))
            return found
        away = {}
        for row in self.rows("leave"):
            away.setdefault(key(row["doctor_id"]), []).append((moment(row["starts"]), moment(row["ends"])))
        sessions = self.rows("sessions")
        first = self.today() - timedelta(days=self.back)
        for offset in range(self.back + self.ahead + 1):
            day = first + timedelta(days=offset)
            for row in sessions:
                if int(row["weekday"]) != day.isoweekday():
                    continue
                doctor, step = key(row["doctor_id"]), timedelta(minutes=max(5, int(row.get("minutes") or 15)))
                at, ends = datetime.combine(day, clock(row["starts"])), datetime.combine(day, clock(row["ends"]))
                while at + step <= ends:
                    off = any(a <= at < b for a, b in away.get(doctor, []))
                    found[doctor, at] = (None, "blocked" if off else "open", max(1, int(row.get("places") or 1)))
                    at += step
        return found

    def patients_by_phone(self, phone):
        """Everyone registered on a mobile number. The plain ways to store it first (an index can answer those)."""
        spellings = [phone, "91" + phone, "+91" + phone, "0" + phone]
        found = self.rows("patients", "WHERE q.phone IN :spellings", spellings=spellings) or \
            self.rows("patients", "WHERE q.phone LIKE :ending", ending="%" + phone)
        return [row for row in found if digits(row["phone"]) == phone]

    def search(self, typed):
        number = "".join(c for c in typed if c.isdigit())
        found = self.rows("patients", "WHERE LOWER(q.name) LIKE :name", name="%" + words(typed).lower() + "%") if words(typed) else []
        if number:
            column = "mrn" if re.search(r"\bmrn\b", self.queries["patients"], re.I) else "id"
            try:
                found += self.rows("patients", f"WHERE q.{column} = :mrn", mrn=typed.strip())
            except Down:
                pass  # what was typed cannot be a patient number here
        if len(number) >= 4:
            found += self.rows("patients", "WHERE q.phone LIKE :ending", ending="%" + number)
        return found[:40]

    # ------------------------------------------------------------ writing

    def run(self, action, params, done=None):
        """One write in the hospital's own transaction. Every statement must change something, or none of them count."""
        if action not in self.writes:
            raise Refused("integration_disabled")  # the hospital lets Vocura read only: staff do this one
        try:
            with self.engine.begin() as db:
                if done and done(db):
                    return "already"
                for statement in self.writes[action]:
                    used = {name: params[name] for name in re.findall(r"(?<![:\w]):([a-z]\w*)", statement) if name in params}
                    if db.execute(sql(statement, used), used).rowcount == 0:
                        raise Refused("nothing_changed")
        except IntegrityError as exc:
            raise Refused("nothing_changed") from exc  # their own unique rule: somebody else has it
        except SQLAlchemyError as exc:
            raise Down(f"{action}: {type(exc).__name__}: {str(getattr(exc, 'orig', exc))[:200]}") from exc
        return "done"

    def visit(self, doctor, starts, patient, db=None):
        """The patient's live visit with this doctor at this time, if the hospital has one."""
        for row in self.rows("appointments", "WHERE q.patient_id = :patient AND q.doctor_id = :doctor AND q.starts = :at",
                             db=db, patient=patient, doctor=doctor, at=starts):
            if self.ours("appointment_status", row["status"], "booked") in ("booked", "arrived"):
                return row
        return None

    def when(self, starts, minutes=15):
        return {"starts": starts, "ends": starts + timedelta(minutes=minutes), "day": starts.date(),
                "time": starts.strftime("%H:%M:%S")}

    def book(self, doctor, slot, starts, patient, visit_type, now):
        self.run("book", {"doctor": doctor, "slot": slot, **self.when(starts), "patient": patient, "now": now,
                          "visit_type": self.to_theirs["visit_type", visit_type]},
                 done=lambda db: self.visit(doctor, starts, patient, db))
        made = self.visit(doctor, starts, patient)
        if not made:
            raise Down("book: the new visit cannot be read back; check that [read] appointments shows new bookings")
        return made

    def move(self, appointment, old, new, patient, now):
        """old, new: (doctor, their slot id, starts)."""
        self.run("move", {"appointment": appointment, "patient": patient, "now": now, "doctor": new[0], "slot": new[1],
                          **self.when(new[2]), "old_doctor": old[0], "old_slot": old[1], "old_starts": old[2]},
                 done=lambda db: self.visit(new[0], new[2], patient, db))
        return self.visit(new[0], new[2], patient)

    def cancel(self, appointment, doctor, slot, starts, patient, now):
        when = self.when(starts)
        when.pop("ends")
        self.run("cancel", {"appointment": appointment, "doctor": doctor, "slot": slot, **when, "patient": patient, "now": now},
                 done=lambda db: not self.visit(doctor, starts, patient, db))

    def register(self, name, date_of_birth, phone, sex, language, now):
        """The hospital's record of a new patient; the same person on the same number is not registered twice."""
        def same(db=None):
            for row in self.patients_by_phone(phone) if db is None else self.rows(
                    "patients", "WHERE q.phone LIKE :ending", db=db, ending="%" + phone):
                if words(row["name"]).lower() == words(name).lower() and born(row["date_of_birth"]) == date_of_birth:
                    return row
            return None
        first, _, last = words(name).partition(" ")
        said = self.run("register", {"name": words(name), "first_name": first, "last_name": last, "phone": phone, "now": now,
                                     "date_of_birth": date_of_birth, "sex": self.to_theirs["sex", sex or "O"],
                                     "language": self.to_theirs["language", language]}, done=same)
        made = same()
        if not made:
            raise Down("register: the new patient cannot be read back; check [read] patients")
        return made, said == "done"


# ---------------------------------------------------------------- our copy of it

def prepare(db):
    """Our tables hold a copy here, so a rule that belongs to the hospital's own database is not repeated."""
    if db.execute("SELECT 1 FROM departments WHERE source_id IS NULL LIMIT 1").fetchone():
        raise MappingError("This database already holds the demo hospital. Start the connected hospital with an empty one.")
    db.execute("""ALTER TABLE patients ALTER COLUMN date_of_birth DROP NOT NULL;
        ALTER TABLE patients DROP CONSTRAINT IF EXISTS patients_phone_check;
        DROP INDEX IF EXISTS one_live_appointment_per_slot""")


def code_of(row, name="code"):
    return re.sub(r"[^a-z0-9]+", "-", str(row.get(name) or row["id"]).lower()).strip("-") or key(row["id"])


def keep_patient(db, source, row):
    """Copy one patient; returns our id."""
    phone, name = digits(row["phone"]), words(row["name"]) or "Patient"
    return db.execute("""INSERT INTO patients(source_id,mrn,full_name,date_of_birth,sex,phone,language)
        VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (source_id) DO UPDATE SET mrn=excluded.mrn, full_name=excluded.full_name,
            date_of_birth=excluded.date_of_birth, sex=excluded.sex, phone=excluded.phone, language=excluded.language RETURNING id""",
        (key(row["id"]), key(row.get("mrn")) or key(row["id"]), name, born(row["date_of_birth"]),
         source.ours("sex", row.get("sex"), None), phone, source.ours("language", row.get("language"), "en"))).fetchone()[0]


def keep_slot(db, doctor, starts, theirs=None, status="blocked", places=1):
    return db.execute("""INSERT INTO slots(doctor_id,starts,status,source_id,places) VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (doctor_id,starts) DO UPDATE SET source_id=coalesce(excluded.source_id,slots.source_id) RETURNING id""",
        (doctor, starts, status, theirs, places)).fetchone()[0]


def keep_visit(db, source, row, slot, patient, voice=False, before=None):
    """Copy one visit; returns our id. `before`: leave alone what was written here after the hospital was read."""
    status = source.ours("appointment_status", row["status"], "booked")
    made = db.execute("""INSERT INTO appointments(source_id,slot_id,patient_id,visit_type,status,source,token,created_at,written_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,coalesce(%s,now()),clock_timestamp())
        ON CONFLICT (source_id) DO UPDATE SET slot_id=excluded.slot_id, patient_id=excluded.patient_id, status=excluded.status,
            visit_type=excluded.visit_type, token=coalesce(excluded.token,appointments.token), updated_at=now(),
            written_at=clock_timestamp()
        WHERE %s::timestamptz IS NULL OR appointments.written_at < %s RETURNING id""",
        (key(row["id"]), slot, patient, source.ours("visit_type", row.get("visit_type"), "new"), status,
         "voice reception" if voice else "front desk", row.get("token"), row.get("created"), before, before)).fetchone()
    return made and made[0]


def settle(db, slot, base=None, appointment=None):
    """A time is taken when its places are; otherwise it is what the timetable says. Tells Vocura if that changed."""
    import app
    status, places, timetable = db.execute("SELECT status, places, timetable FROM slots WHERE id=%s FOR UPDATE", (slot,)).fetchone()
    base = base or timetable
    live = db.execute("SELECT count(*) FROM appointments WHERE slot_id=%s AND status<>'cancelled'", (slot,)).fetchone()[0]
    wanted = "booked" if live >= places else base
    db.execute("UPDATE slots SET timetable=%s, written_at=clock_timestamp() WHERE id=%s", (base, slot))
    if wanted != status:
        app.set_slot(db, slot, wanted, appointment)


def refresh(connect, source):
    """Bring our copy up to date with the hospital: departments, doctors, the timetable and the visits of the window."""
    with connect() as db:
        read_at = db.execute("SELECT clock_timestamp()").fetchone()[0]
        known = {r[0] for r in db.execute("SELECT source_id FROM patients WHERE source_id IS NOT NULL")}
    departments, doctors = source.rows("departments"), source.rows("doctors")
    times = source.timetable()
    visits = source.rows("appointments", "WHERE q.starts >= :window_from AND q.starts < :window_to")
    if not departments or not doctors:
        raise MappingError("[read] departments or doctors returned nothing.")
    people = source.among("patients", "id", {key(v["patient_id"]) for v in visits} - known)
    done = [v["id"] for v in visits if source.ours("appointment_status", v["status"], "booked") == "completed"]
    bills, labs = source.among("bills", "appointment_id", done), source.among("labs", "appointment_id", done)
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
        doctor_ids = keep_staff(db, source, departments, doctors)
        patient_ids = {key(p["id"]): keep_patient(db, source, p) for p in people}
        patient_ids = dict(db.execute("SELECT source_id, id FROM patients WHERE source_id IS NOT NULL")) | patient_ids
        window = (datetime.combine(source.today() - timedelta(days=source.back), time()),
                  datetime.combine(source.today() + timedelta(days=source.ahead + 1), time()))
        copied = {(d, s): (i, base, places, theirs) for i, d, s, base, places, theirs in db.execute(
            "SELECT id, doctor_id, starts, timetable, places, source_id FROM slots WHERE starts>=%s AND starts<%s", window)}
        slot_ids, touched = {}, {}
        for (doctor, starts), (theirs, status, places) in times.items():
            if doctor not in doctor_ids:
                continue
            at = doctor_ids[doctor], starts
            have = copied.get(at)
            if not have or have[1:] != (status, places, theirs):
                slot = have[0] if have else keep_slot(db, *at, theirs, "blocked", places)
                db.execute("UPDATE slots SET source_id=%s, places=%s WHERE id=%s", (theirs, places, slot))
                touched[slot] = status
                have = (slot,)
            slot_ids[at] = have[0]
        for at, have in copied.items():  # hours the doctor no longer keeps
            if at not in slot_ids and have[1] != "blocked":
                touched[have[0]] = "blocked"
        stored = {s: (i, slot, patient, status) for s, i, slot, patient, status in db.execute(
            """SELECT a.source_id, a.id, a.slot_id, a.patient_id, a.status FROM appointments a JOIN slots s ON s.id=a.slot_id
            WHERE a.source_id IS NOT NULL AND s.starts>=%s AND s.starts<%s""", window)}
        seen = set()
        for v in visits:
            doctor, patient = doctor_ids.get(key(v["doctor_id"])), patient_ids.get(key(v["patient_id"]))
            if doctor is None or patient is None:
                continue
            at, theirs = (doctor, moment(v["starts"])), key(v["id"])
            seen.add(theirs)
            slot = slot_ids.get(at) or (copied[at][0] if at in copied else keep_slot(db, *at))
            slot_ids[at] = slot
            have = stored.get(theirs)
            if have and have[1:] == (slot, patient, source.ours("appointment_status", v["status"], "booked")):
                continue
            if keep_visit(db, source, v, slot, patient, before=read_at):
                touched.setdefault(slot, None)
                if have and have[1] != slot:
                    touched.setdefault(have[1], None)
        gone = [t for t, have in stored.items() if t not in seen and have[3] != "cancelled"]
        if gone and not visits:
            raise MappingError(f"[read] appointments suddenly returned nothing; keeping the {len(gone)} visits already here.")
        for theirs in gone:  # deleted in the hospital's database
            row = db.execute("""UPDATE appointments SET status='cancelled', updated_at=now(), written_at=clock_timestamp()
                WHERE source_id=%s AND written_at<%s RETURNING slot_id""", (theirs, read_at)).fetchone()
            if row:
                touched.setdefault(row[0], None)
        written = {r[0] for r in db.execute("SELECT id FROM slots WHERE id=ANY(%s) AND written_at>%s", (list(touched), read_at))}
        for slot in sorted(set(touched) - written):
            settle(db, slot, touched[slot])
        keep_paperwork(db, source, bills, labs)
        db.execute("INSERT INTO source_state(one,refreshed_at,problem) VALUES (true,now(),NULL) "
                   "ON CONFLICT (one) DO UPDATE SET refreshed_at=now(), problem=NULL")
    return {"departments": len(departments), "doctors": len(doctors), "times": len(times), "visits": len(visits),
            "changed": len(touched)}


def keep_staff(db, source, departments, doctors):
    ids = {}
    for d in departments:
        name = words(d["name"])
        ids[key(d["id"])] = db.execute("""INSERT INTO departments(source_id,code,name,name_hi,location,location_hi,preparation,preparation_hi,treats,treats_hi)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (source_id) DO UPDATE SET code=excluded.code, name=excluded.name,
                name_hi=excluded.name_hi, location=excluded.location, location_hi=excluded.location_hi,
                preparation=excluded.preparation, preparation_hi=excluded.preparation_hi, treats=excluded.treats,
                treats_hi=excluded.treats_hi RETURNING id""",
            (key(d["id"]), code_of(d), name, words(d.get("name_hi")) or name, words(d.get("location")),
             words(d.get("location_hi")) or words(d.get("location")), words(d.get("preparation")),
             words(d.get("preparation_hi")) or words(d.get("preparation")), words(d.get("treats")) or None,
             words(d.get("treats_hi")) or None)).fetchone()[0]
    found = {}
    for d in doctors:
        if key(d["department_id"]) not in ids:
            continue
        name = words(d["name"])
        name = name if re.match(r"(?i)dr\b|doctor\b", name) else "Dr " + name
        name = re.sub(r"(?i)^(?:dr\.?|doctor)\s+", "Dr ", name)
        languages = d.get("languages") or "English, Hindi"
        languages = [w.strip() for w in (languages.split(",") if isinstance(languages, str) else languages) if w.strip()]
        found[key(d["id"])] = db.execute("""INSERT INTO doctors(source_id,code,name,name_hi,department_id,qualification,room,languages,gender,active)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,true) ON CONFLICT (source_id) DO UPDATE SET code=excluded.code, name=excluded.name,
                name_hi=excluded.name_hi, department_id=excluded.department_id, qualification=excluded.qualification,
                room=excluded.room, languages=excluded.languages, gender=excluded.gender, active=true RETURNING id""",
            (key(d["id"]), code_of(d), name, words(d.get("name_hi")) or name, ids[key(d["department_id"])],
             words(d.get("qualification")), words(d.get("room")), languages,
             source.ours("gender", d.get("gender"), None))).fetchone()[0]
    db.execute("UPDATE doctors SET active=false WHERE active AND NOT id=ANY(%s)", (list(found.values()),))
    return found


def keep_paperwork(db, source, bills, labs):
    for b in bills:
        db.execute("""INSERT INTO bills(appointment_id,amount,status) SELECT id,%s,%s FROM appointments WHERE source_id=%s
            ON CONFLICT (appointment_id) DO UPDATE SET amount=excluded.amount, status=excluded.status, updated_at=now()
            WHERE (bills.amount,bills.status) IS DISTINCT FROM (excluded.amount,excluded.status)""",
                   (round(float(b["amount"] or 0)), source.ours("bill_status", b["status"], "processing"), key(b["appointment_id"])))
    for o in labs:
        db.execute("""INSERT INTO lab_orders(source_id,appointment_id,test,status) SELECT %s,id,%s,%s FROM appointments WHERE source_id=%s
            ON CONFLICT (source_id) DO UPDATE SET test=excluded.test, status=excluded.status, updated_at=now()
            WHERE (lab_orders.test,lab_orders.status) IS DISTINCT FROM (excluded.test,excluded.status)""",
                   (key(o["id"]), words(o["test"]), source.ours("lab_status", o["status"], "processing"), key(o["appointment_id"])))


def refresh_patient(db, source, patient):
    """One caller's own visits, bills and reports, read now: what they ask about must not be a few seconds old."""
    row = db.execute("SELECT source_id FROM patients WHERE id=%s", (patient,)).fetchone()
    if not row or not row[0]:
        return
    since = datetime.combine(source.today() - timedelta(days=60), time())
    visits = source.rows("appointments", "WHERE q.patient_id = :patient AND q.starts >= :since", patient=row[0], since=since)
    db.execute("SELECT pg_advisory_xact_lock_shared(%s)", (LOCK,))
    doctors = dict(db.execute("SELECT source_id, id FROM doctors WHERE source_id IS NOT NULL"))
    seen = []
    for v in visits:
        if key(v["doctor_id"]) in doctors:
            keep_visit(db, source, v, keep_slot(db, doctors[key(v["doctor_id"])], moment(v["starts"])), patient)
            seen.append(key(v["id"]))
    db.execute("""UPDATE appointments a SET status='cancelled', updated_at=now(), written_at=clock_timestamp() FROM slots s
        WHERE s.id=a.slot_id AND a.patient_id=%s AND a.status<>'cancelled' AND s.starts>=%s AND NOT a.source_id=ANY(%s)""",
               (patient, since, seen))
    keep_paperwork(db, source, source.among("bills", "appointment_id", seen), source.among("labs", "appointment_id", seen))


# ---------------------------------------------------------------- in use

_active = {}


def active():
    """The connected hospital's database, or None for the demo hospital."""
    path, url = os.environ.get("HOSPITAL_SOURCE"), os.environ.get("HOSPITAL_SOURCE_URL")
    if not path:
        return None
    if (path, url) not in _active:
        _active.clear()
        _active[path, url] = load(path, url)
    return _active[path, url]


def load(path, url=None):
    file = Path(path) if Path(path).is_absolute() or Path(path).exists() else Path(__file__).parent / path
    if not file.exists():
        raise MappingError(f"There is no mapping file at {file}.")
    if not url:
        raise MappingError("Set HOSPITAL_SOURCE_URL to the hospital database's address.")
    try:
        mapping = tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise MappingError(f"{file.name} is not valid TOML: {exc}") from exc
    return Source(mapping, url)
