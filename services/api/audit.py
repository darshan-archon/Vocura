"""Append-only per-call event log. Later features record here; the staff stream reads it."""
import re

from psycopg.types.json import Jsonb

KINDS = frozenset("""screening.interrupted call.expired turn.received audio.check_in audio.unanswered audio.overlap_warning knowledge.answered knowledge.abstained knowledge.conflict
    supervision.connected supervision.left supervision.failed supervision.granted handoff.connection_lost handoff.handback handoff.withdrawn handoff.correction call.voice_end handoff.requested handoff.alerted handoff.paged handoff.repaged handoff.accepted handoff.token_issued handoff.joined
    handoff.confirmed handoff.page_failed handoff.page_attempt handoff.fallback handoff.resolved handoff.failed booking.pending booking.succeeded
    booking.permission booking.failed booking.unknown booking.not_made booking.reconciled notification.queued notification.failed
    hospital.lookup hospital.identified hospital.verification_failed hospital.registered hospital.code_sent
    hospital.rescheduled hospital.cancelled hospital.change_unconfirmed waitlist.joined waitlist.moved waitlist.ended call.resumed call.withdrawn
    queue.urgent queue.callback callback.requested callback.assigned callback.attempted callback.noted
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
    """Insert one event; the xact lock makes seq order equal commit order. Returns seq.

    The lock is held until the surrounding transaction commits, so inside a turn call record()
    as late as practical. Data must be flat JSON-serialisable values (strings, not UUID/datetime)."""
    check(kind, data)
    with db.transaction():  # in autocommit the lock must live as long as the insert
        # Intentionally the booking-feed lock (870042, see publish_booking_change): one lock, one commit order.
        db.execute("SELECT pg_advisory_xact_lock(870042)")
        return db.execute(INSERT, (call_id, kind, Jsonb(data))).fetchone()[0]


async def arecord(db, call_id, kind, **data):
    """record() for an AsyncConnection (the triage monitor)."""
    check(kind, data)
    async with db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock(870042)")
        return (await (await db.execute(INSERT, (call_id, kind, Jsonb(data)))).fetchone())[0]
