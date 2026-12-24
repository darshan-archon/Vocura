"""Calling back somebody who asked for staff: the number they gave, and a request on the call-back list (callbacks.py)."""
from fastapi import HTTPException

import callbacks


def number_for(db, call):
    """The mobile number the caller gave on this call while it is still kept (retention.py), else None."""
    row = db.execute("SELECT phone FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    return callbacks.phone_digits(row and row[0])


def masked(db, calls):
    """{call id: the number with its middle hidden}, so that staff know who can be rung."""
    found = {call: number_for(db, call) for call in calls}
    return {call: number[:2] + "******" + number[-2:] for call, number in found.items() if number}


def promise(db, call, user, phone=None):
    """This member of staff will ring the caller. The request is theirs, so it cannot be forgotten."""
    digits = number_for(db, call) if phone is None else callbacks.phone_digits(phone)
    if not digits:
        raise HTTPException(422, "What number should we call them on?")
    language, reason, urgent = db.execute("""SELECT c.language, h.reason, h.triage_at IS NOT NULL
        FROM calls c JOIN handoffs h ON h.call_id=c.id WHERE c.id=%s""", (call,)).fetchone()
    request = callbacks.request(db, call, digits, "staff", language, reason, urgent)
    db.execute("UPDATE callback_requests SET phone=%s, urgent=urgent OR %s WHERE id=%s", (digits, urgent, request))  # it may have been open already
    callbacks.claim(db, request, user)
