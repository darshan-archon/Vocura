import asyncio
import unittest

import httpx

from unittest.mock import patch

from outcome import FALLBACK, deliver_turn, recovered_reply


def recover(handler, hindi=False):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await recovered_reply(client, "call-1", "turn-1", {"X-Service-Token": "t"}, hindi)
    return asyncio.run(run())


class RecoveredReplyTests(unittest.TestCase):
    def test_asks_the_outcome_endpoint_for_this_turn_and_speaks_its_reply(self):
        seen = []

        def handler(request):
            seen.append((request.url.path, request.url.params["turn_id"], request.headers["X-Service-Token"]))
            return httpx.Response(200, json={"status": "succeeded", "reply": "Your reference is V-1."})
        self.assertEqual(recover(handler), "Your reference is V-1.")
        self.assertEqual(seen, [("/internal/calls/call-1/outcome", "turn-1", "t")])

    def test_unconfirmed_replies_from_the_api_are_spoken_as_is(self):
        reply = "I could not confirm the outcome of that request."
        self.assertEqual(recover(lambda r: httpx.Response(200, json={"status": "unknown", "reply": reply})), reply)

    def test_unreachable_or_malformed_api_falls_back_in_the_callers_language(self):
        for handler in (lambda r: httpx.Response(503), lambda r: httpx.Response(200, json={}),
                        lambda r: httpx.Response(200, text="not json")):
            self.assertEqual(recover(handler), FALLBACK[0])
            self.assertEqual(recover(handler, True), FALLBACK[1])

    def test_connection_failure_falls_back(self):
        def handler(request):
            raise httpx.ConnectError("down")
        self.assertEqual(recover(handler), FALLBACK[0])



class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    body = {"call_id": "call-1", "turn_id": "turn-1", "text": "confirm"}

    async def deliver(self, handler, hindi=False, interrupted=lambda: False):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await deliver_turn(client, self.body, {"X-Service-Token": "fixture"}, hindi, interrupted)

    async def test_transient_connection_failure_keeps_the_same_id(self):
        requests = []

        def handler(request):
            requests.append(request.content)
            if len(requests) == 1:
                raise httpx.ConnectError("unavailable")
            return httpx.Response(200, json={"reply": "number?", "awaiting_digits": True})

        self.assertEqual(await self.deliver(handler), ("number?", True))
        self.assertEqual(requests, [requests[0]] * 2)
        self.assertIn(b"turn-1", requests[0])

    async def test_conflicts_and_definitive_rejections_never_lookup_another_reply(self):
        for status in (403, 404, 409, 422, 429):
            methods = []

            def handler(request):
                methods.append(request.method)
                return httpx.Response(status)

            with self.assertLogs(level="WARNING"):
                self.assertEqual(await self.deliver(handler, True), (FALLBACK[1], None))
            self.assertEqual(methods, ["POST"])

    async def test_ambiguous_success_or_read_failure_uses_only_original_outcome(self):
        for failure in ("timeout", "missing", "malformed", "unconfirmed"):
            methods = []

            def handler(request):
                methods.append(request.method)
                if request.method == "GET":
                    self.assertEqual(request.url.params["turn_id"], "turn-1")
                    return httpx.Response(200, json={"status": "succeeded", "reply": "committed"})
                if failure == "timeout":
                    raise httpx.ReadTimeout("provider unavailable")
                if failure == "unconfirmed":
                    return httpx.Response(503)
                if failure == "missing":
                    return httpx.Response(200, json={"reply": []})
                return httpx.Response(200, text="broken")

            with self.assertLogs(level="WARNING"):
                self.assertEqual(await self.deliver(handler), ("committed", None))
            self.assertEqual(methods, ["POST", "GET"])

    async def test_invalid_outcome_does_not_speak_untrusted_data(self):
        for malformed in ([], {"reply": "wrong"}, {"status": "none", "reply": None}):
            def handler(request):
                return httpx.Response(503) if request.method == "POST" else httpx.Response(200, json=malformed)
            with self.assertLogs(level="WARNING"):
                self.assertEqual(await self.deliver(handler), (FALLBACK[0], None))

    async def test_deadlines_bound_both_stages(self):
        methods = []

        async def handler(request):
            methods.append(request.method)
            await asyncio.Event().wait()

        with patch("outcome.TURN_SECONDS", 0.02), patch("outcome.LOOKUP_SECONDS", 0.02), self.assertLogs(level="WARNING"):
            self.assertEqual(await asyncio.wait_for(self.deliver(handler), 2), (FALLBACK[0], None))
        self.assertEqual(methods, ["POST", "GET"])

    async def test_lost_response_restores_controls_only_for_committed_turn(self):
        for status, taken in (("none", False), ("pending", False), ("none", True)):
            controls, requests = [], []
            def handler(request):
                requests.append(request.method)
                if request.method == "POST":
                    raise httpx.ReadError("reply dropped")
                self.assertEqual(request.url.params["voice"], "true")
                self.assertEqual(request.url.params["owner_epoch"], "7")
                return httpx.Response(200, json={"status":status, "reply":"question", "language":"hi-IN",
                                                 "pending_offer":True,"triage":False,"awaiting_digits":False})
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with self.assertLogs(level="WARNING"):
                    result = await deliver_turn(client, {**self.body, "bilingual":True, "owner_epoch":7}, {}, False,
                                                lambda: taken and "GET" in requests, controls.append)
            self.assertEqual(requests, ["POST","GET"])
            self.assertEqual(result, ("", None) if taken else ("question", False if status=="none" else None))
            if taken or status == "pending":
                self.assertFalse(controls)
            else:
                self.assertEqual(controls[0]["language"],"hi-IN")
                self.assertTrue(controls[0]["pending_offer"])

    async def test_cancelled_delivery_does_not_retry(self):
        started = asyncio.Event()
        methods = []

        async def handler(request):
            methods.append(request.method)
            started.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(self.deliver(handler))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(methods, ["POST"])


if __name__ == "__main__":
    unittest.main()
