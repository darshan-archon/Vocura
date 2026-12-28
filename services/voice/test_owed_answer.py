"""An answer that was ready only after the caller had started speaking again (worker.Receptionist.owed)."""
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from uuid import uuid4

from livekit.agents import StopResponse
from worker import Receptionist, with_owed

VISIT = "Visiting hours are 4 to 6 p.m. Is there anything else you'd like to know?"
PARK = "Visitor parking is outside the main lobby. Can I help with anything else?"
BOTH = "Visiting hours are 4 to 6 p.m. " + PARK


class Owed(IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = Receptionist(SimpleNamespace(name=str(uuid4()), remote_participants={}), "en-IN", Mock())
        self.agent.receipt = Mock()
        self.session = Mock(user_state="speaking")
        self.session.say.side_effect = lambda *a, **k: Mock(interrupted=False)
        self.enterContext(patch.object(Receptionist, "session", new_callable=PropertyMock, return_value=self.session))
        self.enterContext(patch.dict("os.environ", SERVICE_TOKEN="test"))

    async def turn(self, reply, *, over=False, digits=False, **data):
        async def deliver(*args):
            if over:
                self.agent.check_in(SimpleNamespace(new_state="speaking"))
            args[-1](data)
            return reply, digits
        with patch("worker.deliver_turn", deliver), self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="words"))

    async def test_replacement_discards_pending_facts(self):
        self.agent.owed = (str(uuid4()), VISIT, False)
        await self.turn(PARK, interruptible=True, discard_on_interrupt=True)
        self.assertEqual(self.said(),[PARK])
        self.assertIsNone(self.agent.owed)

    async def test_real_answer_preempts_only_its_filler(self):
        self.session.user_state = "listening"
        filler, answer = Mock(), Mock()
        waiting = asyncio.Event()
        def say(text, **kwargs):
            if kwargs.get("add_to_chat_ctx") is False:
                waiting.set()
                return filler
            filler.interrupt.assert_called_once_with()
            return answer
        self.session.say.side_effect = say
        async def deliver(*args):
            await asyncio.wait_for(waiting.wait(), timeout=2)
            args[-1]({"interruptible": True})
            return PARK, False
        with patch("worker.HOLD_AFTER", 0), patch("worker.deliver_turn", deliver), self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="parking"))
        self.assertEqual(self.said()[-1], PARK)
        self.assertIsNone(self.agent.waiting_line)
        answer.interrupt.assert_not_called()
        self.session.interrupt.assert_not_called()

    async def test_barge_in_clears_wait_and_old_turn_cannot_interrupt_newer_audio(self):
        filler = Mock()
        self.agent.waiting_line = (3, filler)
        self.agent.stop_waiting_line(2)
        filler.interrupt.assert_not_called()
        self.agent.check_in(SimpleNamespace(new_state="speaking"))
        self.agent.stop_waiting_line(3)
        filler.interrupt.assert_called_once_with()
        self.session.interrupt.assert_not_called()

    async def test_interrupted_public_definition_never_goes_on_the_replay_queue(self):
        await self.turn("A reviewed definition.", over=True, interruptible=True, discard_on_interrupt=True)
        self.assertIsNone(self.agent.owed)
        self.assertEqual(self.said(), [])

    def said(self):
        return [c.args[0] for c in self.session.say.call_args_list]

    async def test_a_dropped_connection_asks_again_for_what_was_lost(self):
        self.session.user_state = "listening"
        self.session.agent_state = "listening"
        with patch("asyncio.get_running_loop") as loop:
            lost = lambda: self.agent.hearing_lost(SimpleNamespace(available=False))
            due = lambda: loop.return_value.call_later.call_args.args[1]()
            lost()
            loop.return_value.call_later.assert_not_called()        # at the start of a call nothing was said yet
            self.agent.speech_epoch += 1
            lost()
            loop.return_value.call_later.assert_called_once()       # their very first words were lost
            self.agent.turn_count = 3
            lost()
            due()
            self.assertIn("say that again", self.said()[-1])
            lost()
            self.agent.speech_epoch += 1        # they are already saying it again
            due()
            self.agent.transfer_phase = "connected"
            calls = loop.return_value.call_later.call_count
            lost()
            self.assertEqual((len(self.said()), loop.return_value.call_later.call_count), (1, calls))

    async def test_phone_loss_never_suggests_browser_actions_and_checks_recovery(self):
        self.agent.phone_call = self.agent.deaf = True
        self.agent.epoch = 3
        self.assertNotIn("page", self.agent.hearing_notice())
        with patch("worker.asyncio.sleep",new_callable=AsyncMock), patch("worker.httpx.AsyncClient") as make:
            post = make.return_value.__aenter__.return_value.post
            post.return_value = Mock()
            await self.agent.phone_review(5)  # a stale outage
            post.assert_not_called()
            await self.agent.phone_review(self.agent.hearing_revision)
            post.assert_awaited_once()
            self.assertEqual(post.call_args.kwargs["json"],{"owner_epoch":3})

    async def test_phone_review_survives_delayed_claim_and_failed_post(self):
        import httpx
        self.agent.phone_call = self.agent.deaf = True
        self.agent.epoch = None
        sleeps = []
        async def wait(delay):
            sleeps.append(delay)
            if len(sleeps) == 2:
                self.agent.epoch = 4
            self.assertLessEqual(len(sleeps), 4)
        with patch("worker.asyncio.sleep",wait), patch("worker.httpx.AsyncClient") as make:
            post = make.return_value.__aenter__.return_value.post
            post.side_effect = [httpx.ReadTimeout("fixture"), Mock(json=lambda:{"requested":False}),
                                Mock(json=lambda:{"requested":True})]
            await self.agent.phone_review(self.agent.hearing_revision)
            self.assertEqual(sleeps, [2,4,8,15])
            self.assertEqual(post.await_count, 3)
            self.assertEqual(post.call_args.kwargs["json"], {"owner_epoch":4})

    async def test_a_line_that_cannot_hear_says_so(self):
        self.agent.recognizers = 2
        told = AsyncMock()
        self.agent.room.local_participant = SimpleNamespace(set_attributes=told)
        event = lambda ear, available=False: SimpleNamespace(stt=ear, available=available)
        ears = object(), object()
        self.agent.hearing(event(ears[0]))
        self.agent.hearing(event(ears[0]))
        await asyncio.sleep(0)
        told.assert_not_called()                    # the other one still listens
        self.agent.hearing(event(ears[1]))
        await asyncio.sleep(0)
        told.assert_called_once_with({"vocura.hearing": "lost"})
        self.assertIn("can't hear you", self.said()[-1])
        self.session.user_state, self.session.agent_state = "away", "listening"
        self.agent.check_in(SimpleNamespace(new_state="away"))
        self.assertIn("can't hear you", self.said()[-1])
        self.agent.hearing(event(ears[0], True))
        await asyncio.sleep(0)
        told.assert_called_with({"vocura.hearing": "ok"})

    async def test_the_recognisers_own_list_of_names_is_not_the_caller(self):
        from cloud_speech import without_hints
        names = ["Dr Anil Rao", "Dr Arjun Mehta", "Dr Farah Qureshi", "Dr Kavita Iyer", "Dr Meera Kapoor", "Dermatology"]
        echo = "By the way, Dr. Anil Rao, Dr. Farah Qureshi, Dr. Kavita Iyer, Dr. Meera Kapoor."
        self.assertEqual(without_hints(echo, names), "By the way,")
        self.assertEqual(without_hints("My father fell. " + echo[12:], names), "My father fell.")
        for real in ("Dr Rao or Dr Iyer?", "Is it Dr Anil Rao or Dr Kavita Iyer?", "Dermatology, Dr Meera Kapoor", "मुझे Dr Meera Kapoor से मिलना है"):
            self.assertEqual(without_hints(real, names), real)
        self.agent.hints = names
        with self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content=echo))
        self.assertIn("say it again", self.said()[-1])

    async def test_both_questions_are_answered(self):
        await self.turn(VISIT, over=True, interruptible=True)
        self.assertEqual(self.said(), [])
        await self.turn(PARK, interruptible=True)
        self.assertEqual(self.said(), [BOTH])
        await self.turn("You're welcome.", interruptible=True)
        self.assertEqual(self.said()[-1], "You're welcome.")

    async def test_talking_over_twice_still_answers_everything(self):
        await self.turn(VISIT, over=True, interruptible=True)
        await self.turn(PARK, over=True, interruptible=True)
        await self.turn("The pharmacy is on the ground floor.", interruptible=True)
        self.assertEqual(self.said(), ["Visiting hours are 4 to 6 p.m. Visitor parking is outside the main lobby. "
                                       "The pharmacy is on the ground floor."])

    async def test_an_answer_cut_off_as_it_begins_is_still_owed(self):
        # "Okay" [pause] "and where is the pharmacy?": the pause ends a turn, and the next words stop the reply at once
        await self.turn(VISIT, over=True, interruptible=True)
        await self.turn("How can I help you today?", interruptible=True)
        handle = self.agent.last_reply
        self.session.current_speech = handle
        self.agent.playback_state(SimpleNamespace(new_state="speaking"))
        handle.interrupted = True
        self.agent.played(handle)
        await self.turn("The pharmacy is on the ground floor.", interruptible=True)
        self.assertEqual(self.said()[-1], "Visiting hours are 4 to 6 p.m. The pharmacy is on the ground floor.")

    async def test_an_answer_heard_for_a_while_is_not_repeated(self):
        with patch("worker.HEARD_AFTER", 0):
            await self.turn(VISIT, over=True, interruptible=True)
            await self.turn(PARK, interruptible=True)
            handle = self.agent.last_reply
            self.session.current_speech = handle
            self.agent.playback_state(SimpleNamespace(new_state="speaking"))
            handle.interrupted = True
            self.agent.played(handle)
        self.assertIsNone(self.agent.owed)

    async def test_booking_questions_and_offers_are_never_replayed(self):
        for data in ({"pending_offer": True}, {"digits": True}, {"interruptible": True, "digits": True}):
            await self.turn("Shall I book 10 AM Thursday.", over=True, **data)
            self.assertIsNone(self.agent.owed)

    async def test_urgent_guidance_is_said_alone(self):
        await self.turn(VISIT, over=True, interruptible=True)
        await self.turn("Please call 112 now.", triage=True)
        self.assertEqual(self.said(), ["Please call 112 now."])
        self.assertIsNone(self.agent.owed)

    async def test_nothing_is_said_after_staff_take_over(self):
        await self.turn(VISIT, over=True, interruptible=True)
        self.agent.suspend_reception()
        self.assertIsNone(self.agent.owed)

    async def test_a_noise_that_was_not_speech_does_not_lose_the_answer(self):
        with patch("worker.OWED_AFTER", 0.02):
            await self.turn(VISIT, over=True, interruptible=True)
            self.session.user_state = "listening"
            self.agent.check_in(SimpleNamespace(new_state="listening"))
            await asyncio.sleep(0.08)
        self.assertEqual(self.said(), [VISIT])
        self.assertFalse(self.agent.unheard_question)

    async def test_the_late_answer_waits_for_a_caller_who_is_still_talking(self):
        with patch("worker.OWED_AFTER", 0.02):
            await self.turn(VISIT, over=True, interruptible=True)
            self.agent.check_in(SimpleNamespace(new_state="listening"))
            self.agent.check_in(SimpleNamespace(new_state="speaking"))
            await asyncio.sleep(0.08)
        self.assertEqual(self.said(), [])

    def test_the_same_answer_is_not_said_twice(self):
        again = "Visiting hours are from 4 to 6 p.m. Is there anything else?"
        self.assertEqual(with_owed(VISIT, again), again)
        hindi = "मरीज़ से मिलने का समय शाम चार से छह बजे तक है।"
        self.assertEqual(with_owed(hindi + " और कुछ बताऊँ?", hindi), hindi)

    def test_a_question_alone_is_not_replayed(self):
        self.assertEqual(with_owed("Do you mean Dr Shah or Dr Mehta?", PARK), PARK)
        self.assertEqual(with_owed("अस्पताल खुला है। और कुछ?", "फार्मेसी भूतल पर है।"), "अस्पताल खुला है। फार्मेसी भूतल पर है।")
