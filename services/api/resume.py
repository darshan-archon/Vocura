"""A device match is a continuity hint only. Require a closed call, consent and fresh identity.
Keep unresolved callbacks until staff review them. Matching a shared phone cannot settle a duty of care.
"""
import hmac
import os
from datetime import datetime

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
    key = os.getenv("RESUME_KEY") or os.environ["SERVICE_TOKEN"]
    return hmac.digest(key.encode(), ("resume:v2:" + device).encode(), "sha256").hex() if device else None


def caller_key(channel, device="", number=""):
    """Who is calling, as far as the line can tell: the browser's id on the web, the caller's number on the phone."""
    if channel == "phone":
        digits = "".join(ch for ch in number or "" if ch.isdigit())[-10:]
        return digest("tel:" + digits) if len(digits) == 10 and digits[0] in "6789" else None
    return digest("web:" + device.strip()) if device and device.strip() else None


# No inference from quiet audio or an idle event log.
OVER = "k.closed_at IS NOT NULL"

STAFF_AGAIN = {
    ("en-IN", False): "Welcome back. Your last call ended while you were waiting for a member of staff, so I have asked "
                      "them to join this call now. Please stay on the line.",
    ("en-IN", True): "Welcome back. You asked for urgent help on your last call, so I have asked hospital staff to "
                     "join this call now. Please stay on the line. If this is an emergency, hang up and dial 112 now.",
    ("hi-IN", False): "दोबारा कॉल करने के लिए धन्यवाद। पिछली कॉल स्टाफ से बात होने से पहले कट गई थी, इसलिए मैंने स्टाफ को "
                      "अभी इस कॉल पर जुड़ने के लिए कहा है। कृपया लाइन पर बने रहें।",
    ("hi-IN", True): "दोबारा कॉल करने के लिए धन्यवाद। पिछली कॉल पर आपने ज़रूरी मदद माँगी थी, इसलिए मैंने अस्पताल स्टाफ को "
                     "अभी इस कॉल पर जुड़ने के लिए कहा है। कृपया लाइन पर बने रहें। आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें।",
}


def waiting_for_staff(db, key, call):
    """The latest earlier call from this caller that asked for staff and ended before anyone joined, still unresolved,
    within 2 hours: (call, reason, urgent, summary), or None."""
    return db.execute(f"""SELECT h.call_id, h.reason, h.triage_at IS NOT NULL OR h.reason='Urgency or distress', h.summary
        FROM handoffs h JOIN calls k ON k.id=h.call_id
        WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded AND h.resolved_at IS NULL AND h.confirmed_at IS NULL
          AND h.requested_at > now()-interval '2 hours' AND (h.ended_at IS NOT NULL OR {OVER})
        AND NOT EXISTS (SELECT 1 FROM calls newer WHERE newer.resumed_from=k.id
              AND newer.resume_purpose='staff' AND newer.closed_at IS NULL)
        ORDER BY h.requested_at DESC LIMIT 1 FOR UPDATE OF h""", (key, call)).fetchone()


def staff_again(db, call, row, language):
    """Link attempts without resolving an unverified caller's previous obligations."""
    previous, reason, urgent, summary = row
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
    # The old event may be stale, and the phone may be shared.
    return ("दोबारा कॉल करने के लिए धन्यवाद। पिछली जानकारी जाँचने के लिए स्टाफ से बात करें। मैं कैसे मदद कर सकती हूँ?"
            if language == "hi-IN" else
            "Welcome back. If your last call was interrupted, ask staff to check before repeating a request. How can I help?")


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
    """Keep only a pointer until consent. Never copy the patient, name, offer or raw request."""
    previous, purpose = row[0], row[7] if row[7] in CARRIED else "book"
    db.execute("""UPDATE calls SET resumed_from=%s, resume_purpose=%s, resume_pending=true WHERE id=%s""",
               (previous, purpose, call))
    audit.record(db, call, "call.resumed", purpose=purpose)
    return ("दोबारा कॉल करने के लिए धन्यवाद। पिछला अनुरोध जारी रखें या नई शुरुआत करें?"
            if language == "hi-IN" else "Welcome back. Shall we continue the previous request, or start fresh?")


def pending(db, call):
    row = db.execute("SELECT resume_purpose, resume_request, his_patient FROM calls WHERE id=%s AND resume_pending",
                     (call,)).fetchone()
    return row


def settle(db, call, accepted):
    """The caller answered the offer to carry on. Without a yes, nothing carried over stays on this call."""
    if accepted:
        db.execute("""UPDATE calls c SET resume_pending=false,clinic=p.clinic,doctor_choice=p.doctor_choice,
            preferred_date=CASE WHEN p.preferred_date >= (now() AT TIME ZONE 'Asia/Kolkata')::date THEN p.preferred_date END,
            period=p.period FROM calls p WHERE c.id=%s AND c.resumed_from=p.id""",(call,))
        return
    db.execute("""UPDATE calls SET resume_pending=false, resume_purpose=NULL, resume_request=NULL, resumed_from=NULL,
        welcome=NULL WHERE id=%s""", (call,))
    db.execute("DELETE FROM hospital_sessions WHERE call_id=%s", (call,))
