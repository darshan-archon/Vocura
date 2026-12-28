"""Combine connected LiveKit callers with their current reception workflows."""
import asyncio
import os
from uuid import UUID

import psycopg
from aiohttp import ClientError, ClientTimeout
from fastapi import HTTPException
from livekit import api
from livekit.api.twirp_client import TwirpErrorCode


async def connected_call_ids():
    limit = asyncio.Semaphore(12)
    async with api.LiveKitAPI(url=os.getenv("LIVEKIT_API_URL","http://livekit:7880"), timeout=ClientTimeout(total=3)) as livekit:
        async def connected(room):
            try:
                call = UUID(room.name)
            except ValueError:
                return None
            async with limit:
                try:
                    patient = await livekit.room.get_participant(
                        api.RoomParticipantIdentity(room=room.name, identity="demo-" + room.name))
                except api.TwirpError as exc:
                    # A room may close between listing it and checking its caller.
                    if exc.code == TwirpErrorCode.NOT_FOUND:
                        return None
                    raise
            return call if patient.state == api.ParticipantInfo.ACTIVE else None

        try:
            rooms = await livekit.room.list_rooms(api.ListRoomsRequest())
            calls = await asyncio.gather(*(connected(room) for room in rooms.rooms))
        except (api.TwirpError, ClientError, TimeoutError) as exc:
            raise HTTPException(503, "Live call presence unavailable") from exc
    return [call for call in calls if call is not None]


async def active_calls():
    calls = await connected_call_ids()
    if not calls:
        return []
    async with await psycopg.AsyncConnection.connect() as db:
        cursor = await db.execute("""
            SELECT c.id, c.language, CASE
                WHEN c.paused THEN 'Staff handoff'
                WHEN r.call_id IS NOT NULL AND a.id IS NULL THEN 'Caller verification'
                WHEN r.pending_cancel IS NOT NULL THEN 'Cancellation confirmation'
                WHEN r.new_slot IS NOT NULL THEN 'Reschedule confirmation'
                WHEN r.purpose = 'visitdesk' THEN 'Visit desk'
                WHEN r.purpose IN ('billing','report') THEN 'Billing and report status'
                WHEN r.purpose IN ('arrival','queue','followup') THEN CASE
                    WHEN v.status = 'Completed' OR r.purpose = 'followup' THEN 'Post-visit follow-up'
                    WHEN v.status IS NOT NULL OR r.purpose = 'queue' THEN 'Queue and visit status'
                    ELSE 'Visit check-in' END
                WHEN r.purpose = 'inbox' THEN 'Appointment messages'
                WHEN r.purpose = 'appointment' THEN 'Appointment review'
                WHEN c.offered IS NOT NULL AND c.offer_expires_at > now() THEN 'Booking confirmation'
                WHEN b.cancelled_at IS NOT NULL THEN 'Booking cancelled'
                WHEN b.ref IS NOT NULL THEN 'Booking confirmed'
                WHEN i.stage = 'name' THEN 'Registration: name'
                WHEN i.stage = 'visit' THEN 'Registration: visit type'
                WHEN i.stage = 'support' THEN 'Registration: arrival assistance'
                WHEN i.stage = 'review' THEN 'Registration: review'
                WHEN i.stage = 'complete' THEN 'Registration complete'
                WHEN r.purpose = 'intake' THEN 'Registration recovery'
                ELSE 'Reception' END AS stage, EXISTS (SELECT 1 FROM handoffs h WHERE h.call_id=c.id AND h.resolved_at IS NOT NULL)
            FROM calls c
            LEFT JOIN return_sessions r ON r.call_id = c.id
            LEFT JOIN caller_access a ON a.id = r.access_id AND a.used_by = c.id
                AND NOT a.revoked AND a.expires_at > now()
            LEFT JOIN intake i ON (i.call_id = c.id AND i.handling_call IS NULL)
                OR (i.handling_call = c.id AND a.scope = 'intake')
            LEFT JOIN LATERAL (SELECT * FROM bookings x WHERE x.call_id=COALESCE(i.call_id, c.id) ORDER BY (x.cancelled_at IS NULL) DESC, x.made_at DESC NULLS LAST LIMIT 1) b ON true
            LEFT JOIN demo_patients p ON p.patient_no = a.patient_no
            LEFT JOIN LATERAL (SELECT * FROM bookings x WHERE x.call_id=p.origin_call ORDER BY (x.cancelled_at IS NULL) DESC, x.made_at DESC NULLS LAST LIMIT 1) patient_booking ON true
            LEFT JOIN visits v ON v.ref = patient_booking.ref
            WHERE c.id = ANY(%s) AND c.closed_at IS NULL ORDER BY c.id
        """, (calls,))
        return [{"call": str(call), "language": language, "stage": stage, **({"resolved":True} if resolved else {})}
                for call, language, stage, resolved in await cursor.fetchall()]
