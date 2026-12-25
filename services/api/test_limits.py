"""Limits on new calls per browser, address and phone number, shared by every API process (limits.py)."""
import base64
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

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

    def allowed(self, times, *args, **kwargs):
        for _ in range(times):
            limits.calls_allowed(self.db, *args, **kwargs)
        with self.assertRaises(HTTPException) as refused:
            limits.calls_allowed(self.db, *args, **kwargs)
        self.assertEqual(refused.exception.status_code, 429)

    def test_a_proxy_is_trusted_by_host_name_or_range_and_the_name_is_looked_up_again(self):
        self.enterContext(patch.dict(limits.resolved, clear=True))
        lookup = self.enterContext(patch("limits.socket.getaddrinfo", return_value=[(0, 0, 0, "", ("172.18.0.5", 0))]))
        forged = request("172.18.0.5", "9.9.9.9, 172.18.0.1")  # the caller wrote 9.9.9.9; the proxy added the rest
        with patch.dict(os.environ, TRUSTED_PROXIES="web"):
            self.assertEqual(limits.client_address(forged), "172.18.0.1")
            self.assertEqual(limits.client_address(request("::ffff:172.18.0.5", "::ffff:172.18.0.1")), "172.18.0.1")
            self.assertEqual(lookup.call_count, 1)
            lookup.return_value = [(0, 0, 0, "", ("172.18.0.9", 0))]
            limits.resolved["web"] = (0, limits.resolved["web"][1])
            self.assertEqual(limits.client_address(request("172.18.0.9", "172.18.0.1")), "172.18.0.1")
            self.assertIsNone(limits.client_address(forged))  # the old address is no longer the proxy
        with patch.dict(os.environ, TRUSTED_PROXIES="172.19.0.0/24"):
            self.assertEqual(limits.client_address(request("172.19.0.7", "192.168.1.20")), "192.168.1.20")

    def test_a_local_address_behind_the_proxy_has_its_own_limit(self):
        with patch.dict(os.environ, TRUSTED_PROXIES="172.18.0.5", CALLS_PER_ADDRESS_PER_MINUTE="1"):
            os.environ.pop("CALLS_PER_PRIVATE_ADDRESS_PER_MINUTE", None)
            self.allowed(20, request("172.18.0.5", "192.168.1.20"), channel="phone")

    def test_web_calls_without_a_browser_id_share_one_small_limit(self):
        for number in range(6):
            limits.calls_allowed(self.db, request(f"93.184.216.{number}"))
        with self.assertRaises(HTTPException):
            limits.calls_allowed(self.db, request("93.184.216.99"))
        limits.calls_allowed(self.db, request("93.184.216.99"), device="a-browser")
        limits.calls_allowed(self.db, request("93.184.216.98"), channel="phone")  # a withheld number

    def test_the_caller_may_publish_a_microphone_and_data_only(self):
        token = self.dial(device="browser-one").json()["token"].split(".")[1]
        video = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))["video"]
        self.assertEqual(video["canPublishSources"], ["microphone"])
        self.assertTrue(video["canPublishData"])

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
