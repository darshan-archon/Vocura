"""Which engine a call uses, and shadow mode: the new reducer watches legacy calls and records what it would have done.

Legacy keeps deciding and speaking. After a legacy turn has committed, `observe` reads its facts, turns them into
contract events, keeps the conversation memory and compares the outcome. It writes only its own tables, and no failure
here can reach the caller. `python -m reception.orchestrator` prints the comparison so far.
"""
import functools
import hashlib
import json
import logging
import os
import re
import threading
import time
from datetime import timedelta
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from reception import control_stream, events, memory_manager, recovery, reducer, state


def engine():
    chosen = os.environ.get("V2S_ENGINE", "legacy")
    if chosen == "event":
        raise SystemExit("V2S_ENGINE=event is not available until milestone M6. Use legacy or shadow.")
    if chosen not in ("legacy", "shadow"):
        raise SystemExit("V2S_ENGINE must be legacy or shadow.")
    return chosen


ENGINE = engine()  # read once: a call never changes engine
_slots = threading.BoundedSemaphore(4)  # shadow work may not use up the database connections of real turns
LIMIT = 0.4  # seconds one observation may take once connected (connecting: at most 2 more). After that it is dropped

MAX_WORDS_READ = 1000  # characters of one turn that memory reads


def config_revision():
    """A short hash of the V2S_* settings, so that results from different settings can be told apart."""
    settings = sorted((key, value) for key, value in os.environ.items() if key.startswith("V2S_"))
    return hashlib.sha256(json.dumps(settings).encode()).hexdigest()[:12]


def pin(db, call):
    """At admission, in its transaction. A call without a row is a legacy call."""
    if ENGINE != "shadow":
        return
    try:
        first = state.initial(str(call), ENGINE)
        with db.transaction():
            # Admission holds a lock that every new call needs, so never wait long here. The savepoint restores nothing
            # on success, hence the explicit reset.
            before = db.execute("SELECT current_setting('lock_timeout')").fetchone()[0]
            db.execute("SELECT set_config('lock_timeout','200ms',true)")
            db.execute("""INSERT INTO call_runtime(call_id,engine,config_revision,revision,owner_epoch,lifecycle,state)
                VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
                       (call, ENGINE, config_revision(), first["revision"], first["epoch"], first["lifecycle"],
                        state.dumps(first)))
            db.execute("SELECT set_config('lock_timeout',%s,true)", (before,))
    except Exception as exc:
        logging.warning("Shadow pin not recorded (%s)", type(exc).__name__)


def _bounded(deadline):
    """A cursor class that gives each statement only the time left until the deadline, and refuses to start after it."""
    class Cursor(psycopg.Cursor):
        def execute(self, *args, **kwargs):
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            super().execute(f"SET LOCAL statement_timeout = {max(1, round(left * 1000))}")
            return super().execute(*args, **kwargs)
    return Cursor


def _shadow(work):
    """Run `work` on its own connection when shadow mode is on. It cannot fail the caller, and takes LIMIT at most
    once connected. An observation that would take longer is dropped and logged, which can show up as a difference."""
    @functools.wraps(work)
    def run(*args, **kwargs):
        if ENGINE != "shadow":
            return
        if not _slots.acquire(blocking=False):
            logging.warning("Shadow %s not recorded (busy)", work.__name__)
            return
        try:
            with psycopg.connect(connect_timeout=2) as db:
                db.cursor_factory = _bounded(time.monotonic() + LIMIT)
                work(db, *args, **kwargs)
        except Exception as exc:  # the type only: a database message can quote a row
            logging.warning("Shadow %s not recorded (%s)", work.__name__, type(exc).__name__)
        finally:
            _slots.release()
    return run


# ------------------------------------------------------------------ what legacy committed

# An audit event belongs to the turn it falls in: a call's turns hold its row lock, so they never overlap.
FACTS = """SELECT clock_timestamp() AS now, t.at, t.input_digest AS digest, t.reply, c.language,
    h.call_id IS NOT NULL AS staff, h.reason, h.triage_at,
    c.offered IS NOT NULL AS booking_offer, c.offer_expires_at,
    s.stage, s.new_slot IS NOT NULL AS new_slot, s.code_until,
    r.target_ref IS NOT NULL AND r.new_slot IS NOT NULL AS move_offer, r.offer_valid_until,
    r.pending_cancel IS NOT NULL AS cancel_offer, a.expires_at AS access_until,
    b.kind AS attempt, b.status AS attempt_status, x.api->'hospital' AS requests,
    (SELECT jsonb_agg(jsonb_build_array(e.kind, e.data->>'operation')) FROM call_events e
        WHERE e.call_id=c.id AND e.kind IN ('hospital.rescheduled','hospital.cancelled','hospital.change_unconfirmed')
        AND e.at>=t.at AND e.at<coalesce((SELECT min(n.at) FROM turns n WHERE n.call_id=c.id AND n.at>t.at),'infinity')
    ) AS changes,
    EXISTS (SELECT 1 FROM bookings k JOIN demo_patients p ON p.origin_call=k.call_id
        WHERE p.patient_no=r.patient_no AND k.cancelled_at<=t.at AND k.cancelled_at>coalesce(
            (SELECT max(n.at) FROM turns n WHERE n.call_id=c.id AND n.at<t.at),'-infinity')) AS local_cancel
    FROM calls c
    LEFT JOIN turns t ON t.call_id=c.id AND t.turn_id=%(turn)s
    LEFT JOIN handoffs h ON h.call_id=c.id AND h.resolved_at IS NULL
    LEFT JOIN hospital_sessions s ON s.call_id=c.id
    LEFT JOIN return_sessions r ON r.call_id=c.id
    LEFT JOIN caller_access a ON a.id=r.access_id
    LEFT JOIN booking_attempts b ON b.call_id=c.id AND coalesce(b.turn_id,b.op_id)=%(turn)s
    LEFT JOIN turn_traces x ON x.call_id=c.id AND x.turn_id=%(turn)s
    WHERE c.id=%(call)s"""

ATTEMPTS = {"book": "book", "reschedule": "move", "waitlist": "waitlist"}
OUTCOMES = {"succeeded": "confirmed", "failed": "rejected"}
CHANGES = {"hospital.rescheduled": "move", "hospital.cancelled": "cancel"}
# Legacy keeps no record that an offer was read out again, so its own fixed wording is the only sign. Never stored.
READ_OUT = re.compile(r"yes confirm to (?:book|cancel|reschedule)|by saying yes confirm|yes to move it|Shall I cancel ")


def slug(reason):
    return re.sub(r"[^a-z]+", "_", (reason or "").lower()).strip("_")[:40].rstrip("_") or "unspecified"


def _operation(facts, unknown, offer):
    """(tool, outcome) of the booking, move or cancellation this turn attempted, or None."""
    if facts["attempt"]:
        return ATTEMPTS[facts["attempt"]], OUTCOMES.get(facts["attempt_status"], "unknown")
    if unknown:
        return ATTEMPTS[unknown], "unknown"
    changes = facts["changes"] or []
    for kind, _ in changes:
        if kind in CHANGES:
            return CHANGES[kind], "confirmed"
    sent = {span["op"]: span["outcome"] for span in facts["requests"] or []}
    for path, tool in (("reschedule", "move"), ("cancel", "cancel")):
        outcome = sent.get("POST /appointments/{id}/" + path)
        if outcome in ("Refused", "Disabled"):
            return tool, "rejected"
        # Legacy also says "unconfirmed" when only the read before the change failed. Then nothing was attempted.
        if ["hospital.change_unconfirmed", tool] in changes and (outcome or facts["requests"] is None):
            return tool, "unknown"
    if facts["local_cancel"] and offer and offer["offer_id"] == "offer:cancel":
        return "cancel", "confirmed"
    return None


def _offer(facts):
    """(tool, expiry) of the offer legacy would act on if the caller agreed now, or None."""
    if facts["stage"] == "move" and facts["new_slot"] and facts["code_until"]:
        return "move", facts["code_until"]
    if facts["stage"] == "cancel" and facts["code_until"]:
        return "cancel", facts["code_until"]
    if facts["move_offer"] and facts["offer_valid_until"]:
        return "move", facts["offer_valid_until"]
    if facts["cancel_offer"] and facts["access_until"]:
        return "cancel", facts["access_until"]
    if facts["booking_offer"] and facts["offer_expires_at"]:
        return "book", facts["offer_expires_at"]
    return None


# ------------------------------------------------------------------ events

def event_id(call, name, turn_id=None):
    return uuid5(UUID(str(call)), f"{turn_id}:{name}")


class _Batch:
    """Events for one call, each made against the state that the ones before it leave."""

    def __init__(self, call, turn_id, current, now):
        self.call, self.turn_id, self.state, self.now, self.events = call, turn_id, current, now, []

    def add(self, kind, name=None, source="api", at=None, **payload):
        event = events.make(kind, self.call, source, turn_id=self.turn_id, owner_epoch=self.state["epoch"],
                            generation=self.state["generation"], at=events.stamp(at or self.now),
                            event_id=event_id(self.call, name or kind, self.turn_id), **payload)
        self.state, _ = reducer.reduce(self.state, event)
        self.events.append(event)


def _staff(batch, facts):
    staff = batch.state["staff"]
    idle = staff["phase"] in ("none", "resolved")
    if facts["triage_at"] and (idle or not staff["urgent"]):
        batch.add("safety.urgent", reason=slug(facts["reason"]))
    elif facts["staff"] and idle:
        batch.add("staff.requested", reason=slug(facts["reason"]))
    elif not facts["staff"] and not idle:
        batch.add("staff.resolved")


def _digest(*parts):
    return hashlib.sha256(":".join(parts).encode()).hexdigest()


def _settle(batch, outcome):
    batch.add("operation.reconciled", "operation." + outcome, operation_id=str(batch.turn_id), outcome=outcome)


def _propose(batch, operation, digest, at):
    tool, outcome = operation
    key, offer = str(batch.turn_id), batch.state["offer"]
    agreed = offer if offer and offer["offer_id"] == "offer:" + tool else {}
    batch.add("tool.proposed", at=at, operation_id=key, tool=tool, write=True,
              digest=agreed.get("digest") or _digest(key, tool, digest),
              offer_id=agreed.get("offer_id"), offer_revision=agreed.get("offer_revision"))
    _settle(batch, outcome)


def _offers(batch, facts, operation, response):
    held, legacy = batch.state["offer"], _offer(facts)
    if legacy:
        tool, expires = "offer:" + legacy[0], events.stamp(legacy[1])
        same = held and (held["offer_id"], held["expires_at"]) == (tool, expires)
        if facts["reply"] and (not same or READ_OUT.search(facts["reply"])):
            # The turn's place in the call: it rises whenever the offer is changed or read out again.
            # Legacy stores what it offers in several places, so the digest names the offering turn, not the slot.
            batch.add("offer.made", offer_id=tool, offer_revision=batch.state["turns"][str(batch.turn_id)]["order"],
                      tool=legacy[0], digest=_digest(str(batch.turn_id), legacy[0]), response_id=response, expires_at=expires)
    elif held and not (operation and operation[1] == "confirmed"):
        reason = ("operation_rejected" if operation else "staff_requested" if facts["staff"]
                  else "expired" if held["expires_at"] <= events.stamp(facts["now"]) else "withdrawn")
        batch.add("offer.cleared", offer_id=held["offer_id"], offer_revision=held["offer_revision"], reason=reason)


def _record(db, call, turn_id, typed=False, interrupted=False, unknown=None, digest=None, took=0,
            text=None):
    before = recovery.load(db, call)
    if before is None:
        return
    with db.cursor(row_factory=dict_row) as cursor:
        facts = cursor.execute(FACTS, {"call": call, "turn": turn_id}).fetchone()
    if facts is None:
        return
    at, digest = facts["at"] or facts["now"] - timedelta(seconds=took), facts["digest"] or digest
    operation = _operation(facts, unknown, before["offer"])
    batch = _Batch(call, turn_id, before, facts["now"])
    owner = control_stream.epoch(db, call)
    if owner > before["epoch"]:
        batch.add("owner.changed", epoch=owner)
    if str(event_id(call, "turn.submitted", turn_id)) in before["seen"]:
        if operation:  # delivered again: only an outcome that was unknown can be news
            _settle(batch, operation[1])
    elif digest is None:
        return  # nothing has been committed or observed for this turn
    else:
        batch.add("turn.submitted", source="typed" if typed else "voice", at=at, digest=digest, interrupted=interrupted)
        # Legacy stops writing once it has asked for staff, so a write comes first unless the alert is the older one.
        alerted_before = facts["triage_at"] and facts["triage_at"] < at
        if operation and not alerted_before:
            _propose(batch, operation, digest, at)
        _staff(batch, facts)
        if operation and alerted_before:
            _propose(batch, operation, digest, at)
        response = f"r:{turn_id}"
        if facts["reply"] or unknown:
            batch.add("response.approved", response_id=response, protected=bool(facts["triage_at"] or operation))
        if not unknown and batch.state["lifecycle"] == "active":
            _offers(batch, facts, operation, response)
    recovery.apply(db, call, batch.events)
    if batch.state["revision"] != before["revision"]:
        _compare(db, call, turn_id, facts, operation, batch.state)
        db.commit()  # memory comes after: if it fails or runs out of time, the events and checks are already safe
        _remember(db, call, turn_id, text, facts, operation, before["offer"], batch.state)


# ------------------------------------------------------------------ memory

def _remember(db, call, turn_id, text, facts, operation, held, current):
    """Keep the conversation memory, in its own transaction."""
    try:
        with db.transaction():
            memory = memory_manager.load(db, call)
            effects, order = [], current["turns"][str(turn_id)]["order"]
            late = order < memory["turn"]  # a newer turn got here first, so this one's words and offer are old
            # The write was for the task that held the offer, whoever this turn's words are about.
            task = _task_of(memory, str(turn_id), held, operation[0]) if operation else None
            if text is not None and not late:
                memory, effects = memory_manager.merge(memory, order, _proposals(db, text, facts, memory))
            if operation:
                task = task or (None if late else _pending(memory, operation[0]))
                if task:
                    outcome = "completed" if operation[1] == "confirmed" else operation[1]
                    memory, _ = memory_manager.record(memory, {
                        "kind": "outcome", "task": task["id"], "operation_id": str(turn_id), "outcome": outcome})
            if not late:
                memory = _remember_offer(memory, held, current["offer"])
            memory_manager.save(db, call, memory)
            _check_correction(db, call, turn_id, effects, current["offer"])
    except Exception as exc:  # the type only: a message can quote what the caller said
        logging.warning("Shadow memory not recorded (%s)", type(exc).__name__)


def _proposals(db, text, facts, memory):
    if len(text) > MAX_WORDS_READ:
        return [{"kind": "unsettle"}]  # reading it could take longer than the caller's reply may wait
    from reception import extract  # it reads through legacy modules, which import this one
    today = (facts["at"] or facts["now"]).astimezone(ZoneInfo("Asia/Kolkata")).date()
    return extract.proposals(db, text, facts["language"], today, memory)


def _task_of(memory, operation_id, held, tool):
    """The task whose lost answer this settles, or the one that held the offer the write used."""
    tasks = [task for subject in memory["subjects"].values() for task in subject["tasks"]]
    return (next((t for t in tasks if t["outcome"] and t["outcome"]["operation_id"] == operation_id), None)
            or next((t for t in tasks if held and t["goal"] == _goal(tool) and t["offer"] and t["offer"]["id"] == held["offer_id"]), None))


def _goal(tool):
    return "book" if tool == "waitlist" else tool


def _pending(memory, tool):
    task = memory_manager.active_task(memory)[1]
    return task if task and task["goal"] == _goal(tool) else None


def _remember_offer(memory, held, offer):
    if held and held != offer:
        memory, _ = memory_manager.record(memory, {"kind": "offer_cleared", "offer_id": held["offer_id"],
                                                   "offer_revision": held["offer_revision"]})
    task = memory_manager.active_task(memory)[1]
    if offer and offer != held and task and task["goal"] == offer["tool"]:
        memory, _ = memory_manager.record(memory, {
            "kind": "offer_made", "offer_id": offer["offer_id"], "offer_revision": offer["offer_revision"],
            "memory_revision": memory["revision"], "preferences": memory_manager.wanted(task)})
    return memory


# ------------------------------------------------------------------ comparison

def _compare(db, call, turn_id, facts, operation, current):
    checks = []

    def check(name, legacy, v2s, same):
        checks.append({"check": name, "legacy": legacy, "v2s": v2s, "same": same})
    if operation:
        refused = db.execute("""SELECT f->>'reason' FROM reception_events e, jsonb_array_elements(e.effects) f
            WHERE e.call_id=%s AND e.event_id=%s AND f->>'kind'='event.rejected'""",
                             (call, event_id(call, "tool.proposed", turn_id))).fetchone()
        check("operation", operation[1], refused[0] if refused else "accepted", not refused)
    staff, offer = current["staff"], _offer(facts)
    legacy = "urgent" if facts["triage_at"] else "open" if facts["staff"] else "none"
    v2s = "none" if staff["phase"] in ("none", "resolved") else "urgent" if staff["urgent"] else "open"
    check("staff", legacy, v2s, legacy == v2s)
    legacy = offer[0] if offer else "none"
    v2s = current["offer"]["offer_id"].removeprefix("offer:") if current["offer"] else "none"
    check("offer", legacy, v2s, legacy == v2s)
    db.execute("""INSERT INTO shadow_checks(call_id,turn_id,checks) VALUES (%s,%s,%s)
        ON CONFLICT (call_id,turn_id) DO UPDATE SET checks=EXCLUDED.checks""", (call, turn_id, Jsonb(checks)))


def _check_correction(db, call, turn_id, effects, offer):
    """The caller corrected something the offer depended on. Legacy must not still be holding that same offer."""
    for effect in effects:
        if effect["kind"] == "offer.invalidate" and effect["reason"] == "preference_changed":
            kept = bool(offer) and (offer["offer_id"], offer["offer_revision"]) == (
                effect["offer_id"], effect["offer_revision"])
            db.execute("UPDATE shadow_checks SET checks=checks||%s WHERE call_id=%s AND turn_id=%s", (Jsonb([
                {"check": "correction", "legacy": "kept" if kept else "dropped", "v2s": "dropped", "same": not kept}]),
                call, turn_id))


def report(db):
    """How often the two engines agreed, every way in which they did not, and how many turns shadow missed.

    A missed turn, or a missed playback receipt, can make a later turn differ without a real disagreement."""
    rows = db.execute("""SELECT c->>'check', c->>'legacy', c->>'v2s', (c->>'same')::boolean, count(*)
        FROM shadow_checks, jsonb_array_elements(checks) c GROUP BY 1,2,3,4 ORDER BY 1,2,3""").fetchall()
    totals, differences = {}, []
    for name, legacy, v2s, same, count in rows:
        total = totals.setdefault(name, {"same": 0, "different": 0})
        total["same" if same else "different"] += count
        if not same:
            differences.append({"check": name, "legacy": legacy, "v2s": v2s, "count": count})
    missed = db.execute("""SELECT count(*) FROM turns t JOIN call_runtime r USING (call_id)
        LEFT JOIN shadow_checks s USING (call_id,turn_id) WHERE s.turn_id IS NULL""").fetchone()[0]
    return {"turns": db.execute("SELECT count(*) FROM shadow_checks").fetchone()[0], "missed": missed,
            "checks": totals, "differences": differences}


# ------------------------------------------------------------------ hooks for the legacy code

@_shadow
def observe(db, turn, *, unknown=None, digest=None, took=0):
    """After a legacy turn. `unknown` is the kind of write whose outcome was lost, with the digest and age in seconds
    of the turn, because that turn left no row of its own."""
    _record(db, turn.call_id, turn.turn_id, turn.typed, turn.interrupted, unknown, digest, took, turn.text)


@_shadow
def settled(db, call, turn_id):
    """A lost booking was found in the hospital system after its turn."""
    _record(db, call, turn_id)


def _single(db, call, turn_id, kind, name, source, **payload):
    current = recovery.load(db, call)
    if current is not None:
        batch = _Batch(call, turn_id, current, db.execute("SELECT clock_timestamp()").fetchone()[0])
        batch.add(kind, name, source, **payload)
        recovery.apply(db, call, batch.events)


@_shadow
def playback(db, call, turn_id, spoken, interrupted):
    kind = "interrupted" if interrupted else "completed" if spoken else "unknown"
    _single(db, call, turn_id, "playback." + kind, "playback", "voice", response_id=f"r:{turn_id}")


@_shadow
def closed(db, call, reason):
    _single(db, call, None, "call.closed", None, "api", reason=reason)


if __name__ == "__main__":
    with psycopg.connect() as connection:
        print(json.dumps(report(connection), indent=2))
