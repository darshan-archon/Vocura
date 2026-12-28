"""Online identity check: nobody learns who is a patient before proving an e-mail address (registry.py)."""
from secrets import token_hex
from unittest.mock import patch
from uuid import uuid4

from test_escalation import ReceptionApiCase


class RegistryTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.db.execute("TRUNCATE rate_counters")
        # The delivery worker reads mail then requests. A parent-first TRUNCATE
        # can deadlock with it even in an empty database. Remove child rows
        # first without taking table-exclusive locks in this private test schema.
        self.db.execute("DELETE FROM registry_demo_mail")
        self.db.execute("DELETE FROM registry_requests")

    def start(self, mode="register", name="Asha Verma", email=None):
        ticket, headers = str(uuid4()), {"X-Registry-Token": token_hex(32)}
        body = {"mode": mode, "full_name": name, "birth_date": "1990-04-12",
                "email": email or uuid4().hex + "@example.com"}
        answer = self.client.post(f"/api/registry/requests/{ticket}/start", headers=headers, json=body)
        return answer, "/api/registry/requests/" + ticket, headers, ticket

    def code(self, ticket):
        return self.db.execute("SELECT code FROM registry_demo_mail WHERE request_id=%s", (ticket,)).fetchone()[0]

    def enrolled(self, name="Asha Verma"):
        _, url, headers, ticket = self.start(name=name)
        done = self.client.post(url + "/verify", headers=headers, json={"code": self.code(ticket)})
        self.assertEqual(done.json()["state"], "verified")
        return url, headers

    def test_a_known_patient_looks_like_a_new_one_until_the_address_is_proven(self):
        self.enrolled("Meena Pillai")
        seen = []
        for name in ("Meena Pillai", "Zubin Karkaria"):
            answer, url, headers, ticket = self.start(name=name)
            status = self.client.get(url, headers=headers).json()
            wrong = "000000" if self.code(ticket) != "000000" else "111111"
            refused = self.client.post(url + "/verify", headers=headers, json={"code": wrong}).json()
            seen.append((answer.json(), status, refused))
            proven = self.client.post(url + "/verify", headers=headers, json={"code": self.code(ticket)}).json()
            seen.append(proven["state"])
        self.assertEqual(seen[0], seen[2])
        self.assertEqual(seen[0], ({"state": "waiting"}, {"state": "waiting"}, {"state": "invalid"}))
        self.assertEqual((seen[1], seen[3]), ("review", "verified"))  # staff still decide about the match
        self.assertEqual(self.db.execute("SELECT count(*) FROM registry_requests WHERE state='review'").fetchone()[0], 1)

    def test_a_lookup_that_matches_somebody_closes_like_one_that_matches_nobody(self):
        self.enrolled("Ravi Menon")
        seen = []
        for name in ("Ravi Menan", "Nobody Atall"):  # a near match goes to review
            _, url, headers, _ = self.start(mode="lookup", name=name)
            for _ in range(5):
                self.client.post(url + "/verify", headers=headers, json={"code": "000000"})
            seen.append(self.client.get(url, headers=headers).json())
        self.assertEqual(seen, [{"state": "closed"}] * 2)

    def test_a_lookup_that_staff_turned_down_looks_like_one_nobody_saw(self):
        import registry
        self.enrolled("Leela Thomas")
        seen = []
        for name in ("Leela Tomas", "Nobody Atall"):
            _, url, headers, ticket = self.start(mode="lookup", name=name)
            if name == "Leela Tomas":
                with patch("registry_mail.channel", return_value="demo"):
                    registry.decide(ticket, registry.Decision(action="reject", note="not the same person"), "desk")
            seen.append(self.client.get(url, headers=headers).json())
        self.assertEqual(seen, [{"state": "waiting"}] * 2)

    def test_one_address_cannot_use_up_everybodys_requests(self):
        with patch("limits.client_address", return_value="93.184.216.34"), \
                patch.dict("os.environ", REGISTRY_STARTS_PER_ADDRESS="3"):
            for number in range(3):
                self.assertEqual(self.start(name=f"Person {number}xyz")[0].status_code, 200)
            self.assertEqual(self.start(name="One More")[0].status_code, 429)
        with patch("limits.client_address", return_value="93.184.216.35"):
            self.assertEqual(self.start(name="Somebody Else")[0].status_code, 200)

    def test_a_connected_hospital_takes_no_online_waitlist(self):
        url, headers = self.enrolled("Devika Rao")
        with patch("hospital_link.connected", return_value=True):
            for action in ("join", "accept"):
                answer = self.client.post(url + "/appointments", headers=headers, json={"action": action})
                self.assertEqual(answer.status_code, 409)
                self.assertIn("reception", answer.json()["detail"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM appointment_waitlist").fetchone()[0], 0)
