"""Phone alerts for urgent callers, so an urgent call does not depend on someone watching a screen.

With PAGER_URL set, the API posts a short alert when an urgent caller is routed to the nurse on duty, and again when
nobody accepted in time and the call moves to the supervisors. PAGER_URL can be an ntfy topic URL (the free ntfy phone
app subscribes to it and rings even when the phone is locked) or any webhook that accepts a plain-text POST.

The alert never names the patient or the symptom: only that an urgent caller is waiting and who should answer.
Without PAGER_URL nothing here runs.
"""
import asyncio
import logging
import os

import httpx
import psycopg

ALERTS = ("handoff.alerted", "handoff.fallback")


def configured():
    return bool(os.environ.get("PAGER_URL"))


def alert(kind, data):
    """(title, text) for one handoff event, or None if it needs no page."""
    if kind == "handoff.alerted":
        if data.get("fallback"):
            return "Urgent caller waiting", "No triage nurse is on duty. Supervisors: open the Vocura desk and accept the call."
        return "Urgent caller waiting", f"{data.get('nurse') or 'Triage nurse'}: open the Vocura desk and accept the call."
    if kind == "handoff.fallback" and data.get("reason") != "no_coverage":  # no_coverage was paged with the alert
        return "Urgent caller still waiting", "Nobody accepted in time. Supervisors: open the Vocura desk and accept the call now."
    return None


def page(title, text):
    response = httpx.post(os.environ["PAGER_URL"], content=text.encode(), timeout=5,
                          headers={"Title": title, "Priority": "urgent", "Tags": "rotating_light"})
    response.raise_for_status()


def latest(db):
    return db.execute("SELECT coalesce(max(seq), 0) FROM call_events").fetchone()[0]


def due(db, after):
    return db.execute("""SELECT seq, kind, data FROM call_events WHERE seq>%s AND kind=ANY(%s)
        ORDER BY seq LIMIT 50""", (after, list(ALERTS))).fetchall()


def deliver(after):
    """Page every alert after `after`; returns the new position. A failed page is logged and not retried."""
    with psycopg.connect() as db:
        rows = due(db, after)
    for seq, kind, data in rows:
        message = alert(kind, data)
        if message:
            try:
                page(*message)
            except httpx.HTTPError:
                logging.getLogger(__name__).warning("Phone alert not delivered")
        after = seq
    return after


async def worker():
    if not configured():
        return
    with psycopg.connect() as db:
        after = latest(db)  # page only what happens from now on
    while True:
        try:
            after = await asyncio.to_thread(deliver, after)
        except psycopg.Error:
            logging.getLogger(__name__).warning("Phone alerts paused; database unavailable")
        await asyncio.sleep(2)
