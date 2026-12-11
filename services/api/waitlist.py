"""Appointment inventory shared by the web, voice and offer delivery worker."""
from uuid import uuid4

from notifications import notify_booking

MATCH = """s.clinic=%s AND (%s::date IS NULL OR s.starts::date=%s)
    AND (%s='any' OR (%s='morning')=(s.starts::time<time '12:00'))
    AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'"""


def ensure_slots(db):
    db.execute("""INSERT INTO slots(starts,clinic) SELECT day+hour,c.id FROM clinics c
        CROSS JOIN generate_series(1,30) n CROSS JOIN unnest(c.hours) hour
        CROSS JOIN LATERAL (SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date+n AS day) d
        WHERE extract(isodow from day)<6 ORDER BY 1 ON CONFLICT DO NOTHING""")


def refresh(db):
    # Serialize allocation with every booking or rescheduling claim in this small demo.
    db.execute("LOCK TABLE appointment_waitlist IN SHARE ROW EXCLUSIVE MODE")
    db.execute("""DELETE FROM appointment_waitlist w WHERE
        EXISTS(SELECT 1 FROM demo_patients p JOIN bookings b ON b.call_id=p.origin_call
               WHERE p.patient_no=w.patient)
        OR w.day < (now() AT TIME ZONE 'Asia/Kolkata')::date
        OR w.expires<=clock_timestamp()
        OR (w.starts IS NOT NULL AND NOT EXISTS(SELECT 1 FROM schedulable_slots s
            WHERE s.starts=w.starts AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'))""")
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
        AND NOT EXISTS(SELECT 1 FROM bookings b WHERE b.starts=s.starts)
        AND NOT EXISTS(SELECT 1 FROM appointment_waitlist w WHERE w.starts=s.starts)
        AND NOT (s.starts=ANY(%s::timestamp[]))
        ORDER BY s.starts LIMIT %s""", (clinic, day, day, period, period, list(excluded), limit)).fetchall()
    return [row[0] for row in rows]


def entry(db, patient):
    return db.execute("""SELECT w.id,w.starts,w.expires,c.department,c.clinician FROM appointment_waitlist w
        JOIN clinics c ON c.id=w.clinic WHERE patient=%s""", (patient,)).fetchone()


def enroll(db, patient, clinic, day, period, excluded, visit_type=None):
    db.execute("""INSERT INTO appointment_waitlist(patient,clinic,day,period,excluded,visit_type)
        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(patient) DO NOTHING""", (patient, clinic, day, period, excluded, visit_type))
    refresh(db)


def book(db, owner, slot, offer_id=None, visit_type=None):
    reference = "V-" + uuid4().hex[:10].upper()
    saved = db.execute("""INSERT INTO bookings(ref,call_id,starts,visit_type)
        SELECT %s,%s,s.starts,coalesce((SELECT visit_type FROM appointment_waitlist WHERE id=%s),%s) FROM schedulable_slots s WHERE s.starts=%s
        AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'
        AND (NOT EXISTS(SELECT 1 FROM appointment_waitlist WHERE starts=s.starts) AND %s::bigint IS NULL
          OR EXISTS(SELECT 1 FROM appointment_waitlist w JOIN demo_patients p ON p.patient_no=w.patient
              WHERE w.starts=s.starts AND w.id=%s AND p.origin_call=%s AND w.expires>clock_timestamp()))
        ON CONFLICT DO NOTHING RETURNING ref""", (reference, owner, offer_id, visit_type, slot, offer_id, offer_id, owner)).fetchone()
    if saved:
        db.execute("INSERT INTO events(ref) VALUES (%s)", (reference,))
        notify_booking(db, reference, slot, "Confirmation")
        db.execute("""DELETE FROM appointment_waitlist w USING demo_patients p
            WHERE w.patient=p.patient_no AND p.origin_call=%s""", (owner,))
        return reference
