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

    def test_desk_ticket_revoked_on_sign_out(self):
        url = "/api/staff/session"
        signed = self.client.get(url,auth=self.auth,headers={"X-Vocura-Client":"console"})
        headers = {"X-Desk-Ticket":signed.headers["X-Desk-Ticket"]}
        self.assertEqual(self.client.get(url,headers=headers).json()["username"],self.auth[0])
        self.client.delete(url,headers=headers).raise_for_status()
        self.assertEqual(self.client.get(url,headers=headers).status_code,401)
