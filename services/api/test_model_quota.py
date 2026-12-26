"""No services, vendor keys or network required."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from model_quota import Limits, Quota


class QuotaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "usage.db"
        self.now = 100.
        self.q = Quota(self.path, clock=lambda: self.now)
        self.limits = Limits(rpm=2, rpd=3, tpm=10, tpd=14)

    def claim(self, units, pool="org"):
        return self.q.reserve(pool, self.limits, units)

    def test_tokens_reserved_then_reconciled_and_windows_roll(self):
        first = self.claim(8)
        self.assertIsNone(self.claim(3))
        self.q.finish(first, 3, {})
        self.assertTrue(self.claim(7))
        self.now += 61
        self.assertIsNone(self.claim(5))
        self.assertTrue(self.claim(4))
        self.now += 86400
        self.assertTrue(self.claim(10))

    def test_request_limits_and_separate_verified_pools(self):
        self.assertTrue(self.claim(1))
        self.assertTrue(self.claim(1))
        self.assertIsNone(self.claim(1))
        self.assertTrue(self.claim(1, "other"))
        self.now += 61
        self.assertTrue(self.claim(1))
        self.now += 61
        self.assertIsNone(self.claim(1))

    def test_release_unsent_and_no_second_settlement(self):
        ticket = self.claim(10)
        self.q.cancel(ticket)
        ticket = self.claim(10)
        self.q.finish(ticket, 8, {})
        self.q.finish(ticket, 0, {})
        self.assertIsNone(self.claim(3))

    def test_shared_remaining_and_reset_headers(self):
        self.q.finish(self.claim(1), 1, {"X-RateLimit-Remaining-Tokens": "2",
                                          "x-ratelimit-reset-tokens": "1m2.5s"})
        other = Quota(self.path, clock=lambda: self.now)
        self.assertIsNone(other.reserve("org", self.limits, 3))
        self.now += 63
        self.assertTrue(self.claim(3))
        self.q.finish(self.claim(1), 1, {"x-ratelimit-remaining-requests": "0",
                                         "x-ratelimit-reset-requests": "1h"})
        self.now += 100
        self.assertIsNone(self.claim(1))

    def test_out_of_order_headers_never_restore_capacity_early(self):
        a, b = self.claim(1), self.claim(1)
        self.q.finish(b, 1, {"x-ratelimit-remaining-requests": "0"})
        self.q.finish(a, 1, {"x-ratelimit-remaining-requests": "20"})
        self.now += 61
        self.assertIsNone(self.claim(1))

    def test_workers_share_atomic_reservation(self):
        clients = [Quota(self.path, clock=lambda: self.now) for _ in range(6)]
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda c: c.reserve("org", self.limits, 6), clients))
        self.assertEqual(sum(bool(x) for x in results), 1)
