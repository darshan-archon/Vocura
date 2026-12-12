"""Append-only per-call event log. Later features record here; the staff stream reads it."""
import re

from psycopg.types.json import Jsonb

KINDS = frozenset("""turn.received knowledge.answered knowledge.abstained knowledge.conflict
    handoff.requested handoff.alerted handoff.accepted handoff.token_issued handoff.joined
    handoff.fallback handoff.resolved handoff.failed booking.pending booking.succeeded
    booking.failed booking.unknown booking.reconciled notification.queued notification.failed""".split())
SECRET = re.compile(r"code|token|secret|password", re.I)


def record(db, call_id, kind, **data):
    """Insert one event; the xact lock makes seq order equal commit order. Returns seq."""
    if kind not in KINDS:
        raise ValueError("Unknown audit kind: " + kind)
    if bad := [key for key in data if SECRET.search(key)]:
        raise ValueError("Audit data must not carry secrets: " + ", ".join(bad))
    with db.transaction():  # in autocommit the lock must live as long as the insert
        db.execute("SELECT pg_advisory_xact_lock(870044)")
        return db.execute("INSERT INTO call_events(call_id,kind,data) VALUES (%s,%s,%s) RETURNING seq",
                          (call_id, kind, Jsonb(data))).fetchone()[0]
