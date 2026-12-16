"""Follow-up messages Vocura drafts from the hospital's appointment book and sends only once a supervisor approves.

Three kinds, each from the hospital's own records:
  reminder      the day before a booked visit, with the department's approved preparation and check-in place
  after-visit   the day of a completed visit: how to get reports or a follow-up, and where to go if they feel worse
  missed-visit  the day the front desk marks a no-show: an invitation to book a new time

Until a supervisor switches a kind to automatic, every draft waits in the staff desk's Follow-ups queue. Just before
sending, the visit is read again from the hospital: a draft whose visit moved, was cancelled or changed state is
expired instead of sent, so nobody gets a stale reminder. The SMS goes out through the hospital system under an
idempotency key, so a retried approval sends it once.
"""
import asyncio
import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

import hospital_link

INDIA = ZoneInfo("Asia/Kolkata")
KINDS = ("reminder", "after-visit", "missed-visit")
HOSPITAL_KIND = {"reminder": "reminder", "after-visit": "follow-up", "missed-visit": "no-show"}
VISIT_STATE = {"reminder": "booked", "after-visit": "completed", "missed-visit": "no-show"}


class Gone(Exception):
    """The draft was already decided by someone else, or its visit changed."""


def today():
    return datetime.now(INDIA).date()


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
    for date, kinds in ((day, ("after-visit", "missed-visit")), (day + timedelta(days=1), ("reminder",))):
        book = hospital_link.read("/schedule", day=date.isoformat())
        for kind, doctor, slot, visit in due(book, kinds):
            seen.add((kind, visit["id"]))
            starts = datetime.fromisoformat(slot["starts"])
            patient = visit["patient"]
            body = compose(kind, doctor, starts, visit["reference"], patient.get("language") or "en")
            made += db.execute("""INSERT INTO outreach(kind,appointment,reference,patient,patient_name,mrn,language,
                    visit_at,doctor,department,body) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (kind,appointment) DO NOTHING""",
                (kind, visit["id"], visit["reference"], patient["id"], patient["name"], patient["mrn"],
                 patient.get("language") or "en", starts, doctor["name"], doctor["department"], body)).rowcount
    waiting = db.execute("SELECT id, kind, appointment, visit_at FROM outreach WHERE status='waiting'").fetchall()
    for draft, kind, appointment, visit_at in waiting:
        wanted_day = day + timedelta(days=1) if kind == "reminder" else day
        if visit_at.date() != wanted_day or (kind, appointment) not in seen:
            db.execute("UPDATE outreach SET status='expired', decided_at=now() WHERE id=%s", (draft,))
    return made


def send(db, draft, by, body=None):
    """Send one waiting draft through the hospital system and return the text sent; None when the visit changed (the
    draft is expired instead). Raises Gone if someone already decided it, or hospital_link's errors (nothing sent)."""
    row = db.execute("""SELECT kind, appointment, patient, visit_at, body, patient_name, mrn FROM outreach
        WHERE id=%s AND status='waiting' FOR UPDATE""", (draft,)).fetchone()
    if not row:
        raise Gone("This message was already sent or skipped.")
    kind, appointment, patient, visit_at, drafted, name, mrn = row
    current = hospital_link.read(f"/appointments/{appointment}/status")["appointment"]
    if current["status"] != VISIT_STATE[kind] or datetime.fromisoformat(current["starts"]) != visit_at:
        db.execute("UPDATE outreach SET status='expired', decided_at=now() WHERE id=%s", (draft,))
        return None
    text = " ".join((body or drafted).split())
    who = hospital_link.current_patient.set({"id": patient, "name": name, "mrn": mrn})  # names the request in the log
    try:
        hospital_link.request("POST", "/messages", key=f"outreach-{draft}",
                              json={"patient_id": patient, "kind": HOSPITAL_KIND[kind], "body": text})
    finally:
        hospital_link.current_patient.reset(who)
    db.execute("""UPDATE outreach SET status='sent', body=%s, decided_by=%s, decided_at=now(), problem=NULL
        WHERE id=%s""", (text, by, draft))
    return text


def skip(db, draft, by):
    if not db.execute("""UPDATE outreach SET status='skipped', decided_by=%s, decided_at=now()
            WHERE id=%s AND status='waiting' RETURNING id""", (by, draft)).fetchone():
        raise Gone("This message was already sent or skipped.")


def send_automatic(db):
    """Send the waiting drafts of every kind a supervisor switched to automatic."""
    sent = 0
    for (draft,) in db.execute("""SELECT o.id FROM outreach o JOIN outreach_rules r USING(kind)
            WHERE o.status='waiting' AND r.automatic ORDER BY o.visit_at, o.id""").fetchall():
        try:
            with db.transaction():
                sent += send(db, draft, "automatic") is not None
        except Gone:
            pass
        except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused) as exc:
            db.execute("UPDATE outreach SET problem=%s WHERE id=%s", (str(exc) or type(exc).__name__, draft))
            break
    return sent


def check():
    with psycopg.connect() as db:
        plan(db)
        send_automatic(db)


async def worker():
    while True:
        try:
            await asyncio.to_thread(check)
        except Exception:  # the hospital or the database is down: keep the worker alive and try again
            logging.getLogger(__name__).warning("Follow-up drafting unavailable; will retry.", exc_info=True)
        await asyncio.sleep(60)


def listing(db, view):
    waiting = view == "waiting"
    rows = db.execute(f"""SELECT id, kind, reference, patient, patient_name, mrn, language, visit_at, doctor, department,
            body, status, drafted_at, decided_by, decided_at, problem FROM outreach
        WHERE {"status='waiting'" if waiting else "status<>'waiting' AND decided_at>now()-interval '3 days'"}
        ORDER BY {"visit_at, id" if waiting else "decided_at DESC, id DESC"} LIMIT 300""").fetchall()
    keys = ("id", "kind", "reference", "patient", "name", "mrn", "language", "visitAt", "doctor", "department", "body",
            "status", "draftedAt", "decidedBy", "decidedAt", "problem")
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in zip(keys, row)} for row in rows]


def rules(db):
    return [{"kind": k, "automatic": a, "changedBy": by, "changedAt": at.isoformat() if at else None}
            for k, a, by, at in db.execute("""SELECT kind, automatic, changed_by, changed_at FROM outreach_rules
                ORDER BY array_position(%s::text[], kind)""", (list(KINDS),))]
