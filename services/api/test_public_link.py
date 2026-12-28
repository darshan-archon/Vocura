"""The temporary public link: staff pages need a real password there, even when passwords are off on this computer."""
import re
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main

PUBLIC = {"x-vocura-public": "1"}


class PublicLink(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(main, "DEV_NO_PASSWORD", True))
        self.client = self.enterContext(TestClient(main.app))

    def test_this_computer_stays_password_free(self):
        self.assertEqual(self.client.get("/api/staff/session").status_code, 200)
        self.assertFalse(self.client.get("/api/staff/sign-in-options").json()["passwordRequired"])

    def test_the_link_names_no_accounts(self):
        self.assertEqual(self.client.get("/api/staff/sign-in-options", headers=PUBLIC).json(),
                         {"passwordRequired": True, "accounts": []})

    def test_every_staff_address_refuses_a_visitor(self):
        seen = 0
        for path, methods in main.app.openapi()["paths"].items():
            if not path.startswith("/api/staff") or path == "/api/staff/sign-in-options":
                continue
            path = re.sub(r"\{\w+\}", "00000000-0000-4000-8000-000000000000", path)
            for method in methods:
                if (path, method) == ("/api/staff/session", "delete"):
                    continue        # signing out: it only ends the session whose secret is sent
                with self.subTest(path=path, method=method):
                    seen += 1
                    self.assertEqual(self.client.request(method, path, headers=PUBLIC, json={}).status_code, 401)
        self.assertGreater(seen, 60)

    def test_a_guessed_password_is_refused(self):
        name = self.client.get("/api/staff/session").json()["username"]
        self.assertEqual(self.client.get("/api/staff/session", headers=PUBLIC, auth=(name, "guess")).status_code, 401)


if __name__ == "__main__":
    unittest.main()
