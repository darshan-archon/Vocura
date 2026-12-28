"""worker.py with the control link (V2S_CONTROL_PUSH=1)."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from uuid import uuid4

import httpx
from livekit.agents import StopResponse

import worker
from engine.control_client import Control
# These describe the phrase player and the pushed control link (engine/) wired into the worker. The merged worker plays
# speech its own way, so they are skipped until it is wired in again. engine/ itself is tested by the test_engine_ files.
WIRED = hasattr(worker, "PLAYBACK")
if WIRED:
    from test_takeover_media import captions, handle, ready, sleep, spoken
from worker import Receptionist

OPEN = {"phase": None, "status": None, "language": "en-IN", "awaiting_digits": False, "cloudAllowed": True}
STAFF = {**OPEN, "phase": "checking_audio", "status": "Joining", "cloudAllowed": False}


@unittest.skipUnless(WIRED, "engine/ is not wired into worker.py")
class PushedControlTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.room = SimpleNamespace(name=str(uuid4()), remote_participants={})
        self.agent = Receptionist(self.room, "en-IN", Mock())
        self.session = Mock()
        self.enterContext(patch.object(Receptionist, "session", new_callable=PropertyMock, return_value=self.session))
        self.enterContext(patch.dict("os.environ", SERVICE_TOKEN="test"))
        ready(self.agent, self.session)
        self.staff = next(status for status in worker.TRANSFER_STATES["checking_audio"])
        self.agent.control = Control(None, None, None, None, started=5)

    def push(self, facts, epoch, revision):
        self.agent.control_changed(facts, epoch, revision)
        self.agent.control.__dict__.update(connected=True, revision=revision, facts=facts)

    def taken_over(self):
        return {**STAFF, "status": self.staff}

    async def test_a_pushed_takeover_silences_at_once_and_the_hand_back_lets_the_receptionist_speak(self):
        self.push(OPEN, 1, 1)
        self.assertEqual((self.agent.v2.epoch, self.agent.transfer_known, self.agent.human_in_control()), (1, True, False))
        self.push(self.taken_over(), 2, 3)
        self.assertTrue(self.agent.v2.muted and self.agent.media_paused)
        self.assertIsNone(self.agent.v2.say("late", "Your appointment is"))
        self.push(OPEN, 3, 6)
        await spoken(self.agent)
        self.assertEqual((self.agent.v2.epoch, self.agent.v2.muted, captions(self.session)),
                         (3, False, ["Thank you for waiting. I'm back with you."]))

    async def test_the_first_state_does_not_cut_the_greeting(self):
        speech = asyncio.Event()
        self.session.say.return_value = SimpleNamespace(interrupted=False, chat_items=[], wait_for_playout=speech.wait)
        said = self.agent.v2.say("greeting", "Hello.")
        await sleep(0.05)
        self.push(OPEN, 1, 1)
        self.assertTrue(self.agent.v2.playback.busy)
        speech.set()
        await spoken(self.agent)
        self.assertEqual(said.status, "completed")

    async def talking(self):
        self.push(OPEN, 1, 1)
        self.session.say.return_value = SimpleNamespace(interrupted=False, chat_items=[], wait_for_playout=asyncio.Event().wait)
        self.agent.v2.say("answer", "The clinic opens at nine.")
        await sleep(0.05)
        self.assertTrue(self.agent.v2.playback.busy)

    async def test_a_takeover_that_is_over_does_not_cut_what_is_being_said(self):
        await self.talking()
        self.push(OPEN, 3, 6)  # staff came and went while the link was down
        self.assertEqual((self.agent.v2.playback.busy, self.agent.v2.epoch, self.agent.v2.muted), (True, 3, False))

    async def test_staff_who_own_the_call_after_an_outage_cut_it(self):
        await self.talking()
        self.push(self.taken_over(), 2, 6)
        self.assertEqual((self.agent.v2.playback.busy, self.agent.v2.epoch, self.agent.v2.muted), (False, 2, True))

    async def test_an_older_epoch_cannot_unmute(self):
        self.push(self.taken_over(), 2, 3)
        self.assertFalse(self.agent.v2.snapshot(1))
        self.assertTrue(self.agent.v2.muted)

    async def test_losing_the_link_only_closes_the_cloud_gate(self):
        self.push(self.taken_over(), 2, 3)
        self.agent.control_lost()
        self.assertTrue(self.agent.v2.muted and self.agent.media_paused)
        self.assertFalse(self.agent.transfer_known)

    async def test_a_replaced_worker_never_speaks_or_listens_again(self):
        self.push(OPEN, 1, 1)
        leave = Mock()
        self.agent.monitor_task = asyncio.create_task(sleep(60))
        self.agent.control_replaced(leave)
        await asyncio.gather(self.agent.monitor_task, return_exceptions=True)
        self.assertTrue(self.agent.monitor_task.cancelled())
        self.agent.update_transfer(None)  # what a poll that was already answered would do
        self.assertIsNone(self.agent.prompt("Hello"))
        self.assertIsNone(self.agent.prompt("Staff left", notice=True))
        with self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="yes"))
        self.session.say.assert_not_called()
        leave.assert_called_once_with()

    async def test_the_lease_goes_with_every_turn_and_receipt(self):
        with patch("worker.deliver_turn", return_value=("Fine", False)) as deliver:
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="hello", metrics={}))
        self.assertEqual(deliver.call_args.args[2], {"X-Service-Token": "test", **self.agent.control.identity})
        self.agent.control = None
        self.assertEqual(self.agent.service_headers(), {"X-Service-Token": "test"})

    async def run_monitor(self, answers, ticks):
        """Run the loop over `answers` (states or functions that make one). -> how often the API was asked."""
        answers, count = list(answers), 0

        async def get(*_, **__):
            nonlocal count
            count += 1
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            return httpx.Response(200, json=answer() if callable(answer) else answer, request=httpx.Request("GET", "http://api"))

        async def pause(_):
            nonlocal ticks
            ticks -= 1
            if ticks < 0:
                raise asyncio.CancelledError
            await sleep(0)
        with patch("worker.httpx.AsyncClient") as client, patch("worker.asyncio.sleep", pause):
            client.return_value.__aenter__.return_value.get = AsyncMock(side_effect=get)
            with self.assertRaises(asyncio.CancelledError):
                await self.agent.monitor_transfer(lambda first, welcome: "Hello.")
        return count

    async def test_the_poll_rests_while_the_link_works_and_returns_when_it_does_not(self):
        self.push(OPEN, 1, 1)
        self.assertEqual(await self.run_monitor([OPEN], 5), 1)
        self.agent.control.connected = False
        self.assertEqual(await self.run_monitor([OPEN], 5), 6)
        self.agent.control = None  # V2S_CONTROL_PUSH=0
        self.assertEqual(await self.run_monitor([OPEN], 5), 6)

    async def test_the_poll_still_checks_now_and_then(self):
        self.push(OPEN, 1, 1)
        with patch("worker.CONTROL_CHECK", 0):
            self.assertEqual(await self.run_monitor([OPEN], 5), 6)

    async def test_an_answer_asked_for_before_a_pushed_change_is_dropped(self):
        self.push(OPEN, 1, 1)

        def overtaken():
            self.push(self.taken_over(), 2, 2)
            return OPEN
        self.assertEqual(await self.run_monitor([overtaken, self.taken_over()], 1), 2)
        self.assertTrue(self.agent.media_paused and self.agent.v2.muted)
        self.assertEqual(captions(self.session), [])

    async def test_a_poll_newer_than_the_push_keeps_staff_in_control(self):
        self.push(OPEN, 1, 1)

        def newer():  # staff took over, the push of it has not arrived, and from now on the poll would rest
            worker.CONTROL_CHECK = 10
            return self.taken_over()
        with patch("worker.CONTROL_CHECK", 0):
            await self.run_monitor([OPEN, newer], 6)
        await sleep(0.05)
        self.assertTrue(self.agent.media_paused and self.agent.v2.muted)
        self.assertFalse(any("back with you" in text for text in captions(self.session)), captions(self.session))

    async def test_a_pushed_state_is_announced_once(self):
        self.push(OPEN, 1, 1)
        accepted = {**OPEN, "phase": "accepted", "status": worker.TRANSFER_STATES["accepted"][0], "cloudAllowed": False}

        def first():
            asyncio.get_running_loop().call_soon(self.push, accepted, 1, 2)
            return OPEN
        await self.run_monitor([first], 6)
        await spoken(self.agent)
        self.assertEqual(sum("accepted" in text for text in captions(self.session)), 1)
