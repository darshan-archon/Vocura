import re
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from conversation import NO_CONTEXT, RESET_REPLY
from test_escalation import ReceptionApiCase
from test_hospital_link import ConnectedCase, SERVICE
from test_visits import VisitCase
from test_knowledge import Model


class MemoryTests(ReceptionApiCase):
    def test_repeat_refreshes_offer_without_renewing_or_booking(self):
        self.offer()
        def offer():
            return self.db.execute("SELECT offered,offer_expires_at FROM calls WHERE id=%s",(self.call,)).fetchone()
        first = offer()
        for question in ("can you repeat that?", "which doctor was that", "phir se bolo", "फिर से बताओ"):
            self.assertIn("yes confirm", self.turn(question))
            self.assertEqual(offer(),first)
        self.db.execute("UPDATE calls SET offer_expires_at=now() WHERE id=%s",(self.call,))
        self.assertIn("expired",self.turn("say that again"))
        self.assertIsNone(offer()[0])
        self.turn("yes confirm")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_memory_is_local_and_safety_precedes_followup(self):
        self.offer()
        prior = self.call
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)",(self.call,))
        self.assertEqual(self.turn("which doctor was that"),NO_CONTEXT)
        self.call = prior
        self.turn("what about tomorrow but I have chest pain")
        self.assertEqual(self.packet()["urgency"],"Urgent")
        self.assertEqual(self.turn("repeat that"),"")

    def test_closed_time_change_and_reset(self):
        self.offer()
        self.turn("how about tomorrow afternoon")
        tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date()+timedelta(days=1)
        self.assertEqual(self.db.execute("SELECT preferred_date,period FROM calls WHERE id=%s",
                                      (self.call,)).fetchone(),(tomorrow,"afternoon"))
        self.assertEqual(self.turn("start over"),RESET_REPLY)
        self.assertEqual(self.turn("which doctor was that"),NO_CONTEXT)
        self.assertEqual(self.db.execute("SELECT offered,preferred_date,period FROM calls WHERE id=%s",
                                      (self.call,)).fetchone(),(None,None,"any"))
        self.intent.assert_not_called()

    def test_repeat_public_answer_requires_fresh_evidence(self):
        with patch("knowledge.httpx.post",side_effect=Model()):
            first = self.turn("Where can I park?")
            core = re.sub(r" (?:Is there anything else you'd like to know|Can I help with anything else)\?$", "", first)   # the repeat is the answer itself
            self.assertIn(self.turn("can you repeat that"), {first, core})
            self.assertIn(self.turn("repeat that"), {first, core})
            self.db.execute("UPDATE knowledge_sections SET status='withdrawn'")
            self.assertIn("could not verify",self.turn("can you repeat that"))

    def test_interrupted_offer_needs_confirmation_after_readback(self):
        import os
        self.offer()
        body = {"call_id":str(self.call), "turn_id":str(uuid4()), "text":"yes confirm", "interrupted":True}
        def submit():
            return self.client.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},json=body)
        first = submit()
        self.assertIn("offered time", first.json()["reply"])
        self.assertEqual(first.json()["reply"],submit().json()["reply"])
        body["interrupted"] = False
        self.assertEqual(submit().status_code,409)
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.assertIn("confirmed",self.turn("yes confirm"))

    def test_ambiguous_move_is_not_a_booking_or_change(self):
        self.offer()
        self.assertIn("new appointment or to move",self.turn("Please move the next available appointment."))
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        self.intent.assert_not_called()

    def test_interrupted_warning_always_preempts(self):
        import os
        self.offer()
        response = self.client.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
            json={"call_id":str(self.call),"turn_id":str(uuid4()),"text":"yes but I cannot breathe","interrupted":True})
        self.assertTrue(response.json()["triage"])
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_never_repeats_private_reply(self):
        self.db.execute("""INSERT INTO turns(call_id,turn_id,said,reply,decided_by)
            VALUES (%s,%s,'check','Private information 1234','rules')""",(self.call,uuid4()))
        self.assertEqual(self.turn("say that again"),NO_CONTEXT)


class InterruptedVisitTests(VisitCase):
    def test_cancel_during_readback_requires_another_confirmation(self):
        self.assertIn("confirm to cancel", self.verify("Cancel my appointment"))
        response = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id":str(self.call), "turn_id":str(uuid4()), "text":"confirm to cancel", "interrupted":True})
        self.assertIn("stopped speaking", response.json()["reply"])
        self.assertIsNone(self.db.execute("SELECT cancelled_at FROM bookings WHERE ref=%s",(self.ref,)).fetchone()[0])
        self.assertIn("has been cancelled", self.turn("confirm to cancel"))


class ConnectedMemoryTests(ConnectedCase):
    def test_directory_followups_keep_department_until_changed(self):
        self.new_call()
        self.assertIn("Which doctor", self.turn("I want to see an eye specialist"))
        self.assertIn("Dr Arjun Mehta",self.turn("which doctor was that"))
        self.turn("Dr Shah please")
        self.assertIn("Dr Neha Shah",self.turn("who is it with"))
        before = self.offered()
        self.assertIn("First floor, Block B",self.turn("where is it"))
        self.assertIn("glasses",self.turn("what should I bring"))
        self.assertEqual(self.offered(),before)
        self.turn("what about tomorrow morning")
        self.assertIn("Dr Neha Shah",self.turn("can you repeat that"))
        self.turn("Dr Arjun Mehta")
        self.assertIn("Dr Arjun Mehta",self.turn("remind me"))
        self.assertNotIn("Shah",self.turn("remind me"))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
