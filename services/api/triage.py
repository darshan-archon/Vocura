"""Urgent handoffs, open to every staff desk at once, and confirmed by the responder's live microphone.

The columns keep their first names: `fallback_at` marks a handoff open to every desk (once it meant the nurse had not
answered); `assigned_nurse` is no longer set. There is one desk role, so whoever accepts first takes the call."""
import asyncio
import os
import logging
from uuid import uuid4

import aiohttp
import psycopg
from livekit import api

from livekit.api.twirp_client import TwirpErrorCode

import audit
import leader


TIMEOUT_SECONDS = max(5, int(os.getenv("STAFF_JOIN_SECONDS", "90")))
RECONNECT_SECONDS = max(2, int(os.getenv("STAFF_GRACE_SECONDS", "15")))


RELEASE = """fallback_at=clock_timestamp(), joined_at=NULL, lost_at=NULL, accepted_at=NULL,
             accepted_by=NULL, media_identity=NULL, claim_session=NULL, confirmed_at=NULL, attempt=gen_random_uuid()"""


UNCLEAR = "Possible urgent warning in unclear speech. Verify with caller"


def assign(db, call, *, uncertain=False):
    """Mark the handoff urgent exactly once, including on a routine-to-urgent upgrade, and alert every desk."""
    # A joined responder must not be ejected by an urgent upgrade. An
    # unjoined or lost claim still goes back to all desks with a fresh attempt.
    current = db.execute("""SELECT joined_at IS NOT NULL AND lost_at IS NULL
        FROM handoffs WHERE call_id=%s AND triage_at IS NULL AND resolved_at IS NULL
        AND ended_at IS NULL FOR UPDATE""", (call,)).fetchone()
    if not current:
        return
    change = "fallback_at=clock_timestamp()" if current[0] else RELEASE
    row = db.execute("""UPDATE handoffs SET reason=%s, triage_at=clock_timestamp(),
        assigned_nurse=NULL, """ + change + " WHERE call_id=%s RETURNING call_id",
        (UNCLEAR if uncertain else "Urgency or distress", call)).fetchone()
    if row:
        audit.record(db, call, "handoff.alerted", desks=True)
        return True
    return False


def participant_id(call, fallback=True):
    """The responder's identity in the call's media room for an urgent handoff."""
    return "staff-desk-" + str(call)


def claim_media(db,call,default_identity):
    identity = db.execute("SELECT media_identity FROM handoffs WHERE call_id=%s FOR UPDATE",(call,)).fetchone()[0]
    if not identity:
        # Previously issued tokens may still work until expiry. Give a new owner or episode
        # its own identity so a late reconnect cannot count as the new responder.
        used = db.execute("SELECT 1 FROM takeover_grants WHERE identity=%s",(default_identity,)).fetchone()
        identity = f"staff-{uuid4()}-{call}" if used else default_identity
        db.execute("UPDATE handoffs SET media_identity=%s WHERE call_id=%s",(identity,call))
    db.execute("""INSERT INTO takeover_grants(identity,call_id) VALUES (%s,%s)
        ON CONFLICT(identity) DO UPDATE SET issued_at=now()""",(identity,call))
    return identity


def status(accepted, joined, fallback, resolved):
    if resolved:
        return "Resolved"
    return "Staff joined" if joined else "Staff accepted" if accepted else "Waiting for staff"


def may_accept(user, owner):
    """Any desk may take a handoff nobody has taken yet, and the one who took it may join again."""
    return owner in (None, user["username"])


# Once LiveKit has positively removed a responder, waiting the entire
# muted-microphone grace adds silence. Keep the longer window on network errors.
ABSENT_SECONDS = min(RECONNECT_SECONDS, max(2, int(os.getenv("STAFF_ABSENT_SECONDS","5"))))


ABSENT = object()


async def microphone_connected(livekit, call, identity):
    """True for a live mic, False for a silent participant, ABSENT for a departed one, None on failure."""
    try:
        person = await livekit.room.get_participant(api.RoomParticipantIdentity(room=str(call), identity=identity))
        return person.state == api.ParticipantInfo.ACTIVE and any(
            track.type == api.TrackType.AUDIO and track.source == api.TrackSource.MICROPHONE
            and not track.muted for track in person.tracks)
    except api.TwirpError as exc:
        if exc.code == TwirpErrorCode.NOT_FOUND:
            return ABSENT
        return None
    except (aiohttp.ClientError, TimeoutError):
        return None


async def inspect_connection(livekit, call, owner, urgent, fallback):
    # Snapshot the claim before the network probe. Discard the observation if a competing
    # monitor, resolution or new acceptance changed the row in the meantime.
    async with await psycopg.AsyncConnection.connect(autocommit=True) as db:
        row = await (await db.execute("""SELECT xmin::text, joined_at IS NOT NULL, lost_at IS NOT NULL,
            lost_at <= now() - %s * interval '1 second',
            coalesce(joined_at,accepted_at,triage_at,requested_at)
                <= now() - %s * interval '1 second',
            (accepted_by IS NOT NULL AND NOT EXISTS (SELECT 1 FROM staff_accounts WHERE username=accepted_by AND active)),
            media_identity,confirmed_at IS NOT NULL,
            lost_at <= now() - %s * interval '1 second'
            FROM handoffs WHERE call_id=%s AND ended_at IS NULL AND resolved_at IS NULL
            AND accepted_by IS NOT DISTINCT FROM %s AND (triage_at IS NOT NULL)=%s
            AND (fallback_at IS NOT NULL)=%s""",
            (RECONNECT_SECONDS,TIMEOUT_SECONDS,ABSENT_SECONDS,call,owner,urgent,fallback))).fetchone()
        if not row:
            return False
        version, joined, lost, grace_elapsed, overdue, disabled, identity, confirmed, absent_elapsed = row
        identity = identity or (participant_id(call,fallback) if urgent else "staff-"+str(call))
        connected = owner and await microphone_connected(livekit,call,identity)
        if connected is ABSENT:
            connected = False
            if urgent and absent_elapsed:
                grace_elapsed = True
        if connected and not disabled and (not joined or lost) and not grace_elapsed and (lost or confirmed or not overdue):
            update,kind,data = "joined_at=clock_timestamp(),lost_at=NULL","joined",{"identity":identity}
        elif not connected and joined and not lost:
            update,kind,data = "lost_at=clock_timestamp(),confirmed_at=NULL","connection_lost",{"reason":"presence_unavailable" if connected is None else "microphone_unavailable"}
        elif (not fallback or owner) and ((lost and grace_elapsed) or (not confirmed and overdue and not lost)
                                          or disabled):
            reason = "connection_lost" if lost else "responder_unavailable" if disabled else "timeout"
            update = RELEASE
            kind,data = "fallback",{"reason":reason}
        else:
            return bool(connected)
        async with db.transaction():
            changed = await db.execute("UPDATE handoffs SET "+update+" WHERE call_id=%s AND xmin::text=%s",(call,version))
            if changed.rowcount:
                await audit.arecord(db,call,"handoff."+kind,**data)
        return bool(connected)


async def inspect_routine(livekit, call, owner):
    async with await psycopg.AsyncConnection.connect() as db:
        row = await (await db.execute("SELECT fallback_at IS NOT NULL FROM handoffs WHERE call_id=%s",(call,))).fetchone()
    return row and await inspect_connection(livekit,call,owner,False,row[0])


async def inspect_assignment(livekit, call, assigned, accepted, fallback):
    return await inspect_connection(livekit,call,accepted,True,fallback)


async def inspect_observer(livekit, row):
    identity, call, mode, username, connected, expired, closed, ended = row
    online = False
    if closed:
        if not await remove_from_room(livekit,call,identity):
            return
    else:
        try:
            person = await livekit.room.get_participant(api.RoomParticipantIdentity(room=str(call),identity=identity))
            online = person.state == api.ParticipantInfo.ACTIVE
        except api.TwirpError as exc:
            if exc.code != TwirpErrorCode.NOT_FOUND:
                return
        except (aiohttp.ClientError,TimeoutError):
            return
    if online and (not connected or ended):
        assignment, kind = "connected_at=now(),ended_at=NULL", "connected"
    elif not online and not ended and (connected or expired or closed):
        assignment, kind = "ended_at=now()", "left" if connected else "failed"
    else:
        return
    async with await psycopg.AsyncConnection.connect() as db:
        changed = await db.execute("UPDATE supervision_sessions SET "+assignment+" WHERE identity=%s "
                                   "AND (ended_at IS NOT NULL)=%s AND (connected_at IS NOT NULL)=%s",(identity,ended,connected))
        if changed.rowcount:
            await audit.arecord(db,call,"supervision."+kind,mode=mode,by=username)


async def remove_from_room(livekit,call,identity):
    try:
        await livekit.room.remove_participant(api.RoomParticipantIdentity(room=str(call),identity=identity))
    except api.TwirpError as exc:
        if exc.code != TwirpErrorCode.NOT_FOUND:
            return False
    except (aiohttp.ClientError,TimeoutError):
        return False
    return True


async def disconnect_retired(livekit,call,identity):
    # Retry until the original grant expires and removal succeeds.
    if not await remove_from_room(livekit,call,identity):
        return
    async with await psycopg.AsyncConnection.connect() as db:
        await db.execute("UPDATE takeover_grants SET checked_at=now() WHERE identity=%s",(identity,))


async def absent_browsers(livekit):
    async with await psycopg.AsyncConnection.connect() as db:
        candidates = await (await db.execute("""SELECT id FROM calls c WHERE closed_at IS NULL
            AND browser_seen<=now()-interval '60 seconds' AND NOT EXISTS (
                SELECT 1 FROM call_queue q WHERE q.call_id=c.id AND q.state='waiting')
            ORDER BY browser_seen LIMIT 50""")).fetchall()

    async def absent(call):
        try:
            await livekit.room.get_participant(api.RoomParticipantIdentity(room=str(call), identity="demo-"+str(call)))
        except api.TwirpError as exc:
            return exc.code == TwirpErrorCode.NOT_FOUND
        except (aiohttp.ClientError, TimeoutError):
            return False
        return False

    missing = await asyncio.gather(*(absent(call) for call, in candidates))
    return [row[0] for row, gone in zip(candidates,missing) if gone]


async def refresh(livekit):
    async with await psycopg.AsyncConnection.connect() as db:
        rows = await (await db.execute("""SELECT h.call_id,h.accepted_by,h.triage_at IS NOT NULL,h.fallback_at IS NOT NULL
            FROM handoffs h JOIN calls c ON c.id=h.call_id WHERE c.closed_at IS NULL AND h.ended_at IS NULL
            AND h.resolved_at IS NULL AND (h.fallback_at IS NULL OR h.accepted_by IS NOT NULL)""")).fetchall()
        retired = await (await db.execute("""SELECT g.call_id,g.identity FROM takeover_grants g
            JOIN calls c ON c.id=g.call_id LEFT JOIN handoffs h ON h.call_id=g.call_id
            WHERE (c.closed_at IS NOT NULL OR h.media_identity IS DISTINCT FROM g.identity)
            AND (g.checked_at IS NULL OR (g.checked_at<g.issued_at+interval '60 seconds'
                 AND g.checked_at<now()-interval '1 second'))""")).fetchall()
        observers = await (await db.execute("""SELECT s.identity,s.call_id,s.mode,s.username,s.connected_at IS NOT NULL,
            s.issued_at<now()-interval '60 seconds',c.closed_at IS NOT NULL OR NOT EXISTS(
                SELECT 1 FROM staff_accounts a WHERE a.username=s.username AND a.active),s.ended_at IS NOT NULL
            FROM supervision_sessions s JOIN calls c ON c.id=s.call_id
            WHERE s.ended_at IS NULL OR s.issued_at>now()-interval '60 seconds' OR (s.connected_at IS NOT NULL AND c.closed_at IS NULL
                AND s.issued_at>now()-interval '16 minutes')""")).fetchall()
    await asyncio.gather(*(inspect_connection(livekit,*row) for row in rows),
                         *(disconnect_retired(livekit,*row) for row in retired),
                         *(inspect_observer(livekit,row) for row in observers))


async def monitor():
    async with api.LiveKitAPI(url=os.getenv("LIVEKIT_API_URL","http://livekit:7880"), timeout=aiohttp.ClientTimeout(total=3)) as livekit:
        while True:
            try:
                await refresh(livekit)
                leader.passed(monitor)
            except (psycopg.Error, aiohttp.ClientError, TimeoutError):
                logging.exception("Unable to refresh triage assignments")
            await asyncio.sleep(1)


monitor.every = 1
