"""A phone caller who finds every line busy is held, can ask for a call back or say it is urgent, and leaves the line
when they hang up (phone.application). Runs against a stand-in Vocura API; no phone network is used."""
import base64
import hashlib
import hmac
import os
import unittest
from unittest.mock import AsyncMock, patch
from xml.etree import ElementTree as ET

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import phone

ORIGIN = "https://phone.example.test"
KEY = "test-carrier-key"


def signature(url, fields):
    value = url + "".join(k + fields[k] for k in sorted(fields))
    return {"X-Twilio-Signature": base64.b64encode(hmac.digest(KEY.encode(), value.encode(), hashlib.sha1)).decode()}


class StandInApi:
    def __init__(self):
        self.seen = []
        self.calls_status = 200
        self.wait_answers = []
        self.urgent_answers = []

    def app(self):
        app = web.Application()

        async def handle(request):
            body = await request.json()
            self.seen.append((request.path, body))
            path = request.path
            if path == "/api/calls":
                if self.calls_status != 200:
                    return web.json_response({"detail": "busy"}, status=self.calls_status)
                return web.json_response({"call": "c1", "close_secret": "s1", "queued": True, "position": 2, "minutes": 3})
            if path.endswith("/wait"):
                return web.json_response(self.wait_answers.pop(0))
            if path.endswith("/callback"):
                return web.json_response({"callback": 7, "message": "We will call you back on this number. "
                                                                    "If this is an emergency, hang up and dial 112 now."})
            if path.endswith("/urgent"):
                if self.urgent_answers:
                    status, data = self.urgent_answers.pop(0)
                    return web.json_response(data, status=status)
                return web.json_response({"waiting": True, "position": 1, "minutes": 1, "message": "112"})
            if path.endswith("/end"):
                return web.json_response({"ended": True})
            return web.json_response({}, status=404)

        app.router.add_post("/{tail:.*}", handle)
        return app


class PhoneHoldTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.api = StandInApi()
        self.api_server = TestServer(self.api.app())
        await self.api_server.start_server()
        self.enterContext(patch.dict(os.environ, PHONE_PUBLIC_ORIGIN=ORIGIN, TWILIO_AUTH_TOKEN=KEY, SERVICE_TOKEN=KEY,
                                     PHONE_API_URL=str(self.api_server.make_url("")).rstrip("/"), PHONE_LANGUAGE="en-IN"))
        self.carrier = TestClient(TestServer(phone.application()))
        await self.carrier.start_server()

    async def asyncTearDown(self):
        await self.carrier.close()
        await self.api_server.close()

    async def post(self, path, fields):
        response = await self.carrier.post(path, data=fields, headers=signature(ORIGIN + path, fields))
        self.assertEqual(response.status, 200 if path != "/phone/status" else 204)
        return ET.fromstring(await response.text()) if path != "/phone/status" else None

    async def incoming(self, sid="CA1"):
        return await self.post("/phone/incoming", {"CallSid": sid, "Direction": "inbound", "From": "+919876543210"})

    async def test_a_busy_line_holds_the_caller_and_connects_them_when_a_line_frees(self):
        held = await self.incoming()
        said = held.find("./Gather/Say").text
        self.assertIn("number 2 in line", said)
        self.assertIn("112", said)
        self.assertEqual(held.find("./Redirect").text, ORIGIN + "/phone/hold")
        self.assertEqual(self.api.seen[0][1]["caller"], "+919876543210")
        self.api.wait_answers = [{"waiting": True, "position": 1, "minutes": 1}, {"admitted": True, "token": "t"}]
        again = await self.post("/phone/hold", {"CallSid": "CA1"})
        self.assertIn("number 1 in line", again.find("./Gather/Say").text)
        joined = await self.post("/phone/hold", {"CallSid": "CA1"})
        self.assertIsNotNone(joined.find("./Connect/Stream/Parameter").attrib["value"])

    async def test_held_caller_passes_the_admission_grant_to_media(self):
        for digit in ("", "9"):
            sid = "CA1"
            await self.incoming()
            answer = {"admitted": True, "token": "fixture-grant"}
            self.api.wait_answers = [answer]
            self.api.urgent_answers = [(200, answer)]
            xml = await self.post("/phone/hold", {"CallSid": sid, "Digits": digit})
            ticket = xml.find("./Connect/Stream/Parameter").attrib["value"]
            with patch("phone.bridge", new_callable=AsyncMock) as bridge:
                ws = await self.carrier.ws_connect("/phone/media", headers=signature(ORIGIN + "/phone/media", {}))
                await ws.send_json({"event":"start", "start":{
                    "streamSid":"stream", "callSid":sid, "customParameters":{"ticket":ticket},
                    "mediaFormat":{"encoding":"audio/x-mulaw","sampleRate":8000,"channels":1}}})
                await ws.receive(timeout=3)
                await ws.close()
                bridge.assert_awaited_once()
                admission = bridge.await_args.args[2]
                self.assertEqual(admission.get("token"), "fixture-grant")
                self.assertEqual(admission["call"], "c1")

    async def test_unconfirmed_urgent_keypress_survives_the_next_hold_loop(self):
        await self.incoming()
        self.api.urgent_answers = [(503, {}), (200, []), (200, {"waiting":True})]
        for digit in ("9", "", ""):
            reply = await self.post("/phone/hold", {"CallSid":"CA1", "Digits":digit})
            words = reply.find("./Say").text
            self.assertIn("112", words)
            self.assertEqual("could not confirm" in words, bool(self.api.urgent_answers))
            self.assertIsNotNone(reply.find("./Redirect"))
        self.assertEqual([url.split("/")[-1] for url, _ in self.api.seen], ["calls","urgent","urgent","urgent"])

    async def test_missing_grant_keeps_caller_out_of_broken_media(self):
        await self.incoming()
        self.api.wait_answers = [{"admitted":True}, {"admitted":True,"token":"fixture-grant"}]
        reply = await self.post("/phone/hold", {"CallSid":"CA1"})
        self.assertIsNone(reply.find("./Connect"))
        self.assertIsNotNone(reply.find("./Redirect"))
        retry = await self.post("/phone/hold", {"CallSid":"CA1"})
        self.assertIsNotNone(retry.find("./Connect"))

    async def test_pressing_1_asks_for_a_call_back_and_ends_the_call(self):
        await self.incoming()
        answer = await self.post("/phone/hold", {"CallSid": "CA1", "Digits": "1", "From": "+919876543210"})
        self.assertIn("call you back", answer.find("./Say").text)
        self.assertIsNotNone(answer.find("./Hangup"))
        self.assertEqual(self.api.seen[-1], ("/api/calls/c1/callback", {"secret": "s1", "phone": "+919876543210"}))

    async def test_pressing_9_says_112_and_requests_priority(self):
        await self.incoming()
        answer = await self.post("/phone/hold", {"CallSid": "CA1", "Digits": "9"})
        self.assertIn("112", answer.find("./Say").text)
        self.assertEqual(answer.find("./Redirect").text, ORIGIN + "/phone/hold")
        self.assertEqual(self.api.seen[-1][0], "/api/calls/c1/urgent")

    async def test_hanging_up_on_hold_leaves_the_line_at_once(self):
        await self.incoming()
        await self.post("/phone/status", {"CallSid": "CA1", "CallStatus": "completed"})
        self.assertEqual(self.api.seen[-1], ("/api/calls/c1/end", {"secret": "s1"}))

    async def test_a_full_line_is_told_to_call_again_or_dial_112(self):
        self.api.calls_status = 429
        answer = await self.incoming()
        self.assertIn("112", answer.find("./Say").text)
        self.assertIsNotNone(answer.find("./Hangup"))

    async def test_retried_ring_and_duplicate_disconnect_do_not_double_admit_or_close(self):
        await self.incoming()
        duplicate = await self.incoming()
        self.assertIn("number 2 in line",duplicate.find("./Gather/Say").text)
        fields = {"CallSid":"CA1","CallStatus":"completed"}
        for _ in range(2):
            await self.post("/phone/status",fields)
        self.assertEqual([path for path,_ in self.api.seen],["/api/calls","/api/calls/c1/end"])

    async def test_unauthorized_disconnect_leaves_caller_on_hold(self):
        await self.incoming()
        response = await self.carrier.post("/phone/status",data={"CallSid":"CA1","CallStatus":"completed"})
        self.assertEqual(response.status,403)
        self.api.wait_answers = [{"waiting":True,"position":1,"minutes":1}]
        held = await self.post("/phone/hold",{"CallSid":"CA1"})
        self.assertIn("number 1 in line",held.find("./Gather/Say").text)
        self.assertFalse(any(path.endswith("/end") for path,_ in self.api.seen))

    async def test_unsigned_requests_are_refused(self):
        response = await self.carrier.post("/phone/hold", data={"CallSid": "CA1", "Digits": "1"})
        self.assertEqual(response.status, 403)
