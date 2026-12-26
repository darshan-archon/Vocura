"""Where the reducer meets a call: what a turn tells it, and the gate before a hospital write.

Three questions are asked, in three places, and none answers for another:
    may this caller act for this patient?       permission.py, before a time is offered and again as the visit is written
    did they agree to exactly this?             here: the offer was read out, heard to the end, not out of date, not replaced,
                                                and this turn, a later one, says yes to it
    is the time free, does the visit exist?     the hospital's own system

VOCURA_CONTROL, kept for the whole of a call once it has begun:
    on      a write the reducer does not clear is not made, and the offer is read out again
    shadow  the reducer watches; where it would have refused is noted in control_checks, and nothing changes
    off     not used

What belongs to whom: `handoffs` stays the record of the staff side, and `calls`/`hospital_sessions` of the time on offer.
The reducer follows both, only in transactions that hold the call's row, and decides about consent, open writes and which
voice worker speaks for the call."""
import contextvars
import hmac
import json
import logging
import os
import re
import sys
from datetime import datetime

import psycopg

import hospital_link
from control import events, state as states
from control.store import Ledger, rebuild, stored

MODES = ("off", "shadow", "on")
# Set for one turn: whether hospital writes need clearing, and which were cleared (require).
enforcing = contextvars.ContextVar("control_enforcing", default=False)
cleared = contextvars.ContextVar("control_cleared", default=frozenset())
CANCELS = re.compile(r"\bcancel your (?:appointment|visit)\b", re.I)
MOST_REFUSALS = 2       # in a row; the next one goes to a person


class NotCleared(RuntimeError):
    """A hospital write was reached on a call without passing the gate. A mistake in the program: nothing is written."""


def wanted_mode():
    mode = os.environ.get("VOCURA_CONTROL", "on").strip().lower()
    return mode if mode in MODES else "on"


def _open(db, call):
    """The call's ledger, or None when control is off for it."""
    row = db.execute("SELECT mode FROM call_control WHERE call_id=%s", (call,)).fetchone()
    if not row:
        mode = wanted_mode()
        db.execute("INSERT INTO call_control(call_id,mode,state) VALUES (%s,%s,%s::jsonb) ON CONFLICT DO NOTHING",
                   (call, mode, states.dumps(states.initial(str(call), "control"))))
        row = (mode,)
    return None if row[0] == "off" else Ledger(db, call, row[0])


def _safely(db, call, point, work, otherwise=None, turn_id=None):
    """Run `work` in a savepoint. A fault in control never breaks a call and is never hidden: it is noted, and whatever it
    left undone makes the gate refuse, not agree."""
    try:
        with db.transaction():
            return work()
    except Exception as exc:
        if db.broken or db.closed:
            raise
        logging.error("Call control failed at %s (%s)", point, type(exc).__name__)
        _note(db, call, turn_id, point, "fault_" + type(exc).__name__.lower()[:60], False)
        return otherwise


def _note(db, call, turn_id, point, reason, enforced):
    db.execute("INSERT INTO control_checks(call_id,turn_id,point,reason,enforced) VALUES (%s,%s,%s,%s,%s)", (call, turn_id, point, reason, enforced))


def digest(call, tool, patient, *terms):
    """What exactly is agreed to, as a keyed digest: the call, the patient, and every term of the write."""
    said = json.dumps([str(call), tool, str(patient), *map(str, terms)])
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(), b"vocura-control-1\0" + said.encode(), "sha256").hex()


# What is on offer

def offers(db, call):
    """What a yes on this call could agree to, from the records the write itself would use:
    [(tool, digest, whether a reply reads it out, when it lapses)]."""
    from returning import spoken
    row = db.execute("""SELECT c.his_patient, c.clinic, c.offered, c.offer_expires_at, c.wants_day, c.heard_offer,
            s.stage, s.patient, s.target, s.new_slot, s.code_until, (SELECT t.starts FROM slots t WHERE t.his_id=s.new_slot),
            r.target_ref, r.old_slot, r.new_slot, r.offer_valid_until, r.pending_cancel
        FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id LEFT JOIN return_sessions r ON r.call_id=c.id
        WHERE c.id=%s""", (call,)).fetchone()
    if not row:
        return []
    (patient, clinic, offered, until, wants_day, waiting, stage, whose, target, slot, code_until, at,
     reference, old, new, valid, dropping) = row
    reads = lambda when: lambda reply: spoken(when) in reply
    found = []
    if stage == "cancel" and target:
        found.append(("cancel", digest(call, "cancel", whose, target), CANCELS.search, code_until))
    if stage == "move" and target and slot and at:
        found.append(("move", digest(call, "move", whose, target, slot), reads(at), code_until))
    if dropping:
        found.append(("cancel", digest(call, "cancel", "local", dropping, old), CANCELS.search, None))
    if reference and new:
        found.append(("move", digest(call, "move", "local", reference, old, new), reads(new), valid))
    if waiting:
        held = db.execute("SELECT starts, expires FROM appointment_waitlist WHERE id=%s", (waiting,)).fetchone()
        if held and held[0]:
            found.append(("book", digest(call, "book", "waiting", waiting, held[0]), reads(held[0]), held[1]))
    if offered:
        found.append(("book", digest(call, "book", patient, clinic, offered, wants_day), reads(offered), until))
    return found


# What a turn tells the reducer

def stale(db, call, epoch):
    """Called under the call lock. Epoch zero identifies the legacy, unclaimed protocol."""
    row = db.execute("SELECT owner_epoch,mode FROM call_control WHERE call_id=%s", (call,)).fetchone()
    if row and row[1] != "on":
        return False
    return (epoch or 0) != (row[0] if row else 0)


def note_stale(db, turn):
    _note(db, turn.call_id, turn.turn_id, "turn", "stale_owner", True)


def begin(db, turn, fingerprint):
    """The start of a new turn: what was heard, who has the call now, and the turn itself. Returns the turn, for danger only when it comes from a voice worker that was replaced."""
    if hospital_link.rehearsing.get():
        return turn
    cleared.set(frozenset())
    def work():
        ledger = _open(db, turn.call_id)
        enforcing.set(ledger is not None and ledger.mode == "on")
        if ledger is None:
            return turn
        known = ledger.state["epoch"]
        if not turn.typed and (turn.owner_epoch or 0) != known:
            _note(db, turn.call_id, turn.turn_id, "turn", "stale_owner", ledger.mode == "on")
            if ledger.mode == "on":         # the new worker hears the same caller; words about danger still count from anybody
                return turn.model_copy(update={"late": True})
        _heard(ledger, turn)
        _staff(ledger)
        ledger.do("turn.submitted", "typed" if turn.typed else "voice", turn_id=turn.turn_id, digest=fingerprint, interrupted=turn.interrupted)
        ledger.save()
        return turn
    enforcing.set(wanted_mode() == "on")    # until the record says otherwise: a fault here must not open the gate
    return _safely(db, turn.call_id, "begin", work, turn, turn.turn_id)


def _heard(ledger, turn):
    """Telemetry alone is not consent. Require a receipt carried by the next
    authenticated voice turn, from the worker that produced the response."""
    if turn.typed or turn.late or not turn.heard:
        return
    receipt = turn.heard
    response_id = f"r:{receipt.turn_id}"
    response = ledger.state["responses"].get(response_id)
    if not response or ledger.state["turns"].get(str(receipt.turn_id), {}).get("source") != "voice":
        return
    row = ledger.db.execute("""SELECT dialogue->>'playback', coalesce((dialogue->>'media_epoch')::bigint,0)
        FROM turns WHERE call_id=%s AND turn_id=%s""", (ledger.call, receipt.turn_id)).fetchone()
    if not row or row[1] != ledger.state["epoch"]:
        return
    phase = receipt.phase
    if row[0] in ("interrupted", "substituted", "suppressed"):
        phase = row[0]
    if phase == "completed" and (turn.interrupted or receipt.after_playout is False
                                 or (ledger.state["epoch"] and receipt.after_playout is not True)):
        phase = "unknown"
    if phase in ("suppressed", "substituted", "interrupted"):
        ledger.db.execute("""UPDATE turns SET dialogue=jsonb_set(dialogue,'{playback}',to_jsonb(%s::text))
            WHERE call_id=%s AND turn_id=%s""", (phase, ledger.call, receipt.turn_id))
    if phase in ("suppressed", "substituted"):
        phase = "unknown"
    if states.STATUS_RANK[phase] > states.STATUS_RANK[response["status"]]:
        ledger.do("playback." + phase, "voice", response_id=response_id)



def finish(db, turn, reply, protected):
    """The end of a new turn: the reply that was approved, and the offer it reads out, if it does."""
    if hospital_link.rehearsing.get() or turn.late:
        return
    def work():
        ledger = _open(db, turn.call_id)
        if ledger is None:
            return
        _staff(ledger)
        if reply:
            ledger.do("response.approved", turn_id=turn.turn_id, response_id=f"r:{turn.turn_id}", protected=protected)
        _offer(ledger, turn.turn_id, reply)
        ledger.save()
    _safely(db, turn.call_id, "finish", work, None, turn.turn_id)


def _offer(ledger, turn_id, reply):
    live, current = offers(ledger.db, ledger.call), ledger.state["offer"]
    read = next((one for one in live if one[2](reply)), None)
    if read:
        tool, what, _, until = read
        name = what[:32]
        lapses = events.stamp(until) if until else _later(ledger, minutes=10)
        ledger.do("offer.made", turn_id=turn_id, offer_id=name, offer_revision=ledger.state["offers"].get(name, -1) + 1,
                  tool=tool, digest=what, response_id=f"r:{turn_id}", expires_at=lapses)
    elif current and current["digest"] not in {one[1] for one in live}:
        ledger.do("offer.cleared", offer_id=current["offer_id"], offer_revision=current["offer_revision"], reason="gone")


def _later(ledger, minutes):
    from datetime import datetime, timedelta
    return events.stamp(datetime.fromisoformat(ledger.now()) + timedelta(minutes=minutes))


# The gate

def refused(db, turn, tool, what):
    """"" when this write may go to the hospital, or the reason it may not. `what` is the digest of the values about to be
    written, worked out again here from those values and never taken from the offer. Nothing is written after a reason."""
    if hospital_link.rehearsing.get():
        return ""
    def work():
        ledger = _open(db, turn.call_id)
        if ledger is None:
            return ""
        _staff(ledger)
        _find_out(ledger, turn.turn_id)
        from control.decision import current, Act
        chosen = current.get()
        if (chosen and chosen.act==Act.CONSENT and chosen.tool
                and (chosen.tool!=tool or chosen.offer_revision != (ledger.state.get("offer") or {}).get("offer_revision"))):
            _note(db,turn.call_id,turn.turn_id,tool,"decision_revision_changed",True)
            return "decision_revision_changed"
        if chosen and (chosen.act in {Act.HOLD, Act.READ, Act.CLARIFY, Act.STATUS, Act.DECLINE, Act.REVISE, Act.TRANSFER}
                       or tool=="book" and chosen.offered and chosen.act!=Act.CONSENT):
            _note(db,turn.call_id,turn.turn_id,tool,"decision_disallows_write",True)
            return "decision_disallows_write"
        offer = ledger.state["offer"]
        origin = ledger.state["turns"].get(offer["turn_id"], {}).get("source") if offer else None
        if offer and (origin != ("typed" if turn.typed else "voice")
                      or (turn.typed and str(turn.displayed_turn) != offer["turn_id"])):
            # A voice receipt cannot be inferred from switching to text. The
            # server must re-present this revision in the new modality.
            reason = "offer_unheard"
        else:
            reason = "answers_something_else" if _answers_something_else(db, turn, tool) else _propose(ledger, turn.turn_id, tool, what)
        if reason:
            _note(db, turn.call_id, turn.turn_id, tool, reason, ledger.mode == "on")
        ledger.refusals = ledger.refusals + 1 if reason else 0
        ledger.save()
        return reason if ledger.mode == "on" else ""
    reason = _safely(db, turn.call_id, "gate", work, "control_unavailable" if enforcing.get() else "", turn.turn_id)
    if not reason:
        cleared.set(cleared.get() | {tool})
    return reason


own_words = contextvars.ContextVar("control_own_words", default=None)     # as they were said, before they became a command
ABOUT_IT = re.compile(r"book|confirm|appointment|visit|slot|time|cancel|move|chang|that one|suit|try again|right\?|okay\?|बुक|समय|अपॉइंटमेंट|कन्फर्म|रद्द|बदल", re.I)


def _answers_something_else(db, turn, tool):
    """The offer was read out, then we asked something else ("Shall I pass that on to the staff?"), and this is a bare yes.
    It answers what was asked last. Words that name the thing itself ("yes, book it") are still a yes to the offer."""
    if ABOUT_IT.search(own_words.get() or turn.text):
        return False
    row = db.execute("""SELECT reply FROM turns WHERE call_id=%s AND turn_id<>%s AND reply<>'' ORDER BY at DESC LIMIT 1""",
                     (turn.call_id, turn.turn_id)).fetchone()
    asked = re.split(r"(?<=[.!?।])\s+", row[0].strip())[-1] if row else ""
    return asked.endswith("?") and not ABOUT_IT.search(asked) and not ABOUT_IT.search(row[0])


def _find_out(ledger, turn_id):
    """An earlier write that got no answer has to be settled before another may go. A booking's outcome is asked for as the
    caller says yes again (booking_check.settle); a move's or a cancellation's is asked for here."""
    unknown = {o["tool"] for name, o in ledger.state["operations"].items()
               if o["write"] and o["status"] == "unknown" and name.partition(":")[0] != str(turn_id)}
    if not unknown:
        return
    if not hospital_link.connected():
        _settle(ledger, "rejected")     # the only record is ours, and it was undone together with that turn
    elif unknown - {"book"}:
        import hospital_desk
        if outcome := hospital_desk.change_outcome(ledger.db, ledger.call):
            _settle(ledger, outcome)


def _propose(ledger, turn_id, tool, what):
    operation, known = str(turn_id), ledger.state["operations"].get(str(turn_id))
    if known and known["status"] == "rejected" and (known["tool"], known["digest"]) == (tool, what):
        operation += ":2"       # the same turn delivered again after the hospital said that nothing was made
    offer = ledger.state["offer"]
    same = offer if offer and offer["digest"] == what else None
    effects = ledger.do("tool.proposed", turn_id=turn_id, operation_id=operation, tool=tool, digest=what, write=True,
                        offer_id=same and same["offer_id"], offer_revision=same and same["offer_revision"])
    return next((effect["reason"] for effect in effects if effect["kind"] == "event.rejected"), "")


def give_up(db, call):
    """Refused again and again: the caller is saying yes and it does not count. A person takes it from here."""
    row = db.execute("""SELECT refusals, (SELECT reason FROM control_checks WHERE call_id=c.call_id ORDER BY id DESC LIMIT 1)
        FROM call_control c WHERE call_id=%s""", (call,)).fetchone()
    return not row or row[0] > MOST_REFUSALS or (row[1] or "").startswith("fault_")     # nor does asking again mend a fault


def require(tool):
    """The last line, where the request to the hospital is made: no path through a conversation can skip the gate."""
    if enforcing.get() and tool not in cleared.get():
        raise NotCleared(tool)


def _settle(ledger, outcome):
    for name, operation in list(ledger.state["operations"].items()):
        if operation["write"] and operation["status"] in ("pending", "unknown") and operation["status"] != outcome:
            ledger.do("operation.reconciled", operation_id=name, outcome=outcome)


def settled(db, call, outcome):
    """What became of the write that is open on this call: "confirmed", "rejected" or "unknown"."""
    def work():
        if not db.execute("SELECT 1 FROM call_control WHERE call_id=%s", (call,)).fetchone():
            return
        ledger = _open(db, call)
        if ledger is None:
            return
        _settle(ledger, outcome)
        ledger.save()
    if not hospital_link.rehearsing.get():
        _safely(db, call, "settle", work)


def lost(db, turn, fingerprint):
    """A booking got no answer and its turn was undone. Kept from a new transaction: the write is open, its outcome unknown,
    and "shall I try again?" (booking_check.UNCLEAR) stands as a new offer of the very same visit."""
    def work():
        ledger = _open(db, turn.call_id)
        if ledger is None:
            return
        _heard(ledger, turn)
        ledger.do("turn.submitted", "typed" if turn.typed else "voice", turn_id=turn.turn_id, digest=fingerprint, interrupted=turn.interrupted)
        booking = next((one for one in offers(db, turn.call_id) if one[0] == "book"), None)
        if booking and not _propose(ledger, turn.turn_id, "book", booking[1]):
            _settle(ledger, "unknown")
        ledger.do("response.approved", turn_id=turn.turn_id, response_id=f"r:{turn.turn_id}", protected=False)
        if booking:
            name = booking[1][:32]
            ledger.do("offer.made", turn_id=turn.turn_id, offer_id=name, offer_revision=ledger.state["offers"].get(name, -1) + 1, tool="book",
                      digest=booking[1], response_id=f"r:{turn.turn_id}",
                      expires_at=events.stamp(booking[3]) if booking[3] else _later(ledger, minutes=3))
        ledger.save()
    _safely(db, turn.call_id, "lost", work, None, turn.turn_id)


# The staff side, the voice worker and the end of the call

def _reason(text):
    return re.sub(r"[^a-z]+", "_", (text or "").lower()).strip("_")[:40] or "staff"


def _staff(ledger):
    """Follow the staff record (`handoffs`). One step at a time, in the order things happen."""
    row = ledger.db.execute("""SELECT reason, triage_at IS NOT NULL, accepted_at IS NOT NULL, joined_at IS NOT NULL, lost_at IS NOT NULL,
        resolved_at IS NOT NULL, attempt::text, confirmed_at IS NOT NULL FROM handoffs WHERE call_id=%s""", (ledger.call,)).fetchone()
    phase = lambda: ledger.state["staff"]["phase"]
    attempt = lambda: ledger.state["staff"]["attempt"]
    if row is None or row[5]:
        if row is None and attempt() and phase() in ("claimed", "checking", "connected", "recovering"):
            ledger.do("staff.handback", attempt=attempt())
        elif phase() not in ("none", "resolved"):
            ledger.do("staff.resolved")
        return
    reason, urgent, accepted, joined, away, _, current, confirmed = row
    if ledger.state["lifecycle"] == "closed":
        return
    if attempt() and (attempt() != current or not accepted):
        # Presence loss and release can arrive between two projections.
        # Reducer only accepts a failed claim after leaving connected.
        if phase() == "connected":
            ledger.do("media.lost", attempt=attempt())
        ledger.do("staff.failed", attempt=attempt())
    if phase() in ("none", "resolved") and not urgent:
        ledger.do("staff.requested", reason=_reason(reason))
    if urgent and not ledger.state["staff"]["urgent"]:
        ledger.do("safety.urgent", reason=_reason(reason))
    if accepted and phase() == "requested":
        ledger.do("staff.accepted", attempt=current)
    if joined and phase() == "claimed":
        ledger.do("media.checking", attempt=current)
    if (away or not joined or not confirmed) and phase() == "connected":
        ledger.do("media.lost", attempt=current)
    elif joined and confirmed and not away and phase() in ("checking", "recovering"):
        ledger.do("staff.connected", attempt=current)


def follow(db, call):
    """The staff record changed in a transaction that holds the call's row."""
    _update(db, call, "staff", _staff)


def closed(db, call):
    def work(ledger):
        _staff(ledger)
        if ledger.state["lifecycle"] == "active":
            ledger.do("call.closed", reason="ended")
    _update(db, call, "close", work)


def _update(db, call, point, change):
    def work():
        if not db.execute("SELECT 1 FROM call_control WHERE call_id=%s", (call,)).fetchone():
            return              # nobody has said anything on this call yet
        ledger = _open(db, call)
        if ledger is not None:
            before = ledger.state["revision"]
            change(ledger)
            if ledger.state["revision"] != before:
                ledger.save()
    _safely(db, call, point, work)


def follow_soon(call):
    """After a staff change that did not hold the call's row. Gives up at once when a turn has it: that turn follows."""
    try:
        with psycopg.connect() as db:
            db.execute("SET LOCAL lock_timeout='500ms'")
            db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE", (call,))
            follow(db, call)
    except psycopg.Error as exc:
        logging.warning("Call control follows later (%s)", type(exc).__name__)


def claim(db, call):
    """A voice worker takes the call. Its number goes with every turn it sends; a lower one is a worker that was replaced."""
    def work():
        ledger = _open(db, call)
        if ledger is None:
            return None
        ledger.do("owner.changed", epoch=ledger.state["epoch"] + 1)
        ledger.save()
        return ledger.state["epoch"]
    return _safely(db, call, "claim", work)


def report(db, days=30):
    """{"calls": {mode: n}, "checks": [(point, reason, enforced, n)], "differs": [call ids whose replay is not the stored state]}"""
    calls = dict(db.execute("SELECT mode, count(*) FROM call_control WHERE updated_at>now()-make_interval(days=>%s) GROUP BY 1", (days,)).fetchall())
    checks = db.execute("""SELECT point, reason, enforced, count(*) FROM control_checks WHERE at>now()-make_interval(days=>%s)
        GROUP BY 1,2,3 ORDER BY 4 DESC""", (days,)).fetchall()
    recent = db.execute("SELECT call_id FROM call_control WHERE updated_at>now()-make_interval(days=>%s)", (days,)).fetchall()
    return {"calls": calls, "checks": checks, "differs": [str(c) for (c,) in recent if rebuild(db, c) != stored(db, c)]}


def trace(db, call):
    """One line for each thing that happened on a call, in order: why a visit was or was not booked. Ids, digests and reason
    codes only: nothing here says who called or what was said."""
    def short(value):
        return value[:8] if isinstance(value, str) and len(value) >= 32 else value
    lines = []
    for event, effects in db.execute("SELECT event, effects FROM control_events WHERE call_id=%s ORDER BY revision", (call,)).fetchall():
        facts = {"turn": event["turn_id"], **event["payload"]}
        said = " ".join(f"{k}={short(v)}" for k, v in facts.items() if v is not None and k != "expires_at")
        wanted = ", ".join(e["kind"] + (f" ({e['reason']})" if e.get("reason") else "") for e in effects)
        lines.append((datetime.fromisoformat(event["occurred_at"]), f"{event['kind']:<22} worker {event['ownership_epoch']}  {said}" + (f"  -> {wanted}" if wanted else "")))
    for at, point, reason, enforced in db.execute("SELECT at, point, reason, enforced FROM control_checks WHERE call_id=%s", (call,)).fetchall():
        lines.append((at, f"{'REFUSED' if enforced else 'would refuse':<22} {point}: {reason}"))
    return [f"{at:%H:%M:%S.%f}"[:-3] + "  " + line for at, line in sorted(lines, key=lambda line: line[0])]


if __name__ == "__main__":      # python -m control.gate [call id]
    with psycopg.connect() as connection:
        print("\n".join(trace(connection, sys.argv[1])) if sys.argv[1:] else json.dumps(report(connection), indent=1))
