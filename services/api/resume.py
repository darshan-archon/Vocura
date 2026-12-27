"""A device match is a continuity hint only. Require a closed call, consent and fresh identity.
Keep unresolved callbacks until staff review them. Matching a shared phone cannot settle a duty of care.
"""
import hmac
import os

import audit
from reception import event_call

WINDOW = "30 minutes"
# What finished the earlier call: nothing is left to carry on.
FINISHED = ("call.withdrawn", "booking.unknown", "hospital.change_unconfirmed", "booking.succeeded", "hospital.cancelled", "hospital.rescheduled", "waitlist.joined", "handoff.requested")
CARRIED = ("book", "reschedule", "cancel", "check")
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

PROMPT = {"en-IN": "Welcome back. Shall we continue the previous request, or start fresh?",
          "hi-IN": "दोबारा कॉल करने के लिए धन्यवाद। पिछला अनुरोध जारी रखें या नई शुरुआत करें?"}

# Describe only what is happening on this line, never a previous caller's condition.
STAFF_AGAIN = {
    ("en-IN", False): "I have asked hospital staff to join this call. Please stay on the line.",
    ("en-IN", True): "I have asked hospital staff to join this call. If you need urgent help, hang up and dial 112 now.",
    ("hi-IN", False): "मैंने अस्पताल के स्टाफ को इस कॉल पर बुलाया है। कृपया लाइन पर बने रहें।",
    ("hi-IN", True): "मैंने अस्पताल के स्टाफ को इस कॉल पर बुलाया है। आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें।",
}


def waiting_for_staff(db, key, call):
    """The latest earlier call from this caller that asked for staff and ended before anyone joined, still unresolved,
    within 2 hours: (call, reason, urgent), or None. Only urgent requests, and those whose safety check failed: after any other
    one the next call starts normally, and the request itself stays on the staff list (owner, 27 December 2026)."""
    return db.execute(f"""SELECT h.call_id, h.reason, h.triage_at IS NOT NULL OR h.reason='Urgency or distress'
        FROM handoffs h JOIN calls k ON k.id=h.call_id
        WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded AND h.resolved_at IS NULL AND h.confirmed_at IS NULL
          AND (h.triage_at IS NOT NULL OR h.reason IN ('Urgency or distress','Safety screening unavailable'))
          AND h.requested_at > now()-interval '2 hours' AND (h.ended_at IS NOT NULL OR {OVER})
        AND NOT EXISTS (SELECT 1 FROM calls newer WHERE newer.resumed_from=k.id
              AND newer.resume_purpose='staff' AND newer.closed_at IS NULL)
        ORDER BY (h.triage_at IS NOT NULL OR h.reason='Urgency or distress') DESC, h.requested_at DESC LIMIT 1 FOR UPDATE OF h""", (key, call)).fetchone()


def staff_again(db, call, row, language):
    """Link attempts without resolving an unverified caller's previous obligations."""
    previous, reason, urgent = row
    db.execute("UPDATE calls SET resumed_from=%s, resume_purpose='staff' WHERE id=%s", (previous, call))
    audit.record(db, call, "call.resumed", purpose="staff", urgent=bool(urgent))
    return STAFF_AGAIN[(language, bool(urgent))], "Urgency or distress" if urgent else reason


DONE_KINDS = ("booking.succeeded", "hospital.cancelled", "hospital.rescheduled", "waitlist.joined")


def latest(db, key, call):
    """Admission is serialized by the API. Never reach around a live tab or a newer call."""
    return db.execute("""SELECT k.id, k.closed_at, k.resumed_from, k.resume_purpose, k.his_patient
        FROM calls k WHERE k.device_digest=%s AND k.id<>%s AND NOT k.seeded
        AND NOT EXISTS (SELECT 1 FROM calls a WHERE a.id<>%s AND a.device_digest=k.device_digest
                        AND NOT a.seeded AND a.closed_at IS NULL)
        ORDER BY k.opened_at DESC LIMIT 1""", (key, call, call)).fetchone()


def finished_before(db, prior):
    if not prior:
        return False
    return db.execute("""SELECT 1 FROM call_events WHERE call_id=%s AND kind=ANY(%s)
        AND at >= %s - interval '60 seconds' AND %s > now()-interval '30 minutes' LIMIT 1""",
                      (prior[0], list(DONE_KINDS), prior[1], prior[1])).fetchone()


def finished_words(language):
    return ("दोबारा कॉल करने के लिए धन्यवाद। दोबारा अनुरोध करने से पहले स्टाफ से जाँच कराएँ। अपॉइंटमेंट जाँचने के लिए कहें, मेरी अपॉइंटमेंट बताओ।"
            if language == "hi-IN" else
            "Welcome back. If your last call was interrupted, ask staff to check before repeating a request. "
            "You can also say check my appointment.")


def source(db, key, previous):
    # A terminal event wins over any stale prompt or preferences. Only a
    # pointer and an administrative purpose may cross calls before verification.
    return db.execute(f"""SELECT k.id, CASE WHEN s.purpose=ANY(%s) THEN s.purpose
            WHEN k.slots_asked THEN 'book' END, k.his_patient
        FROM calls k LEFT JOIN hospital_sessions s ON s.call_id=k.id
        WHERE k.id=%s AND k.device_digest=%s AND NOT k.identity_disputed
        AND k.closed_at > clock_timestamp()-interval '{WINDOW}' AND NOT k.seeded
        AND coalesce(s.stage,'') <> 'failed'
        AND NOT EXISTS (SELECT 1 FROM call_events WHERE call_id=k.id AND kind=ANY(%s))
        AND NOT EXISTS (SELECT 1 FROM bookings WHERE call_id=k.id)
        AND NOT EXISTS (SELECT 1 FROM pending_screens WHERE call_id=k.id)""",
        (list(CARRIED), previous, key, list(FINISHED))).fetchone()


def earlier(db, key, prior):
    if not prior:
        return None
    previous, _, parent, purpose, patient = prior
    current = source(db, key, previous)
    if not current:
        return None
    if parent and purpose in CARRIED and patient is None:
        # A second disconnect before verification keeps the original clock.
        current = source(db, key, parent)
    return current if current and current[1] else None


def first_time(db, device_digest, call):
    return not db.execute("SELECT 1 FROM calls WHERE device_digest=%s AND id<>%s LIMIT 1", (device_digest, call)).fetchone()


def carry(db, call, row, language):
    previous, purpose, _ = row
    db.execute("""UPDATE calls SET resumed_from=%s, resume_purpose=%s, resume_pending=true WHERE id=%s""",
               (previous, purpose, call))
    audit.record(db, call, "call.resumed", purpose=purpose, step="offered")
    return PROMPT[language]


DROPPED = {"my call dropped", "we got disconnected", "my call got disconnected", "the call got cut",
           "my call was cut off", "my call was disconnected", "कॉल कट गई थी", "call cut gaya"}


def late_offer(db, call, language, handoff):
    """A quick redial may beat the room-absence check. Never close a live call by inference."""
    current = db.execute("""SELECT device_digest,opened_at FROM calls c WHERE id=%s AND NOT identity_disputed
        AND resumed_from IS NULL AND his_patient IS NULL AND NOT slots_asked AND registry_mode IS NULL
        AND NOT EXISTS (SELECT 1 FROM hospital_sessions WHERE call_id=c.id)
        AND NOT EXISTS (SELECT 1 FROM call_events WHERE call_id=c.id AND kind IN
                        ('call.resumed','call.withdrawn','handoff.requested'))""", (call,)).fetchone()
    if current and current[0]:
        prior = latest(db, current[0], call)
        if prior and prior[1] >= current[1]:
            staff = waiting_for_staff(db, current[0], call)
            if staff:
                _, reason = staff_again(db, call, staff, language)
                return handoff(db, call, reason)
            unfinished = earlier(db, current[0], prior)
            if unfinished:
                welcome = carry(db, call, unfinished, language)
                db.execute("UPDATE calls SET welcome=%s WHERE id=%s", (welcome,call))
                return PROMPT["en-IN"]
    return "I cannot safely resume that call yet. Say staff for help or tell me what you need."


def pending(db, call):
    return db.execute("SELECT resume_purpose FROM calls WHERE id=%s AND resume_pending",
                      (call,)).fetchone()


def forget(db, call):
    db.execute("""UPDATE calls SET resume_pending=false, resume_purpose=NULL, resume_request=NULL,
        resumed_from=NULL, welcome=NULL WHERE id=%s AND resume_purpose IS DISTINCT FROM 'staff'""", (call,))


def valid_origin(db, call):
    row = db.execute("""SELECT device_digest,resumed_from,resume_purpose FROM calls
        WHERE id=%s AND NOT identity_disputed AND resume_purpose=ANY(%s)""", (call, list(CARRIED))).fetchone()
    if not row:
        return None
    old = source(db, row[0], row[1])
    if old and old[1] == row[2]:
        return old
    forget(db, call)
    return None


def accept(db, call):
    old = valid_origin(db, call)
    if not old:
        return None
    db.execute("UPDATE calls SET resume_pending=false, welcome=NULL WHERE id=%s", (call,))
    audit.record(db, call, "call.resumed", purpose=old[1], step="accepted")
    return old[1]


def after_verification(db, call, patient, purpose):
    """Called only after fresh hospital verification. Never import consent, grants or a slot."""
    if not db.execute("SELECT 1 FROM calls WHERE id=%s AND resume_purpose=ANY(%s)",
                      (call, list(CARRIED))).fetchone():
        return purpose
    old = valid_origin(db, call)
    if not old or old[1] != purpose or old[2] != patient:
        forget(db, call)
        # A new registration can start a new booking without inheriting
        # any medical context. A different record cannot resume a change.
        return "book" if old and old[2] is None and purpose == "book" else "identify"
    if purpose == "book":
        db.execute("""UPDATE calls c SET
            clinic=CASE WHEN c.doctor_choice IS NULL AND d.active THEN p.clinic ELSE c.clinic END,
            doctor_choice=CASE WHEN c.doctor_choice IS NULL AND d.active THEN p.doctor_choice ELSE c.doctor_choice END,
            preferred_date=coalesce(c.preferred_date, CASE WHEN p.preferred_date >=
                (now() AT TIME ZONE 'Asia/Kolkata')::date THEN p.preferred_date END),
            period=CASE WHEN c.period='any' AND c.preferred_date IS NULL THEN p.period ELSE c.period END
            FROM calls p JOIN clinics d ON d.id=p.clinic WHERE c.id=%s AND p.id=%s""", (call,old[0]))
        if event := event_call.current():
            event.carry_over(old[0])
    audit.record(db, call, "call.resumed", purpose=purpose, step="verified")
    return purpose
