"""What a call was about, what came of it and what is left to do, for the staff desk, and a recap for the caller's page.

Only what the call recorded: what the desk settled on, hospital writes that succeeded, guide answers, the handoff, call-backs.
A sentence of the caller appears in quotation marks, and no model writes any of it."""
from collections import defaultdict
from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg

from reception import memory_manager

INDIA = ZoneInfo("Asia/Kolkata")
WANT = {"book": "to book a visit", "cancel": "to cancel a visit", "reschedule": "to move a visit", "move": "to move a visit",
        "check": "to check a visit", "register": "to register", "bill": "to know about a bill", "report": "to know about a lab report",
        "queue": "to know their place in the queue"}
WHY = {"Caller requested staff": "Asked for a person", "Urgency or distress": "Urgent",
       "Patient verification failed": "Could not confirm who they are",
       "Safety screening unavailable": "Could not check whether it was urgent",
       "Needs staff assistance": "Needed a person", "Voice booking switched off": "Booking by phone was switched off"}
STEP = {"phone": "Giving their mobile number", "confirm_phone": "Checking their mobile number", "dob": "Giving their date of birth",
        "who": "Saying who the patient is", "name": "Giving their name", "confirm_name": "Checking their name",
        "new_dob": "Registering as a new patient", "confirm_dob": "Checking their date of birth", "code": "Reading out the code we texted",
        "move": "Choosing a new time for the visit", "cancel": "Confirming the cancellation"}
CHOOSING = {"department": "Choosing a department", "doctor": "Choosing a doctor"}
SMALL_TALK = {"hello", "hi", "hey", "yes", "no", "ok", "okay", "thanks", "thank", "you", "bye", "namaste", "नमस्ते", "हाँ", "हां", "नहीं"}


def day(value):
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    return f"{value:%a} {value.day} {value:%b}"


def day_time(value):
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    return f"{day(value)}, {value.hour % 12 or 12}:{value:%M} {'am' if value.hour < 12 else 'pm'}"


def listed(items):
    items = list(dict.fromkeys(items))
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else "".join(items)


def person(username):
    """A sign-in name as staff say it: arun.demo is Arun."""
    return username.split(".")[0].replace("_", " ").title() if username else "Staff"


def quoted(turns):
    """The first real sentence of the caller. Hidden answers, such as "(date of birth)", and greetings are not one."""
    return next((said[:220].rstrip(".। ") for said in turns if len(said.split()) >= 3 and not said.startswith("(") and "•" not in said
                 and any(word.strip(".,!?।").lower() not in SMALL_TALK for word in said.split())), "")


def doing(turns, session, handoff, offer, choice):
    if handoff and not handoff["resolved"]:
        return (f"Talking to {person(handoff['owner'])}" if handoff["joined"] else
                f"{person(handoff['owner'])} is picking up" if handoff["owner"] else "Waiting for staff to pick up")
    if offer:
        return "Deciding on " + ", ".join(filter(None, [offer["doctor"], day_time(offer["starts"])]))
    return STEP.get(session.get("stage")) or CHOOSING.get(choice) or ("Talking to the receptionist" if turns else "Just connected")


def called_back(ring):
    """(what happened, its kind, what is left to do) for the newest call-back request of this call."""
    who = person(ring["owner"])
    return {"queued": ("Asked for a call back", "open", "Call them back."),
            "assigned": (f"{who} will call them back", "open", "Call them back."),
            "attempted": (f"Called back {ring['attempts']} time{'s' if ring['attempts'] != 1 else ''}, not reached yet", "open", "Try calling them again."),
            "completed": (f"{person(ring['closed_by'])} called them back", "staff", None),
            "unreachable": ("Called back, could not reach them", "quiet", None),
            "cancelled": ("The call back was cancelled", "quiet", None)}[ring["state"]]


def unclear(events):
    """Whether the outcome of any booking or change is still unknown. Each booking is matched by its own id, a change made over
    the hospital link by the visit. Something else that succeeded proves nothing."""
    waiting = set()
    for kind, data in events:
        if kind == "booking.unknown":
            waiting.add(data.get("op", kind))
        elif kind in ("booking.succeeded", "booking.reconciled"):
            waiting.discard(data.get("op", kind))
        elif kind == "hospital.change_unconfirmed":
            waiting.add(data.get("visit", kind))
        elif kind in ("hospital.rescheduled", "hospital.cancelled"):
            waiting.discard(data.get("visit", kind))  # whatever was unclear about it, it is known now
    return bool(waiting)


def build(call, *, turns=(), events=(), bookings=None, session=None, goals=(), handoff=None, ring=None, live=False, now=None,
          offer=None, choice=None):
    """The summary of one call from its rows. Pure, so it can be tested without a database.
    goals: [(goal, relation)]. bookings: {reference: {doctor, department, starts, cancelled}}."""
    bookings, session = bookings or {}, session or {}
    now = now or datetime.now(INDIA).replace(tzinfo=None)
    kinds = {kind for kind, _ in events}
    asked = [data["heading"].lower() for kind, data in events if kind == "knowledge.answered" and data.get("heading")]
    missed = bool({"knowledge.abstained", "knowledge.conflict"} & kinds)
    wants = [WANT[goal] + (f" for their {relation}" if relation != "self" else "") for goal, relation in goals if goal in WANT]
    if not wants and session.get("purpose") in WANT:
        wants = [WANT[session["purpose"]]]
    sentences = []
    if handoff and handoff["urgent"] and handoff["said"]:
        sentences.append("They said " + f"“{quoted([handoff['said']]) or handoff['said'][:220]}”.")
    if asked:
        sentences.append(("Asking about " if live else "Asked about ") + listed(asked) + ".")
    if wants:
        sentences.append(("Wants " if live else "Wanted ") + listed(wants) + ".")
    if not sentences and (words := quoted(turns)):
        sentences.append(f"They said “{words}”.")

    did, visit = [], None

    def done(text, kind="done", **more):
        if text not in [d["text"] for d in did]:
            did.append({"text": text, "kind": kind, **more})

    for kind, data in events:
        operation, slot = data.get("operation"), data.get("slot")
        booking = bookings.get(data.get("ref") or data.get("appointment"), {})
        if kind == "hospital.registered" and data.get("created"):
            done(f"Registered as a new patient, MRN {data.get('mrn')}")
        elif kind == "booking.succeeded" and operation == "book":
            who = booking.get("doctor")
            done("Booked " + (f"{who} ({booking['department']})" if who else "a visit") + (f" for {day_time(slot)}" if slot else ""))
            if booking.get("cancelled"):
                done("That visit is now cancelled", "quiet")
            else:
                visit = booking.get("starts") or slot
        elif kind == "booking.succeeded" and operation == "reschedule":
            done("Moved a visit" + (f" to {day_time(slot)}" if slot else ""))
            visit = None if booking.get("cancelled") else booking.get("starts") or slot
        elif kind == "hospital.rescheduled":
            visit = session.get("changed_to") or booking.get("starts")
            done("Moved a visit" + (f" to {day_time(visit)}" if visit else ""))
        elif kind == "hospital.cancelled" or kind == "booking.succeeded" and operation == "cancel":
            done("Cancelled a visit")
            visit = None
        elif kind == "waitlist.joined" and data.get("wanted"):
            done(f"Put on the waiting list for {day(data['wanted'])}")
        elif kind == "waitlist.moved" and slot:
            done(f"A time opened on the day they wanted. Moved to {day_time(slot)}")
            visit = slot
    if asked:
        done("Answered from the hospital guide: " + listed(asked))
    if missed:
        done("Asked something the hospital guide does not answer", "open")
    if "booking.failed" in kinds and not visit:
        done("The booking did not go through", "open")
    unsure = unclear(events)
    if unsure:
        done("We could not confirm whether the hospital saved the change", "open")
    if "hospital.verification_failed" in kinds and "hospital.identified" not in kinds:
        done("Could not confirm who they are", "open")

    todo = None
    if handoff:
        why = "Urgent" if handoff["urgent"] else WHY.get(handoff["reason"], handoff["reason"])
        note = (handoff["note"] or "").strip().rstrip(".")
        if handoff["joined"]:
            done(f"{why}. {person(handoff['owner'])} spoke with them", "staff", handoff=True)
            if note:
                done(note, handoff=True)
        elif handoff["resolved"]:
            done(f"{why}. {note or 'Staff closed the request'}", "staff", handoff=True)
        elif handoff["ended"]:
            done(f"{why}. The call ended before staff answered" + ("" if handoff["reach"] else ", and we have no number"), "open", handoff=True)
            todo = "Call them back. The call ended before staff answered." if handoff["reach"] else "Read the call. We have no number."
        else:
            done(f"{why}. " + (f"{person(handoff['owner'])} is picking up" if handoff["owner"] else "Waiting for staff"), "open", handoff=True)
            todo = None if handoff["owner"] else "Someone needs to pick up this call."
    if ring:
        text, kind, left = called_back(ring)
        done(text, kind)
        if handoff and handoff["ended"] and ring["state"] != "cancelled":
            todo = left  # what became of the call back counts, not that it was once needed
        todo = todo or left
    if unsure:
        todo = todo or "Check the hospital book. We could not confirm whether the change was saved."
    if not did:
        done("Still talking" if live else "Nothing was booked or changed", "quiet")

    if live:
        following = "Still on the line."
    elif visit:
        visit = datetime.fromisoformat(visit) if isinstance(visit, str) else visit
        following = f"The visit {'was' if visit < now else 'is'} on {day_time(visit)}."
    else:
        following = "Nothing left to do."
    wanted = " ".join(sentences) or ("Has not said what they need yet." if live and not turns else "What they need is not recorded.")
    return {"wanted": wanted, "did": did, "now": doing(turns, session, handoff, offer, choice) if live else None,
            "next": {"text": todo or following, "todo": bool(todo)}, "line": " ".join([wanted, did[0]["text"]]) if sentences else did[0]["text"]}


def summaries(db, calls):
    """{call id: summary} for many calls with one query per table."""
    calls = [str(call) for call in calls]
    if not calls:
        return {}
    turns, events, bookings, goals = defaultdict(list), defaultdict(list), defaultdict(dict), defaultdict(list)
    for call, said in db.execute("""SELECT call_id::text, said FROM turns
            WHERE call_id=ANY(%s::uuid[]) AND said<>'' ORDER BY at""", (calls,)):
        turns[call].append(said)
    for call, kind, data in db.execute("""SELECT call_id::text, kind, data FROM call_events
            WHERE call_id=ANY(%s::uuid[]) ORDER BY seq""", (calls,)):
        events[call].append((kind, data))
    # By reference: a visit that is moved or cancelled on this call was usually booked on another.
    refs = {data.get("ref") or data.get("appointment") for found in events.values() for _, data in found} - {None}
    known = {ref: {"doctor": doctor, "department": department, "starts": starts, "cancelled": cancelled}
             for ref, doctor, department, starts, cancelled in db.execute("""SELECT b.ref, k.clinician, k.department, b.starts,
                 b.cancelled_at IS NOT NULL FROM bookings b LEFT JOIN clinics k ON k.id=b.clinic WHERE b.ref=ANY(%s)""",
                 ([str(ref) for ref in refs],))}
    for call, relation, tasks in db.execute("""SELECT call_id::text, relation, tasks FROM conversation_subjects
            WHERE call_id=ANY(%s::uuid[]) ORDER BY length(subject), subject""", (calls,)):
        if relation in memory_manager.RELATIONS:
            goals[call] += [(task["goal"], relation) for task in tasks if task["status"] != "withdrawn"]
    sessions = {call: {"stage": stage, "purpose": purpose, "changed_to": changed} for call, stage, purpose, changed in db.execute(
        "SELECT call_id::text, stage, purpose, changed_to FROM hospital_sessions WHERE call_id=ANY(%s::uuid[])", (calls,))}
    fields = ("urgent", "joined", "ended", "resolved", "owner", "reason", "note", "said", "reach")
    handoffs = {call: dict(zip(fields, row)) for call, *row in db.execute(r"""SELECT h.call_id::text, triage_at IS NOT NULL,
            confirmed_at IS NOT NULL, ended_at IS NOT NULL OR c.closed_at IS NOT NULL, resolved_at IS NOT NULL, accepted_by, reason,
            CASE WHEN resolution LIKE 'Removed%%' THEN NULL ELSE resolution END,
            (SELECT t.said FROM turns t WHERE t.call_id=h.call_id AND t.said<>'' AND t.said !~ '^\(|•'
                AND t.at <= h.triage_at + interval '2 seconds' ORDER BY t.at DESC LIMIT 1),
            coalesce(s.phone ~ '^(91|0)?[6-9][0-9]{9}$', false) OR c.his_patient IS NOT NULL
        FROM handoffs h JOIN calls c ON c.id=h.call_id LEFT JOIN hospital_sessions s ON s.call_id=h.call_id
        WHERE h.call_id=ANY(%s::uuid[])""", (calls,))}
    rings = {call: {"state": state, "owner": owner, "attempts": attempts, "closed_by": closed_by}
             for call, state, owner, attempts, closed_by in db.execute("""SELECT DISTINCT ON (call_id) call_id::text, state, owner,
                 attempts, closed_by FROM callback_requests WHERE call_id=ANY(%s::uuid[]) ORDER BY call_id, id DESC""", (calls,))}
    return {call: build(call, turns=turns[call], events=events[call], bookings=known, session=sessions.get(call), goals=goals[call],
                        handoff=handoffs.get(call), ring=rings.get(call), live=closed is None, choice=choice,
                        offer={"starts": offered, "doctor": doctor} if offered else None)
            for call, closed, choice, offered, doctor in db.execute("""SELECT c.id::text, c.closed_at, c.doctor_choice,
                CASE WHEN c.offer_expires_at > now() THEN c.offered END, k.clinician
                FROM calls c LEFT JOIN clinics k ON k.id=c.clinic WHERE c.id=ANY(%s::uuid[])""", (calls,))}


def briefs(calls, db=None):
    """{call id: {wanted, did, now, todo}}: what staff need the moment they look at a call or pick it up."""
    with nullcontext(db) if db else psycopg.connect() as db:
        return {call: {"wanted": s["wanted"], "did": s["did"], "now": s["now"], "todo": s["next"]["todo"]}
                for call, s in summaries(db, calls).items()}


def recap(db, call, lang):
    """For the caller's own page once the call is over: which guide sections answered them, in `lang` ("en" or "hi"), whether
    staff have their request, and whether a booking outcome is unclear. The visit itself comes from main.call_progress."""
    asked = [title for title, in db.execute("""SELECT coalesce(t.heading, e.data->>'heading') FROM call_events e
        LEFT JOIN LATERAL (SELECT o.heading FROM knowledge_sections s JOIN knowledge_sections o
              ON o.fact_key=s.fact_key AND o.lang=%s AND o.status='approved'
            WHERE s.heading=e.data->>'heading' AND s.doc_id=e.data->>'doc_id' ORDER BY o.version DESC LIMIT 1) t ON true
        WHERE e.call_id=%s AND e.kind='knowledge.answered' ORDER BY e.seq""", (lang, call))]
    staff = db.execute("""SELECT CASE WHEN confirmed_at IS NOT NULL THEN 'spoke' WHEN resolved_at IS NOT NULL THEN 'done'
        ELSE 'asked' END FROM handoffs WHERE call_id=%s""", (call,)).fetchone()
    return {"asked": list(dict.fromkeys(filter(None, asked)))[:6], "staff": staff and staff[0],
            "unclear": unclear(db.execute("SELECT kind, data FROM call_events WHERE call_id=%s ORDER BY seq", (call,)))}
