"""A caller whose call dropped picks up where they left off when they call back, without saying it all again.

Who "the same caller" is: the caller page keeps a random id for the browser, and the phone network gives the caller's
number; only a digest of either is stored (calls.device_digest), and a browser and a phone number never match each other.
A call back is then one of four things, checked in this order:

1. They were waiting for staff and hung up before anyone joined (within 2 hours, still unresolved): the new call goes
   straight to staff with the same urgency, the earlier request is closed as "called back", and any open call-back
   request for it is withdrawn so nobody rings a caller who is already on the line. Urgent stays urgent, with 112.
2. Their last call finished something (booked, moved, cancelled, joined the waiting list) and ended within a minute of
   it, so they may not have heard the end: the receptionist says it went through, with the day and time.
3. Their last call dropped mid-request (within 30 minutes): the request carries over (department, day, time of day,
   what they wanted) and the receptionist offers to carry on. Identity carries over only for a new booking; changing,
   cancelling or anything behind a code asks for the mobile number (and the code) again. Anything but yes clears it.
   Times on offer are never carried: they are looked up again, so a time someone else took is never promised.
4. Otherwise a normal start.

An earlier call that is still connected (two tabs, or a second line from the same phone) is not "dropped" and carries
nothing. On the phone line the caller's name is never said: a family phone is shared, and caller ids can be wrong.
"""
import hashlib
from datetime import datetime

import audit
import callbacks
import hindi

WINDOW = "30 minutes"
# What finished the earlier call: nothing is left to carry on.
FINISHED = ("booking.succeeded", "hospital.cancelled", "hospital.rescheduled", "waitlist.joined", "handoff.requested")
CARRIED = ("book", "reschedule", "cancel", "check")
DOING = {"book": ("booking", "बुक करने"), "reschedule": ("changing your appointment", "आपकी अपॉइंटमेंट बदलने"),
         "cancel": ("cancelling your appointment", "आपकी अपॉइंटमेंट रद्द करने"),
         "check": ("checking your appointment", "आपकी अपॉइंटमेंट देखने")}
FIRST_HINT = ("I can book, change or cancel an appointment, and answer questions about the hospital.",
              "मैं अपॉइंटमेंट बुक करने, बदलने या रद्द करने में और अस्पताल के बारे में जानकारी देने में मदद कर सकती हूँ।")
FRESH = ("No problem. How can I help you today?",)  # Hindi calls hear it through hindi_replies.txt


def digest(device):
    return hashlib.sha256(("vocura-device:" + device).encode()).hexdigest() if device else None


def caller_key(channel, device="", number=""):
    """Who is calling, as far as the line can tell: the browser's id on the web, the caller's number on the phone."""
    if channel == "phone":
        digits = "".join(ch for ch in number or "" if ch.isdigit())[-10:]
        return digest("tel:" + digits) if len(digits) == 10 and digits[0] in "6789" else None
    return digest(device.strip()) if device and device.strip() else None


# An earlier call counts as over when it was closed, or when nothing has been heard on it for a minute and a half.
OVER = """(k.closed_at IS NOT NULL OR NOT EXISTS (SELECT 1 FROM call_events x WHERE x.call_id=k.id
    AND x.at > now()-interval '90 seconds') AND k.opened_at < now()-interval '90 seconds')"""

STAFF_AGAIN = {
    ("en-IN", False): "Welcome back. Your last call ended while you were waiting for a member of staff, so I have asked "
                      "them to join this call now. Please stay on the line.",
    ("en-IN", True): "Welcome back. You asked for urgent help on your last call, so I have alerted the hospital staff to "
                     "join this call now. Please stay on the line. If this is an emergency, hang up and dial 112 now.",
    ("hi-IN", False): "दोबारा कॉल करने के लिए धन्यवाद। पिछली कॉल स्टाफ से बात होने से पहले कट गई थी, इसलिए मैंने स्टाफ को "
                      "अभी इस कॉल पर जुड़ने के लिए कहा है। कृपया लाइन पर बने रहें।",
    ("hi-IN", True): "दोबारा कॉल करने के लिए धन्यवाद। पिछली कॉल पर आपने ज़रूरी मदद माँगी थी, इसलिए मैंने अस्पताल स्टाफ को "
                     "अभी इस कॉल पर जुड़ने के लिए सूचित किया है। कृपया लाइन पर बने रहें। आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें।",
}


def waiting_for_staff(db, key, call):
    """The latest earlier call from this caller that asked for staff and ended before anyone joined, still unresolved,
    within 2 hours: (call, reason, urgent, summary), or None."""
    return db.execute(f"""SELECT h.call_id, h.reason, h.triage_at IS NOT NULL OR h.reason='Urgency or distress', h.summary
        FROM handoffs h JOIN calls k ON k.id=h.call_id
        WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded AND h.resolved_at IS NULL AND h.joined_at IS NULL
          AND h.requested_at > now()-interval '2 hours' AND (h.ended_at IS NOT NULL OR {OVER})
        ORDER BY h.requested_at DESC LIMIT 1""", (key, call)).fetchone()


def staff_again(db, call, row, language):
    """Close the earlier unanswered request and its call-back (the caller is on the line now), note it on this call, and
    return what the receptionist says first. The caller asks main.request_handoff for the new request itself."""
    previous, reason, urgent, summary = row
    db.execute("""UPDATE handoffs SET resolved_at=now(), resolved_by='vocura', resolution='Caller called back'
        WHERE call_id=%s AND resolved_at IS NULL""", (previous,))
    for (request,) in db.execute("""SELECT id FROM callback_requests WHERE call_id=%s
            AND state IN ('queued','assigned','attempted')""", (previous,)).fetchall():
        db.execute("""UPDATE callback_requests SET state='cancelled', closed_at=now(), closed_by='vocura',
            outcome='Caller called back', phone=NULL WHERE id=%s""", (request,))
        callbacks.event(db, request, "cancelled", by="vocura", note="Caller called back")
    audit.record(db, previous, "handoff.resolved", by="vocura", resolution="Caller called back")
    db.execute("UPDATE calls SET resumed_from=%s, resume_purpose='staff' WHERE id=%s", (previous, call))
    audit.record(db, call, "call.resumed", purpose="staff", urgent=bool(urgent))
    return STAFF_AGAIN[(language, bool(urgent))], reason, summary


DONE_KINDS = ("booking.succeeded", "hospital.cancelled", "hospital.rescheduled", "waitlist.joined")


def finished_before(db, key, call):
    """The latest earlier call from this caller, within 30 minutes, that finished something and ended within a minute of
    it: (kind, operation, slot, department, department_hi), or None. Only the very latest earlier call counts."""
    latest = db.execute(f"""SELECT k.id, k.closed_at, c.department, c.department_hi FROM calls k
        LEFT JOIN clinics c ON c.id=k.clinic
        WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded AND k.opened_at > now()-interval '2 hours' AND {OVER}
        ORDER BY k.opened_at DESC LIMIT 1""", (key, call)).fetchone()
    if not latest:
        return None
    previous, closed, department, department_hi = latest
    row = db.execute("""SELECT kind, data->>'operation', coalesce(data->>'slot', data->>'new', data->>'wanted'), at
        FROM call_events WHERE call_id=%s AND kind=ANY(%s) ORDER BY seq DESC LIMIT 1""", (previous, list(DONE_KINDS))).fetchone()
    if not row:
        return None
    kind, operation, slot, at = row
    last = closed or db.execute("SELECT max(at) FROM call_events WHERE call_id=%s", (previous,)).fetchone()[0]
    if not last or (last - at).total_seconds() > 60 or last < db.execute("SELECT now()-interval '30 minutes'").fetchone()[0]:
        return None
    return kind, operation, slot, department, department_hi


def slot_words(value, hi):
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return ""
    if hi:
        period = hindi.VALUES["AM" if when.hour < 12 else "PM"]
        return f"{day_words(when.date(), True)}, {period} {when:%I:%M} बजे"
    return f"{day_words(when.date(), False)} at {when:%I:%M %p}".replace(" 0", " ")


def finished_words(row, language):
    """What the receptionist says first when the last call finished something just before it ended."""
    kind, operation, slot, department, department_hi = row
    hi = language == "hi-IN"
    what = {"booking.succeeded": operation or "book", "hospital.rescheduled": "reschedule", "hospital.cancelled": "cancel",
            "waitlist.joined": "waitlist"}[kind]
    when = slot_words(slot, hi) if what != "waitlist" else ""
    dept = (department_hi or department) if hi else department
    if hi:
        lines = {"book": f"आपकी पिछली कॉल अपॉइंटमेंट बुक होने के ठीक बाद कट गई थी। आपकी अपॉइंटमेंट बुक हो गई है" + (f": {dept}, {when}" if when and dept else "") + "।",
                 "reschedule": f"आपकी पिछली कॉल अपॉइंटमेंट बदलने के ठीक बाद कट गई थी। आपकी अपॉइंटमेंट बदल दी गई है" + (f": {when}" if when else "") + "।",
                 "cancel": "आपकी पिछली कॉल अपॉइंटमेंट रद्द होने के ठीक बाद कट गई थी। आपकी अपॉइंटमेंट रद्द हो गई है।",
                 "waitlist": "आपकी पिछली कॉल प्रतीक्षा सूची में नाम जुड़ने के ठीक बाद कट गई थी। आप प्रतीक्षा सूची में हैं, और समय खुलते ही हम आपको संदेश भेजेंगे।"}
        return "दोबारा कॉल करने के लिए धन्यवाद। " + lines[what] + " मैं और क्या मदद कर सकती हूँ?"
    lines = {"book": "Your last call ended just after your appointment was booked. It is booked" + (f": {dept}, {when}" if when and dept else "") + ".",
             "reschedule": "Your last call ended just after your appointment was moved. It is now" + (f" on {when}" if when else " changed") + ".",
             "cancel": "Your last call ended just after your appointment was cancelled. It is cancelled.",
             "waitlist": "Your last call ended just after you joined the waiting list. You are on it, and we will text you as soon as a time opens."}
    return "Welcome back. " + lines[what] + " How else can I help?"


def earlier(db, device_digest, call):
    """The latest earlier call from this browser that ended (or was last heard of) within the window and left
    something unfinished, or None. Returns (call, his_patient, clinic, day, period, wants_day, slots_asked, purpose,
    request, name, department, department_hi)."""
    row = db.execute(f"""SELECT k.id, k.his_patient, k.clinic, k.preferred_date, k.period, k.wants_day, k.slots_asked,
            s.purpose, s.request, s.name, c.department, c.department_hi
        FROM calls k LEFT JOIN hospital_sessions s ON s.call_id=k.id LEFT JOIN clinics c ON c.id=k.clinic
        WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded
          AND (k.closed_at > now()-interval '{WINDOW}' OR (k.closed_at IS NULL AND k.opened_at > now()-interval '45 minutes'))
          AND {OVER}
        ORDER BY k.opened_at DESC LIMIT 1""", (device_digest, call)).fetchone()
    if not row:
        return None
    done = db.execute("SELECT 1 FROM call_events WHERE call_id=%s AND kind=ANY(%s) LIMIT 1", (row[0], list(FINISHED))).fetchone()
    purpose = row[7] if row[7] in CARRIED else None
    if done or not (purpose or row[6]):  # nothing asked for yet: a fresh start is just as quick
        return None
    return row


def first_time(db, device_digest, call):
    return not db.execute("SELECT 1 FROM calls WHERE device_digest=%s AND id<>%s LIMIT 1", (device_digest, call)).fetchone()


def day_words(day, hi):
    if hi:
        return f"{hindi.VALUES[day.strftime('%A')]}, {day.day} {hindi.VALUES[day.strftime('%B')]}"
    return f"{day:%A}, {day.day} {day:%B}"


def carry(db, call, row, language, say_name=True):
    """Copy the unfinished request onto the new call and return what the receptionist says after the greeting."""
    previous, patient, clinic, day, period, wants, asked, purpose, request, name, department, department_hi = row
    purpose = purpose if purpose in CARRIED else "book"
    keep_identity = purpose == "book" and patient is not None
    db.execute("""UPDATE calls SET clinic=coalesce(%s, clinic), preferred_date=%s, period=%s, wants_day=%s, slots_asked=%s, his_patient=%s,
        resumed_from=%s, resume_purpose=%s, resume_request=%s, resume_pending=true WHERE id=%s""",
               (clinic, day, period, wants, asked, patient if keep_identity else None, previous, purpose, request, call))
    if keep_identity:
        db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,patient,name) VALUES (%s,'done','book',%s,%s)
            ON CONFLICT (call_id) DO NOTHING""", (call, patient, name))
    audit.record(db, call, "call.resumed", purpose=purpose)
    hi = language == "hi-IN"
    first = name.split()[0] if keep_identity and name and say_name else ""
    what = DOING[purpose][int(hi)]
    if purpose == "book" and department:
        dept = (department_hi or department) if hi else department
        when = f" for {day_words(day, False)}" if day and not hi else f" {day_words(day, True)} के लिए" if day else ""
        what = f"{dept}{when} की अपॉइंटमेंट बुक करने" if hi else f"booking {dept}{when}"
    if hi:
        return f"दोबारा कॉल करने के लिए धन्यवाद{', ' + first if first else ''}। पिछली कॉल {what} से पहले कट गई थी। क्या हम वहीं से आगे बढ़ें?"
    return f"Welcome back{', ' + first if first else ''}. Your last call ended before we finished {what}. Shall we carry on?"


def pending(db, call):
    row = db.execute("SELECT resume_purpose, resume_request, his_patient FROM calls WHERE id=%s AND resume_pending",
                     (call,)).fetchone()
    return row


def settle(db, call, accepted):
    """The caller answered the offer to carry on. Without a yes, nothing carried over stays on this call."""
    if accepted:
        db.execute("UPDATE calls SET resume_pending=false WHERE id=%s", (call,))
        return
    db.execute("""UPDATE calls SET resume_pending=false, his_patient=NULL, slots_asked=false, wants_day=NULL,
        preferred_date=NULL, period='any', offered=NULL WHERE id=%s""", (call,))
    db.execute("DELETE FROM hospital_sessions WHERE call_id=%s", (call,))
