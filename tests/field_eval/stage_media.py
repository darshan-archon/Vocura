"""Pipe into the synthetic stage voice container only. Do not import on the host."""
import asyncio
import os
import json
import hashlib

import httpx
from livekit import rtc

from check_local_room import Caller, emit, model_directory
from local_speech import load_voice


def audio(voice, phrase):
    data = b"".join(chunk.audio_int16_bytes for chunk in voice.synthesize(phrase))
    rate = voice.config.sample_rate
    resampler = rtc.AudioResampler(rate, 16000, num_channels=1)
    frame = rtc.AudioFrame(data, rate, 1, len(data) // 2)
    return bytes(rtc.combine_audio_frames(resampler.push(frame) + resampler.flush()).data)



async def main():
    if (os.getenv("STT_PROVIDER")!="local" or not os.getenv("LIVEKIT_API_KEY","").startswith("stage")
            or os.getenv("LIVEKIT_URL")!="ws://127.0.0.1:7880"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Local-only synthetic field stage required")
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=20) as client:
        voice=load_voice(model_directory()/"en_US-lessac-medium.onnx")
        caller=Caller(client,"en-IN")
        try:
            await caller.connect()
            await caller.hear("help you today",timeout=90)
            for phrase,pattern in [("Where can I park?","parking"), ("What should I bring?", "photo ID")]:
                await asyncio.sleep(1.4)
                answer=await emit(caller,audio(voice,phrase),pattern,timeout=35)
                if caller.reply_start is None:
                    raise AssertionError("No response audio observed")
                print(json.dumps(dict(room_hash=hashlib.sha256(caller.call.encode()).hexdigest()[:16],
                                      input=phrase,caption=answer,first_ms=round(
                                          (caller.reply_start-caller.input_end)*1000))),flush=True)
            await asyncio.sleep(2)
        finally:
            if hasattr(caller,"call"):
                await caller.close()

if __name__=="__main__":
    asyncio.run(main())
