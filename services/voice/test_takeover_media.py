import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import DEFAULT, AsyncMock, MagicMock, Mock, PropertyMock, patch
from uuid import uuid4

import httpx
from livekit import rtc
from livekit.agents import StopResponse
from livekit.agents.voice.room_io.room_io import RoomIO
import worker
from room_roles import room_role
from outcome import FALLBACK
from worker import Receptionist

sleep = asyncio.sleep  # some tests patch asyncio.sleep
# What services/api/main.py really says. The number to call comes last.
URGENT = ("I hear that you need urgent help. I have requested a staff member. Please stay on the call. "
          "If it is an emergency, call 112.")
BOOKED = "Your appointment is booked. Your reference is V-1A2B."
CUT_OFF = "Sorry, I was cut off. Please say that again."


def handle(interrupted=False):
    return SimpleNamespace(interrupted=interrupted, chat_items=[], wait_for_playout=AsyncMock())


def ready(agent, session):
    """A call the API has confirmed, with a synthesizer and speech that finish at once. As in LiveKit, interruptible
    speech that starts while the caller is still speaking is cut."""
    stream = MagicMock()
    stream.__aenter__.return_value = stream
    stream.__aiter__.return_value = [SimpleNamespace(frame=b"")]
    session.tts.synthesize.return_value = stream
    session.say.return_value = handle()
    session.say.side_effect = lambda *_, allow_interruptions, **__: (
        handle(interrupted=True) if allow_interruptions and session.user_state == "speaking" else DEFAULT)
    agent.v2.media_registered()
    agent.v2.snapshot(0)


async def spoken(agent):
    """Wait until everything queued has played. Safe while asyncio.sleep is patched."""
    while agent.v2.playback.current:
        await asyncio.wait({agent.v2.playback.current.task}, timeout=2)


def captions(session):
    """What was said. Each response's first phrase carries its whole text; later phrases carry none."""
    return [call.args[0] for call in session.say.call_args_list if isinstance(call.args[0], str)]


class MediaTests(IsolatedAsyncioTestCase):
    def test_recovery_or_private_state_closes_bilingual_opening_for_this_worker(self):
        public = {"cloudAllowed": True, "phase": None, "awaiting_digits": False}
        for state in ({"reviewFirst": True}, {"welcome": "Resume?"}, {"cloudAllowed": False},
                      {"awaiting_digits": True}, {"phase": "checking_audio"}):
            agent = Receptionist(self.room, "hi-IN", Mock())
            agent.apply_privacy(public)
            self.assertTrue(agent.mixed_opening)
            agent.apply_privacy({**public, **state})
            agent.apply_privacy(public)
            self.assertFalse(agent.mixed_opening)

    def setUp(self):
        self.call = str(uuid4())
        self.room = SimpleNamespace(name=self.call,remote_participants={})
        self.agent = Receptionist(self.room,"en-IN",Mock())
        self.session = Mock()
        self.enterContext(patch.object(Receptionist,"session",new_callable=PropertyMock,return_value=self.session))
        ready(self.agent, self.session)

    async def test_silence_after_the_emergency_question_is_told_that_staff_were_called(self):
        agent, waiting = self.agent, ("Waiting for staff", None, None, 0, {"Waiting for staff": ("Still open.", "खुला है।")})
        for language, hindi in (("en-IN", False), ("hi-IN", True)):
            agent.hindi = hindi
            for reply, told in ((f'"blood". {worker.EMERGENCY[hindi]}', True), (URGENT, False)):
                with self.subTest(language=language, told=told), patch.object(worker, "deliver_turn", AsyncMock(return_value=(reply, None))):
                    with self.assertRaises(StopResponse):
                        await agent.on_user_turn_completed(Mock(), SimpleNamespace(text_content="blood", metrics={}))
                    await spoken(agent)
                    self.session.say.reset_mock()
                    agent.announce_transfer(*waiting)
                    await spoken(agent)
                    self.assertEqual("112" in " ".join(captions(self.session)), told)

    def test_aside_changes_endpointing_without_releasing_private_audio(self):
        agent = self.agent
        agent.transfer_known = True
        agent.apply_privacy(dict(cloudAllowed=False, awaiting_digits=True))
        agent.pause_detector.update_options.assert_called_with(min_silence_duration=1.6)
        agent.apply_privacy(dict(cloudAllowed=False, awaiting_digits=True, conversational=True))
        from worker import SPEECH_PAUSE
        agent.pause_detector.update_options.assert_called_with(min_silence_duration=SPEECH_PAUSE)
        self.assertTrue(agent.awaiting_digits)
        self.assertFalse(agent.cloud_allowed())
        agent.apply_privacy(dict(cloudAllowed=False, awaiting_digits=True))
        agent.pause_detector.update_options.assert_called_with(min_silence_duration=1.6)

    async def test_blank_repair_is_ephemeral_and_only_once_per_quiet_stretch(self):
        agent = self.agent
        self.session.agent_state = "listening"
        self.session.user_state = "listening"
        self.assertIsNone(agent.blank_repair())
        agent.transfer_known = True
        with patch.object(asyncio.get_running_loop(), "call_later") as later:
            agent.blank_repair()()
            agent.blank_repair()()
            later.assert_called_once()
            delay, callback = later.call_args.args
            self.assertGreaterEqual(delay, 1.1)
            callback()
        await spoken(agent)
        self.assertEqual(len(captions(self.session)), 1)
        self.assertFalse(self.session.say.call_args.kwargs["add_to_chat_ctx"])
        self.assertIsNone(agent.blank_repair())
        self.assertEqual(agent.turn_count, 0)

    async def test_blank_repair_loses_to_speech_transfer_and_pending_actions(self):
        agent = self.agent
        self.session.agent_state = "listening"
        self.session.user_state = "listening"
        agent.transfer_known = True
        for key, new in (("awaiting_digits", True), ("private", True), ("audio_pending", True),
                         ("delivering", {1}), ("transfer_phase", "connected"), ("turn_count", 1),
                         ("speech_epoch", 1), ("takeovers", 1), ("transfer_known", False)):
            with patch.object(asyncio.get_running_loop(), "call_later") as later:
                agent.blank_repair()()
                with patch.object(agent, key, new):
                    later.call_args.args[1]()
        with patch.object(asyncio.get_running_loop(), "call_later") as later:
            schedule = agent.blank_repair()
            agent.check_in(SimpleNamespace(new_state="speaking"))
            schedule()
            later.assert_not_called()
        await spoken(agent)
        self.session.say.assert_not_called()

    def test_private_and_unconfirmed_transfer_state_keep_speech_local(self):
        self.assertFalse(self.agent.cloud_allowed())
        self.agent.transfer_known = True
        self.assertTrue(self.agent.cloud_allowed())
        self.agent.awaiting_digits = True
        self.assertFalse(self.agent.cloud_allowed())
        self.agent.awaiting_digits = False
        self.agent.update_transfer("checking_audio")
        self.assertFalse(self.agent.cloud_allowed())

    async def test_upload_checks_current_server_permission_and_fails_closed(self):
        state = {"status":None, "phase":None, "awaiting_digits":False, "cloudAllowed":True}
        with patch.dict("os.environ", SERVICE_TOKEN="fixture"), patch("worker.httpx.AsyncClient") as client:
            get = client.return_value.__aenter__.return_value.get
            for data, expected in [(state,True), ({},False), ({"phase":None,"status":None},False),
                                   ({**state,"awaiting_digits":True},False),
                                   ({**state,"phase":"accepted","status":"Accepted"},False),
                                   ({**state,"cloudAllowed":False},False)]:
                with self.subTest(data=data):
                    self.agent.transfer_known = True
                    self.agent.apply_privacy(state)
                    get.return_value = httpx.Response(200,json=data,request=httpx.Request("GET","http://api"))
                    self.assertEqual(await self.agent.authorize_audio(),expected)
            self.agent.apply_privacy(state)
            get.side_effect = httpx.ReadTimeout("offline")
            self.assertFalse(await self.agent.authorize_audio())

    async def test_phone_buffer_is_cleared_only_when_speech_is_cut_off(self):
        publish = AsyncMock()
        self.room.local_participant = SimpleNamespace(publish_data=publish)
        for phone, interrupted, clears in ((None, True, 0), ("demo-caller", False, 0), ("demo-caller", True, 1)):
            with self.subTest(phone=phone, interrupted=interrupted):
                self.agent.phone = phone
                self.session.say.return_value = handle(interrupted)
                self.agent.prompt("Hello.")
                await spoken(self.agent)
                await asyncio.gather(*self.agent.clearing)
                self.assertEqual(publish.await_count, clears)
        publish.assert_awaited_once_with(b"clear", topic="vocura.phone.playback", reliable=True,
                                         destination_identities=["demo-caller"])

    async def test_quiet_check_in_is_once_and_never_over_staff(self):
        self.session.agent_state = "listening"
        away = SimpleNamespace(new_state="away")
        self.agent.check_in(away)
        self.agent.check_in(away)
        await spoken(self.agent)
        self.assertEqual(len(captions(self.session)), 1)
        self.assertIn("type",captions(self.session)[0])
        # A yes/no reminder could draw an unintended booking confirmation.
        self.assertNotIn("?",captions(self.session)[0])
        self.agent.checked_in = False
        self.agent.update_transfer("accepted")
        self.agent.check_in(away)
        await spoken(self.agent)
        self.assertEqual(len(captions(self.session)), 1)

    def person(self,mode,muted=False):
        identity = (mode+"-"+self.call if mode.startswith("staff") else mode+"-"+str(uuid4())+"-"+self.call)
        pub = SimpleNamespace(muted=muted,source=rtc.TrackSource.SOURCE_MICROPHONE)
        person = SimpleNamespace(identity=identity,track_publications={"mic":pub})
        self.room.remote_participants[identity] = person
        return person

    async def test_takeover_interrupts_and_blocks_turn_after_disconnect(self):
        person = self.person("staff-desk",True)
        self.agent.sync_media()
        self.session.interrupt.assert_not_called()
        person.track_publications["mic"].muted=False
        self.agent.sync_media()
        self.agent.sync_media()
        self.session.interrupt.assert_called_once_with(force=True)
        self.room.remote_participants.clear()
        with self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None,None)
        self.session.say.assert_not_called()

    async def test_interrupted_answer_marks_the_next_turn(self):
        self.session.say.return_value = handle(interrupted=True)
        self.agent.v2.say("offer", "Shall I book it?")
        await spoken(self.agent)
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.deliver_turn",return_value=("Again",False)) as delivery:
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None,SimpleNamespace(text_content="yes"))
            self.assertTrue(delivery.call_args.args[1]["interrupted"])
            self.assertEqual(delivery.call_args.args[1]["text"],"yes")

    async def test_new_speech_preempts_an_unheard_offer_but_not_warning_or_receipt(self):
        async def pending(*args):
            self.agent.check_in(SimpleNamespace(new_state="speaking"))
            args[-1]({"pending_offer": True, "language": "hi-IN"})
            return "Unheard offer", False
        self.agent.recognizer = Mock()
        self.agent.speaker = Mock()
        with patch.dict("os.environ", SERVICE_TOKEN="test"):
            with patch("worker.deliver_turn", pending), self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None,SimpleNamespace(text_content="appointment"))
            self.agent.recognizer.set_language.assert_called_once_with("hi-IN")
            self.agent.speaker.update_options.assert_called_once_with(target_language_code="hi-IN")
            self.session.say.assert_not_called()
            for reply in ("Urgent guidance", "Receipt"):
                async def important(*args):
                    self.agent.check_in(SimpleNamespace(new_state="speaking"))
                    if reply == "Urgent guidance":
                        self.assertTrue(args[1]["interrupted"])
                    return reply, False
                with patch("worker.deliver_turn", important), self.assertRaises(StopResponse):
                    await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="yes"))
                await spoken(self.agent)
                self.assertEqual(captions(self.session)[-1], reply)
                self.assertTrue(self.session.say.call_args.kwargs["allow_interruptions"])

    async def test_concurrent_yes_cannot_accept_an_inflight_question(self):
        ready = asyncio.Event()
        finish = asyncio.Event()

        async def pending(*args):
            if args[1]["text"] == "appointment":
                ready.set()
                await finish.wait()
                args[-1]({"pending_offer": True})
                return "Old offer", False
            self.assertTrue(args[1]["interrupted"])
            return "Please review the time", False

        async def answer(words):
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content=words))

        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.deliver_turn", pending):
            original = asyncio.create_task(answer("appointment"))
            await asyncio.wait_for(ready.wait(), 2)
            await answer("yes")
            finish.set()
            await original
        self.assertFalse(self.agent.delivering)
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["Please review the time"])
        self.assertTrue(self.session.say.call_args.kwargs["allow_interruptions"])

    async def test_no_hold_announcement_over_new_speech(self):
        async def pending(*args):
            self.agent.check_in(SimpleNamespace(new_state="speaking"))
            await asyncio.sleep(.03)
            return "",False
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.HOLD_AFTER",.01), patch("worker.deliver_turn",pending):
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None,SimpleNamespace(text_content="hello"))
        await spoken(self.agent)
        self.session.say.assert_not_called()

    async def test_pending_turn_cannot_speak_after_takeover_and_handback(self):
        async def post(*args, **kwargs):
            self.agent.update_transfer("checking_audio")
            self.assertTrue(self.agent.human_in_control())
            self.agent.update_transfer("connected")
            self.agent.update_transfer("resolved")
            self.agent.update_transfer(None)
            return httpx.Response(200, json={"reply":"Stale reply", "awaiting_digits":True},
                                  request=httpx.Request("POST", "http://api/"))

        with patch.dict("os.environ", SERVICE_TOKEN="fixture"), patch("worker.httpx.AsyncClient") as client:
            client.return_value.__aenter__.return_value.post = post
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="What should I bring?"))
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["Thank you for waiting. I'm back with you."])
        self.agent.pause_detector.update_options.assert_not_called()

    async def test_timeout_during_takeover_cannot_retry_the_turn(self):
        async def post(*args, **kwargs):
            self.person("staff-desk")
            self.agent.sync_media()
            raise httpx.ReadTimeout("delayed")

        with patch.dict("os.environ", SERVICE_TOKEN="fixture"), patch("worker.httpx.AsyncClient") as client:
            transport = client.return_value.__aenter__.return_value
            transport.post.side_effect = post
            transport.get.return_value = httpx.Response(404, request=httpx.Request("GET", "http://api/"))
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="Confirm"))
        transport.post.assert_awaited_once()
        transport.get.assert_not_awaited()
        self.session.say.assert_not_called()

    async def reply_after(self, seconds, text="Where can I park?"):
        async def post(*args, **kwargs):
            await asyncio.sleep(seconds)
            return httpx.Response(200, json={"reply": "Visitor parking is outside the main lobby."},
                                  request=httpx.Request("POST", "http://api/"))
        with patch.dict("os.environ", SERVICE_TOKEN="fixture"), patch("worker.httpx.AsyncClient") as client, \
                patch("worker.HOLD_AFTER", 0.05):
            client.return_value.__aenter__.return_value.post = post
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content=text))
        await spoken(self.agent)
        return captions(self.session)

    async def test_a_slow_reply_is_preceded_by_a_short_hold_phrase(self):
        said = await self.reply_after(0.2)
        self.assertEqual(said, ["One moment, please.", "Visitor parking is outside the main lobby."])
        self.assertFalse(self.session.say.call_args_list[0].kwargs["add_to_chat_ctx"])

    async def test_wait_prompt_is_not_a_refrain_or_spoken_over_the_caller(self):
        self.session.user_state = "speaking"
        await self.reply_after(.10)
        self.assertFalse(self.agent.hold_used)
        self.session.user_state = "listening"
        await self.reply_after(.10)
        said = await self.reply_after(.10)
        self.assertEqual(said.count("One moment, please."), 1)
        self.assertEqual(len(said), 4)

    async def test_a_quick_reply_has_no_hold_phrase(self):
        self.assertEqual(await self.reply_after(0), ["Visitor parking is outside the main lobby."])

    async def test_observers_notify_and_do_not_interrupt(self):
        for mode in ("listen","join"):
            person = self.person(mode)
            self.assertEqual(room_role(person.identity,self.call),mode)
            self.assertIsNone(room_role(person.identity,str(uuid4())))
            self.agent.announce_observer(person)
        await spoken(self.agent)
        self.assertEqual(self.session.say.call_count,2)
        self.agent.sync_media()
        self.session.interrupt.assert_not_called()
        self.assertFalse(self.agent.human_in_control())

    async def test_human_control_survives_fallback_and_resolution_until_handback(self):
        for phase in ("connected","connection_lost","fallback","accepted","connected","resolved"):
            self.agent.update_transfer(phase)
            self.assertTrue(self.agent.human_in_control())
        await spoken(self.agent)
        self.session.interrupt.assert_called_once_with(force=True)
        self.session.say.assert_not_called()
        self.agent.update_transfer(None)
        self.agent.update_transfer(None)
        self.assertFalse(self.agent.human_in_control())
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["Thank you for waiting. I'm back with you."])

    def test_new_takeover_identity_is_call_bound(self):
        identity = f"staff-{uuid4()}-{self.call}"
        self.assertEqual(room_role(identity,self.call),"takeover")
        self.assertIsNone(room_role(identity,str(uuid4())))
        self.assertIsNone(room_role("staff-other-"+self.call,self.call))

    async def test_restarted_worker_checks_transfer_before_greeting(self):
        for phase,status in ((None,None),("fallback","Waiting for staff"),("connected","Staff joined"),("resolved","Resolved")):
            self.agent.transfer_phase = None
            self.agent.media_paused = False
            self.session.reset_mock()
            response = Mock()
            response.json.return_value = {"status":status,"phase":phase}
            with patch.dict("os.environ",SERVICE_TOKEN="synthetic"),patch("worker.httpx.AsyncClient") as client,patch(
                    "worker.asyncio.sleep",new=AsyncMock(side_effect=asyncio.CancelledError)):
                client.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
                with self.assertRaises(asyncio.CancelledError):
                    await self.agent.monitor_transfer(lambda first_time, welcome: "Synthetic greeting")
            await spoken(self.agent)
            greetings = [text for text in captions(self.session) if text=="Synthetic greeting"]
            self.assertEqual(len(greetings),int(phase is None))

    async def test_bad_poll_does_not_hand_back_or_stop_monitor(self):
        self.agent.update_transfer("checking_audio")
        states = [{"status": None}, [], {"status": "Staff joined", "phase": None},
                  {"phase": "unsupported", "status": None}, {"phase": None, "status": None}]
        get = AsyncMock(side_effect=[httpx.Response(200, json=item, request=httpx.Request("GET", "http://api/"))
                                    for item in states])
        enabled = self.session.input.set_audio_enabled
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.httpx.AsyncClient") as client, \
                patch("worker.asyncio.sleep", side_effect=[None]*4 + [asyncio.CancelledError()]), \
                self.assertLogs(level="WARNING") as logs:
            client.return_value.__aenter__.return_value.get = get
            with self.assertRaises(asyncio.CancelledError):
                await self.agent.monitor_transfer(lambda *_: "greeting")
        self.assertEqual(get.await_count, 5)
        self.assertEqual(len(logs.output), 1)
        self.assertEqual([c.args for c in enabled.call_args_list], [(False,), (True,)])
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["Thank you for waiting. I'm back with you."])

    async def test_resume_requires_handback_and_absence_of_takeover_microphone(self):
        self.person("staff-desk")
        self.agent.sync_media()
        enabled = self.session.input.set_audio_enabled
        self.agent.update_transfer(None)
        self.room.remote_participants.clear()
        for phase in ("connection_lost", "fallback", "accepted", "resolved"):
            self.agent.update_transfer(phase)
        enabled.assert_called_once_with(False)
        self.agent.update_transfer(None)
        self.agent.update_transfer(None)
        self.assertEqual([c.args for c in enabled.call_args_list], [(False,), (True,)])

    async def test_failed_audio_check_does_not_announce_staff_or_disable_later_checks(self):
        self.session.agent_state = "listening"
        self.session.user_state = "listening"
        publication = SimpleNamespace(muted=False)
        responses = [Mock() for _ in range(3)]
        responses[0].json.return_value = {"action": "ask"}
        responses[1].json.return_value = {"action": "ask", "check_id": 1}
        responses[2].json.return_value = []
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.httpx.AsyncClient") as client, \
                patch("worker.asyncio.sleep", new=AsyncMock()), self.assertLogs(level="WARNING"):
            client.return_value.__aenter__.return_value.post = AsyncMock(side_effect=responses)
            await self.agent.audio_check("repeated_sound", publication)
            await spoken(self.agent)
            self.session.say.assert_not_called()
            await self.agent.audio_check("repeated_sound", publication)
            await spoken(self.agent)
        self.assertFalse(self.agent.audio_pending)
        self.assertEqual(len(captions(self.session)), 2)
        self.assertIn("couldn't confirm", captions(self.session)[-1])

    async def turn(self, text, reply="", during=lambda: None, **controls):
        """One caller turn. `during` runs while the API is asked, and may return something to wait for. Returns the body
        the API received, or None if the worker submitted nothing."""
        async def deliver(*args):
            if waiting := during():
                await waiting
            args[-1](controls)
            return reply, False
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.deliver_turn", side_effect=deliver) as delivery:
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content=text))
        return delivery.call_args.args[1] if delivery.called else None

    def hold_speech(self):
        """Speech that lasts until the returned event is set or the session is interrupted."""
        over, playing = asyncio.Event(), handle()
        playing.wait_for_playout = over.wait

        def interrupt(force):
            playing.interrupted = True
            over.set()
        self.session.interrupt.side_effect = interrupt
        self.session.say.return_value = playing
        return over

    async def playing(self):
        async with asyncio.timeout(2):
            while not self.session.say.called:
                await asyncio.sleep(0)

    async def offered(self):
        """The caller has heard an offer, so a statement that answers their next turn is a receipt."""
        await self.turn("book it", "Shall I book it?", pending_offer=True)
        await spoken(self.agent)
        self.session.say.reset_mock()

    def cut_in_sentence(self, number):
        """What is said next is cut off in this sentence. ready() ends it."""
        self.session.say.side_effect = [handle()] * (number - 1) + [handle(interrupted=True)]

    async def polls(self, count=4):
        await self.monitor("fallback", "Waiting for staff", *[lambda: None] * count)

    async def hold_phrase(self):
        self.agent.prompt("One moment, please.")
        await self.playing()

    def speaks(self, state="speaking"):
        self.session.user_state = state
        self.agent.check_in(SimpleNamespace(new_state=state))

    async def test_a_yes_during_or_overlapping_the_offer_is_marked_and_a_later_one_is_not(self):
        over = self.hold_speech()
        await self.turn("book it", "Shall I book it?", pending_offer=True)
        await self.playing()
        self.speaks()
        self.speaks("listening")  # too short to interrupt, and the offer now runs to its end
        over.set()
        await spoken(self.agent)
        self.assertTrue((await self.turn("yes", "Shall I book it?", pending_offer=True))["interrupted"])
        await spoken(self.agent)
        self.speaks()
        self.speaks("listening")
        body = await self.turn("yes")
        self.assertEqual((body["text"], "interrupted" in body), ("yes", False))

    async def test_noise_during_the_offer_is_forgotten_only_after_a_slow_decode_could_finish(self):
        for quiet, marked in ((3, True), (9, False)):
            with self.subTest(quiet=quiet):
                self.session.say.reset_mock()
                over = self.hold_speech()
                await self.turn("book it", "Shall I book it?", pending_offer=True)
                await self.playing()
                self.speaks()
                self.speaks("listening")
                over.set()
                await spoken(self.agent)
                self.agent.quiet_since -= quiet
                self.speaks()
                self.speaks("listening")
                self.assertEqual("interrupted" in await self.turn("yes"), marked)

    async def test_nothing_more_plays_after_the_caller_cuts_in_takes_over_or_disconnects(self):
        def lost():
            self.agent.v2.media_lost()
            self.agent.v2.media_registered()
            self.agent.update_transfer(None)

        def taken():
            self.person("staff-desk")
            self.agent.sync_media()

        for stop in (lambda: self.session.interrupt(force=True), lost, taken):
            for triage in (False, True):
                self.agent.owed.clear()  # each case is its own call
                self.room.remote_participants.clear()
                self.agent.update_transfer(None)
                await spoken(self.agent)
                self.session.say.reset_mock()
                self.hold_speech()
                await self.turn("help", "One. Two. Three.", triage=triage)
                await self.playing()
                stop()
                await spoken(self.agent)
                self.assertEqual(captions(self.session), ["One. Two. Three."])
                self.assertEqual(self.session.say.call_count, 1)
                self.assertFalse(self.agent.v2.playback.heard)
                self.session.say.return_value = handle()

    async def test_only_the_callers_connection_changes_readiness(self):
        handlers = {}
        self.room.on = handlers.__setitem__
        self.agent.follow_media("demo-caller")
        caller, other = SimpleNamespace(identity="demo-caller"), SimpleNamespace(identity="listen-1")
        self.room.remote_participants = {"demo-caller": caller}
        for lost, back, args in (("participant_disconnected", "participant_connected", [caller]),
                                 ("reconnecting", "reconnected", [])):
            handlers["participant_disconnected"](other)
            self.assertTrue(self.agent.v2.ready)
            handlers[lost](*args)
            handlers["participant_connected"](other)
            self.agent.update_transfer(None)
            self.assertFalse(self.agent.v2.ready)
            handlers[back](*args)
            self.assertTrue(self.agent.v2.ready)
        # The caller leaves, and our own link drops and returns before they do.
        handlers["participant_disconnected"](caller)
        self.room.remote_participants = {}
        handlers["reconnecting"]()
        handlers["reconnected"]()
        self.agent.update_transfer(None)
        self.assertFalse(self.agent.v2.ready)
        self.room.remote_participants = {"demo-caller": caller}
        handlers["participant_connected"](caller)
        self.agent.update_transfer(None)
        self.assertTrue(self.agent.v2.ready)

    async def monitor(self, phase, status, *steps):
        """Run the transfer monitor. Each step runs in the wait after a poll, and may return what changes in the API's
        answer. The poll after the last step ends it."""
        steps, state = iter(steps), {"phase": phase, "status": status}

        async def pause(_):
            for _ in range(60):
                await sleep(0)
            step = next(steps, None)
            if step is None:
                raise asyncio.CancelledError
            state.update(step() or {})

        async def poll(*_, **__):
            return httpx.Response(200, json=dict(state), request=httpx.Request("GET", "http://api/"))
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.httpx.AsyncClient") as client, \
                patch("worker.asyncio.sleep", new=pause), self.assertRaises(asyncio.CancelledError):
            client.return_value.__aenter__.return_value.get = poll
            await self.agent.monitor_transfer(lambda *_: "Welcome.")

    def reconnect(self):
        self.agent.v2.media_lost()
        self.agent.v2.media_registered()
        self.session.say.return_value = handle()

    async def test_the_greeting_is_said_once_connected_and_again_if_a_drop_cut_it(self):
        self.agent.v2.media_lost()
        await self.monitor(None, None, self.agent.v2.media_registered, lambda: None)
        self.assertEqual(captions(self.session), ["Welcome."])
        self.session.say.reset_mock()
        self.agent.v2.playback.seen.clear()
        self.hold_speech()
        await self.monitor(None, None, self.reconnect, lambda: None)
        self.assertEqual(captions(self.session), ["Welcome.", "Welcome."])

    async def test_an_urgent_reply_and_a_receipt_lost_to_a_drop_are_said_once_it_recovers(self):
        for triage in (True, False):
            for refused in (True, False):
                with self.subTest(triage=triage, refused=refused):
                    self.reconnect()
                    self.agent.update_transfer(None)
                    self.session.say.reset_mock()
                    if refused:
                        self.agent.v2.media_lost()
                    else:
                        self.hold_speech()
                    await self.turn("help", "Important.", triage=triage)
                    if not refused:
                        await self.playing()
                    self.reconnect()
                    await self.monitor("fallback", "Waiting for staff", lambda: None, lambda: None)
                    self.assertEqual(captions(self.session), ["Important."] * (1 if refused else 2))
                    self.assertTrue(self.agent.v2.playback.heard)

    async def test_urgent_text_and_receipts_lost_to_a_drop_outlive_a_newer_turn_and_nothing_outlives_a_takeover(self):
        for text, triage, refused, then, said in (
                (URGENT, True, True, "turn", True), (URGENT, True, False, "turn", True),
                (BOOKED, False, True, "turn", True), (BOOKED, False, False, "turn", True),
                (URGENT, True, True, "takeover", False), (BOOKED, False, True, "takeover", False),
                ("Parking is outside.", False, True, "turn", False)):
            with self.subTest(text=text, refused=refused, then=then):
                self.agent.owed.clear()
                self.reconnect()
                self.agent.update_transfer(None)
                if text == BOOKED:
                    await self.offered()
                self.session.say.reset_mock()
                if refused:
                    self.agent.v2.media_lost()
                else:
                    self.hold_speech()
                await self.turn("help", text, triage=triage)
                if not refused:
                    await self.playing()
                self.reconnect()  # connected again, but no poll has confirmed the call yet
                self.session.say.reset_mock()
                if then == "turn":
                    await self.turn("hello?")
                else:
                    self.agent.update_transfer("connected")
                    self.agent.update_transfer(None)
                await self.polls()
                self.assertEqual(captions(self.session).count(text), int(said))

    async def test_a_lost_question_is_not_replayed_and_the_caller_is_asked_to_repeat(self):
        self.agent.v2.media_lost()
        await self.turn("book it", "Shall I book it?", pending_offer=True)
        self.reconnect()
        await self.monitor("fallback", "Waiting for staff", lambda: None, lambda: None)
        self.assertEqual(captions(self.session), [CUT_OFF])
        self.assertTrue((await self.turn("yes"))["interrupted"])

    async def test_only_urgent_and_fallback_replies_are_spoken_before_the_first_poll(self):
        for text, triage, said in (("Dial 112.", True, True), (FALLBACK[0], False, True), ("Outside.", False, False)):
            with self.subTest(text=text):
                self.reconnect()  # connected, but no poll has succeeded yet
                self.session.say.reset_mock()
                await self.turn("help", text, triage=triage)
                await spoken(self.agent)
                self.assertEqual(captions(self.session), [text] * said)
        self.session.say.reset_mock()
        self.person("staff-desk")
        self.assertIsNone(await self.turn("help", "Dial 112.", triage=True))
        await spoken(self.agent)
        self.session.say.assert_not_called()

    async def test_a_reply_cut_by_a_noise_is_repeated_at_most_twice(self):
        for text, triage in ((URGENT, True), ("Parking is outside.", False)):
            with self.subTest(text=text):
                self.session.say.reset_mock()
                self.session.say.return_value = handle(interrupted=True)
                await self.turn("help", text, triage=triage)
                await spoken(self.agent)
                self.speaks()
                await self.monitor("fallback", "Waiting for staff", lambda: self.speaks("listening"), lambda: None)
                self.agent.quiet_since -= 3
                await self.monitor("fallback", "Waiting for staff", lambda: None)
                self.assertEqual(captions(self.session), [text])  # still talking, or words may still be decoding
                self.agent.quiet_since -= 2
                await self.monitor("fallback", "Waiting for staff", *[lambda: None] * 5)
                self.assertEqual(captions(self.session), [text] * 3)

    async def test_an_offer_cut_by_a_noise_draws_one_request_to_repeat(self):
        for asked in (False, True):  # a blank decode of the noise may already have asked
            with self.subTest(asked=asked):
                self.session.say.reset_mock()
                self.session.say.return_value = handle(interrupted=True)
                await self.turn("book it", "Shall I book it?", pending_offer=True)
                await spoken(self.agent)
                self.session.say.return_value = handle()
                self.agent.checked_in = asked
                await self.monitor("fallback", "Waiting for staff", *[lambda: None] * 3)
                self.assertEqual(captions(self.session), ["Shall I book it?"] + [CUT_OFF] * (not asked))

    async def test_a_question_withheld_because_of_a_noise_draws_a_request_to_repeat(self):
        def cough():
            self.speaks()
            self.speaks("listening")
        await self.turn("book it", "Shall I book it?", cough, pending_offer=True)
        self.agent.quiet_since -= 5
        await self.polls()
        self.assertEqual(captions(self.session), [CUT_OFF])
        self.assertTrue((await self.turn("yes"))["interrupted"])

    async def test_a_greeting_the_caller_cut_off_is_not_said_again(self):
        self.speaks()  # "hello?" as the line opens
        await self.monitor(None, None)
        self.speaks("listening")
        await self.turn("hello", "Hi.")
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["Welcome.", "Hi."])
        self.agent.v2.playback.seen.clear()
        self.session.say.reset_mock()
        self.session.say.return_value = handle(interrupted=True)
        self.agent.quiet_since -= 5
        await self.monitor(None, None, lambda: None, lambda: None)
        self.assertEqual(captions(self.session), ["Welcome."])

    # B: the caller's own words cut the reply
    async def test_a_receipt_behind_the_hold_phrase_is_said_before_the_answer_to_the_words_that_cut_it(self):
        self.hold_speech()
        await self.turn("book it", "Booked.", self.hold_phrase)
        self.speaks()
        self.session.interrupt(force=True)  # the hold phrase stops, and the receipt starts over the caller's words
        await spoken(self.agent)
        self.speaks("listening")
        self.session.say.return_value = handle()
        await self.turn("hello", "Outside.")
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["One moment, please.", "Booked.", "Booked.", "Outside."])

    async def test_only_a_statement_the_caller_could_not_hear_is_said_before_the_next_answer(self):
        def sound():
            self.speaks()
            self.speaks("listening")
        def quiet():
            pass
        parking = "Parking is outside. It is free."
        for reply, during, offered, cut, again in (
                (parking, self.speaks, False, 1, True),  # began over their words
                (parking, sound, False, 1, True),  # began after them, and was cut when their turn ended
                (parking, quiet, False, 1, False),  # they heard it begin and chose to cut it
                (parking, self.speaks, False, 2, False),
                (URGENT, quiet, False, 1, True),
                (URGENT, quiet, False, 2, True),
                (URGENT, quiet, False, 4, True),
                (BOOKED, quiet, True, 1, True),
                (BOOKED, quiet, True, 2, False),  # enough of it was heard
                (FALLBACK[0], quiet, False, 1, True),
                ("Whose name?", quiet, True, 1, False),  # their words may be the answer
                ("Whose name?", self.speaks, False, 1, False)):
            with self.subTest(reply=reply, during=during.__name__, cut=cut):
                self.agent.owed.clear()
                self.agent.offered = False
                if offered:
                    await self.offered()
                self.session.say.reset_mock()
                self.cut_in_sentence(cut)
                await self.turn("hello", reply, during, triage=reply == URGENT)
                await spoken(self.agent)
                self.speaks("listening")
                ready(self.agent, self.session)
                await self.turn("parking?", "Outside.", lambda: self.assertEqual(self.agent.v2.playback.busy, again))
                await spoken(self.agent)
                self.assertEqual(captions(self.session), [reply] * (1 + again) + ["Outside."])

    async def test_urgent_text_is_said_again_after_each_interruption_but_only_twice(self):
        self.cut_in_sentence(2)
        await self.turn("help", URGENT, triage=True)
        for _ in range(4):  # the paused call answers nothing more
            await spoken(self.agent)
            ready(self.agent, self.session)
            self.cut_in_sentence(2)
            await self.turn("hello?")
        await spoken(self.agent)
        ready(self.agent, self.session)
        await self.polls()
        self.assertEqual(captions(self.session), [URGENT] * 3)

    async def test_a_receipt_whose_repeat_is_cut_after_the_next_answer_has_arrived_is_still_said(self):
        await self.offered()
        self.cut_in_sentence(1)
        await self.turn("yes", BOOKED)
        await spoken(self.agent)
        ready(self.agent, self.session)
        self.hold_speech()
        await self.turn("hello?", "Outside.")  # the receipt is playing again, with this answer behind it
        async with asyncio.timeout(2):
            while self.session.say.call_count < 2:
                await sleep(0)
        self.session.say.return_value = handle()
        self.session.interrupt(force=True)  # a cough
        await spoken(self.agent)
        await self.polls()
        self.assertEqual(captions(self.session), [BOOKED, BOOKED, "Outside.", BOOKED])

    async def test_urgent_text_still_playing_when_a_turn_ends_is_owed_if_a_noise_then_cuts_it(self):
        self.hold_speech()
        await self.turn("help", URGENT, triage=True)
        await self.playing()
        await self.turn("yes")
        self.session.say.return_value = handle()
        self.session.interrupt(force=True)
        await spoken(self.agent)
        await self.polls()
        self.assertEqual(captions(self.session), [URGENT] * 2)

    async def test_only_the_newest_ordinary_reply_is_said_again(self):
        await self.turn("hello", "Parking is outside.", self.speaks)
        await spoken(self.agent)
        self.speaks("listening")
        self.session.say.return_value = handle(interrupted=True)
        await self.turn("are you open?", "We are open.")
        await spoken(self.agent)
        self.session.say.return_value = handle()
        self.agent.quiet_since -= 5
        await self.polls()
        self.assertEqual(captions(self.session), ["Parking is outside."] * 2 + ["We are open."] * 2)

    async def test_a_late_receipt_cut_by_a_noise_is_said_again_but_not_a_late_ordinary_reply(self):
        for text, offered, times in ((BOOKED, True, 2), ("Parking is outside.", False, 1)):
            with self.subTest(text=text):
                if offered:
                    await self.offered()
                self.session.say.reset_mock()
                self.session.say.return_value = handle(interrupted=True)
                await self.turn("yes", text, lambda: self.turn("hello"))
                await spoken(self.agent)
                self.session.say.return_value = handle()
                await self.polls()
                self.assertEqual(captions(self.session), [text] * times)

    async def test_urgent_text_is_repeated_before_a_receipt_that_was_lost_first(self):
        await self.offered()
        self.session.say.return_value = handle(interrupted=True)
        await self.turn("yes", BOOKED)
        await spoken(self.agent)
        await self.turn("help", URGENT, triage=True)  # the receipt's repeat is cut too
        await spoken(self.agent)
        self.session.say.return_value = handle()
        self.session.say.reset_mock()
        await self.turn("hello?")
        await spoken(self.agent)
        self.assertEqual(captions(self.session), [URGENT, BOOKED])

    async def new_words(self):
        """What the API is told about words begun long after everything else."""
        self.agent.quiet_since -= 9
        self.speaks()
        self.speaks("listening")
        return "interrupted" in await self.turn("yes")

    async def test_a_repeated_receipt_that_is_heard_does_not_hide_an_offer_that_was_not(self):
        await self.offered()
        self.session.say.return_value = handle(interrupted=True)
        await self.turn("yes", BOOKED)
        await spoken(self.agent)
        await self.turn("and tomorrow?", "Shall I move it?", pending_offer=True)
        await spoken(self.agent)
        self.session.say.return_value = handle()
        await self.polls()
        self.assertEqual((captions(self.session)[-2:], self.agent.v2.playback.heard), ([BOOKED, CUT_OFF], True))
        self.assertTrue(await self.new_words())

    async def test_a_reply_that_is_heard_ends_the_mark_left_by_a_repeat(self):
        await self.offered()
        self.session.say.return_value = handle(interrupted=True)
        await self.turn("yes", BOOKED)
        await spoken(self.agent)
        await self.turn("parking?", "Parking is outside.")
        await spoken(self.agent)
        self.session.say.return_value = handle()
        await self.turn("hello", "Hi.")  # the receipt first, while the parking answer is still unheard
        await spoken(self.agent)
        self.assertEqual(captions(self.session)[-2:], [BOOKED, "Hi."])
        self.assertFalse(await self.new_words())

    async def test_a_receipt_is_still_owed_when_the_next_question_is_withheld(self):
        await self.offered()
        await self.turn("yes", BOOKED, self.speaks)
        await spoken(self.agent)
        self.speaks("listening")
        await self.turn("hello", "Shall I move it?", self.speaks, pending_offer=True)
        await spoken(self.agent)
        self.speaks("listening")
        await self.turn("hello", "Hi.")
        await spoken(self.agent)
        self.assertEqual(captions(self.session), [BOOKED] * 3 + ["Hi."])

    async def test_a_late_urgent_reply_cut_by_a_noise_is_said_again(self):
        self.cut_in_sentence(2)
        await self.turn("help", URGENT, lambda: self.turn("hello"), triage=True)
        await spoken(self.agent)
        ready(self.agent, self.session)
        await self.polls()
        self.assertEqual(captions(self.session), [URGENT] * 2)

    async def test_a_staff_line_cut_by_a_drop_is_said_again_only_while_it_is_still_true(self):
        for then, times in (({}, 2), ({"phase": "connected", "status": "Staff joined"}, 1)):
            with self.subTest(then=then):
                self.session.say.reset_mock()
                self.hold_speech()

                def back():
                    self.reconnect()
                    return then
                await self.monitor("accepted", "Accepted", self.agent.v2.media_lost, back, lambda: None)
                self.assertEqual(captions(self.session), ["A staff member has accepted and is connecting."] * times)

    async def test_a_staff_line_that_cannot_be_synthesised_is_retried_twice_for_each_state(self):
        self.session.tts.synthesize.side_effect = RuntimeError("no voice")
        nothing = [lambda: None] * 5
        await self.monitor("accepted", "Accepted", *nothing,
                           lambda: {"phase": "fallback", "status": "Waiting for staff"}, *nothing)
        self.assertEqual(self.session.tts.synthesize.call_count, 6)

    async def test_a_synthesizer_that_never_answers_ends_as_unknown(self):
        self.session.tts.synthesize.return_value.__aenter__ = AsyncMock(side_effect=asyncio.Event().wait)
        with patch("worker.SYNTHESIS_LIMIT", 0.01):
            said = self.agent.prompt("Hello.")
            self.assertEqual(await asyncio.wait_for(said.wait(), 2), "unknown")
        self.session.say.assert_not_called()

    async def test_the_session_outlives_a_caller_who_leaves_and_comes_back(self):
        session, room = Mock(), Mock(remote_participants={})
        caller = Mock(identity="demo-caller", kind=rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD, attributes={},
                      disconnect_reason=rtc.DisconnectReason.CLIENT_INITIATED)
        link = RoomIO(session, room, options=worker.room_options("demo-caller"))
        link._participant_available_fut = asyncio.get_running_loop().create_future()
        link._on_participant_connected(caller)
        link._on_participant_disconnected(caller)
        session._close_soon.assert_not_called()
        self.assertIsNone(link.linked_participant)
        link._on_participant_connected(caller)
        self.assertIs(link.linked_participant, caller)

    def follow(self):
        """The room events for the caller: leaving and coming back."""
        handlers, caller = {}, SimpleNamespace(identity="demo-caller")
        self.room.on = handlers.__setitem__
        self.agent.follow_media("demo-caller")
        return (lambda: handlers["participant_disconnected"](caller)), (lambda: handlers["participant_connected"](caller))

    async def test_a_receipt_cut_when_the_caller_drops_is_said_a_little_after_they_are_back(self):
        leave, back = self.follow()
        await self.offered()
        self.hold_speech()
        await self.turn("yes", BOOKED)
        await self.playing()
        leave()
        await spoken(self.agent)
        self.session.say.return_value = handle()
        await self.polls(3)
        back()  # the browser has not subscribed to the voice yet
        await self.polls(3)
        self.assertEqual(captions(self.session), [BOOKED])
        self.agent.quiet_since -= 5
        await self.polls(2)
        self.assertEqual(captions(self.session), [BOOKED] * 2)

    async def test_nothing_is_said_or_used_up_while_the_caller_is_away_from_the_room(self):
        self.session.agent_state = self.session.user_state = "listening"
        leave, back = self.follow()
        self.speaks("away")
        await spoken(self.agent)
        self.assertTrue(self.agent.checked_in)
        self.session.say.reset_mock()
        leave()
        self.assertEqual((self.agent.can_listen(), self.agent.checked_in), (False, False))
        self.speaks("away")  # LiveKit starts this timer again if the agent's state changes
        self.person("listen")
        self.agent.announce_observer(next(iter(self.room.remote_participants.values())))

        async def slow():
            await sleep(0.05)
        with patch("worker.HOLD_AFTER", 0.01):
            await self.turn("hello", "", slow)
        await self.polls()
        self.session.say.assert_not_called()
        self.assertEqual((self.agent.checked_in, self.agent.hold_used), (False, False))
        back()
        self.agent.update_transfer(None)
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["A staff member is now listening."])
        self.speaks("away")
        await spoken(self.agent)
        self.assertEqual(len(captions(self.session)), 2)

    async def test_a_caller_who_dropped_during_the_audio_check_is_not_reported_as_silent(self):
        self.session.agent_state = self.session.user_state = "listening"
        leave, back = self.follow()
        response = Mock()
        response.json.return_value = {"action": "ask", "check_id": 1}
        for returns in (False, True):
            async def wait(_):
                leave()
                if returns:
                    back()
                    self.agent.update_transfer(None)
            with self.subTest(returns=returns), patch.dict("os.environ", SERVICE_TOKEN="test"), \
                    patch("worker.httpx.AsyncClient") as client, patch("worker.asyncio.sleep", new=wait):
                back()
                self.agent.update_transfer(None)
                post = client.return_value.__aenter__.return_value.post = AsyncMock(return_value=response)
                await self.agent.audio_check("repeated_sound", SimpleNamespace(muted=False))
                post.assert_awaited_once()

    async def test_a_receipt_waiting_behind_the_hold_phrase_survives_an_interruption(self):
        for controls, survives in (({}, True), ({"pending_offer": True}, False)):
            with self.subTest(survives=survives):
                self.session.say.reset_mock()
                self.hold_speech()
                await self.turn("book it", "Reply.", self.hold_phrase, **controls)
                self.session.say.return_value = handle()
                self.session.interrupt(force=True)
                await spoken(self.agent)
                self.assertEqual(captions(self.session), ["One moment, please."] + ["Reply."] * survives)

    async def test_a_yes_begun_before_the_offer_is_never_consent(self):
        self.speaks()  # already talking when the turn hook runs, and quiet just before the offer plays to its end
        await self.turn("book it", "Shall I book it?", lambda: self.speaks("listening"), pending_offer=True)
        await spoken(self.agent)
        self.assertEqual((captions(self.session), self.agent.v2.playback.heard), (["Shall I book it?"], True))
        self.assertTrue((await self.turn("yes"))["interrupted"])

        def sounds():
            for state in ("speaking", "listening", "speaking", "listening"):
                self.speaks(state)
        self.speaks()
        self.speaks("listening")
        await self.turn("move it", "Withheld?", sounds, pending_offer=True)
        await spoken(self.agent)
        self.assertNotIn("Withheld?", captions(self.session))
        self.assertTrue((await self.turn("yes"))["interrupted"])

    async def test_a_refused_prompt_does_not_use_up_the_quiet_check(self):
        self.session.agent_state = "listening"
        self.agent.v2.media_lost()
        self.speaks("away")
        self.assertFalse(self.agent.checked_in)
        self.reconnect()
        self.agent.update_transfer(None)
        self.speaks("away")
        await spoken(self.agent)
        self.assertTrue(self.agent.checked_in)
        self.assertEqual(len(captions(self.session)), 1)

    async def test_an_unheard_audio_check_is_not_reported_as_unanswered(self):
        self.session.agent_state = self.session.user_state = "listening"
        response = Mock()
        response.json.return_value = {"action": "ask", "check_id": 1}
        for refused in (True, False):
            with self.subTest(refused=refused), patch.dict("os.environ", SERVICE_TOKEN="test"), \
                    patch("worker.httpx.AsyncClient") as client, patch("worker.asyncio.sleep", new=AsyncMock()):
                post = client.return_value.__aenter__.return_value.post = AsyncMock(return_value=response)
                if refused:
                    self.agent.v2.media_lost()
                else:
                    self.session.say.return_value.wait_for_playout.side_effect = RuntimeError("closed")
                await self.agent.audio_check("repeated_sound", SimpleNamespace(muted=False))
                post.assert_awaited_once()
                self.assertFalse(self.agent.checked_in)
                self.reconnect()
                self.agent.update_transfer(None)

    async def test_an_early_observer_who_left_is_not_announced(self):
        self.reconnect()
        self.agent.announce_observer(self.person("listen"))
        self.room.remote_participants.clear()
        self.agent.update_transfer(None)
        await spoken(self.agent)
        self.session.say.assert_not_called()

    async def test_an_observer_who_joins_before_the_first_poll_is_announced_after_it(self):
        self.agent.v2.media_lost()
        self.agent.v2.media_registered()
        self.agent.announce_observer(self.person("listen"))
        self.session.say.assert_not_called()
        self.agent.update_transfer(None)
        await spoken(self.agent)
        self.assertEqual(captions(self.session), ["A staff member is now listening."])

    async def test_a_lost_staff_line_is_announced_while_reception_is_muted(self):
        response = Mock()
        response.json.side_effect = [{"status": "Staff joined", "phase": "connected"}] + [
            {"status": "Connection lost", "phase": "connection_lost"}]*2
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.httpx.AsyncClient") as client, patch(
                "worker.asyncio.sleep", new=AsyncMock(side_effect=[None, None, asyncio.CancelledError])):
            client.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            with self.assertRaises(asyncio.CancelledError):
                await self.agent.monitor_transfer(lambda *_: "greeting")
        await spoken(self.agent)
        self.assertEqual(captions(self.session),
                         ["The staff connection was lost. Please stay on the call while staff reconnect."])

    async def test_a_late_receipt_does_not_hide_a_missed_offer(self):
        async def newer():
            await self.turn("second", "Shall I move it?", self.speaks, pending_offer=True)
            self.speaks("listening")
        await self.turn("first", "Your visit is booked.", newer)
        await spoken(self.agent)
        self.assertEqual((captions(self.session), self.agent.v2.playback.heard), (["Your visit is booked."], True))
        self.agent.quiet_since -= 9
        self.speaks()  # a new utterance: only the missed offer can mark it
        self.speaks("listening")
        self.assertTrue((await self.turn("yes"))["interrupted"])
