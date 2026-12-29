"""What the worker tells the API so that a yes counts only for what was heard, and what it does with words the API missed."""
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from uuid import uuid4

import httpx
from livekit.agents import StopResponse
from outcome import read_late
from worker import Receptionist

OFFER = "Dr Rao can see you tomorrow at 10:00 AM. Shall I book that?"


def answer(status=200, **data):
    return httpx.Response(status, json=data, request=httpx.Request("POST", "http://api/"))


class Link(IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = Receptionist(SimpleNamespace(name=str(uuid4()), remote_participants={}), "en-IN", Mock())
        self.agent.receipt = Mock()
        self.session = Mock(user_state="listening", agent_state="listening")
        self.session.say.side_effect = lambda *a, **k: Mock(interrupted=False)
        self.enterContext(patch.object(Receptionist, "session", new_callable=PropertyMock, return_value=self.session))
        self.enterContext(patch.dict("os.environ", SERVICE_TOKEN="test"))
        self.sent = []

    async def turn(self, reply=OFFER, over=False, **data):
        async def deliver(client, body, *args):
            self.sent.append(body)
            if over:
                self.agent.check_in(SimpleNamespace(new_state="speaking"))
            args[-1](data)
            return reply, False
        with patch("worker.deliver_turn", deliver), self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="yes"))
        return self.sent[-1]

    def play(self, *, started=True, interrupted=False):
        handle = self.agent.last_reply
        if started:
            self.session.current_speech = handle
            self.agent.playback_state(SimpleNamespace(new_state="speaking"))
        handle.interrupted = interrupted
        self.agent.played(handle)

    async def test_the_next_turn_says_what_became_of_the_last_reply(self):
        first = await self.turn()
        self.assertNotIn("heard", first)
        for how, phase in (({}, "completed"), ({"interrupted": True}, "interrupted"), ({"started": False}, "suppressed")):
            before = self.sent[-1]["turn_id"]
            self.play(**how)
            self.assertEqual((await self.turn())["heard"], {"turn_id": before, "phase": phase})
        before = self.sent[-1]["turn_id"]           # still being read out
        self.assertEqual((await self.turn())["heard"], {"turn_id": before, "phase": "started"})

    async def test_an_offer_held_back_because_the_caller_spoke_was_not_heard(self):
        held = await self.turn(over=True, pending_offer=True)
        self.assertEqual((await self.turn())["heard"], {"turn_id": held["turn_id"], "phase": "suppressed"})

    async def test_spare_audio_never_completes_original_terms(self):
        import time
        from spare_voice import SpareVoice
        spare = SpareVoice("en-IN")
        self.agent.speaker = SimpleNamespace(spare=spare)
        self.agent.epoch = 1
        for _ in range(2):
            await self.turn()
            spare.line(time.monotonic())  # real notice, then silence
            self.play()
            body = await self.turn()
            self.assertEqual(body["heard"]["phase"], "substituted")
            self.assertFalse(body["heard"]["after_playout"])

    async def test_yes_onset_precedes_final_even_if_the_handle_finished(self):
        self.agent.epoch = 1
        await self.turn()
        self.agent.check_in(SimpleNamespace(new_state="speaking"))
        self.play()
        delayed = await self.turn()
        self.assertTrue(delayed["interrupted"])
        self.assertFalse(delayed["heard"]["after_playout"])
        self.play()
        self.agent.check_in(SimpleNamespace(new_state="speaking"))
        self.assertTrue((await self.turn())["heard"]["after_playout"])

    async def test_a_cough_during_the_question_does_not_spoil_the_yes_after_it(self):
        """A real call: "Yes", said two seconds after the question had ended, was refused as talking over it, twice."""
        for ended, words, cut_in in ((9, [], False), (11.9, [], True), (9, ["yes"], True)):
            with self.subTest(ended=ended, words=words):
                self.agent.epoch = 1
                await self.turn()
                def sound(at, state):
                    with patch("worker.time.monotonic", return_value=at):
                        self.agent.check_in(SimpleNamespace(new_state=state))
                sound(8, "speaking")
                sound(ended, "listening")
                self.agent.heard[:] = words         # what the recogniser made of that first sound
                with patch("worker.time.monotonic", return_value=10):
                    self.play()
                sound(12, "speaking")
                sound(12.5, "listening")
                body = await self.turn()
                self.assertEqual(bool(body.get("interrupted")), cut_in)
                self.assertEqual(body["heard"]["after_playout"], not cut_in)

    async def test_simulated_callback_offsets_never_authorize_overlap(self):
        self.agent.epoch = 2
        await self.turn()
        for offset in [-500,-320,-100,-20,0,20,100,500]:
            def onset():
                with patch("worker.time.monotonic",return_value=10+offset/1000):
                    self.agent.check_in(SimpleNamespace(new_state="speaking"))
            if offset < 0:
                onset()
            handle = self.agent.last_reply
            with patch("worker.time.monotonic",return_value=10):
                self.play()
                self.agent.played(handle)
            if offset >= 0:
                onset()
            self.assertEqual((await self.turn())["heard"]["after_playout"],offset>0,offset)

    async def test_the_number_of_the_worker_goes_with_every_turn(self):
        self.assertNotIn("owner_epoch", await self.turn())
        client = Mock(post=AsyncMock(side_effect=[httpx.ConnectError("down"), answer(epoch=2)]))
        await self.agent.claim(client)
        self.assertIsNone(self.agent.epoch)
        for _ in range(3):
            await self.agent.claim(client)
        self.assertEqual(client.post.await_count, 2)
        self.assertEqual((await self.turn())["owner_epoch"], 2)

    async def test_an_api_that_knows_no_owners_is_asked_once(self):
        client = Mock(post=AsyncMock(return_value=answer(404)))
        await self.agent.claim(client)
        await self.agent.claim(client)
        self.assertEqual((client.post.await_count, self.agent.epoch), (1, None))


class Missed(Link):
    async def test_words_the_api_missed_are_read_in_order_until_it_fails_again(self):
        said = [{"turn_id": str(n), "text": t} for n, t in enumerate(("hello", "he is unconscious", "are you there"))]
        client = Mock(post=AsyncMock(side_effect=[answer(reply=""), answer(reply="Stay on the call.", triage=True), httpx.ConnectError("down")]))
        self.assertEqual(await read_late(client, said, {}), "Stay on the call.")
        self.assertEqual([s["turn_id"] for s in said], ["2"])
        self.assertTrue(all(c.kwargs["json"]["late"] for c in client.post.await_args_list))

    async def test_an_emergency_found_late_is_said(self):
        self.agent.unread = [{"turn_id": "1", "text": "he is unconscious"}]
        await self.agent.catch_up(Mock(post=AsyncMock(return_value=answer(reply="Stay on the call.", triage=True))))
        self.assertEqual((self.session.say.call_args.args[0], self.agent.unread), ("Stay on the call.", []))

    async def test_the_caller_is_told_before_the_call_ends_and_never_while_staff_have_it(self):
        self.agent.end_call = AsyncMock()
        await self.agent.time_left(None)
        await self.agent.time_left(600)
        self.session.say.assert_not_called()
        await self.agent.time_left(30)
        await self.agent.time_left(20)
        self.assertEqual(self.session.say.call_count, 1)
        self.agent.transfer_phase = "connected"
        await self.agent.time_left(0)
        self.agent.end_call.assert_not_awaited()
        self.agent.transfer_phase = None
        await self.agent.time_left(0)
        self.agent.end_call.assert_awaited_once()

    async def test_a_warning_is_given_again_when_staff_gave_the_call_back(self):
        await self.agent.time_left(30)
        await self.agent.time_left(900)
        await self.agent.time_left(30)
        self.assertEqual(self.session.say.call_count, 2)
