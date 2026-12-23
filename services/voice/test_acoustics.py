import asyncio
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import Mock, AsyncMock, PropertyMock, patch

from acoustics import Pattern, Monitor


class PatternTests(TestCase):
    def test_silence_background_noise_laughter_and_single_burst(self):
        for scores in ({}, {"Music":.8,"Cough":.7}, {"Snoring":.7,"Gasp":.6},
                       {"Laughter":.7,"Cough":.4}, {"Sneeze":.8,"Wheeze":.5},
                       {"Baby cry, infant cry":.9,"Crying, sobbing":.7}):
            p = Pattern()
            for i in range(20):
                self.assertIsNone(p.sample(scores,-24,i*.48))
        p = Pattern()
        for stamp in (0,.48,.96,1.44,16):
            self.assertIsNone(p.sample({"Cough":.8},-22,stamp))

    def test_repetition_cooldown_and_reset(self):
        p = Pattern()
        self.assertIsNone(p.sample({"Cough":.8},-20,0))
        self.assertEqual(p.sample({"Wheeze":.7},-22,3),"repeated_sound")
        self.assertIsNone(p.sample({"Gasp":.8},-22,6))
        self.assertIsNone(p.sample({"Gasp":.8},-22,24))
        p.reset()
        self.assertIsNone(p.sample({"Gasp":.8},-22,27))

    def test_stable_quiet_speech_vs_relative_change(self):
        p = Pattern()
        for i in range(12):
            self.assertIsNone(p.sample({"Speech":.85},-46,i))
        p = Pattern()
        for i in range(8):
            self.assertIsNone(p.sample({"Speech":.8},-20,i))
        for i in range(4):
            self.assertIsNone(p.sample({"Speech":.8},-39,i+8))
        self.assertEqual(p.sample({"Speech":.7},-40,12),"fading_speech")


    def test_other_people_in_the_room_are_not_a_caller_fading_away(self):
        # A crowd 16 dB below the caller, who speaks for a few seconds, waits for the answer, speaks again. A test call
        # like this was asked "Can you hear me?" and then sent to staff for answering with a date of birth.
        crowd, caller = [-37, -35, -38, -36, -34, -37], [-20, -21, -19, -20, -22, -20, -21]
        for opening in ([], crowd * 2):
            p, now = Pattern(), 0
            for level in [*opening, *caller, *caller, *crowd[:3], *caller, *(crowd * 4), *caller, *(crowd * 4)]:
                now += .5
                self.assertIsNone(p.sample({"Speech":.8}, level, now))

    def test_a_caller_who_fades_is_still_noticed_in_a_room_with_people(self):
        p, now, cues = Pattern(), 0, []
        for level in [*([-48] * 8), *([-18] * 14), *([-48] * 3), *([-19] * 6), *([-36] * 6)]:
            now += .5
            cues.append(p.sample({"Speech":.8}, level, now))
        self.assertIn("fading_speech", cues)


class WorkflowTests(IsolatedAsyncioTestCase):
    async def test_cough_caption_cannot_answer_an_active_check(self):
        import worker
        agent = worker.Receptionist(SimpleNamespace(name="fixture",remote_participants={}), "en-IN", Mock())
        agent.audio_pending = agent.checked_in = True
        for phrase in ("Cough Cough", " [COUGHING] ", "खांसी, खांसी।", "(coughs)", "खाँसी"):
            with self.assertRaises(worker.StopResponse):
                await agent.on_user_turn_completed(None, SimpleNamespace(text_content=phrase))
            self.assertTrue(agent.checked_in)
            self.assertEqual(agent.turn_count, 0)

    async def test_ordinary_turn_and_any_extra_word_always_reach_server(self):
        import os
        import worker
        agent = worker.Receptionist(SimpleNamespace(name="fixture",remote_participants={}), "hi-IN", Mock())
        session = Mock()
        with patch.object(worker.Receptionist,"session",new_callable=PropertyMock,return_value=session), \
                patch.dict(os.environ,SERVICE_TOKEN="fixture"), patch("worker.httpx.AsyncClient") as client:
            response = Mock()
            response.json.return_value = {"reply":""}
            post = AsyncMock(return_value=response)
            client.return_value.__aenter__.return_value.post = post
            for active, phrase in [(False,"Cough Cough"), (True,"cough help"), (True,"cough chest pain"),
                                   (True,"खांसी साँस नहीं आ रही"), (True,"gasping"), (True,"I can hear you")]:
                agent.audio_pending = active
                with self.assertRaises(worker.StopResponse):
                    await agent.on_user_turn_completed(None, SimpleNamespace(text_content=phrase))
                self.assertEqual(post.await_args.kwargs["json"]["text"], phrase)
            self.assertEqual(post.await_count, 6)
            self.assertEqual(agent.turn_count, 6)


    async def test_filter_staff_and_non_microphone_sources(self):
        from livekit import rtc
        m=Monitor(None,lambda:True,AsyncMock())
        m.caller="demo-test"
        m.attach(Mock(),Mock(),SimpleNamespace(identity="staff-test"))
        m.attach(Mock(),SimpleNamespace(source=rtc.TrackSource.SOURCE_SCREENSHARE_AUDIO),
                 SimpleNamespace(identity=m.caller))
        self.assertFalse(m.tasks)

    async def test_response_or_takeover_during_check_suppresses_review(self):
        import worker
        import os
        for action in ("answer","takeover","muted","none","noise","late_reply","late_mute"):
            agent=worker.Receptionist(SimpleNamespace(name="fixture",remote_participants={}),"en-IN",Mock())
            session=Mock(agent_state="listening",user_state="listening")
            publication=Mock(muted=False)
            session.say.return_value.wait_for_playout=AsyncMock()
            waits = []
            async def change(delay):
                waits.append(delay)
                if action in ("noise", "late_reply", "late_mute"):
                    session.user_state = "speaking"
                    if delay == 8 and action == "late_reply":
                        agent.turn_count += 1
                    if delay == 8 and action == "late_mute":
                        publication.muted = True
                if action=="answer":
                    agent.turn_count+=1
                if action=="takeover":
                    agent.transfer_phase="connected"
                if action=="muted":
                    publication.muted=True
            responses=[Mock(),Mock()]
            responses[0].json.return_value={"action":"ask","check_id":123}
            responses[1].json.return_value={"action":"review"}
            with patch.object(worker.Receptionist,"session",new_callable=PropertyMock,return_value=session), \
                    patch.dict(os.environ,SERVICE_TOKEN="fixture"), patch("worker.asyncio.sleep",side_effect=change), \
                    patch("worker.httpx.AsyncClient") as client:
                post=AsyncMock(side_effect=responses)
                client.return_value.__aenter__.return_value.post=post
                await agent.audio_check("repeated_sound",publication)
                self.assertFalse(agent.audio_pending)
                self.assertEqual(waits, [12, 8] if action in ("noise","late_reply","late_mute") else [12])
                self.assertEqual(post.await_count, 2 if action in ("none","noise") else 1)
                self.assertEqual(session.say.call_count, post.await_count)
                self.assertEqual(post.await_args_list[0].kwargs["json"],{"cue":"repeated_sound"})
