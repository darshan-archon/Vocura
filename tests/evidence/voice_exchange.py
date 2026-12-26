"""Isolated synthetic caller and receptionist audio. Never connects to desktop rooms."""
import asyncio
import json
import os
import sys
import time
from uuid import uuid4
from livekit import rtc, api
from local_speech import LocalSpeech, LocalRecognizer, load_models

assert "GROQ_API_KEY" not in os.environ and os.getenv("HF_HUB_OFFLINE")=="1"


def now():
    return round(time.perf_counter()*1000)


async def pair():
    room=str(uuid4())
    peers=[rtc.Room(),rtc.Room()]
    incoming=[asyncio.get_running_loop().create_future() for _ in peers]
    sources=[]
    for i,peer in enumerate(peers):
        def subscribed(track,*_,slot=incoming[i]):
            if not slot.done():
                slot.set_result(track)
        peer.on("track_subscribed",subscribed)
        token=api.AccessToken("devkey","secret").with_identity(str(i)).with_grants(
            api.VideoGrants(room_join=True,room=room)).to_jwt()
        await peer.connect("ws://media:7880",token)
    for i,peer in enumerate(peers):
        source=rtc.AudioSource(48000,1)
        sources.append(source)
        await peer.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track(str(i),source))
    tracks=await asyncio.wait_for(asyncio.gather(*incoming),10)
    streams=[rtc.AudioStream(track,sample_rate=48000,num_channels=1) for track in reversed(tracks)]
    return peers,sources,streams


async def run():
    decoder,voices=load_models(cpu_threads=3)
    speech=LocalSpeech("en-IN",voices)
    recognizer=LocalRecognizer("en-IN",decoder)
    peers,sources,streams=await pair()
    print("READY",flush=True)
    try:
        while line:=await asyncio.to_thread(sys.stdin.readline):
            event=json.loads(line)
            index=int(event["out"])
            speech.update_options(target_language_code=event["lang"])
            origin=now()
            pcm=bytearray()
            first=None
            async def listen():
                nonlocal first
                async for item in streams[index]:
                    if first is None and max(item.frame.data)>160:
                        first=now()
                    if first is not None:
                        pcm.extend(bytes(item.frame.data))
            receiving=asyncio.create_task(listen())
            resample=rtc.AudioResampler(voices[speech.language].config.sample_rate,48000,num_channels=1)
            started=None
            count=0
            async with speech.synthesize(event["text"]) as chunks:
                async for item in chunks:
                    if started is None:
                        started=now()
                    for frame in resample.push(item.frame):
                        count+=frame.samples_per_channel
                        await sources[index].capture_frame(frame)
            for frame in resample.flush():
                await sources[index].capture_frame(frame)
            for _ in range(20):
                await sources[index].capture_frame(rtc.AudioFrame(bytes(1920),48000,1,960))
            await sources[index].wait_for_playout()
            await asyncio.sleep(.15)
            receiving.cancel()
            await asyncio.gather(receiving,return_exceptions=True)
            if first is None or len(pcm)<8000:
                raise RuntimeError("No remote speech")
            result=dict(piper_ms=started-origin,remote_ms=first-origin,speech_ms=count//48,received_ms=len(pcm)//96)
            if not index:
                recognizer.set_language(event["lang"])
                at=now()
                hypothesis=await asyncio.to_thread(recognizer.decode,rtc.AudioFrame(bytes(pcm),48000,1,len(pcm)//2))
                result.update(asr_ms=now()-at,transcript=hypothesis.text)
            print("AUDIO "+json.dumps(result),flush=True)
    finally:
        for obj in streams+sources:
            await obj.aclose()
        for peer in peers:
            await peer.disconnect()


asyncio.run(run())
