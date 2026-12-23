"""Waiting for a fuller day: a caller who wanted a day with no free time is booked on the nearest free time as a
backup and kept on a waiting list for the day they asked for. When a time opens on that day (a cancellation, a slot
reopened), Vocura moves the backup appointment there in the hospital system and the hospital texts the patient.

Only the appointment's time changes: same patient, same doctor. A colleague in the same department takes over only for
a caller who said that any doctor would do. Nothing is moved within the hour, and a request ends when its day has passed, when the backup
appointment is changed or cancelled, or when the patient is moved."""
import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

import audit
import hospital_link

INDIA = ZoneInfo("Asia/Kolkata")
SOON = timedelta(hours=1)  # never move someone to a time they could not reach


def now():
    return datetime.now(INDIA).replace(tzinfo=None)


def add(db, call, ref, wanted, period):
    """After booking `ref` as a backup on this call: wait for `wanted` (a date). Returns the request id or None."""
    row = db.execute("""SELECT b.his_appointment, b.clinic, b.starts, c.his_patient, coalesce(c.doctor_choice='any',false) FROM bookings b, calls c
        WHERE b.ref=%s AND c.id=%s""", (ref, call)).fetchone()
    if not row or row[0] is None or row[2].date() <= wanted:
        return None
    appointment, clinic, backup, patient, anyone = row
    found = db.execute("""INSERT INTO day_requests(call_id,his_patient,his_appointment,clinic,wanted,period,backup,any_doctor)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (his_appointment) WHERE status='waiting' DO NOTHING RETURNING id""",
                       (call, patient, appointment, clinic, wanted, period or "any", backup, anyone)).fetchone()
    if found:
        audit.record(db, call, "waitlist.joined", wanted=wanted.isoformat(), period=period or "any")
    return found and found[0]


def end_for(db, appointment, why):
    """The backup appointment was changed or cancelled on a call: stop waiting for it."""
    db.execute("""UPDATE day_requests SET status='ended', note=%s, decided_at=now()
        WHERE his_appointment=%s AND status='waiting'""", (why, appointment))


def take_off(db, request, by):
    """Staff took a caller off the waiting list (the patient changed their mind). The backup appointment stays."""
    row = db.execute("""UPDATE day_requests SET status='ended', note=%s, decided_at=now()
        WHERE id=%s AND status='waiting' RETURNING call_id, wanted""", (f"taken off by {by}", request)).fetchone()
    if row:
        audit.record(db, row[0], "waitlist.ended", wanted=row[1].isoformat(), by=by)
    return bool(row)


def free_time(db, request):
    _, _, _, clinic, wanted, period, _, anyone = request
    return db.execute("""SELECT s.clinic, s.starts, s.his_id FROM slots s JOIN clinics c ON c.id=s.clinic
        JOIN clinics mine ON mine.id=%s
        WHERE c.active AND (c.id=mine.id OR %s AND c.department_code=mine.department_code) AND s.his_status='open' AND s.his_id IS NOT NULL
          AND s.starts::date=%s AND s.starts>%s
          AND (%s='any' OR (%s='morning')=(s.starts::time<time '12:00'))
          AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.clinic=s.clinic AND b.starts=s.starts AND b.cancelled_at IS NULL)
        ORDER BY (s.clinic=mine.id) DESC, s.starts LIMIT 1""",
                      (clinic, anyone, wanted, now() + SOON, period, period)).fetchone()


def match(db):
    """One pass: expire past days, then move each waiting patient whose day now has a free time, oldest first."""
    db.execute("""UPDATE day_requests SET status='expired', decided_at=now()
        WHERE status='waiting' AND wanted<%s""", (now().date(),))
    moved = 0
    for request in db.execute("""SELECT id, call_id, his_appointment, clinic, wanted, period, backup, any_doctor FROM day_requests
            WHERE status='waiting' ORDER BY id""").fetchall():
        found = free_time(db, request)
        if not found:
            continue
        number, call, appointment = request[0], request[1], request[2]
        clinic, starts, slot = found
        try:
            done = hospital_link.request("POST", f"/appointments/{appointment}/reschedule", key=f"daywait-{number}-{slot}",
                                         json={"slot_id": slot, "reason": "waitlist"})
        except hospital_link.Refused as refused:
            if refused.error == "slot_taken":
                db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (slot,))
            else:  # cancelled, already seen, or no longer known: nothing left to move
                db.execute("UPDATE day_requests SET status='ended', note=%s, decided_at=now() WHERE id=%s",
                           (refused.error, number))
            continue
        db.execute("""UPDATE slots SET his_status=CASE his_id WHEN %s THEN 'booked' ELSE 'open' END
            WHERE his_id=%s OR (clinic=%s AND starts=%s)""", (slot, slot, request[3], request[6]))
        db.execute("UPDATE bookings SET clinic=%s, starts=%s WHERE his_appointment=%s", (clinic, starts, appointment))
        db.execute("""UPDATE day_requests SET status='moved', moved_to=%s, moved_clinic=%s, decided_at=now()
            WHERE id=%s""", (starts, clinic, number))
        audit.record(db, str(call), "waitlist.moved", appointment=done["reference"], slot=starts.isoformat(),
                     earlier=request[6].isoformat())
        moved += 1
    return moved


def step():
    hospital_link.source.set("messages")
    with psycopg.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", (hospital_link.WAITLIST_LOCK,))
        return match(db)


async def worker():
    while True:
        try:
            await asyncio.to_thread(step)
        except (psycopg.Error, hospital_link.Unreachable, hospital_link.Disabled, KeyError):
            logging.exception("Waiting-list pass failed")
        await asyncio.sleep(3)


def waiting(db):
    """For the staff desk: who is waiting for which day, and who was moved in the last week."""
    rows = db.execute("""SELECT r.id, r.status, r.wanted, r.period, r.backup, r.moved_to, r.created_at, r.decided_at,
            c.department, c.clinician, m.clinician, r.his_patient, r.call_id::text
        FROM day_requests r JOIN clinics c ON c.id=r.clinic LEFT JOIN clinics m ON m.id=r.moved_clinic
        WHERE r.status='waiting' OR r.decided_at>now()-interval '7 days' ORDER BY r.status<>'waiting', r.wanted, r.id""").fetchall()
    cards = hospital_link.patient_cards(r[11] for r in rows)
    return [{"id": r[0], "status": r[1], "wanted": r[2].isoformat(), "period": r[3], "backup": r[4].isoformat(),
             "movedTo": r[5] and r[5].isoformat(), "since": r[6].isoformat(), "decidedAt": r[7] and r[7].isoformat(),
             "department": r[8], "doctor": r[10] or r[9], "patient": cards.get(r[11]), "call": r[12]}
            for r in rows]
