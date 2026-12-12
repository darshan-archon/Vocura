"""Persistent nurse assignments and microphone-confirmed urgent handoffs."""
import asyncio
import logging

import aiohttp
import psycopg
from livekit import api

import audit


TIMEOUT_SECONDS = 90


def assign(db, call):
    """Snapshot the duty roster exactly once, including on a routine-to-urgent upgrade."""
    row = db.execute("""UPDATE handoffs SET reason='Urgency or distress', triage_at=clock_timestamp(),
        assigned_nurse=d.nurse, accepted_at=NULL, accepted_by=NULL,
        fallback_at=CASE WHEN d.nurse IS NULL THEN clock_timestamp() END
        FROM (SELECT (SELECT username FROM staff_accounts WHERE active AND on_duty
                       AND role='triage_nurse') AS nurse) d
        WHERE call_id=%s AND triage_at IS NULL AND resolved_at IS NULL
        RETURNING assigned_nurse""", (call,)).fetchone()
    if row:
        audit.record(db, call, "handoff.alerted", nurse=row[0], fallback=row[0] is None)
        if row[0] is None:
            audit.record(db, call, "handoff.fallback", reason="no_coverage")


def participant_id(call, fallback):
    return ("staff-supervisor-" if fallback else "staff-nurse-") + str(call)


def status(accepted, joined, fallback, resolved):
    if resolved:
        return "Resolved"
    if fallback:
        return "Supervisor joined" if joined else "Fallback open"
    if joined:
        return "Triage nurse joined"
    return "Nurse accepted" if accepted else "Waiting for triage nurse"


def may_accept(user, assigned, fallback, owner):
    if fallback:
        return user["role"] == "supervisor" and owner in (None, user["username"])
    return user["role"] == "triage_nurse" and user["username"] == assigned


async def microphone_connected(livekit, call, identity):
    try:
        person = await livekit.room.get_participant(api.RoomParticipantIdentity(room=str(call), identity=identity))
        return person.state == api.ParticipantInfo.ACTIVE and any(
            track.type == api.TrackType.AUDIO and track.source == api.TrackSource.MICROPHONE
            and not track.muted for track in person.tracks)
    except (api.TwirpError, aiohttp.ClientError, TimeoutError):
        return False


async def inspect_routine(livekit, call, owner):
    identity = "staff-" + str(call)
    if not await microphone_connected(livekit, call, identity):
        return False
    async with await psycopg.AsyncConnection.connect() as db:
        changed = await db.execute("""UPDATE handoffs SET joined_at=clock_timestamp()
            WHERE call_id=%s AND accepted_by=%s AND triage_at IS NULL
            AND resolved_at IS NULL AND ended_at IS NULL AND joined_at IS NULL""", (call, owner))
        if changed.rowcount:
            await audit.arecord(db, call, "handoff.joined", identity=identity)
    return True


async def inspect_assignment(livekit, call, assigned, accepted, fallback):
    connected = accepted and await microphone_connected(livekit, call, participant_id(call, fallback))
    async with await psycopg.AsyncConnection.connect() as db:
        # A stale probe must not change a resolved or newly claimed assignment.
        guard = """ WHERE call_id=%s AND resolved_at IS NULL AND joined_at IS NULL AND ended_at IS NULL
            AND accepted_by IS NOT DISTINCT FROM %s AND (fallback_at IS NOT NULL)=%s"""
        args = (call, accepted, fallback)
        if connected:
            if (await db.execute("UPDATE handoffs SET joined_at=clock_timestamp()" + guard, args)).rowcount:
                await audit.arecord(db, call, "handoff.joined", identity=participant_id(call, fallback))
        elif not fallback:
            row = await (await db.execute("""UPDATE handoffs SET fallback_at=clock_timestamp(),
                accepted_at=NULL,accepted_by=NULL""" + guard + """
                AND (triage_at<=clock_timestamp()-(%s * interval '1 second') OR NOT EXISTS
                    (SELECT 1 FROM staff_accounts WHERE username=%s AND active))
                RETURNING triage_at<=clock_timestamp()-(%s * interval '1 second')""",
                (*args, TIMEOUT_SECONDS, assigned, TIMEOUT_SECONDS))).fetchone()
            if row:
                await audit.arecord(db, call, "handoff.fallback", reason="timeout" if row[0] else "nurse_unavailable")


async def refresh(livekit):
    async with await psycopg.AsyncConnection.connect() as db:
        rows = await (await db.execute("""SELECT call_id,assigned_nurse,accepted_by,
            fallback_at IS NOT NULL FROM handoffs WHERE triage_at IS NOT NULL
            AND resolved_at IS NULL AND joined_at IS NULL AND ended_at IS NULL
            AND (fallback_at IS NULL OR accepted_at IS NOT NULL)""")).fetchall()
        routine = await (await db.execute("""SELECT call_id,accepted_by FROM handoffs
            WHERE triage_at IS NULL AND accepted_at IS NOT NULL AND joined_at IS NULL
            AND ended_at IS NULL AND resolved_at IS NULL""")).fetchall()
    await asyncio.gather(*(inspect_assignment(livekit, *row) for row in rows),
                         *(inspect_routine(livekit, *row) for row in routine))


async def monitor():
    async with api.LiveKitAPI(url="http://livekit:7880", timeout=aiohttp.ClientTimeout(total=3)) as livekit:
        while True:
            try:
                await refresh(livekit)
            except (psycopg.Error, aiohttp.ClientError, TimeoutError):
                logging.exception("Unable to refresh triage assignments")
            await asyncio.sleep(1)
