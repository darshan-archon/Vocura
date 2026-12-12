import asyncio
import unittest

import httpx

from outcome import FALLBACK, recovered_reply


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


if __name__ == "__main__":
    unittest.main()
