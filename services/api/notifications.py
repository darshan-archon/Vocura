import asyncio
import logging
import os
import smtplib
from email.message import EmailMessage
from zoneinfo import ZoneInfo

import leader
import registry_mail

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


def visit_details(db, reference):
    row = db.execute("""SELECT starts,department,clinician,visit_type,documents,preparation,location,
        EXISTS(SELECT 1 FROM visit_messages m WHERE m.ref=g.ref AND m.slot=g.starts AND m.current
               AND m.kind='Reminder' AND m.delivered_at IS NOT NULL) AS reminder_due
        FROM appointment_guidance g WHERE ref=%s""",(reference,)).fetchone()
    if row:
        return dict(zip(("slot","clinic","doctor","visit_type","documents","preparation","location","reminder_due"),row))


def guidance_text(visit):
    return (f"Documents: {visit['documents']}. Preparation: {visit['preparation']}. "
            f"Check-in location: {visit['location']}.")


def email_one(db, offers):
    """Deal with the next due email: True once it is sent or set aside, False when none is due or the mail server
    did not take it."""
    # Keep the source row locked through SMTP acceptance. A reschedule, cancellation or
    # reassignment must either finish before this selection or wait until delivery ends.
    if offers:
        row = db.execute("""SELECT w.id,p.email,c.department,w.starts,w.expires
            FROM appointment_waitlist w JOIN registry_profiles p ON p.patient_no=w.patient
            JOIN schedulable_slots s ON s.clinic=w.clinic AND s.starts=w.starts JOIN clinics c ON c.id=w.clinic
            WHERE w.expires>clock_timestamp() AND w.mailed_at IS NULL
            AND NOT EXISTS (SELECT 1 FROM appointment_mail_guard WHERE source='appointment_waitlist' AND message_id=w.id)
            AND (w.retry_after IS NULL OR w.retry_after<=now())
            ORDER BY w.retry_after NULLS FIRST,w.expires LIMIT 1 FOR UPDATE OF w,p SKIP LOCKED""").fetchone()
        if not row:
            return False
        key,address,clinic,slot,expires = row
        subject = "Vocura waitlist opening"
        deadline = expires.astimezone(ZoneInfo("Asia/Kolkata"))
        body = (f"{clinic} has an opening on {slot:%d %b %Y at %H:%M} IST. "
                f"Accept by {deadline:%d %b %Y at %H:%M} IST in Vocura, or decline the offer there.")
        table = "appointment_waitlist"
    else:
        row = db.execute("""SELECT m.id,p.email,b.ref FROM visit_messages m
            JOIN bookings b ON b.ref=m.ref AND b.starts=m.slot
            JOIN demo_patients d ON d.origin_call=b.call_id JOIN registry_profiles p USING(patient_no)
            WHERE b.cancelled_at IS NULL AND m.current AND m.kind='Reminder' AND m.due_at<=now()
            AND b.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata' AND m.mailed_at IS NULL
            AND NOT EXISTS (SELECT 1 FROM appointment_mail_guard WHERE source='visit_messages' AND message_id=m.id)
            AND (m.retry_after IS NULL OR m.retry_after<=now())
            ORDER BY m.retry_after NULLS FIRST,m.due_at LIMIT 1 FOR UPDATE OF b,m,p SKIP LOCKED""").fetchone()
        if not row:
            return False
        key,address,reference = row
        visit = visit_details(db,reference)
        if not visit:
            db.execute("UPDATE visit_messages SET retry_after=now()+interval '1 hour' WHERE id=%s", (key,))
            logging.warning("Appointment reminder %s has no approved guide; set aside for an hour", key)
            return True
        subject = "Vocura appointment reminder"
        body = (f"{visit['clinic']} with {visit['doctor']} on {visit['slot']:%d %b %Y at %H:%M} IST. "
                + guidance_text(visit))
        table = "visit_messages"
    message = EmailMessage()
    message["From"] = os.environ["REGISTRY_MAIL_FROM"]
    try:
        message["To"] = address
        message["Subject"] = subject
        message.set_content(body)
    except ValueError:
        db.execute(f"UPDATE {table} SET retry_after=now()+interval '1 hour' WHERE id=%s",(key,))
        return False
    # Keep the original source and recipient locks until commit. If the
    # worker dies after SMTP acceptance, the independent reservation stays.
    # Never infer rejection from a lost reply or an expired lease.
    with psycopg.connect(autocommit=True, connect_timeout=3) as journal:
        if not journal.execute("""INSERT INTO appointment_mail_guard(source,message_id)
                VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING 1""", (table,key)).fetchone():
            return False
    release = "DELETE FROM appointment_mail_guard WHERE source=%s AND message_id=%s"
    try:
        registry_mail.send_message(message,address)
    except (registry_mail.NotSubmitted, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused):
        db.execute(f"UPDATE {table} SET retry_after=now()+interval '30 seconds' WHERE id=%s",(key,))
        db.execute(release, (table,key))
        logging.warning("Appointment mail not submitted. Retry scheduled")
        return False
    except (OSError, smtplib.SMTPException, ValueError):
        logging.error("Appointment delivery uncertain. Check appointment_mail_guard before retry")
        return False
    db.execute(release, (table,key))
    db.execute(f"UPDATE {table} SET mailed_at=clock_timestamp() WHERE id=%s",(key,))
    return True


def dispatch_email(offers):
    with psycopg.connect() as db:
        return email_one(db,offers)


async def reminder_worker():
    while True:
        try:
            await asyncio.to_thread(dispatch)
            if registry_mail.channel()=="email":
                sent_offer = await asyncio.to_thread(dispatch_email,True)
                sent_reminder = await asyncio.to_thread(dispatch_email,False)
                if sent_offer or sent_reminder:
                    leader.passed(reminder_worker)
                    continue
            leader.passed(reminder_worker)
        except (psycopg.Error,ValueError,KeyError):
            logging.getLogger(__name__).warning("Reminder delivery unavailable. Will retry.")
        await asyncio.sleep(15)


reminder_worker.every = 15


def reminder_status(db, patient):
    # Report the same current, future message the patient can actually hear.
    row = db.execute("""SELECT m.delivered_at FROM visit_messages m
        JOIN bookings b USING(ref) JOIN demo_patients p ON p.origin_call=b.call_id
        WHERE p.patient_no=%s AND m.current AND m.kind='Reminder' AND m.slot=b.starts
        AND m.slot>now() AT TIME ZONE 'Asia/Kolkata' AND b.cancelled_at IS NULL
        AND NOT EXISTS (SELECT 1 FROM visits v WHERE v.ref=b.ref)
        ORDER BY m.slot LIMIT 1""", (patient,)).fetchone()
    if not row:
        return "There is no upcoming reminder."
    if row[0] is None:
        return "Your reminder is pending."
    return "Your reminder is in your messages."


def read_inbox(db, patient):
    messages = db.execute("""SELECT m.kind,m.slot,lower(c.department),m.ref FROM visit_messages m JOIN bookings b USING(ref)
        JOIN clinics c ON c.id=b.clinic
        JOIN demo_patients p ON p.origin_call=b.call_id WHERE p.patient_no=%s AND m.current
        AND b.cancelled_at IS NULL AND b.starts=m.slot AND m.delivered_at IS NOT NULL AND m.slot>now() AT TIME ZONE 'Asia/Kolkata'
        ORDER BY m.delivered_at DESC,m.id DESC""", (patient,)).fetchall()
    if not messages:
        return "There are no current appointment messages for you."
    return "Your messages. " + " ".join(
        f"{kind} for your {department} visit on {slot:%A %B %d at %I:%M %p} India time."
        + (" " + guidance_text(visit_details(db,ref)) if kind=="Reminder" else "")
        for kind, slot, department, ref in messages)
