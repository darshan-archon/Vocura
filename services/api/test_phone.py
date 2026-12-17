import os
from uuid import uuid4

from test_escalation import ReceptionApiCase


class PhoneTests(ReceptionApiCase):
    def dial(self,language="en-IN"):
        response=self.client.post("/api/calls",headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},json={"channel":"phone","language":language})
        response.raise_for_status()
        admission=response.json()
        self.call=admission["call"]
        self.assertEqual(self.db.execute("SELECT channel,language,registry_patient FROM calls WHERE id=%s",
            (self.call,)).fetchone(),("phone",language,None))
        return admission

    def test_phone_record_status_requires_spoken_code(self):
        self.offer()
        self.turn("yes confirm")
        ref=self.db.execute("SELECT ref FROM bookings WHERE call_id=%s",(self.call,)).fetchone()[0]
        auth=(os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"])
        self.client.post(f"/api/staff/visits/{ref}/records",auth=auth,
                         json={"kind":"report","status":"Ready for collection"}).raise_for_status()
        grant=self.client.post("/api/staff/access",auth=auth,json={"reference":ref,
            "identity_record":self.reviewed_identity(ref),"actor":"patient","scope":"status"}).json()
        admission=self.dial()
        self.assertIn("six digit",self.turn("Where is my report?"))
        wrong="000000" if grant["code"]!="000000" else "999999"
        self.assertIn("could not verify",self.turn(f"{grant['patient']} {wrong}"))
        self.assertIn("Ready for collection",self.turn(f"{grant['patient']} {grant['code']}"))
        self.client.post(f"/api/calls/{self.call}/end",json={"secret":admission["close_secret"]}).raise_for_status()
        ended=self.client.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
            json={"call_id":self.call,"turn_id":str(uuid4()),"text":"Where is my report?"})
        self.assertEqual(404,ended.status_code)

    def test_phone_lookup_reaches_reception_without_page(self):
        self.dial()
        self.assertIn("stay on the call",self.turn("Am I already registered?"))
        self.assertEqual(self.packet()["reason"],"Existing patient record lookup requested")
