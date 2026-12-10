import re

from fastapi import HTTPException

from intake import CONFIRM


ARRIVAL = re.compile(r"\b(check me in|check in for my (?:appointment|visit)|i have arrived|i am here for my appointment)\b")
QUEUE = re.compile(r"\b(queue|place in line|patients ahead|visit status)\b")
FOLLOW_UP = re.compile(r"\b(follow up|followup|callback|call me back)\b")
VISIT_PURPOSES = {"arrival", "queue", "followup"}


def follow_up_turn(db, ref, state, words):
    if state == "Handled":
        return "Reception has marked your callback as handled. You can say speak to staff for further help."
    if words in {"request callback", "request a callback", "call me back"}:
        db.execute("UPDATE visits SET follow_up='Requested' WHERE ref=%s", (ref,))
        return "Your administrative callback request is with reception."
    if words in {"no follow up", "no followup", "decline callback", "cancel callback"}:
        db.execute("UPDATE visits SET follow_up='Declined' WHERE ref=%s", (ref,))
        return "Your callback has been declined."
    if state == "Requested":
        return "Your callback request is with reception. Say cancel callback if you no longer need it."
    return "Your visit is Completed. Say request a callback for administrative help, or no follow up."


def visit_turn(db, patient, call_id, purpose, words):
    booking = db.execute("""SELECT b.ref,b.starts::date=(now() AT TIME ZONE 'Asia/Kolkata')::date,
        c.id,lower(c.department)
        FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id
        JOIN slots s ON s.starts=b.starts JOIN clinics c ON c.id=s.clinic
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
            JOIN slots s ON s.starts=b.starts WHERE v.status='Waiting' AND v.ticket<%s AND s.clinic=%s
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


def close_callback(db, ref):
    done = db.execute("""UPDATE visits SET follow_up='Handled' WHERE ref=%s AND status='Completed'
        AND follow_up IN ('Requested','Handled') RETURNING ref""", (ref,)).fetchone()
    if not done:
        raise HTTPException(409, "No requested callback is available to close.")
