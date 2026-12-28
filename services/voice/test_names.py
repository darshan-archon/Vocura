"""Names are recognised in English mode, everything else in Hindi mode (cloud_speech.BothLanguages)."""
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, PropertyMock, patch
from uuid import uuid4

from livekit.agents import StopResponse
from cloud_speech import BothLanguages
from worker import Receptionist


class Names(IsolatedAsyncioTestCase):
    def setUp(self):
        self.listeners = [Mock(), Mock()]       # one per key: a spare that takes over must listen the same way
        self.agent = Receptionist(SimpleNamespace(name=str(uuid4()), remote_participants={}), "en-IN", Mock())
        self.agent.recognizer, self.agent.speaker, self.agent.receipt = BothLanguages(self.listeners), Mock(), Mock()
        self.enterContext(patch.object(Receptionist, "session", new_callable=PropertyMock, return_value=Mock()))
        self.enterContext(patch.dict("os.environ", SERVICE_TOKEN="test"))

    async def turn(self, **data):
        async def deliver(*args):
            args[-1](data)
            return "Reply", False
        with patch("worker.deliver_turn", deliver), self.assertRaises(StopResponse):
            await self.agent.on_user_turn_completed(None, SimpleNamespace(text_content="words"))

    def modes(self):
        return [[c.kwargs["language"] for c in one.update_options.call_args_list] for one in self.listeners]

    async def test_hints_limited_to_directory_not_patient_name(self):
        self.agent.recognizer=BothLanguages(self.listeners,["Dr Sample"])
        await self.turn()
        await self.turn(directory_prompt=True)
        await self.turn(directory_prompt=True)
        await self.turn(asks_name=True,directory_prompt=True)
        await self.turn()
        for listener in self.listeners:
            hints=[c.kwargs["keyterms"] for c in listener.update_options.call_args_list if "keyterms" in c.kwargs]
            self.assertEqual(len(hints),2)
            self.assertIn("Dr Sample",hints[0])
            self.assertIsNone(hints[1])

    async def test_only_while_a_name_is_asked(self):
        await self.turn()
        self.assertEqual(self.modes(), [[], []])
        await self.turn(asks_name=True)
        await self.turn(asks_name=True)
        self.assertEqual(self.modes(), [["en-IN"], ["en-IN"]])
        await self.turn()
        self.assertEqual(self.modes(), [["en-IN", "hi-IN"], ["en-IN", "hi-IN"]])

    async def test_a_replacement_worker_picks_it_up_from_the_call(self):
        self.agent.apply_privacy({"asks_name": True, "awaiting_digits": False})
        self.assertEqual(self.modes(), [["en-IN"], ["en-IN"]])

    async def test_other_recognisers_are_left_alone(self):
        self.agent.recognizer = SimpleNamespace(set_language=lambda code: None)
        await self.turn(asks_name=True)
