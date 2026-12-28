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
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg

import audit
import leader

# Its own threads: an urgent page must not queue behind slow hospital lookups in the shared pool.
THREADS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pager")
PHONE_AFTER = max(1,int(os.getenv("PAGER_AFTER_SECONDS","60")))
REPAGE_AFTER = max(PHONE_AFTER+1,int(os.getenv("PAGER_REPEAT_SECONDS","180")))
TEXT = {
    "handoff.paged": ("Urgent caller waiting", "Nobody has accepted by the first deadline. Open the Vocura desk and accept the call."),
    "handoff.repaged": ("Urgent caller still waiting", "Still not accepted after the second deadline. Open the Vocura desk now."),
    "handoff.fallback": ("Urgent caller needs someone again", "The staff connection failed. Open the Vocura desk and accept the call."),
}


def configured():
    return bool(os.environ.get("PAGER_URL"))


def page(title, text):
    response = httpx.post(os.environ["PAGER_URL"], content=text.encode(), timeout=5,
                          headers={"Title": title, "Priority": "urgent", "Tags": "rotating_light"})
    response.raise_for_status()


def latest(db):
    return db.execute("SELECT coalesce(max(seq), 0) FROM call_events").fetchone()[0]


def reserve(db):
    # The attempt changes on every fallback. A lease survives crashes between commit and HTTP.
    rows = db.execute("""SELECT h.call_id,h.attempt,
        CASE WHEN NOT EXISTS (SELECT 1 FROM alert_delivery d WHERE d.call_id=h.call_id AND d.attempt=h.attempt
                         AND d.kind='handoff.paged' AND sent_at IS NOT NULL)
             THEN 'handoff.paged' ELSE 'handoff.repaged' END,
        EXISTS (SELECT 1 FROM call_events e WHERE e.call_id=h.call_id AND e.kind='handoff.fallback'
                     AND e.at >= h.fallback_at - interval '1 second'),
        extract(epoch from now()-h.fallback_at)
        FROM handoffs h JOIN calls c ON c.id=h.call_id
        WHERE h.triage_at IS NOT NULL AND h.fallback_at IS NOT NULL AND h.accepted_by IS NULL
          AND h.ended_at IS NULL AND h.resolved_at IS NULL AND c.closed_at IS NULL
        FOR UPDATE OF h SKIP LOCKED""").fetchall()
    for call, attempt, kind, fallback, age in rows:
        if age < (REPAGE_AFTER if kind == "handoff.repaged" else 0 if fallback else PHONE_AFTER):
            continue
        lease = db.execute("""INSERT INTO alert_delivery(call_id,attempt,kind,tries,retry_at)
            VALUES (%s,%s,%s,1,now()+interval '30 seconds')
            ON CONFLICT(call_id,attempt,kind) DO UPDATE SET tries=alert_delivery.tries+1,retry_at=now()+interval '30 seconds'
            WHERE alert_delivery.sent_at IS NULL AND alert_delivery.retry_at<=now() RETURNING tries""",
            (call,attempt,kind)).fetchone()
        if lease:
            audit.record(db, call, "handoff.page_attempt", number=lease[0])
            return call,attempt,kind,fallback,lease[0]


def check(after=0):
    # At-least-once delivery. HTTP success means provider acceptance only.
    for _ in range(10):
        with psycopg.connect() as db:
            job = reserve(db)
        if not job:
            break
        call,attempt,kind,fallback,number = job
        try:
            page(*TEXT["handoff.fallback" if fallback and kind=="handoff.paged" else kind])
            ok = True
        except httpx.HTTPError:
            ok = False
            logging.warning("Pager unavailable. Retry scheduled.")
        with psycopg.connect() as db:
            db.execute("""UPDATE alert_delivery SET sent_at=CASE WHEN %s THEN now() END,
                retry_at=now()+%s*interval '1 second' WHERE call_id=%s AND attempt=%s AND kind=%s""",
                (ok,min(60,2**min(number,6)),call,attempt,kind))
            if db.execute("SELECT 1 FROM handoffs WHERE call_id=%s AND attempt=%s FOR UPDATE",(call,attempt)).fetchone():
                audit.record(db,call,kind if ok else "handoff.page_failed",number=number)
    return after


async def worker():
    if not configured():
        return
    while True:
        try:
            await asyncio.get_running_loop().run_in_executor(THREADS, check)
            leader.passed(worker)
        except psycopg.Error:
            logging.warning("Phone alerts paused, database unavailable")
        await asyncio.sleep(2)


worker.every = 2
