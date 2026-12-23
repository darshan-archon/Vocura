"""Appointment inventory shared by the web, voice and offer delivery worker."""
from uuid import uuid4

import audit
import hospital_link
from notifications import notify_booking


class BookingUnknown(Exception):
    """A booking write raised, so its outcome is unknown; the caller's transaction rolls back."""

    def __init__(self, op, call_id, kind):
        super().__init__(f"{kind} {op}")
        self.op, self.call_id, self.kind = op, call_id, kind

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
    # Serialize allocation with every booking or rescheduling claim in this small demo. The event lock (audit.record)
    # comes first: a turn that has written an event and one that is here would otherwise wait for each other.
    db.execute("SELECT pg_advisory_xact_lock(870042)")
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
        AND NOT EXISTS(SELECT 1 FROM bookings b WHERE b.clinic=s.clinic AND b.starts=s.starts)
        AND NOT EXISTS(SELECT 1 FROM appointment_waitlist w WHERE w.clinic=s.clinic AND w.starts=s.starts)
        AND NOT (s.starts=ANY(%s::timestamp[]))
        ORDER BY s.starts LIMIT %s""", (clinic, day, day, period, period, list(excluded), limit)).fetchall()
    return [row[0] for row in rows]


def to_offer(db, call, clinic, day, period, limit=3, excluded=()):
    """The times to offer this caller: free ones that nobody else is deciding on at this moment, so that two callers are
    not promised the same one. When there is no other, it is offered all the same and the first yes gets it."""
    held = [row[0] for row in db.execute("""SELECT offered FROM calls WHERE clinic=%s AND id<>%s AND offered IS NOT NULL
        AND offer_expires_at>clock_timestamp() AND closed_at IS NULL""", (clinic, call))]
    return (held and choices(db, clinic, day, period, limit, [*excluded, *held])) or choices(db, clinic, day, period, limit, excluded)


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
        row = db.execute("""INSERT INTO bookings(ref,call_id,clinic,starts,visit_type)
            SELECT %s,%s,s.clinic,s.starts,coalesce((SELECT visit_type FROM appointment_waitlist WHERE id=%s),%s)
            FROM schedulable_slots s WHERE s.starts=%s
            AND s.clinic=coalesce(%s,(SELECT clinic FROM appointment_waitlist WHERE id=%s))
            AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'
            AND (NOT EXISTS(SELECT 1 FROM appointment_waitlist WHERE clinic=s.clinic AND starts=s.starts) AND %s::bigint IS NULL
              OR EXISTS(SELECT 1 FROM appointment_waitlist w JOIN demo_patients p ON p.patient_no=w.patient
                  WHERE w.clinic=s.clinic AND w.starts=s.starts AND w.id=%s AND p.origin_call=%s AND w.expires>clock_timestamp()))
            ON CONFLICT DO NOTHING RETURNING ref, clinic, (SELECT source FROM clinics WHERE id=bookings.clinic)""",
            (reference, owner, offer_id, visit_type, slot, clinic, offer_id, offer_id, offer_id, owner)).fetchone()
        return row

    def write():
        # A hospital doctor's slot is booked in the hospital system first, inside a savepoint with the local row:
        # a refusal there undoes the local row, and no answer at all makes the whole turn's outcome unknown.
        try:
            with db.transaction():
                row = insert()
                if row and row[2] == "hospital":
                    hospital_link.book(db, row[0], op, call or owner)
                return row and row[0]
        except hospital_link.Refused as refused:
            hospital_link.refused(db, clinic, slot, refused.error)
            why.append(refused.error)
        except hospital_link.Disabled:
            hospital_link.mark_off(db)
        return None

    op = op or uuid4()
    saved = attempt(db, op, call or owner, kind, slot, write)
    if why:
        db.execute("UPDATE booking_attempts SET error=%s WHERE call_id=%s AND coalesce(turn_id,op_id)=%s", (why[0], call or owner, op))
    if saved:
        db.execute("INSERT INTO events(ref) VALUES (%s)", (reference,))
        notify(db, op, call or owner, kind, reference, slot, "Confirmation")
        db.execute("""DELETE FROM appointment_waitlist w USING demo_patients p
            WHERE w.patient=p.patient_no AND p.origin_call=%s""", (owner,))
        return reference


def adopt(db, call, op):
    """A turn whose write timed out rolled back here, but the hospital may still have booked it. Look the
    appointment up by the turn's idempotency key and keep it, so the caller hears the real outcome."""
    try:
        found = hospital_link.find(op)
    except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused):
        return None
    if not found:
        return None
    reference = "V-" + uuid4().hex[:10].upper()
    row = db.execute("""INSERT INTO bookings(ref,call_id,clinic,starts,visit_type,his_appointment)
        SELECT %s,%s,c.id,%s::timestamp,%s,%s FROM clinics c WHERE c.his_doctor=%s
        ON CONFLICT DO NOTHING RETURNING ref, starts""",
        (reference, call, found["starts"], {"follow-up": "Follow-up", "referral": "referral"}.get(found["visit_type"]),
         found["id"], found["doctor_id"])).fetchone()
    if not row:
        return db.execute("SELECT ref FROM bookings WHERE his_appointment=%s OR call_id=%s", (found["id"], call)).fetchone()[0]
    db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (found["slot_id"],))
    db.execute("""INSERT INTO booking_attempts(turn_id,call_id,kind,slot,status,ref)
        VALUES (%s,%s,'book',%s::timestamp AT TIME ZONE 'Asia/Kolkata','succeeded',%s)
        ON CONFLICT(call_id,(coalesce(turn_id,op_id))) DO UPDATE SET status='succeeded',ref=excluded.ref""",
               (op, call, row[1], reference))
    db.execute("INSERT INTO events(ref) VALUES (%s)", (reference,))
    notify_booking(db, reference, row[1], "Confirmation")
    audit.record(db, call, "booking.reconciled", op=str(op), ref=reference, hospital_appointment=found["reference"])
    return reference
