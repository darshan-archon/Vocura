"""Exercise short and long pauses inside synthetic private digit turns."""
import asyncio
import os
import json
import time
import httpx
from direct_calls import Caller, audio, emit, load_voice, model_directory

async def main():
    assert __debug__ and os.environ["LIVEKIT_API_KEY"]=="recovery" and os.environ["VOCURA_FREE_STT_SECONDS"]=='0'
    assert not any(os.getenv(k) for k in ('SARVAM_API_KEY','VOCURA_FREE_STT_KEY','VOCURA_FREE_STT_KEY_2'))
    synth=load_voice(model_directory()/"en_US-lessac-medium.onnx")
    start=audio(synth,"I need an appointment.")
    first=audio(synth,"Nine eight seven six five.")
    second=audio(synth,"Four three two one zero.")
    urgent=audio(synth,"I can't breathe.")
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=15) as client:
        for pause in (350,1050):
            caller=Caller(client,"en-IN")
            try:
                await caller.connect()
                await caller.hear("help you today",timeout=80)
                await asyncio.sleep(1)
                await emit(caller,start,"mobile",timeout=30)
                await asyncio.sleep(1)
                try:
                    words=await emit(caller,first+bytes(32*pause)+second,r"\S",timeout=25)
                    digits=''.join(c for c in words if c.isdigit())
                    print(json.dumps(dict(gap=pause,correct=digits=="9876543210",
                                      readback='is that right' in words.lower(),
                                      first=round((caller.reply_start-caller.input_end)*1000))),flush=True)
                except AssertionError:
                    print(json.dumps(dict(gap=pause,timeout=True)),flush=True)
                await asyncio.sleep(1)
                try:
                    heard=await emit(caller,urgent,'112|urgent',timeout=26)
                    print(json.dumps(dict(gap=pause,urgent=True,first=round((caller.reply_start-caller.input_end)*1000))),flush=True)
                except AssertionError:
                    print(json.dumps(dict(gap=pause,urgent=False)),flush=True)
            finally:
                await caller.close()

asyncio.run(main())
