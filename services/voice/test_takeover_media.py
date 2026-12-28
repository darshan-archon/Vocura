import asyncio
import time
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from uuid import uuid4

import httpx
from livekit import rtc
from livekit.agents import StopResponse
from room_roles import room_role
import worker
from worker import Receptionist, interrupted_assistant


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
        # The media unit tests simulate delivery. No background HTTP tasks
        # may escape their fake transport or contact the running API.
        self.agent.receipt = Mock()
        self.session = Mock()
        self.enterContext(patch.object(Receptionist,"session",new_callable=PropertyMock,return_value=self.session))

    async def test_local_clip_still_reports_an_interrupted_handle(self):
        line="You're welcome. Take care, goodbye!"
        tid=str(uuid4())
        handle=self.session.say.return_value
        handle.interrupted=True
        self.agent.say_tracked(line,tid)
        self.assertIsNotNone(self.session.say.call_args.kwargs["audio"])
        self.assertTrue(self.session.say.call_args.kwargs["allow_interruptions"])
        self.agent.played(handle)
        self.agent.receipt.assert_called_once_with(tid,"interrupted")

    async def test_confirmed_farewell_closes_the_room_only_after_playout(self):
        agent = Receptionist(self.room, "en-IN", Mock())
        agent.close_room = AsyncMock()
        agent.turn_http = Mock()
        agent.turn_http.post = AsyncMock(return_value=Mock(json=lambda:{"ended":True}))
        tid = str(uuid4())
        with patch.dict("os.environ", SERVICE_TOKEN="fixture"):
            agent.receipt(tid, "started")
            await asyncio.gather(*agent.receipts)
            agent.close_room.assert_not_awaited()
            agent.receipt(tid, "completed")
            await asyncio.gather(*agent.receipts)
            agent.close_room.assert_awaited_once()
        self.assertEqual(agent.turn_http.post.await_count,2)

    async def test_lost_completion_response_replays_only_the_same_receipt(self):
        agent=Receptionist(self.room,"en-IN",Mock())
        agent.close_room=AsyncMock()
        agent.turn_http=Mock()
        post=agent.turn_http.post=AsyncMock(side_effect=[
            httpx.ReadTimeout("lost reply"),Mock(json=lambda:{"ended":True})])
        with patch.dict("os.environ",SERVICE_TOKEN="fixture"):
            agent.receipt(str(uuid4()),"completed")
            await asyncio.gather(*agent.receipts)
        self.assertEqual(post.await_count,2)
        self.assertEqual(*post.await_args_list)
        agent.close_room.assert_awaited_once()

    async def test_playback_telemetry_contains_only_turn_and_phase(self):
        agent = Receptionist(self.room, "en-IN", Mock())
        tid = str(uuid4())
        post = AsyncMock(return_value=Mock())
        with patch.dict("os.environ", SERVICE_TOKEN="fixture"), patch("worker.httpx.AsyncClient") as client:
            client.return_value.__aenter__.return_value.post = post
            agent.receipt(tid, "interrupted")
            await asyncio.gather(*agent.receipts)
        post.assert_awaited_once_with(f"http://api:8000/internal/calls/{self.call}/playback", timeout=2,
                                     headers={"X-Service-Token": "fixture"},
                                     json={"turn_id": tid, "phase": "interrupted"})
        self.assertFalse(agent.receipts)

    async def test_fragments_do_not_start_rehearsals(self):
        agent=self.agent
        agent.transfer_known=True
        agent.think=AsyncMock()
        agent.human_in_control=Mock(return_value=False)
        for phrase in ("Which doctor should I see for my?", "nine eight seven six five"):
            agent.heard.clear()
            agent.words_heard(SimpleNamespace(is_final=True,transcript=phrase))
        self.assertFalse(agent.thinking)
        agent.heard.clear()
        agent.words_heard(SimpleNamespace(is_final=True,transcript="Where is reception?"))
        await asyncio.gather(*agent.thinking)
        agent.think.assert_awaited_once_with("Where is reception?")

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
        self.session.say.assert_called_once()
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

    def test_clear_phone_playback_only_for_interrupted_assistant_messages(self):
        self.assertFalse(interrupted_assistant(SimpleNamespace()))
        self.assertFalse(interrupted_assistant(SimpleNamespace(role="assistant")))
        self.assertFalse(interrupted_assistant(SimpleNamespace(role="user",interrupted=True)))
        self.assertTrue(interrupted_assistant(SimpleNamespace(role="assistant",interrupted=True)))

    def test_quiet_check_in_is_once_and_never_over_staff(self):
        self.session.agent_state = "listening"
        away = SimpleNamespace(new_state="away")
        self.agent.check_in(away)
        self.agent.check_in(away)
        self.session.say.assert_called_once()
        self.assertIn("type",self.session.say.call_args.args[0])
        # A yes/no reminder could draw an unintended booking confirmation.
        self.assertNotIn("?",self.session.say.call_args.args[0])
        self.agent.checked_in = False
        self.agent.update_transfer("accepted")
        self.agent.check_in(away)
        self.session.say.assert_called_once()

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

    async def test_rehearsal_and_answer_share_only_this_job(self):
        seen=[]
        async def capture(req):
            seen.append((req.url.path, req.extensions["timeout"]["read"]))
            return httpx.Response(202)
        async with httpx.AsyncClient(transport=httpx.MockTransport(capture),timeout=15) as pool:
            self.agent.turn_http=pool
            with patch.dict("os.environ", SERVICE_TOKEN="fixture"):
                await self.agent.think("can I type")
            async with self.agent.turn_transport() as transport:
                self.assertIs(transport,pool)
                self.assertFalse(transport.is_closed)
            self.assertEqual(seen,[("/internal/think",1.5)])
            self.assertIsNone(Receptionist(self.room,"en-IN",Mock()).turn_http)
        self.assertTrue(pool.is_closed)

    async def test_interrupted_answer_marks_the_next_turn(self):
        self.agent.last_reply = SimpleNamespace(interrupted=True)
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
                self.session.say.assert_called_with(reply, allow_interruptions=True)

    async def test_new_speech_supersedes_public_information_only(self):
        self.agent.recognizer = Mock()
        self.agent.speaker = Mock()
        with patch.dict("os.environ", SERVICE_TOKEN="test"):
            for warning in (False, True):
                async def late(*args):
                    self.agent.check_in(SimpleNamespace(new_state="speaking"))
                    args[-1]({"interruptible": True, "triage": warning})
                    return "Urgent guidance" if warning else "Previous schedule", False
                with patch("worker.deliver_turn", late), self.assertRaises(StopResponse):
                    await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="when"))
                if warning:
                    self.session.say.assert_called_once_with("Urgent guidance", allow_interruptions=True)
                else:
                    self.session.say.assert_not_called()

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
        self.session.say.assert_called_once_with("Please review the time", allow_interruptions=True)

    async def test_no_hold_announcement_over_new_speech(self):
        async def pending(*args):
            self.agent.check_in(SimpleNamespace(new_state="speaking"))
            await asyncio.sleep(.03)
            return "",False
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.HOLD_AFTER",.01), patch("worker.deliver_turn",pending):
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None,SimpleNamespace(text_content="hello"))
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
        self.session.say.assert_called_once_with("Thank you for waiting. I'm back with you.")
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
        return [c.args[0] for c in self.session.say.call_args_list]

    async def test_a_slow_reply_is_preceded_by_a_short_hold_phrase(self):
        said = await self.reply_after(0.2)
        self.assertEqual(said, ["One moment.", "Visitor parking is outside the main lobby."])
        self.assertFalse(self.session.say.call_args_list[0].kwargs["add_to_chat_ctx"])

    async def test_wait_prompt_is_not_a_refrain_or_spoken_over_the_caller(self):
        self.session.user_state = "speaking"
        await self.reply_after(.10)
        self.assertEqual(self.agent.holds, 0)
        self.session.user_state = "listening"
        await self.reply_after(.10)
        said = await self.reply_after(.10)
        self.assertEqual(said.count("One moment."), 1)
        self.assertEqual(len(said), 4)

    async def test_a_very_slow_reply_is_not_silence_after_the_first_phrase(self):
        with patch("worker.STILL_AFTER", 0.1):
            said = await self.reply_after(0.3)
        self.assertEqual(said, ["One moment.", worker.STILL[0], "Visitor parking is outside the main lobby."])

    async def test_words_that_were_not_delivered_do_not_hold_up_the_next_answer(self):
        self.agent.unread.append({"call_id": self.call, "turn_id": "old", "text": "something said while the line was down"})

        async def never(*args):
            await asyncio.sleep(30)
        started = asyncio.get_running_loop().time()
        with patch("worker.CATCH_UP_SECONDS", 0.05), patch.object(type(self.agent), "catch_up", never):
            said = await self.reply_after(0)
        self.agent.catching_up.cancel()
        self.assertLess(asyncio.get_running_loop().time() - started, 2)
        self.assertIn("Visitor parking is outside the main lobby.", said)

    async def test_no_apology_is_spoken_over_a_newer_question(self):
        async def failed(*args):
            self.agent.turn_count += 1          # they went on, and that is being answered by itself
            return worker.FALLBACK[0], None
        with patch.dict("os.environ", SERVICE_TOKEN="fixture"), patch("worker.deliver_turn", failed):
            with self.assertRaises(StopResponse):
                await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="Where can I park?"))
        self.session.say.assert_not_called()

    async def test_a_quick_reply_has_no_hold_phrase(self):
        self.assertEqual(await self.reply_after(0), ["Visitor parking is outside the main lobby."])

    def test_observers_notify_and_do_not_interrupt(self):
        for mode in ("listen","join"):
            person = self.person(mode)
            self.assertEqual(room_role(person.identity,self.call),mode)
            self.assertIsNone(room_role(person.identity,str(uuid4())))
            self.agent.announce_observer(person)
        self.assertEqual(self.session.say.call_count,2)
        self.agent.sync_media()
        self.session.interrupt.assert_not_called()
        self.assertFalse(self.agent.human_in_control())

    def test_human_control_survives_fallback_and_resolution_until_handback(self):
        for phase in ("connected","connection_lost","fallback","accepted","connected","resolved"):
            self.agent.update_transfer(phase)
            self.assertTrue(self.agent.human_in_control())
        self.session.interrupt.assert_called_once_with(force=True)
        self.session.say.assert_not_called()
        self.agent.update_transfer(None)
        self.agent.update_transfer(None)
        self.assertFalse(self.agent.human_in_control())
        self.session.say.assert_called_once_with("Thank you for waiting. I'm back with you.")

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
                claimed = Mock(status_code=200)
                claimed.json.return_value = {"epoch":1}
                client.return_value.__aenter__.return_value.post = AsyncMock(return_value=claimed)
                with self.assertRaises(asyncio.CancelledError):
                    await self.agent.monitor_transfer(lambda first_time, welcome: "Synthetic greeting")
            greetings = [c.args[0] for c in self.session.say.call_args_list if c.args[0]=="Synthetic greeting"]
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
            claimed = Mock(status_code=200)
            claimed.json.return_value = {"epoch":2}
            client.return_value.__aenter__.return_value.post = AsyncMock(return_value=claimed)
            with self.assertRaises(asyncio.CancelledError):
                await self.agent.monitor_transfer(lambda *_: "greeting")
        self.assertEqual(get.await_count, 5)
        self.assertEqual(len(logs.output), 1)
        self.assertEqual([c.args for c in enabled.call_args_list], [(False,), (True,)])
        self.session.say.assert_called_once_with("Thank you for waiting. I'm back with you.")

    def test_resume_requires_handback_and_absence_of_takeover_microphone(self):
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

    async def test_somebody_waiting_in_silence_is_told_that_nobody_has_answered(self):
        self.session.agent_state, self.session.user_state = "listening", "away"
        self.room.remote_participants.clear()
        def after(seconds, phase="fallback", urgent=True):
            self.agent.sound_at -= seconds
            self.session.say.reset_mock()
            self.agent.still_waiting({"phase": phase, "urgentRecorded": urgent})
            return self.session.say.call_args and self.session.say.call_args.args[0]
        self.assertIsNone(after(20))
        self.assertIn("cannot send an ambulance", after(6))
        self.assertIsNone(after(30))                        # not over and over
        self.assertIn("112", after(16))
        self.session.user_state = "speaking"
        self.assertIsNone(after(60))                        # never over the caller
        self.session.user_state = "listening"
        self.assertIsNone(after(0, "accepted"))
        self.assertIsNone(after(100, None))
        self.agent.sound_at = time.monotonic()
        self.assertIsNone(after(30, "requested", False))
        self.assertNotIn("112", after(31, "requested", False))
        self.agent.hindi = True
        self.assertIn("एम्बुलेंस नहीं भेज सकती", after(50))

    async def test_a_faint_voice_is_asked_only_while_we_are_listening(self):
        microphone = SimpleNamespace(muted=False, source=rtc.TrackSource.SOURCE_MICROPHONE)
        self.room.remote_participants.clear()
        self.room.remote_participants["p"] = SimpleNamespace(identity="patient-1", track_publications={"m": microphone})
        with patch.object(self.agent, "audio_check", new=AsyncMock()) as check:
            for agent, user, muted, asked in (("speaking", "listening", False, 0), ("listening", "speaking", False, 0),
                                              ("listening", "listening", True, 0), ("listening", "listening", False, 1)):
                self.session.agent_state, self.session.user_state, microphone.muted = agent, user, muted
                self.agent.faint_voice()
                await asyncio.sleep(0)
                self.assertEqual(check.await_count, asked, (agent, user, muted))
        check.assert_awaited_with("fading_speech", microphone)

    async def test_failed_audio_check_does_not_announce_staff_or_disable_later_checks(self):
        self.session.agent_state = "listening"
        self.session.user_state = "listening"
        self.session.say.return_value.wait_for_playout = AsyncMock()
        publication = SimpleNamespace(muted=False)
        responses = [Mock() for _ in range(3)]
        responses[0].json.return_value = {"action": "ask"}
        responses[1].json.return_value = {"action": "ask", "check_id": 1}
        responses[2].json.return_value = []
        with patch.dict("os.environ", SERVICE_TOKEN="test"), patch("worker.httpx.AsyncClient") as client, \
                patch("worker.asyncio.sleep", new=AsyncMock()), self.assertLogs(level="WARNING"):
            client.return_value.__aenter__.return_value.post = AsyncMock(side_effect=responses)
            await self.agent.audio_check("repeated_sound", publication)
            self.session.say.assert_not_called()
            await self.agent.audio_check("repeated_sound", publication)
        self.assertFalse(self.agent.audio_pending)
        self.assertEqual(self.session.say.call_count, 2)
        self.assertIn("couldn't confirm", self.session.say.call_args.args[0])


class ClosingAudio(IsolatedAsyncioTestCase):
    async def test_only_exact_farewell_in_correct_language(self):
        for hindi,line in worker._CLOSINGS:
            frames=[f async for f in worker.closing_audio(line,hindi)]
            self.assertTrue(all(f.sample_rate==22050 and f.num_channels==1 for f in frames))
            self.assertGreater(sum(f.samples_per_channel for f in frames),22050)
            self.assertIsNone(worker.closing_audio(line,not hindi))
            self.assertIsNone(worker.closing_audio("Hold on. "+line,hindi))
            self.assertIsNone(worker.closing_audio(line+" More details.",hindi))
            with patch.object(worker,"_closing_pcm",return_value=None):
                self.assertIsNone(worker.closing_audio(line,hindi))

    async def test_unrecognized_audio_falls_back(self):
        self.assertIsNone(worker._closing_pcm("en-IN","wrong digest"))
