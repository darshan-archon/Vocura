"""Cross-channel regression cases. Uses only the disposable test schemas."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import httpx

import main
from redact import redact
from test_escalation import ReceptionApiCase
from test_hospital_link import ConnectedCase, SERVICE


class SafetyOrderTests(ReceptionApiCase):
    def test_slow_warning_survives_typed_confirmation(self):
        made = self.client.post("/api/calls", json={}).json()
        self.call = made["call"]
        self.offer()
        entered, release = Event(), Event()

        def classify(text):
            entered.set()
            if not release.wait(8):
                raise TimeoutError()
            return "staff"

        self.intent.side_effect = classify
        key = uuid4()
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.turn, "my relative has felt very strange since breakfast", key)
            try:
                self.assertTrue(entered.wait(4))
                path = f"/internal/calls/{self.call}/outcome"
                self.assertEqual(self.client.get(path, params={"turn_id":key}, headers=SERVICE).json()["status"],"pending")
                answer = self.client.post(f"/api/calls/{self.call}/text",
                    json={"text":"yes confirm","turn_id":str(uuid4()),"secret":made["close_secret"]})
                answer.raise_for_status()
                self.assertIn("staff",answer.json()["reply"])
            finally:
                release.set()
            first.result()
        self.assertEqual(self.packet()["urgency"],"Urgent")
        self.assertEqual(self.db.execute("""SELECT count(*), count(*) FILTER (WHERE turn_id=%s)
            FROM turns WHERE call_id=%s""",(key,self.call)).fetchone(),(3,1))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.assertFalse(self.db.execute("SELECT 1 FROM pending_screens WHERE call_id=%s",(self.call,)).fetchone())

    def test_interrupted_screen_survives_process_loss(self):
        self.offer()
        self.db.execute("INSERT INTO pending_screens VALUES (%s,%s,'digest',now()-interval '40 seconds')",
                        (self.call,uuid4()))
        main.reconcile_calls()
        main.reconcile_calls()
        self.assertEqual(self.packet()["reason"],"Safety screening unavailable")
        self.turn("yes confirm")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_warning_pairs_without_model(self):
        self.intent.side_effect = httpx.ConnectError("offline")
        for words in ["yes confirm but she is not responding", "I have no chest pain but I can't get my breath",
                      "I feel very strange, my vision has gone blurry all of a sudden",
                      "meri mummy uth nahi rahi hain","पापा उठ नहीं रहे हैं"]:
            with self.subTest(words=words):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
                self.turn(words)
                self.assertEqual(self.packet()["urgency"],"Urgent")
        self.intent.assert_not_called()

    def test_audio_problem_is_a_human_request(self):
        self.turn("I can't hear the doctor on this call")
        self.assertEqual(self.packet()["reason"],"Caller requested staff")

    def test_interpreter(self):
        self.turn("I need an interpreter, I don't speak Hindi")
        self.assertEqual(self.packet()["reason"],"Caller requested staff")

    def test_split_warning(self):
        self.turn("I can't")
        self.turn("breathe")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_uncertainty_needs_more_than_a_bare_yes(self):
        self.offer()
        self.assertIn("yes confirm",self.turn("maybe"))
        self.turn("yes")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_withdrawal_and_mixed_language(self):
        for text in ["Don't book that","actually never mind","sorry, wrong patient",
                     "no wait I have to ask my wife","yes but don't confirm yet","book mat karna","अभी नहीं"]:
            with self.subTest(words=text):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
                self.offer()
                self.turn(text)
                self.turn("yes")
                self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_disputed_identity_during_pause_suppresses_slip_and_handback(self):
        self.offer()
        self.turn("speak to staff")
        self.turn("sorry wrong patient")
        self.assertIsNone(main.call_progress(self.db,self.call))
        with self.assertRaisesRegex(main.HTTPException, "Identity disputed"):
            main.handback(self.call,user={})

    def test_absent_worker_call_has_no_privacy_permission(self):
        response = self.client.get(f"/internal/calls/{uuid4()}/transfer",headers=SERVICE)
        self.assertEqual(response.status_code,404)

    def test_mask_contact_details(self):
        self.assertEqual(redact("example.person@example.invalid 90000.12345"),"(email) ••••••2345")
        self.assertNotIn("one two",redact("my confirmation is one two three four"))

    def test_admission_replay_and_dispute(self):
        data = {"request_id":str(uuid4()),"device":str(uuid4())}
        def dial(_):
            response = self.client.post("/api/calls",json=data)
            response.raise_for_status()
            return response.json()
        with ThreadPoolExecutor(3) as threads:
            res = list(threads.map(dial,range(3)))
        self.assertEqual(len({(r["call"],r["close_secret"]) for r in res}),1)
        self.assertEqual(self.client.post("/api/calls",json={**data,"language":"hi-IN"}).status_code,409)
        path = "/api/calls/"+res[0]["call"]
        self.client.post(path+"/end",json={"secret":res[0]["close_secret"]}).raise_for_status()
        self.assertEqual(self.client.post("/api/calls",json=data).status_code,409)

    def test_missing_browser_preserves_urgent_followup(self):
        made = self.client.post("/api/calls", json={"request_id":str(uuid4())}).json()
        self.call = made["call"]
        self.turn("I cannot breathe")
        self.db.execute("UPDATE calls SET browser_seen=now()-interval '65 seconds' WHERE id=%s",(self.call,))
        main.reconcile_calls()
        self.assertTrue(self.packet()["canAccept"])
        main.reconcile_calls([self.call])
        self.assertTrue(self.packet()["ended"])
        self.assertFalse(self.packet()["canAccept"])
        self.assertTrue(self.packet()["canResolve"])

    def test_expiry_revokes_status_and_staff_media(self):
        made = self.client.post("/api/calls",json={}).json()
        self.call = made["call"]
        self.turn("I cannot breathe")
        transfer = lambda: self.client.post(f"/api/calls/{self.call}/transfer",json={"secret":made["close_secret"]}).status_code
        self.db.execute("UPDATE calls SET opened_at=now()-interval '16 minutes' WHERE id=%s",(self.call,))
        self.assertEqual(transfer(),200)       # somebody was called for them: the usual quarter of an hour does not cut that off
        self.db.execute("UPDATE calls SET opened_at=now()-interval '121 minutes' WHERE id=%s",(self.call,))
        self.assertEqual(transfer(),404)
        self.assertFalse(self.packet()["canAccept"])
        self.assertEqual(self.client.post(f"/api/staff/handoffs/{self.call}/accept",
            auth=(os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"])).status_code,409)


class PrivateSpeechTests(ConnectedCase):
    def test_typed_registration_protects_replacement_worker(self):
        made = self.client.post("/api/calls",json={}).json()
        def privacy():
            return self.client.get(f"/internal/calls/{made['call']}/transfer",headers=SERVICE).json()
        self.assertTrue(privacy()["cloudAllowed"])
        for words in ["I am a new patient","9780012345","yes"]:
            response = self.client.post(f"/api/calls/{made['call']}/text",
                json={"secret":made["close_secret"],"turn_id":str(uuid4()),"text":words})
            response.raise_for_status()
            self.assertFalse(privacy()["cloudAllowed"])
            if words.startswith("I am"):
                self.assertTrue(privacy()["awaiting_digits"])
