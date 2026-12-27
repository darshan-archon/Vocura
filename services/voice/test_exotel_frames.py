"""No rooms, inference or carrier. Each marker stands for one direction of PCM."""
import asyncio
import base64
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import exotel as phone
from livekit import rtc


class Frames(IsolatedAsyncioTestCase):
    async def exercise(self, lost):
        call = str(uuid4())
        handlers, sent, queues = {}, [], {}
        room, source = AsyncMock(), AsyncMock()
        room.on = lambda name: lambda func: handlers.setdefault(name, func)
        agent = NS(identity="agent", kind=rtc.ParticipantKind.PARTICIPANT_KIND_AGENT)
        staff = NS(identity="staff-desk-"+call, kind=rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD)

        async def stream(track, **kw):
            while (data := await queues[track.sid].get()) is not None:
                yield NS(frame=NS(data=data))

        def subscribe(person):
            queues[person.identity] = asyncio.Queue()
            handlers["track_subscribed"](NS(kind=rtc.TrackKind.KIND_AUDIO, sid=person.identity),
                                         NS(muted=False), person)

        async def frames(person, marker, count):
            for _ in range(count):
                queues[person.identity].put_nowait(marker * 320)
            for _ in range(4):
                await asyncio.sleep(0)

        def packet(event, payload=None):
            return NS(type=phone.WSMsgType.TEXT, json=lambda: {
                "stream_sid":"s", "event":event, "media":{"payload":payload}})

        class Socket:
            closed = False
            async def send_json(self, msg):
                sent.append("clear" if msg["event"] == "clear" else base64.b64decode(msg["media"]["payload"]))

            async def __aiter__(self):
                subscribe(agent)
                await frames(agent, b"G", 10)  # greeting
                await frames(agent, b"X", 4)
                handlers["data_received"](NS(topic="vocura.phone.playback",data=b"clear",participant=agent))
                await asyncio.sleep(0)
                for bad in ("", "%%%", None, base64.b64encode(bytes(321)).decode()):
                    yield packet("media", bad)
                yield packet("media", base64.b64encode(b"B"*640).decode())  # booking question
                await frames(agent, b"O", 10)  # offer
                await frames(agent, b"X", 4)
                subscribe(staff)
                await frames(staff, b"S", 10)
                await frames(agent, b"X", 10)
                yield packet("media", base64.b64encode(b"R"*3200).decode())  # patient to staff
                if lost:
                    yield NS(type=phone.WSMsgType.CLOSED)
                else:
                    yield packet("stop")

        before = phone.dropped_frames
        with patch.dict("os.environ",LIVEKIT_URL="ws://local.invalid"), patch.object(
                rtc,"Room",return_value=room), patch.object(rtc,"AudioSource",return_value=source), patch.object(
                rtc,"LocalAudioTrack",Mock()), patch.object(rtc,"AudioStream",stream):
            await phone.bridge(Socket(),"s",{"call":call,"token":"synthetic"})
        self.assertEqual(phone.dropped_frames - before, 4)
        self.assertEqual(sent, [b"G"*3200, "clear", b"O"*3200, "clear", b"S"*3200])
        self.assertEqual(b"".join(bytes(c.args[0].data) for c in source.capture_frame.await_args_list),
                         b"B"*640 + b"R"*3200)
        room.disconnect.assert_awaited_once()
        source.aclose.assert_awaited_once()

    async def test_simultaneous_separate_bridges(self):
        from livekit import rtc
        rooms,sources=[],[]
        def room():
            instance=AsyncMock()
            instance.on=lambda name: lambda fn: fn
            rooms.append(instance)
            return instance
        def source(*args,**kwargs):
            sources.append(AsyncMock())
            return sources[-1]
        class Socket:
            def __init__(self,sid):
                self.sid=sid
            async def __aiter__(self):
                await asyncio.sleep(0)
                for sid in (self.sid,"wrong"):
                    yield NS(type=phone.WSMsgType.TEXT,json=lambda:dict(event="media",stream_sid=sid,
                        media={"payload":base64.b64encode(self.sid.encode()*320).decode()}))
        with patch.dict("os.environ",LIVEKIT_URL="ws://local.invalid"), patch.object(
                rtc,"Room",room),patch.object(rtc,"AudioSource",source),patch.object(rtc,"LocalAudioTrack",Mock()):
            await asyncio.gather(*(phone.bridge(Socket(s),s,{"call":str(uuid4()),"token":s}) for s in "ABC"))
        self.assertEqual(len(rooms),3)
        for i,s in enumerate("ABC"):
            rooms[i].connect.assert_awaited_once_with("ws://local.invalid",s)
            sources[i].capture_frame.assert_awaited_once()
            self.assertEqual(bytes(sources[i].capture_frame.await_args.args[0].data),s.encode()*320)
            sources[i].aclose.assert_awaited_once()

    async def test_hangup(self):
        await self.exercise(False)

    async def test_lost_connection(self):
        await self.exercise(True)
