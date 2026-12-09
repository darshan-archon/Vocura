import re

import psycopg
from identity import digest


VERIFY = "Please say your demo patient number, followed by your six digit return code, one digit at a time."
CONFIRM = {"yes confirm", "confirm", "yes i confirm", "yes please confirm"}
DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))


def spoken(slot):
    return slot.strftime("%A %B %d at %I:%M %p") + " India time"


def ensure_slots(db):
    db.execute("""INSERT INTO slots SELECT d + t FROM
        generate_series(1,7) AS days(n)
        CROSS JOIN LATERAL (SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date + n AS d) AS dates
        CROSS JOIN (VALUES (time '10:00'),(time '11:00'),(time '14:00')) times(t)
        WHERE extract(isodow from d)<6
        ORDER BY 1 ON CONFLICT DO NOTHING""")


def return_turn(db, turn, words):
    request = re.search(r"\b(reschedule|re schedule|returning patient|proxy|move my appointment|change my appointment|check my appointment)\b", words)
    session = db.execute("SELECT access_id,failures,target_ref,old_slot,new_slot FROM return_sessions WHERE call_id=%s",
                         (turn.call_id,)).fetchone()
    if not session:
        if not request:
            return None
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        db.execute("INSERT INTO return_sessions(call_id) VALUES (%s)", (turn.call_id,))
        return VERIFY
    access_id, failures, ref, old, new = session
    access = db.execute("""SELECT patient_no,actor,scope FROM caller_access WHERE id=%s
        AND used_by=%s AND NOT revoked AND expires_at>now() FOR UPDATE""",(access_id,turn.call_id)).fetchone()
    if access is None:
        if failures >= 3:
            return "Verification is locked for this call. Please contact the front desk."
        digits = "".join(DIGITS.get(w, w if w.isdigit() else "") for w in words.split())
        number, code = digits[:-6], digits[-6:]
        identity = None
        if number.isascii() and number.isdecimal() and len(number) <= 12 and len(code) == 6:
            candidate = db.execute("SELECT patient_no FROM demo_patients WHERE patient_no=%s FOR UPDATE", (int(number),)).fetchone()
            if candidate:
                recent = db.execute("SELECT failures FROM demo_verification_limits WHERE patient_no=%s AND expires_at>now()", candidate).fetchone()
                if not recent or recent[0] < 3:
                    grant = db.execute("""UPDATE caller_access SET used_by=%s WHERE patient_no=%s AND digest=%s
                        AND used_by IS NULL AND NOT revoked AND expires_at>now() RETURNING id,actor,scope""",
                        (turn.call_id,candidate[0],digest(candidate[0],code))).fetchone()
                    if grant:
                        identity = candidate
                        db.execute("DELETE FROM demo_verification_limits WHERE patient_no=%s", candidate)
                    else:
                        db.execute("""INSERT INTO demo_verification_limits VALUES (%s,1,now()+interval '10 minutes')
                            ON CONFLICT(patient_no) DO UPDATE SET
                            failures=CASE WHEN demo_verification_limits.expires_at>now() THEN demo_verification_limits.failures+1 ELSE 1 END,
                            expires_at=CASE WHEN demo_verification_limits.expires_at>now() THEN demo_verification_limits.expires_at ELSE excluded.expires_at END""", candidate)
        if not identity:
            db.execute("UPDATE return_sessions SET failures=failures+1 WHERE call_id=%s", (turn.call_id,))
            return "I could not verify those details. " + VERIFY if failures < 2 else "Verification is locked for this call. Please contact the front desk."
        patient = identity[0]
        access_id, actor, scope = grant
        db.execute("""UPDATE return_sessions SET patient_no=%s,access_id=%s,
            target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s""", (patient,access_id,turn.call_id))
        prefix = "Proxy verified. " if actor=="proxy" else "Identity verified. "
    else:
        patient, actor, scope = access
        prefix = ""
        if scope=="view" and (re.search(r"\b(reschedule|re schedule|move|change)\b",words) or words in CONFIRM):
            return "Your access allows appointment viewing only. Contact the front desk to request a change."
        if ref and words in CONFIRM:
            try:
                with db.transaction():
                    updated = db.execute("""UPDATE bookings b SET starts=%s FROM demo_patients p
                        WHERE b.ref=%s AND b.starts=%s AND b.call_id=p.origin_call AND p.patient_no=%s
                        AND %s > now() AT TIME ZONE 'Asia/Kolkata' RETURNING b.ref""",
                        (new,ref,old,patient,new)).fetchone()
            except psycopg.errors.UniqueViolation:
                updated = None
            db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s", (turn.call_id,))
            if not updated:
                return "That offer is no longer available. I did not change your appointment. Say reschedule to check again."
            db.execute("INSERT INTO appointment_changes VALUES (%s,%s,%s,%s,%s)", (turn.call_id,turn.turn_id,ref,old,new))
            return f"Your appointment has been rescheduled to {spoken(new)}. Your reference is {ref}."
        if ref and words in {"no","no thanks","cancel","never mind"}:
            db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s", (turn.call_id,))
            return "I have cleared the offer. Your original appointment is unchanged."
        if not request:
            if words in CONFIRM:
                return "There is no pending change to confirm."
            if scope=="view" and not re.search(r"\b(bring|carry|paperwork|documents|check in)\b",words):
                return "Your access allows appointment viewing only."
            return None
    booking = db.execute("""SELECT b.ref,b.starts FROM bookings b JOIN demo_patients p ON b.call_id=p.origin_call
        WHERE p.patient_no=%s AND b.starts > now() AT TIME ZONE 'Asia/Kolkata'""", (patient,)).fetchone()
    if not booking:
        return prefix + "There is no upcoming appointment to reschedule."
    ref, old = booking
    if scope=="view":
        return prefix + f"Your authorized appointment is {spoken(old)}. You have view only access."
    ensure_slots(db)
    slot = db.execute("""SELECT starts FROM slots s WHERE starts > now() AT TIME ZONE 'Asia/Kolkata'
        AND extract(isodow from starts)<6
        AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.starts=s.starts)
        ORDER BY (starts > %s) DESC, starts LIMIT 1""", (old,)).fetchone()
    if not slot:
        return prefix + "There is no other available slot. Your original appointment is unchanged."
    db.execute("UPDATE return_sessions SET target_ref=%s,old_slot=%s,new_slot=%s WHERE call_id=%s",
               (ref,old,slot[0],turn.call_id))
    return prefix + f"Your current appointment is {spoken(old)}. I can move it to {spoken(slot[0])}. Say yes confirm to reschedule."
