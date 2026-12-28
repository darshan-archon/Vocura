"""Call-back requests: a caller who would rather be called back than wait in line, with an owner and a trail.

A request comes from the waiting line (a browser caller asks on the waiting page; a phone caller presses 1) or from staff.
States, and the only ways between them:

    queued ──claim──> assigned ──try──> attempted ──try──> ... ──> completed      (reached the caller: the only "done")
       │                  │                 │                 └──> unreachable    (MAX_ATTEMPTS tries, or a wrong number)
       └──────────────────┴─────────────────┴──cancel──> cancelled               (the caller withdrew, or staff closed it)

A try that does not reach the caller (no answer, busy, a message left) counts, and the next try is due after a growing
wait (BACKOFF). Staff can also write to them on WhatsApp (whatsapp.ask_after). The message and the answer are on the trail, and neither
closes the request: only staff do. A note is only a note: it never changes the state, so writing "called, no answer" cannot close a request.
Every change is a row in callback_events (who, when, what, the note), and an audit event on the call it came from.

The phone number is kept only while the request is open, and is cleared when it closes. Nothing here promises the caller
medical help: the waiting line and the call-back confirmation both say to call 112 in an emergency.
"""
import re
from datetime import timedelta

from fastapi import HTTPException

import audit
import call_summary

OPEN = ("queued", "assigned", "attempted")
RESULTS = {"reached": "completed", "no_answer": "attempted", "busy": "attempted", "left_message": "attempted",
           "wrong_number": "unreachable", "read": "completed"}      # read: a message left without a number
BACKOFF = (timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6))
MAX_ATTEMPTS = 3
CONFIRM = {
    "en-IN": "We will call you back on this number. If this is an emergency, hang up and dial 112 now.",
    "hi-IN": "हम आपको इसी नंबर पर वापस कॉल करेंगे। आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें।",
}


def phone_digits(value):
    """A ten-digit Indian mobile number from what a caller typed or the phone network gave, else None."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 and digits[0] in "6789" else None


def line_digits(value):
    """The ten digits of the Indian number a phone call came from, a landline too, else None (withheld, or from abroad)."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 and digits[0] in "23456789" else None


def line_number(db, call_id):
    """The number this phone call came from, while it is kept, else None."""
    row = db.execute("SELECT line_number FROM calls WHERE id=%s", (call_id,)).fetchone()
    return row and row[0]


def event(db, request_id, action, by=None, result=None, note=None):
    db.execute("INSERT INTO callback_events(request_id, by, action, result, note) VALUES (%s,%s,%s,%s,%s)",
               (request_id, by, action, result, note))
    call = db.execute("SELECT call_id, source, phone IS NOT NULL FROM callback_requests WHERE id=%s", (request_id,)).fetchone()
    if call and call[0]:
        audit.record(db, call[0], "callback." + action, request=request_id, source=call[1], number=call[2],
                     **({"by": by} if by else {}), **({"result": result} if result else {}))


def request(db, call_id, phone, source="queue", language="en-IN", reason="", urgent=False):
    """Open a request (or return the call's open one). Returns its id."""
    digits = phone_digits(phone)
    if not digits and call_id and line_digits(phone) == line_number(db, call_id):
        digits = line_digits(phone)         # they rang from a landline
    if not digits:
        raise HTTPException(422, "A 10-digit mobile number is needed for a call back")
    row = db.execute("""INSERT INTO callback_requests(call_id, source, phone, language, reason, urgent)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (call_id) WHERE state IN ('queued','assigned','attempted') DO NOTHING
        RETURNING id""", (call_id, source, digits, language, reason, urgent)).fetchone()
    if row:
        event(db, row[0], "requested")
        return row[0]
    return db.execute("""SELECT id FROM callback_requests WHERE call_id=%s
        AND state IN ('queued','assigned','attempted')""", (call_id,)).fetchone()[0]


def number_for(db, call_id):
    """The number to ring this caller on, while it is kept (retention.py), else None: the one they rang from, which cannot be
    misheard and is there even if they were cut off at once, else the mobile number they gave."""
    if line := line_number(db, call_id):
        return line
    row = db.execute("SELECT phone FROM hospital_sessions WHERE call_id=%s", (call_id,)).fetchone()
    return phone_digits(row and row[0])


def hint(number):
    """A number with its middle hidden, so staff can tell callers apart without it being on show."""
    return number and number[:2] + "******" + number[-2:]


def hints(db, calls):
    """{call id: hint} for the calls whose caller can be rung, as number_for finds it."""
    return {call: hint(line or phone_digits(said)) for call, line, said in db.execute(
        """SELECT c.id::text, c.line_number, s.phone FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id
           WHERE c.id=ANY(%s::uuid[]) AND (c.line_number IS NOT NULL OR s.phone IS NOT NULL)""", (calls,))}


def promise(db, call_id, user, phone=None):
    """A member of staff will ring this caller. It goes on the call-back list as theirs, so it cannot be forgotten."""
    digits = phone_digits(phone) or number_for(db, call_id)
    if not digits:
        raise HTTPException(422, "What number should we call them on?")
    language, urgent = db.execute("""SELECT c.language, h.triage_at IS NOT NULL FROM calls c LEFT JOIN handoffs h ON h.call_id=c.id
        WHERE c.id=%s""", (call_id,)).fetchone()
    said = call_summary.briefs([call_id], db)[str(call_id)]["wanted"] or ""
    request_id = request(db, call_id, digits, "staff", language, said, urgent)
    db.execute("UPDATE callback_requests SET phone=%s, urgent=urgent OR %s WHERE id=%s", (digits, urgent, request_id))
    claim(db, request_id, user)
    return request_id


def leave(db, call_id, language, reason, phone=None):
    """What a caller asked us to pass on, with a number if they want a call. A second one on the same call is added."""
    row = db.execute("""INSERT INTO callback_requests(call_id, source, phone, language, reason) VALUES (%s,'handoff',%s,%s,%s)
        ON CONFLICT (call_id) WHERE state IN ('queued','assigned','attempted') DO UPDATE SET
            phone=coalesce(excluded.phone, callback_requests.phone),
            reason=CASE WHEN position(excluded.reason in callback_requests.reason) > 0 THEN callback_requests.reason
                        ELSE left(callback_requests.reason || ' / ' || excluded.reason, 400) END
        RETURNING id, (xmax = 0)""", (call_id, phone, language, reason)).fetchone()
    if row[1]:
        event(db, row[0], "requested")
    return row[0]


def locked(db, request_id):
    row = db.execute("SELECT state, owner, attempts FROM callback_requests WHERE id=%s FOR UPDATE",
                     (request_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such call-back request")
    if row[0] not in OPEN:
        raise HTTPException(409, "This call-back request is already closed")
    return row


def claim(db, request_id, user, to=None):
    """Take a request (or pass it to `to`). One owner at a time: someone else's request is passed on, not taken."""
    state, owner, _ = locked(db, request_id)
    target = to or user
    if owner not in (None, user) and to is None:
        raise HTTPException(409, f"{owner} owns this call-back. Ask them to pass it to you.")
    if to and not db.execute("SELECT 1 FROM staff_accounts WHERE username=%s AND active", (to,)).fetchone():
        raise HTTPException(422, "Unknown staff member")
    db.execute("UPDATE callback_requests SET owner=%s, state=CASE WHEN state='queued' THEN 'assigned' ELSE state END "
               "WHERE id=%s", (target, request_id))
    event(db, request_id, "assigned", by=user, note=None if target == user else "passed to " + target)
    return target


def attempt(db, request_id, user, result, note=None):
    """Record one try. Only `reached` completes the request."""
    if result not in RESULTS:
        raise HTTPException(422, "Unknown result")
    state, owner, attempts = locked(db, request_id)
    if owner not in (None, user):
        raise HTTPException(409, f"{owner} owns this call-back")
    if result == "read" and db.execute("SELECT phone FROM callback_requests WHERE id=%s", (request_id,)).fetchone()[0]:
        raise HTTPException(422, "This caller left a number and is waiting for a call")
    attempts += 1
    after = RESULTS[result]
    if after == "attempted" and attempts >= MAX_ATTEMPTS:
        after = "unreachable"
    closing = after in ("completed", "unreachable")
    db.execute("""UPDATE callback_requests SET owner=%s, attempts=%s, state=%s,
            next_attempt_at=now() + %s, closed_at=CASE WHEN %s THEN now() END, closed_by=CASE WHEN %s THEN %s END,
            outcome=CASE WHEN %s THEN %s END, phone=CASE WHEN %s THEN NULL ELSE phone END
        WHERE id=%s""", (user, attempts, after, BACKOFF[min(attempts, len(BACKOFF)) - 1], closing, closing, user,
                        closing, result, closing, request_id))
    event(db, request_id, after if closing else "attempted", by=user, result=result, note=note)
    return {"state": after, "attempts": attempts}


def messaged(db, request_id, user, failed=None):
    """Staff wrote to this caller on WhatsApp, or tried to and `failed` says why not."""
    event(db, request_id, "messaged", by=user, result="failed" if failed else "sent", note=failed)


def just_messaged(db, request_id):
    return bool(db.execute("""SELECT 1 FROM callback_events WHERE request_id=%s AND action='messaged' AND result='sent'
        AND at > now() - interval '5 minutes'""", (request_id,)).fetchone())


def answered(db, request_id, result, words=None, urgent=False):
    """What the caller answered on WhatsApp: call_me, will_call, fine or wrote (their own words). It is due for staff now."""
    db.execute("UPDATE callback_requests SET next_attempt_at=now(), urgent=urgent OR %s WHERE id=%s", (urgent, request_id))
    event(db, request_id, "answered", result=result, note=words)


def add_note(db, request_id, user, note):
    """A note on an open request. It never changes the state."""
    locked(db, request_id)
    event(db, request_id, "noted", by=user, note=note)


def cancel(db, request_id, user, reason):
    locked(db, request_id)
    db.execute("""UPDATE callback_requests SET state='cancelled', closed_at=now(), closed_by=%s, outcome=%s, phone=NULL
        WHERE id=%s""", (user, reason, request_id))
    event(db, request_id, "cancelled", by=user, note=reason)


def listing(db, view="open"):
    """Open requests (urgent first, then the next due) or those closed in the last seven days, each with its trail."""
    open_view = view == "open"
    rows = db.execute(f"""SELECT id, call_id, source, phone, language, reason, urgent, state, owner, attempts,
            next_attempt_at, created_at, closed_at, closed_by, outcome, next_attempt_at <= now() FROM callback_requests
        WHERE {"state IN ('queued','assigned','attempted')" if open_view else
               "state NOT IN ('queued','assigned','attempted') AND closed_at > now() - interval '7 days'"}
        ORDER BY {"urgent DESC, next_attempt_at, id" if open_view else "closed_at DESC"} LIMIT 300""").fetchall()
    keys = ("id", "call", "source", "phone", "language", "reason", "urgent", "state", "owner", "attempts",
            "nextAttemptAt", "createdAt", "closedAt", "closedBy", "outcome", "due")
    items = [{k: (v.isoformat() if hasattr(v, "isoformat") else str(v) if k == "call" and v else v)
              for k, v in zip(keys, row)} for row in rows]
    trail = {}
    for request_id, at, by, action, result, note in db.execute("""SELECT request_id, at, by, action, result, note
            FROM callback_events WHERE request_id = ANY(%s) ORDER BY id""", ([i["id"] for i in items],)):
        trail.setdefault(request_id, []).append({"at": at.isoformat(), "by": by, "action": action, "result": result,
                                                 "note": note})
    for item in items:
        item["trail"] = trail.get(item["id"], [])
    return items


def forget(db, keep_days):
    """Retention: notes on requests closed more than keep_days ago lose their words (what happened stays)."""
    return db.execute("""UPDATE callback_events e SET note = NULL FROM callback_requests r
        WHERE r.id = e.request_id AND e.note IS NOT NULL AND r.closed_at < now() - make_interval(days => %s)""",
                      (keep_days,)).rowcount
