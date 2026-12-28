"""Past calls for the staff desk: who called, what they asked, what Vocura did, and the transcript.

The transcript is built from three stored things, never from audio:
  turns        what the caller said (already cleaned by redact.py) and what Vocura answered, in order
  call_events  what Vocura did in the hospital system and who on staff took part, in plain words
  calls        when the call started and ended, and its language

Replies are stored in English; for a Hindi call the transcript shows the Hindi the caller heard (hindi.localize).
Calls before transcripts were kept show the steps only.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import call_summary
import callbacks
import callers
import journey
from hindi import localize
from redact import spoken_back
from staff_stream import SHOWN, visible

INDIA = ZoneInfo("Asia/Kolkata")
OPERATIONS = {"book": "Booked", "reschedule": "Moved", "cancel": "Cancelled"}
STAFF_REASONS = {"Caller requested staff": "Asked for a person", "Urgency or distress": "Urgent",
                 "Safety screening unavailable": "Could not screen the request", "Voice booking switched off":
                 "Booking by phone was switched off"}


def short_time(value):
    try:
        return datetime.fromisoformat(value).strftime("%-d %b, %-I:%M %p")
    except (TypeError, ValueError):
        return value or ""


def short_day(value):
    try:
        return datetime.fromisoformat(value).strftime("%a %-d %b")
    except (TypeError, ValueError):
        return value or ""


def step(event):
    """One call event in the words staff use, or None for events the transcript leaves out."""
    kind, d = event["kind"], event["detail"]
    by = call_summary.person(d.get("by"))
    match kind:
        case "booking.succeeded":
            what = OPERATIONS.get(d.get("operation"), "Updated")
            return f"{what} {short_time(d.get('slot'))}" + (f", reference {d['ref']}" if d.get("ref") else "")
        case "booking.failed":
            return "The booking did not go through" + (f" ({d['reason'].replace('_', ' ')})" if d.get("reason") else "")
        case "booking.unknown":
            return "The booking outcome was unclear: check the hospital book"
        case "booking.not_made":
            return "Checked with the hospital: that booking was not made"
        case "booking.reconciled":
            return "Checked the booking outcome with the hospital"
        case "hospital.lookup":
            n = d.get("matches", 0)
            return f"Found {n} record{'s' if n != 1 else ''} for the phone number" if n else "No record for the phone number"
        case "hospital.identified":
            return "Confirmed who the caller is"
        case "hospital.verification_failed":
            return "The date of birth did not match"
        case "hospital.registered":
            return f"Registered a new patient, MRN {d.get('mrn')}" if d.get("created") else f"Already registered, MRN {d.get('mrn')}"
        case "safety.asked":
            return "Heard one worrying word and asked if it is an emergency"
        case "proxy.answered":
            said = {"yes": "says they have permission", "no": "has no permission"}.get(d.get("answer"), "did not say whether they have permission")
            return f"Booking for {d.get('relation', 'a relative')}: the caller {said} (not checked with the patient)"
        case "booking.permission":
            return {"code": "Needs the patient's permission to book", "person": "A parent or guardian must book for a child"}.get(
                d.get("needs"), "Asked who the patient is to them")
        case "navigation.transition":
            return "Caller requested a change to the current step"
        case "verification.invalidated":
            return "Previous verification withdrawn"
        case "hospital.demo_verification":
            return "Local demo only · SMS verification skipped"
        case "hospital.code_sent":
            return "Sent a one-time code by SMS"
        case "hospital.rescheduled":
            return f"Moved appointment {d.get('appointment', '')}".strip()
        case "hospital.cancelled":
            return f"Cancelled appointment {d.get('appointment', '')}".strip()
        case "waitlist.joined":
            return f"Put on the waiting list for {short_day(d.get('wanted'))}"
        case "waitlist.moved":
            return f"A time opened on the day they wanted: moved to {short_time(d.get('slot'))} and texted"
        case "waitlist.ended":
            return f"Taken off the waiting list for {short_day(d.get('wanted'))} by {d.get('by')}"
        case "call.resumed":
            return {"accepted": "Caller chose to continue. Identity check required",
                    "verified": "Previous request matched after fresh verification",
                    "offered": "Offered to continue an earlier request"}.get(d.get("step"), "Possible return call")
        case "call.withdrawn":
            return "Caller stopped the request"
        case "knowledge.answered":
            return f"Answered from the hospital guide: {d.get('heading')}"
        case "knowledge.abstained":
            return "Not in the hospital guide, so Vocura did not guess"
        case "knowledge.conflict":
            return "Two hospital documents disagree, so Vocura did not answer"
        case "handoff.requested":
            return "Asked for staff: " + STAFF_REASONS.get(d.get("reason"), d.get("reason") or "")
        case "handoff.alerted":
            return None                                 # said by the line above it
        case "handoff.paged":
            return "Staff phones alerted"
        case "handoff.repaged":
            return "Staff phones alerted again"
        case "handoff.accepted":
            return f"{by} picked up"
        case "handoff.confirmed":
            return f"{by} is talking to them"
        case "handoff.page_failed":
            return "Could not alert staff phones"
        case "handoff.connection_lost":
            return "The staff connection dropped"
        case "handoff.fallback":
            return "Nobody was on the line, so every desk was asked again"
        case "handoff.failed":
            return "The caller hung up before staff answered"
        case "handoff.handback":
            return f"{by} handed the call back to Vocura"
        case "handoff.resolved":
            return f"{by} closed the request"
        case "handoff.withdrawn":
            return "The caller no longer wants staff"
        case "handoff.correction":
            return "The caller says the request was a misunderstanding"
        case "supervision.connected":
            return {"listen": f"{by} listened in", "join": f"{by} joined", "takeover": f"{by} took over"}.get(
                d.get("mode"), f"{by} joined")
    return None


def outcome(kinds, handoff):
    """(outcome, tone) for a call: what came of it, in one or two words."""
    urgent, accepted, joined, ended, resolved = handoff or (False, None, False, False, False)
    if handoff and urgent:
        return ("Urgent: staff answered" if joined else "Urgent: hung up" if ended else "Urgent: accepted" if accepted else "Urgent"), "urgent"
    for kind, words in (("book", "Booked"), ("reschedule", "Moved"), ("cancel", "Cancelled")):
        if kind in kinds:
            return words, "done"
    if "hospital.rescheduled" in kinds or "waitlist.moved" in kinds:
        return "Moved", "done"
    if "hospital.cancelled" in kinds:
        return "Cancelled", "done"
    if handoff:
        return ("Staff answered" if joined else "Hung up waiting" if ended else "Staff accepted" if accepted else "Waiting for staff"), "staff"
    if "hospital.registered" in kinds:
        return "Registered", "done"
    if "knowledge.answered" in kinds:
        return "Answered", "done"
    if "knowledge.abstained" in kinds or "knowledge.conflict" in kinds:
        return "Could not answer", "missed"
    if {"booking.failed", "booking.unknown"} & kinds:
        return "Booking problem", "missed"
    return "Nothing booked", "quiet"


def history(db, day=None, patient=None, limit=200, offset=0, summed=True):
    """Calls, newest first: on one India-time day, or for one hospital patient. Counting does not need the summaries."""
    # A caller who gave up waiting for a free line never reached reception (call_queue.py): not a call here.
    where, params = ["c.opened_at IS NOT NULL", """NOT EXISTS (SELECT 1 FROM call_queue q
        WHERE q.call_id=c.id AND q.admitted_at IS NULL)"""], {"limit": limit,"offset":offset}
    if patient is not None:
        where.append("(c.his_patient=%(patient)s OR EXISTS (SELECT 1 FROM bookings b WHERE b.call_id=c.id AND b.his_patient=%(patient)s))")
        params["patient"] = patient
    else:
        start = datetime.combine(day or datetime.now(INDIA).date(), datetime.min.time(), INDIA)
        where.append("c.opened_at >= %(start)s AND c.opened_at < %(end)s")
        params.update(start=start, end=start + timedelta(days=1))
    rows = db.execute(f"""SELECT c.id::text, c.opened_at, c.closed_at, c.language, c.channel,
            h.call_id IS NOT NULL, h.triage_at IS NOT NULL, h.accepted_by, h.confirmed_at IS NOT NULL,
            h.ended_at IS NOT NULL, h.resolved_at IS NOT NULL, h.reason,
            coalesce((SELECT array_agg(DISTINCT e.kind) FROM call_events e WHERE e.call_id=c.id), '{{}}'),
            coalesce((SELECT array_agg(DISTINCT e.data->>'operation') FROM call_events e
                      WHERE e.call_id=c.id AND e.kind='booking.succeeded'), '{{}}'),
            (SELECT t.said FROM turns t WHERE t.call_id=c.id AND t.said<>'' ORDER BY t.at LIMIT 1),
            (SELECT count(*) FROM turns t WHERE t.call_id=c.id AND t.said IS NOT NULL),
            (SELECT count(*) FROM turns t WHERE t.call_id=c.id AND t.decided_by IN ('rules', 'memory')),
            (SELECT round(avg(t.ms)) FROM turns t WHERE t.call_id=c.id AND t.ms IS NOT NULL),
            EXISTS (SELECT 1 FROM turns t WHERE t.call_id=c.id AND t.dialogue->>'symptom'='true')
        FROM calls c LEFT JOIN handoffs h ON h.call_id=c.id
        WHERE {' AND '.join(where)} ORDER BY c.opened_at DESC,c.id DESC LIMIT %(limit)s OFFSET %(offset)s""", params).fetchall()
    who = callers.names([r[0] for r in rows])
    told = call_summary.summaries(db, [r[0] for r in rows]) if summed else {}
    numbers = callbacks.hints(db, [r[0] for r in rows]) if summed else {}
    items = []
    for (call, opened, closed, language, channel, handed, urgent, accepted, joined, ended, resolved, reason,
         kinds, operations, first, turns, instant, ms, symptom) in rows:
        kinds = set(kinds) | {op for op in operations if op}
        handoff = (urgent, accepted, joined, ended, resolved) if handed else None
        words, tone = outcome(kinds, handoff)
        if tone == "quiet" and call in told and told[call]["answered"]:    # a question answered from the hospital's own list
            words, tone = "Answered", "done"
        flags = []
        if urgent:
            flags.append("urgent")
        if handed and ended and not joined and not resolved and (call not in told or told[call]["next"]["todo"]):
            flags.append("call back")
        if "knowledge.abstained" in kinds or "knowledge.conflict" in kinds:
            flags.append("unanswered")
        if {"booking.failed", "booking.unknown"} & kinds:
            flags.append("booking problem")
        if "call.resumed" in kinds:
            flags.append("called again")
        if symptom:
            flags.append("symptom")
        items.append({
            "call": call, "at": opened.isoformat(), "seconds": round((closed - opened).total_seconds()) if closed else None,
            "live": closed is None, "language": "hi" if language == "hi-IN" else "en", "channel": channel,
            "patient": who.get(call), "number": numbers.get(call), "asked": first, "summary": told[call]["line"] if call in told else None,
            "todo": told[call]["next"]["todo"] if call in told else False,
            **({k: told[call][k] for k in ("wanted", "did", "next", "now")} if call in told else {}), "outcome": words, "tone": tone, "flags": flags,
            "handledBy": accepted or ("Staff" if joined else "Vocura"),
            "reason": STAFF_REASONS.get(reason, reason) if handed else None,
            "turns": turns, "instant": instant, "ms": int(ms) if ms is not None else None})
        if call in told:
            items[-1] |= {"summary": told[call]["line"], "todo": told[call]["next"]["todo"],
                          **{key: told[call][key] for key in ("wanted", "did", "next", "now")}}
    return items


def today(db):
    """Today's totals and calls by hour, India time."""
    items = history(db, limit=None, summed=False)
    by_hour = {}
    for item in items:
        hour = datetime.fromisoformat(item["at"]).astimezone(INDIA).hour
        by_hour[hour] = by_hour.get(hour, 0) + 1
    done = [i for i in items if not i["live"]]
    timed = [i["ms"] for i in items if i["ms"] is not None]
    return {
        "calls": len(items),
        "byVocura": sum(1 for i in done if i["handledBy"] == "Vocura" and i["tone"] == "done" and not i["reason"]),
        "booked": sum(1 for i in items if i["outcome"] == "Booked"),
        "moved": sum(1 for i in items if i["outcome"] == "Moved"),
        "cancelled": sum(1 for i in items if i["outcome"] == "Cancelled"),
        "quiet": sum(1 for i in items if i["tone"] == "quiet"),
        "answered": sum(1 for i in items if i["outcome"] == "Answered"),
        "toStaff": sum(1 for i in items if i["reason"]),
        "urgent": sum(1 for i in items if "urgent" in i["flags"]),
        "unanswered": sum(1 for i in items if "unanswered" in i["flags"]),
        "hindi": sum(1 for i in items if i["language"] == "hi"),
        "answerMs": sorted(timed)[len(timed) // 2] if timed else None,
        "byHour": [{"hour": h, "calls": by_hour.get(h, 0)} for h in range(24)],
    }


def unanswered(db, days=7, limit=40):
    """What callers asked that the hospital guide could not answer, newest first, so staff can add it."""
    rows = db.execute("""SELECT e.call_id::text, e.at, t.said FROM call_events e
        -- The turn that was stored next, as in transcript(). By time where that is not known: an older turn has no sequence.
        JOIN LATERAL (SELECT t.said FROM turns t, LATERAL (SELECT coalesce(t.last_event>=e.seq AND (t.first_event<e.seq
                          OR NOT EXISTS (SELECT 1 FROM turns o WHERE o.call_id=e.call_id AND o.last_event IS NULL)), false) AS known) k
                      WHERE t.call_id=e.call_id AND t.said<>'' AND (k.known OR t.at<=e.at)
                      ORDER BY k.known DESC, CASE WHEN k.known THEN t.at END, t.at DESC LIMIT 1) t ON true
        WHERE e.kind IN ('knowledge.abstained', 'knowledge.conflict') AND e.at>now()-make_interval(days => %s)
        ORDER BY e.at DESC LIMIT %s""", (days, limit)).fetchall()
    return [{"call": call, "at": at.isoformat(), "said": said} for call, at, said in rows]


def last_said(db, calls, count=3):
    """{call: [the caller's last few lines]} for the cards on the Live page."""
    if not calls:
        return {}
    rows = db.execute("""SELECT call_id::text, said FROM (SELECT call_id, said, at,
            row_number() OVER (PARTITION BY call_id ORDER BY at DESC) AS n FROM turns
            WHERE call_id=ANY(%s::uuid[]) AND said<>'') recent WHERE n<=%s ORDER BY call_id, at""",
        (list(calls), count)).fetchall()
    found = {}
    for call, said in rows:
        found.setdefault(call, []).append(said)
    return found


def place(turns, seq):
    """(turn time, order) of a step among the lines, or None if only its time can tell. turns: [(first event, last event, at)].

    The clock can be set back during a call, so a step is placed by its number: in the turn that took it, before the
    next caller line if it happened between two turns, or after the last turn. Turns from before an upgrade have no numbers."""
    before = None
    for first, last, at in turns:
        if last is not None and seq <= last:
            if first is not None and seq > first:
                return at, 1
            return (at, -1) if before is None or before[1] is not None else None
        before = first, last, at
    return (before[2], 3) if before and before[1] is not None else None
# What the desk understood in a turn, in staff words. Built from the turn's plan record, which holds goal kinds,
# subjects and outcomes only: never what the caller said, codes, dates of birth or phone numbers.
TOPIC = {"payment_methods": "payment methods", "consultation_fee": "consultation fee", "opd_hours": "OPD hours",
         "visiting_hours": "visiting hours", "report_collection": "report collection",
         "followup_papers": "follow-up papers", "referral_papers": "referral papers", "check_in": "check-in",
         "billing_process": "billing", "registration_policy": "registration", "booking_policy": "booking rules",
         "cancellation_policy": "cancellation rules", "visit_preparation": "preparing for a visit",
         "visit_planning": "planning the visit", "report_timing": "when reports are ready"}
DEPT = {"general": "General Medicine", "eye": "Ophthalmology", "child": "Paediatrics", "bone": "Orthopaedics",
        "ent": "ENT", "skin": "Dermatology"}
OUTCOME = {"answered": "answered", "partial": "partly answered", "unavailable": "not in the hospital information",
           "blocked": "declined", "stored": "noted", "clarify": "asked to clarify", "confirm": "offered", "offered": "options offered", "pending": "open"}


def _subject(subject, doctors):
    kind, _, value = (subject or "").partition(":")
    if kind == "dept":
        return DEPT.get(value, "a department") if value != "?" else "the right department"
    if kind == "doctor":
        return doctors.get(value, "a doctor")
    if kind == "unknown":
        return value.replace("_", " ")
    if kind == "person":
        return "your " + value if value and value != "self" else "the caller"
    return TOPIC.get(subject, (subject or "").replace("_", " "))


def understood(info, doctors):
    """[{text, outcome}] for one Vocura turn."""
    plan = (info or {}).get("plan") or {}
    route = (info or {}).get("orchestrator")
    if route == "social":
        # greetings, thanks and goodbyes are not shown; a "no thanks" to an offer is
        act = info.get("social")
        return [{"text": "Said no thanks", "outcome": "answered"}] if act in {"decline", "no"} else []
    if route == "converse":
        return [{"text": "Open question, answered in Qwen's words", "outcome": "answered"}]
    seen = []
    for goal in plan.get("goals") or []:
        if not isinstance(goal, list) or len(goal) < 6:
            continue
        kind, subject, prop, person, ref, outcome = goal[:6]
        what = _subject(subject, doctors)
        text = {"info": f"{what.capitalize()}" + (f" ({prop})" if prop in {"location", "hours", "cost", "payment"} else ""),
                "directory": ("Department not offered: " + what) if str(subject).startswith("unknown:") else f"Doctors in {what}",
                "dept_location": f"Where {what} is", "availability": "When " + (what if subject != "ref" else "a listed doctor")
                + " is free", "remember": f"Family note about {what.replace('your ', '')}",
                "recall": f"Asked what they said about {what.replace('your ', '')}",
                "correct": f"Corrected who it is for: {what.replace('your ', '')}", "refuse": "Didn't want to give a number",
                "abandon": "Stopped the booking", "book": "Wants to book", "cancel": "Wants to cancel",
                "reschedule": "Wants to reschedule", "check_booking": "Asked about an existing booking",
                "private_contact": "Asked for a doctor's personal contact", "resume": "Carried on with the booking",
                }.get(kind)
        if text and text not in [s["text"] for s in seen]:
            seen.append({"text": text, "outcome": OUTCOME.get(outcome, outcome or "open")})
    return seen[:6]


PERIOD = {"morning": "mornings", "afternoon": "afternoons", "evening": "evenings"}


def notes(db, info, doctors):
    """What the caller said about family members on this call: current preferences first, read as one phrase
    ("Friday mornings"), then values the caller corrected, kept and marked as replaced."""
    people = {}
    for fact in (info or {}).get("facts") or []:
        if isinstance(fact, dict) and fact.get("s") == "caller":
            people.setdefault(fact.get("p") or "caller", []).append(fact)
    out = []
    for person, facts in list(people.items())[:6]:
        def shown(attr, value):
            if attr == "doctor":
                return "wants " + doctors.get(str(value), "a named doctor")
            if attr == "gender":
                return f"prefers a {value} doctor"
            if attr == "access":
                return {"stairs": "can't manage stairs", "wheelchair": "uses a wheelchair or walking aid"}.get(value, value)
            if attr == "day":
                return str(value).title()
            if attr == "period":
                return PERIOD.get(value, value)
            return str(value)[:80]
        current = [f for f in facts if f.get("st") != "superseded"]
        days = [shown("day", f["v"]) for f in current if f.get("a") == "day"]
        period = next((shown("period", f["v"]) for f in current if f.get("a") == "period"), "")
        items = []
        if days or period:
            when = " or ".join(days)
            items.append({"what": "when", "value": (when + " " + period).strip() if when else period.capitalize(),
                          "replaced": False})
        items += [{"what": f.get("a"), "value": shown(f.get("a"), f.get("v")), "replaced": False}
                  for f in current if f.get("a") not in {"day", "period"}]
        items += [{"what": f.get("a"), "value": shown(f.get("a"), f.get("v")), "replaced": True}
                  for f in facts if f.get("st") == "superseded"]
        unique = []
        for item in items:
            if item not in unique:
                unique.append(item)
        out.append({"person": "the caller" if person == "self" else person.replace("-", " "), "items": unique[:8]})
    return out


def transcript(db, call):
    """The call as staff read it: caller lines, Vocura lines and steps, in order. None if the call is unknown."""
    head = db.execute("SELECT opened_at, closed_at, language, channel FROM calls WHERE id=%s", (call,)).fetchone()
    if not head:
        return None
    opened, closed, language, channel = head
    stored = journey.rows(db, call)
    lines, heard, known = [], journey.heard(stored), []
    doctors = {str(i): name for i, name in db.execute("SELECT id, clinician FROM clinics WHERE source='hospital'")}
    last_info = None
    for turn, at, said, reply, decided, ms, detail, first, last in db.execute("""SELECT turn_id::text, at, said, reply, decided_by, ms,
            dialogue, first_event, last_event FROM turns WHERE call_id=%s ORDER BY at""", (call,)):
        known.append((first, last, at))
        if said is None:
            continue
        # A turn's time is when the caller finished speaking; Vocura answered `ms` later, after any steps it took.
        if said:
            lines.append({"at": at.isoformat(), "who": "caller", "text": said})
        if reply:
            info = detail or {}
            # Use the language of this turn, never translate an old reply
            # just because the caller changed language later.
            hindi = info.get("language",language) == "hi-IN"
            delivery = (info.get("playback") if info.get("channel") == "voice" else None) or heard.get(turn)
            workflow = info.get("memory",{}).get("goals",{}).get("workflow")
            status = workflow[1] if isinstance(workflow,list) and len(workflow)>1 else None
            lines.append({"at": (at + timedelta(milliseconds=ms or 0)).isoformat(), "who": "vocura",
                          "language":"hi" if hindi else "en",
                          "playback":delivery if delivery in {"started","committed","interrupted","completed","suppressed","substituted"} else None,
                          "workflow":status if status in {"paused","awaiting_caller","completed"} else None,
                          "text": spoken_back(info.get("spoken_hi") or localize(reply) if hindi else info.get("spoken") or reply), "english": spoken_back(reply) if hindi else None,
                          "instant": decided in ("rules", "memory"), "ms": ms, "_asked": at, "_known": last is not None,
                          "understood": understood(info, doctors)})
            if info.get("facts") is not None:
                last_info = info
    events = db.execute("""SELECT seq, call_id, kind, at, data FROM call_events WHERE call_id=%s AND kind=ANY(%s)
        ORDER BY seq""", (call, list(SHOWN))).fetchall()
    for row in events:
        shown = visible(row)
        words = step(shown)
        if words:
            lines.append({"at": shown["at"], "who": "step", "kind": shown["kind"], "text": words, "_place": place(known, shown["seq"])})
    # Where the turn of a step is not known: a step taken while working out a reply (a guide answer, a booking) is logged a
    # moment after the reply's own time, so a reply is read after every step that came within two seconds of it.
    steps = [datetime.fromisoformat(line["at"]) for line in lines if line["who"] == "step" and not line["_place"]]
    spoke = sorted(datetime.fromisoformat(line["at"]) for line in lines if line["who"] == "caller")
    def placed(line):
        at = datetime.fromisoformat(line["at"])
        asked, place = line.pop("_asked", None), line.pop("_place", None)
        if place:
            return place
        if line.pop("_known", False):
            at = asked
        elif asked is not None:
            # The window ends two seconds after the reply, or when the caller next speaks if that is sooner.
            later = [said for said in spoke if said > asked]
            ends = min([at + timedelta(seconds=2)] + later[:1])
            at = max([at] + [shown for shown in steps if asked <= shown < ends])
            # Elapsed request time includes waiting for the turn lock and
            # speculative retries. It can extend beyond the next caller's
            # stored timestamp. Keep the transcript grouped by turn while
            # retaining the original duration and event timestamps.
            if later and at >= later[0]:
                return (later[0], -1)
        return (at, {"caller": 0, "step": 1, "vocura": 2}[line["who"]])
    lines.sort(key=placed)
    actions = journey.actions(stored)
    return {"call": str(call), "at": opened.isoformat() if opened else None, "endedAt": closed.isoformat() if closed else None,
            "language": "hi" if language=="hi-IN" else "en", "channel": channel, "patient": callers.names([str(call)]).get(str(call)),
            "recorded": any(line["who"] == "caller" for line in lines), "lines": lines,
            "notes": notes(db, last_info, doctors) or journey.notes(db, call), "summary": call_summary.summaries(db, [call]).get(str(call)),
            **({"actions": actions} if actions else {})}
