"""A signed-in visitor's own hospital record (account.py): who may see it, and what is told to their device."""
import base64
import os
import re
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import account
import retention
import v4
from test_hospital_link import ConnectedCase


def enc(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class AccountTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.hospital.failures.clear()
        self.db.execute("TRUNCATE account_patients, account_checks, account_devices, account_sessions, rate_counters")
        self.subject = str(uuid4())
        self.client.app.dependency_overrides[v4.visitor] = lambda: {
            "subject": self.subject, "email": "a@example.com", "name": "A", "picture": None}
        self.addCleanup(self.client.app.dependency_overrides.pop, v4.visitor, None)
        self.phone = "97" + str(uuid4().int)[:8]
        self.patient = self.hospital.register("Asha Verma", "1985-04-02", self.phone)
        self.synthetic(False)

    def synthetic(self, on):
        for name in ("synthetic_hospital", "demo_enabled"):
            self.enterContext(patch("account.permission." + name, return_value=on))

    def match(self, born="1985-04-02", phone=None):
        return self.client.post("/api/account/record", json={"phone": phone or self.phone, "date_of_birth": born})

    def sent(self):
        return [m for m in self.hospital.messages if m["patient_id"] == self.patient and m["kind"] == "verification"]

    def record(self):
        return self.client.get("/api/account/record").json()

    def book(self):
        slot = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open")
        return self.hospital.make(slot, self.patient, "new", "front desk", None)

    def linked(self):
        self.synthetic(True)
        self.assertEqual(self.match().json(), {"state": "linked"})

    def test_nobody_sees_a_record_without_signing_in(self):
        self.client.app.dependency_overrides.pop(v4.visitor)
        self.client.app.dependency_overrides[v4.visitor] = v4.visitor
        with patch.dict(os.environ, SUPABASE_URL="https://testing.supabase.co", SUPABASE_PUBLISHABLE_KEY="sb_publishable_test"):
            for method, path in (("get", "record"), ("post", "record"), ("delete", "record"), ("post", "record/code"), ("put", "device")):
                self.assertEqual(getattr(self.client, method)("/api/account/" + path).status_code, 401)

    def test_a_google_account_alone_shows_nothing(self):
        self.assertEqual(self.record(), {"available": True, "linked": False, "demo": False})

    def test_a_code_from_the_patients_phone_opens_their_record_only(self):
        visit = self.book()
        other = self.hospital.register("Somebody Else", "1990-01-01", "9111111111")
        self.assertEqual(self.match().json(), {"state": "code"})
        self.assertFalse(self.record()["linked"])
        code = re.search(r"\d{6}", self.sent()[-1]["body"])[0]
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(self.client.post("/api/account/record/code", json={"code": wrong}).json(), {"state": "wrong"})
        self.assertEqual(self.client.post("/api/account/record/code", json={"code": code}).json(), {"state": "linked"})
        seen = self.record()
        self.assertEqual((seen["patient"]["name"], [v["id"] for v in seen["upcoming"]], seen["past"]), ("Asha Verma", [visit], []))
        self.assertNotIn("messages", str(seen))
        self.assertNotIn(self.hospital.patients[other]["mrn"], str(seen))
        self.assertIn(("GET", f"/patients/{self.patient}", "account"), self.hospital.sources)
        self.subject = str(uuid4())             # another Google account
        self.assertFalse(self.record()["linked"])

    def test_a_stranger_cannot_tell_who_is_a_patient(self):
        self.assertEqual(self.match(born="1999-09-09").json(), self.match().json())
        self.assertEqual(len(self.sent()), 1)
        self.match(born="1999-09-09")
        for _ in range(5):
            self.assertEqual(self.client.post("/api/account/record/code", json={"code": "123456"}).json(), {"state": "wrong"})
        self.assertEqual(self.client.post("/api/account/record/code", json={"code": "123456"}).json(), {"state": "expired"})

    def by_phone(self, born="1985-04-02", phone=None):
        self.client.app.dependency_overrides.pop(v4.visitor, None)
        return self.client.post("/api/account/phone", json={"phone": phone or self.phone, "date_of_birth": born})

    def test_a_mobile_number_and_date_of_birth_open_the_record_without_google(self):
        visit = self.book()
        self.synthetic(True)
        self.assertEqual(self.by_phone(born="1999-09-09").json(), {"state": "no_match"})
        made = self.by_phone().json()
        self.assertEqual(made["state"], "linked")
        mine = {"Authorization": "Bearer " + made["token"]}
        seen = self.client.get("/api/account/record", headers=mine).json()
        self.assertEqual((seen["patient"]["name"], [v["id"] for v in seen["upcoming"]]), ("Asha Verma", [visit]))
        self.assertNotIn(made["token"], str(self.db.execute("SELECT * FROM account_sessions").fetchall()))
        self.assertEqual(self.client.get("/api/account/record", headers={"Authorization": "Bearer phone-" + "x" * 43}).status_code, 401)
        self.client.delete("/api/account/session", headers=mine).raise_for_status()
        self.assertEqual(self.client.get("/api/account/record", headers=mine).status_code, 401)
        self.assertFalse(self.db.execute("SELECT 1 FROM account_patients").fetchone())

    def test_outside_the_demo_a_phone_sign_in_shows_nothing_before_the_code(self):
        wrong, right = self.by_phone(born="1999-09-09").json(), self.by_phone().json()
        self.assertEqual((wrong["state"], right["state"], set(wrong)), ("code", "code", set(right)))
        mine = {"Authorization": "Bearer " + right["token"]}
        self.assertFalse(self.client.get("/api/account/record", headers=mine).json()["linked"])
        code = re.search(r"\d{6}", self.sent()[-1]["body"])[0]
        other = {"Authorization": "Bearer " + wrong["token"]}
        self.assertEqual(self.client.post("/api/account/record/code", json={"code": code}, headers=other).json(), {"state": "wrong"})
        self.assertEqual(self.client.post("/api/account/record/code", json={"code": code}, headers=mine).json(), {"state": "linked"})
        self.assertTrue(self.client.get("/api/account/record", headers=mine).json()["linked"])
        self.db.execute("UPDATE account_sessions SET expires_at=now()-interval '1 minute'")
        self.assertEqual(self.client.get("/api/account/record", headers=mine).status_code, 401)
        retention.sweep(self.db)
        self.assertFalse(self.db.execute("SELECT 1 FROM account_patients").fetchone())

    def test_one_address_cannot_try_many_numbers(self):
        with patch("account.limits.client_address", return_value="49.36.1.9"):
            answers = [self.by_phone(phone="96" + str(uuid4().int)[:8]).status_code for _ in range(11)]
        self.assertEqual(answers, [200] * 10 + [429])

    def test_tries_are_limited(self):
        answers = [self.match(born="1999-09-09", phone="96" + str(uuid4().int)[:8]).status_code for _ in range(7)]
        self.assertEqual(answers, [200] * 6 + [429])

    def test_a_demo_match_stops_counting_outside_the_demo(self):
        self.linked()
        self.assertTrue(self.record()["linked"])
        self.assertEqual(self.sent(), [])
        self.synthetic(False)
        self.assertFalse(self.record()["linked"])

    def test_a_record_system_set_up_again_never_shows_somebody_else(self):
        self.linked()
        with patch.dict(self.hospital.patients[self.patient], mrn="9999999"):
            self.assertFalse(self.record()["linked"])
        self.assertFalse(self.record()["linked"])

    def test_the_hospital_not_answering_is_said_and_forgets_nothing(self):
        self.linked()
        with patch("account.hospital_link.read", side_effect=account.hospital_link.Unreachable("x")):
            self.assertEqual(self.client.get("/api/account/record").status_code, 503)
        self.assertTrue(self.record()["linked"])
        self.client.delete("/api/account/record").raise_for_status()
        self.assertFalse(self.record()["linked"])

    def test_news_of_a_visit_reaches_the_device_once_and_says_no_details(self):
        private = ec.generate_private_key(ec.SECP256R1())
        key = private.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        self.enterContext(patch.dict(os.environ, VAPID_CONTACT="mailto:dev@example.com", VAPID_PUBLIC_KEY=enc(key),
                                     VAPID_PRIVATE_KEY=enc(private.private_numbers().private_value.to_bytes(32, "big"))))
        device = {"endpoint": "https://fcm.googleapis.com/send/" + uuid4().hex, "keys": {"auth": enc(bytes(16)), "p256dh": enc(key)}}
        self.assertEqual(self.client.put("/api/account/device", json=device).status_code, 409)
        self.linked()
        self.client.put("/api/account/device", json=device).raise_for_status()
        self.assertTrue(self.client.post("/api/account/device", json={"endpoint": device["endpoint"]}).json()["on"])

        def look():
            self.db.execute("UPDATE account_devices SET checked_at='-infinity'")
            with patch("v4.deliver", return_value=201) as send:
                account.tell_next()
            return [call.args[1] for call in send.call_args_list]
        self.assertEqual(look(), [])                    # the first look only takes note
        self.book()
        self.assertEqual(look(), ["visit-changed:en"])
        self.assertEqual(look(), [])
        self.client.request("DELETE", "/api/account/record").raise_for_status()
        self.assertFalse(self.db.execute("SELECT 1 FROM account_devices").fetchone())


class NewsTests(unittest.TestCase):
    at = datetime(2026, 12, 28, 10)

    def told(self, seen, **visits):
        rows = [{"id": key, "starts": (self.at + timedelta(hours=hours)).isoformat()} for key, hours in visits.items()]
        return account.news(seen, rows, self.at)

    def test_reminder_once_the_day_before(self):
        kind, seen = self.told(None, a=30)
        self.assertIsNone(kind)
        self.at += timedelta(hours=7)
        kind, seen = self.told(seen, a=23)
        self.assertEqual(kind, "visit-soon")
        self.assertIsNone(self.told(seen, a=23)[0])

    def test_moved_cancelled_and_simply_over(self):
        _, seen = self.told(None, a=48, b=60)
        self.assertEqual(self.told(seen, a=48)[0], "visit-changed")
        kind, moved = self.told(seen, a=20, b=60)
        self.assertEqual(kind, "visit-changed")
        self.assertIsNone(self.told(moved, a=20, b=60)[0])      # not also reminded
        self.at += timedelta(hours=49)
        over = {"visits": {"a": (self.at - timedelta(hours=1)).isoformat()}, "reminded": ["a"]}
        self.assertIsNone(account.news(over, [], self.at)[0])


if __name__ == "__main__":
    unittest.main()
