"""Takeover timing on an isolated LiveKit server without a dispatched speech worker.

Use synthetic rooms only. The staff grant and media are real. To overlap a user
turn with takeover, only the worker's HTTP reply is held and simulated.
"""
import asyncio
import json
import math
import os
from array import array
from contextlib import AsyncExitStack, suppress
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from livekit import api, rtc
from livekit.agents import AgentSession, StopResponse, room_io

from worker import Receptionist


async def check():
    async with AsyncExitStack() as stack:
        client = await stack.enter_async_context(httpx.AsyncClient(base_url=os.getenv("TEST_API_URL", "http://api:8000")))
        response = await client.post("/api/calls", json={})
        response.raise_for_status()
        admission = response.json()
        call = admission["call"]
        stack.push_async_callback(client.post, f"/api/calls/{call}/end", json={"secret": admission["close_secret"]})
        patient, agent, staff = rtc.Room(), rtc.Room(), rtc.Room()
        audible = []
        received = asyncio.Event()

        async def monitor(track):
            audio = rtc.AudioStream(track, sample_rate=16000, num_channels=1)
            try:
                async for packet in audio:
                    if max(packet.frame.data, default=0) > 200:
                        audible.append(perf_counter())
                        if len(audible) >= 30:
                            received.set()
            finally:
                await audio.aclose()

        async def finish(task):
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        @patient.on("track_subscribed")
        def subscribed(track, pub, person):
            if person.identity == "probe-agent" and track.kind == rtc.TrackKind.KIND_AUDIO:
                stack.push_async_callback(finish, asyncio.create_task(monitor(track)))

        async def connect(room, token):
            await room.connect(os.environ["LIVEKIT_URL"], token)
            stack.push_async_callback(room.disconnect)

        await connect(patient, admission["token"])
        await connect(agent, api.AccessToken().with_identity("probe-agent").with_grants(
            api.VideoGrants(room_join=True, room=call)).to_jwt())
        session = AgentSession()
        receptionist = Receptionist(agent, "en-IN", SimpleNamespace(update_options=lambda **kw: None))
        await session.start(agent=receptionist, room=agent, record=False,
                            room_options=room_io.RoomOptions(participant_identity="demo-" + call))
        stack.push_async_callback(session.aclose)
        for event in ("track_published", "track_unmuted", "track_subscribed"):
            agent.on(event, receptionist.sync_media)

        async def tone():
            pcm = array("h", (int(5000 * math.sin(2 * math.pi * 500 * i / 16000)) for i in range(320)))
            for _ in range(1500):
                yield rtc.AudioFrame(pcm.tobytes(), 16000, 1, 320)

        handle = session.say("Synthetic continuous tone", audio=tone(), allow_interruptions=True)
        await asyncio.wait_for(received.wait(), 12)
        auth = (os.environ["TEST_SUPERVISOR_LOGIN"], os.environ["TEST_SUPERVISOR_PASSWORD"])
        grant = await client.post(f"/api/staff/calls/{call}/supervision", json={"mode":"takeover"}, auth=auth)
        grant.raise_for_status()
        mic = rtc.AudioSource(16000, 1)
        stack.push_async_callback(mic.aclose)
        await connect(staff, grant.json()["token"])
        release = asyncio.Event()
        timings = {}

        async def held_reply(*args, **kwargs):
            timings["client_ready_ms"] = elapsed()
            await release.wait()
            return httpx.Response(200, json={"reply":"Must stay silent"}, request=httpx.Request("POST", "http://api/"))

        async def pending_turn():
            with suppress(StopResponse):
                await receptionist.on_user_turn_completed(None, SimpleNamespace(text_content="What should I bring?"))

        async with asyncio.timeout(5):
            while perf_counter() - audible[-1] > .025:
                await asyncio.sleep(.01)
        start = perf_counter()

        def elapsed():
            return round((perf_counter() - start) * 1000)

        with patch.object(httpx.AsyncClient, "post", held_reply):
            turn = asyncio.create_task(pending_turn())
            stack.push_async_callback(finish, turn)
            await staff.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track("staff", mic),
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            async with asyncio.timeout(5):
                while not handle.interrupted:
                    await asyncio.sleep(.005)
            timings["interrupted_ms"] = elapsed()
            release.set()
            await turn
        await asyncio.sleep(1)
        timings["last_audio_ms"] = round((audible[-1] - start) * 1000)
        timings["quiet_ms"] = round((perf_counter() - audible[-1]) * 1000)
        print(json.dumps(timings), flush=True)
        assert "client_ready_ms" in timings and receptionist.human_in_control()
        assert timings["quiet_ms"] >= 500, "Caller still received audio during takeover"


if __name__ == "__main__":
    asyncio.run(check())
