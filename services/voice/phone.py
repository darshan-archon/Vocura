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

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web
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
    def staff_notice(participant):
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


# What a caller hears while no reception line is free. The phone network speaks these (<Say>): no speech session exists
# before a line is free. Every message says to dial 112 in an emergency; none promises when staff will answer.
HOLD_TEXT={
    "en-IN":("All our reception lines are busy. You are number {position} in line, about {minutes} minutes. "
             "Press 1 to be called back on this number instead. Press 9 if this is urgent. "
             "If this is an emergency, hang up and dial 112."),
    "hi-IN":("हमारी सभी रिसेप्शन लाइनें व्यस्त हैं। कतार में आपका नंबर {position} है, लगभग {minutes} मिनट। "
             "इसी नंबर पर वापस कॉल के लिए 1 दबाएँ। ज़रूरी हो तो 9 दबाएँ। आपातकाल हो तो फ़ोन रखकर 112 डायल करें।"),
}
BUSY_TEXT={
    "en-IN":"Reception is at capacity. Please call again in a few minutes. If this is an emergency, hang up and dial 112.",
    "hi-IN":"रिसेप्शन अभी व्यस्त है। कृपया कुछ मिनट बाद फिर कॉल करें। आपातकाल हो तो फ़ोन रखकर 112 डायल करें।",
}
URGENT_TEXT={
    "en-IN":"If this is an emergency, hang up and dial 112 now. Your urgent request was recorded.",
    "hi-IN":"आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें। आपका ज़रूरी अनुरोध दर्ज हुआ है।",
}
URGENT_UNCONFIRMED={
    "en-IN":"If this is an emergency, hang up and dial 112 now. We could not confirm your urgent request. We will retry.",
    "hi-IN":"आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें। आपके ज़रूरी अनुरोध की पुष्टि नहीं हुई। हम फिर कोशिश करेंगे।",
}
LOST_TEXT={
    "en-IN":"We could not keep your place in line. Please call again. If this is an emergency, hang up and dial 112.",
    "hi-IN":"हम कतार में आपकी जगह नहीं रख सके। कृपया फिर कॉल करें। आपातकाल हो तो फ़ोन रखकर 112 डायल करें।",
}
ENDED={"completed","canceled","failed","busy","no-answer"}
MAX_HOLD=600  # seconds: past this the bridge stops holding even if Vocura cannot be asked (the line's own limit is 5 min)


def twiml(*parts):
    response=ET.Element("Response")
    for build in parts:
        build(response)
    return web.Response(body=ET.tostring(response),content_type="application/xml")


def say(text,language):
    def build(parent):
        ET.SubElement(parent,"Say",language=language).text=text
    return build


def hangup(parent):
    ET.SubElement(parent,"Hangup")


def redirect(url):
    def build(parent):
        ET.SubElement(parent,"Redirect",method="POST").text=url
    return build


def application():
    origin=os.environ["PHONE_PUBLIC_ORIGIN"].rstrip("/")
    if not origin.startswith("https://") or not os.environ["TWILIO_AUTH_TOKEN"]:
        raise ValueError("Configure the public HTTPS origin and Twilio auth token")
    stream_url="wss://"+origin.removeprefix("https://")+"/phone/media"
    hold_url=origin+"/phone/hold"
    language=os.getenv("PHONE_LANGUAGE","en-IN")
    # CallSid -> {"ticket", "expires", "admission"}. The admission (call id, close secret, room token) is made when the
    # call comes in; the media stream uses it once its ticket matches.
    calls={}
    app=web.Application(client_max_size=16384)
    timeout=ClientTimeout(total=10)
    api_url=os.getenv("PHONE_API_URL","http://api:8000")

    async def api(path,body):
        async with ClientSession(base_url=api_url,timeout=timeout) as client:
            headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]} if path == "/api/calls" else {}
            async with client.post(path,json=body,headers=headers) as res:
                data = await res.json() if res.content_type=="application/json" else {}
                if not isinstance(data, dict):
                    raise ValueError("Invalid phone API response")
                return res.status, data

    async def end(admission):
        for delay in (0, .3, 1):
            if delay:
                await asyncio.sleep(delay)
            try:
                status, _ = await api("/api/calls/"+admission["call"]+"/end",{"secret":admission["close_secret"]})
                if status < 500:
                    return
            except (ClientError,OSError,TimeoutError,ValueError):
                continue

    def tidy():
        now=time.monotonic()
        for sid,entry in list(calls.items()):
            if entry["expires"]<now:
                del calls[sid]
                if not entry.get("streaming") and entry.get("admission"):
                    asyncio.ensure_future(end(entry["admission"]))

    def connect(sid,entry):
        """TwiML that joins the caller to their room: a one-use ticket the media stream must show."""
        entry.update(ticket=secrets.token_urlsafe(32),expires=time.monotonic()+60,queued=False)
        def build(response):
            stream=ET.SubElement(ET.SubElement(response,"Connect"),"Stream",url=stream_url)
            ET.SubElement(stream,"Parameter",name="ticket",value=entry["ticket"])
            ET.SubElement(response,"Say").text="The reception call has ended. Goodbye."
        return twiml(build)

    def hold(entry,place):
        entry.update(queued=True,expires=time.monotonic()+120,**place)  # the loop comes back every 20 s or so
        def build(response):
            gather=ET.SubElement(response,"Gather",numDigits="1",action=hold_url,method="POST",timeout="6")
            ET.SubElement(gather,"Say",language=language).text=HOLD_TEXT[language].format(**place)
            redirect(hold_url)(response)
        return twiml(build)

    async def incoming(request):
        fields=await request.post()
        if not signed(request,[origin+"/phone/incoming"],fields) or fields.get("Direction")!="inbound":
            raise web.HTTPForbidden()
        sid=fields.get("CallSid","")
        if not sid:
            raise web.HTTPBadRequest()
        tidy()
        entry=calls.get(sid)
        if entry and entry.get("streaming"):
            raise web.HTTPConflict()
        if entry and entry.get("queued"):
            return hold(entry,{"position":entry["position"],"minutes":entry["minutes"]})
        if entry is None:
            try:
                status,admission=await api("/api/calls",{"channel":"phone","language":language,
                                                          "caller":fields.get("From","")})
            except (ClientError,OSError,TimeoutError,ValueError):
                status,admission=503,{}
            if status==429:
                return twiml(say(BUSY_TEXT[language],language),hangup)
            if (status != 200 or not admission.get("call") or not admission.get("close_secret")
                    or (not admission.get("queued") and not admission.get("token"))
                    or (admission.get("queued") and not {"position","minutes"} <= admission.keys())):
                return twiml(say(LOST_TEXT[language],language),hangup)
            entry=calls[sid]={"ticket":None,"expires":time.monotonic()+60,"admission":admission,
                              "since":time.monotonic()}
            if admission.get("queued"):
                return hold(entry,{"position":admission["position"],"minutes":admission["minutes"]})
        return connect(sid,entry)

    async def held(request):
        """The hold loop: a key the caller pressed, or the next turn of the loop."""
        fields=await request.post()
        if not signed(request,[hold_url],fields):
            raise web.HTTPForbidden()
        entry=calls.get(fields.get("CallSid",""))
        if not entry or not entry.get("admission") or time.monotonic()-entry["since"]>MAX_HOLD:
            if entry:
                calls.pop(fields["CallSid"],None)
                await end(entry["admission"])
            return twiml(say(LOST_TEXT[language],language),hangup)
        admission=entry["admission"]
        secret={"secret":admission["close_secret"]}
        digit=fields.get("Digits","")
        if digit == "9":
            entry["urgent_pending"] = True
        urgent = entry.get("urgent_pending", False)
        entry["expires"] = time.monotonic() + 120

        def retry():
            if urgent:
                return twiml(say(URGENT_UNCONFIRMED[language],language),redirect(hold_url))
            return hold(entry,{"position":entry.get("position","?"),"minutes":entry.get("minutes","?")})

        try:
            if digit == "1" and not urgent:
                status,body=await api(f"/api/calls/{admission['call']}/callback",{**secret,"phone":fields.get("From","")})
                if status == 200 and isinstance(body.get("message"), str) and body["message"]:
                    calls.pop(fields["CallSid"],None)
                    return twiml(say(body["message"],language),hangup)
            route = "urgent" if urgent else "wait"
            status,body = await api(f"/api/calls/{admission['call']}/{route}", secret)
            if status == 200 and body.get("admitted") is True:
                # The original queued admission has no room token. Copy the new
                # grant only, keeping the original call ID and close secret.
                token = body.get("token")
                if not isinstance(token, str) or not token.strip():
                    return retry()
                admission.update(token=token, queued=False)
                entry["urgent_pending"] = False
                return connect(fields["CallSid"], entry)
            if status == 200 and body.get("waiting") is True:
                if urgent:
                    entry["urgent_pending"] = False
                    return twiml(say(URGENT_TEXT[language],language),redirect(hold_url))
                return hold(entry,{"position":body["position"],"minutes":body["minutes"]})
            if status not in (404, 409) and not body.get("ended"):
                return retry()
        except (ClientError,OSError,TimeoutError,ValueError,KeyError):
            return retry()
        calls.pop(fields.get("CallSid",""),None)
        return twiml(say(LOST_TEXT[language],language),hangup)

    async def status(request):
        """The phone network's status callback: a caller who hangs up on hold leaves the line at once."""
        fields=await request.post()
        if not signed(request,[origin+"/phone/status"],fields):
            raise web.HTTPForbidden()
        entry=calls.get(fields.get("CallSid",""))
        if entry and fields.get("CallStatus") in ENDED and not entry.get("streaming"):
            calls.pop(fields["CallSid"],None)
            if entry.get("admission"):
                await end(entry["admission"])
        return web.Response(status=204)

    async def media(request):
        urls=[stream_url,origin+"/phone/media"]
        if not signed(request,urls+[u+"/" for u in urls],{}):
            raise web.HTTPForbidden()
        ws=web.WebSocketResponse(max_msg_size=16384,heartbeat=20)
        await ws.prepare(request)
        admission=None
        try:
            async with asyncio.timeout(10):
                packet=await ws.receive_json()
                if packet.get("event")=="connected":
                    packet=await ws.receive_json()
                start=packet["start"]
                sid=start["streamSid"]
                call=start["callSid"]
                entry=calls.get(call) or {}
                ticket=entry.get("ticket") or ""
                if (packet.get("event")!="start" or not ticket or entry["expires"]<time.monotonic()
                    or not secrets.compare_digest(ticket,start.get("customParameters",{}).get("ticket",""))
                    or start["mediaFormat"]!={"encoding":"audio/x-mulaw","sampleRate":8000,"channels":1}):
                    raise ValueError("Invalid stream")
                entry.update(ticket="",streaming=True,expires=time.monotonic()+900)
                admission=entry["admission"]
            try:
                async with asyncio.timeout(900):
                    await bridge(ws,sid,admission)
            finally:
                calls.pop(call,None)
                await end(admission)
        except (ValueError,KeyError,TypeError,TimeoutError,binascii.Error):
            await ws.close(code=1008)
        finally:
            await ws.close()
        return ws

    app.router.add_post("/phone/incoming",incoming)
    app.router.add_post("/phone/hold",held)
    app.router.add_post("/phone/status",status)
    app.router.add_get("/phone/media",media)
    return app


if __name__=="__main__":
    web.run_app(application(),port=8090,access_log=None)
