import asyncio
import json
import unittest
from unittest.mock import patch

from aiohttp import web

from engine import control_client
from engine.control_client import CLOSED, REPLACED, Control, Ended, dialer
from engine.session import Session
from test_engine_playback import CALL, Voice, settle

FREE = {"phase": None, "status": None, "language": "en-IN", "cloudAllowed": True}
STAFF = {"phase": "connected", "status": "Staff joined"}


def message(kind, revision, epoch=1, **fields):
    return json.dumps({"type": kind, "revision": revision, "epoch": epoch, **fields})


def snapshot(revision, epoch=1, id=0, **facts):
    return message("snapshot", revision, epoch, id=id, state={**FREE, **facts})


def delta(after, revision, epoch=1, **facts):
    return message("delta", revision, epoch, after=after, state=facts)


class Link:
    """One connection. The test plays the server through `inbox`; an exception in it ends the connection."""

    def __init__(self):
        self.inbox, self.sent, self.closed = asyncio.Queue(), [], False

    async def receive(self):
        item = await self.inbox.get()
        if isinstance(item, Exception):
            raise item
        return item

    async def send(self, text):
        self.sent.append(json.loads(text))

    async def close(self):
        self.closed = True


class ControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.links, self.asked, self.applied, self.calls, self.pauses = [], [], [], [], []
        self.refuse = 0
        self.control = Control(self.dial, lambda *seen: self.applied.append(seen), lambda: self.calls.append("lost"),
                               lambda: self.calls.append("replaced"), started=1_800_000_000_000, pause=self.pause, jitter=lambda: 1.0)
        self.task = asyncio.create_task(self.control.run())
        self.addAsyncCleanup(self.stop)
        await settle()

    async def stop(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    async def again(self):
        await self.stop()
        await self.asyncSetUp()

    async def dial(self, identity, after):
        self.asked.append((identity, after))
        if self.refuse:
            self.refuse -= 1
            raise OSError("refused")
        self.links.append(Link())
        return self.links[-1]

    async def pause(self, seconds):
        self.pauses.append(seconds)

    async def says(self, *items):
        for item in items:
            self.links[-1].inbox.put_nowait(item)
        await asyncio.sleep(0.02)

    async def test_a_snapshot_is_applied_then_acknowledged(self):
        self.assertFalse(self.control.connected)
        await self.says(snapshot(3))
        self.assertEqual(self.applied, [(FREE, 1, 3)])
        self.assertEqual(self.links[0].sent, [{"type": "ack", "revision": 3}])
        self.assertTrue(self.control.connected)

    async def test_a_delta_changes_only_what_it_names(self):
        await self.says(snapshot(3), delta(3, 4, 2, **STAFF))
        self.assertEqual(self.applied[-1], ({**FREE, **STAFF}, 2, 4))
        self.assertEqual(self.links[0].sent[-1], {"type": "ack", "revision": 4})

    async def test_repeated_and_older_messages_change_nothing(self):
        await self.says(snapshot(3), delta(3, 4, 2, **STAFF))
        before = list(self.applied)
        await self.says(delta(3, 4, 2, **STAFF), delta(2, 3, 2, **FREE), snapshot(3, 2), snapshot(9, epoch=1))
        self.assertEqual(self.applied, before)
        self.assertTrue(self.control.connected)

    async def test_a_gap_asks_for_a_snapshot_and_hands_over_to_the_poll(self):
        for gap in (delta(5, 6, **STAFF), message("heartbeat", 6)):
            with self.subTest(gap=gap):
                await self.again()
                await self.says(snapshot(3), gap)
                self.assertEqual(len(self.applied), 1)
                self.assertEqual(self.links[-1].sent[-1], {"type": "refresh", "id": 0})
                self.assertFalse(self.control.connected)
                await self.says(snapshot(6, **STAFF))
                self.assertEqual(self.applied[-1][2], 6)
                self.assertTrue(self.control.connected)

    async def test_a_newer_poll_makes_the_link_prove_itself_again(self):
        await self.says(snapshot(3))
        self.control.polled({**FREE, "welcome": "Hello"})
        self.assertTrue(self.control.connected)
        self.control.polled({**FREE, **STAFF})  # staff took over, and the push has not arrived
        self.assertFalse(self.control.connected)
        await self.says(delta(3, 4, cloudAllowed=False))  # was on its way before that
        self.assertEqual((len(self.applied), self.links[0].sent[-1]), (1, {"type": "refresh", "id": 1}))
        await self.says(snapshot(4))  # asked for earlier, read before staff took over
        self.assertEqual((len(self.applied), self.control.connected), (1, False))
        await self.says(snapshot(5, 2, id=1, **STAFF))
        self.assertEqual((self.applied[-1], self.control.connected), (({**FREE, **STAFF}, 2, 5), True))

    async def test_the_first_snapshot_may_be_older_than_a_poll_as_well(self):
        self.control.polled({**FREE, **STAFF})
        await self.says(snapshot(3))
        self.assertEqual((self.applied, self.links[0].sent), ([], [{"type": "refresh", "id": 1}]))
        await self.says(snapshot(4, id=1, **STAFF))
        self.assertTrue(self.control.connected)

    async def test_a_new_link_starts_counting_again(self):
        await self.says(snapshot(3))
        self.control.polled({**FREE, **STAFF})
        await self.says(OSError("gone"))
        await self.says(delta(3, 3))
        self.assertEqual(self.links[-1].sent, [{"type": "refresh", "id": 0}])
        await self.says(snapshot(3))
        self.assertTrue(self.control.connected)

    async def test_a_heartbeat_after_a_newer_poll_brings_the_state(self):
        await self.says(snapshot(3))
        self.control.polled({**FREE, **STAFF})
        await self.says(message("heartbeat", 3))
        self.assertEqual(self.links[0].sent[-1], {"type": "refresh", "id": 1})

    async def test_a_lost_link_reports_it_and_resumes_from_the_last_revision(self):
        await self.says(snapshot(3), OSError("gone"))
        self.assertEqual(self.calls, ["lost"])
        self.assertFalse(self.control.connected)
        self.assertTrue(self.links[0].closed)
        self.assertEqual(self.asked, [(self.control.identity, 0), (self.control.identity, 3)])
        self.assertEqual(self.control.identity["X-Worker-Started"], "1800000000000")
        self.assertEqual(len(self.applied), 1)  # nothing is applied by the loss itself
        await self.says(delta(3, 3))
        self.assertTrue(self.control.connected)
        self.assertEqual(self.applied[-1], (FREE, 1, 3))  # confirmed again

    async def test_the_wait_between_tries_grows_and_is_bounded(self):
        self.refuse = 9
        await self.says(OSError("gone"))
        self.assertEqual(self.pauses, [0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 15.0, 15.0, 15.0, 15.0])
        self.assertEqual(self.calls, [])  # it was never connected, so nothing was lost
        await self.says(snapshot(1), OSError("gone"))
        self.assertEqual(self.pauses[-1], 0.5)

    async def test_silence_counts_as_a_lost_link(self):
        with patch.object(control_client, "SILENCE", 0.05):
            await self.again()
            await self.says(snapshot(3))
            await asyncio.sleep(0.2)
        self.assertEqual(self.calls, ["lost"])
        self.assertFalse(self.control.connected)

    async def test_final_ends_are_not_retried(self):
        for code, calls in ((REPLACED, ["replaced"]), (CLOSED, ["lost"])):
            with self.subTest(code=code):
                await self.again()
                await self.says(snapshot(3), Ended(code))
                self.assertTrue(self.task.done())
                self.assertEqual((self.calls, len(self.links), self.control.connected), (calls, 1, False))

    async def test_a_worker_replaced_while_it_was_away_learns_it_before_anything_else(self):
        await self.says(Ended(REPLACED))
        self.assertEqual((self.calls, self.applied, self.task.done()), (["replaced"], [], True))

    async def test_a_broken_message_drops_the_link_without_changing_state(self):
        for bad in ("{", "[]", '{"type":"snapshot"}', message("snapshot", True, state=FREE), message("snapshot", -1, state=FREE),
                    message("snapshot", 4, state=[]), message("other", 4), "x" * 5000):
            with self.subTest(bad=bad[:40]):
                await self.again()
                await self.says(snapshot(3), bad)
                self.assertEqual((len(self.applied), self.control.connected, self.links[0].closed), (1, False, True))

    async def test_a_change_the_worker_could_not_apply_is_not_acknowledged(self):
        def apply(*seen):
            raise ValueError("Inconsistent transfer status")
        self.control.apply = apply
        await self.says(snapshot(3))
        self.assertEqual((self.links[0].sent, self.control.revision, self.control.connected), ([], 0, False))

    async def test_with_the_session_takeover_silences_and_loss_never_unmutes(self):
        voice = Voice()
        session = Session(CALL, voice.synthesize, voice, voice.send)
        self.addAsyncCleanup(session.close)
        session.model_warm()
        session.media_registered()
        self.control.apply = lambda facts, epoch, revision: session.snapshot(epoch, muted=facts["phase"] is not None)
        await self.says(snapshot(1))
        session.say("r1", "Dial 112. Now.", protected=True)
        await settle()
        await self.says(delta(1, 2, 2, **STAFF))
        self.assertEqual(voice.receipts(), ["started", "interrupted"])
        self.assertIsNone(session.say("r2", "Hello."))
        await self.says(OSError("gone"))
        self.assertTrue(session.muted)
        await self.says(delta(2, 3, 3, phase=None, status=None))
        self.assertIsNone(session.say("r3", "An old answer.", epoch=2))
        self.assertTrue(session.say("r4", "I'm back."))


class TransportTests(unittest.IsolatedAsyncioTestCase):
    """The real aiohttp transport against a local server."""

    async def serve(self, handler):
        app = web.Application()
        app.router.add_get("/internal/v2/calls/{call}/control", handler)
        runner = web.AppRunner(app, shutdown_timeout=0.1)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        return "http://127.0.0.1:%d" % runner.addresses[0][1]

    async def test_headers_messages_and_the_close_code(self):
        seen = {}

        async def handler(request):
            seen.update(request.headers)
            socket = web.WebSocketResponse(protocols=[control_client.PROTOCOL])
            await socket.prepare(request)
            await socket.send_str("hello")
            seen["answer"] = (await socket.receive()).data
            await socket.close(code=REPLACED)
            return socket
        link = await dialer(await self.serve(handler), CALL, "secret")({"X-Worker-Lease": "lease", "X-Worker-Started": "5"}, 7)
        self.assertEqual(await link.receive(), "hello")
        await link.send("back")
        with self.assertRaises(Ended) as ended:
            await link.receive()
        await link.close()
        self.assertEqual(ended.exception.code, REPLACED)
        self.assertEqual((seen["X-Service-Token"], seen["X-Worker-Lease"], seen["X-Worker-Started"], seen["X-Control-After"], seen["answer"]),
                         ("secret", "lease", "5", "7", "back"))

    async def test_a_server_that_refuses_or_speaks_another_version_is_no_link(self):
        async def refuse(request):
            raise web.HTTPForbidden

        async def other(request):
            socket = web.WebSocketResponse()
            await socket.prepare(request)
            await socket.receive()
            return socket
        for handler in (refuse, other):
            with self.subTest(handler.__name__):
                dial = dialer(await self.serve(handler), CALL, "secret")
                with self.assertRaises(Exception) as refused:
                    await dial({}, 0)
                self.assertNotIsInstance(refused.exception, AssertionError)


if __name__ == "__main__":
    unittest.main()
