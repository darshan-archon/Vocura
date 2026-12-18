"""Replay in isolated Compose only. Requires /paired.jsonl from the synthetic study."""
import argparse
import asyncio
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import time

import httpx
from check_local_room import Caller, emit, pcm16
from sustained import reserve, urgent_ids

SAMPLES = {
    22: "667c8533ebed7e9cda8a59cc49db9b66b327a30e50d7ed3b8a88c8359b9f63c1",
    23: "c13d861e8ac2862ee04a83102a8d0f180f816b74644850c224c81a0dadddc196",
    40: "a1de9944b788a0317b8a92a2d56c70ed37ed0f5eb828b50965955363267f7b25",
}


async def interrupt(caller, data, expected):
    await caller.connect()
    # Start during actual received audio, not on a simulated VAD event.
    async with asyncio.timeout(60):
        while sum(caller.audio.values()) < 55:
            await asyncio.sleep(.025)
    start = time.monotonic()
    async def watch():
        # Look for a sustained break in remote audio during the caller's speech.
        last = start
        count = sum(caller.audio.values())
        while time.monotonic()-start < 2:
            await asyncio.sleep(.025)
            now = time.monotonic()
            if sum(caller.audio.values()) != count:
                count = sum(caller.audio.values())
                last = now
            elif now-last > .35:
                return round(last-start,3)
        return None
    muted, _ = await asyncio.gather(watch(),emit(caller,data,expected,timeout=45))
    return muted


async def run(waves):
    if (os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("VOCURA_OVERLAP_REVIEW") != "1" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Only run on the offline recovery stack with separation enabled")
    rows = Path("/paired.jsonl").read_text().splitlines()
    samples = {i:base64.b64decode(json.loads(rows[i])["audio"],validate=True) for i in SAMPLES}
    if any(hashlib.sha256(samples[i]).hexdigest()!=digest for i,digest in SAMPLES.items()):
        raise SystemExit("Unexpected test data")
    failures = []
    start = time.monotonic()
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=12) as client:
        for wave in range(waves):
            index = (40,22,23,40,22,40,23)[wave]
            async with contextlib.AsyncExitStack() as stack:
                callers = [Caller(client,lang) for lang in ("en-IN","hi-IN","en-IN")]
                for caller in callers:
                    stack.push_async_callback(caller.close)
                results = await asyncio.gather(
                    interrupt(callers[0],pcm16("/browser/urgent.wav"),"112"),
                    interrupt(callers[1],samples[index],".+"),
                    interrupt(callers[2],pcm16("/browser/ask.wav"),"confirm to book"),
                    reserve(client,wave), return_exceptions=True)
                # Allow time for the asynchronous secondary result, then inspect actual staff state.
                await asyncio.sleep(8)
                ids = [c.call for c in callers]
                urgent = await urgent_ids(client,set(ids))
                packets = (await client.get("/api/staff/handoffs")).json()
                labels = [next((r["urgency"] for r in packets if r["call"]==key),None) for key in ids]
                timings = [type(t).__name__ if isinstance(t,Exception) else t for t in results]
                print(json.dumps(dict(wave=wave,index=index,labels=labels,gaps=timings)),flush=True)
                expected = ["Urgent","Urgent" if index==40 else "Needs review",None]
                if (labels != expected or len(urgent)!=expected.count("Urgent")
                        or any(isinstance(t,Exception) for t in results) or None in timings[:3]):
                    failures.append(wave)
            await asyncio.sleep(2)
    print("elapsed",round(time.monotonic()-start,1),"failed waves",failures)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--waves",type=int,choices=range(1,8),default=5)
    asyncio.run(run(parser.parse_args().waves))
