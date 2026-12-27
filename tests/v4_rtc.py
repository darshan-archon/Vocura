"""Disposable real LiveKit media check. No host ports, external network, API or carrier."""
import asyncio
import base64
import math
import os
from pathlib import Path
import secrets
import struct
import subprocess
import time
from uuid import uuid4


def lab():
    project="rtc-test-"+uuid4().hex[:12]
    secret=secrets.token_hex(24)
    def docker(*args,**kw):
        return subprocess.run(["docker",*args],check=True,**kw)
    docker("network","create","--internal",project)
    try:
        docker("run","--rm","--pull=never","--network",project,"--network-alias","rooms",
               "--name",project,"-d","-e","LIVEKIT_KEYS=test: "+secret,
               "livekit/livekit-server:v1.13.11","--bind","0.0.0.0")
        try:
            time.sleep(2)
            root=Path(__file__).resolve().parents[1]
            docker("run","--rm","--pull=never","--network",project,"-i","-w","/app",
                   "-v",str(root/"services"/"voice")+":/app:ro","-e","LIVEKIT_URL=ws://rooms:7880",
                   "-e","RTC_TEST="+secret,"vocura-voice:latest","python","-B","-",
                   input=Path(__file__).read_bytes(),timeout=70)
        finally:
            docker("stop","-t","2",project)
    finally:
        docker("network","rm",project)


async def exercise():
    from livekit import rtc,api
    import exotel
    from aiohttp import web
    from aiohttp.test_utils import TestServer,TestClient
    call=str(uuid4())
    def grant(identity):
        return api.AccessToken("test",os.environ["RTC_TEST"]).with_identity(identity).with_grants(
            api.VideoGrants(room_join=True,room=call)).to_jwt()
    async def socket(request):
        ws=web.WebSocketResponse()
        await ws.prepare(request)
        await exotel.bridge(ws,"stream",dict(call=call,token=grant("phone-"+call),language="en-IN"))
        return ws
    app=web.Application()
    app.router.add_get("/phone/media",socket)
    desk=rtc.Room()
    subscribed=asyncio.Queue()
    @desk.on("track_subscribed")
    def receive(track,pub,person):
        subscribed.put_nowait((track,person.identity))
    microphone=rtc.AudioSource(8000,1)
    tone=struct.pack("<160h",*(int(12000*math.sin(2*math.pi*500*i/8000)) for i in range(160)))
    def audible(data):
        return max(memoryview(data).cast("B").cast("h"),default=0)>300
    async with asyncio.timeout(35),TestClient(TestServer(app)) as carrier:
        try:
            await desk.connect(os.environ["LIVEKIT_URL"],grant("staff-desk-"+call))
            ws=await carrier.ws_connect("/phone/media")
            track,person=await subscribed.get()
            assert person=="phone-"+call
            receiver=rtc.AudioStream(track,sample_rate=8000,num_channels=1)
            await desk.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track("mic",microphone),
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            async def audio():
                while True:
                    await ws.send_json(dict(event="media",stream_sid="stream",
                        media=dict(payload=base64.b64encode(tone).decode())))
                    await microphone.capture_frame(rtc.AudioFrame(tone,8000,1,160))
                    await asyncio.sleep(.02)
            async def phone_to_staff():
                async for item in receiver:
                    if audible(item.frame.data):
                        return True
                return False
            async def staff_to_phone():
                cleared=False
                while True:
                    packet=await ws.receive_json()
                    if packet["event"]=="clear":
                        cleared=True
                    elif cleared and audible(base64.b64decode(packet["media"]["payload"])):
                        return True
            pump=asyncio.create_task(audio())
            try:
                assert all(await asyncio.gather(phone_to_staff(),staff_to_phone()))
            finally:
                pump.cancel()
                await asyncio.gather(pump,return_exceptions=True)
                await receiver.aclose()
            await ws.send_json(dict(event="stop",stream_sid="stream"))
            while not ws.closed:
                await ws.receive()
            while desk.remote_participants:
                await asyncio.sleep(.1)
            print("Bidirectional audio, staff clear and phone participant departure passed")
        finally:
            await desk.disconnect()
            await microphone.aclose()


if __name__=="__main__":
    if "RTC_TEST" in os.environ:
        asyncio.run(exercise())
    else:
        lab()
