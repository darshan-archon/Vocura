"""Inbound Exotel AgentStream Voicebot gateway. Use one instance per number."""
import asyncio
import hashlib
import re
import sqlite3
import audioop
import base64
import binascii
import io
import subprocess
import wave
from functools import lru_cache
import os
import math
import struct
import secrets
import time

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web
from livekit import rtc
from room_roles import room_role

FRAME = 320
CHUNK = 3200
dropped_frames = 0  # aggregate malformed inbound carrier packets only


async def bridge(ws, sid, admission):
    global dropped_frames
    room = rtc.Room()
    source = rtc.AudioSource(8000,1,queue_size_ms=100)
    tasks = set()
    staff_tracks = {}
    shutting_down = False
    disconnected_by_room = False

    buffers = {}

    async def clear():
        for pending in buffers.values():
            pending.clear()
        await ws.send_json({"event":"clear","stream_sid":sid})

    async def relay(track,publication,role):
        stream = rtc.AudioStream(track,sample_rate=8000,num_channels=1,frame_size_ms=20,capacity=8)
        pending = buffers[track.sid] = bytearray()
        timer = None

        def suppressed():
            return publication.muted or (role is None and any(not p.muted for p in staff_tracks.values()))

        async def flush():
            if pending and not suppressed() and not shutting_down:
                payload = base64.b64encode(bytes(pending[:CHUNK]).ljust(CHUNK, b"\0")).decode()
                del pending[:CHUNK]
                await ws.send_json({"event":"media","stream_sid":sid,"media":{"payload":payload}})
            else:
                pending.clear()

        try:
            if role == "takeover":
                staff_tracks[track.sid]=publication
                if not publication.muted:
                    await clear()
            async for event in stream:
                if suppressed():
                    pending.clear()
                    continue
                pcm = bytes(event.frame.data)
                if timer:
                    timer.cancel()
                pending.extend(pcm)
                while len(pending) >= CHUNK:
                    await flush()
                if pending:
                    # Drain a short tail if a track goes idle between utterances.
                    timer = asyncio.get_running_loop().call_later(.2, lambda: run(flush()))
            await flush()
        finally:
            if timer:
                timer.cancel()
            buffers.pop(track.sid, None)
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
            pcm = b"".join(struct.pack("<h",int(4000*math.sin(2*math.pi*660*i/8000))) for i in range(1280))
            payload = base64.b64encode(pcm.ljust(CHUNK,b"\0")).decode()
            run(ws.send_json({"event":"media","stream_sid":sid,"media":{"payload":payload}}))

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
        nonlocal disconnected_by_room
        disconnected_by_room = True
        if not shutting_down:
            run(ws.close())

    try:
        async with asyncio.timeout(15):
            await room.connect(os.environ["LIVEKIT_URL"],admission["token"])
        track=rtc.LocalAudioTrack.create_audio_track("phone-microphone",source)
        await room.local_participant.publish_track(track,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        async for message in ws:
            if message.type!=WSMsgType.TEXT:
                break
            packet=message.json()
            if not isinstance(packet,dict) or packet.get("stream_sid")!=sid:
                break
            if packet.get("event")=="stop":
                break
            if disconnected_by_room:
                await announce(ws, sid, admission["language"], GOODBYE[admission["language"]])
                break
            if packet.get("event")!="media":
                continue
            try:
                audio=base64.b64decode(packet["media"]["payload"],validate=True)
            except (KeyError, TypeError, ValueError, binascii.Error):
                audio = b""
            if not audio or len(audio) % FRAME:
                dropped_frames += 1
                continue
            for i in range(0, len(audio), FRAME):
                await source.capture_frame(rtc.AudioFrame(audio[i:i+FRAME],8000,1,160))
    finally:
        shutting_down = True
        for task in list(tasks):
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        try:
            await room.disconnect()
        finally:
            await source.aclose()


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
    "en-IN":"If this is an emergency, hang up and dial 112 now. You are next in line for hospital staff.",
    "hi-IN":"आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें। आप अस्पताल स्टाफ के लिए कतार में सबसे आगे हैं।",
}
URGENT_UNCONFIRMED={
    "en-IN":"If this is an emergency, hang up and dial 112 now. We could not confirm your urgent request. We will retry.",
    "hi-IN":"आपातकाल हो तो अभी फ़ोन रखकर 112 डायल करें। आपके ज़रूरी अनुरोध की पुष्टि नहीं हुई। हम फिर कोशिश करेंगे।",
}
LOST_TEXT={
    "en-IN":"We could not keep your place in line. Please call again. If this is an emergency, hang up and dial 112.",
    "hi-IN":"हम कतार में आपकी जगह नहीं रख सके। कृपया फिर कॉल करें। आपातकाल हो तो फ़ोन रखकर 112 डायल करें।",
}
GOODBYE = {"en-IN": "The reception call has ended. Goodbye.", "hi-IN": "कॉल समाप्त हो गई है। धन्यवाद।"}
MAX_HOLD = 600
POLL_SECONDS = 20
NO_CALLBACK = {
    "en-IN": "We cannot call back on this number. Please stay on the line. In an emergency, dial 112.",
    "hi-IN": "इस नंबर पर वापस कॉल नहीं हो सकती। लाइन पर बने रहें। आपातकाल में 112 डायल करें।",
}


@lru_cache(maxsize=64)
def render(text, language):
    """Speak only gateway or API prompts, never caller audio or caller-supplied text."""
    voice = {"en-IN": "en-in", "hi-IN": "hi"}[language]
    wav = subprocess.run(["espeak-ng", "--stdout", "-v", voice, "-s", "148", "--", text],
                         capture_output=True, check=True, timeout=5).stdout
    with wave.open(io.BytesIO(wav)) as src:
        if src.getsampwidth() != 2 or src.getnchannels() != 1:
            raise ValueError("Expected mono PCM")
        pcm, _ = audioop.ratecv(src.readframes(src.getframerate()*40), 2, 1, src.getframerate(), 8000, None)
    if not pcm:
        raise ValueError("Empty announcement")
    return pcm + bytes(-len(pcm) % 320)


async def play(ws, sid, language, text, mark):
    pcm = await asyncio.to_thread(render, text, language)
    for i in range(0, len(pcm), CHUNK):
        chunk = pcm[i:i+CHUNK].ljust(CHUNK, b"\0")
        await ws.send_json({"event": "media", "stream_sid": sid,
                            "media": {"payload": base64.b64encode(chunk).decode()}})
        # The carrier acknowledges the mark after playout. Queue it with the tail.
        if i + CHUNK < len(pcm):
            await asyncio.sleep(CHUNK / 16000)
    await ws.send_json({"event": "mark", "stream_sid": sid, "mark": {"name": mark}})


async def announce(ws, sid, language, text, seconds=None):
    """Drain on-hold media while playing. Only one coroutine ever reads this socket.
    A terminal message waits for its playback mark. Queue polling has a fixed deadline."""
    mark = secrets.token_hex(8)
    player = asyncio.create_task(play(ws, sid, language, text, mark))
    try:
        async with asyncio.timeout(seconds if seconds is not None else 48):
            while True:
                if player.done():
                    player.result()
                msg = await ws.receive()
                if msg.type != WSMsgType.TEXT:
                    return "stop"
                packet = msg.json()
                if packet.get("stream_sid") != sid or packet["event"] == "stop":
                    return "stop"
                if seconds is None:
                    if packet["event"] == "mark" and packet["mark"]["name"] == mark:
                        return "done"
                elif packet["event"] == "dtmf" and packet["dtmf"]["digit"] in ("1", "9"):
                    return packet["dtmf"]["digit"]
    except TimeoutError:
        return "wait"
    finally:
        player.cancel()
        await asyncio.gather(player, return_exceptions=True)


async def wait_in_line(ws, sid, language, caller, admission, api):
    path = "/api/calls/" + admission["call"]
    secret = {"secret": admission["close_secret"]}
    place = admission
    deadline = time.monotonic() + MAX_HOLD
    notice = None
    urgent_pending = False
    while (remaining := deadline - time.monotonic()) > 0:
        text = notice or HOLD_TEXT[language].format(**place)
        notice = None
        key = await announce(ws, sid, language, text, min(remaining, POLL_SECONDS))
        if key == "stop":
            return False
        await ws.send_json({"event": "clear", "stream_sid": sid})
        if time.monotonic() >= deadline:
            break
        urgent_pending = urgent_pending or key == "9"
        if urgent_pending:
            notice = URGENT_UNCONFIRMED[language]
        try:
            if key == "1" and not urgent_pending:
                if 10 <= len(caller) <= 20:
                    status, result = await api(path + "/callback", {**secret, "phone": caller})
                    if status == 200 and isinstance(result.get("message"), str) and result["message"]:
                        await announce(ws, sid, language, result["message"])
                        return False
                notice = NO_CALLBACK[language]
            action = "/urgent" if urgent_pending else "/wait"
            status, result = await api(path + action, secret)
        except (ClientError, TimeoutError, OSError, ValueError):
            continue
        if status in (404, 409) or result.get("ended"):
            break
        if status != 200:
            continue
        if result.get("admitted") is True:
            if not isinstance(result.get("token"), str) or not result["token"].strip():
                continue
            admission.update(token=result["token"], queued=False)
            return True
        if result.get("waiting") is not True or not {"position", "minutes"} <= result.keys():
            continue
        place = result
        if urgent_pending:
            urgent_pending = False
            notice = URGENT_TEXT[language]
    await announce(ws, sid, language, LOST_TEXT[language])
    return False


def parse_start(packet, account):
    start = packet["start"]
    sid, call = start["stream_sid"], start["call_sid"]
    if (packet["event"] != "start" or packet["stream_sid"] != sid or start["account_sid"] != account
            or not all(isinstance(i, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", i) for i in (sid, call))
            or start["media_format"]["sample_rate"] != "8000"
            or start["media_format"]["encoding"] != "base64"):
        raise ValueError("Unexpected stream")
    caller = start.get("from") or ""
    if not isinstance(caller, str) or len(caller) > 32:
        raise ValueError("Invalid caller")
    return sid, call, caller


def application():
    account = os.environ["EXOTEL_ACCOUNT_SID"]
    key = os.environ["EXOTEL_STREAM_SECRET"]
    language = os.getenv("PHONE_LANGUAGE", "en-IN")
    if not account or account.startswith("<") or len(key) < 32 or key.startswith("<") or language not in HOLD_TEXT:
        raise ValueError("Set account SID, a dedicated random stream secret and en-IN or hi-IN")
    authorization = b"Basic " + base64.b64encode(("vocura:" + key).encode("ascii"))
    api_url = os.getenv("PHONE_API_URL", "http://api:8000")
    app = web.Application(client_max_size=16384)
    # One gateway per number. Reserve before any await and reject recently closed calls too.
    # One authenticated start consumes both identifiers. Persist only digests,
    # including across gateway restarts. Never put the caller number on disk.
    ledger = sqlite3.connect(os.getenv("EXOTEL_REPLAY_PATH",":memory:"),timeout=1)
    ledger.execute("CREATE TABLE IF NOT EXISTS starts (digest TEXT PRIMARY KEY, expires INTEGER)")
    def reserve(call, stream):
        now = int(time.time())
        try:
            with ledger:
                ledger.execute("DELETE FROM starts WHERE expires<=?",(now,))
                for kind,value in (("call",call),("stream",stream)):
                    digest=hashlib.sha256(f"{account}:{kind}:{value}".encode()).hexdigest()
                    ledger.execute("INSERT INTO starts VALUES (?,?)",(digest,now+86400))
        except sqlite3.IntegrityError:
            raise ValueError("Repeated start") from None
    cleanups = set()

    from phone_lifecycle import lifecycle
    api,end=lifecycle()

    async def drain(app):
        await asyncio.gather(*cleanups, return_exceptions=True)
        ledger.close()

    app.on_cleanup.append(drain)

    async def handle(ws, sid, caller):
        try:
            status, admission = await api("/api/calls", {"channel": "phone", "language": language, "caller": caller})
        except (ClientError, TimeoutError, OSError, ValueError):
            status = 503
        if status != 200 or not admission.get("call") or not admission.get("close_secret"):
            await announce(ws, sid, language, (BUSY_TEXT if status == 429 else LOST_TEXT)[language])
            return
        try:
            if (admission.get("queued") and not {"position", "minutes"} <= admission.keys()
                    or not admission.get("queued") and not admission.get("token")):
                await announce(ws, sid, language, LOST_TEXT[language])
                return
            if admission.get("queued") and not await wait_in_line(ws, sid, language, caller, admission, api):
                return
            admission["language"] = language
            async with asyncio.timeout(900):
                await bridge(ws, sid, admission)
        finally:
            # A peer closing the WebSocket can cancel this handler midway through HTTP cleanup.
            task = asyncio.create_task(end(admission))
            cleanups.add(task)
            task.add_done_callback(cleanups.discard)
            await asyncio.shield(task)

    # Dynamic mode issues a short-lived Basic password bound to the
    # resolver's CallSid. Never accept the long-lived key at WSS in that mode.
    host=os.getenv("EXOTEL_PUBLIC_HOST","")
    if host and not re.fullmatch(r"[a-z0-9.-]+",host):
        raise ValueError("Expected only the public Exotel hostname")
    tickets={}

    async def resolve(request):
        if not secrets.compare_digest(request.headers.get("Authorization", "").encode(), authorization):
            raise web.HTTPForbidden()
        call=request.query.get("CallSid","")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}",call) or len(request.query.getall("CallSid"))!=1:
            raise web.HTTPBadRequest()
        now=time.monotonic()
        for digest,(_,expires) in list(tickets.items()):
            if expires<=now:
                tickets.pop(digest)
        if len(tickets)>=512:
            raise web.HTTPTooManyRequests()
        password=secrets.token_urlsafe(32)
        header=b"Basic "+base64.b64encode(("vocura:"+password).encode())
        tickets[hashlib.sha256(header).digest()]=(call,now+60)
        return web.json_response({"url":f"wss://vocura:{password}@{host}/phone/media"},
                                 headers={"Cache-Control":"no-store"})

    async def media(request):
        provided=request.headers.get("Authorization","").encode()
        if host:
            expected,expires=tickets.pop(hashlib.sha256(provided).digest(),(None,0))
            if expected is None or time.monotonic()>=expires:
                raise web.HTTPForbidden()
        elif not secrets.compare_digest(provided, authorization):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20, autoclose=False)
        await ws.prepare(request)
        try:
            async with asyncio.timeout(10):
                if (await ws.receive_json()).get("event") != "connected":
                    raise ValueError("Missing connection event")
                sid, call, caller = parse_start(await ws.receive_json(), account)
            if host and call!=expected:
                raise ValueError("Call does not match admission")
            reserve(call,sid)
            await handle(ws,sid,caller)
        except (ValueError, KeyError, TypeError, AttributeError, binascii.Error, TimeoutError):
            await ws.close(code=1008)
        except (ConnectionError,RuntimeError,rtc.ConnectError):
            await ws.close(code=1011)
        finally:
            await ws.close()
        return ws

    async def health(request):
        try:
            ledger.execute("SELECT 1")
            async with ClientSession(timeout=ClientTimeout(total=3)) as client:
                async with client.get(api_url+"/api/health",allow_redirects=False) as response:
                    ready=response.status==200
        except (ClientError,TimeoutError,sqlite3.Error):
            ready=False
        return web.json_response({"api":ready,"dropped":dropped_frames},status=200 if ready else 503)

    app.router.add_get("/health",health)
    if host:
        app.router.add_get("/phone/resolve",resolve,allow_head=False)
    app.router.add_get("/phone/media", media)
    return app


if __name__ == "__main__":
    web.run_app(application(), port=8090, access_log=None)
