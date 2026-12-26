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
    by = d.get("by") or "Staff"
    match kind:
        case "booking.succeeded":
            what = OPERATIONS.get(d.get("operation"), "Updated")
            return f"{what} {short_time(d.get('slot'))}" + (f", reference {d['ref']}" if d.get("ref") else "")
        case "booking.failed":
            return "The booking did not go through" + (f" ({d['reason'].replace('_', ' ')})" if d.get("reason") else "")
        case "booking.unknown":
            return "The booking outcome was unclear: check the hospital book"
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
            return "Urgent request added to the staff queue"
        case "handoff.paged":
            return "First alert sent to the paging service"
        case "handoff.repaged":
            return "Repeat alert sent to the paging service"
        case "handoff.accepted":
            return f"{by} accepted"
        case "handoff.joined":
            return "Staff microphone detected"
        case "handoff.confirmed":
            return f"{by} confirmed two-way communication"
        case "handoff.page_failed":
            return "Paging service did not confirm delivery"
        case "handoff.connection_lost":
            return "The staff connection dropped"
        case "handoff.fallback":
            return "Request returned to the staff queue"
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
    return "No request", "quiet"


def history(db, day=None, patient=None, limit=200, offset=0, summed=True):
    """Calls, newest first: on one India-time day, or for one hospital patient. Counting does not need the summaries."""
    # A caller who gave up waiting for a free line never reached reception (call_queue.py): not a call here.
    where, params = ["c.opened_at IS NOT NULL", """NOT EXISTS (SELECT 1 FROM call_queue q
        WHERE q.call_id=c.id AND q.admitted_at IS NULL)"""], {"limit": limit,"offset":offset}
    if patient is not None:
        where.append("c.his_patient=%(patient)s")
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
            (SELECT round(avg(t.ms)) FROM turns t WHERE t.call_id=c.id AND t.ms IS NOT NULL)
        FROM calls c LEFT JOIN handoffs h ON h.call_id=c.id
        WHERE {' AND '.join(where)} ORDER BY c.opened_at DESC,c.id DESC LIMIT %(limit)s OFFSET %(offset)s""", params).fetchall()
    who = callers.names([r[0] for r in rows])
    told = call_summary.summaries(db, [r[0] for r in rows]) if summed else {}
    items = []
    for (call, opened, closed, language, channel, handed, urgent, accepted, joined, ended, resolved, reason,
         kinds, operations, first, turns, instant, ms) in rows:
        kinds = set(kinds) | {op for op in operations if op}
        handoff = (urgent, accepted, joined, ended, resolved) if handed else None
        words, tone = outcome(kinds, handoff)
        flags = []
        if urgent:
            flags.append("urgent")
        if handed and ended and not joined and not resolved:
            flags.append("call back")
        if "knowledge.abstained" in kinds or "knowledge.conflict" in kinds:
            flags.append("unanswered")
        if {"booking.failed", "booking.unknown"} & kinds:
            flags.append("booking problem")
        if "call.resumed" in kinds:
            flags.append("called again")
        items.append({
            "call": call, "at": opened.isoformat(), "seconds": round((closed - opened).total_seconds()) if closed else None,
            "live": closed is None, "language": "hi" if language == "hi-IN" else "en", "channel": channel,
            "patient": who.get(call), "asked": first, "outcome": words, "tone": tone, "flags": flags,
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


def transcript(db, call):
    """The call as staff read it: caller lines, Vocura lines and steps, in order. None if the call is unknown."""
    head = db.execute("SELECT opened_at, closed_at, language, channel FROM calls WHERE id=%s", (call,)).fetchone()
    if not head:
        return None
    opened, closed, language, channel = head
    hindi = language == "hi-IN"
    stored = journey.rows(db, call)
    lines, heard, known = [], journey.heard(stored), []
    for turn, at, said, reply, decided, ms, first, last in db.execute("""SELECT turn_id::text, at, said, reply, decided_by, ms, first_event, last_event
            FROM turns WHERE call_id=%s ORDER BY at""", (call,)):
        known.append((first, last, at))
        # A turn's time is when the caller finished speaking; Vocura answered `ms` later, after any steps it took.
        if said:
            lines.append({"at": at.isoformat(), "who": "caller", "text": said})
        if reply and said is not None:
            lines.append({"at": (at + timedelta(milliseconds=ms or 0)).isoformat(), "who": "vocura",
                          "text": spoken_back(localize(reply) if hindi else reply), "english": spoken_back(reply) if hindi else None,
                          "instant": decided in ("rules", "memory"), "ms": ms, "_asked": at, "_known": last is not None,
                          **({"playback": heard[turn]} if turn in heard else {})})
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
        return (at, {"caller": 0, "step": 1, "vocura": 2}[line["who"]])
    lines.sort(key=placed)
    extra = {"notes": journey.notes(db, call), "actions": journey.actions(stored)}
    return {"call": str(call), "at": opened.isoformat() if opened else None, "endedAt": closed.isoformat() if closed else None,
            "language": "hi" if hindi else "en", "channel": channel, "patient": callers.names([str(call)]).get(str(call)),
            "recorded": any(line["who"] == "caller" for line in lines), "lines": lines,
            "summary": call_summary.summaries(db, [call])[str(call)], **{key: value for key, value in extra.items() if value}}
