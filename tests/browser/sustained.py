"""Run inside a disposable offline voice container with three ordinary lines."""
import argparse
import asyncio
import contextlib
import json
import os
from pathlib import Path
import time

import httpx

from check_local_room import Caller, emit, pcm16


async def urgent_ids(client, ids):
    response = await client.get("/api/staff/handoffs")
    response.raise_for_status()
    return [row["call"] for row in response.json() if row["call"] in ids and row["urgency"] == "Urgent"]


async def reserve(client, wave):
    await asyncio.sleep(4)
    response = await client.post("/api/calls", params={"language":"en-IN"})
    response.raise_for_status()
    data = response.json()
    path = "/api/calls/" + data["call"] + "/"
    body = {"secret":data["close_secret"]}
    try:
        if not data.get("queued"):
            raise AssertionError("Fourth caller did not enter the waiting line")
        start = time.monotonic()
        result = await client.post(path+"urgent", json=body)
        elapsed = time.monotonic() - start
        result.raise_for_status()
        if not result.json().get("admitted") or await urgent_ids(client, {data["call"]}) != [data["call"]]:
            raise AssertionError("Expected one priority handoff")
        print("reserve",wave,round(elapsed,3))
    finally:
        (await client.post(path+"end", json=body)).raise_for_status()


async def observe(caller):
    while True:
        await asyncio.sleep(.2)
        if caller.input_end is None or time.monotonic() < caller.input_end:
            continue
        response = await caller.client.post(f"/api/calls/{caller.call}/transfer",
                                            json={"secret":caller.close_secret})
        response.raise_for_status()
        if response.json().get("urgentRecorded"):
            return round(time.monotonic() - caller.input_end,3)


async def speak(caller, wave, slot, warning):
    caller.input_end = None
    monitor = asyncio.create_task(observe(caller)) if warning else None
    try:
        audio = pcm16("/browser/urgent.wav" if warning else "/browser/ask.wav")
        await emit(caller,audio,"112" if warning else "confirm to book",timeout=45)
        visible = await asyncio.wait_for(monitor,5) if monitor else None
        print(json.dumps(dict(wave=wave,slot=slot,warning=warning,visible_handoff_s=visible,
                              reply_audio_s=round(caller.reply_start-caller.input_end,3))))
    finally:
        if monitor:
            monitor.cancel()
            await asyncio.gather(monitor,return_exceptions=True)


async def join(caller):
    caller.input_end = time.monotonic()
    await caller.connect()
    await caller.hear("help you today",timeout=75)


async def run(waves):
    if (os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("STT_PROVIDER") != "hybrid" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Use the disposable offline recovery stack without provider keys")
    start = time.monotonic()
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=10) as client:
        for wave in range(waves):
            callers = [Caller(client,"en-IN") for _ in range(3)]
            async with contextlib.AsyncExitStack() as stack:
                async with asyncio.TaskGroup() as group:
                    for caller in callers:
                        stack.push_async_callback(caller.close)
                        group.create_task(join(caller))
                await asyncio.sleep(.8)
                expected = set()
                async with asyncio.TaskGroup() as group:
                    group.create_task(reserve(client,wave))
                    for slot, caller in enumerate(callers):
                        warning = (slot + wave) % 3 != 1
                        if warning:
                            expected.add(caller.call)
                        group.create_task(speak(caller,wave,slot,warning))
                ids = {c.call for c in callers}
                if len(ids) != 3 or sorted(await urgent_ids(client,ids)) != sorted(expected):
                    raise AssertionError("Unexpected urgent handoffs or duplicate rooms")
                peak = Path("/sys/fs/cgroup/memory.peak")
                if peak.exists():
                    print("peak MiB",int(peak.read_text())//2**20)
            await asyncio.sleep(2)
    print("PASS",waves,"waves in",round(time.monotonic()-start,1),"seconds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolated",required=True,action="store_true")
    parser.add_argument("--waves",type=int,choices=range(1,8),default=7)
    asyncio.run(run(parser.parse_args().waves))
