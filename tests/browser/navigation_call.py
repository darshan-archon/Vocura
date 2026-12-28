"""Synthetic dictation in a disposable offline worker_trial.py lab only."""
import asyncio
import gc
import sys
import os
from uuid import uuid4
import httpx
from direct_calls import Caller, audio, emit, load_voice, model_directory


async def run():
    assert os.getenv("TEST_STAFF_LOGIN") == "trial1" and os.getenv("LIVEKIT_API_KEY") == "recovery"
    assert os.getenv("STT_PROVIDER") == "local"
    voice = load_voice(model_directory() / "en_US-lessac-medium.onnx")
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=40) as client:
        caller = Caller(client, "en-IN")
        previous = None
        async def text(label, value, expected):
            nonlocal previous
            key = str(uuid4())
            result = await client.post(f"/api/calls/{caller.call}/text", json={
                "secret":caller.close_secret,"text":value,"turn_id":key,"displayed_turn":previous})
            result.raise_for_status()
            assert expected in result.json()["reply"].lower(), label
            previous = key
            print("matched", label, flush=True)
        try:
            barge = sys.argv[2:] == ["interrupt"]
            request = audio(voice,"I need to reschedule my appointment.") if barge else None
            await caller.connect()
            if barge:
                # Start during the first spoken sentence, not after the transcript.
                async with asyncio.timeout(95):
                    while sum(caller.audio.values()) < 28:
                        await asyncio.sleep(.01)
                await emit(caller,request,"mobile",timeout=45)
                print("matched spoken interruption",flush=True)
            else:
                await caller.hear("help",timeout=100)
                await text("reschedule","reschedule my appointment","mobile")
            await text("number",sys.argv[1],"right")
            await text("confirm","yes that's correct","birth")
            await text("identity","2 april 1985","six digit")
            await asyncio.sleep(1)
            await emit(caller,audio(voice,"No, go back."),"mobile number",timeout=50)
            print("first audio back", round(caller.reply_start-caller.input_end,2),flush=True)
            previous = None
            await text("reopened", "9876543269","right")
            await text("no redirect","yes that's correct","registered")
        finally:
            await caller.close()
    del caller
    gc.collect()
    await asyncio.sleep(.5)
    print("PASS recorded navigation",flush=True)


if __name__ == "__main__":
    asyncio.run(run())
