"""Local assertions on the voice probe. No remote synthesis, microphone or ASR."""
import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from check_journey import Caller, returning_journey


class JourneyProbeTests(IsolatedAsyncioTestCase):
    async def test_other_audio_cannot_satisfy_response_timing(self):
        with patch("check_journey.rtc.Room"), patch("check_journey.rtc.AudioSource"):
            caller = Caller(None, "en-IN")
        caller.input_end = asyncio.get_running_loop().time()
        caller.audio["staff"] = 10
        caller.text.put_nowait("private test phrase confirmed")
        with self.assertRaises(AssertionError) as failure:
            await caller.hear("confirmed", timeout=.05)
        self.assertNotIn("private test phrase", str(failure.exception))
        caller.reply_start = caller.input_end + .25
        caller.audio["agent"] = 1
        caller.text.put_nowait("confirmed")
        self.assertIn("confirmed", await caller.hear("confirmed", timeout=.1))

    async def test_cancel_requires_verified_visit_and_separate_confirmation(self):
        self.enterContext(patch("check_journey.print"))  # Simulated calls must not print a live pass.
        for lang, phrase in [("en-IN", "Yes confirm to cancel."), ("hi-IN", "पुष्टि करें।")]:
            with self.subTest(lang=lang), patch.dict("os.environ", TEST_STAFF_LOGIN="demo", TEST_STAFF_PASSWORD="fixture"), \
                    patch("check_journey.httpx.AsyncClient"), patch("check_journey.Caller", autospec=True) as cls, \
                    patch("check_journey.verify_by_voice", new_callable=AsyncMock) as verify:
                caller = cls.return_value
                verify.side_effect = PermissionError
                with self.assertRaises(PermissionError):
                    await returning_journey(lang, "demo-visit", "cancel")
                caller.say.assert_not_awaited()
                verify.side_effect = None
                await returning_journey(lang, "demo-visit", "cancel")
                self.assertEqual(verify.await_args.args[2:4], ("demo-visit", "visit"))
                caller.say.assert_awaited_once()
                self.assertEqual(caller.say.await_args.args[0], phrase)
