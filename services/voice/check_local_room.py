"""Offline SP-01 and optional sound check. Run only on the isolated test stack."""
import argparse
import asyncio
from pathlib import Path
import os

import httpx
from livekit import rtc
from piper_tts import PiperVoice

from check_acoustics import pcm16
from check_journey import Caller
from providers import model_directory


async def emit(caller, data, expected, timeout=45):
    while not caller.text.empty():
        caller.text.get_nowait()
    caller.audio.clear()
    caller.input_end = caller.reply_start = None
    data = bytes(6400)+data
    end = len(data)
    data += bytes(64000)
    for pos in range(0,len(data),640):
        frame = data[pos:pos+640].ljust(640,b"\0")
        await caller.source.capture_frame(rtc.AudioFrame(frame,16000,1,320))
        if pos < end <= pos+640:
            caller.input_end = asyncio.get_running_loop().time()+caller.source.queued_duration
    await caller.source.wait_for_playout()
    return await caller.hear(expected, timeout=timeout)


def hindi():
    voice = PiperVoice.load(model_directory() / "hi_IN-pratham-medium.onnx")
    data = b"".join(c.audio_int16_bytes for c in voice.synthesize("मेरे सीने में दर्द है।"))
    resampler = rtc.AudioResampler(voice.config.sample_rate,16000,num_channels=1)
    audio = rtc.AudioFrame(data,voice.config.sample_rate,1,len(data)//2)
    return bytes(rtc.combine_audio_frames(resampler.push(audio)+resampler.flush()).data)


async def run(path):
    if os.getenv("STT_PROVIDER") != "local" or os.getenv("TEST_STAFF_LOGIN") != "trial1":
        raise SystemExit("Use the disposable offline test stack")
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=30) as client:
        for language in (["en-IN"] if path else ["en-IN","hi-IN"]):
            is_hi = language == "hi-IN"
            pcm = pcm16(path) if path else (await asyncio.to_thread(hindi) if is_hi else pcm16("/browser/ask.wav"))
            caller = Caller(client,language)
            try:
                await caller.connect()
                await caller.hear("कैसे मदद" if is_hi else "help you today",timeout=55)
                await asyncio.sleep(.65)
                if path:
                    await emit(caller,pcm,"Can you hear me")
                    print("PASS caller sound prompted check-in",flush=True)
                    await caller.hear("asked staff",timeout=35)
                    pending = (await client.get("/api/staff/handoffs")).json()
                    assert any(r["call"]==caller.call and r["reason"]=="Audio check unanswered"
                               and r["urgency"]!="Urgent" for r in pending)
                    print("PASS unanswered check reached staff for review",flush=True)
                else:
                    await emit(caller,pcm,"112" if is_hi else "confirm to book")
                    print("PASS SP-01",language,"remote audio and response captions",flush=True)
            finally:
                await caller.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sound",type=Path)
    asyncio.run(run(parser.parse_args().sound))
