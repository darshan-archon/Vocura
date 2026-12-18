"""Synthetic, authenticated patient and desk journeys."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
from test_escalation import ControlledMediaCase


class AssistanceTests(ControlledMediaCase):
    def setUp(self):
        super().setUp()
        body = self.client.post("/api/calls",json={}).json()
        self.call = body["call"]
        self.secret = body["close_secret"]
        self.url = f"/api/calls/{self.call}/"
        self.staff = f"/api/staff/handoffs/{self.call}/"
        self.auth = (os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"])

    def help(self, action, **data):
        return self.client.post(self.url+"assist",json={"secret":self.secret,"action":action,**data})

    def joined(self):
        self.help("staff").raise_for_status()
        attempt = self.client.post(self.staff + "accept", auth=self.auth).json()["attempt"]
        # Simulate the media poller's observation only. Confirmation goes through the desk endpoint.
        self.db.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s", (self.call,))
        self.client.post(self.staff + "communication", auth=self.auth,
                         json={"attempt": attempt, "action":"confirmed"}).raise_for_status()
        return attempt

    def text(self, text, key=None):
        return self.client.post(self.url+"text", json={"turn_id": key or str(uuid4()), "secret":self.secret, "text":text})

    def test_emergency_button_keeps_live_responder_and_confirmation(self):
        attempt = self.joined()
        for _ in range(2):
            state = self.help("urgent").json()
            self.assertEqual((state["phase"], state["attempt"]), ("connected", attempt))
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.packet()["owner"], self.auth[0])

    def test_staff_owned_turn_screens_urgent_only_and_rejects_id_conflicts(self):
        attempt = self.joined()
        key = str(uuid4())
        self.assertEqual(self.text("confirm", key).json()["reply"], "")
        self.assertEqual(self.text("a different message", key).status_code, 409)
        self.assertNotEqual(self.packet()["urgency"], "Urgent")
        for phrase in ("I have chest pain", "मुझे सांस नहीं आ रही", "saans lene mein dikkat"):
            result = self.text(phrase).json()
            self.assertTrue(result["triage"])
            self.assertEqual(result["reply"], "")
        self.assertEqual(self.packet()["attempt"], attempt)
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.intent.assert_not_called()

    def test_urgent_after_resolution_archives_previous_episode_and_reopens(self):
        old = self.joined()
        self.client.post(self.staff+"resolve",auth=self.auth,json={"note":"Previous question answered"}).raise_for_status()
        response = self.help("urgent")
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["attempt"], old)
        self.assertTrue(self.packet()["waiting"])
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.db.execute("SELECT episode->>'attempt' FROM handoff_archive WHERE call_id=%s",
                                         (self.call,)).fetchall(), [(old,)])
        self.assertEqual(self.help("audio_failed", attempt=old).status_code,409)

    def test_mixed_warning_during_audio_check_is_seen_without_automating(self):
        self.help("staff").raise_for_status()
        attempt = self.client.post(self.staff+"accept", auth=self.auth).json()["attempt"]
        self.db.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s", (self.call,))
        self.assertFalse(self.text("I have no chest pain").json()["triage"])
        self.assertTrue(self.text("मेरे chest में pain है").json()["triage"])
        self.assertEqual(self.packet()["attempt"], attempt)
        self.assertEqual(self.help("audio_failed", attempt=attempt).json()["phase"], "fallback")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_replaying_typed_warning_cannot_reopen_but_new_warning_can(self):
        self.joined()
        key = str(uuid4())
        self.assertTrue(self.text("I can't breathe", key).json()["triage"])
        self.client.post(self.staff+"resolve", auth=self.auth, json={"note":"First episode answered"}).raise_for_status()
        self.assertFalse(self.text("I can't breathe", key).json()["triage"])
        self.assertTrue(self.text("मुझे सांस नहीं आ रही").json()["triage"])
        self.assertTrue(self.packet()["waiting"])

    def test_operational_counts_distinguish_audio_and_follow_up(self):
        def counts():
            res = self.client.get("/api/staff/operations", auth=self.auth)
            self.assertEqual(res.headers["cache-control"], "no-store")
            return res.json()["handoffs"]

        initial = counts()
        self.help("urgent").raise_for_status()
        self.assertEqual(counts()["urgentUnconfirmed"], initial["urgentUnconfirmed"] + 1)
        attempt = self.client.post(self.staff+"accept", auth=self.auth).json()["attempt"]
        self.db.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s", (self.call,))
        self.assertEqual(counts()["urgentUnconfirmed"], initial["urgentUnconfirmed"] + 1)
        self.client.post(self.staff+"communication", auth=self.auth,
                         json={"attempt":attempt,"action":"confirmed"}).raise_for_status()
        self.assertEqual(counts(), initial)
        self.help("audio_failed", attempt=attempt).raise_for_status()
        self.client.post(self.url+"end", json={"secret":self.secret}).raise_for_status()
        self.assertEqual(counts(), initial | {"urgentFollowUp":initial["urgentFollowUp"] + 1})

    def test_typed_turn_same_workflow_conflict_and_close(self):
        body = {"turn_id":str(uuid4()),"text":"Please book an appointment","secret":self.secret}
        self.assertEqual(self.client.post(self.url+"text",json={**body,"secret":"wrong"}).status_code,404)
        first = self.client.post(self.url+"text",json=body)
        first.raise_for_status()
        self.assertEqual(self.client.post(self.url+"text",json=body).json()["reply"],first.json()["reply"])
        self.assertEqual(self.client.post(self.url+"text",json={**body,"text":"yes"}).status_code,409)
        self.assertEqual(self.db.execute("SELECT count(*) FROM turns WHERE call_id=%s",(self.call,)).fetchone()[0],1)
        self.client.post(self.url+"end",json={"secret":self.secret}).raise_for_status()
        self.assertEqual(self.client.post(self.url+"text",json=body).status_code,404)
        self.assertEqual(self.help("urgent").status_code,404)

    def test_same_login_concurrent_tabs_then_patient_reports_audio_failure(self):
        self.help("staff").raise_for_status()
        self.help("urgent").raise_for_status()
        self.assertEqual(self.packet()["urgency"],"Urgent")
        def claim(tab):
            return self.client.post(self.staff+"accept",auth=self.auth,headers={"X-Desk-Session":tab})
        tabs = [str(uuid4()),str(uuid4())]
        with ThreadPoolExecutor(2) as executor:
            responses = list(executor.map(claim,tabs))
        self.assertEqual(sorted(r.status_code for r in responses),[200,409])
        first = next(r.json()["attempt"] for r in responses if r.status_code==200)
        self.help("audio_failed",attempt=first).raise_for_status()
        self.assertTrue(self.packet()["waiting"])
        second = claim(tabs[1]).json()["attempt"]
        self.assertNotEqual(first,second)
        self.assertEqual(self.help("audio_failed",attempt=first).status_code,409)
        self.assertFalse(self.packet()["waiting"])
        self.client.post(self.staff+"communication",auth=self.auth,headers={"X-Desk-Session":tabs[1]},
                         json={"action":"failed","attempt":second}).raise_for_status()
        self.assertTrue(self.packet()["waiting"])

    def test_text_urgent_overrides_booking(self):
        self.turn("Book an appointment")
        result = self.client.post(self.url+"text",json={"turn_id":str(uuid4()),"secret":self.secret,"text":"I have chest pain"})
        self.assertTrue(result.json()["triage"])
        self.assertEqual(self.packet()["urgency"],"Urgent")

    def test_urgent_without_recent_authenticated_queue_check(self):
        def coverage():
            return self.client.get("/api/staff/operations",auth=self.auth).json()["coverage"]
        self.help("urgent").raise_for_status()
        signed = self.client.get("/api/staff/session", auth=self.auth, headers={"X-Vocura-Client":"console"})
        ticket = {"X-Desk-Ticket":signed.headers["X-Desk-Ticket"]}
        self.assertTrue(coverage()["urgentWithoutDeskPoll"])
        self.client.get("/api/staff/handoffs", headers=ticket).raise_for_status()
        active = coverage()
        self.assertEqual(active["recentDeskAccounts"], 1)
        self.assertIsNotNone(active["oldestUrgentSeconds"])
        self.assertFalse(active["urgentWithoutDeskPoll"])
        self.db.execute("UPDATE desk_sessions SET queue_polled_at=now()-interval '31 seconds'")
        self.assertTrue(coverage()["urgentWithoutDeskPoll"])
        self.client.get("/api/staff/handoffs", headers=ticket).raise_for_status()
        self.client.delete("/api/staff/session",headers=ticket).raise_for_status()
        self.assertTrue(coverage()["urgentWithoutDeskPoll"])

    def test_desk_ticket_revoked_on_sign_out(self):
        url = "/api/staff/session"
        signed = self.client.get(url,auth=self.auth,headers={"X-Vocura-Client":"console"})
        headers = {"X-Desk-Ticket":signed.headers["X-Desk-Ticket"]}
        self.assertEqual(self.client.get(url,headers=headers).json()["username"],self.auth[0])
        self.client.delete(url,headers=headers).raise_for_status()
        self.assertEqual(self.client.get(url,headers=headers).status_code,401)
