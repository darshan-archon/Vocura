"""Phone alerts for urgent callers, so an urgent call does not depend on someone watching a screen.

An urgent caller rings every open Vocura desk at once (the desk chimes and the wall screen turns red). If nobody has
accepted within PHONE_AFTER seconds, this sends a phone alert; if still nobody has accepted by REPAGE_AFTER, it
sends one more. A responder whose connection fails puts the caller back on every desk and phones ring at once.

PAGER_URL can be an ntfy topic URL (the free ntfy phone app subscribes to it and rings even when the phone is locked)
or any webhook that accepts a plain-text POST. The alert never names the patient or the symptom: only that an urgent
caller is waiting. Each alert is recorded on the call (handoff.paged, handoff.repaged), so the desk shows it.
Without PAGER_URL nothing here runs and nothing is recorded.
"""
import asyncio
import logging
import os

import httpx
import psycopg

import audit

PHONE_AFTER = 60
REPAGE_AFTER = 180
TEXT = {
    "handoff.paged": ("Urgent caller waiting", "Nobody has accepted for a minute. Open the Vocura desk and accept the call."),
    "handoff.repaged": ("Urgent caller still waiting", "Still not accepted after three minutes. Open the Vocura desk now."),
    "handoff.fallback": ("Urgent caller needs someone again", "The staff connection failed. Open the Vocura desk and accept the call."),
}


def configured():
    return bool(os.environ.get("PAGER_URL"))


def page(title, text):
    response = httpx.post(os.environ["PAGER_URL"], content=text.encode(), timeout=5,
                          headers={"Title": title, "Priority": "urgent", "Tags": "rotating_light"})
    response.raise_for_status()


def send(kind):
    try:
        page(*TEXT[kind])
    except httpx.HTTPError:
        logging.getLogger(__name__).warning("Phone alert not delivered")


def escalate(db):
    """Record (and return) the phone alerts now due for urgent callers nobody has accepted."""
    due = db.execute("""SELECT h.call_id,
            CASE WHEN NOT EXISTS (SELECT 1 FROM call_events e WHERE e.call_id=h.call_id AND e.kind='handoff.paged'
                                  AND e.at>=h.fallback_at) THEN 'handoff.paged' ELSE 'handoff.repaged' END
        FROM handoffs h JOIN calls c ON c.id=h.call_id
        WHERE h.triage_at IS NOT NULL AND h.fallback_at IS NOT NULL AND h.accepted_by IS NULL
          AND h.ended_at IS NULL AND h.resolved_at IS NULL AND c.closed_at IS NULL
          AND h.fallback_at <= now() - %s * interval '1 second'
          AND NOT EXISTS (SELECT 1 FROM call_events e WHERE e.call_id=h.call_id AND e.kind='handoff.repaged'
                          AND e.at>=h.fallback_at)
          AND (NOT EXISTS (SELECT 1 FROM call_events e WHERE e.call_id=h.call_id AND e.kind='handoff.paged'
                           AND e.at>=h.fallback_at)
               OR h.fallback_at <= now() - %s * interval '1 second')
        FOR UPDATE OF h SKIP LOCKED""", (PHONE_AFTER, REPAGE_AFTER)).fetchall()
    for call, kind in due:
        audit.record(db, call, kind, after=PHONE_AFTER if kind == "handoff.paged" else REPAGE_AFTER)
    return [kind for _, kind in due]


def failed_connections(db, after):
    """Urgent responders whose connection failed since event `after`: (new position, count)."""
    rows = db.execute("""SELECT e.seq FROM call_events e JOIN handoffs h ON h.call_id=e.call_id
        WHERE e.seq>%s AND e.kind='handoff.fallback' AND h.triage_at IS NOT NULL ORDER BY e.seq""", (after,)).fetchall()
    return (rows[-1][0] if rows else after), len(rows)


def latest(db):
    return db.execute("SELECT coalesce(max(seq), 0) FROM call_events").fetchone()[0]


def check(after):
    with psycopg.connect() as db:
        kinds = escalate(db)
        db.commit()
        after, failed = failed_connections(db, after)
    for kind in kinds + ["handoff.fallback"] * failed:
        send(kind)
    return after


async def worker():
    if not configured():
        return
    with psycopg.connect() as db:
        after = latest(db)  # page only what happens from now on
    while True:
        try:
            after = await asyncio.to_thread(check, after)
        except psycopg.Error:
            logging.getLogger(__name__).warning("Phone alerts paused; database unavailable")
        await asyncio.sleep(2)
