import asyncio
import logging
import time
import unittest
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from uuid import uuid4

import httpx

import worker
from engine.tracing import Reporter, TurnTimer, trace_id

# The timer is tested here in any case. The receptionist only reports with it when engine/ is wired into worker.py; the
# merged worker reports its times with each playback receipt (media_trace.py, services/api/tracing.py: heard).
WIRED = hasattr(worker, "PLAYBACK")
if WIRED:
    from test_takeover_media import ready, spoken

HEARD = {"stopped_speaking_at": 100.0, "transcription_delay": 0.4, "end_of_turn_delay": 1.1}
PLAYED = {"started_speaking_at": 102.5, "stopped_speaking_at": 105.0, "tts_node_ttfb": 0.2}


def speech(metrics=PLAYED, interrupted=False, error=None):
    return SimpleNamespace(interrupted=interrupted, chat_items=[SimpleNamespace(metrics=metrics)],
                           wait_for_playout=AsyncMock(side_effect=error))


class TimerTests(TestCase):
    def test_the_trace_id_matches_the_api(self):
        # The same literal is checked in services/api/test_tracing.py.
        self.assertEqual(trace_id("00000000-0000-4000-8000-000000000001"), "9d04062ed51deef3")

    def test_a_spoken_reply(self):
        self.assertEqual(TurnTimer("t", SimpleNamespace(metrics=HEARD)).result(speech()),
                         {"turn_id": "t", "stt_ms": 400, "turn_end_ms": 1100, "first_audio_ms": 2500, "played_ms": 2500,
                          "tts_ms": 200, "spoken": True, "interrupted": False, "hold": False})

    def test_missing_and_impossible_times_are_left_out_not_zeroed(self):
        timer = TurnTimer("t", SimpleNamespace(metrics={"stopped_speaking_at": 200.0, "transcription_delay": -1}))
        self.assertEqual(timer.result(speech()), {"turn_id": "t", "played_ms": 2500, "tts_ms": 200,
                                                  "spoken": True, "interrupted": False, "hold": False})
        self.assertEqual(TurnTimer("t", None).result(speech({}, interrupted=True)),
                         {"turn_id": "t", "spoken": False, "interrupted": True, "hold": False})


@unittest.skipUnless(WIRED, "engine/ is not wired into worker.py")
class ReceptionistTimingTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = worker.Receptionist(SimpleNamespace(name=str(uuid4()), remote_participants={}), "en-IN", Mock())
        self.session = Mock()
        self.enterContext(patch.object(worker.Receptionist, "session", new_callable=PropertyMock, return_value=self.session))
        self.enterContext(patch.dict("os.environ", SERVICE_TOKEN="fixture"))
        ready(self.agent, self.session)
        self.sent = self.agent.timings.send = AsyncMock()

    async def turn(self, reply, text="Where can I park?"):
        with patch("worker.deliver_turn", return_value=(reply, False)) as delivery, self.assertRaises(worker.StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content=text, metrics=HEARD))
        await spoken(self.agent)
        return delivery.call_args.args[1]["turn_id"]

    async def test_a_reply_is_reported_once_it_has_played(self):
        self.session.say.return_value = speech()
        with self.assertLogs(level=logging.INFO) as logs:
            turn_id = await self.turn("Parking is outside.")
            await self.agent.shutdown()
        body = self.sent.await_args.args[0]
        self.assertEqual((body["turn_id"], body["first_audio_ms"], body["spoken"]), (turn_id, 2500, True))
        self.assertIn("api_ms", body)
        text = " ".join(logs.output)
        self.assertIn(trace_id(turn_id), text)
        for private in (turn_id, "park", "Parking", self.agent.room.name):
            self.assertNotIn(private, text)

    async def test_one_report_spans_every_phrase_of_the_reply(self):
        now = time.time()
        for last, status in ((speech({}), (True, False)), (speech({}, interrupted=True), (True, True)),
                             (speech({}, error=RuntimeError("playout failed")), (False, False))):
            with self.subTest(status=status):
                self.sent.reset_mock()
                self.session.say.side_effect = [speech({"started_speaking_at": now - 5}), last]
                await self.turn("Parking is outside. Turn left.")
                await self.agent.timings.close()
                self.sent.assert_awaited_once()
                body = self.sent.await_args.args[0]
                self.assertEqual((body["spoken"], body["interrupted"]), status)
                if body["spoken"]:
                    self.assertAlmostEqual(body["played_ms"], 5000, delta=2000)
                    self.assertIn("tts_ms", body)

    async def test_a_turn_with_nothing_to_say_is_still_reported(self):
        await self.turn("")
        await self.agent.shutdown()
        self.assertFalse(self.sent.await_args.args[0]["spoken"])

    async def test_a_failing_report_changes_nothing_for_the_caller(self):
        self.sent.side_effect = httpx.ConnectError("down")
        self.session.say.return_value = speech()
        with self.assertLogs(level=logging.WARNING):
            await self.turn("Parking is outside.")
            await self.agent.timings.close()
        self.session.say.return_value = speech(error=RuntimeError("playout failed"))
        with self.assertLogs(level=logging.WARNING):
            await self.turn("Parking is outside.")
            await self.agent.timings.close()
        self.assertEqual(self.session.say.call_count, 2)

    async def test_a_lost_receipt_is_sent_again_a_few_times(self):
        refused = httpx.HTTPStatusError("no", request=Mock(), response=Mock(status_code=404))
        busy = httpx.HTTPStatusError("no", request=Mock(), response=Mock(status_code=503))
        for answers, sent, told in (([httpx.ReadTimeout("slow"), busy, None], 3, False), ([httpx.ConnectError("down")] * 9, 3, True),
                                    ([refused] * 9, 1, True)):
            with self.subTest(sent=sent, told=told), patch("engine.tracing.RETRY_AFTER", (0, 0)):
                send = AsyncMock(side_effect=answers)
                reporter = Reporter(send)
                with self.assertLogs(level=logging.INFO) as logs:
                    reporter.finish(TurnTimer("t", None))
                    await asyncio.gather(*reporter.tasks)
                self.assertEqual(send.await_count, sent)
                self.assertEqual("not reported" in " ".join(logs.output), told)
                self.assertEqual(len({str(call.args[0]) for call in send.await_args_list}), 1)

    async def test_the_end_of_a_call_does_not_wait_for_the_next_try(self):
        send = AsyncMock(side_effect=httpx.ConnectError("down"))
        reporter = Reporter(send)
        with patch("engine.tracing.RETRY_AFTER", (60, 60)):
            reporter.finish(TurnTimer("t", None))
            await asyncio.wait_for(reporter.close(0.05), 2)
        self.assertEqual((send.await_count, reporter.tasks), (1, set()))

    async def test_the_end_of_a_call_does_not_wait_for_a_stuck_report(self):
        never = asyncio.Event()

        async def stuck(body):
            await never.wait()
        reporter = Reporter(stuck)
        reporter.finish(TurnTimer("t", None))
        await asyncio.wait_for(reporter.close(0.05), 2)
        self.assertFalse(reporter.tasks)
