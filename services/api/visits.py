import re

from fastapi import HTTPException

import audit

from intake import CONFIRM


ARRIVAL = re.compile(r"\b(check me in|check in for my (?:appointment|visit)|i have arrived|i am here for my appointment)\b")
QUEUE = re.compile(r"\b(queue|place in line|patients ahead|visit status)\b")
FOLLOW_UP = re.compile(r"\b(follow up|followup|callback|call me back)\b")
VISIT_PURPOSES = {"arrival", "queue", "followup"}


def callback_summary(db,ref):
    row = db.execute("SELECT outcome FROM followups WHERE ref=%s",(ref,)).fetchone()
    return (row[0] or "Requested") if row else None


def request_callback(db, ref):
    owner = db.execute("""SELECT a.username FROM staff_accounts a WHERE active
        ORDER BY (SELECT count(*) FROM followups f WHERE f.owner=a.username AND f.outcome IS NULL),a.username LIMIT 1""").fetchone()
    if not owner:
        return False
    db.execute("""INSERT INTO followups(ref,owner) VALUES(%s,%s) ON CONFLICT(ref) DO UPDATE SET
        owner=excluded.owner,outcome=NULL,closed_by=NULL,closed_at=NULL,requested_at=now()
        WHERE followups.outcome='Withdrawn by patient'""",(ref,owner[0]))
    return True


def migrate_callbacks(db):
    db.execute("""INSERT INTO followups(ref,outcome) SELECT ref,CASE WHEN follow_up='Handled'
        THEN 'Previously handled; outcome unrecorded' END FROM visits WHERE follow_up IN ('Requested','Handled')
        ON CONFLICT DO NOTHING""")
    db.execute("""UPDATE followups SET owner=(SELECT username FROM staff_accounts WHERE active ORDER BY username LIMIT 1)
        WHERE owner IS NULL""")


def follow_up_turn(db, ref, state, words):
    if state == "Handled":
        outcome = callback_summary(db,ref)
        if outcome:
            return "Your callback was handled. Outcome: "+outcome+"."
        return "Reception has marked your callback as handled. You can say speak to staff for further help."
    if words in {"request callback", "request a callback", "call me back"}:
        if not request_callback(db,ref):
            return "I cannot arrange this right now. Please say speak to staff."
        summary = callback_summary(db,ref)
        if summary!="Requested":
            db.execute("UPDATE visits SET follow_up='Handled' WHERE ref=%s",(ref,))
            return "Your callback was handled. Outcome: "+summary+"."
        db.execute("UPDATE visits SET follow_up='Requested' WHERE ref=%s", (ref,))
        return "Your administrative callback request is with reception."
    if words in {"no follow up", "no followup", "decline callback", "cancel callback"}:
        db.execute("""UPDATE followups SET outcome='Withdrawn by patient',closed_at=now()
            WHERE ref=%s AND outcome IS NULL""",(ref,))
        db.execute("UPDATE visits SET follow_up='Declined' WHERE ref=%s", (ref,))
        return "Your callback has been declined."
    if state == "Requested":
        return "Your callback request is with reception. Say cancel callback if you no longer need it."
    return "Your visit is Completed. Say request a callback for administrative help, or no follow up."


def visit_turn(db, patient, call_id, purpose, words):
    booking = db.execute("""SELECT b.ref,b.starts::date=(now() AT TIME ZONE 'Asia/Kolkata')::date,
        c.id,lower(c.department)
        FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id
        JOIN clinics c ON c.id=b.clinic
        WHERE p.patient_no=%s AND b.cancelled_at IS NULL FOR UPDATE OF b""", (patient,)).fetchone()
    if not booking:
        return "No visit is available for this verification."
    ref, today, clinic, department = booking
    visit = db.execute("SELECT ticket,status,follow_up FROM visits WHERE ref=%s FOR UPDATE", (ref,)).fetchone()
    if (purpose == "followup" or FOLLOW_UP.search(words)) and (not visit or visit[1] != "Completed"):
        return "Post-visit follow-up opens when staff mark the visit completed."
    if visit:
        ticket, status, follow_up = visit
        if status == "Completed":
            return follow_up_turn(db, ref, follow_up, words)
        if status != "Waiting":
            return f"Your visit status is {status}."
        ahead = db.execute("""SELECT count(*) FROM visits v JOIN bookings b USING(ref)
            WHERE v.status='Waiting' AND v.ticket<%s AND b.clinic=%s
            AND v.visit_day=(SELECT visit_day FROM visits WHERE ref=%s)""", (ticket, clinic, ref)).fetchone()[0]
        count = "There is 1 patient" if ahead == 1 else f"There are {ahead} patients"
        return f"You are checked in. {count} ahead of you in the {department} queue."
    if not today:
        return "Check-in opens on your appointment date in India time."
    if words in {"no", "cancel", "no thanks"} or QUEUE.search(words):
        db.execute("UPDATE return_sessions SET purpose='queue' WHERE call_id=%s", (call_id,))
        return "You have not checked in. Say check me in when you arrive."
    if ARRIVAL.search(words):
        db.execute("UPDATE return_sessions SET purpose='arrival' WHERE call_id=%s", (call_id,))
        purpose = "arrival"
    if purpose != "arrival":
        return "You have not checked in. Say check me in when you arrive."
    if words in CONFIRM:
        db.execute("""INSERT INTO visits(ref,visit_day) VALUES (%s,(now() AT TIME ZONE 'Asia/Kolkata')::date)""", (ref,))
        db.execute("UPDATE visit_messages SET current=false WHERE ref=%s AND kind='Reminder' AND current", (ref,))
        db.execute("UPDATE notice_outbox SET status='superseded' WHERE ref=%s AND kind='reminder' AND status='pending'", (ref,))
        return f"You are checked in for {department}. Ask for your queue position at any time."
    return f"Your {department} appointment is today. Say yes confirm to check in, or cancel."


def update_visit(db, ref, target):
    row = db.execute("SELECT status FROM visits WHERE ref=%s FOR UPDATE", (ref,)).fetchone()
    if not row:
        raise HTTPException(404, "No checked-in visit")
    if row[0] == target:
        return
    if (row[0], target) not in {("Waiting", "In progress"), ("In progress", "Completed")}:
        raise HTTPException(409, "Visit has changed. Refresh the queue.")
    db.execute("""UPDATE visits SET status=%s,follow_up=CASE WHEN %s='Completed' THEN 'Offered' ELSE NULL END
        WHERE ref=%s""", (target, target, ref))


NOT_REACHED = {"Left message", "Unable to reach patient"}
PASSED_ON = {"Referred to reception", "Passed to another staff member"}
MAX_TRIES = 3


def close_callback(db, ref, user, outcome):
    """Record what came of a post-visit call-back. Only "Reached patient" handles it. A try that did not reach the
    patient is counted (after MAX_TRIES it closes as not reached); passing it on gives it another owner. Each step is
    on the booking's call trail (audit)."""
    db.execute("SELECT ref FROM visits WHERE ref=%s FOR UPDATE",(ref,))
    item = db.execute("SELECT owner,outcome,attempts FROM followups WHERE ref=%s FOR UPDATE",(ref,)).fetchone()
    if not item or item[1] not in (None,outcome):
        raise HTTPException(409,"No matching callback is available to close.")
    if item[1] is not None:
        return {"followUp": "Handled", "attempts": item[2]}
    call = db.execute("SELECT call_id FROM bookings WHERE ref=%s", (ref,)).fetchone()
    trail = (lambda kind, **data: audit.record(db, call[0], kind, ref=ref, by=user["username"], **data)) if call and call[0] \
        else (lambda kind, **data: None)
    if outcome in NOT_REACHED:
        tries = item[2] + 1
        db.execute("UPDATE followups SET attempts=%s,last_attempt=%s,last_attempt_at=now(),owner=%s WHERE ref=%s",
                   (tries, outcome, user["username"], ref))
        trail("followup.attempted", result=outcome, attempt=tries)
        if tries < MAX_TRIES:
            return {"followUp": "Requested", "attempts": tries}
        outcome = f"Not reached after {tries} tries"
    elif outcome in PASSED_ON:
        other = db.execute("""SELECT a.username FROM staff_accounts a WHERE active AND a.username<>%s
            ORDER BY (SELECT count(*) FROM followups f WHERE f.owner=a.username AND f.outcome IS NULL),a.username
            LIMIT 1""", (item[0] or user["username"],)).fetchone()
        if other:
            db.execute("UPDATE followups SET owner=%s WHERE ref=%s", (other[0], ref))
            trail("followup.reassigned", to=other[0])
            return {"followUp": "Requested", "attempts": item[2], "owner": other[0]}
    db.execute("UPDATE followups SET outcome=%s,closed_by=%s,closed_at=now() WHERE ref=%s",
               (outcome,user["username"],ref))
    db.execute("UPDATE visits SET follow_up='Handled' WHERE ref=%s AND status='Completed'",(ref,))
    return {"followUp": "Handled", "attempts": item[2]}
