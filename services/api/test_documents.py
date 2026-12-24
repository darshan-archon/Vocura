"""M9: releasing a document through a one-use link. Everything is synthetic: the hospital, the scanner, the store and the
inbox are stand-ins. Real PostgreSQL."""
import base64
import logging
import os
import re
import subprocess
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
from fastapi import FastAPI
from fastapi.testclient import TestClient

import accounts
import document_store
import documents
import hospital_link
import main
from test_hospital_link import ConnectedCase

SECRET_WORDS = "Haemoglobin 9.1 Asha Verma"
TEXT = document_store.MARKER + b"\n" + SECRET_WORDS.encode()
PDF = b"%PDF-1.4\n%" + document_store.MARKER + b"\n%%EOF\n"
BORN = "1985-04-02"
PROXY = "SYNTH-ID-7788"
STAFF = {"uma": ["upload"], "ravi": ["review"], "cora": ["review"], "rela": ["release"], "vik": ["revoke"], "nina": [],
         "all": ["upload", "review", "release", "revoke"]}
PASSWORD = "synthetic-password-1"


def signed_in(who):
    return {"X-Desk-Ticket": "ticket-" + who}


def mounted():
    """The routes with the flag on. main.app mounts at import, where the flag is off: see WiringTests."""
    app = FastAPI()
    documents.mount(app, main.operator)
    return TestClient(app)


class DocumentCase(ConnectedCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(patch.dict(os.environ, V2S_DOCUMENTS="simulated", VOCURA_ENV="development"))
        with psycopg.connect() as db:
            cls.api = mounted()
            for name, roles in STAFF.items():
                accounts.create(db, name, "receptionist", PASSWORD)
                db.execute("INSERT INTO desk_sessions(digest,username) VALUES (%s,%s)",
                           (documents.token_digest("ticket-" + name), name))
                for role in roles:
                    db.execute("INSERT INTO document_roles VALUES (%s,%s)", (name, role))

    def setUp(self):
        super().setUp()
        self.inbox = self.enterContext(patch.object(documents, "inbox", documents.FakeInbox()))
        self.hospital.failures.clear()
        self.patient = self.hospital.register("Asha Verma", BORN, "98" + str(uuid4().int)[:8])
        self.other = self.hospital.register("Ravi Kumar", "1970-01-01", "97" + str(uuid4().int)[:8])

    def post(self, who, path, body=None, key=None, expect=200):
        answer = self.api.post("/api/staff/" + path, json=body,
                               headers={**signed_in(who), "Idempotency-Key": str(key or uuid4())})
        self.assertEqual(answer.status_code, expect, answer.text)
        return answer.json()

    def file(self, content=TEXT, media_type="text/plain", patient=None):
        return {"patient": patient or self.patient, "kind": "report", "media_type": media_type,
                "content": base64.b64encode(content).decode()}

    def upload(self, **kwargs):
        return self.post("uma", "documents", self.file(**kwargs))["id"]

    def request(self, document=None, consent=None):
        self.document = document or self.upload()
        body = {"document": self.document, "patient": self.patient, "recipient": "proxy" if consent else "patient",
                "consent": consent}
        return self.post("rela", "document-requests", body)["id"]

    def proof(self, proxy=""):
        return {"date_of_birth": BORN, "proxy_identity": proxy}

    def step(self, request, command, who="rela", body=None, key=None, expect=200):
        return self.post(who, f"document-requests/{request}/{command}", body, key, expect)

    def approved(self, consent=None, proxy="", document=None):
        request = self.request(document, consent)
        self.step(request, "verify", body=self.proof(proxy))
        self.step(request, "approve", "ravi")
        return request

    def issued(self, **kwargs):
        request = self.approved(**kwargs)
        self.assertEqual(self.step(request, "issue")["state"], "issued")
        return request, self.inbox.messages[-1][1]

    def redeem(self, token, born=BORN, proxy="", key=None):
        return self.api.post("/api/documents/redeem", headers={"Idempotency-Key": str(key or uuid4())},
                             json={"token": token, "date_of_birth": born, "proxy_identity": proxy})

    def assert_refused(self, answer):
        """From outside every refusal looks the same."""
        self.assertEqual((answer.status_code, answer.json()),
                         (403, {"detail": "This link cannot be used. Ask the hospital for a new one."}))

    def state(self, request):
        return self.db.execute("SELECT state FROM document_requests WHERE id=%s", (request,)).fetchone()[0]

    def events(self, request):
        return self.db.execute("""SELECT command,actor,outcome,to_state FROM document_events WHERE request_id=%s
            ORDER BY seq""", (request,)).fetchall()

    def consent(self, patient=None, identity=PROXY):
        return self.post("cora", "document-consents", {"patient": patient or self.patient, "proxy_identity": identity})["consent"]


class ReleaseTests(DocumentCase):
    def test_the_whole_way_and_its_audit_trail(self):
        request, token = self.issued(document=self.upload(content=PDF, media_type="application/pdf"))
        answer = self.redeem(token)
        self.assertEqual((answer.status_code, answer.content), (200, PDF))
        self.assertEqual(answer.headers["content-type"], "application/pdf")
        self.assertEqual(answer.headers["cache-control"], "no-store")
        self.assertEqual(self.events(request), [
            ("request", "rela", "ok", "requested"), ("verify", "rela", "ok", "verified"), ("approve", "ravi", "ok", "approved"),
            ("issue", "rela", "ok", "issued"), ("deliver", "system", "accepted", None), ("redeem", "recipient", "ok", "redeemed")])

    def test_every_illegal_move_is_refused_and_audited(self):
        moves = {("requested", "verify"), ("requested", "deny"), ("requested", "revoke"), ("verified", "approve"),
                 ("verified", "deny"), ("verified", "revoke"), ("approved", "issue"), ("approved", "revoke"),
                 ("issued", "resend"), ("issued", "revoke"), ("delivery_failed", "resend"), ("delivery_failed", "revoke")}
        document = self.upload()
        for state in ("requested", "verified", "approved", "issued", "delivery_failed", "redeemed", "expired", "denied", "revoked"):
            request = self.approved(document=document)
            self.db.execute("""UPDATE document_requests SET state=%s, token_digest=%s, token_expires=now()+interval '1 hour'
                WHERE id=%s""", (state, uuid4().hex, request))
            for command, who in (("verify", "rela"), ("approve", "ravi"), ("deny", "ravi"), ("issue", "rela"),
                                 ("resend", "rela"), ("revoke", "vik")):
                if (state, command) in moves:
                    continue
                with self.subTest(state=state, command=command):
                    body = self.proof() if command == "verify" else None
                    self.assertEqual(self.step(request, command, who, body, expect=409)["reason"], "not_allowed")
                    self.assertEqual(self.state(request), state)
                    self.assertEqual(self.events(request)[-1], (command, who, "not_allowed", None))
        self.assertEqual(len(self.inbox.messages), 0)

    def test_deny_and_revoke_end_a_request(self):
        first, second = self.request(), self.request()
        self.assertEqual(self.step(first, "deny", "ravi")["state"], "denied")
        self.assertEqual(self.step(second, "revoke", "vik")["state"], "revoked")

    def test_nothing_private_reaches_the_audit_the_log_or_a_status_answer(self):
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.debug("start")
            request, token = self.issued(consent=self.consent(), proxy=PROXY)
            self.assertEqual(self.redeem(token, proxy=PROXY + "x").status_code, 403)
            self.assertEqual(self.redeem(token, proxy=PROXY).status_code, 200)
        status = self.api.get("/api/staff/document-requests/" + request, headers=signed_in("ravi")).text
        stored = "".join(str(self.db.execute("SELECT * FROM " + table).fetchall()) for table in (
            "document_events", "document_requests", "document_commands", "document_consents", "documents"))
        for secret in (token, SECRET_WORDS, "Asha", PROXY, BORN, "Haemoglobin"):
            for name, place in (("log", "\n".join(logs.output)), ("status", status), ("tables", stored)):
                self.assertNotIn(secret, place, name)
        self.assertIn(documents.token_digest(token), stored)

    def test_no_conversation_model_or_report_status_code_can_reach_documents(self):
        """Only the wiring may import documents.py."""
        allowed = {"main.py", "retention.py", "documents.py"}
        for path in Path(documents.__file__).parent.rglob("*.py"):
            if path.name not in allowed and not path.name.startswith("test_"):
                self.assertIsNone(re.search(r"^\s*(import|from) (documents|document_store)\b", path.read_text("utf-8"), re.M),
                                  path.name)


class RoleTests(DocumentCase):
    def test_each_role_against_each_command(self):
        document, request = self.upload(), self.request()
        consent = self.consent()
        new = {"document": document, "patient": self.patient, "recipient": "patient"}
        commands = {
            "upload": [("documents", self.file()), (f"documents/{document}/versions", self.file())],
            "review": [("document-consents", {"patient": self.patient, "proxy_identity": PROXY}),
                       (f"document-requests/{request}/approve", None), (f"document-requests/{request}/deny", None)],
            "release": [("document-requests", new), (f"document-requests/{request}/verify", self.proof()),
                        (f"document-requests/{request}/issue", None), (f"document-requests/{request}/resend", None)],
            "revoke": [(f"document-consents/{consent}/withdraw", None), (f"document-requests/{request}/revoke", None)],
        }
        refusals = lambda: self.db.execute("SELECT count(*) FROM document_events WHERE outcome='role'").fetchone()[0]
        before = refusals()
        for who in ("uma", "ravi", "rela", "vik", "nina"):
            for role, calls in commands.items():
                for path, body in calls:
                    if role in STAFF[who]:
                        continue
                    with self.subTest(who=who, path=path):
                        self.assertEqual(self.post(who, path, body, expect=403)["reason"], "role")
        self.assertEqual(self.state(request), "requested")
        self.assertEqual(refusals() - before, 5 * 11 - 11)
        for who, expect in (("uma", 200), ("ravi", 200), ("rela", 200), ("vik", 200), ("nina", 403)):
            answer = self.api.get("/api/staff/document-requests/" + request, headers=signed_in(who))
            self.assertEqual(answer.status_code, expect)

    def test_the_reviewer_who_recorded_the_consent_cannot_approve_the_release(self):
        request = self.request(consent=self.consent())
        self.step(request, "verify", body=self.proof(PROXY))
        self.assertEqual(self.step(request, "approve", "cora", expect=403)["reason"], "same_person")
        self.assertEqual(self.step(request, "approve", "ravi")["state"], "approved")

    def test_role_changes_are_audited(self):
        for action, outcome in (("grant", "ok"), ("grant", "unchanged"), ("remove", "ok"), ("remove", "unchanged")):
            documents.change_role(self.db, action, "nina", "upload")
            self.assertEqual(self.db.execute("""SELECT command,actor,outcome,username,role FROM document_events
                ORDER BY seq DESC LIMIT 1""").fetchone(), (action, "console", outcome, "nina", "upload"))

    def test_consent_commands_name_the_consent_in_the_audit(self):
        consent = self.consent()
        self.post("vik", f"document-consents/{consent}/withdraw")
        self.post("vik", f"document-consents/{consent}/withdraw", expect=404)
        self.post("nina", f"document-consents/{consent}/withdraw", expect=403)
        self.assertEqual(self.db.execute("""SELECT command,outcome FROM document_events WHERE consent_id=%s
            ORDER BY seq""", (consent,)).fetchall(),
                         [("consent", "ok"), ("withdraw", "ok"), ("withdraw", "unknown"), ("withdraw", "role")])

    def test_the_right_role_is_enough_for_its_own_commands(self):
        consent = self.consent()                                # review
        request = self.request(consent=consent)                 # upload, release
        self.step(request, "verify", body=self.proof(PROXY))
        self.step(request, "approve", "ravi")
        self.step(request, "issue")
        self.step(request, "resend")
        self.step(request, "revoke", "vik")
        self.post("uma", f"documents/{self.document}/versions", self.file())
        self.post("vik", f"document-consents/{consent}/withdraw")

    def test_no_sign_in_or_a_wrong_password_is_401(self):
        request = self.request()
        for auth in (None, ("ravi", "wrong-password-123")):
            answer = self.api.post(f"/api/staff/document-requests/{request}/approve", auth=auth,
                                   headers={"Idempotency-Key": str(uuid4())})
            self.assertEqual(answer.status_code, 401)

    def test_nobody_approves_what_they_uploaded_requested_or_verified_even_with_every_role(self):
        for step in ("upload", "request", "verify"):
            who = lambda name, usual: "all" if name == step else usual
            document = self.post(who("upload", "uma"), "documents", self.file())["id"]
            request = self.post(who("request", "rela"), "document-requests",
                                {"document": document, "patient": self.patient, "recipient": "patient"})["id"]
            self.step(request, "verify", who("verify", "rela"), self.proof())
            with self.subTest(step=step):
                self.assertEqual(self.step(request, "approve", "all", expect=403)["reason"], "same_person")
                self.assertEqual(self.step(request, "approve", "ravi")["state"], "approved")


class RecipientTests(DocumentCase):
    def test_a_document_cannot_be_requested_for_another_patient(self):
        body = {"document": self.upload(), "patient": self.other, "recipient": "patient"}
        self.assertEqual(self.post("rela", "document-requests", body, expect=403)["reason"], "wrong_patient")

    def test_a_new_version_cannot_move_a_document_to_another_patient(self):
        document = self.upload()
        answer = self.post("uma", f"documents/{document}/versions", self.file(patient=self.other), expect=403)
        self.assertEqual(answer["reason"], "wrong_patient")

    def test_wrong_details_do_not_verify(self):
        request = self.request()
        wrong = {"date_of_birth": "1970-01-01"}
        self.assertEqual(self.step(request, "verify", body=wrong, expect=403)["reason"], "identity")
        self.assertEqual(self.state(request), "requested")

    def test_staff_get_three_wrong_tries_per_request(self):
        request = self.request()
        for _ in range(documents.MAX_ATTEMPTS):
            self.assertEqual(self.step(request, "verify", body={"date_of_birth": "1970-01-01"}, expect=403)["reason"], "identity")
        self.hospital.failures.clear()
        self.assertEqual(self.step(request, "verify", body=self.proof(), expect=409)["reason"], "too_many_tries")
        self.assertEqual(self.step(request, "deny", "ravi")["state"], "denied")

    def test_a_patient_locked_at_the_hospital_does_not_lose_the_link(self):
        request, token = self.issued()
        waiting = self.request()
        self.hospital.failures[self.patient] = 3
        for _ in range(documents.MAX_ATTEMPTS + 1):
            self.assertEqual(self.redeem(token).status_code, 503)
            self.assertEqual(self.step(waiting, "verify", body=self.proof(), expect=503)["reason"], "hospital_unavailable")
        self.hospital.failures.clear()
        self.assertEqual(self.redeem(token).status_code, 200)
        self.assertEqual(self.step(waiting, "verify", body=self.proof())["state"], "verified")

    def test_the_wrong_patient_cannot_use_the_link_and_three_tries_end_it(self):
        request, token = self.issued()
        for _ in range(documents.MAX_ATTEMPTS):
            self.assertEqual(self.state(request), "issued")
            self.assert_refused(self.redeem(token, born="1970-01-01"))
        self.assertEqual(self.events(request)[-1], ("revoke", "system", "attempts", "revoked"))
        self.hospital.failures.clear()
        self.assert_refused(self.redeem(token))

    def test_a_proxy_needs_an_active_consent_for_this_patient(self):
        document, elsewhere = self.upload(), self.consent(patient=self.other)
        withdrawn = self.consent()
        self.post("vik", f"document-consents/{withdrawn}/withdraw")
        for recipient, consent in (("proxy", None), ("proxy", elsewhere), ("proxy", withdrawn), ("patient", self.consent())):
            body = {"document": document, "patient": self.patient, "recipient": recipient, "consent": consent}
            with self.subTest(recipient=recipient, consent=consent):
                self.assertEqual(self.post("rela", "document-requests", body, expect=403)["reason"], "consent")

    def test_the_wrong_proxy_neither_verifies_nor_redeems(self):
        request = self.request(consent=self.consent())
        for proxy in ("SYNTH-ID-0000", ""):
            self.assertEqual(self.step(request, "verify", body=self.proof(proxy), expect=403)["reason"], "identity")
        self.step(request, "verify", body=self.proof(PROXY))
        self.step(request, "approve", "ravi")
        self.step(request, "issue")
        recipient, token = self.inbox.messages[-1]
        self.assertTrue(recipient.startswith("proxy:"))
        self.assert_refused(self.redeem(token, proxy="SYNTH-ID-0000"))
        self.assert_refused(self.redeem(token))  # the patient's own details do not open a link approved for the proxy
        self.assertEqual(self.redeem(token, proxy=" synth-id-7788 ").content, TEXT)

    def test_a_proxy_cannot_use_a_link_approved_for_the_patient(self):
        self.consent()
        _, token = self.issued()
        self.assert_refused(self.redeem(token, proxy=PROXY))

    def test_withdrawn_consent_stops_every_later_step(self):
        consent = self.consent()
        approved = self.approved(consent=consent, proxy=PROXY)
        issued, token = self.issued(consent=consent, proxy=PROXY)
        self.post("vik", f"document-consents/{consent}/withdraw")
        self.step(approved, "issue", expect=409)
        self.assert_refused(self.redeem(token, proxy=PROXY))
        for request in (approved, issued):
            self.assertIn(("revoke", "system", "consent", "revoked"), self.events(request))

    def test_no_answer_from_the_hospital_is_not_a_wrong_answer(self):
        request, token = self.issued()
        def down(_):
            raise httpx.ConnectError("down")
        with patch.object(hospital_link, "transport", httpx.MockTransport(down)):
            for _ in range(documents.MAX_ATTEMPTS + 1):
                self.assertEqual(self.redeem(token).status_code, 503)
            other = self.request()
            self.assertEqual(self.step(other, "verify", body=self.proof(), expect=503)["reason"], "hospital_unavailable")
        self.assertEqual(self.state(other), "requested")
        self.assertEqual(self.redeem(token).status_code, 200)


class TokenTests(DocumentCase):
    def checks(self):
        """How often the hospital was asked for a birth date. The background sync also calls the hospital."""
        return sum(path.endswith("/verify") for _, path, _ in list(self.hospital.sources))

    def test_a_guessed_token_is_refused_audited_and_never_asks_the_hospital(self):
        self.issued()
        before = self.checks()
        self.assert_refused(self.redeem("A" * 43))
        self.assertEqual(self.checks(), before)
        last = self.db.execute("SELECT command,outcome FROM document_events ORDER BY seq DESC LIMIT 1").fetchone()
        self.assertEqual(last, ("redeem", "unknown"))

    def test_an_expired_link(self):
        request, token = self.issued()
        minutes = self.db.execute("""SELECT extract(epoch FROM token_expires-now())/60 FROM document_requests
            WHERE id=%s""", (request,)).fetchone()[0]
        self.assertTrue(14 < minutes <= documents.LINK_MINUTES)
        self.db.execute("UPDATE document_requests SET token_expires=now()-interval '1 second' WHERE id=%s", (request,))
        self.assert_refused(self.redeem(token))
        self.assertEqual(self.state(request), "expired")
        self.step(request, "resend", expect=409)

    def test_a_link_that_expires_while_the_hospital_answers(self):
        request, token = self.issued()
        with self.during_the_check(lambda: self.db.execute(
                "UPDATE document_requests SET token_expires=now()-interval '1 second' WHERE id=%s", (request,))):
            self.assert_refused(self.redeem(token))
        self.assertEqual(self.state(request), "expired")

    def test_a_used_link(self):
        request, token = self.issued()
        key = uuid4()
        self.assertEqual(self.redeem(token, key=key).status_code, 200)
        self.assert_refused(self.redeem(token))
        again = self.redeem(token, key=key)  # the first answer was lost: say so honestly, but do not hand it out twice
        self.assertEqual((again.status_code, again.json()["reason"]), (409, "collected"))
        self.assertNotIn(SECRET_WORDS, again.text)
        self.assertEqual(self.state(request), "redeemed")

    def test_many_at_once_give_exactly_one_document(self):
        for same_key in (True, False):
            request, token = self.issued()
            key, gate = uuid4(), threading.Barrier(8)

            def go(_):
                gate.wait()
                return self.redeem(token, key=key if same_key else None).status_code
            with ThreadPoolExecutor(8) as pool:
                codes = list(pool.map(go, range(8)))
            with self.subTest(same_key=same_key):
                self.assertEqual(codes.count(200), 1, codes)
                self.assertEqual(self.state(request), "redeemed")
                self.assertEqual(len([e for e in self.events(request) if e[3] == "redeemed"]), 1)

    def test_parallel_wrong_guesses_cannot_pass_the_limit(self):
        request, token = self.issued()
        before = self.checks()
        with ThreadPoolExecutor(8) as pool:
            codes = list(pool.map(lambda _: self.redeem(token, born="1970-01-01").status_code, range(8)))
        self.assertEqual(set(codes), {403})
        self.assertEqual(self.checks() - before, documents.MAX_ATTEMPTS)
        self.assertEqual(self.state(request), "revoked")

    def during_the_check(self, act):
        """Run act() while the hospital is checking the recipient, after the link was found valid."""
        real = documents.is_patient

        def slow(*args):
            answer = real(*args)
            act()
            return answer
        return patch.object(documents, "is_patient", slow)

    def test_revocation_during_redemption_wins(self):
        request, token = self.issued()
        with self.during_the_check(lambda: self.step(request, "revoke", "vik")):
            self.assert_refused(self.redeem(token))
        self.assertEqual(self.state(request), "revoked")

    def test_a_link_sent_again_during_redemption_ends_the_old_one(self):
        request, old = self.issued()
        with self.during_the_check(lambda: self.step(request, "resend")):
            self.assert_refused(self.redeem(old))
        self.assertEqual(self.state(request), "issued")
        self.assertEqual(self.redeem(self.inbox.messages[-1][1]).status_code, 200)

    def test_replacement_and_withdrawal_during_redemption_win(self):
        request, token = self.issued()
        document = self.document
        with self.during_the_check(lambda: self.post("uma", f"documents/{document}/versions", self.file())):
            self.assert_refused(self.redeem(token))
        self.assertEqual(self.state(request), "revoked")
        consent = self.consent()
        request, token = self.issued(consent=consent, proxy=PROXY)
        with self.during_the_check(lambda: self.post("vik", f"document-consents/{consent}/withdraw")):
            self.assert_refused(self.redeem(token, proxy=PROXY))
        self.assertEqual(self.state(request), "revoked")

    def test_a_replaced_version_ends_links_to_the_old_one(self):
        request, token = self.issued()
        self.assertEqual(self.post("uma", f"documents/{self.document}/versions", self.file(PDF, "application/pdf"))["version"], 2)
        self.assertEqual(self.events(request)[-1], ("revoke", "system", "replaced", "revoked"))
        self.assert_refused(self.redeem(token))
        _, fresh = self.issued(document=self.document)
        self.assertEqual(self.redeem(fresh).content, PDF)

    def test_the_address_limit(self):
        with patch("limits.client_address", return_value="203.0.113.9"):
            codes = [self.redeem("B" * 43).status_code for _ in range(21)]  # 10 a minute, over at most two minutes
        self.assertEqual(codes[:10], [403] * 10)
        self.assertIn(429, codes)

    def test_unknown_addresses_share_a_higher_limit(self):
        with patch.object(documents, "SHARED_PER_MINUTE", 15):
            codes = [self.redeem("B" * 43).status_code for _ in range(31)]  # over at most two minutes
        self.assertEqual(codes[:15], [403] * 15)
        self.assertIn(429, codes)
        self.assertGreater(documents.SHARED_PER_MINUTE, documents.ADDRESS_PER_MINUTE)


class DeliveryTests(DocumentCase):
    def failing(self, error):
        return patch.object(self.inbox, "send", side_effect=error)

    def test_the_same_send_twice_is_one_message(self):
        request, key = self.approved(), uuid4()
        with ThreadPoolExecutor(4) as pool:
            states = list(pool.map(lambda _: self.step(request, "issue", key=key)["state"], range(4)))
        self.assertEqual(states, ["issued"] * 4)
        self.assertEqual(len(self.inbox.messages), 1)
        self.step(request, "issue", expect=409)  # another key is another command, and that one is not possible now
        self.assertEqual(len(self.inbox.messages), 1)

    def test_a_key_cannot_be_used_for_something_else(self):
        request, key = self.approved(), uuid4()
        self.step(request, "issue", key=key)
        self.assertEqual(self.step(request, "resend", key=key, expect=409)["reason"], "key_reused")
        self.assertEqual(self.step(self.approved(), "issue", key=key, expect=409)["reason"], "key_reused")

    def test_a_key_is_required(self):
        answer = self.api.post(f"/api/staff/document-requests/{self.approved()}/issue", headers=signed_in("rela"))
        self.assertEqual(answer.status_code, 422)

    def test_repeated_create_commands_make_one_thing(self):
        key, body = uuid4(), self.file()
        first = self.post("uma", "documents", body, key)
        self.assertEqual(self.post("uma", "documents", body, key), first)
        body, key = {"document": first["id"], "patient": self.patient, "recipient": "patient"}, uuid4()
        self.assertEqual(self.post("rela", "document-requests", body, key)["id"],
                         self.post("rela", "document-requests", body, key)["id"])

    def test_resend_replaces_the_link_and_is_limited(self):
        request, old = self.issued()
        self.step(request, "resend")
        self.assertEqual(self.inbox.messages[0][0], self.inbox.messages[1][0])
        self.assert_refused(self.redeem(old))
        self.step(request, "resend")
        self.assertEqual(self.step(request, "resend", expect=409)["reason"], "too_many_sends")
        self.assertEqual(self.redeem(self.inbox.messages[-1][1]).status_code, 200)

    def test_unavailable_mail_is_a_failure_that_can_be_sent_again(self):
        request = self.approved()
        with self.failing(documents.Unavailable("no")) as send:
            answer = self.step(request, "issue")
        self.assertEqual((answer["state"], answer["delivery"]), ("delivery_failed", "failed"))
        self.assert_refused(self.redeem(send.call_args.args[1]))
        answer = self.step(request, "resend")
        self.assertEqual((answer["state"], answer["delivery"]), ("issued", "accepted"))
        self.assertEqual(self.redeem(self.inbox.messages[-1][1]).status_code, 200)

    def test_an_unclear_send_is_unknown_and_never_called_delivered(self):
        request = self.approved()
        with self.failing(TimeoutError("SECRET-IN-ERROR")) as send, self.assertLogs(level="WARNING") as logs:
            answer = self.step(request, "issue")
        self.assertEqual((answer["state"], answer["delivery"]), ("issued", "unknown"))
        self.assertNotIn("SECRET", str(logs.output))
        self.assertNotIn(send.call_args.args[1], str(logs.output))
        self.assertEqual(self.redeem(send.call_args.args[1]).status_code, 200)  # it may have arrived, so it works
        self.assertEqual(self.api.get(f"/api/staff/document-requests/{request}", headers=signed_in("vik")).json()["delivery"],
                         "unknown")

    def test_approval_says_nothing_about_delivery(self):
        request = self.approved()
        answer = self.api.get(f"/api/staff/document-requests/{request}", headers=signed_in("vik")).json()
        self.assertEqual((answer["state"], answer["delivery"], answer["sends"]), ("approved", "none", 0))
        self.assertNotIn("token", str(answer).replace("token_expires", ""))


class StoreTests(DocumentCase):
    def assert_not_stored(self, body, reason, expect=422):
        before = self.db.execute("SELECT count(*) FROM document_files").fetchone()
        self.assertEqual(self.post("uma", "documents", body, expect=expect)["reason"], reason)
        self.assertEqual(self.db.execute("SELECT count(*) FROM document_files").fetchone(), before)
        self.assertEqual(self.db.execute("SELECT outcome FROM document_events ORDER BY seq DESC LIMIT 1").fetchone()[0], reason)

    def test_what_is_not_accepted(self):
        for name, content, media_type, reason in (
                ("not marked synthetic", b"a real looking report", "text/plain", "not_synthetic"),
                ("not a pdf", TEXT, "application/pdf", "type"), ("cut-off pdf", PDF[:-7], "application/pdf", "type"),
                ("binary as text", TEXT + b"\x00", "text/plain", "type"), ("web page", TEXT, "text/html", "type"),
                ("empty", b"", "text/plain", "size"),
                ("too large", TEXT + b"a" * document_store.MAX_BYTES, "text/plain", "size"),
                ("infected", TEXT + document_store.INFECTED, "text/plain", "infected")):
            with self.subTest(name):
                self.assert_not_stored(self.file(content, media_type), reason)

    def test_a_scanner_that_fails_or_answers_strangely_lets_nothing_in_or_out(self):
        approved = self.approved()
        for scan in ({"side_effect": RuntimeError("down")}, {"return_value": None}, {"return_value": "CLEAN?"}):
            with self.subTest(scan), patch.object(documents.scanner, "scan", create=True, **scan):
                self.assert_not_stored(self.file(), "scan_unavailable", 503)
                self.assertEqual(self.step(approved, "issue", expect=503)["reason"], "scan_unavailable")
        self.assertEqual((self.state(approved), len(self.inbox.messages)), ("approved", 0))

    def test_a_damaged_file_is_not_handed_out_and_the_link_stays(self):
        request, token = self.issued()
        file_id = self.db.execute("SELECT file_id FROM documents WHERE id=%s", (self.document,)).fetchone()[0]
        self.db.execute("UPDATE document_files SET content=%s WHERE file_id=%s", (TEXT + b"!", file_id))
        for _ in range(documents.MAX_ATTEMPTS + 1):  # not the recipient's mistake, so no try is lost
            self.assertEqual(self.redeem(token).status_code, 503)
        self.assertEqual(self.state(request), "issued")
        self.db.execute("UPDATE document_files SET content=%s WHERE file_id=%s", (TEXT, file_id))
        self.assertEqual(self.redeem(token).status_code, 200)

    def test_the_store_says_it_does_not_encrypt_and_the_table_refuses_anything_else(self):
        self.assertFalse(documents.store.encrypted)
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.execute("INSERT INTO document_files VALUES (%s,'x','x',false)", (uuid4(),))

    def test_no_name_or_path_is_taken_from_the_upload(self):
        body = {**self.file(), "filename": "../../etc/passwd", "file_id": str(uuid4())}
        made = self.post("uma", "documents", body)
        stored = self.db.execute("SELECT file_id FROM documents WHERE id=%s", (made["id"],)).fetchone()[0]
        self.assertNotIn(str(stored), (body["file_id"], made["id"]))
        self.assertNotIn(str(stored), str(made))

    def test_retention_removes_contents_first_and_the_audit_last(self):
        request, _ = self.issued()
        fresh = self.request()
        kept = self.document
        self.db.execute("UPDATE document_requests SET updated_at=now()-interval '31 days' WHERE id=%s", (request,))
        self.db.execute("UPDATE documents SET uploaded_at=now()-interval '31 days'")
        with psycopg.connect() as db:
            self.assertGreaterEqual(documents.forget(db, 30), 1)
        self.assertEqual(self.db.execute("SELECT id::text FROM document_requests WHERE id=ANY(%s::uuid[])",
                                         ([request, fresh],)).fetchall(), [(fresh,)])
        self.assertEqual(self.db.execute("""SELECT count(*) FROM document_files f WHERE NOT EXISTS
            (SELECT 1 FROM documents d WHERE d.file_id=f.file_id)""").fetchone()[0], 0)
        self.assertTrue(self.db.execute("SELECT 1 FROM documents WHERE id=%s", (kept,)).fetchone())
        self.assertTrue(self.events(request))


class FlagTests(unittest.TestCase):
    """Without the flag the routes do not exist. No database is needed."""
    ROUTES = [("POST", "/api/staff/documents"), ("POST", f"/api/staff/documents/{uuid4()}/versions"),
              ("POST", "/api/staff/document-consents"), ("POST", f"/api/staff/document-consents/{uuid4()}/withdraw"),
              ("POST", "/api/staff/document-requests"), ("GET", f"/api/staff/document-requests/{uuid4()}"),
              *(("POST", f"/api/staff/document-requests/{uuid4()}/{command}")
                for command in ("verify", "approve", "deny", "issue", "resend", "revoke")),
              ("POST", "/api/documents/redeem")]

    def app(self, **env):
        with patch.dict(os.environ, env):
            if "V2S_DOCUMENTS" not in env:
                os.environ.pop("V2S_DOCUMENTS", None)
            app = FastAPI()
            documents.mount(app, main.operator)
            return app

    def test_off_is_the_default_and_every_route_is_404(self):
        for env in ({}, {"V2S_DOCUMENTS": ""}, {"V2S_DOCUMENTS": "off"}):
            app = self.app(**env)
            self.assertEqual(app.openapi()["paths"], {})
            for method, path in self.ROUTES:
                with self.subTest(env=env, path=path):
                    self.assertEqual(TestClient(app).request(method, path, content=b"{bad json").status_code, 404)

    def test_the_list_of_routes_is_complete(self):
        app = self.app(V2S_DOCUMENTS="simulated", VOCURA_ENV="development")
        self.assertEqual(sum(len(methods) for methods in app.openapi()["paths"].values()), len(self.ROUTES))

    def test_any_other_value_or_place_refuses_to_start(self):
        for env in ({"V2S_DOCUMENTS": "1"}, {"V2S_DOCUMENTS": "real"},
                    {"V2S_DOCUMENTS": "simulated", "VOCURA_ENV": "production"},
                    {"V2S_DOCUMENTS": "simulated", "VOCURA_ENV": "pilot"}):
            with self.subTest(env), self.assertRaises(RuntimeError):
                self.app(**env)
        with patch.dict(os.environ):
            os.environ.pop("VOCURA_ENV", None)  # not set is not the same as development
            with self.assertRaises(RuntimeError):
                self.app(V2S_DOCUMENTS="simulated")


class WiringTests(unittest.TestCase):
    """main.py itself, in both settings."""
    def paths(self, setting):
        code = "import main; print(sum(getattr(r, 'path', '').startswith(('/api/staff/document', '/api/documents')) for r in main.app.routes))"
        env = {**os.environ, "V2S_DOCUMENTS": setting, "VOCURA_ENV": "development"}
        done = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, env=env,
                              cwd=Path(main.__file__).parent)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])
        return int(done.stdout.split()[-1])

    def test_the_routes_exist_only_when_simulated(self):
        self.assertEqual(self.paths("off"), 0)
        self.assertGreater(self.paths("simulated"), 8)

    def test_the_lab_default_is_off(self):
        answer = TestClient(main.app).post("/api/documents/redeem", json={})
        self.assertEqual(answer.status_code, 404)
