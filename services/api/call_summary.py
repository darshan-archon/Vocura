"""What a call was about, what came of it and what is left to do, for the staff desk and the caller's own page.

Every word comes from what the call recorded: the goals the listener found in each turn, the hospital writes that
succeeded, the guide answers given and the handoff. The language model is not asked to write it. A small model can add
a detail nobody said, which must never reach a hospital record, and its extra prompt would push the ones kept warm for
live callers out of the model's memory (main.keep_warm).

    wanted   "Asked about visiting hours and parking. Wanted to cancel a visit."
    did      [{"text": "Booked Dr Kavita Iyer (General Medicine) for Wed 23 Dec, 9:30 am", "kind": "done"}, ...]
    next     {"text": "Call them back. They hung up before staff answered.", "todo": True}
    line     the one line a list shows
    now      while they are on the line: "Giving their mobile number"
    words    the caller's own sentence that says most, if there is one
"""
from collections import defaultdict
from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg

import on_behalf
import permission
import spoken_time

INDIA = ZoneInfo("Asia/Kolkata")

TOPIC = {"payment_methods": "how to pay", "consultation_fee": "the consultation fee", "opd_hours": "clinic hours",
         "visiting_hours": "visiting hours", "report_collection": "collecting reports", "report_timing": "when reports are ready",
         "followup_papers": "papers for a follow-up", "referral_papers": "referral papers", "check_in": "checking in",
         "billing_process": "billing", "registration_policy": "registering", "booking_policy": "how booking works",
         "cancellation_policy": "how cancelling works", "visit_preparation": "preparing for a visit",
         "visit_planning": "planning a visit", "documents": "what to bring"}
DEPARTMENT = {"general": "General Medicine", "eye": "Ophthalmology", "child": "Paediatrics", "bone": "Orthopaedics",
              "ent": "ENT", "skin": "Dermatology"}
WANT = {"book": "to book a visit", "cancel": "to cancel a visit", "reschedule": "to move a visit",
        "check": "to check a visit", "bill": "to know about a bill", "report": "to know about a lab report",
        "queue": "to know their place in the queue"}
UNANSWERED = {"unavailable", "blocked"}
ASKED_BACK = {"clarify", "open", "pending"}  # raised, but not answered on the call
WHY = {"Caller requested staff": "Asked for a person", "Urgency or distress": "Urgent",
       "Patient verification failed": "Could not confirm who they are",
       "Patient verification needs staff assistance": "Could not confirm who they are",
       "Patient verification requested": "Staff need to confirm who they are",
       "Patient identity correction": "The name on the record was wrong",
       "Existing patient record lookup requested": "Needed a patient record looked up",
       "Patient record review requested": "Needed a patient record looked up",
       "Safety screening unavailable": "Could not check whether it was urgent",
       "Clinical question for staff": "Had a medical question for staff",
       "Audio check unanswered": "The line went quiet", "Unclear response to audio check": "The line was unclear",
       "Repeated unclear speech": "The line was unclear", "Needs staff assistance": "Needed a person",
       permission.REASON: "Check they may book for this patient",
       "Hospital booking system not answering": "The hospital's booking system did not answer"}
STEP = {"phone": "Giving their mobile number", "confirm_phone": "Checking their mobile number", "dob": "Giving their date of birth",
        "relation": "Saying who the patient is to them", "who": "Saying which family member it is for", "whose": "Saying who the next visit is for", "name": "Giving their name", "confirm_name": "Checking registration details",
        "new_dob": "Registering as a new patient", "code": "Reading out the code we texted",
        "move": "Choosing a new time for the visit", "cancel": "Confirming the cancellation"}
CHOOSING = {"department": "Choosing a department", "doctor": "Choosing a doctor"}
GREETINGS = {"hello", "hi", "hey", "yes", "no", "ok", "okay", "thanks", "thank", "bye", "namaste", "नमस्ते", "हाँ", "हां", "नहीं"}


def day_time(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    return f"{value:%a} {value.day} {value:%b}, {value.hour % 12 or 12}:{value:%M} {'am' if value.hour < 12 else 'pm'}"


def passed(value, now):
    try:
        value = datetime.fromisoformat(value) if isinstance(value, str) else value
        return value.replace(tzinfo=None) < now
    except ValueError:
        return False


def listed(items):
    items = list(dict.fromkeys(items))
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def topic(goal, doctors):
    """(topic in plain words, "yes" | "no" | "open") for a question, or None for a goal that is not a question."""
    kind, subject, outcome = goal[0], str(goal[1] or ""), goal[5]
    group, _, value = subject.partition(":")
    department = DEPARTMENT.get(value) if group == "dept" else None
    if kind == "info":
        words = (department or doctors.get(value, "a doctor") if group in ("dept", "doctor")
                 else value.replace("_", " ") if group == "unknown" else TOPIC.get(subject, subject.replace("_", " ")))
    elif kind == "directory":
        words = f"{department} doctors" if department else "which doctors we have"
        if group == "unknown":
            return value.replace("_", " ") + ", which we do not have", "yes"
    elif kind == "dept_location":
        words = f"where {department} is" if department else "where to go"
    elif kind == "availability":
        words = f"when {doctors[value]} is free" if value in doctors else f"free times in {department}" if department else "free times"
    elif kind == "private_contact":
        return "a doctor's personal number", "yes"
    else:
        return None
    return (words, "no" if outcome in UNANSWERED else "open" if outcome in ASKED_BACK else "yes") if words else None


def quote(words):
    """The caller's words as a sentence of ours: a question keeps its own mark instead of gaining a full stop."""
    words = words.rstrip(".। ")
    return f"“{words}”" + ("" if words.endswith(("?", "!")) else ".")


def quoted(turns):
    """The caller's own sentence that says most about the call: a symptom first, else the first real sentence."""
    said = [(text, detail or {}) for text, detail in turns if text]
    real = [text for text, _ in said if len(text.split()) >= 3 and "•" not in text
            and any(word.strip(".,!?।").lower() not in GREETINGS for word in text.split())]
    return next((text for text, detail in said if detail.get("symptom") and text in real), real[0] if real else "")[:220]


def doing(turns, bookings, session, handoff, offer, choice):
    """What the caller is doing at this moment, for staff who look at the call or pick it up."""
    if handoff and not handoff.get("resolved"):
        return f"Talking to {person(handoff.get('owner'))}" if handoff.get("joined") else "Waiting for staff to pick up"
    if offer:
        return "Deciding on " + ", ".join(filter(None, [offer.get("doctor"), day_time(offer["starts"])]))
    if session and session.get("stage") in STEP:
        return STEP[session["stage"]]
    if any(not b["cancelled"] for b in bookings):
        return "Visit booked, still talking"
    return CHOOSING.get(choice) or ("Asking questions" if turns else "Just connected")


def day(value):
    try:
        value = datetime.fromisoformat(value)
    except ValueError:
        return value
    return f"{value:%a} {value.day} {value:%b}"


def handoff_context(session, offer):
    """Only current, structured details. A record match is not permission to change a visit."""
    if not session or session.get("purpose") not in ("book", "reschedule", "cancel"):
        return []
    if session.get("disputed"):
        return ["Confirm the patient's identity with staff before continuing."]
    if session.get("change_ref"):
        return []
    matched = session.get("matched")
    details = []
    if session.get("stage") == "code":
        details.append("Phone code pending")
    elif matched:
        details.append("Phone code confirmed on this call" if session.get("confirmed") else "Patient record matched")
    elif session.get("stage") in ("phone", "confirm_phone", "dob", "name", "confirm_name", "new_dob", "failed", "who"):
        details.append("Patient check unfinished")
    if matched and session.get("current"):
        details.append("Current visit · " + ", ".join(filter(None, [session.get("current_doctor"), day_time(session["current"])])))
    if session.get("purpose") != "cancel":
        preferred = [session.get("doctor")]
        if session.get("day"):
            preferred.append(day(str(session["day"])))
        try:
            clock = spoken_time.read_note(session.get("clock"))
        except ValueError:
            clock = None
        if clock and clock[1] in ("at", "before", "after"):
            preferred.append(f"{clock[1]} {clock[0]:%I:%M %p}")
        elif session.get("period") in ("morning", "afternoon", "evening"):
            preferred.append(session["period"])
        if any(preferred):
            details.append("Looking for · " + ", ".join(filter(None, preferred)))
        if offer and session["purpose"] == "book":
            details.append("Offered · " + day_time(offer["starts"]) + " (unconfirmed)")
    return details


def calling_back(events):
    """(what happened, its kind, what is left to do) for a call-back or a message left on this call, or None."""
    trail = [(kind.split(".", 1)[1], data) for kind, data in events if kind.startswith("callback.") and kind != "callback.noted"]
    if not trail:
        return None
    last, data = trail[-1]
    number = any(d.get("number") for _, d in trail)
    who = person(next((d["by"] for _, d in reversed(trail) if d.get("by")), None))
    if last == "completed":
        return (f"{who} called them back" if data.get("result") == "reached" else f"{who} read their message", "staff", None)
    if last == "unreachable":
        return "Called back, could not reach them", "quiet", None
    if last == "cancelled":
        return "The call back was cancelled", "quiet", None
    if last == "answered":
        return "They answered our WhatsApp message", "open", "Read their answer. It is on the home page."
    if last == "messaged" and data.get("result") == "sent":
        return f"{who} sent them a WhatsApp message", "open", "Call them if they do not answer."
    if last == "attempted":
        return "Called back, no answer yet", "open", "Try calling them again."
    if not number:
        return "Left a message for staff", "done", "Read the message they left. It is on the home page."
    return ("Left a message for staff and a number" if data.get("source") == "handoff" else
            "Asked for a call back" if last == "requested" else f"{who} is calling them back"), "open", "Call them back. It is on the home page."


def person(username):
    """A sign-in name as staff say it: arun.demo is Arun."""
    return username.split(".")[0].replace("_", " ").title() if username else "Staff"


def build(call, *, turns=(), events=(), bookings=(), session=None, handoff=None, live=False, doctors=None, now=None,
          offer=None, choice=None, relations=None, standing=None):
    """The summary of one call from its rows. Pure, so it can be tested without a database."""
    doctors, now = doctors or {}, now or datetime.now(INDIA).replace(tzinfo=None)
    kinds = {kind for kind, _ in events}
    asked, missed, loose, wants, stopped, planned = [], [], [], [], False, False
    words = quoted(turns)
    for _, detail in turns:
        detail = detail or {}
        for goal in (detail.get("plan") or {}).get("goals") or []:
            if not isinstance(goal, list) or len(goal) < 6:
                continue
            planned = True
            found = topic(goal, doctors)
            if found:
                {"yes": asked, "no": missed, "open": loose}[found[1]].append(found[0])
            elif goal[0] in ("book", "cancel", "reschedule") and goal[5] != "declined":
                wants.append(goal[0])
            elif goal[0] == "check_booking":
                wants.append("check")
            elif goal[0] == "abandon":
                stopped = True
    if not planned:  # calls from before plans were recorded: the guide answers they were given
        asked += [data["heading"].lower() for kind, data in events if kind == "knowledge.answered" and data.get("heading")]
    purpose = session and session.get("purpose")
    if purpose in WANT:
        # The desk settled on this one. A sentence that mentions a booking to cancel is not also a wish to book.
        wants = [purpose] + [w for w in wants if w != "book" and w != purpose]
    asked = list(dict.fromkeys(asked))
    missed = [m for m in dict.fromkeys(missed) if m not in asked]
    loose = [m for m in dict.fromkeys(loose) if m not in asked + missed]
    sentences = []
    if asked or missed or loose:
        sentences.append(("Asking about " if live else "Asked about ") + listed(asked + missed + loose) + ".")
    if wants:
        sentences.append(("Wants " if live else "Wanted ") + listed([WANT[w] for w in wants]) + ".")
    again = next((data for kind, data in events if kind == "call.resumed" and data.get("purpose") == "staff"), None)
    if again and not sentences and not words:    # nothing said on this call, yet it is known why they rang
        sentences.append(("Rang back" if not live else "Ringing back") + " after an earlier "
                         + ("urgent call" if again.get("urgent") else "call") + " that staff had not answered.")
    alarm = handoff and handoff.get("urgent") and (handoff.get("said") or words)
    if alarm:                                        # what they said that needed someone comes before anything they asked
        sentences.insert(0, "They said " + quote(alarm))
    elif not sentences and words:
        sentences.append("They said " + quote(words))

    did, visit, line = [], None, ""
    def done(text, kind="done", **more):
        did.append({"text": text, "kind": kind, **more})

    for kind, data in events:
        if kind == "hospital.registered" and data.get("created"):
            done(f"Registered as a new patient, MRN {data.get('mrn')}")
    several = len({b.get("patient") for b in bookings}) > 1
    for b in bookings:
        for_whom = f" for {b['name']}" if several and b.get("name") else ""
        who = b["doctor"] + (f" ({b['department']})" if b.get("department") else "") if b.get("doctor") else "a visit"
        if b["cancelled"]:
            text = f"Booked {who}{for_whom}, then cancelled it"
        else:
            visit = b["starts"]
            text = f"Booked {who}{for_whom}" + ((f", {day_time(b['starts'])}" if for_whom else f" for {day_time(b['starts'])}") if b["starts"] else "")
        done(text)
        line = line or text
    made = [b for b in bookings if not b["cancelled"]]
    if len(made) > 1:
        line = f"Booked {len(made)} visits: " + ", ".join(b["doctor"] + (f" for {b['name']}" if several and b.get("name") else "") for b in made if b.get("doctor"))
    if session and session.get("change_ref"):
        if session.get("cancelled"):
            text, visit = f"Cancelled visit {session['change_ref']}", None
        else:
            visit = session.get("changed_to")
            text = f"Moved visit {session['change_ref']}" + (f" to {day_time(visit)}" if visit else "")
        done(text)
        line = text
    for kind, data in events:
        if kind == "waitlist.joined":
            done(f"Put on the waiting list for {day(data.get('wanted') or '')}")
        elif kind == "waitlist.moved":
            visit = data.get("slot") or visit
            done(f"A time opened on the day they wanted. Moved to {day_time(data.get('slot') or '')}")
    if asked:
        total = len(asked + missed + loose)
        done("Answered " + ("their question" if total == 1 else ("both questions" if total == 2 else f"all {total} questions") if len(asked) == total
                            else f"{len(asked)} of {total} questions"))
    if asked and "book" in wants and not (bookings or visit or live or stopped or handoff or {"booking.failed", "booking.unknown", "booking.not_made"} & kinds):
        done("No visit was booked", "quiet")
    if missed:
        done("Not in the hospital guide: " + listed(missed), "open")
    if stopped and not visit:
        done("They decided not to go ahead", "quiet")
    if {"booking.failed", "booking.unknown"} & kinds and not visit:
        done("The booking did not go through", "open")
    if "hospital.verification_failed" in kinds and "hospital.identified" not in kinds:
        done("Could not confirm who they are", "open")

    ring, todo = calling_back(events), None
    if handoff:
        urgent, joined, ended, resolved, owner, reason = (handoff.get(k) for k in ("urgent", "joined", "ended", "resolved", "owner", "reason"))
        why = "Urgent" if urgent else WHY.get(reason, reason or "Needed a person")
        settled = visit and reason in ("Audio check unanswered", "Unclear response to audio check") and not urgent
        note = "" if ring else (handoff.get("note") or "").strip().rstrip(".")
        if joined:
            done(f"{why}. {person(owner)} spoke with them", "staff", handoff=True)
            if note:
                done(note, handoff=True)
        elif resolved:
            done(f"{why}. {note or 'Staff followed up afterwards'}", "staff", handoff=True)
        elif settled:
            done(f"{why} after the visit was booked", "quiet", handoff=True)
        elif ended:
            reach = handoff.get("reach", True)
            done(f"{why}. They hung up before staff answered" + ("" if reach else " and left no number"), "open", handoff=True)
            todo = "Call them back. They hung up before staff answered." if reach else None
        else:
            done(f"{why}. Waiting for staff", "open", handoff=True)
            todo = "Someone needs to pick up this call."
    if ring:
        done(ring[0], ring[1])
        todo = todo or ring[2]
    if not todo and "booking.not_made" in kinds and not visit and not stopped:
        todo = "Call them back. The hospital's booking system did not answer, so their visit was not booked."
    elif not todo and "booking.unknown" in kinds and "booking.reconciled" not in kinds and not visit:
        todo = "Check the hospital book. We could not confirm whether the booking went through."
    if not did:
        done("Still talking" if live else "Hung up without saying anything" if not sentences else "Nothing was booked or changed", "quiet")

    if live:
        following = {"text": "Still on the line.", "todo": bool(todo)}
    elif todo:
        following = {"text": todo, "todo": True}
    elif missed:
        following = {"text": "Add the missing answer to the hospital guide.", "todo": True}
    elif visit and passed(visit, now):
        following = {"text": f"The visit was on {day_time(visit)}.", "todo": False}
    elif visit:
        following = {"text": f"They come in on {day_time(visit)}. A reminder goes out the day before.", "todo": False}
    else:
        following = {"text": "Nothing left to do.", "todo": False}

    if not line:
        open_item = next((d["text"] for d in did if d["kind"] in ("open", "staff") and handoff), "")
        about = quote(alarm or words) if sentences and sentences[0].startswith("They said") else sentences[-1 if wants else 0] if sentences else ""
        line = " ".join(filter(None, [about, open_item])) or did[0]["text"]
    silent = "Has not said what they need yet." if live else "They did not say anything we could make out."
    return {"call": str(call), "wanted": " ".join(filter(None, [" ".join(sentences) or silent, on_behalf.words(relations), permission.words(relations, standing)])), "did": did,
            "now": doing(turns, bookings, session, handoff, offer, choice) if live else None, "next": following, "line": line.rstrip("."), "words": words or None,
            "context": handoff_context(session, offer) if live and handoff and not (
                handoff.get("urgent") or handoff.get("resolved") or stopped or visit) else [],
            "answered": bool(asked) and "book" not in wants}


def summaries(db, calls):
    """{call id: summary} for many calls with one query per table."""
    calls = [str(c) for c in calls]
    if not calls:
        return {}
    doctors = {str(i): name for i, name in db.execute("SELECT id, clinician FROM clinics WHERE source='hospital'")}
    turns, events, bookings = defaultdict(list), defaultdict(list), defaultdict(list)
    for call, said, detail in db.execute("""SELECT call_id::text, said, dialogue FROM turns
            WHERE call_id=ANY(%s::uuid[]) AND said IS NOT NULL ORDER BY at""", (calls,)):
        turns[call].append((said, detail))
    for call, kind, data in db.execute("""SELECT call_id::text, kind, data FROM call_events
            WHERE call_id=ANY(%s::uuid[]) ORDER BY seq""", (calls,)):
        events[call].append((kind, data or {}))
    for call, starts, cancelled, department, doctor, patient, name in db.execute("""SELECT b.call_id::text, b.starts, b.cancelled_at IS NOT NULL,
            c.department, c.clinician, b.his_patient, b.his_name FROM bookings b LEFT JOIN clinics c ON c.id=b.clinic
            WHERE b.call_id=ANY(%s::uuid[]) ORDER BY b.starts""", (calls,)):
        bookings[call].append({"starts": starts, "cancelled": cancelled, "department": department, "doctor": doctor, "patient": patient, "name": name})
    fields = ("purpose", "change_ref", "changed_to", "cancelled", "stage", "disputed", "matched", "confirmed",
              "current", "current_doctor", "doctor", "day", "period", "clock")
    sessions = {r[0]: dict(zip(fields, r[1:], strict=True)) for r in db.execute(
        """SELECT s.call_id::text, s.purpose, s.change_ref, s.changed_to, s.cancelled, s.stage,
             c.identity_disputed, s.patient=c.his_patient, s.code_digest='verified',
             b.starts, original.clinician,
             CASE WHEN s.purpose='reschedule' THEN replacement.clinician
                  WHEN c.doctor_choice='named' THEN chosen.clinician
                  WHEN c.doctor_choice IN ('doctor','any') THEN chosen.department END,
             CASE WHEN s.purpose='reschedule' THEN s.move_day ELSE c.preferred_date END,
             CASE WHEN s.purpose='reschedule' THEN s.move_period ELSE c.period END,
             CASE WHEN s.purpose='book' OR s.stage='move' THEN c.wanted_time END
           FROM hospital_sessions s JOIN calls c ON c.id=s.call_id
           LEFT JOIN bookings b ON b.his_appointment=s.target AND b.his_patient=s.patient
             AND s.patient=c.his_patient AND s.stage IN ('move','cancel') AND b.cancelled_at IS NULL
           LEFT JOIN clinics original ON original.id=b.clinic
           LEFT JOIN clinics replacement ON replacement.id=s.move_clinic
           LEFT JOIN clinics chosen ON chosen.id=c.clinic
           WHERE s.call_id=ANY(%s::uuid[])""", (calls,))}
    handoffs = {r[0]: {"urgent": r[1], "joined": r[2], "ended": r[3], "resolved": r[4], "owner": r[5], "reason": r[6],
                      "note": r[7], "said": r[8], "reach": r[9]} for r in db.execute(
        r"""SELECT call_id::text, triage_at IS NOT NULL, confirmed_at IS NOT NULL, ended_at IS NOT NULL, resolved_at IS NOT NULL,
             accepted_by, reason, CASE WHEN resolution LIKE 'Removed%%' THEN NULL ELSE resolution END,
             (SELECT t.said FROM turns t WHERE t.call_id=h.call_id AND t.said<>'' AND t.said !~ '^\(|•' AND t.at <= h.triage_at + interval '2 seconds'
              ORDER BY t.at DESC LIMIT 1),
             EXISTS (SELECT 1 FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id
                     WHERE c.id=h.call_id AND (c.line_number IS NOT NULL OR s.phone IS NOT NULL OR c.his_patient IS NOT NULL))
           FROM handoffs h WHERE call_id=ANY(%s::uuid[])""", (calls,))}
    return {call: build(call, turns=turns[call], events=events[call], bookings=bookings[call], session=sessions.get(call),
                        handoff=handoffs.get(call), live=closed is None, doctors=doctors, choice=choice,
                        offer={"starts": offered, "doctor": doctor} if offered else None, relations=relations, standing=standing)
            for call, closed, choice, offered, doctor, relations, standing in db.execute("""SELECT c.id::text, c.closed_at, c.doctor_choice,
                CASE WHEN c.offer_expires_at > now() THEN c.offered END, k.clinician, c.relations, c.standing
                FROM calls c LEFT JOIN clinics k ON k.id=c.clinic WHERE c.id=ANY(%s::uuid[])""", (calls,))}


def briefs(calls, db=None):
    """What staff need the moment they look at a call or pick it up."""
    with nullcontext(db) if db else psycopg.connect() as db:
        return {call: {**{k: s[k] for k in ("wanted", "did", "now")}, "todo": s["next"]["todo"],
                       **({"context": s["context"]} if s["context"] else {})}
                for call, s in summaries(db, calls).items()}


def recap(db, call, lang):
    """For the caller's own page once the call is over: what they asked about, in their language, and whether staff have
    their request. The visit itself comes from main.call_progress."""
    asked = [title for (title,) in db.execute("""SELECT coalesce(t.heading, e.data->>'heading') FROM call_events e
        LEFT JOIN LATERAL (SELECT o.heading FROM knowledge_sections s JOIN knowledge_sections o
              ON o.fact_key=s.fact_key AND o.lang=%s
            WHERE s.heading=e.data->>'heading' AND s.doc_id=e.data->>'doc_id' ORDER BY o.version DESC LIMIT 1) t ON true
        WHERE e.call_id=%s AND e.kind='knowledge.answered' ORDER BY e.seq""", (lang, call))]
    staff = db.execute("""SELECT CASE WHEN confirmed_at IS NOT NULL THEN 'spoke' WHEN resolved_at IS NOT NULL THEN 'done'
        ELSE 'asked' END FROM handoffs WHERE call_id=%s""", (call,)).fetchone()
    unclear = db.execute("""SELECT EXISTS (SELECT 1 FROM call_events WHERE call_id=%s AND kind='booking.unknown')
        AND NOT EXISTS (SELECT 1 FROM call_events WHERE call_id=%s AND kind='booking.reconciled')""", (call, call)).fetchone()[0]
    return {"asked": list(dict.fromkeys(a for a in asked if a))[:6], "staff": staff[0] if staff else None, "unclear": unclear}
