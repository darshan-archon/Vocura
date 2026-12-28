"""The desk's own messages on WhatsApp too: the day-before reminder and the one after a missed visit (outreach.py).

The hospital system keeps the text of every message (outreach.send). Patients we already write to on WhatsApp also get these
two there, once each, not at night, and only while the visit is still as it was. Bookings, moves and cancellations reach
WhatsApp as news (whatsapp.tell_next), and after a completed visit the check-in goes instead (checkins.py).
Nobody else is written to: a number in the records may belong to somebody who never asked for WhatsApp messages.
`outreach.whatsapp` says what came of it: 'sent', or why not.
"""
import time
from datetime import datetime

import psycopg

import checkins
import hospital_link
import outreach

EVERY = 15                                      # seconds between looks when nothing was due
A_DAY = 4                                       # of these messages to one number
last = {"look": 0.0}

T = {
    "en": {"tomorrow": "⏰ *Your visit is tomorrow at {time}*", "today": "⏰ *Your visit is today at {time}*",
           "missed": "*We missed you today*\n\n👤 For {name}\n{doctor}, {time}\n\nCall reception and we'll find you a new time."},
    "hi": {"tomorrow": "⏰ *कल {time} आपकी विज़िट है*", "today": "⏰ *आज {time} आपकी विज़िट है*",
           "missed": "*आज आपकी विज़िट छूट गई*\n\n👤 {name} के लिए\n{doctor}, {time}\n\nरिसेप्शन को कॉल करें, हम नया समय खोज देंगे।"},
}
# A reminder is of no use once the two-hour one is about to go; a missed visit is told the same day.
DUE = f"""SELECT o.id,o.kind,o.appointment,o.patient,o.patient_name,w.phone,w.language,o.visit_at,w.place=1 FROM outreach o
    JOIN {checkins.KNOWN} w ON w.his_patient=o.patient AND w.mrn=o.mrn
    WHERE o.status='sent' AND o.whatsapp IS NULL AND (o.kind='reminder' AND o.visit_at>(now() AT TIME ZONE 'Asia/Kolkata')+interval '3 hours'
      OR o.kind='missed-visit' AND o.decided_at>now()-interval '12 hours') ORDER BY o.decided_at,o.id,w.place LIMIT 1 FOR UPDATE OF o"""


def step():
    """Send the next message that is due. True when there was one."""
    at = outreach.now()
    if time.monotonic() - last["look"] < EVERY or at.hour >= outreach.QUIET[0] or at.hour < outreach.QUIET[1]:
        return False
    with psycopg.connect(connect_timeout=3) as db:
        row = db.execute(DUE).fetchone()
        if not row:
            last["look"] = time.monotonic()
            return False
        try:
            result = tell(db, at, *row[1:])
        except hospital_link.Refused:
            result = "The hospital no longer has this visit"
        except (hospital_link.Unreachable, hospital_link.Disabled):
            last["look"] = time.monotonic()     # still due: tried again in a little while
            raise
        db.execute("UPDATE outreach SET whatsapp=%s WHERE id=%s", (result, row[0]))
    return True


def tell(db, at, kind, appointment, patient, name, phone, lang, visit_at, outside):
    """'sent', or why it was not. `outside`: a number that has not given the date of birth."""
    import whatsapp
    first, t = name.split(" ")[0], T[lang]
    if kind == "reminder":
        visit = next((v for v in whatsapp.upcoming(patient) if v["id"] == appointment and v["status"] == "booked"), None)
    else:
        visit = hospital_link.read(f"/appointments/{appointment}/status", whatsapp.SOURCE)["appointment"]
        visit = visit if visit["status"] == "no-show" else None
    if not visit or datetime.fromisoformat(visit["starts"]) != visit_at:
        return "The visit has changed since"
    said_time = whatsapp.clock(visit_at, lang)
    if kind == "missed-visit":
        news = [whatsapp.text(t["missed"].format(name=first, doctor=whatsapp.local(visit, "doctor", lang), time=said_time))]
    else:
        title = t["today" if visit_at.date() == at.date() else "tomorrow"].format(time=said_time)
        shown = {**visit, "department": None, "department_hi": None} if outside else visit
        news = [whatsapp.card(shown, lang, title)]
        if outside:
            news = whatsapp.outward(news, patient, first, lang, False)
    if why := whatsapp.unwelcome(db, phone, lang, "whatsapp-visits", A_DAY):
        return why
    sent = all([whatsapp.send(phone, one) for one in whatsapp.numbered(db, phone, news, lang, fresh=False)])
    return "sent" if sent else "WhatsApp did not take the message"


def mark(db, messages):
    """The hospital's list of messages, each with whether it reached WhatsApp as well."""
    ids = [m["id"] for m in messages]
    ours = {row[0] for row in db.execute("""SELECT o.hospital_message FROM outreach o LEFT JOIN checkins c ON c.appointment=o.appointment
        WHERE o.hospital_message=ANY(%s) AND (o.whatsapp='sent' OR o.kind='after-visit' AND c.asked_at IS NOT NULL)""", (ids,))}
    news = {}
    for patient, at in db.execute("SELECT patient,at FROM whatsapp_told WHERE patient=ANY(%s)",
                                  ([m["patient"]["id"] for m in messages if m.get("patient")],)):
        news.setdefault(patient, []).append(at)
    for m in messages:
        at, who = datetime.fromisoformat(m["at"]), (m.get("patient") or {}).get("id")
        at = at if at.tzinfo else at.replace(tzinfo=outreach.INDIA)
        told = m["kind"] in ("confirmation", "rescheduled", "cancelled") and any(-60 < (one - at).total_seconds() < 3600 for one in news.get(who, ()))
        m["whatsapp"] = m["id"] in ours or told
    return messages
