"""Background jobs run in one API process at a time, so several API processes can serve callers side by side.

The jobs (hospital sync, patient messages, waiting-list moves, phone alerts, retention, reminders, the triage monitor,
registry mail) each loop forever. Two copies would page staff twice, record triage events twice and race to send the
same message. Each API process tries to take one PostgreSQL advisory lock on a connection of its own; the process
that holds it runs every job, the others try again every RETRY seconds. When the leader stops or loses its database
connection, PostgreSQL drops the lock and another process takes over within RETRY seconds.

Between the leader's database connection dying and the leader noticing (up to CHECK seconds), a new leader may start:
every job is written to tolerate that (row locks with SKIP LOCKED, idempotency keys at the hospital, one-row-per-event
guards), so the cost is a little repeated work, not a repeated message.

A job that hangs raises nothing, so it is watched by its passes: it sets `job.every` (seconds between passes) and calls
passed(job) after each completed one. since() says how long ago that was, for a health page.
"""
import asyncio
import logging
import os
import socket
import time

import psycopg

LOCK = 870100
RETRY = float(os.environ.get("LEADER_RETRY_SECONDS", "10"))
CHECK = float(os.environ.get("LEADER_CHECK_SECONDS", "5"))
state = {"leading": False, "since": None, "process": f"{socket.gethostname()}:{os.getpid()}"}
log = logging.getLogger(__name__)
STALE = 5       # intervals without a completed pass before it is logged
GRACE = 60      # never sooner than this: one pass of a two-second job may wait on several slow services
last = {}       # watched job -> when it last completed a pass (or when this process began to lead)
late = set()    # already logged, until it completes a pass again


def name(job):
    return f"{job.__module__}.{job.__name__}"


def passed(job):
    last[name(job)] = time.monotonic()
    late.discard(name(job))


def since():
    """{job: seconds since its last completed pass}; empty in a process that does not lead."""
    now = time.monotonic()
    return {job: round(now - at) for job, at in last.items()}


def watch(jobs, tasks):
    for job, task in zip(jobs, tasks):
        key, every = name(job), getattr(job, "every", None)
        if task.done() and not task.cancelled() and task.exception() is None:
            last.pop(key, None)     # a disabled job that has ended is not late
        elif every and key in last and key not in late and time.monotonic() - last[key] > max(STALE * every, GRACE):
            late.add(key)
            log.error("Background job %s has not completed a pass for %s seconds", key, round(time.monotonic() - last[key]))


async def hold_and_run(jobs, connect=psycopg.AsyncConnection.connect):
    """Once: take the lock if free and run `jobs` (coroutine functions) until the lock connection fails or we are
    cancelled. Returns False when another process leads."""
    try:
        conn = await connect(autocommit=True, application_name="vocura-leader")
    except psycopg.Error:
        return False
    try:
        # One leader per schema: a test run in its own schema leads its own jobs beside the real API.
        got = (await (await conn.execute("SELECT pg_try_advisory_lock(%s, hashtext(current_schema()))",
                                         (LOCK,))).fetchone())[0]
        if not got:
            return False
        state.update(leading=True, since=asyncio.get_running_loop().time())
        log.info("This API process runs the background jobs")
        for job in jobs:
            if getattr(job, "every", None):
                passed(job)
        tasks = [asyncio.create_task(job()) for job in jobs]
        try:
            # Disabled jobs can exit normally. Restart crashed jobs independently.
            while not all(task.done() and not task.cancelled() and task.exception() is None for task in tasks):
                await asyncio.sleep(CHECK)
                for index, task in enumerate(tasks):
                    if task.done() and (task.cancelled() or task.exception() is not None):
                        job = jobs[index]
                        log.error("Restarting failed background job %s.%s", job.__module__, job.__name__)
                        state["restarts"] = state.get("restarts", 0) + 1
                        tasks[index] = asyncio.create_task(job())
                watch(jobs, tasks)
                try:
                    await conn.execute("SELECT 1")
                except psycopg.Error:
                    log.warning("Lost the background-jobs lock connection; stopping the jobs here")
                    break
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            state.update(leading=False, since=None)
            last.clear()
            late.clear()
        return True
    finally:
        await conn.close()


async def run(jobs):
    """Forever: lead when possible, otherwise wait and try again."""
    while True:
        try:
            await hold_and_run(jobs)
        except psycopg.Error:
            log.warning("Background-jobs lock unavailable; trying again", exc_info=True)
        await asyncio.sleep(RETRY)


def migration_lock(db):
    """Held for the schema transaction at start-up, so two API processes never migrate at the same moment."""
    db.execute("SELECT pg_advisory_xact_lock(870101, hashtext(current_schema()))")
