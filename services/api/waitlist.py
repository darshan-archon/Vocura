"""Appointment inventory shared by the web, voice and offer delivery worker."""
import logging
import re
from datetime import date
from uuid import uuid4

import psycopg

import audit
import hospital_link
import natural
import spoken_time
from notifications import notify_booking


class BookingUnknown(Exception):
    """A booking write raised, so its outcome is unknown; the caller's transaction rolls back."""

    def __init__(self, op, call_id, kind, key=None, clinic=None, slot=None):
        super().__init__(f"{kind} {op}")
        self.op, self.call_id, self.kind = op, call_id, kind
        self.key, self.clinic, self.slot = key, clinic, slot      # a new booking only: what the hospital was asked for


# A booking that got no answer (call_events u) and that nothing later on the call has settled.
OPEN_QUESTION = """u.data ? 'key' AND NOT EXISTS (SELECT 1 FROM call_events e WHERE e.call_id=u.call_id AND e.seq>u.seq
    AND e.kind IN ('booking.succeeded','booking.reconciled','booking.not_made'))"""


def unsettled(db, call):
    """{"key", "clinic", "slot"} of this call's booking that got no answer, or None."""
    row = db.execute(f"SELECT u.data FROM call_events u WHERE u.call_id=%s AND u.kind='booking.unknown' AND {OPEN_QUESTION} ORDER BY u.seq DESC LIMIT 1",
                     (call,)).fetchone()
    return row and row[0]

MATCH = """s.clinic=%s AND (%s::date IS NULL OR s.starts::date=%s)
    AND (%s='any' OR (%s='morning')=(s.starts::time<time '12:00'))
    AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'"""


def ensure_slots(db):
    db.execute("""INSERT INTO slots(starts,clinic) SELECT day+hour,c.id FROM clinics c
        CROSS JOIN generate_series(1,30) n CROSS JOIN unnest(c.hours) hour
        CROSS JOIN LATERAL (SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date+n AS day) d
        WHERE extract(isodow from day)<6 ORDER BY 1 ON CONFLICT DO NOTHING""")


def refresh(db):
    if hospital_link.connected() and not db.execute("SELECT 1 FROM appointment_waitlist LIMIT 1").fetchone():
        return      # this list belongs to the built-in demo schedule; a hospital's waiting list is day_wait
    # Serialize allocation with every booking or rescheduling claim in this small demo.
    db.execute("LOCK TABLE appointment_waitlist IN SHARE ROW EXCLUSIVE MODE")
    db.execute("""DELETE FROM appointment_waitlist w WHERE
        EXISTS(SELECT 1 FROM demo_patients p JOIN bookings b ON b.call_id=p.origin_call
               WHERE p.patient_no=w.patient)
        OR w.day < (now() AT TIME ZONE 'Asia/Kolkata')::date
        OR w.expires<=clock_timestamp()
        OR (w.starts IS NOT NULL AND NOT EXISTS(SELECT 1 FROM schedulable_slots s
            WHERE s.clinic=w.clinic AND s.starts=w.starts AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'))""")
    rows = db.execute("""SELECT id,clinic,day,period,excluded FROM appointment_waitlist
        WHERE starts IS NULL ORDER BY id""").fetchall()
    if rows:
        ensure_slots(db)
    for entry, clinic, day, period, excluded in rows:
        slots = choices(db, clinic, day, period, limit=1, excluded=excluded)
        if slots:
            db.execute("""UPDATE appointment_waitlist SET starts=%s, expires=least(
                clock_timestamp()+interval '15 minutes', %s AT TIME ZONE 'Asia/Kolkata') WHERE id=%s""",
                (slots[0], slots[0], entry))


def choices(db, clinic, day, period, limit=3, excluded=()):
    rows = db.execute("SELECT s.starts FROM schedulable_slots s WHERE "+MATCH+"""
        AND NOT EXISTS(SELECT 1 FROM bookings b WHERE b.clinic=s.clinic AND b.starts=s.starts AND b.cancelled_at IS NULL)
        AND NOT EXISTS(SELECT 1 FROM appointment_waitlist w WHERE w.clinic=s.clinic AND w.starts=s.starts)
        AND NOT (s.starts=ANY(%s::timestamp[]))
        ORDER BY s.starts LIMIT %s""", (clinic, day, day, period, period, list(excluded), limit)).fetchall()
    return [row[0] for row in rows]


# A hold lasts as long as its caller is deciding: the time is still on offer to them (or proposed as the new time of
# their visit) on a call that is open, or the turn that took it has not been stored yet. Hanging up, saying no, asking
# for another time and three minutes of nothing all end it, without anything having to remember to let go.
DECIDING = """EXISTS (SELECT 1 FROM calls c WHERE c.id=h.call_id AND c.closed_at IS NULL AND (
    c.offered=h.starts AND c.clinic=h.clinic AND c.offer_expires_at>clock_timestamp()
    OR EXISTS (SELECT 1 FROM hospital_sessions s JOIN slots t ON t.his_id=s.new_slot WHERE s.call_id=c.id AND s.stage='move'
               AND t.clinic=h.clinic AND t.starts=h.starts AND s.updated_at>clock_timestamp()-interval '3 minutes')
    OR h.claimed_at>clock_timestamp()-interval '15 seconds'
       AND NOT EXISTS (SELECT 1 FROM turns t WHERE t.call_id=c.id AND t.at>h.claimed_at)))"""


def held(db, call, clinic):
    """The times with this doctor that other callers are deciding on now."""
    return [row[0] for row in db.execute(f"""SELECT h.starts FROM slot_holds h WHERE h.clinic=%s AND h.call_id<>%s AND {DECIDING}
        UNION SELECT offered FROM calls WHERE clinic=%s AND id<>%s AND offered IS NOT NULL
        AND offer_expires_at>clock_timestamp() AND closed_at IS NULL""", (clinic, call, clinic, call))]


def claim(call, clinic, starts):
    """Keep one time for this caller; False when another caller has it. Two callers can ask in the same instant, before
    either turn is stored, so this is settled at once on its own connection: the primary key lets exactly one through."""
    # An early speech draft rolls back its own transaction, but this
    # separate connection would leave a real hold behind.
    if hospital_link.rehearsing.get():
        raise hospital_link.Rehearsal
    try:
        with psycopg.connect(autocommit=True, connect_timeout=2) as own:
            own.execute("SET lock_timeout='2s'")
            return bool(own.execute(f"""INSERT INTO slot_holds AS h (clinic, starts, call_id) VALUES (%s,%s,%s)
                ON CONFLICT (clinic, starts) DO UPDATE SET call_id=excluded.call_id, claimed_at=clock_timestamp()
                WHERE h.call_id=excluded.call_id OR NOT {DECIDING} RETURNING 1""", (clinic, starts, call)).fetchone())
    except psycopg.Error as exc:
        logging.warning("A time could not be kept for a caller: %s", type(exc).__name__)
        return True         # offered all the same: the booking itself still lets only one patient have it


def secure(call, clinic, slots):
    """`slots` from the first one that can be kept for this caller; [] when others are deciding on every one."""
    return next((slots[i:] for i, slot in enumerate(slots) if claim(call, clinic, slot)), [])


def to_offer(db, call, clinic, day, period, limit=3, excluded=()):
    """The times this caller can be offered: free, and nobody else is deciding on them. When others are deciding on every
    time the doctor has left, they are offered all the same and the first yes gets one."""
    others = held(db, call, clinic)
    if hospital_link.connected():
        # A free doctor can still be a bad suggestion for this particular
        # patient. Keep known conflicts out of both the offer and its fallback.
        busy = db.execute("""SELECT b.starts FROM calls c JOIN bookings b ON b.his_patient=c.his_patient
            WHERE c.id=%s AND NOT c.identity_disputed AND b.cancelled_at IS NULL
            AND b.starts >= (now() AT TIME ZONE 'Asia/Kolkata')""", (call,)).fetchall()
        excluded = [*excluded, *(start for (start,) in busy)]
    found = choices(db, clinic, day, period, limit, [*excluded, *others])
    if found or not others or day or period != "any":
        return found
    return choices(db, clinic, day, period, limit, excluded)


EVENING = re.compile(r"\bevenings?\b|\bshaam\b|\bafter work\b|शाम", re.I)


def want(db, call, text):
    """Keep the clock time the caller names ("at 4 pm", "after 11"). A new "in the morning" without one lets it go.
    "In the evening" is kept as from 4 pm: the schedule only knows morning and afternoon, so evening began at noon."""
    asked = spoken_time.clock(text)
    if asked:
        db.execute("UPDATE calls SET wanted_time=%s WHERE id=%s", (spoken_time.note(asked), call))
    elif period := natural.when(text, date.today())[1]:
        evening = period == "afternoon" and EVENING.search(natural.set_aside(text)[0])
        db.execute("UPDATE calls SET wanted_time=%s WHERE id=%s",
                   (spoken_time.note((spoken_time.FROM_EVENING, "after")) if evening else None, call))
    return asked


def wanted(db, call):
    row = db.execute("SELECT wanted_time FROM calls WHERE id=%s", (call,)).fetchone()
    return spoken_time.read_note(row and row[0])


def keep(db, call, clinic, day, period, limit=3):
    """The times to offer now, the first of them kept for this caller: the clock time they asked for or the nearest."""
    clock = wanted(db, call)
    for _ in range(4):
        slots = spoken_time.near(to_offer(db, call, clinic, day, period, 400 if clock else limit), clock, limit)
        mine = secure(call, clinic, slots)
        if mine:
            # one went to someone else in this instant: fill the list up again behind the one that is kept
            return mine if clock or len(mine) == len(slots) else [mine[0], *[s for s in to_offer(db, call, clinic, day, period, limit + 1)
                                                                   if s > mine[0]]][:limit]
        if not slots:
            return []
    return slots


def same_day_elsewhere(db, call, clinic, day, period="any"):
    """What there still is on `day`, for a caller to whom the day matters more: this doctor at another time of day, or
    another doctor of the same department."""
    if period != "any" and to_offer(db, call, clinic, day, "any", 1):
        doctor = db.execute("SELECT clinician FROM clinics WHERE id=%s", (clinic,)).fetchone()[0]
        return f"If you prefer {day.strftime('%A %B %d')}, {doctor} is free in the {'afternoon' if period == 'morning' else 'morning'}. "
    for other, name in db.execute("""SELECT o.id, o.clinician FROM clinics o JOIN clinics k ON k.department=o.department
            WHERE k.id=%s AND o.id<>k.id AND o.active AND o.source=k.source ORDER BY o.his_doctor""", (clinic,)).fetchall():
        want = wanted(db, call)
        if any(spoken_time.meets(s, want) for s in to_offer(db, call, other, day, period, 100 if want else 1)):
            return f"If you prefer {day.strftime('%A %B %d')}, {name} is free then. "
    return ""


def entry(db, patient):
    return db.execute("""SELECT w.id,w.starts,w.expires,c.department,c.clinician FROM appointment_waitlist w
        JOIN clinics c ON c.id=w.clinic WHERE patient=%s""", (patient,)).fetchone()


def enroll(db, patient, clinic, day, period, excluded, visit_type=None):
    db.execute("""INSERT INTO appointment_waitlist(patient,clinic,day,period,excluded,visit_type)
        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(patient) DO NOTHING""", (patient, clinic, day, period, excluded, visit_type))
    refresh(db)


def perform(db, write):
    """The single booking-write boundary: confirm, waitlist accept, reschedule and the registry API all run
    their SQL through here. Tests patch it to raise before the write, or to run it and then raise (a
    timeout before commit); nothing is committed in either case."""
    return write()


def attempt(db, op, call_id, kind, slot, write, error="slot unavailable"):
    """Run one booking write as a recorded attempt inside the caller's transaction.

    The pending row goes in first and is settled to succeeded/failed with the write, so it commits or rolls
    back together with the booking and the stored turn reply. Audit events come after the write (late) so the
    booking-feed lock is not taken before the write's own trigger. Returns the booking reference or None."""
    op = op or uuid4()
    db.execute("""INSERT INTO booking_attempts(turn_id,call_id,kind,slot,status)
        VALUES (%s,%s,%s,%s::timestamp AT TIME ZONE 'Asia/Kolkata','pending')
        ON CONFLICT(call_id,(coalesce(turn_id,op_id))) DO UPDATE SET
        kind=excluded.kind,slot=excluded.slot,status='pending',ref=NULL,error=NULL,updated_at=clock_timestamp()""",
        (op, call_id, kind, slot))
    try:
        ref = perform(db, write)
    except Exception as exc:
        raise BookingUnknown(op, call_id, kind) from exc
    status = "succeeded" if ref else "failed"
    db.execute("UPDATE booking_attempts SET status=%s,ref=%s,error=%s,updated_at=clock_timestamp() WHERE call_id=%s AND coalesce(turn_id,op_id)=%s",
               (status, ref, None if ref else error, call_id, op))
    data = dict(op=str(op), operation=kind, slot=str(slot))
    audit.record(db, call_id, "booking.pending", **data)
    audit.record(db, call_id, "booking." + status, **data, **({"ref": ref} if ref else {"reason": error}))
    return ref


def notify(db, op, call_id, operation, ref, slot, message):
    """Queue the confirmation and reminder in the booking's own transaction: they exist only if the booking
    commits, and a failure writing them rolls the whole attempt back (surfaced as an unknown outcome)."""
    try:
        notify_booking(db, ref, slot, message)
    except Exception as exc:
        raise BookingUnknown(op, call_id, operation) from exc
    audit.record(db, call_id, "notification.queued", ref=ref, message=message)


def book(db, owner, slot, offer_id=None, visit_type=None, op=None, call=None, kind="book", clinic=None):
    """Book `slot` in `clinic`, or in the clinic of waitlist offer `offer_id`. A time alone is not a slot."""
    if clinic is None and offer_id is None:
        raise ValueError("a booking needs its clinic or a waitlist offer")
    reference, why = "V-" + uuid4().hex[:10].upper(), []

    def insert():
        # Asked for again after no answer, the time may look taken because the first request did go through: the hospital says.
        row = db.execute(f"""INSERT INTO bookings(ref,call_id,his_patient,his_name,clinic,starts,visit_type)
            SELECT %s,%s,(SELECT his_patient FROM calls WHERE id=%s),(SELECT split_part(name,' ',1) FROM hospital_sessions WHERE call_id=%s),
            s.clinic,s.starts,coalesce((SELECT visit_type FROM appointment_waitlist WHERE id=%s),%s)
            FROM {"slots" if key != str(op) else "schedulable_slots"} s WHERE s.starts=%s
            AND s.clinic=coalesce(%s,(SELECT clinic FROM appointment_waitlist WHERE id=%s))
            AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'
            AND s.starts < (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date + 22
            AND (NOT EXISTS(SELECT 1 FROM appointment_waitlist WHERE clinic=s.clinic AND starts=s.starts) AND %s::bigint IS NULL
              OR EXISTS(SELECT 1 FROM appointment_waitlist w JOIN demo_patients p ON p.patient_no=w.patient
                  WHERE w.clinic=s.clinic AND w.starts=s.starts AND w.id=%s AND p.origin_call=%s AND w.expires>clock_timestamp()))
            ON CONFLICT DO NOTHING RETURNING ref, clinic, (SELECT source FROM clinics WHERE id=bookings.clinic)""",
            (reference, owner, call or owner, call or owner, offer_id, visit_type, slot, clinic, offer_id, offer_id, offer_id, owner)).fetchone()
        return row

    def write():
        # A hospital doctor's slot is booked in the hospital system first, inside a savepoint with the local row:
        # a refusal there undoes the local row, and no answer at all makes the whole turn's outcome unknown.
        try:
            with db.transaction():
                row = insert()
                if row and row[2] == "hospital":
                    hospital_link.book(db, row[0], key, call or owner)
                return row and row[0]
        except hospital_link.Refused as refused:
            hospital_link.refused(db, clinic, slot, refused.error)
            why.append(refused.error)
        except hospital_link.Disabled:
            hospital_link.mark_off(db)
        except hospital_link.NotSent:           # it never left here, so nothing is unknown: it was not booked
            why.append(hospital_link.NOT_SENT)
        return None

    op = op or uuid4()
    # The same visit asked for again after no answer goes out under its first key: the hospital books it once at most.
    before = unsettled(db, call or owner) if kind == "book" else None
    key = before["key"] if before and (before["clinic"], before["slot"]) == (clinic, str(slot)) else str(op)
    try:
        saved = attempt(db, op, call or owner, kind, slot, write)
        if saved:
            db.execute("INSERT INTO events(ref) VALUES (%s)", (reference,))
            db.execute("UPDATE calls SET next_visit=NULL WHERE id=%s", (call or owner,))
            notify(db, op, call or owner, kind, reference, slot, "Confirmation")
    except BookingUnknown as lost:
        if kind == "book" and clinic:
            lost.key, lost.clinic, lost.slot = key, clinic, str(slot)
        raise
    if why:
        db.execute("UPDATE booking_attempts SET error=%s WHERE call_id=%s AND coalesce(turn_id,op_id)=%s", (why[0], call or owner, op))
    if saved:
        db.execute("""DELETE FROM appointment_waitlist w USING demo_patients p
            WHERE w.patient=p.patient_no AND p.origin_call=%s""", (owner,))
        return reference
    if not why and hospital_link.connected():
        # An earlier delivery of this same request may have booked it and lost the answer. The next sync then
        # shows the slot as taken, by this caller.
        return adopt(db, call or owner, op)


def matches_receipt(db, call, op, found, *, intent=None):
    """Never announce historical success as a current appointment. Compare the
    authenticated call, journal and current hospital tuple before ANY effects."""
    from control import gate
    if not isinstance(found, dict) or found.get("status") != "booked":
        return False
    event = intent if intent is not None else unsettled(db, call)
    if not event or event.get("key") != str(op) or not event.get("terms"):
        return False  # pre-upgrade unknowns need staff reconciliation
    row = db.execute("""SELECT c.his_patient, s.his_id, k.his_doctor, s.starts
        FROM calls c JOIN slots s ON s.clinic=%s AND s.starts=%s::timestamp
        JOIN clinics k ON k.id=s.clinic WHERE c.id=%s""", (event["clinic"],event["slot"],call)).fetchone()
    if not row or any(x is None for x in row):
        return False
    patient, slot, doctor, starts = row
    try:
        from datetime import datetime
        when = datetime.fromisoformat(found["starts"])
    except (TypeError, ValueError, KeyError):
        return False
    terms = gate.digest(call, "his-book", patient, op, event["clinic"], starts, slot, found.get("visit_type"))
    return (terms == event["terms"] and found.get("patient_id") == patient and found.get("slot_id") == slot
            and found.get("doctor_id") == doctor and starts == when and bool(found.get("id")) and bool(found.get("reference")))


def adopt(db, call, op, found=None):
    """A turn whose write timed out rolled back here, but the hospital may still have booked it. Look the
    appointment up by the turn's idempotency key and keep it, so the caller hears the real outcome."""
    try:
        found = found or hospital_link.find(op)
    except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused):
        return None
    if not matches_receipt(db, call, op, found):
        return None
    reference = "V-" + uuid4().hex[:10].upper()
    row = db.execute("""INSERT INTO bookings(ref,call_id,his_patient,his_name,clinic,starts,visit_type,his_appointment)
        SELECT %s,%s,%s,(SELECT split_part(s.name,' ',1) FROM hospital_sessions s JOIN calls k ON k.id=s.call_id
            WHERE k.id=%s AND k.his_patient=%s),c.id,%s::timestamp,%s,%s FROM clinics c WHERE c.his_doctor=%s
        ON CONFLICT DO NOTHING RETURNING ref, starts""",
        (reference, call, found["patient_id"], call, found["patient_id"], found["starts"], {"follow-up": "Follow-up", "referral": "referral"}.get(found["visit_type"]),
         found["id"], found["doctor_id"])).fetchone()
    if not row:
        kept = db.execute("""SELECT b.ref FROM bookings b JOIN clinics k ON k.id=b.clinic
            WHERE his_appointment=%s AND call_id=%s AND his_patient=%s AND k.his_doctor=%s
            AND starts=%s::timestamp AND cancelled_at IS NULL""",
            (found["id"], call, found["patient_id"], found["doctor_id"], found["starts"])).fetchone()
        return kept and kept[0]         # never another visit of the same call
    db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (found["slot_id"],))
    db.execute("UPDATE calls SET offered=NULL,slot_choices=NULL,offer_expires_at=NULL,next_visit=NULL WHERE id=%s", (call,))    # it is theirs, no longer an offer
    db.execute("""INSERT INTO booking_attempts(turn_id,call_id,kind,slot,status,ref)
        VALUES (%s,%s,'book',%s::timestamp AT TIME ZONE 'Asia/Kolkata','succeeded',%s)
        ON CONFLICT(call_id,(coalesce(turn_id,op_id))) DO UPDATE SET status='succeeded',ref=excluded.ref""",
               (op, call, row[1], reference))
    db.execute("INSERT INTO events(ref) VALUES (%s)", (reference,))
    notify_booking(db, reference, row[1], "Confirmation")
    audit.record(db, call, "booking.reconciled", op=str(op), ref=reference, hospital_appointment=found["reference"])
    return reference
