"""Inbound Twilio Media Streams gateway. Run one instance per configured webhook."""
import asyncio
import audioop
import base64
import binascii
import hashlib
import hmac
import os
import math
import struct
import secrets
import time
from xml.etree import ElementTree as ET

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web
from livekit import rtc
from room_roles import room_role


def signed(request, urls, fields):
    suffix = "".join(k+v for k in sorted(set(fields)) for v in sorted(set(fields.getall(k))))
    key = os.environ["TWILIO_AUTH_TOKEN"].encode()
    given = request.headers.get("X-Twilio-Signature","")
    return any(hmac.compare_digest(given,base64.b64encode(
        hmac.digest(key,(url+suffix).encode(),hashlib.sha1)).decode()) for url in urls)


async def bridge(ws, sid, admission):
    room = rtc.Room()
    source = rtc.AudioSource(8000,1,queue_size_ms=100)
    tasks = set()
    staff_tracks = {}
    shutting_down = False

    async def clear():
        await ws.send_json({"event":"clear","streamSid":sid})

    async def relay(track,publication,role):
        stream = rtc.AudioStream(track,sample_rate=8000,num_channels=1,frame_size_ms=20,capacity=8)
        try:
            if role == "takeover":
                staff_tracks[track.sid]=publication
                if not publication.muted:
                    await clear()
            async for event in stream:
                if publication.muted:
                    continue
                if role is None and any(not pub.muted for pub in staff_tracks.values()):
                    continue
                pcm=bytes(event.frame.data)
                payload=base64.b64encode(audioop.lin2ulaw(pcm,2)).decode()
                await ws.send_json({"event":"media","streamSid":sid,"media":{"payload":payload}})
        finally:
            staff_tracks.pop(track.sid,None)
            await stream.aclose()

    def run(coro):
        task=asyncio.create_task(coro)
        tasks.add(task)
        def finished(t):
            tasks.discard(t)
            if not t.cancelled() and t.exception() and not ws.closed and not shutting_down:
                run(ws.close())
        task.add_done_callback(finished)

    @room.on("participant_connected")
    def supervisor_notice(participant):
        if room_role(participant.identity,admission["call"]) in ("listen","join","takeover"):
            # A short join tone also reaches the handset while a human is speaking.
            pcm = b"".join(struct.pack("<h",int(4000*math.sin(2*math.pi*660*i/8000))) for i in range(1200))
            payload = base64.b64encode(audioop.lin2ulaw(pcm,2)).decode()
            run(ws.send_json({"event":"media","streamSid":sid,"media":{"payload":payload}}))

    @room.on("track_subscribed")
    def subscribed(track,publication,participant):
        role = room_role(participant.identity,admission["call"])
        if track.kind==rtc.TrackKind.KIND_AUDIO and (role in ("takeover","join") or participant.kind==rtc.ParticipantKind.PARTICIPANT_KIND_AGENT):
            run(relay(track,publication,role))

    @room.on("data_received")
    def playback(packet):
        if (packet.topic=="vocura.phone.playback" and packet.data==b"clear" and packet.participant
            and packet.participant.kind==rtc.ParticipantKind.PARTICIPANT_KIND_AGENT and not any(not pub.muted for pub in staff_tracks.values())):
            run(clear())

    @room.on("disconnected")
    def disconnected(*_):
        if not ws.closed and not shutting_down:
            run(ws.close())

    try:
        await room.connect(os.environ["LIVEKIT_URL"],admission["token"])
        track=rtc.LocalAudioTrack.create_audio_track("phone-microphone",source)
        await room.local_participant.publish_track(track,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        async for message in ws:
            if message.type!=WSMsgType.TEXT:
                break
            packet=message.json()
            if packet.get("streamSid")!=sid:
                break
            if packet.get("event")=="stop":
                break
            if packet.get("event")!="media":
                continue
            audio=base64.b64decode(packet["media"]["payload"],validate=True)
            if not 0<len(audio)<=8000:
                break
            pcm=audioop.ulaw2lin(audio,2)
            await source.capture_frame(rtc.AudioFrame(pcm,8000,1,len(audio)))
    finally:
        shutting_down = True
        for task in list(tasks):
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await room.disconnect()
        await source.aclose()


def application():
    origin=os.environ["PHONE_PUBLIC_ORIGIN"].rstrip("/")
    if not origin.startswith("https://") or not os.environ["TWILIO_AUTH_TOKEN"]:
        raise ValueError("Configure the public HTTPS origin and Twilio auth token")
    stream_url="wss://"+origin.removeprefix("https://")+"/phone/media"
    tickets={}
    app=web.Application(client_max_size=16384)

    async def incoming(request):
        fields=await request.post()
        if not signed(request,[origin+"/phone/incoming"],fields) or fields.get("Direction")!="inbound":
            raise web.HTTPForbidden()
        call=fields.get("CallSid","")
        if not call:
            raise web.HTTPBadRequest()
        now=time.monotonic()
        for key in list(tickets):
            if tickets[key][1]<now:
                del tickets[key]
        ticket,_=tickets.setdefault(call,(secrets.token_urlsafe(32),now+60))
        if not ticket:
            raise web.HTTPConflict()
        response=ET.Element("Response")
        stream=ET.SubElement(ET.SubElement(response,"Connect"),"Stream",url=stream_url)
        ET.SubElement(stream,"Parameter",name="ticket",value=ticket)
        ET.SubElement(response,"Say").text="The reception call has ended. Goodbye."
        return web.Response(body=ET.tostring(response),content_type="application/xml")

    async def media(request):
        urls=[stream_url,origin+"/phone/media"]
        if not signed(request,urls+[u+"/" for u in urls],{}):
            raise web.HTTPForbidden()
        ws=web.WebSocketResponse(max_msg_size=16384,heartbeat=20)
        await ws.prepare(request)
        try:
            async with asyncio.timeout(10):
                packet=await ws.receive_json()
                if packet.get("event")=="connected":
                    packet=await ws.receive_json()
                start=packet["start"]
                sid=start["streamSid"]
                call=start["callSid"]
                ticket,expires=tickets.get(call,("",0))
                if (packet.get("event")!="start" or not ticket or expires<time.monotonic()
                    or not secrets.compare_digest(ticket,start.get("customParameters",{}).get("ticket",""))
                    or start["mediaFormat"]!={"encoding":"audio/x-mulaw","sampleRate":8000,"channels":1}):
                    raise ValueError("Invalid stream")
                tickets[call]=("",time.monotonic()+900)
            async with ClientSession(base_url=os.getenv("PHONE_API_URL","http://api:8000"),
                                     timeout=ClientTimeout(total=10)) as client:
                async with client.post("/api/calls",json={"channel":"phone","language":os.getenv("PHONE_LANGUAGE","en-IN")}) as res:
                    res.raise_for_status()
                    admission=await res.json()
                try:
                    async with asyncio.timeout(900):
                        await bridge(ws,sid,admission)
                finally:
                    async with client.post("/api/calls/"+admission["call"]+"/end",json={"secret":admission["close_secret"]}) as res:
                        res.raise_for_status()
        except (ValueError,KeyError,TypeError,TimeoutError,binascii.Error):
            await ws.close(code=1008)
        finally:
            await ws.close()
        return ws

    app.router.add_post("/phone/incoming",incoming)
    app.router.add_get("/phone/media",media)
    return app


if __name__=="__main__":
    web.run_app(application(),port=8090,access_log=None)
