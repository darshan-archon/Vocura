"""Wait for audio onset rather than completed captions before speaking again."""
import asyncio, json, time, os
from direct_calls import Caller, audio, emit, load_voice, model_directory, httpx

async def main():
    assert __debug__ and os.getenv("LIVEKIT_API_KEY")=="recovery" and os.getenv("TEST_STAFF_LOGIN")=="trial1"
    assert os.getenv("VOCURA_FREE_STT_SECONDS")=="0" and not any(os.getenv(k) for k in
        ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))
    import base64,hashlib
    from pathlib import Path
    fixture=json.loads(Path("/tmp/field-pcm.json").read_text())
    samples=[base64.b64decode(fixture[x]) for x in ("I need an appointment.","What should I bring?","Where can I park?")]
    print(json.dumps(dict(pcm=[hashlib.sha256(p).hexdigest() for p in samples])),flush=True)
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=15) as client:
        caller=Caller(client,"en-IN")
        try:
            await caller.connect()
            print(json.dumps(dict(room_hash=hashlib.sha256(caller.call.encode()).hexdigest()[:16])),flush=True)
            await caller.hear("help you today", timeout=75)
            await asyncio.sleep(1.3)
            await emit(caller,samples[0],"mobile",timeout=24)
            await asyncio.sleep(1.3)
            caller.reply_start=None
            task=asyncio.create_task(emit(caller,samples[1],r"\S",timeout=25))
            async with asyncio.timeout(30):
                while caller.reply_start is None:
                    await asyncio.sleep(.012)
            await asyncio.sleep(.18)
            first=caller.reply_start
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            now=asyncio.get_running_loop().time()
            print(json.dumps(dict(first=time.time()+first-now,first_ms=round(1000*(first-caller.input_end)),restart=time.time(),delay=round((now-first)*1000))),flush=True)
            try:
                words=await emit(caller,samples[2],"parking",timeout=22)
                print(json.dumps(dict(heard=words)),flush=True)
            except AssertionError:
                print(json.dumps(dict(error="No parking caption before deadline")),flush=True)
            await asyncio.sleep(3)
        finally:
            await caller.close()

asyncio.run(main())
