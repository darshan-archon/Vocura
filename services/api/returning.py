import re

import waitlist
from waitlist import ensure_slots
import psycopg
from identity import digest
from intake import CONFIRM, resume_intake
from notifications import read_inbox, reminder_status
from visits import ARRIVAL, QUEUE, FOLLOW_UP, VISIT_PURPOSES, callback_summary, request_callback, visit_turn
from record_status import read_status, requested_record


VISIT_REQUEST = re.compile(r"\b(cancel my appointment|queue|bill|billing|report status|follow up|reminder status)\b")

VERIFY = "Please say your patient number, followed by your six digit return code, one digit at a time."
RESUME = re.compile(r"\b(?:resume|continue|finish|pick up) (?:my |the |unfinished |saved )*(?:intake|registration)\b")
INBOX = re.compile(r"\b(?:inbox|(?:my |appointment )(?:messages|reminders|confirmations))\b")
DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))


def spoken(slot):
    return slot.strftime("%A %B %d at %I:%M %p") + " India time"


def offer_cancellation(db, call_id, patient, actor, scope):
    if actor != "patient" or scope != "visit":
        return "This request requires patient visit management permission. Please say speak to staff."
    row = db.execute("""SELECT b.ref,b.starts FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id
        WHERE p.patient_no=%s AND b.starts>now() AT TIME ZONE 'Asia/Kolkata'
        AND NOT EXISTS(SELECT 1 FROM visits WHERE ref=b.ref)""", (patient,)).fetchone()
    reference, starts = row or (None,None)
    db.execute("""UPDATE return_sessions SET purpose='visitdesk',pending_cancel=%s,old_slot=%s,
        target_ref=NULL,new_slot=NULL WHERE call_id=%s""", (reference,starts,call_id))
    if not row:
        return "There is no upcoming visit to cancel."
    return CANCEL_QUESTION.format(spoken(starts))


CANCEL_QUESTION = "Cancel your visit on {}? Say yes confirm to cancel."


def pending_question(db, call_id):
    """The cancellation this caller was asked about, to be asked again, or None."""
    row = db.execute("SELECT old_slot FROM return_sessions WHERE call_id=%s AND pending_cancel IS NOT NULL", (call_id,)).fetchone()
    return row and row[0] and CANCEL_QUESTION.format(spoken(row[0]))


def return_turn(db, turn, words):
    request = re.search(r"\b(reschedule|re schedule|returning patient|proxy|move my appointment|change my appointment|check my appointment)\b", words)
    resume = RESUME.search(words)
    inbox = INBOX.search(words)
    record = requested_record(words)
    visit_purpose = "arrival" if ARRIVAL.search(words) else "queue" if QUEUE.search(words) else None
    if FOLLOW_UP.search(words):
        visit_purpose = "followup"
    if "reminder status" in words and not visit_purpose:
        visit_purpose = "reminder"
    session = db.execute("SELECT access_id,failures,target_ref,old_slot,new_slot,purpose,patient_no FROM return_sessions WHERE call_id=%s",
                         (turn.call_id,)).fetchone()
    if not session:
        if not request and not resume and not inbox and not visit_purpose and not record and not VISIT_REQUEST.search(words):
            return None
        if resume and db.execute("""SELECT 1 FROM intake WHERE call_id=%s
            UNION ALL SELECT 1 FROM demo_patients WHERE origin_call=%s""", (turn.call_id,turn.call_id)).fetchone():
            return "To recover a saved intake, start a new call and say resume my intake."
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        purpose = ("cancel" if words == "cancel my appointment" else None) or record or visit_purpose or ("intake" if resume else "inbox" if inbox else "visitdesk" if VISIT_REQUEST.search(words) else "appointment")
        db.execute("INSERT INTO return_sessions(call_id,purpose) VALUES (%s,%s)", (turn.call_id, purpose))
        return VERIFY
    access_id, failures, ref, old, new, purpose, bound_patient = session
    access = db.execute("""SELECT patient_no,actor,scope FROM caller_access WHERE id=%s
        AND used_by=%s AND NOT revoked AND expires_at>clock_timestamp() FOR UPDATE""",(access_id,turn.call_id)).fetchone()
    if access is None:
        if failures >= 3:
            return "Verification is locked for this call. Please say speak to staff."
        digits = "".join(DIGITS.get(w, w if w.isdigit() else "") for w in words.split())
        number, code = digits[:-6], digits[-6:]
        identity = None
        if number.isascii() and number.isdecimal() and len(number) <= 12 and len(code) == 6:
            if purpose == "intake":
                # Use the same draft-before-patient lock order as staff issuance and registration.
                db.execute("""SELECT i.call_id FROM intake i JOIN demo_patients p ON p.origin_call=i.call_id
                    WHERE p.patient_no=%s FOR UPDATE OF i""", (int(number),))
            candidate = db.execute("SELECT patient_no FROM demo_patients WHERE patient_no=%s FOR UPDATE", (int(number),)).fetchone()
            if candidate and (bound_patient is None or candidate[0] == bound_patient):
                recent = db.execute("SELECT failures FROM demo_verification_limits WHERE patient_no=%s AND expires_at>now()", candidate).fetchone()
                if not recent or recent[0] < 3:
                    scopes = ["view", "reschedule"]
                    if purpose == "intake":
                        scopes = ["intake"]
                    elif purpose in VISIT_PURPOSES or purpose in {"visitdesk","cancel","reminder"}:
                        scopes = ["visit"]
                    elif purpose in {"billing","report"}:
                        scopes = ["status","visit"]
                    grant = db.execute("""UPDATE caller_access SET used_by=%s WHERE patient_no=%s AND digest=%s
                        AND used_by IS NULL AND NOT revoked AND expires_at>clock_timestamp()
                        AND scope=ANY(%s) AND (%s<>'inbox' OR actor='patient')
                        RETURNING id,actor,scope""", (turn.call_id,candidate[0],digest(candidate[0],code),
                        scopes,purpose)).fetchone()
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
            return "I could not verify those details. " + VERIFY if failures < 2 else "Verification is locked for this call. Please say speak to staff."
        patient = identity[0]
        access_id, actor, scope = grant
        db.execute("""UPDATE return_sessions SET patient_no=%s,access_id=%s,
            pending_cancel=NULL,target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s""", (patient,access_id,turn.call_id))
        prefix = "Proxy verified. " if actor=="proxy" else "Identity verified. "
        if purpose == "reminder" and actor == "patient" and scope == "visit":
            db.execute("UPDATE return_sessions SET purpose='visitdesk' WHERE call_id=%s", (turn.call_id,))
            return prefix + reminder_status(db, patient)
        if purpose == "cancel":
            return prefix + offer_cancellation(db, turn.call_id, patient, actor, scope)
        if scope == "intake":
            return resume_intake(db, turn.call_id, patient, True)
        if purpose == "inbox":
            return prefix + read_inbox(db, patient)
        if scope == "visit" and purpose in {"billing","report","visitdesk"}:
            db.execute("UPDATE return_sessions SET purpose='visitdesk' WHERE call_id=%s",(turn.call_id,))
            if purpose in {"billing","report"} and actor=="patient":
                return prefix+"Patient visit access is active. "+read_status(db,patient,purpose)
            return prefix+"Patient visit access is active. Ask about your queue, bill, report status, reminder, cancellation or follow-up."
        if scope == "visit":
            return prefix + visit_turn(db, patient, turn.call_id, purpose, "")
        if scope == "status":
            return prefix + read_status(db, patient, purpose)
        if scope=="reschedule":
            saved = db.execute("""SELECT r.call_id,r.target_ref,r.old_slot,r.new_slot,r.offer_valid_until
                FROM return_sessions r JOIN caller_access old ON old.id=r.access_id
                JOIN caller_access fresh ON fresh.id=%s JOIN calls c ON c.id=r.call_id
                JOIN bookings b ON b.ref=r.target_ref AND b.starts=r.old_slot
                JOIN schedulable_slots slot ON slot.clinic=b.clinic AND slot.starts=r.new_slot
                WHERE r.call_id<>%s AND r.patient_no=%s AND NOT c.paused
                AND old.actor=fresh.actor AND old.identity_record=fresh.identity_record
                AND old.consent_id IS NOT DISTINCT FROM fresh.consent_id AND NOT old.revoked
                AND r.offer_valid_until>now() AND r.new_slot>now() AT TIME ZONE 'Asia/Kolkata'
                AND NOT EXISTS(SELECT 1 FROM bookings taken WHERE taken.clinic=b.clinic AND taken.starts=r.new_slot AND taken.cancelled_at IS NULL)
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
            if words in {"yes","yes please"} and scope=="visit" and actor=="patient":
                return "Say yes confirm to cancel."
            db.execute("UPDATE return_sessions SET pending_cancel=NULL,old_slot=NULL WHERE call_id=%s",(turn.call_id,))
            if words in CONFIRM | {"yes confirm to cancel", "confirm to cancel"} and scope=="visit" and actor=="patient":
                from control import gate
                if gate.refused(db, turn, "cancel", gate.digest(turn.call_id, "cancel", "local", pending, old)):
                    return offer_cancellation(db, turn.call_id, patient, actor, scope)
                waitlist.refresh(db)
                saved = db.execute("""UPDATE bookings b SET cancelled_at=now(),starts=NULL FROM demo_patients p
                    WHERE b.ref=%s AND b.call_id=p.origin_call AND p.patient_no=%s AND b.starts=%s AND b.starts>now() AT TIME ZONE 'Asia/Kolkata' AND NOT EXISTS(SELECT 1 FROM visits WHERE ref=b.ref)
                    RETURNING b.ref""",(pending,patient,old)).fetchone()
                if saved:
                    db.execute("UPDATE visit_messages SET current=false WHERE ref=%s",(pending,))
                gate.settled(db, turn.call_id, "confirmed" if saved else "rejected")
                return "Your appointment has been cancelled." if saved else "That visit is no longer available at the time you heard. Please check your appointment again."
            if words in {"no","no thanks","cancel","never mind"}:
                return "Your visit is unchanged."
        if words == "cancel my appointment":
            return offer_cancellation(db, turn.call_id, patient, actor, scope)
        if scope == "visit" and actor == "patient" and visit_purpose == "reminder":
            return reminder_status(db, patient)
        if scope == "visit" and purpose == "visitdesk" and VISIT_REQUEST.search(words):
            if scope!="visit" or actor!="patient":
                return "This request requires patient visit management permission. Please say speak to staff."
            data = db.execute("""SELECT b.ref,b.starts,b.cancelled_at,v.queue_status,v.billing_status,v.report_status
                FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id LEFT JOIN visit_status v USING(ref)
                WHERE p.patient_no=%s""",(patient,)).fetchone()
            if not data or data[2]:
                return "There is no active visit."
            reference, visit_time, _, queue, bill, report = data
            db.execute("UPDATE return_sessions SET target_ref=NULL,new_slot=NULL,old_slot=NULL WHERE call_id=%s",(turn.call_id,))
            if "follow up" in words:
                if db.execute("SELECT 1 FROM visits WHERE ref=%s", (reference,)).fetchone():
                    return visit_turn(db, patient, turn.call_id, "followup", words)
                if words != "follow up":
                    return "Post-visit follow-up opens when staff mark the visit completed."
                if not request_callback(db,reference):
                    return "I cannot arrange this right now. Please say speak to staff."
                summary = callback_summary(db,reference)
                if summary!="Requested":
                    return "Your callback was handled. Outcome: "+summary+"."
                return "Your follow-up request is recorded for staff."
            if record:
                return read_status(db,patient,record)
            return queue or "Staff have not recorded that status yet."
        if scope == "intake":
            return resume_intake(db, turn.call_id, patient, False)
        if scope == "status":
            if record:
                return read_status(db, patient, record)
            return "You can ask for billing or report status, or say speak to staff."
        if record and scope=="visit" and actor=="patient":
            return read_status(db,patient,record)
        if record:
            return "Start a new call with a billing and report status code for this request."
        if scope == "visit":
            return visit_turn(db, patient, turn.call_id, purpose, words)
        if visit_purpose:
            return "Ask reception for a visit code, then start a new call for check-in or queue status."
        if inbox:
            if actor != "patient":
                return "Your access does not include the patient inbox."
            return read_inbox(db, patient)
        if purpose == "inbox":
            return "Say read my messages to hear your appointment inbox, or speak to staff."
        if resume:
            return "Start a new call with an intake recovery code to continue registration."
        if scope=="view" and (re.search(r"\b(reschedule|re schedule|move|change)\b",words) or words in CONFIRM):
            return "Your access allows appointment viewing only. Say speak to staff to request a change."
        if ref and words in CONFIRM:
            from control import gate
            if gate.refused(db, turn, "move", gate.digest(turn.call_id, "move", "local", ref, old, new)):
                return f"I offered {spoken(new)}. Say yes confirm to reschedule."
            waitlist.refresh(db)
            db.execute("SELECT ref FROM bookings WHERE ref=%s FOR UPDATE", (ref,))
            if db.execute("SELECT 1 FROM visits WHERE ref=%s", (ref,)).fetchone():
                db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s", (turn.call_id,))
                return "This visit has already checked in. Please speak to staff about changes."
            def write():
                try:
                    with db.transaction():
                        row = db.execute("""UPDATE bookings b SET starts=%s FROM demo_patients p
                            WHERE b.ref=%s AND b.starts=%s AND b.call_id=p.origin_call AND p.patient_no=%s
                            AND %s > now() AT TIME ZONE 'Asia/Kolkata'
                            AND %s IN (SELECT starts FROM schedulable_slots WHERE clinic=b.clinic
                                       EXCEPT SELECT starts FROM appointment_waitlist WHERE clinic=b.clinic)
                            AND EXISTS (SELECT 1 FROM return_sessions WHERE call_id=%s AND offer_valid_until>now())
                            RETURNING b.ref""",
                            (new,ref,old,patient,new,new,turn.call_id)).fetchone()
                except psycopg.errors.UniqueViolation:
                    return None
                return row and row[0]
            updated = waitlist.attempt(db, turn.turn_id, turn.call_id, "reschedule", new, write, "offer unavailable")
            gate.settled(db, turn.call_id, "confirmed" if updated else "rejected")
            db.execute("UPDATE return_sessions SET target_ref=NULL,old_slot=NULL,new_slot=NULL WHERE call_id=%s", (turn.call_id,))
            if not updated:
                return "That offer is no longer available. I did not change your appointment. Say reschedule to check again."
            db.execute("INSERT INTO appointment_changes(call_id,turn_id,ref,old_slot,new_slot) VALUES (%s,%s,%s,%s,%s)", (turn.call_id,turn.turn_id,ref,old,new))
            waitlist.notify(db, turn.turn_id, turn.call_id, "reschedule", ref, new, "Time changed")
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
                # A repeated confirmation after a lost response repeats the committed change, never a second one.
                done = db.execute("""SELECT c.ref,c.new_slot FROM appointment_changes c JOIN bookings b ON b.ref=c.ref AND b.starts=c.new_slot
                    WHERE c.call_id=%s ORDER BY c.changed_at DESC LIMIT 1""", (turn.call_id,)).fetchone()
                if done:
                    return f"Your appointment has been rescheduled to {spoken(done[1])}. Your reference is {done[0]}."
                return "There is no pending change to confirm."
            if scope=="view" and not re.search(r"\b(bring|carry|paperwork|documents|check in)\b",words):
                return "Your access allows appointment viewing only."
            return None
    booking = db.execute("""SELECT b.ref,b.starts,b.clinic FROM bookings b JOIN demo_patients p ON b.call_id=p.origin_call
        WHERE p.patient_no=%s AND b.starts > now() AT TIME ZONE 'Asia/Kolkata'""", (patient,)).fetchone()
    if not booking:
        return prefix + "There is no upcoming appointment to reschedule."
    ref, old, clinic = booking
    if scope=="visit":
        return prefix+"Patient visit access is active. Ask about your queue, bill, report status, reminder, cancellation or follow-up."
    if scope=="view":
        return prefix + f"Your authorized appointment is {spoken(old)}. You have view only access."
    if db.execute("SELECT 1 FROM visits WHERE ref=%s", (ref,)).fetchone():
        return prefix + "This visit has already checked in. Please speak to staff about changes."
    waitlist.refresh(db)
    ensure_slots(db)
    slot = db.execute("""SELECT starts FROM schedulable_slots s WHERE clinic=%s AND starts > now() AT TIME ZONE 'Asia/Kolkata'
        AND extract(isodow from starts)<6
        AND NOT EXISTS (SELECT 1 FROM appointment_waitlist w WHERE w.clinic=s.clinic AND w.starts=s.starts)
        AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.clinic=s.clinic AND b.starts=s.starts AND b.cancelled_at IS NULL)
        ORDER BY (starts > %s) DESC, starts LIMIT 1""", (clinic,old)).fetchone()
    if not slot:
        return prefix + "There is no other available slot. Your original appointment is unchanged."
    db.execute("UPDATE return_sessions SET offer_valid_until=now()+interval '3 minutes',target_ref=%s,old_slot=%s,new_slot=%s WHERE call_id=%s",
               (ref,old,slot[0],turn.call_id))
    return prefix + f"Your current appointment is {spoken(old)}. I can move it to {spoken(slot[0])}. Say yes confirm to reschedule."
