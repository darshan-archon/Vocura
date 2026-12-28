"""Messages Vocura sends patients on its own, written from the hospital's appointment book.

Three kinds, each from the hospital's own records and none with clinical advice:
  reminder      24 hours before a booked visit, with the department's approved preparation and check-in place
  after-visit   once the visit is marked seen: how to book a follow-up or ask about bills and reports
  missed-visit  once the visit is marked missed: an invitation to book a new time

Nothing waits for approval: the texts are fixed and generic, which keeps them inside what a receptionist may say.
Messages are not sent between 9 pm and 8 am; they wait for the morning. Staff can pause a kind (a holiday, a strike)
or stop one message. Just before sending, the visit is read again from the hospital: a message whose visit moved, was
cancelled or changed state is expired instead of sent. The SMS goes out through the hospital system under an
idempotency key, so a retry sends it once. Patients linked on WhatsApp get it there as well (visit_messages.py).

Two separate facts are kept per message. `status` says what Vocura did: waiting, sent (the hospital system accepted it
for sending), skipped, expired, or failed (the hospital refused it, or MAX_ATTEMPTS hand-overs failed; each failed
hand-over waits longer before the next, RETRY_AFTER). `delivery` says what became of it: "queued at hospital" until the
hospital's SMS gateway reports "delivered" or "failed" (read back by refresh_delivery). Sent is never shown as delivered.
"""
import asyncio
import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

import hospital_link
import leader

INDIA = ZoneInfo("Asia/Kolkata")
KINDS = ("reminder", "after-visit", "missed-visit")
CARE = ("report", "return", "long-term", "vaccine")      # WhatsApp only (checkins.py); they are paused in the same place
HOSPITAL_KIND = {"reminder": "reminder", "after-visit": "follow-up", "missed-visit": "no-show"}
VISIT_STATE = {"reminder": "booked", "after-visit": "completed", "missed-visit": "no-show"}


QUIET = (21, 8)  # no messages from 9 pm to 8 am, India time


class Gone(Exception):
    """The message was already sent or stopped, or its visit changed."""


def now():
    return datetime.now(INDIA).replace(tzinfo=None)


def today():
    return now().date()


def due_at(kind, visit_at, drafted_at):
    """When a message may go: a reminder 24 hours before the visit, the others as soon as they are written; never in
    quiet hours (moved to 8 am)."""
    at = max(visit_at - timedelta(hours=24), drafted_at) if kind == "reminder" else drafted_at
    if at.hour >= QUIET[0]:
        at = (at + timedelta(days=1)).replace(hour=QUIET[1], minute=0, second=0, microsecond=0)
    elif at.hour < QUIET[1]:
        at = at.replace(hour=QUIET[1], minute=0, second=0, microsecond=0)
    return at


def spoken_time(starts, language):
    hour = starts.hour % 12 or 12
    if language == "hi":
        part = "सुबह" if starts.hour < 12 else "दोपहर" if starts.hour < 16 else "शाम"
        return f"{part} {hour}:{starts:%M} बजे"
    return f"{hour}:{starts:%M} {'am' if starts.hour < 12 else 'pm'}"


def compose(kind, doctor, starts, reference, language):
    """The SMS text, in the patient's language, from the hospital's approved department text only."""
    hi = language == "hi"
    name = (os.environ.get("HOSPITAL_NAME_HI") or "अस्पताल") if hi else (os.environ.get("HOSPITAL_NAME") or "Hospital")
    who = doctor["name_hi"] if hi else doctor["name"]
    department = doctor["department_hi"] if hi else doctor["department"]
    time = spoken_time(starts, language)
    if hi:
        text = {
            "reminder": f"याद दिला दें, कल {time} {who} ({department}) के साथ आपका अपॉइंटमेंट है। {doctor['preparation_hi']} "
                        f"फ़ोटो पहचान पत्र साथ लाएँ और {doctor['location_hi']} पर चेक-इन करें। संदर्भ {reference}। "
                        f"समय बदलना हो तो हमें कॉल करें।",
            "after-visit": f"आज {department} में आने के लिए धन्यवाद। फ़ॉलो-अप अपॉइंटमेंट, बिल या रिपोर्ट के लिए हमें कॉल करें। "
                           f"तबीयत बिगड़े तो 112 पर कॉल करें या इमरजेंसी विभाग आएँ।",
            "missed-visit": f"आज {time} {who} ({department}) के साथ आपका अपॉइंटमेंट छूट गया। नया समय लेने के लिए "
                            f"हमें कॉल करें। संदर्भ {reference}।",
        }[kind]
    else:
        text = {
            "reminder": f"Reminder: your appointment with {who} ({department}) is tomorrow at {time}. "
                        f"{doctor['preparation']} Please bring photo ID and check in at {doctor['location']}. "
                        f"Ref {reference}. To change the time, call us.",
            "after-visit": f"Thank you for visiting {department} today. To book a follow-up or ask about your bill "
                           f"or reports, call us. If you feel worse, call 112 or come to the emergency department.",
            "missed-visit": f"We missed you at your appointment with {who} ({department}) today at {time}. "
                            f"Call us and we will find you a new time. Ref {reference}.",
        }[kind]
    return f"{name}: {text}"


def due(book, kinds):
    """(kind, doctor, slot, appointment) for each visit in one day of the book that a kind applies to."""
    for doctor in book["doctors"]:
        for slot in doctor["slots"]:
            visit = slot["appointment"]
            for kind in kinds:
                if visit and visit["status"] == VISIT_STATE[kind]:
                    yield kind, doctor, slot, visit


def plan(db):
    """Draft what is due today and tomorrow; expire drafts whose reason is gone. Returns the number drafted."""
    day = today()
    seen, made = set(), 0
    # Both days are read before the first write, so no row is locked while the hospital is being waited for.
    books = [(hospital_link.read("/schedule", origin="messages", day=date.isoformat()), kinds)
             for date, kinds in ((day, ("after-visit", "missed-visit")), (day + timedelta(days=1), ("reminder",)))]
    for book, kinds in books:
        for kind, doctor, slot, visit in due(book, kinds):
            seen.add((kind, visit["id"]))
            starts = datetime.fromisoformat(slot["starts"])
            patient = visit["patient"]
            body = compose(kind, doctor, starts, visit["reference"], patient.get("language") or "en")
            made += db.execute("""INSERT INTO outreach(kind,appointment,reference,patient,patient_name,mrn,language,
                    visit_at,doctor,department,body,drafted_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (kind,appointment) DO NOTHING""",
                (kind, visit["id"], visit["reference"], patient["id"], patient["name"], patient["mrn"],
                 patient.get("language") or "en", starts, doctor["name"], doctor["department"], body,
                 now().replace(tzinfo=INDIA))).rowcount
    waiting = db.execute("SELECT id, kind, appointment, visit_at FROM outreach WHERE status='waiting'").fetchall()
    for draft, kind, appointment, visit_at in waiting:
        wanted_day = day + timedelta(days=1) if kind == "reminder" else day
        if visit_at.date() != wanted_day or (kind, appointment) not in seen:
            db.execute("UPDATE outreach SET status='expired', decided_at=now() WHERE id=%s AND status='waiting'", (draft,))
    return made


def send(db, draft, by, body=None):
    """Send one waiting draft through the hospital system and return the text sent; None when the visit changed (the
    draft is expired instead). Raises Gone if someone already decided it, or hospital_link's errors (nothing sent)."""
    row = db.execute("""SELECT kind, appointment, patient, visit_at, body FROM outreach
        WHERE id=%s AND status='waiting' FOR UPDATE""", (draft,)).fetchone()
    if not row:
        raise Gone("This message was already sent or skipped.")
    kind, appointment, patient, visit_at, drafted = row
    current = hospital_link.read(f"/appointments/{appointment}/status", origin="messages")["appointment"]
    if current["status"] != VISIT_STATE[kind] or datetime.fromisoformat(current["starts"]) != visit_at:
        db.execute("UPDATE outreach SET status='expired', decided_at=now() WHERE id=%s", (draft,))
        return None
    text = " ".join((body or drafted).split())
    made = hospital_link.send("POST", "/messages", key=f"outreach-{draft}", origin="messages",
                              json={"patient_id": patient, "kind": HOSPITAL_KIND[kind], "body": text})
    db.execute("""UPDATE outreach SET status='sent', body=%s, decided_by=%s, decided_at=now(), problem=NULL,
            delivery=%s, hospital_message=%s, attempts=attempts+1 WHERE id=%s""",
               (text, by, DELIVERY.get(made.get("status"), "queued at hospital"), made.get("message_id"), draft))
    return text


MAX_ATTEMPTS = 5
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))
DELIVERY = {"queued": "queued at hospital", "delivered": "delivered", "failed": "delivery failed"}


def failed_attempt(db, draft, problem, final=False):
    """Count one failed hand-over; the next waits longer, and after MAX_ATTEMPTS (or a refusal) the message fails."""
    row = db.execute("""UPDATE outreach SET attempts=attempts+1, problem=%s,
            retry_at=now() + CASE least(attempts, 3) WHEN 0 THEN %s WHEN 1 THEN %s WHEN 2 THEN %s ELSE %s END
        WHERE id=%s AND status='waiting' RETURNING attempts""", (problem, *RETRY_AFTER, draft)).fetchone()
    if row and (final or row[0] >= MAX_ATTEMPTS):
        db.execute("UPDATE outreach SET status='failed', decided_by='Vocura', decided_at=now() WHERE id=%s", (draft,))


def refresh_delivery(db):
    """Ask the hospital what became of messages it accepted in the last two days (its SMS gateway reports there)."""
    rows = db.execute("""SELECT id, hospital_message FROM outreach WHERE status='sent' AND hospital_message IS NOT NULL
        AND delivery='queued at hospital' AND decided_at > now() - interval '2 days' ORDER BY id LIMIT 200""").fetchall()
    db.commit()
    heard, changed = [], 0
    try:
        for draft, message in rows:
            try:
                status = hospital_link.read(f"/messages/{message}", origin="messages").get("status")
            except hospital_link.Refused:
                continue
            if status in ("delivered", "failed"):
                heard.append((DELIVERY[status], draft))
    finally:  # what was heard before an outage is still kept
        for delivery, draft in heard:
            changed += db.execute("UPDATE outreach SET delivery=%s WHERE id=%s", (delivery, draft)).rowcount
        db.commit()
    return changed


def skip(db, draft, by):
    """Stop one message before it goes."""
    if not db.execute("""UPDATE outreach SET status='skipped', decided_by=%s, decided_at=now()
            WHERE id=%s AND status='waiting' RETURNING id""", (by, draft)).fetchone():
        raise Gone("This message was already sent or skipped.")


def send_due(db, at=None):
    """Send every message that is due, of every kind staff have not paused. Commits after each message, so staff are
    never kept waiting on another message's row and a later failure cannot undo an earlier one."""
    at = at or now()
    sent = 0
    rows = db.execute("""SELECT o.id, o.kind, o.visit_at, (o.drafted_at AT TIME ZONE 'Asia/Kolkata') FROM outreach o
            JOIN outreach_rules r USING(kind) WHERE o.status='waiting' AND NOT r.paused
              AND (o.retry_at IS NULL OR o.retry_at <= now()) ORDER BY o.visit_at, o.id""").fetchall()
    db.commit()
    for draft, kind, visit_at, drafted in rows:
        if due_at(kind, visit_at, drafted) > at:
            continue
        try:
            with db.transaction():
                sent += send(db, draft, "Vocura") is not None
        except Gone:
            pass
        except hospital_link.Refused as exc:  # this message cannot go (unknown patient...): fail it, carry on
            failed_attempt(db, draft, str(exc) or "Refused", final=True)
        except (hospital_link.Unreachable, hospital_link.Disabled) as exc:
            failed_attempt(db, draft, str(exc) or type(exc).__name__)
            break  # the hospital is down for everyone: try the rest next round
        finally:
            db.commit()
    return sent


def check():
    with psycopg.connect() as db:
        plan(db)
        send_due(db)
        refresh_delivery(db)


async def worker():
    while True:
        try:
            await asyncio.to_thread(check)
            leader.passed(worker)
        except Exception:  # the hospital or the database is down: keep the worker alive and try again
            logging.getLogger(__name__).warning("Follow-up drafting unavailable; will retry.", exc_info=True)
        await asyncio.sleep(60)


worker.every = 60


def listing(db, view, patient=None):
    """Messages still to go ("due", soonest first, each with the time it goes) or recently sent or stopped."""
    import checkins
    due = view == "due"
    rows = db.execute(f"""SELECT id, kind, reference, patient, patient_name, mrn, language, visit_at, doctor, department,
            body, status, drafted_at AT TIME ZONE 'Asia/Kolkata', decided_by, decided_at, problem, delivery, attempts,
            kind<>'after-visit' AND EXISTS (SELECT 1 FROM {checkins.KNOWN} w WHERE w.his_patient=outreach.patient AND w.mrn=outreach.mrn)
        FROM outreach
        WHERE {"status='waiting'" if due else "status<>'waiting' AND decided_at>now()-interval '7 days'"}
          AND (%(patient)s::bigint IS NULL OR patient=%(patient)s)
        ORDER BY {"visit_at, id" if due else "decided_at DESC, id DESC"} LIMIT 400""", {"patient": patient}).fetchall()
    keys = ("id", "kind", "reference", "patient", "name", "mrn", "language", "visitAt", "doctor", "department", "body",
            "status", "draftedAt", "decidedBy", "decidedAt", "problem", "delivery", "attempts", "onWhatsapp")
    items = [dict(zip(keys, row)) for row in rows]
    for item in items:
        if due:
            item["dueAt"] = due_at(item["kind"], item["visitAt"], item["draftedAt"])
        item.pop("draftedAt")
    if due:
        items.sort(key=lambda item: (item["dueAt"], item["id"]))
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in item.items()} for item in items]


def rules(db):
    return [{"kind": k, "paused": p, "changedBy": by, "changedAt": at.isoformat() if at else None}
            for k, p, by, at in db.execute("""SELECT kind, paused, changed_by, changed_at FROM outreach_rules
                ORDER BY array_position(%s::text[], kind)""", (list(KINDS + CARE),))]
