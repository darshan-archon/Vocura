"""The tools a new-engine conversation may use to reach hospital facts (docs/v2s/M3-DESIGN.md section 4).

Every tool runs in a read-only savepoint that is always rolled back, so it cannot change Vocura's tables. The tools
below send the hospital only GET requests; that is how they are written, nothing enforces it. A proposal is a question
for the caller and holds nothing. The legacy writers stay the only ones, and do not look at a proposal themselves: the
code that calls them must call `revalidate` first, in the same transaction.
"""
import hmac
import json
import logging
import os
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Callable, NamedTuple
from zoneinfo import ZoneInfo

import dialogue_tools
import doctor_choice
import hospital_desk
import hospital_link
import knowledge
import waitlist
from reception import events, memory_manager, state

INDIA = ZoneInfo("Asia/Kolkata")
READS, PROPOSALS = 3, 2  # per turn, refused calls included
OFFERED = 3  # times in one answer
OFFER_FOR = timedelta(minutes=3)  # as long as a legacy offer
REASONS = frozenset({"caller_requested_staff", "clinical_question_for_staff", "needs_staff_assistance"})
BILL = frozenset({"processing", "payment due", "settled"})
REPORT = frozenset({"processing", "ready for collection"})


class Refuse(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass
class Scope:
    """Built by the backend, never from model output: `reads` and `proposals` count up in it. A model that chooses its
    own calls gets one for the whole turn. The event desk chooses its calls itself, and builds one for each.

    `verified_subject` is the subject whose identity was checked. Without it no patient tool runs, even if the call has
    one subject. The database does not record it, so here the gateway relies on the backend being right."""
    call: str
    turn_id: str
    final: bool
    text: str
    subject: str
    memory_revision: int
    reads: int = 0
    proposals: int = 0
    verified_subject: str | None = None


class Tool(NamedTuple):
    category: str
    access: str  # public, verified or proposal
    arguments: dict  # name -> check. All are required
    function: Callable
    patient: bool = False  # needs the verified patient, whatever the access


@dataclass(frozen=True)
class Caller:
    """What the database says about this call now."""
    db: object
    scope: Scope
    language: str
    now: datetime
    patient: int | None = None
    purpose: str | None = None
    until: datetime | None = None  # when the verification ends
    code_until: datetime | None = None  # when the texted code ends, if it was given and is still live
    task: list | None = None  # what an offer depends on: see _task
    expires_at: str | None = None  # of the proposal being revalidated

    @property
    def local(self):
        return self.now.astimezone(INDIA).replace(tzinfo=None)


# ------------------------------------------------------------------ arguments

def _text(pattern):
    compiled = re.compile(pattern, re.ASCII)
    return lambda value: type(value) is str and len(value) <= 40 and bool(compiled.fullmatch(value))


def _one_of(*values):
    return lambda value: type(value) is str and value in values


def _when(pattern, parse):
    shaped = _text(pattern)

    def check(value):
        try:
            return shaped(value) and parse(value) is not None
        except ValueError:
            return False
    return check


def _or_any(check):
    return lambda value: check(value) or (type(value) is str and value == "any")


def _name(value):
    """Any one-line lower-case name. The catalogue decides whether it is a department, not its shape."""
    return type(value) is str and 0 < len(value) <= 100 and value.isprintable() and value == value.lower()


def _doctor(value):
    return type(value) is str and memory_manager.PREFERENCES["doctor"](value)


DAY = _when(r"\d{4}-\d\d-\d\d", date.fromisoformat)
CLOCK = _when(r"\d\d:\d\d", time.fromisoformat)
STARTS = _when(r"\d{4}-\d\d-\d\dT\d\d:\d\d", datetime.fromisoformat)


# ------------------------------------------------------------------ who is calling

# clock_timestamp(): now() stands still during a transaction, which may have waited for a lock or the hospital.
# `patient` is a mere candidate until it equals his_patient, and stage 'done' also follows a withdrawn check, so neither
# is proof alone. updated_at is no proof either: any new request renews it. Only hospital_desk.identified writes
# 'hospital.identified', when the date of birth matched or a new patient was registered. A later lookup or failed answer
# means that another check was begun. Three minutes is the rule of hospital_desk.checked_visit.
CALL = """SELECT c.closed_at IS NULL AND (c.opened_at IS NULL OR c.opened_at>clock_timestamp()-interval '15 minutes'),
    c.language, c.identity_disputed, c.his_patient, h.purpose,
    coalesce(h.patient=c.his_patient AND h.stage IN ('done','move','cancel') AND i.kind='hospital.identified', false),
    CASE WHEN h.stage='done' THEN i.at+interval '3 minutes' END,
    CASE WHEN h.code_digest='verified' THEN h.code_until END, clock_timestamp()
    FROM calls c LEFT JOIN hospital_sessions h ON h.call_id=c.id
    LEFT JOIN LATERAL (SELECT kind, at FROM call_events e WHERE e.call_id=c.id
        AND e.kind IN ('hospital.identified','hospital.lookup','hospital.verification_failed')
        ORDER BY e.seq DESC LIMIT 1) i ON true
    WHERE c.id=%s"""


def _caller(db, scope, tool):
    row = db.execute(CALL, (scope.call,)).fetchone()
    if not row or not row[0]:
        raise Refuse("call_closed")
    _, language, disputed, patient, purpose, linked, fresh, code, now = row
    if not tool.patient:
        return Caller(db, scope, language, now)
    _connected()
    if disputed:
        raise Refuse("identity_disputed")
    if patient is None or not linked:
        raise Refuse("verification_required")
    code = code if code and code > now else None
    until = max((end for end in (fresh, code) if end and end > now), default=None)
    if not until:
        raise Refuse("verification_expired")
    if scope.verified_subject != scope.subject:
        raise Refuse("subject_unverified")
    return Caller(db, scope, language, now, patient, purpose, until, code)


def _task(memory):
    """The active subject's task that a correction would be about, with what was asked for and when. During a detour
    that is the task it interrupted, so a parking question changes nothing here."""
    subject, pending = memory_manager.active_task(memory)
    if not pending or pending["goal"] == "information":
        pending = next((task for task in reversed(subject["tasks"]) if task["status"] == "suspended"), None)
    return pending and [pending["id"], pending["goal"], pending["preferences"], pending["refused"]]


# ------------------------------------------------------------------ shared reads

def _connected():
    if not hospital_link.connected():
        raise Refuse("not_supported")


def _catalogue(db):
    _connected()
    return doctor_choice.catalogue(db)


def _department(db, name):
    rows = [row for row in _catalogue(db) if name in (row[3], row[1].lower())]
    if not rows:
        raise Refuse("unknown_department")
    return rows


def _live(db):
    """Free times come from a copy that follows the hospital every two seconds. An old copy is not availability."""
    if hospital_link.switched_off(db):
        raise Refuse("switched_off")
    if not db.execute("""SELECT 1 FROM hospital_link WHERE problem IS NULL
            AND synced_at>clock_timestamp()-interval '1 minute'""").fetchone():
        raise Refuse("unavailable")


def _visit(clinic, department, name, starts):
    return {"doctor": clinic, "name": name, "department": department, "starts": starts.strftime("%Y-%m-%dT%H:%M")}


def _slot(caller, doctor, starts):
    """The catalogue row, time and hospital id of a slot that is free now."""
    db, when = caller.db, datetime.fromisoformat(starts)
    row = next((row for row in _catalogue(db) if row[0] == doctor), None)
    if not row:
        raise Refuse("unknown_doctor")
    _live(db)
    found = when in waitlist.choices(db, doctor, when.date(), "any", limit=500) and db.execute(
        "SELECT his_id FROM slots WHERE clinic=%s AND starts=%s AND his_id IS NOT NULL", (doctor, when)).fetchone()
    if not found:
        raise Refuse("slot_unavailable")
    return row, when, found[0]


def _own(caller, visits):
    """The hospital's answer must be about the patient of this call."""
    if any(visit["patient_id"] != caller.patient for visit in visits):
        raise Refuse("unavailable")
    return visits


def _appointment(caller, purpose):
    """The one appointment that can be changed, chosen as hospital_desk.act does. Needs the code given for this purpose."""
    if caller.purpose != purpose or not caller.code_until:
        raise Refuse("code_required")
    found = [visit for visit in _own(caller, hospital_desk.upcoming(caller.patient))
             if hospital_desk.starts(visit) > caller.local]
    if len(found) != 1:
        raise Refuse("staff_needed" if found else "no_appointment")
    clinic = hospital_desk.clinic_of(caller.db, found[0])
    if not clinic:
        raise Refuse("unavailable")
    return found[0], _visit(*clinic, hospital_desk.starts(found[0]))


def _proposal(caller, tool, facts, target, *ends):
    """The digest covers all that makes this offer this one, its end included. It is keyed because it is stored in
    events, and a patient or appointment number is easy to guess."""
    if tool in state.CONSENT_TOOLS and caller.task and caller.task[1] != tool:
        raise Refuse("different_task")
    ends = [end for end in (caller.now + OFFER_FOR, caller.until, *ends) if end]
    expires = caller.expires_at or events.stamp(min(ends))
    identity = [str(caller.scope.call), caller.scope.subject, caller.patient, caller.task, tool, target, expires]
    digest = hmac.digest(os.environ["SERVICE_TOKEN"].encode(),
                         b"proposal:" + json.dumps(identity, sort_keys=True).encode(), "sha256").hex()
    return {"tool": tool, "digest": digest, "facts": facts, "expires_at": expires}


HOSPITAL = {"system": "hospital"}


# ------------------------------------------------------------------ tools

def find_slots(caller, department, doctor, day, period, after):
    rows = _department(caller.db, department)
    if doctor != "any":
        rows = [row for row in rows if row[0] == doctor]
        if not rows:
            raise Refuse("unknown_doctor")
    _live(caller.db)
    wanted = None if day == "any" else date.fromisoformat(day)
    earliest = time.min if after == "any" else time.fromisoformat(after)
    free = sorted((starts, row[0], row) for row in rows
                  for starts in waitlist.choices(caller.db, row[0], wanted, period, limit=500) if starts.time() >= earliest)
    return {"slots": [_visit(row[0], row[1], row[2], starts) for starts, _, row in free[:OFFERED]], "held": False}, HOSPITAL


def propose_booking(caller, doctor, starts):
    # One booking per call, a cancelled one included (bookings.call_id is unique).
    if caller.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (caller.scope.call,)).fetchone():
        raise Refuse("already_booked")
    row, when, slot = _slot(caller, doctor, starts)
    facts = {**_visit(row[0], row[1], row[2], when), "held": False}
    return _proposal(caller, "book", facts, (doctor, starts, slot), when.replace(tzinfo=INDIA)), HOSPITAL


def propose_move(caller, doctor, starts):
    appointment, current = _appointment(caller, "reschedule")
    row, when, slot = _slot(caller, doctor, starts)
    if row[1] != current["department"]:
        raise Refuse("different_department")
    facts = {**_visit(row[0], row[1], row[2], when), "current": current, "held": False}
    return _proposal(caller, "move", facts, (appointment["id"], appointment["slot_id"], doctor, starts, slot),
                     caller.code_until, when.replace(tzinfo=INDIA)), HOSPITAL


def propose_cancel(caller):
    appointment, current = _appointment(caller, "cancel")
    return _proposal(caller, "cancel", {"current": current}, (appointment["id"], appointment["slot_id"]),
                     caller.code_until, hospital_desk.starts(appointment).replace(tzinfo=INDIA)), HOSPITAL


def my_details(caller):
    return {"verified": True, "upcoming": len(_own(caller, hospital_desk.upcoming(caller.patient)))}, HOSPITAL


def list_departments(caller):
    found = {row[3]: row[1] for row in _catalogue(caller.db)}
    return {"departments": [{"department": code, "name": name} for code, name in found.items()]}, HOSPITAL


def list_doctors(caller, department):
    rows = _department(caller.db, department)
    return {"department": rows[0][1], "doctors": [{"doctor": row[0], "name": row[2]} for row in rows]}, HOSPITAL


def on_duty(caller):
    raise Refuse("not_supported")  # there is no duty roster. Open appointment times do not say who is in the building


def delivery_status(caller):
    """Reminders and follow-ups only: the hospital sends confirmations itself and does not report on them here."""
    rows = caller.db.execute("""SELECT kind, CASE status WHEN 'sent' THEN delivery ELSE status END FROM outreach
        WHERE patient=%s AND status IN ('waiting','sent','failed') ORDER BY id DESC LIMIT 3""", (caller.patient,)).fetchall()
    return {"messages": [{"kind": kind, "status": status} for kind, status in rows]}, {"system": "messages"}


def hospital_info(caller, topic):
    """The approved passage, if exactly one is in force. dialogue_tools.read does the same and records it when spoken."""
    rows = caller.db.execute(f"""SELECT passage,doc_id,version,heading FROM knowledge_sections s
        WHERE fact_key=%s AND {knowledge.ELIGIBLE} ORDER BY doc_id,heading""",
                             (topic, "hi" if caller.language == "hi-IN" else "en")).fetchall()
    if len({row[0] for row in rows}) != 1:
        raise Refuse("no_answer")
    passage, document, version, heading = rows[0]
    return {"topic": topic, "passage": passage}, {"system": "guide", "doc_id": document, "version": version, "heading": heading}


def report_status(caller, kind):
    """Status words only: no amount and no test name. Needs the texted code, as legacy does."""
    if caller.purpose != kind or not caller.code_until:
        raise Refuse("code_required")
    visits = hospital_link.request("GET", f"/patients/{caller.patient}/visits")
    _own(caller, [visit["appointment"] for visit in visits])
    if not visits:
        raise Refuse("no_visit")
    bill, lab = visits[0]["bill"], visits[0]["lab"]
    found = [item["status"] for item in (lab if kind == "report" else [bill] if bill else [])]
    if not (REPORT if kind == "report" else BILL).issuperset(found):
        raise Refuse("unavailable")
    return {"kind": kind, "visit_day": hospital_desk.starts(visits[0]["appointment"]).date().isoformat(),
            "statuses": found}, HOSPITAL


def request_staff(caller, reason):
    return _proposal(caller, "request_staff", {"reason": reason}, (reason,)), {"system": "reception"}


def request_urgent_help(caller):
    return _proposal(caller, "request_urgent_help", {"reason": "urgency_or_distress"}, ()), {"system": "reception"}


SLOT = {"doctor": _doctor, "starts": STARTS}
REGISTRY = {
    "find_slots": Tool("scheduling", "public", {
        "department": _name, "doctor": _doctor, "day": _or_any(DAY),
        "period": _one_of("morning", "afternoon", "any"), "after": _or_any(CLOCK)}, find_slots),
    "propose_booking": Tool("scheduling", "proposal", SLOT, propose_booking, patient=True),
    "propose_move": Tool("scheduling", "proposal", SLOT, propose_move, patient=True),
    "propose_cancel": Tool("scheduling", "proposal", {}, propose_cancel, patient=True),
    "my_details": Tool("records", "verified", {}, my_details, patient=True),
    "list_departments": Tool("departments", "public", {}, list_departments),
    "list_doctors": Tool("departments", "public", {"department": _name}, list_doctors),
    "on_duty": Tool("departments", "public", {}, on_duty),
    "delivery_status": Tool("notifications", "verified", {}, delivery_status, patient=True),
    "hospital_info": Tool("knowledge", "public", {"topic": _one_of(*dialogue_tools.PUBLIC)}, hospital_info),
    "request_urgent_help": Tool("emergency", "proposal", {}, request_urgent_help),
    "report_status": Tool("billing", "verified", {"kind": _one_of("bill", "report")}, report_status, patient=True),
    "request_staff": Tool("handoff", "proposal", {"reason": _one_of(*REASONS)}, request_staff),
}
# The `tool` of a proposal -> the registry name that makes it. book, move and cancel are the contract's consent tools.
MADE_BY = {"book": "propose_booking", "move": "propose_move", "cancel": "propose_cancel",
           "request_staff": "request_staff", "request_urgent_help": "request_urgent_help"}


# ------------------------------------------------------------------ the gateway

def _tool(name):
    return REGISTRY.get(name) if type(name) is str else None


def _count(scope, tool):
    if tool and tool.category in ("emergency", "handoff"):
        return  # asking for a person reads nothing at the hospital, and no limit may stand in its way
    if tool and tool.access == "proposal":
        scope.proposals += 1
        if scope.proposals > PROPOSALS:
            raise Refuse("proposal_limit")
    else:
        scope.reads += 1
        if scope.reads > READS:
            raise Refuse("read_limit")


def _admit(scope, tool, arguments):
    """What can be refused without the database."""
    if tool is None:
        raise Refuse("unknown_tool")
    if (type(arguments) is not dict or set(arguments) != set(tool.arguments)
            or not all(check(arguments[key]) for key, check in tool.arguments.items())):
        raise Refuse("invalid_arguments")
    if scope.final is not True:
        raise Refuse("not_final")
    if type(scope.text) is not str or not any(letter.isalnum() for letter in scope.text):
        raise Refuse("no_speech")


def _run(db, scope, tool, arguments, expires_at=None):
    origin = hospital_link.source.set("call")
    try:
        with db.transaction(force_rollback=True):
            memory = memory_manager.load(db, scope.call)  # takes locks, which read-only would refuse
            if scope.subject != memory["active"]:
                raise Refuse("stale_subject")
            if scope.memory_revision != memory["revision"]:
                raise Refuse("stale_memory")
            db.execute("SET TRANSACTION READ ONLY")
            caller = replace(_caller(db, scope, tool), task=_task(memory), expires_at=expires_at)
            facts, source = tool.function(caller, **arguments)
            # Asking the hospital takes time. The verification must still hold when the answer is used.
            after = _caller(db, scope, tool)
            if after.patient != caller.patient or (caller.code_until and not after.code_until):
                raise Refuse("verification_expired")
            return facts, {**source, "checked_at": events.stamp(after.now)}
    except Refuse:
        raise
    except hospital_link.Disabled:
        raise Refuse("switched_off") from None
    except (hospital_link.Unreachable, hospital_link.Refused):
        raise Refuse("unavailable") from None
    except Exception as exc:  # the type only: a message can quote a row
        logging.warning("Tool failed (%s)", type(exc).__name__)
        raise Refuse("failed") from None
    finally:
        hospital_link.source.reset(origin)


def call(db, scope, name, arguments):
    """Run one tool. For a proposal, `facts` is {tool, digest, facts, expires_at}."""
    try:
        tool = _tool(name)
        _count(scope, tool)
        _admit(scope, tool, arguments)
        facts, source = _run(db, scope, tool, arguments)
    except Refuse as refused:
        return {"ok": False, "facts": {}, "source": {}, "error": refused.code}
    return {"ok": True, "facts": facts, "source": source, "error": None}


def revalidate(db, scope, proposal):
    """Does exactly this proposal still hold, for what the caller wants now? Read-only and not counted.

    Call it in the transaction of the write, which must hold the call's row lock, with the scope of the confirming turn:
    `waitlist.book` checks the slot but not who is verified. It does not know whether the caller heard the offer or
    agreed to it. That is the reducer's part."""
    try:
        if (type(proposal) is not dict or set(proposal) != {"tool", "digest", "facts", "expires_at"}
                or type(proposal["tool"]) is not str or proposal["tool"] not in MADE_BY or type(proposal["facts"]) is not dict
                or not events.CHECKS["digest"](proposal["digest"]) or not events.CHECKS["time"](proposal["expires_at"])):
            raise Refuse("invalid_proposal")
        tool = REGISTRY[MADE_BY[proposal["tool"]]]
        arguments = {key: proposal["facts"].get(key) for key in tool.arguments}
        _admit(scope, tool, arguments)
        current, source = _run(db, scope, tool, arguments, proposal["expires_at"])
        if not hmac.compare_digest(current["digest"], proposal["digest"]) or current["facts"] != proposal["facts"]:
            raise Refuse("proposal_changed")
        if proposal["expires_at"] <= source["checked_at"]:
            raise Refuse("proposal_expired")
    except Refuse as refused:
        return {"ok": False, "error": refused.code}
    return {"ok": True, "error": None}
