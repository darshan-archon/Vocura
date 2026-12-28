"""Exercise Exotel bridge media routing with synthetic RTC frames and a local websocket double."""
import asyncio
import base64
import exotel as phone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from livekit import rtc


class PhoneSupervisionTests(IsolatedAsyncioTestCase):
    async def test_observer_notice_and_consultation_audio(self):
        call = str(uuid4())
        handlers = {}
        room = AsyncMock()
        room.on = lambda name: lambda handler: handlers.setdefault(name,handler)
        agent = rtc.ParticipantKind.PARTICIPANT_KIND_AGENT
        other = rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD
        received = []
        class Socket:
            closed = False
            async def send_json(self,message):
                received.append(message)
            async def __aiter__(self):
                for kind in (other, agent):
                    handlers["data_received"](SimpleNamespace(topic="vocura.phone.playback", data=b"clear",
                                                              participant=SimpleNamespace(kind=kind)))
                    await asyncio.sleep(0)
                self_test.assertEqual(received, [{"event": "clear", "stream_sid": "test"}])
                received.clear()
                for name,identity,kind in (
                    ("agent","agent-demo",agent), ("observer",f"listen-{uuid4()}-{call}",other),
                    ("consult",f"join-{uuid4()}-{call}",other), ("wrong-room",f"join-{uuid4()}-{uuid4()}",other),
                    ("staff","staff-desk-"+call,other)):
                    person = SimpleNamespace(identity=identity,kind=kind)
                    handlers["participant_connected"](person)
                    handlers["track_subscribed"](SimpleNamespace(kind=rtc.TrackKind.KIND_AUDIO,sid=name),
                                                 SimpleNamespace(muted=False),person)
                    await asyncio.sleep(0)
                yield SimpleNamespace(type=phone.WSMsgType.TEXT,json=lambda:{"event":"stop","stream_sid":"test"})
        async def stream(track,**kwargs):
            yield SimpleNamespace(frame=SimpleNamespace(data=track.sid.encode().ljust(3200,b"\0")))
        self_test = self
        with patch.dict("os.environ",LIVEKIT_URL="ws://local.invalid"),patch.object(rtc,"Room",return_value=room),patch.object(
                rtc,"AudioSource",return_value=AsyncMock()),patch.object(rtc,"LocalAudioTrack",Mock()),patch.object(rtc,"AudioStream",stream):
            await phone.bridge(Socket(),"test",{"call":call,"token":"synthetic"})
        payloads = [base64.b64decode(message["media"]["payload"]) for message in received if message["event"]=="media"]
        self.assertTrue(all(len(p)==3200 for p in payloads))
        self.assertEqual([p.rstrip(b"\0") for p in payloads if p[:1] != b"\0"],[b"agent",b"consult",b"staff"])
        self.assertEqual(sum(p[:1]==b"\0" for p in payloads),3)
        self.assertEqual(sum(message["event"]=="clear" for message in received),1)
