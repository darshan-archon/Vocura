"""Append-only per-call event log. Later features record here; the staff stream reads it."""
import re

from psycopg.types.json import Jsonb

KINDS = frozenset("""screening.interrupted call.expired turn.received audio.check_in audio.unanswered audio.recognizer_unavailable audio.overlap_warning knowledge.answered knowledge.abstained knowledge.conflict
    supervision.connected supervision.left supervision.failed supervision.granted handoff.connection_lost handoff.handback handoff.withdrawn handoff.correction handoff.reassurance call.voice_end handoff.requested handoff.alerted handoff.paged handoff.repaged handoff.accepted handoff.token_issued handoff.joined
    handoff.confirmed handoff.page_failed handoff.page_attempt handoff.fallback handoff.resolved handoff.failed booking.pending booking.succeeded
    booking.permission booking.failed booking.unknown booking.not_made booking.reconciled notification.queued notification.failed
    hospital.lookup hospital.identified hospital.verification_failed hospital.registered hospital.code_sent hospital.demo_verification navigation.transition verification.invalidated
    hospital.rescheduled hospital.cancelled hospital.change_unconfirmed hospital.change_found waitlist.joined waitlist.moved waitlist.ended call.resumed call.withdrawn
    safety.asked screening.interrupted proxy.answered
    queue.urgent queue.callback callback.requested callback.assigned callback.attempted callback.noted callback.messaged callback.answered
    callback.completed callback.unreachable callback.cancelled followup.attempted followup.reassigned""".split())
BOOKING_TRANSACTION_FAILED = "booking_transaction_failed"
SECRET = re.compile(r"code|token|secret|password", re.I)


def check(kind, data):
    if kind not in KINDS:
        raise ValueError("Unknown audit kind: " + kind)
    if bad := [key for key in data if SECRET.search(key)]:
        raise ValueError("Audit data must not carry secrets: " + ", ".join(bad))


INSERT = "INSERT INTO call_events(call_id,kind,data) VALUES (%s,%s,%s) RETURNING seq"


def record(db, call_id, kind, **data):
    """Insert one event. Returns its number. Its place in the staff feed is given as the transaction commits
    (schema.sql, publish_call_event), so writing one never waits for another call.

    Data must be flat JSON-serialisable values (strings, not UUID/datetime)."""
    check(kind, data)
    return db.execute(INSERT, (call_id, kind, Jsonb(data))).fetchone()[0]


async def arecord(db, call_id, kind, **data):
    """record() for an AsyncConnection (the triage monitor)."""
    check(kind, data)
    return (await (await db.execute(INSERT, (call_id, kind, Jsonb(data)))).fetchone())[0]
