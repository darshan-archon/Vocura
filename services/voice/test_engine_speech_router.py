import asyncio
import threading
import unittest
from types import SimpleNamespace

from engine import speech_router as sr


class Factory:
    """Stands in for the LiveKit factories: (recognizer, speech) for a language."""

    def __init__(self):
        self.loads = 0

    def __call__(self):
        self.loads += 1

        async def recognize(audio):
            if audio == "broken":
                raise RuntimeError("secret")
            return SimpleNamespace(alternatives=[SimpleNamespace(text="hello " + audio, confidence=0.0)])

        async def collect():
            return b"frame"
        return lambda language: (SimpleNamespace(recognize=recognize),
                                 SimpleNamespace(synthesize=lambda text: SimpleNamespace(collect=collect)))


class Settings(unittest.TestCase):
    def test_defaults_are_local_with_no_remote(self):
        for env in ({}, {"V2S_REMOTE_SERVICES": "none"}, {"V2S_REMOTE_SERVICES": "", "V2S_STT": "local"}):
            self.assertEqual(sr.Settings.read(env), sr.Settings("local", "local"))

    def test_unknown_values_refuse_to_start(self):
        for env in ({"V2S_STT": "sarvam"}, {"V2S_TTS": "nobody"}, {"V2S_REMOTE_SERVICES": "sarvam"}):
            with self.subTest(env=env), self.assertRaises(SystemExit):
                sr.Settings.read(env)

    def test_a_remote_recognizer_needs_registering_enabling_choosing_and_a_budget(self):
        env = {"V2S_STT": "sarvam", "V2S_REMOTE_SERVICES": "sarvam", "V2S_MAX_REMOTE_COST_PER_CALL": "0.5",
               "V2S_MAX_REMOTE_COST_PER_DAY": "2"}
        self.assertEqual(sr.Settings.read(env, registered=("sarvam",)),
                         sr.Settings("sarvam", "local", frozenset({"sarvam"}), 500_000, 2_000_000))
        self.assertEqual(sr.Settings.read({}, registered=("sarvam",)), sr.Settings("local", "local"))
        for change in ({"V2S_REMOTE_SERVICES": "none"}, {"V2S_REMOTE_SERVICES": "sarvam,other"}, {"V2S_TTS": "sarvam"},
                       {"V2S_MAX_REMOTE_COST_PER_CALL": "0"}, {"V2S_MAX_REMOTE_COST_PER_DAY": ""},
                       {"V2S_MAX_REMOTE_COST_PER_DAY": "NaN"}, {"V2S_MAX_REMOTE_COST_PER_CALL": "-1"}):
            with self.subTest(change=change), self.assertRaises(SystemExit):
                sr.Settings.read({**env, **change}, registered=("sarvam",))


class Local(unittest.IsolatedAsyncioTestCase):
    async def test_recognize_and_synthesize_load_once_and_only_when_needed(self):
        factory = Factory()
        adapter = sr.LocalSpeechAdapter(factory, installed=lambda: None)
        self.assertEqual((adapter.ready(), factory.loads), (True, 0))
        self.assertEqual(await adapter.recognize("audio", "hi-IN"), sr.Transcript("hello audio", True, None))
        self.assertEqual(await adapter.synthesize("hi", "en-IN"), b"frame")
        self.assertEqual(factory.loads, 1)

    async def test_the_language_heard_is_kept(self):
        async def recognize(audio):
            return SimpleNamespace(alternatives=[SimpleNamespace(text="haan", confidence=0.5, language="hi")])
        adapter = sr.LocalSpeechAdapter(lambda: lambda language: (SimpleNamespace(recognize=recognize), None))
        self.assertEqual(await adapter.recognize("audio", "en-IN"), sr.Transcript("haan", True, 0.5, "hi"))

    async def test_errors_are_typed(self):
        adapter = sr.LocalSpeechAdapter(Factory())
        with self.assertRaises(sr.Failed) as caught:
            await adapter.recognize("broken", "en-IN")
        self.assertEqual((str(caught.exception), caught.exception.__suppress_context__), ("unavailable", True))

    def test_missing_files_are_not_ready(self):
        def missing():
            raise OSError("secret path")
        self.assertFalse(sr.LocalSpeechAdapter(installed=missing).ready())

    async def test_concurrent_callers_of_a_failing_load_all_get_not_ready_and_it_retries(self):
        working, broken = Factory(), [True]

        def factory():
            if broken:
                raise OSError("secret path")
            return working()
        adapter = sr.LocalSpeechAdapter(factory)
        found = await asyncio.gather(*[adapter.synthesize("hi", "en-IN") for _ in range(3)], return_exceptions=True)
        self.assertEqual([getattr(error, "code", error) for error in found], ["not_ready"] * 3)
        broken.clear()
        self.assertEqual(await adapter.synthesize("hi", "en-IN"), b"frame")

    async def test_a_load_outlasting_the_caller_is_not_started_twice(self):
        release, factory = threading.Event(), Factory()

        def slow():
            release.wait(5)
            return factory()
        adapter = sr.LocalSpeechAdapter(slow)
        with self.assertRaises(TimeoutError):
            await asyncio.wait_for(adapter.synthesize("hi", "en-IN"), 0.05)
        release.set()
        await adapter.synthesize("hi", "en-IN")
        self.assertEqual(factory.loads, 1)


if __name__ == "__main__":
    unittest.main()
