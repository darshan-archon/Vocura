"""Secondary review is isolated from primary recognition and normal workflows."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

import numpy as np
from speaker_split import OverlapReview, separate


PCM = np.arange(16001, dtype="<i2").tobytes()
DENIAL = "मुझे breathing problem नहीं है।"


def fake_split(batch):
    return np.stack([batch * .2, batch], axis=1)


class SplitTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.send = AsyncMock()
        self.rec = SimpleNamespace(aclose=AsyncMock(), decode=Mock(side_effect=[
            SimpleNamespace(text=DENIAL), SimpleNamespace(text="I am having trouble breathing")]))
        self.allowed = True
        self.review = OverlapReview(fake_split, self.rec, lambda:self.allowed, self.send)
        self.addAsyncCleanup(self.review.close)

    def test_audio_boundaries_and_bad_outputs(self):
        a,b = separate(PCM, fake_split)
        self.assertEqual((len(a), len(b)), (len(PCM),len(PCM)))
        self.assertGreater(np.max(np.frombuffer(a, "<i2")), np.max(np.frombuffer(b, "<i2")))
        for pcm in (b"", bytes(16001), bytes(960000)):
            with self.assertRaises(ValueError):
                separate(pcm, fake_split)
        for model in (lambda x:x, lambda x:fake_split(x) * np.nan):
            with self.assertRaises(ValueError):
                separate(PCM,model)

    async def test_preserves_both_sources_only_once(self):
        self.review.observe(DENIAL, PCM)
        self.review.committed(DENIAL, "one")
        self.review.observe(DENIAL, PCM)
        self.review.committed(DENIAL, "two")
        await self.review.task
        self.send.assert_awaited_once_with("one", [DENIAL, "I am having trouble breathing"])

    async def test_reuses_only_matching_turn_and_keeps_quiet_warning(self):
        parts = separate(PCM, fake_split)
        self.review.infer = Mock(side_effect=AssertionError("duplicate inference"))
        self.review.observe(DENIAL, PCM, parts)
        self.review.committed(DENIAL, "cached")
        await self.review.task
        self.review.infer.assert_not_called()
        self.send.assert_awaited_once_with("cached", [DENIAL, "I am having trouble breathing"])
        self.assertIsNone(self.review.pending)

    async def test_no_unrelated_stale_private_or_long_turn(self):
        for text in ("yes confirm", "yes I have chest pain", "no"):
            self.review.observe(text,PCM)
            self.assertIsNone(self.review.pending)
        self.review.observe(DENIAL,PCM * 7)
        self.assertIsNone(self.review.pending)
        self.review.observe(DENIAL,PCM)
        self.review.committed("different", "old")
        self.review.observe(DENIAL,PCM)
        self.review.clear()
        self.review.committed(DENIAL, "expired")
        self.allowed = False
        self.review.observe(DENIAL,PCM)
        self.assertIsNone(self.review.pending)
        self.assertIsNone(self.review.task)

    async def test_takeover_and_failure(self):
        self.review.observe(DENIAL,PCM)
        self.review.committed(DENIAL, "one")
        self.allowed = False
        await self.review.task
        self.send.assert_not_awaited()
        self.allowed = True
        self.review.infer = Mock(side_effect=RuntimeError("sensitive"))
        with self.assertLogs(level="WARNING") as logs:
            self.review.observe(DENIAL,PCM)
            self.review.committed(DENIAL, "two")
            await self.review.task
        self.assertNotIn("sensitive", str(logs.output))
        self.send.assert_not_awaited()
