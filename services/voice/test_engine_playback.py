import asyncio
import unittest
from datetime import datetime, timezone

from engine import events
from engine.playback import Playback, phrases

CALL = "bcdf90bd-912c-42db-a76b-c0918d2980ae"
TURN = "b52087b3-3555-4885-9379-206ac4025d61"
TEXT = "One. Two. Three."


async def settle():
    for _ in range(30):
        await asyncio.sleep(0)


class Voice:
    """Fake synthesizer, sink and event sender. `hold_*` leaves a step pending until the test releases it."""

    def __init__(self, hold_synth=False, hold_play=True):
        self.hold_synth, self.hold_play = hold_synth, hold_play
        self.synthesizing, self.playing, self.played, self.events = [], [], [], []
        self.synthesized, self.cancelled, self.flushes = [], [], 0

    async def synthesize(self, phrase):
        self.synthesized.append(phrase)
        if self.hold_synth:
            gate = asyncio.get_running_loop().create_future()
            self.synthesizing.append(gate)
            try:
                await gate
            except asyncio.CancelledError:
                self.cancelled.append(phrase)
                raise
        return phrase

    async def play(self, audio, protected):
        self.played.append(audio)
        if not self.hold_play:
            return True
        gate = asyncio.get_running_loop().create_future()
        self.playing.append(gate)
        return await gate

    def flush(self):
        self.flushes += 1

    async def send(self, event):
        self.events.append(events.validate(event))

    async def finish(self, confirmed=True):
        """The sink reports the end of the phrase now playing."""
        await settle()
        self.playing[-1].set_result(confirmed)
        await settle()

    def receipts(self, response_id="r1"):
        return [event["kind"].removeprefix("playback.") for event in self.events
                if event["payload"]["response_id"] == response_id]


class Phrases(unittest.TestCase):
    def test_sentences_in_english_and_hindi(self):
        self.assertEqual(phrases("Hello. How are you? Fine!"), ["Hello.", "How are you?", "Fine!"])
        self.assertEqual(phrases("नमस्ते। मैं यहाँ हूँ।क्या चाहिए?"), ["नमस्ते।", "मैं यहाँ हूँ।", "क्या चाहिए?"])
        self.assertEqual(phrases("First line\nSecond line"), ["First line", "Second line"])
        self.assertEqual(phrases('He said "stop." Then left.'), ['He said "stop."', "Then left."])
        self.assertEqual(phrases("  "), [])

    def test_abbreviations_times_amounts_references_and_digits_stay_whole(self):
        for text in ("Dr. A. K. Sharma is free.", "डॉ. शर्मा उपलब्ध हैं।", "Come at 10.30 a.m. tomorrow.",
                     "The fee is Rs. 1,500.50 only.", "Your reference is V-1A2B3C4D5E.", "Call 98765 43210 now.",
                     "Your token is No. 14 today.", "Write to desk@hospital.example.org today.",
                     "1. Bring your reports.", "Mr. and Mrs. Rao, i.e. both."):
            with self.subTest(text):
                self.assertEqual(phrases(text), [text])

    def test_initials_short_forms_and_digit_runs_stay_whole(self):
        for text in ("Dr. A.K. Rao is free.", "Dr. R.K. Gupta is free.", "Smt. Rao is here.",
                     "Call ext. 204 for help.", "Room No. B12 is open.", "Tel. 044 2345", "Reference V.O.C. 12",
                     "डा. शर्मा उपलब्ध हैं।", "ए. के. शर्मा से मिलें।", "एम.डी. हैं", "एम. डी. हैं", "क्र. 5 पर जाएँ।",
                     "Come on 12. 5. 2026", "Your code is 4. 7. 2. 9."):
            with self.subTest(text):
                self.assertEqual(phrases(text), [text])

    def test_a_hindi_verb_can_end_a_sentence(self):
        self.assertEqual(phrases("समय तक है. कृपया आएँ."), ["समय तक है.", "कृपया आएँ."])

    def test_nothing_without_a_letter_or_digit_is_spoken(self):
        self.assertEqual(phrases("Wait...\n- \nOk\n*** \n।"), ["Wait...", "Ok"])

    def test_a_number_can_end_a_sentence(self):
        self.assertEqual(phrases("Go to room 12. Then wait."), ["Go to room 12.", "Then wait."])
        self.assertEqual(phrases("No. We are closed."), ["No.", "We are closed."])


class Base(unittest.IsolatedAsyncioTestCase):
    def build(self, voice=None, **options):
        self.voice = voice or Voice()
        self.playback = Playback(CALL, self.voice.synthesize, self.voice, self.voice.send,
                                 clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc), **options)
        self.addAsyncCleanup(self.playback.close)
        return self.voice


class Play(Base):
    async def test_order_one_ahead_and_completion_only_after_the_last_phrase(self):
        voice = self.build()
        reply = self.playback.say("r1", TEXT, turn_id=TURN)
        await settle()
        self.assertEqual((voice.synthesized, voice.played), (["One.", "Two."], ["One."]))
        await voice.finish()
        await voice.finish()
        self.assertEqual(voice.receipts(), ["started"])
        await voice.finish()
        self.assertEqual(voice.played, ["One.", "Two.", "Three."])
        self.assertEqual(voice.receipts(), ["started", "completed"])
        self.assertEqual(await reply.wait(), "completed")
        self.assertEqual(voice.events[0]["occurred_at"], "2026-01-01T00:00:00.000000Z")

    async def test_stop_during_synthesis(self):
        voice = self.build(Voice(hold_synth=True))
        self.playback.say("r1", TEXT)
        await settle()
        self.playback.stop()
        await settle()
        self.assertEqual((voice.cancelled, voice.played, voice.flushes), (["One."], [], 1))
        self.assertEqual(voice.receipts(), ["interrupted"])

    async def test_stop_while_waiting_between_phrases_cancels_the_next(self):
        voice = self.build(Voice(hold_synth=True))
        self.playback.say("r1", TEXT)
        await settle()
        voice.synthesizing[0].set_result(None)
        await settle()
        await voice.finish()  # "Two." is still being synthesised
        self.playback.stop()
        await settle()
        self.assertEqual((voice.cancelled, voice.played), (["Two."], ["One."]))
        self.assertEqual(voice.receipts(), ["started", "interrupted"])
        self.assertEqual(voice.events[-1]["payload"]["last_completed_phrase"], 0)

    async def test_stop_at_the_very_end_is_never_completed(self):
        voice = self.build()
        self.playback.say("r1", "Only one.")
        await settle()
        voice.playing[0].set_result(True)  # confirmed, but the player has not yet run
        self.playback.stop()
        await settle()
        self.assertEqual(voice.receipts(), ["started", "interrupted"])

    async def test_stop_after_completion_changes_nothing(self):
        voice = self.build()
        self.playback.say("r1", "Only one.")
        await voice.finish()
        self.playback.stop()
        await settle()
        self.assertEqual((voice.receipts(), voice.flushes), (["started", "completed"], 0))

    async def test_a_stopped_response_is_never_reopened(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        await settle()
        self.playback.stop()
        self.assertIsNone(self.playback.say("r1", TEXT))
        await settle()
        self.assertEqual(voice.played, ["One."])

    async def test_protected_speech_ignores_ordinary_stop_but_not_a_hard_one(self):
        voice = self.build()
        self.playback.say("r1", "Dial 112. Now.", protected=True)
        self.playback.say("r2", "Ordinary.")
        await settle()
        self.playback.stop()
        await settle()
        self.assertEqual((voice.flushes, voice.receipts(), voice.receipts("r2")),
                         (0, ["started"], ["interrupted"]))
        self.playback.stop(hard=True)
        await settle()
        self.assertEqual((voice.flushes, voice.receipts()), (1, ["started", "interrupted"]))

    async def test_protected_speech_queued_behind_a_stopped_reply_still_plays(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        await settle()
        self.playback.stop()
        self.playback.say("r2", "Dial 112.", protected=True)
        await settle()
        self.assertEqual(voice.played, ["One.", "Dial 112."])

    async def test_a_protected_message_stops_ordinary_speech_before_it_queues(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        self.playback.say("r2", "Waiting.")
        await settle()
        self.playback.say("u", "Dial 112.", protected=True)
        await settle()
        self.assertEqual((voice.played, voice.flushes), (["One.", "Dial 112."], 1))
        self.assertEqual((voice.receipts(), voice.receipts("r2")), (["started", "interrupted"], ["interrupted"]))

    async def test_urgent_speech_waits_only_for_earlier_urgent_speech(self):
        voice = self.build()
        for name, text in (("r1", "Parking is outside."), ("r2", "Booked."), ("n", "Staff are listening.")):
            self.playback.say(name, text, lasting=True)
        await settle()
        for name, text in (("u1", "Dial 112."), ("u2", "Stay on the line.")):
            self.playback.say(name, text, protected=True)
        for _ in range(4):
            await voice.finish()
        self.assertEqual(voice.played, ["Parking is outside.", "Dial 112.", "Stay on the line.", "Booked.",
                                        "Staff are listening."])

    async def test_slow_sink_holds_synthesis_to_one_ahead(self):
        voice = self.build()
        self.playback.say("r1", "Go. Run. Sit. Eat. Rest.")
        await settle()
        self.assertEqual(len(voice.synthesized), 2)

    async def test_queue_bound_refuses_visibly_but_never_urgent(self):
        voice = self.build(limit=2)
        accepted = [bool(self.playback.say(f"r{n}", "Hello.")) for n in range(1, 5)]
        self.assertEqual(accepted, [True, True, True, False])  # one playing, two waiting
        self.assertTrue(self.playback.say("urgent", "Dial 112.", protected=True))
        self.assertFalse(self.playback.heard)

    async def test_whole_plays_the_reply_as_one_phrase(self):
        voice = self.build(whole=True)
        self.playback.say("r1", TEXT)
        await voice.finish()
        self.assertEqual((voice.played, voice.receipts()), ([TEXT], ["started", "completed"]))

    async def test_a_waiting_lasting_response_survives_the_caller_but_not_a_hard_stop(self):
        for hard, played in ((False, ["One.", "Staff are listening."]), (True, ["One."])):
            with self.subTest(hard=hard):
                voice = self.build()
                self.playback.say("r1", TEXT)
                self.playback.say("r2", "Queued.")
                self.playback.say("n", "Staff are listening.", tracked=False, lasting=True)
                await settle()
                self.playback.stop(hard=hard)
                await settle()
                self.assertEqual(voice.played, played)

    async def test_a_sink_cut_off_during_urgent_speech_ends_it_as_interrupted(self):
        voice = self.build()

        async def cut(audio, protected):
            voice.played.append(audio)
            self.playback.stop(cut=True)
            return False
        voice.play = cut
        self.playback.say("r1", "Dial 112. Now.", protected=True)
        await settle()
        self.assertEqual((voice.played, voice.flushes, voice.receipts()), (["Dial 112."], 1, ["started", "interrupted"]))
        self.assertIsNone(self.playback.current)

    async def test_a_failed_or_cancelled_synthesis_is_never_completed(self):
        for error in (RuntimeError("synthesis"), asyncio.CancelledError()):
            with self.subTest(type(error).__name__):
                voice = self.build(Voice(hold_synth=True, hold_play=False))
                self.playback.say("r1", "One. Two.")
                await settle()
                voice.synthesizing[0].set_result(None)
                await settle()
                voice.synthesizing[1].set_exception(error)
                await settle()
                self.assertEqual(voice.receipts(), ["started", "unknown"])

    async def test_an_unconfirmed_or_broken_sink_is_unknown(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        await voice.finish(False)
        self.playback.say("r2", "Next.")
        await settle()
        voice.playing[-1].set_exception(OSError("sink"))
        await settle()
        self.assertEqual((voice.receipts(), voice.receipts("r2")),
                         (["started", "unknown"], ["started", "unknown"]))
        self.assertEqual(voice.played, ["One.", "Next."])

    async def test_close_during_playback_leaves_no_task(self):
        voice = self.build()
        self.playback.say("r1", TEXT)
        self.playback.say("r2", "Waiting.")
        await settle()
        await asyncio.gather(self.playback.close(), self.playback.close())
        self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})
        self.assertEqual((voice.receipts(), voice.receipts("r2")), (["started", "interrupted"], ["interrupted"]))
        self.assertIsNone(self.playback.say("r3", "Late."))

    async def test_close_is_bounded_when_the_sink_swallows_cancellation(self):
        voice = self.build(grace=0.01)
        release = asyncio.Event()

        async def stubborn(audio, protected):
            while not release.is_set():
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    pass
            return True
        voice.play = stubborn
        self.playback.say("r1", "Hello.")
        await settle()
        closing = asyncio.create_task(self.playback.close())
        done, _ = await asyncio.wait({closing}, timeout=1)
        release.set()
        await closing
        await settle()
        self.assertTrue(done)
        self.assertEqual(voice.receipts(), ["started", "interrupted"])

    async def test_a_stuck_sender_delays_neither_stop_nor_close(self):
        voice = self.build(grace=0)

        async def stuck(event):
            await asyncio.Future()
        self.playback.send = stuck
        self.playback.say("r1", TEXT)
        await settle()
        self.playback.stop()
        self.assertEqual(voice.flushes, 1)
        await self.playback.close()
        self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})

    async def test_a_bad_identifier_is_refused_before_anything_plays(self):
        voice = self.build()
        with self.assertRaises(events.Invalid):
            self.playback.say("has space", "Hello.")
        await settle()
        self.assertEqual(voice.played, [])


if __name__ == "__main__":
    unittest.main()
