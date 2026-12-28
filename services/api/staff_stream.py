"""Staff dashboard stream: resumable frames over two commit-ordered sequences, and the per-call timeline.

Cursor (SSE `id:`, Last-Event-ID header, or ?after=) is "b<n>.e<m>": n is the last booking_updates.seq and m the last
call_events.pos already delivered. They are separate sequences, so one number cannot cover both; each frame's id is
the cursor *after* that frame, so resuming from any frame id replays exactly the frames after it. Both numbers are given
under advisory lock 870042 as a transaction commits, so their order is commit order: every row up to the highest is
already committed, which is why the cursor can safely jump to the highest once a batch is drained. A cursor that is malformed, ahead of the head of either
sequence, or more than WINDOW behind it gets one `stream.reset` frame (carrying the current cursor) and the stream ends:
the client reconnects without a cursor and receives a fresh snapshot."""
import asyncio
import json
import re

import psycopg

from audit import BOOKING_TRANSACTION_FAILED

WINDOW = 2000
BATCH = 100
BACKLOG = 20
CURSOR = re.compile(r"b(\d{1,18})\.e(\d{1,18})", re.ASCII)

# Fields each audit kind may show to staff. Identity, token and op fields are not listed, so they never leave the API.
SHOWN = {
    "supervision.connected": ("mode","by"), "supervision.left": ("mode","by"), "supervision.failed": ("mode","by"),
    "supervision.granted": ("mode","by"), "handoff.connection_lost": ("reason",), "handoff.handback": ("by",),
    "handoff.requested": ("reason",), "handoff.alerted": ("desks",), "handoff.paged": ("after",), "handoff.repaged": ("after",), "handoff.fallback": ("reason",),
    "handoff.failed": ("reason",), "handoff.accepted": ("by",), "handoff.token_issued": (), "handoff.joined": (),
    "handoff.resolved": ("by",), "handoff.confirmed": ("by",), "handoff.page_failed": (),
    "handoff.withdrawn": (), "handoff.correction": (),
    "knowledge.answered": ("lang", "doc_id", "version", "heading"), "knowledge.abstained": ("lang",),
    "knowledge.conflict": ("lang", "fact_key", "doc_ids"),
    "booking.succeeded": ("operation", "slot", "ref"), "booking.failed": ("operation", "slot", "reason"),
    "booking.unknown": ("operation",), "booking.not_made": (), "booking.reconciled": ("operation", "ref"),
    # Steps the receptionist took in the hospital system on the call. Counts and references only, never a date of birth.
    "hospital.lookup": ("matches",), "hospital.identified": ("purpose",), "hospital.verification_failed": (),
    "hospital.registered": ("mrn", "created"), "hospital.code_sent": (), "hospital.demo_verification": ("purpose",),
    "navigation.transition": ("action","before","after"), "verification.invalidated": ("purpose",), "booking.permission": ("needs",), "hospital.rescheduled": ("appointment",),
    "hospital.cancelled": ("appointment",),
    "waitlist.joined": ("wanted", "period"), "waitlist.moved": ("appointment", "slot", "earlier"), "waitlist.ended": ("wanted", "by"),
    "call.resumed": ("purpose",), "proxy.answered": ("relation", "answer"), "safety.asked": (),
}


def visible_detail(kind, data):
    # Use the same allowlist for stream, timeline and the live queue.
    detail = {key: data[key] for key in SHOWN.get(kind, ()) if key in data}
    if kind == "booking.unknown":
        # Older rows contain arbitrary dependency error text. Expose the category only.
        detail["reason"] = BOOKING_TRANSACTION_FAILED
    return detail


def visible(row):
    seq, call, kind, at, data = row[:5]
    return {"seq": seq, "call": str(call), "kind": kind, "at": at.isoformat(), "detail": visible_detail(kind, data)}


def cursor_id(booking, call):
    return f"b{booking}.e{call}"


def parse(text):
    match = CURSOR.fullmatch(text or "")
    return (int(match[1]), int(match[2])) if match else None


def booking_rows(db, refs):
    # `slot` keeps its display text for older clients; `starts` (IST wall time), clinic, doctor, patient and name are
    # for the console's appointment views. The name is the synthetic preferred name the caller gave, if any.
    return [{"reference": ref, "slot": start.strftime("%d %b %Y · %H:%M IST") if start else "Cancelled",
             "visitType": visit or booked_type, "arrivalSupport": support, "visitStatus": status, "followUp": followup,
             "starts": start.isoformat() if start else None, "cancelled": cancelled, "clinic": department,
             "doctor": clinician, "patient": patient, "name": name or None, "language": language}
            for ref, start, visit, support, status, followup, cancelled, department, clinician, patient, name,
                booked_type, language in db.execute("""SELECT b.ref,b.starts,i.visit_type,
                i.arrival_support,v.status,v.follow_up,b.cancelled_at IS NOT NULL,c.department,c.clinician,p.patient_no,
                coalesce(b.his_name,i.preferred_name,nullif(k.intake_alias,'')),b.visit_type,k.language FROM bookings b
                LEFT JOIN intake i ON i.call_id=b.call_id AND i.stage='complete' LEFT JOIN visits v USING(ref)
                LEFT JOIN clinics c ON c.id=b.clinic
                LEFT JOIN demo_patients p ON p.origin_call=b.call_id LEFT JOIN calls k ON k.id=b.call_id
                WHERE b.ref=ANY(%s) ORDER BY array_position(%s::text[],b.ref)""", (refs, refs)).fetchall()]


def call_frames(rows, booking, end):
    """Call frames; the last carries `end` (the drained position), earlier ones their own seq."""
    return [("call", cursor_id(booking, end if i == len(rows) - 1 else row[5]), visible(row))
            for i, row in enumerate(rows)]


def staff_frames(db, cursor):
    """-> ([(event, id, data)], next cursor). cursor None = first connect (snapshot); next None = stream is over.

    A frame with data None is an id-only frame: it moves the browser's Last-Event-ID without dispatching."""
    head = (db.execute("SELECT coalesce(max(seq),0) FROM booking_updates").fetchone()[0],
            db.execute("SELECT coalesce(max(pos),0) FROM call_events").fetchone()[0])
    kinds = list(SHOWN)
    if cursor is None:
        refs = [ref for (ref,) in db.execute("SELECT ref FROM events ORDER BY seq DESC LIMIT 100").fetchall()]
        rows = db.execute("""SELECT seq,call_id,kind,at,data,pos FROM call_events WHERE pos<=%s AND kind=ANY(%s)
            ORDER BY pos DESC LIMIT %s""", (head[1], kinds, BACKLOG)).fetchall()[::-1]
        start = rows[0][5] - 1 if rows else head[1]
        return ([(None, cursor_id(head[0], start), booking_rows(db, refs))] + call_frames(rows, head[0], head[1]),
                cursor_id(*head))
    have = parse(cursor)
    if not have or have[0] > head[0] or have[1] > head[1] or have[0] < head[0] - WINDOW or have[1] < head[1] - WINDOW:
        return [("stream.reset", None, {"cursor": cursor_id(*head)})], None
    changes = db.execute("SELECT seq,ref FROM booking_updates WHERE seq>%s AND seq<=%s ORDER BY seq LIMIT %s",
                         (have[0], head[0], BATCH)).fetchall()
    rows = db.execute("""SELECT seq,call_id,kind,at,data,pos FROM call_events WHERE pos>%s AND pos<=%s AND kind=ANY(%s)
        ORDER BY pos LIMIT %s""", (have[1], head[1], kinds, BATCH)).fetchall()
    # A short batch drained its range, so move to the head; a full one resumes after its last row.
    booking = changes[-1][0] if len(changes) == BATCH else head[0]
    call = rows[-1][5] if len(rows) == BATCH else head[1]
    frames = []
    if changes:
        refs = list(dict.fromkeys(ref for _, ref in changes))
        frames.append(("changes", cursor_id(booking, have[1]), booking_rows(db, refs)))
    frames += call_frames(rows, booking, call)
    if not frames and (booking, call) != have:
        frames.append((None, cursor_id(booking, call), None))
    return frames, cursor_id(booking, call)


def sse(event, id_, data):
    return ((f"id: {id_}\n" if id_ else "") + (f"event: {event}\n" if event else "")
            + (f"data: {json.dumps(data, ensure_ascii=False)}\n" if data is not None else "") + "\n")


async def pause():
    await asyncio.sleep(1)


def tick(username, cursor):
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM staff_accounts WHERE username=%s AND active", (username,)).fetchone():
            return None, cursor
        return staff_frames(db, cursor)


async def stream(username, cursor):
    """Poll once a second; ends on reset or when the account is deactivated (re-checked every tick)."""
    while True:
        frames, cursor = await asyncio.to_thread(tick, username, cursor)
        if frames is None:
            return
        for frame in frames:
            yield sse(*frame)
        if cursor is None:
            return
        if not frames:
            yield ": live\n\n"
        await pause()


def timeline(db, call):
    """Ordered, masked events plus the fields extracted so far; None if the call is unknown."""
    if not db.execute("SELECT 1 FROM calls WHERE id=%s", (call,)).fetchone():
        return None
    rows = db.execute("""SELECT seq,call_id,kind,at,data FROM call_events WHERE call_id=%s AND kind=ANY(%s)
        ORDER BY seq DESC LIMIT 500""", (call, list(SHOWN))).fetchall()
    intake = db.execute("""SELECT stage,preferred_name,visit_type FROM intake
        WHERE (call_id=%s AND handling_call IS NULL) OR handling_call=%s""", (call, call)).fetchone()
    purpose = db.execute("SELECT purpose FROM return_sessions WHERE call_id=%s", (call,)).fetchone()
    return {"call": str(call), "events": [visible(row) for row in reversed(rows)],
            "fields": {"intake": intake and {"stage": intake[0], "visitType": intake[2], "name": intake[1]},
                       "returnPurpose": purpose and purpose[0]}}
