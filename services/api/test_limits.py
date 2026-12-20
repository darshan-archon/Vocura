"""Limits on new calls per browser, address and phone number, shared by every API process (limits.py)."""
import os
from types import SimpleNamespace
from unittest.mock import patch

import limits
from test_escalation import ReceptionApiCase


def request(host, forwarded=None):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers={"x-forwarded-for": forwarded} if forwarded else {})


class CallLimitTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.db.execute("TRUNCATE rate_counters")
        self.enterContext(patch.dict(os.environ, MAX_ACTIVE_CALLS="100", MAX_CALLS_PER_MINUTE="100"))

    def dial(self, **intake):
        return self.client.post("/api/calls",headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}, json={"language": "en-IN", **intake})

    def test_one_browser_starting_call_after_call_is_slowed_down(self):
        for _ in range(4):
            self.assertEqual(self.dial(device="browser-one").status_code, 200)
        refused = self.dial(device="browser-one")
        self.assertEqual(refused.status_code, 429)
        self.assertIn("112", refused.json()["detail"])
        self.assertEqual(self.dial(device="browser-two").status_code, 200)  # someone else is not affected

    def test_one_phone_number_is_limited_per_hour(self):
        for _ in range(6):
            self.assertEqual(self.dial(channel="phone", caller="+91 98765 43210").status_code, 200)
        self.assertEqual(self.dial(channel="phone", caller="09876543210").status_code, 429)  # the same number
        self.assertEqual(self.dial(channel="phone", caller="+91 91234 56789").status_code, 200)

    def test_nothing_personal_is_stored_in_the_counters(self):
        self.dial(channel="phone", caller="+91 98765 43210", device="browser-x")
        keys = " ".join(k for k, in self.db.execute("SELECT key FROM rate_counters"))
        self.assertNotIn("98765", keys)
        self.assertNotIn("browser-x", keys)

    def test_addresses_behind_an_untrusted_proxy_are_not_guessed(self):
        self.assertIsNone(limits.client_address(request("172.18.0.5", "203.0.113.9")))  # the web container
        self.assertEqual(limits.client_address(request("93.184.216.34")), "93.184.216.34")
        with patch.dict(os.environ, TRUSTED_PROXIES="172.18.0.5"):
            self.assertEqual(limits.client_address(request("172.18.0.5", "1.2.3.4, 93.184.216.34")), "93.184.216.34")

    def test_counters_are_per_window_and_shared(self):
        # Fix now() across the test even at a minute boundary, and do
        # not race the retention sweeper for the artificially aged row.
        with self.db.transaction():
            for _ in range(3):
                self.assertTrue(limits.hit(self.db, "k", 3))
            self.assertFalse(limits.hit(self.db, "k", 3))
            self.db.execute("UPDATE rate_counters SET window_start = window_start - interval '2 days'")
            self.assertTrue(limits.hit(self.db, "k", 3))
            self.assertEqual(limits.forget(self.db), 1)
