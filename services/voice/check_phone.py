"""Local carrier-audio acceptance test against a disposable Vocura stack and its real worker.

Run with TEST_STAFF_LOGIN, TEST_STAFF_PASSWORD, LIVEKIT_URL and the path to handoff.wav.
No public phone number or Exotel account is used.
"""
import argparse
import asyncio
import audioop
import base64
from collections import deque
from contextlib import AsyncExitStack
import os
import secrets
from unittest.mock import patch
from uuid import uuid4
import wave

import httpx
import numpy as np
from aiohttp.test_utils import TestClient, TestServer
from livekit import rtc

import phone


def tone(hz):
    return (9000*np.sin(2*np.pi*hz*np.arange(160)/8000)).astype("<i2").tobytes()


def matches(pcm,hz):
    samples=np.frombuffer(pcm,dtype="<i2").astype(float)
    if len(samples)<80 or np.max(np.abs(samples))<500:
        return False
    phase=np.exp(-2j*np.pi*hz*np.arange(len(samples))/8000)
    return abs(samples@phase)**2 > 0.3*len(samples)*(samples@samples)


async def check(path, media_only=False, held_urgent=False):
    key = secrets.token_hex(32)
    headers = {"Authorization": "Basic " + base64.b64encode(f"vocura:{key}".encode()).decode()}
    if not media_only:
        with wave.open(path) as wav:
            assert wav.getnchannels()==1 and wav.getsampwidth()==2
            speech,_=audioop.ratecv(wav.readframes(wav.getnframes()),2,1,wav.getframerate(),8000,None)
    auth=(os.environ["TEST_STAFF_LOGIN"],os.environ["TEST_STAFF_PASSWORD"])
    async with AsyncExitStack() as stack:
        stack.enter_context(patch.dict(os.environ,EXOTEL_ACCOUNT_SID="demo", EXOTEL_STREAM_SECRET=key))
        # Observe the admission ID only to identify this test's staff handoff.
        admission={}
        real_bridge=phone.bridge
        async def observe(ws,sid,details):
            admission.update(details)
            await real_bridge(ws,sid,details)
        stack.enter_context(patch.object(phone,"bridge",observe))
        if held_urgent:
            # The disposable worker image has no eSpeak. Exercise keypad routing
            # with a single silent frame. Dockerfile.phone tests the real prompts.
            stack.enter_context(patch.object(phone, "render", return_value=bytes(320)))
        carrier=await stack.enter_async_context(TestClient(TestServer(phone.application())))
        desk=await stack.enter_async_context(httpx.AsyncClient(base_url=os.getenv("PHONE_API_URL","http://api:8000"),auth=auth))
        call="CA"+secrets.token_hex(16)
        sid="MZ"+secrets.token_hex(16)
        assert (await carrier.get("/phone/media")).status == 403
        ws = await carrier.ws_connect("/phone/media", headers=headers)
        await ws.send_json({"event": "connected"})
        start_packet = {"event": "start", "stream_sid": sid, "sequence_number": "1",
                        "start": {"stream_sid": sid, "call_sid": call, "account_sid": "demo",
                                  "media_format": {"encoding": "base64", "sample_rate": "8000"}}}
        await ws.send_json(start_packet)
        if held_urgent:
            prompt = await asyncio.wait_for(ws.receive_json(), 10)
            assert prompt["event"] == "media" and not admission, "Expected an occupied synthetic line"
            await ws.send_json({"event": "dtmf", "stream_sid": sid, "dtmf": {"digit": "9"}})
        greeting,cleared,staff_heard,caller_heard=(asyncio.Event() for _ in range(4))
        frames=deque()
        tasks=[]
        async def stop_tasks():
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
        stack.push_async_callback(stop_tasks)
        def watch(coro):
            tasks.append(asyncio.create_task(coro))
        async def transmit():
            while True:
                pcm=frames.popleft() if frames else bytes(320)
                await ws.send_json({"event":"media","stream_sid":sid,"media":{
                    "payload":base64.b64encode(pcm).decode()}})
                await asyncio.sleep(.02)
        async def listen():
            while True:
                packet=await ws.receive_json()
                if packet["event"]=="clear":
                    cleared.set()
                if packet["event"]=="media":
                    pcm=base64.b64decode(packet["media"]["payload"])
                    assert len(pcm) == 3200, "unexpected carrier audio size"
                    if audioop.rms(pcm,2)>350:
                        greeting.set()
                    if matches(pcm,600):
                        caller_heard.set()
        watch(listen())
        watch(transmit())
        if media_only:
            # Exercise WebSocket, codec and room paths when the speech provider is unavailable.
            async with asyncio.timeout(10):
                while "call" not in admission:
                    await asyncio.sleep(.05)
            if not held_urgent:
                result = await desk.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                    json={"call_id":admission["call"],"turn_id":str(uuid4()),"text":"Speak to staff"})
                result.raise_for_status()
        else:
            await asyncio.wait_for(greeting.wait(),60)
            frames.extend(speech[n:n+320].ljust(320,b"\0") for n in range(0,len(speech),320))
            await asyncio.wait_for(cleared.wait(),5)
            print("PASS: caller interrupted audible greeting; carrier playback cleared.",flush=True)
        ref=admission["call"]
        async with asyncio.timeout(50):
            while True:
                result=await desk.get("/api/staff/handoffs")
                result.raise_for_status()
                reason = "Urgency or distress" if held_urgent else "Caller requested staff"
                if any(r["call"]==ref and r["reason"]==reason for r in result.json()):
                    break
                await asyncio.sleep(.3)
        accepted=await desk.post("/api/staff/handoffs/"+ref+"/accept")
        accepted.raise_for_status()
        room=rtc.Room()
        async def hear_caller(track):
            audio=rtc.AudioStream(track,sample_rate=8000,num_channels=1,frame_size_ms=20)
            try:
                async for e in audio:
                    if matches(bytes(e.frame.data),900):
                        staff_heard.set()
                        break
            finally:
                await audio.aclose()
        @room.on("track_subscribed")
        def subscribed(track,pub,person):
            if person.identity=="demo-"+ref and track.kind==rtc.TrackKind.KIND_AUDIO:
                watch(hear_caller(track))
        await room.connect(os.environ["LIVEKIT_URL"],accepted.json()["token"])
        source=rtc.AudioSource(8000,1,queue_size_ms=100)
        stack.push_async_callback(source.aclose)
        stack.push_async_callback(room.disconnect)
        await room.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track("staff",source),
            rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        frames.extend([tone(900)]*100)
        caller_heard.clear()
        for _ in range(100):
            await source.capture_frame(rtc.AudioFrame(tone(600),8000,1,160))
        await asyncio.wait_for(asyncio.gather(staff_heard.wait(),caller_heard.wait()),8)
        print("PASS: distinct tones crossed the authenticated simulated Exotel websocket and LiveKit in both directions.",flush=True)
        await stop_tasks()
        await ws.send_json({"event":"stop","stream_sid":sid})
        async with asyncio.timeout(10):
            async for _ in ws:
                pass
        ended=await desk.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
            json={"call_id":ref,"turn_id":str(uuid4()),"text":"speak to staff"})
        assert ended.status_code==404, "Hung-up phone call still accepts turns"
        print("PASS: carrier hangup closed the stream and released the call.",flush=True)
        replay = await carrier.ws_connect("/phone/media", headers=headers)
        await replay.send_json({"event": "connected"})
        await replay.send_json(start_packet)
        await asyncio.wait_for(replay.receive(),5)
        assert replay.close_code==1008, "Expected policy rejection of a reused call SID"
        print("PASS: unauthenticated requests and replay of a completed call rejected.",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--media-only",action="store_true",help="Use a text handoff and measure carrier-simulated media without ASR or TTS")
    parser.add_argument("--held-urgent",action="store_true",help="Use the occupied-line test stack and press 9")
    parser.add_argument("wav",nargs="?",help="Path to tests/browser/handoff.wav")
    args=parser.parse_args()
    if not args.media_only and not args.held_urgent and not args.wav:
        parser.error("Supply a speech WAV or select --media-only")
    asyncio.run(check(args.wav,args.media_only or args.held_urgent,args.held_urgent))
