"""Staff sign-in under parallel guessing, and the service-token check at startup (accounts.py)."""
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import accounts
from test_escalation import ReceptionApiCase


class AccountTests(ReceptionApiCase):
    def test_parallel_wrong_passwords_cannot_pass_the_lock(self):
        for name in (os.environ["RECEPTION_LOGIN"], "nobody-" + uuid4().hex):  # known and unknown read the same
            self.db.execute("DELETE FROM sign_in_failures WHERE username=%s", (name,))
            with ThreadPoolExecutor(20) as pool:
                answers = list(pool.map(lambda _: accounts.authenticate(name, "wrong password"), range(20)))
            self.assertEqual(answers.count(None), accounts.LOCK_AFTER)
            self.assertEqual(answers.count(accounts.LOCKED), 20 - accounts.LOCK_AFTER)
            self.db.execute("DELETE FROM sign_in_failures WHERE username=%s", (name,))

    def test_a_short_service_token_is_refused_outside_development(self):
        with patch.dict(os.environ, VOCURA_ENV="pilot", SERVICE_TOKEN="short"):
            with self.assertRaisesRegex(RuntimeError, "SERVICE_TOKEN"):
                accounts.bootstrap(self.db)
        with patch.dict(os.environ, VOCURA_ENV="development", SERVICE_TOKEN="short"):
            accounts.bootstrap(self.db)
