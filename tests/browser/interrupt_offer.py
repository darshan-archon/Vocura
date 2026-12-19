"""Interrupt a spoken offer with a new urgent request, using isolated LiveKit only."""
import asyncio
import os
import httpx
from livekit import rtc

from check_local_room import Caller, emit, pcm16


async def run():
    if (os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("STT_PROVIDER") != "hybrid" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Use the disposable offline recovery stack")
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=10) as client:
        caller = Caller(client, "en-IN")
        try:
            await caller.connect()
            await caller.hear("help you today",timeout=75)
            await asyncio.sleep(.8)
            caller.audio.clear()
            request = bytes(6400)+pcm16("/browser/ask.wav")+bytes(64000)
            for pos in range(0,len(request),640):
                frame = request[pos:pos+640].ljust(640,b"\0")
                await caller.source.capture_frame(rtc.AudioFrame(frame,16000,1,320))
            await caller.source.wait_for_playout()
            async def status():
                result = await client.post(f"/api/calls/{caller.call}/transfer",json={"secret":caller.close_secret})
                result.raise_for_status()
                return result.json()
            async with asyncio.timeout(30):
                while not ((await status()).get("progress") or {}).get("offer"):
                    await asyncio.sleep(.15)
                count = sum(caller.audio.values())
                while sum(caller.audio.values()) < count+35:
                    await asyncio.sleep(.05)
            await emit(caller,pcm16("/browser/urgent.wav"),"112",timeout=45)
            state = await status()
            if not state.get("urgentRecorded") or (state.get("progress") or {}).get("offer"):
                raise AssertionError("Spoken warning did not replace the offer")
            print("PASS interrupted a live offer with urgent speech")
        finally:
            await caller.close()


if __name__ == "__main__":
    asyncio.run(run())
