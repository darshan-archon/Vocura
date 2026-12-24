import unittest

from engine.interruption import Interruption
from test_engine_playback import TEXT, Base, settle


class Interrupting(Base):
    def build(self):
        voice = super().build()
        self.ears = Interruption(self.playback)
        return voice

    async def test_the_early_yes_stops_playback_and_is_marked(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        await settle()
        self.ears.speech("u1")
        turn = self.ears.final("u1", "yes")
        await settle()
        self.assertEqual((turn.text, turn.interrupted), ("yes", True))
        self.assertEqual(voice.receipts(), ["started", "interrupted"])

    async def test_a_yes_too_short_to_stop_playback_is_still_marked(self):
        voice = self.build()
        self.playback.say("r1", "Only one.")
        await settle()
        self.ears.speech("u1")
        self.assertEqual(voice.flushes, 0)
        await voice.finish()
        self.assertTrue(self.ears.final("u1", "yes").interrupted)

    async def test_a_yes_begun_before_the_offer_and_ended_after_it_is_marked(self):
        voice = self.build()
        self.playback.say("r1", "Which day?")
        await voice.finish()
        self.ears.speech("u1")
        self.playback.say("r2", "Shall I book?")
        await voice.finish()
        self.assertTrue(self.ears.final("u1", "yes").interrupted)

    async def test_a_fresh_yes_after_completion_is_not_marked(self):
        voice = self.build()
        self.playback.say("r1", "Only one.")
        await settle()
        self.ears.speech("noise")
        await voice.finish()
        self.ears.speech("u1")
        self.assertFalse(self.ears.final("u1", "yes").interrupted)

    async def test_speech_after_a_stopped_reply_stays_marked_until_one_completes(self):
        self.build()
        self.playback.say("r1", TEXT)
        await settle()
        self.playback.stop()
        await settle()
        self.assertTrue(self.ears.final("u2", "yes").interrupted)

    async def test_untracked_prompts_do_not_change_what_was_heard(self):
        voice = self.build()
        self.playback.say("r1", "Only one.")
        await voice.finish()
        self.playback.say("hold", "One moment.", tracked=False)
        self.assertFalse(self.ears.final("u1", "yes").interrupted)

    async def test_an_id_open_while_the_reply_is_cut_off_is_still_marked(self):
        voice = self.build()
        self.assertTrue(self.ears.speech("u1"))  # nothing is playing yet
        self.playback.say("r1", TEXT)
        await settle()
        self.assertTrue(self.ears.final("u1", "yes").interrupted)
        self.assertEqual(voice.flushes, 1)

    async def test_words_under_a_closed_id_are_never_lost(self):
        self.build()
        first = self.ears.final("u1", "my father")
        second = self.ears.final("u1", "has chest pain")
        self.assertEqual((first.text, second.text), ("my father", "has chest pain"))
        self.assertNotEqual(first.utterance_id, second.utterance_id)
        self.assertIsNone(self.ears.final("u1", "has chest pain"))
        self.assertIsNone(self.ears.final("u1", "my father"))

    async def test_speech_under_a_closed_id_is_still_marked(self):
        self.build()
        self.ears.final("u1", "book")
        self.playback.say("r1", TEXT)
        await settle()
        self.assertTrue(self.ears.speech("u1"))
        self.assertTrue(self.ears.final("u1", "yes").interrupted)

    async def test_an_empty_final_closes_the_utterance_and_stops_nothing(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        await settle()
        self.assertIsNone(self.ears.final("u1", "  "))
        self.assertIsNone(self.ears.final("u1", "  "))
        self.assertEqual(voice.flushes, 0)
        self.assertEqual(self.ears.final("u1", "yes").text, "yes")


if __name__ == "__main__":
    unittest.main()
