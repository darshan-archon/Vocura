"""Exotel Voicebot WebSocket tests against an HTTP stand-in for the unchanged Vocura API."""
import asyncio
import base64
import os
import shutil
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import exotel as phone


class PhoneHoldTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.seen = []
        self.prompts = []
        self.status = 200
        self.urgent_status = 200
        self.end_status = 200
        self.replies = []
        self.urgent = {"waiting": True, "position": 1, "minutes": 1}

        async def api(request):
            body = await request.json()
            self.seen.append((request.path, body))
            if request.path == "/api/calls":
                if request.headers.get("X-Service-Token") != "internal":
                    raise web.HTTPForbidden()
                return web.json_response({"call": "c1", "close_secret": "secret", "queued": True,
                                          "position": 2, "minutes": 3}, status=self.status)
            if body["secret"] != "secret":
                raise web.HTTPForbidden()
            if request.path.endswith("/wait"):
                return web.json_response(self.replies.pop(0))
            if request.path.endswith("/urgent"):
                return web.json_response(self.urgent, status=self.urgent_status)
            if request.path.endswith("/callback"):
                return web.json_response({"callback": 7, "message": "We will call you back. Dial 112 in an emergency."})
            if request.path.endswith("/end"):
                status, self.end_status = self.end_status, 200
                return web.json_response({"ended": status == 200}, status=status)
            raise web.HTTPNotFound()

        app = web.Application()
        app.router.add_post("/{tail:.*}", api)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        secret = "a" * 40
        self.headers = {"Authorization": "Basic " + base64.b64encode(f"vocura:{secret}".encode()).decode()}
        self.enterContext(patch.dict(os.environ, EXOTEL_ACCOUNT_SID="test", EXOTEL_STREAM_SECRET=secret,
                                     PHONE_API_URL=str(server.make_url("")).rstrip("/"), PHONE_LANGUAGE="en-IN",
                                     SERVICE_TOKEN="internal"))
        self.carrier = TestClient(TestServer(phone.application()))
        await self.carrier.start_server()
        self.addAsyncCleanup(self.carrier.close)
        self.bridge = self.enterContext(patch.object(phone, "bridge", new_callable=AsyncMock))

        def render(text, lang):
            self.prompts.append(text)
            return bytes(320)

        self.enterContext(patch.object(phone, "render", render))

    async def incoming(self, *, account="test", rate="8000", caller="+919876543210"):
        ws = await self.carrier.ws_connect("/phone/media", headers=self.headers)
        await ws.send_json({"event": "connected"})
        await ws.send_json({"event": "start", "stream_sid": "s1", "sequence_number": "1",
                            "start": {"stream_sid": "s1", "call_sid": "ca", "account_sid": account,
                                      "from": caller, "media_format": {"encoding": "base64", "sample_rate": rate}}})
        return ws

    async def heard(self, ws):
        async with asyncio.timeout(3):
            while True:
                msg = await ws.receive_json()
                self.assertEqual(msg["stream_sid"], "s1")
                if msg["event"] == "media":
                    self.assertEqual(len(base64.b64decode(msg["media"]["payload"])), 3200)
                if msg["event"] == "mark":
                    await ws.send_json(msg)
                    return self.prompts[-1]

    async def closed(self, ws, code=1000):
        async with asyncio.timeout(3):
            async for msg in ws:
                pass
        self.assertEqual(ws.close_code, code)

    async def digit(self, ws, key):
        await ws.send_json({"event": "dtmf", "stream_sid": "s1", "dtmf": {"digit": key, "duration": "120"}})

    async def stop(self, ws):
        await ws.send_json({"event": "stop", "stream_sid": "s1", "stop": {"call_sid": "ca"}})
        await self.closed(ws)
        self.assertEqual(self.seen[-1], ("/api/calls/c1/end", {"secret": "secret"}))

    async def test_dynamic_one_use_admission(self):
        from urllib.parse import urlsplit
        with patch.dict(os.environ,EXOTEL_PUBLIC_HOST="calls.example.org"):
            self.carrier=TestClient(TestServer(phone.application()))
        await self.carrier.start_server()
        self.addAsyncCleanup(self.carrier.close)
        root=self.headers
        async def issue(call):
            response=await self.carrier.get("/phone/resolve?CallSid="+call,headers=root)
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            url=urlsplit((await response.json())["url"])
            self.assertEqual((url.scheme,url.hostname,url.path),("wss","calls.example.org","/phone/media"))
            return {"Authorization":"Basic "+base64.b64encode(f"{url.username}:{url.password}".encode()).decode()}
        self.assertEqual((await self.carrier.get("/phone/resolve?CallSid=ca")).status,403)
        self.assertEqual((await self.carrier.get("/phone/media",headers=root)).status,403)
        self.headers=await issue("not-ca")
        ws=await self.incoming()
        await ws.receive()
        self.assertEqual(ws.close_code,1008)
        self.assertFalse(self.seen)
        self.headers=await issue("ca")
        ws=await self.incoming()
        await self.heard(ws)
        self.assertEqual((await self.carrier.get("/phone/media",headers=self.headers)).status,403)
        await ws.close()

    async def test_hold_position_then_admission(self):
        self.replies = [{"waiting": True, "position": 1, "minutes": 1}, {"admitted": True, "token": "room"}]
        with patch.object(phone, "POLL_SECONDS", 0.2):
            ws = await self.incoming()
            self.assertIn("number 2 in line", await self.heard(ws))
            self.assertIn("112", self.prompts[0])
            self.assertIn("number 1 in line", await self.heard(ws))
            await self.closed(ws)
        self.assertEqual(self.seen[0][1], {"channel": "phone", "language": "en-IN", "caller": "+919876543210"})
        self.assertEqual(self.bridge.await_args.args[2]["token"], "room")

    async def test_1_callback_confirmation_and_end(self):
        ws = await self.incoming()
        await self.heard(ws)
        await self.digit(ws, "1")
        self.assertIn("call you back", await self.heard(ws))
        await self.closed(ws)
        self.assertEqual(self.seen[1], ("/api/calls/c1/callback", {"secret": "secret", "phone": "+919876543210"}))
        self.bridge.assert_not_called()

    async def test_missing_caller_id_never_promises_callback(self):
        self.replies = [{"waiting": True, "position": 2, "minutes": 3}]
        ws = await self.incoming(caller="")
        await self.heard(ws)
        await self.digit(ws, "1")
        self.assertIn("cannot call back", await self.heard(ws))
        self.assertTrue(self.seen[1][0].endswith("/wait"))
        await self.stop(ws)

    async def test_9_urgent_wait(self):
        ws = await self.incoming()
        await self.heard(ws)
        await self.digit(ws, "9")
        self.assertIn("112", await self.heard(ws))
        self.assertEqual(self.seen[1][0], "/api/calls/c1/urgent")
        await self.stop(ws)

    async def test_9_reserved_line(self):
        self.urgent = {"admitted": True, "token": "reserved"}
        ws = await self.incoming()
        await self.heard(ws)
        await self.digit(ws, "9")
        await self.closed(ws)
        self.assertEqual(self.bridge.await_args.args[2]["token"], "reserved")

    async def test_urgent_retried_before_callback_after_failed_request(self):
        self.urgent_status = 503
        ws = await self.incoming()
        await self.heard(ws)
        await self.digit(ws, "9")
        self.assertIn("could not confirm", await self.heard(ws))
        self.urgent_status = 200
        self.urgent = {"admitted": True, "token": "reserved"}
        await self.digit(ws, "1")
        await self.closed(ws)
        self.assertEqual([p.rsplit("/", 1)[1] for p, _ in self.seen], ["calls", "urgent", "urgent", "end"])
        self.assertEqual(self.bridge.await_args.args[2]["token"], "reserved")

    async def test_missing_grant_does_not_open_media(self):
        self.replies = [{"admitted": True}, {"admitted": True, "token": "room"}]
        with patch.object(phone, "POLL_SECONDS", .2):
            ws = await self.incoming()
            await self.heard(ws)
            await self.heard(ws)
            self.bridge.assert_not_called()
            await self.closed(ws)
        self.assertEqual(self.bridge.await_args.args[2]["token"], "room")

    async def test_hangup_retries_temporary_failure(self):
        self.end_status = 503
        ws = await self.incoming()
        await self.heard(ws)
        await self.stop(ws)
        self.assertEqual([p for p, _ in self.seen].count("/api/calls/c1/end"), 2)

    async def test_invalid_start_and_malformed_event(self):
        for packet in ([],{"event":"start"},{"event":"connected"}):
            ws=await self.carrier.ws_connect("/phone/media",headers=self.headers)
            await ws.send_json(packet)
            if packet=={"event":"connected"}:
                await ws.send_json({"event":"start","stream_sid":"../x","start":{"stream_sid":"../x",
                    "call_sid":"a","account_sid":"test","media_format":{"encoding":"base64","sample_rate":"8000"}}})
            await self.closed(ws,1008)
        self.assertFalse(self.seen)

    async def test_unavailable_api_never_bridges(self):
        self.status=503
        ws=await self.incoming()
        self.assertEqual(await self.heard(ws),phone.LOST_TEXT["en-IN"])
        await self.closed(ws)
        self.bridge.assert_not_awaited()

    async def test_failed_room_releases_admission(self):
        self.replies=[{"admitted":True,"token":"room"}]
        self.bridge.side_effect=ConnectionError()
        with patch.object(phone,"POLL_SECONDS",.2):
            ws=await self.incoming()
            await self.heard(ws)
            await self.closed(ws,1011)
        self.assertEqual(self.seen[-1][0],"/api/calls/c1/end")

    async def test_busy(self):
        self.status = 429
        ws = await self.incoming()
        self.assertIn("112", await self.heard(ws))
        await self.closed(ws)
        self.assertEqual(len(self.seen), 1)

    async def test_queue_expiry(self):
        self.replies = [{"ended": True}]
        with patch.object(phone, "POLL_SECONDS", 0.2):
            ws = await self.incoming()
            await self.heard(ws)
            self.assertIn("112", await self.heard(ws))
            await self.closed(ws)
        self.bridge.assert_not_called()

    async def test_duplicate_and_replayed_calls(self):
        ws = await self.incoming()
        await self.heard(ws)
        await self.closed(await self.incoming(), 1008)
        await self.stop(ws)
        await self.closed(await self.incoming(), 1008)
        self.assertEqual([p for p, _ in self.seen], ["/api/calls", "/api/calls/c1/end"])

    async def test_wrong_account_rate_or_authorization(self):
        self.assertEqual((await self.carrier.get("/phone/media")).status, 403)
        self.assertEqual((await self.carrier.get("/phone/media", headers={"Authorization": "Basic abc"})).status, 403)
        await self.closed(await self.incoming(account="another"), 1008)
        await self.closed(await self.incoming(rate="16000"), 1008)
        self.assertFalse(self.seen)

    async def test_disconnect_during_hold(self):
        ws = await self.incoming()
        await self.heard(ws)
        await ws.close()
        async with asyncio.timeout(2):
            while len(self.seen) < 2:
                await asyncio.sleep(.01)
        self.assertEqual(self.seen[-1][0], "/api/calls/c1/end")

    async def test_unauthorized_socket_cannot_end_other_call(self):
        ws = await self.incoming()
        await self.heard(ws)
        self.assertEqual((await self.carrier.get("/phone/media")).status, 403)
        self.assertEqual(len(self.seen), 1)
        await self.stop(ws)


@unittest.skipUnless(shutil.which("espeak-ng"), "Use Dockerfile.phone for local announcements")
class AnnouncementTests(unittest.TestCase):
    def test_both_languages_generate_nonempty_pcm(self):
        for language in ("hi-IN", "en-IN"):
            for prompt in (phone.HOLD_TEXT, phone.URGENT_TEXT, phone.BUSY_TEXT, phone.LOST_TEXT, phone.GOODBYE):
                pcm = phone.render(prompt[language].format(position=2, minutes=3), language)
                self.assertEqual(len(pcm) % 320, 0)
                self.assertTrue(any(pcm))
                self.assertGreater(len(pcm), 8000)
                self.assertLess(len(pcm), phone.POLL_SECONDS * 16000)
