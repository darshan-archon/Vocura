"""A caller whose call dropped before they finished picks up where they left off when they call back soon after.

The caller page keeps a random id for the browser; only its digest is stored. A new call from the same browser within
30 minutes of an unfinished one carries the request over (department, day, time of day, and what they wanted to do),
and the receptionist offers to carry on. Identity carries over only for a new booking; changing, cancelling or anything
behind a code asks for the mobile number (and the code) again. Saying anything but yes clears what was carried.
The phone line is not covered: the phone bridge does not pass the caller's number."""
import hashlib

import audit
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


def earlier(db, device_digest, call):
    """The latest earlier call from this browser that ended (or was last heard of) within the window and left
    something unfinished, or None. Returns (call, his_patient, clinic, day, period, wants_day, slots_asked, purpose,
    request, name, department, department_hi)."""
    row = db.execute(f"""SELECT k.id, k.his_patient, k.clinic, k.preferred_date, k.period, k.wants_day, k.slots_asked,
            s.purpose, s.request, s.name, c.department, c.department_hi
        FROM calls k LEFT JOIN hospital_sessions s ON s.call_id=k.id LEFT JOIN clinics c ON c.id=k.clinic
        WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded
          AND (k.closed_at > now()-interval '{WINDOW}' OR (k.closed_at IS NULL AND k.opened_at > now()-interval '45 minutes'))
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


def carry(db, call, row, language):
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
    first = name.split()[0] if keep_identity and name else ""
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
