import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import sarvam_keys

try:
    import worker
except ImportError:  # needs the voice requirements (livekit); run in the voice container
    worker = None


class KeyOrderTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.notes = Path(self.folder.name) / "failures.json"

    def tearDown(self):
        self.folder.cleanup()

    def test_both_keys_are_used_in_the_order_given_and_blank_or_repeated_ones_are_dropped(self):
        self.assertEqual(sarvam_keys.configured({"SARVAM_API_KEY": " a ", "SARVAM_API_KEY_2": "b"}), ["a", "b"])
        self.assertEqual(sarvam_keys.configured({"SARVAM_API_KEY": "a", "SARVAM_API_KEY_2": " "}), ["a"])
        self.assertEqual(sarvam_keys.configured({"SARVAM_API_KEY": "a", "SARVAM_API_KEY_2": "a"}), ["a"])

    def test_a_key_that_ran_out_goes_to_the_back_until_it_works_again(self):
        self.assertEqual(sarvam_keys.in_order(["a", "b"], self.notes), ["a", "b"])
        sarvam_keys.note("a", False, self.notes, now=lambda: 100)
        self.assertEqual(sarvam_keys.in_order(["a", "b"], self.notes), ["b", "a"])
        sarvam_keys.note("b", False, self.notes, now=lambda: 200)
        self.assertEqual(sarvam_keys.in_order(["a", "b"], self.notes), ["a", "b"])  # a failed longest ago
        sarvam_keys.note("b", True, self.notes)
        self.assertEqual(sarvam_keys.in_order(["a", "b"], self.notes), ["b", "a"])

    def test_the_third_key_is_used_when_the_first_two_have_run_out(self):
        keys = sarvam_keys.configured({"SARVAM_API_KEY": "a", "SARVAM_API_KEY_2": "b", "SARVAM_API_KEY_3": "c"})
        self.assertEqual(keys, ["a", "b", "c"])
        sarvam_keys.note("a", False, self.notes, now=lambda: 100)
        sarvam_keys.note("b", False, self.notes, now=lambda: 200)
        self.assertEqual(sarvam_keys.in_order(keys, self.notes), ["c", "a", "b"])

    def test_only_the_named_keys_are_read(self):
        env = {"SARVAM_API_KEY": "sk_one", "SARVAM_API_KEY_2": "sk_two", "OTHER": "sk_other"}
        keys = sarvam_keys.configured(env, ("SARVAM_API_KEY_2", "OTHER"))
        self.assertEqual(keys, ["sk_two"])
        self.assertIs(type(keys[0]), str)  # the older cloud path hands these to a library that may call str()

    def test_a_hidden_key_shows_only_when_it_is_encoded_for_the_wire(self):
        key = sarvam_keys.Key("sk_secret")
        shown = f"{key} {key!r} {key!s} {key:>40} {[key]} {str(key)} %s {{}}".format(key) % key
        self.assertNotIn("sk_secret", shown)
        self.assertEqual((key, key.encode(), sarvam_keys.tag(key)), ("sk_secret", b"sk_secret", sarvam_keys.tag("sk_secret")))

    def test_the_note_holds_no_key(self):
        sarvam_keys.note("sk_secret_value", False, self.notes, now=lambda: 1)
        written = self.notes.read_text()
        self.assertNotIn("sk_secret_value", written)
        self.assertEqual(list(json.loads(written)), [sarvam_keys.tag("sk_secret_value")])

    def test_calls_that_start_together_do_not_lose_each_others_notes(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.json"
            keys = [f"key-{n}" for n in range(60)]
            with ThreadPoolExecutor(12) as calls:
                list(calls.map(lambda key: sarvam_keys.note(key, False, path), keys))
            self.assertEqual(set(sarvam_keys.failures(path)), {sarvam_keys.tag(key) for key in keys})

    def test_an_unreadable_note_changes_nothing(self):
        self.notes.write_text("not json")
        self.assertEqual(sarvam_keys.in_order(["a", "b"], self.notes), ["a", "b"])


@unittest.skipIf(worker is None, "voice requirements not installed")
class SpeechFailoverTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.original = sarvam_keys.NOTES
        sarvam_keys.NOTES = Path(self.folder.name) / "failures.json"

    def tearDown(self):
        sarvam_keys.NOTES = self.original
        self.folder.cleanup()

    def test_bilingual_one_listener_has_exhaustion_events(self):
        import cloud_speech
        recognizer, _, _, _ = cloud_speech.speech("en-IN", keys=["synthetic-only"])
        self.assertIsInstance(recognizer, worker.stt.FallbackAdapter)
        self.assertEqual(len(recognizer._stt_instances),1)

    def test_used_up_keys_come_after_both_voices_of_the_good_ones(self):
        import cloud_speech
        keys = ["one", "two", "three"]
        sarvam_keys.note("two", False)
        order = [(v._opts.api_key, v._opts.model) for v in cloud_speech.speech("en-IN", keys=keys)[1]._tts_instances[:-1]]
        self.assertEqual([key for key, _ in order], ["one", "three", "one", "three", "two", "two"])

    def test_a_refusal_for_credit_is_remembered_for_the_next_call(self):
        import cloud_speech

        async def run():
            voice = cloud_speech.speech("en-IN", keys=["one", "two"])[1]
            voice.line.failed(voice._tts_instances[0], worker.tts.fallback_adapter.APIConnectionError("blip"))
            self.assertEqual(sarvam_keys.failures(), {})
            voice.line.failed(voice._tts_instances[0], cloud_speech.spare_voice.APIStatusError("out", status_code=402))
            self.assertEqual([s.available for s in voice._status], [False, True, False, True, True])
            self.assertEqual(sarvam_keys.in_order(["one", "two"]), ["two", "one"])
        import asyncio
        asyncio.run(run())

    def test_one_key_uses_sarvam_directly(self):
        recognizer, speech = worker.sarvam_speech("en-IN", ["only"])
        self.assertEqual((recognizer._api_key, speech._opts.api_key), ("only", "only"))

    def test_two_keys_fall_over_and_remember_which_one_failed(self):
        recognizer, speech = worker.sarvam_speech("hi-IN", ["first", "second"])
        self.assertIsInstance(recognizer, worker.stt.FallbackAdapter)
        self.assertIsInstance(speech, worker.tts.FallbackAdapter)
        first = recognizer._stt_instances[0]
        self.assertEqual([s._api_key for s in recognizer._stt_instances], ["first", "second"])
        self.assertEqual([t._opts.api_key for t in speech._tts_instances], ["first", "second"])
        recognizer.emit("stt_availability_changed", SimpleNamespace(stt=first, available=False))
        again, voice = worker.sarvam_speech("hi-IN", ["first", "second"])
        self.assertEqual([s._api_key for s in again._stt_instances], ["second", "first"])
        self.assertEqual([t._opts.api_key for t in voice._tts_instances], ["second", "first"])


if __name__ == "__main__":
    unittest.main()
