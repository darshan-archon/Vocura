"""Exercise Twilio bridge media routing with synthetic RTC frames and a local websocket double."""
import asyncio
import base64
import importlib
import sys
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from livekit import rtc


class PhoneSupervisionTests(IsolatedAsyncioTestCase):
    async def test_observer_notice_and_consultation_audio(self):
        # The deployment image uses Python 3.12 audioop. This test verifies routing, not the codec.
        with patch.dict(sys.modules,audioop=SimpleNamespace(lin2ulaw=lambda data,width:data)):
            phone = importlib.import_module("phone")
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
                for name,identity,kind in (
                    ("agent","agent-demo",agent), ("observer",f"listen-{uuid4()}-{call}",other),
                    ("consult",f"join-{uuid4()}-{call}",other), ("wrong-room",f"join-{uuid4()}-{uuid4()}",other),
                    ("staff","staff-nurse-"+call,other)):
                    person = SimpleNamespace(identity=identity,kind=kind)
                    handlers["participant_connected"](person)
                    handlers["track_subscribed"](SimpleNamespace(kind=rtc.TrackKind.KIND_AUDIO,sid=name),
                                                 SimpleNamespace(muted=False),person)
                    await asyncio.sleep(0)
                yield SimpleNamespace(type=phone.WSMsgType.TEXT,json=lambda:{"event":"stop","streamSid":"test"})
        async def stream(track,**kwargs):
            yield SimpleNamespace(frame=SimpleNamespace(data=track.sid.encode()))
        with patch.dict("os.environ",LIVEKIT_URL="ws://local.invalid"),patch.object(rtc,"Room",return_value=room),patch.object(
                rtc,"AudioSource",return_value=AsyncMock()),patch.object(rtc,"LocalAudioTrack",Mock()),patch.object(rtc,"AudioStream",stream),patch.object(
                phone,"audioop",SimpleNamespace(lin2ulaw=lambda data,width:data)):
            await phone.bridge(Socket(),"test",{"call":call,"token":"synthetic"})
        payloads = [base64.b64decode(message["media"]["payload"]) for message in received if message["event"]=="media"]
        self.assertEqual([p for p in payloads if len(p)<32],[b"agent",b"consult",b"staff"])
        self.assertEqual(sum(len(p)==2400 for p in payloads),3)
        self.assertEqual(sum(message["event"]=="clear" for message in received),1)
