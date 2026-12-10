import asyncio
import logging

import psycopg


def notify_booking(db, reference, slot, kind):
    db.execute("UPDATE visit_messages SET current=false WHERE ref=%s AND current", (reference,))
    db.execute("""INSERT INTO visit_messages(ref,kind,slot,due_at,delivered_at)
        VALUES (%s,%s,%s,now(),now()),
               (%s,'Reminder',%s,GREATEST(now(),(%s AT TIME ZONE 'Asia/Kolkata') - interval '1 day'),NULL)""",
        (reference, kind, slot, reference, slot, slot))


def deliver_due(db):
    return db.execute("""UPDATE visit_messages SET delivered_at=clock_timestamp() WHERE current
        AND kind='Reminder' AND delivered_at IS NULL AND due_at<=clock_timestamp()
        AND slot>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'""").rowcount


def dispatch():
    with psycopg.connect() as db:
        deliver_due(db)


async def reminder_worker():
    while True:
        try:
            await asyncio.to_thread(dispatch)
        except psycopg.Error:
            logging.getLogger(__name__).warning("Reminder delivery unavailable. Will retry.")
        await asyncio.sleep(15)


def read_inbox(db, patient):
    messages = db.execute("""SELECT m.kind,m.slot,lower(c.department) FROM visit_messages m JOIN bookings b USING(ref)
        JOIN slots s ON s.starts=m.slot JOIN clinics c ON c.id=s.clinic
        JOIN demo_patients p ON p.origin_call=b.call_id WHERE p.patient_no=%s AND m.current
        AND m.delivered_at IS NOT NULL AND m.slot>now() AT TIME ZONE 'Asia/Kolkata'
        ORDER BY m.delivered_at DESC,m.id DESC""", (patient,)).fetchall()
    if not messages:
        return "There are no current appointment messages in your demo inbox."
    return "Your demo inbox. " + " ".join(
        f"{kind} for your {department} visit on {slot:%A %B %d at %I:%M %p} India time."
        for kind, slot, department in messages)
