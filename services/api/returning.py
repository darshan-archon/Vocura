import re

import psycopg
from identity import digest


VISIT_REQUEST = re.compile(r"\b(cancel my appointment|queue|bill|billing|report status|follow up|reminder status)\b")

VERIFY = "Please say your demo patient number, followed by your six digit return code, one digit at a time."
CONFIRM = {"yes confirm", "confirm", "yes i confirm", "yes please confirm"}
DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))


def spoken(slot):
    return slot.strftime("%A %B %d at %I:%M %p") + " India time"


def ensure_slots(db):
    db.execute("""INSERT INTO slots(starts,clinic) SELECT day+hour,c.id FROM clinics c
        CROSS JOIN generate_series(1,30) n CROSS JOIN unnest(c.hours) hour
        CROSS JOIN LATERAL (SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date+n AS day) d
        WHERE extract(isodow from day)<6 ORDER BY 1 ON CONFLICT DO NOTHING""")


def return_turn(db, turn, words):
    request = re.search(r"\b(reschedule|re schedule|returning patient|proxy|move my appointment|change my appointment|check my appointment)\b", words)
    session = db.execute("SELECT access_id,failures,target_ref,old_slot,new_slot FROM return_sessions WHERE call_id=%s",
                         (turn.call_id,)).fetchone()
    if not session:
        if not request and not VISIT_REQUEST.search(words):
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
            pending_cancel=NULL,target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s""", (patient,access_id,turn.call_id))
        prefix = "Proxy verified. " if actor=="proxy" else "Identity verified. "
        if scope=="reschedule":
            saved = db.execute("""SELECT r.call_id,r.target_ref,r.old_slot,r.new_slot,r.offer_valid_until
                FROM return_sessions r JOIN caller_access old ON old.id=r.access_id
                JOIN caller_access fresh ON fresh.id=%s JOIN calls c ON c.id=r.call_id
                JOIN bookings b ON b.ref=r.target_ref AND b.starts=r.old_slot
                JOIN schedulable_slots slot ON slot.starts=r.new_slot
                WHERE r.call_id<>%s AND r.patient_no=%s AND NOT c.paused
                AND old.actor=fresh.actor AND old.identity_record=fresh.identity_record
                AND old.consent_id IS NOT DISTINCT FROM fresh.consent_id AND NOT old.revoked
                AND r.offer_valid_until>now() AND r.new_slot>now() AT TIME ZONE 'Asia/Kolkata'
                AND NOT EXISTS(SELECT 1 FROM bookings taken WHERE taken.starts=r.new_slot)
                ORDER BY r.offer_valid_until DESC LIMIT 1 FOR UPDATE OF r""",
                (access_id,turn.call_id,patient)).fetchone()
            if saved:
                previous,reference,before,after,deadline=saved
                db.execute("UPDATE return_sessions SET target_ref=NULL,new_slot=NULL,old_slot=NULL WHERE call_id=%s",(previous,))
                db.execute("""UPDATE return_sessions SET target_ref=%s,old_slot=%s,new_slot=%s,offer_valid_until=%s
                    WHERE call_id=%s""",(reference,before,after,deadline,turn.call_id))
                return prefix+f"Your previous offer is still available. Move {spoken(before)} to {spoken(after)}? Say yes confirm to reschedule."

    else:
        patient, actor, scope = access
        prefix = ""
        pending = db.execute("SELECT pending_cancel FROM return_sessions WHERE call_id=%s",(turn.call_id,)).fetchone()[0]
        if pending:
            db.execute("UPDATE return_sessions SET pending_cancel=NULL WHERE call_id=%s",(turn.call_id,))
            if words in CONFIRM and scope=="visit" and actor=="patient":
                saved = db.execute("""UPDATE bookings b SET cancelled_at=now(),starts=NULL FROM demo_patients p
                    WHERE b.ref=%s AND b.call_id=p.origin_call AND p.patient_no=%s AND b.starts>now() AT TIME ZONE 'Asia/Kolkata'
                    RETURNING b.ref""",(pending,patient)).fetchone()
                return "Your appointment has been cancelled." if saved else "There is no upcoming visit to cancel."
            if words in {"no","no thanks","cancel","never mind"}:
                return "Your visit is unchanged."
        if VISIT_REQUEST.search(words):
            if scope!="visit" or actor!="patient":
                return "This request requires patient visit management permission. Please contact the front desk."
            data = db.execute("""SELECT b.ref,b.starts,b.cancelled_at,v.queue_status,v.billing_status,v.report_status
                FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id LEFT JOIN visit_status v USING(ref)
                WHERE p.patient_no=%s""",(patient,)).fetchone()
            if not data or data[2]:
                return "There is no active visit."
            reference, visit_time, _, queue, bill, report = data
            db.execute("UPDATE return_sessions SET target_ref=NULL,new_slot=NULL,old_slot=NULL WHERE call_id=%s",(turn.call_id,))
            if "cancel my appointment" in words:
                db.execute("UPDATE return_sessions SET pending_cancel=%s WHERE call_id=%s",(reference,turn.call_id))
                return f"Cancel your visit on {spoken(visit_time)}? Say yes confirm to cancel."
            if "follow up" in words:
                db.execute("INSERT INTO followups(ref) VALUES(%s) ON CONFLICT DO NOTHING",(reference,))
                return "Your follow-up request is recorded for staff."
            if "reminder" in words:
                row = db.execute("SELECT status FROM notice_outbox WHERE ref=%s AND kind='reminder' ORDER BY seq DESC LIMIT 1",(reference,)).fetchone()
                return "Your reminder status is " + (row[0] if row else "unavailable") + "."
            status = queue if "queue" in words else report if "report" in words else bill
            return status or "Staff have not recorded that status yet."
        if scope=="view" and (re.search(r"\b(reschedule|re schedule|move|change)\b",words) or words in CONFIRM):
            return "Your access allows appointment viewing only. Contact the front desk to request a change."
        if ref and words in CONFIRM:
            try:
                with db.transaction():
                    updated = db.execute("""UPDATE bookings b SET starts=%s FROM demo_patients p
                        WHERE b.ref=%s AND b.starts=%s AND b.call_id=p.origin_call AND p.patient_no=%s
                        AND %s > now() AT TIME ZONE 'Asia/Kolkata'
                        AND %s IN (SELECT starts FROM schedulable_slots)
                        AND EXISTS (SELECT 1 FROM return_sessions WHERE call_id=%s AND offer_valid_until>now())
                        RETURNING b.ref""",
                        (new,ref,old,patient,new,new,turn.call_id)).fetchone()
            except psycopg.errors.UniqueViolation:
                updated = None
            db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s", (turn.call_id,))
            if not updated:
                return "That offer is no longer available. I did not change your appointment. Say reschedule to check again."
            db.execute("INSERT INTO appointment_changes(call_id,turn_id,ref,old_slot,new_slot) VALUES (%s,%s,%s,%s,%s)", (turn.call_id,turn.turn_id,ref,old,new))
            return f"Your appointment has been rescheduled to {spoken(new)}. Your reference is {ref}."
        if ref and words in {"no","no thanks","cancel","never mind"}:
            db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s", (turn.call_id,))
            return "I have cleared the offer. Your original appointment is unchanged."
        if not request:
            if ref:
                if words in {"repeat","repeat the offer","what time","say that again"}:
                    return f"I offered {spoken(new)}. Say yes confirm to reschedule."
                db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s",(turn.call_id,))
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
    if scope=="visit":
        return prefix+"Patient visit access is active. Ask about your queue, bill, report status, reminder, cancellation or follow-up."
    if scope=="view":
        return prefix + f"Your authorized appointment is {spoken(old)}. You have view only access."
    ensure_slots(db)
    slot = db.execute("""SELECT starts FROM schedulable_slots s WHERE clinic=(SELECT clinic FROM slots WHERE starts=%s) AND starts > now() AT TIME ZONE 'Asia/Kolkata'
        AND extract(isodow from starts)<6
        AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.starts=s.starts)
        ORDER BY (starts > %s) DESC, starts LIMIT 1""", (old,old)).fetchone()
    if not slot:
        return prefix + "There is no other available slot. Your original appointment is unchanged."
    db.execute("UPDATE return_sessions SET offer_valid_until=now()+interval '3 minutes',target_ref=%s,old_slot=%s,new_slot=%s WHERE call_id=%s",
               (ref,old,slot[0],turn.call_id))
    return prefix + f"Your current appointment is {spoken(old)}. I can move it to {spoken(slot[0])}. Say yes confirm to reschedule."
