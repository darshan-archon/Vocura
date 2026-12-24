import asyncio
import unittest

from engine.session import Session
from test_engine_playback import CALL, TEXT, TURN, Voice, settle


class Sessions(unittest.IsolatedAsyncioTestCase):
    def build(self, ready=True):
        self.voice = Voice()
        self.session = Session(CALL, self.voice.synthesize, self.voice, self.voice.send)
        self.addAsyncCleanup(self.session.close)
        if ready:
            self.session.model_warm()
            self.session.media_registered()
            self.session.snapshot(1)
        return self.voice

    async def test_ready_only_with_all_three(self):
        steps = [lambda s: s.model_warm(), lambda s: s.media_registered(), lambda s: s.snapshot(1)]
        for missing in range(3):
            self.build(ready=False)
            for n, step in enumerate(steps):
                if n != missing:
                    step(self.session)
            self.assertFalse(self.session.ready)
            self.assertIsNone(self.session.say("r1", "Hello."))
            steps[missing](self.session)
            self.assertTrue(self.session.ready)

    async def test_the_guard_checks_epoch_and_generation(self):
        self.build()
        before = self.session.generation
        self.session.speech("u1")
        self.assertIsNone(self.session.say("r1", "Which day?", generation=before))
        self.assertTrue(self.session.final("u2", "yes").interrupted)  # the withheld question was never heard
        self.assertIsNone(self.session.say("r2", "Hello.", epoch=0))
        self.assertTrue(self.session.say("r3", "Dial 112.", protected=True, generation=before))

    async def test_a_reply_refused_for_any_reason_was_not_heard(self):
        cases = {"muted": lambda s: s.mute(), "not ready": lambda s: s.media_lost(), "epoch": lambda s: None}
        for name, spoil in cases.items():
            with self.subTest(name):
                self.build()
                spoil(self.session)
                self.assertIsNone(self.session.say("r1", "Shall I book?", epoch=9 if name == "epoch" else None))
                self.session.media_registered()
                self.session.snapshot(1)
                self.assertTrue(self.session.final("u1", "yes").interrupted)
        self.build()
        await self.session.close()
        self.session.say("r1", "Shall I book?")
        self.assertFalse(self.session.playback.heard)

    async def test_a_refused_prompt_changes_nothing(self):
        self.build()
        self.session.mute()
        self.session.say("p", "Hello.", tracked=False)
        self.assertTrue(self.session.playback.heard)

    async def test_an_offer_withheld_or_cut_off_while_the_caller_talks_marks_the_yes(self):
        for withheld in (True, False):
            with self.subTest(withheld=withheld):
                self.build()
                before = self.session.generation
                self.session.speech("u2")
                self.session.say("r1", "Shall I book?", generation=before if withheld else None)
                await settle()
                self.assertTrue(self.session.final("u2", "yes").interrupted)

    async def test_takeover_stops_urgent_speech_and_mutes(self):
        voice = self.build()
        self.session.say("r1", "Dial 112. Now.", turn_id=TURN, protected=True)
        await settle()
        self.session.mute()
        await settle()
        self.assertEqual((voice.receipts(), voice.flushes), (["started", "interrupted"], 1))
        self.assertIsNone(self.session.say("r2", "Hello.", protected=True))
        self.assertIsNone(self.session.final("u1", "hello"))
        self.session.unmute()
        await settle()
        self.assertEqual(voice.played, ["Dial 112."])
        self.assertTrue(self.session.say("r3", "I'm back."))

    async def test_only_a_notice_is_spoken_while_muted(self):
        voice = self.build()
        self.session.mute()
        self.assertTrue(self.session.say("n", "The staff connection was lost.", tracked=False, notice=True))
        self.session.snapshot(1, muted=True)  # the next poll repeats the state and must not cut it off
        await settle()
        self.assertEqual((voice.played, voice.flushes), (["The staff connection was lost."], 1))

    async def test_unconfirmed_speech_needs_the_connection_but_not_a_snapshot(self):
        self.build(ready=False)
        self.session.model_warm()
        self.assertIsNone(self.session.say("r1", "Dial 112.", unconfirmed=True))
        self.session.media_registered()
        self.assertIsNone(self.session.say("r2", "Hello."))
        self.assertTrue(self.session.say("r3", "Dial 112.", unconfirmed=True))
        self.session.mute()
        self.assertIsNone(self.session.say("r4", "Dial 112.", unconfirmed=True))

    async def test_a_muted_snapshot_mutes(self):
        self.build()
        self.session.snapshot(1, muted=True)
        self.assertIsNone(self.session.say("r1", "Hello."))

    async def test_owner_change_stops_and_waits_for_a_new_snapshot(self):
        voice = self.build()
        self.session.say("r1", "Dial 112. Now.", protected=True)
        await settle()
        self.session.owner_changed(1)  # not newer: ignored
        self.assertEqual(voice.flushes, 0)
        self.session.owner_changed(2)
        await settle()
        self.assertEqual(voice.events[-1]["kind"], "playback.interrupted")
        self.assertEqual(voice.events[-1]["ownership_epoch"], 1)
        self.assertFalse(self.session.ready)
        self.assertFalse(self.session.snapshot(1))
        self.assertIsNone(self.session.say("r0", "Dial 112.", protected=True, unconfirmed=True))
        self.assertTrue(self.session.snapshot(2))
        self.assertTrue(self.session.say("r2", "Hello.", epoch=2))

    async def test_lost_media_stops_at_once_and_never_replays(self):
        voice = self.build()
        self.session.say("r1", TEXT)
        self.session.say("r2", "Queued.")
        await settle()
        self.session.media_lost()
        await settle()
        self.assertEqual((self.session.ready, voice.flushes), (False, 1))
        self.assertIsNone(self.session.say("r3", "While away."))
        self.session.media_registered()
        self.assertFalse(self.session.ready)
        self.session.snapshot(1)
        self.assertIsNone(self.session.say("r1", TEXT))
        self.assertIsNone(self.session.say("r2", "Queued."))
        await settle()
        self.assertEqual(voice.played, ["One."])
        self.assertEqual((voice.receipts(), voice.receipts("r2")), (["started", "unknown"], ["unknown"]))

    async def test_close_during_playback_is_idempotent(self):
        voice = self.build()
        self.session.say("r1", "Dial 112. Now.", protected=True)
        await settle()
        await self.session.close()
        await self.session.close()
        self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})
        self.assertEqual(voice.receipts(), ["started", "interrupted"])
        self.session.model_warm()
        self.assertFalse(self.session.ready)
        self.assertIsNone(self.session.say("r2", "Hello."))
        self.assertIsNone(self.session.final("u1", "hello"))


if __name__ == "__main__":
    unittest.main()
