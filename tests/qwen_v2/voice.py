"""Quiet Piper calls through the real isolated worker. No external credentials."""
import asyncio, time, json, os
import httpx
from direct_calls import Caller, load_voice, audio, emit, model_directory

async def main():
    assert __debug__ and os.getenv("LIVEKIT_API_KEY")=="recovery" and os.getenv("TEST_STAFF_LOGIN")=="trial1"
    assert os.getenv("VOCURA_FREE_STT_SECONDS")=="0" and not any(os.getenv(k) for k in
        ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))
    voice=load_voice(model_directory()/"en_US-lessac-medium.onnx")
    phrases=["I need an appointment.","I'm not sure where to start.","What should I bring?","Where can I park?"]
    samples=[audio(voice,phrase) for phrase in phrases]
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=15) as client:
        for trial in range(2):
            caller=Caller(client,"en-IN")
            try:
                await caller.connect()
                await caller.hear("help you today",timeout=65)
                for i in range(4 if trial==1 else 2):
                    if i!=3:await asyncio.sleep(1.3)
                    t=time.time()
                    try:
                        heard=await emit(caller,samples[i],("parking" if i==3 else r"\S"),timeout=24)
                    except (AssertionError,TimeoutError) as exc:
                        heard=type(exc).__name__
                    end=time.time()-asyncio.get_running_loop().time()+caller.input_end
                    print(json.dumps(dict(trial=trial,i=i,start=t,text=phrases[i],end=end,heard=heard,
                        first=round(1000*(caller.reply_start-caller.input_end)) if caller.reply_start else None)),flush=True)
                    if i==1 and trial==1:await asyncio.sleep(4)
                await asyncio.sleep(3)
            except Exception as exc:
                print(json.dumps(dict(trial=trial,error=type(exc).__name__)),flush=True)
            finally:await caller.close()

asyncio.run(main())
