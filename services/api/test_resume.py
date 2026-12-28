import os
import re
from uuid import uuid4

from test_escalation import ReceptionApiCase


class ResumeTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.original = self.call
        self.auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.reference = re.search(r"D-\d+", self.turn("I am a new patient"))[0]
        self.turn("Call me River")
        self.turn("referral")

    def issue(self):
        response = self.client.post("/api/staff/access", auth=self.auth, json={
            "reference": self.reference, "scope": "intake", "actor": "patient", "identity_record": self.reviewed_identity(self.reference)})
        response.raise_for_status()
        return response.json()

    def new_call(self, phrase="Resume my intake"):
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.assertIn("six digit", self.turn(phrase))

    def redeem(self, grant, key=None):
        return self.turn(f"{grant['patient']} {grant['code']}", key)

    def test_resume_saved_step_and_book_original_patient(self):
        self.assertIn(self.reference, self.turn("save my intake"))
        grant = self.issue()
        self.assertIn(self.reference, self.client.get("/api/staff/access", auth=self.auth).text)
        self.new_call()
        self.assertIn("assistance on arrival", self.redeem(grant))
        self.assertIn("River, referral", self.turn("yes"))
        self.assertIn("Registration complete", self.turn("yes confirm"))
        self.offer()
        self.assertIn("appointment is confirmed", self.turn("yes confirm"))
        self.assertEqual(self.db.execute("""SELECT p.patient_no,i.arrival_support FROM bookings b
            JOIN demo_patients p ON p.origin_call=b.call_id JOIN intake i USING(call_id)
            WHERE b.call_id=%s""", (self.original,)).fetchall(), [(grant["patient"], True)])
        self.assertIsNone(self.db.execute("SELECT 1 FROM demo_patients WHERE origin_call=%s", (self.call,)).fetchone())

    def test_second_verified_call_takes_over_without_stale_writes(self):
        first = self.issue()
        self.new_call()
        self.redeem(first)
        previous = self.call
        key = uuid4()
        self.assertIn("River", self.turn("yes", key))
        second = self.issue()
        self.new_call()
        self.assertIn("River", self.redeem(second))
        current = self.call
        for old in (previous, self.original):
            self.call = old
            self.assertNotIn("complete.", self.turn("yes confirm"))
        self.call = previous
        self.assertNotIn("River", self.turn("yes", key))
        self.call = current
        self.assertIn("complete.", self.turn("yes confirm"))

    def test_revocation_blocks_replay_and_final_confirmation(self):
        self.turn("yes")
        grant = self.issue()
        self.new_call()
        key = uuid4()
        self.assertIn("River", self.redeem(grant, key))
        self.client.post(f"/api/staff/access/{grant['id']}/revoke", auth=self.auth).raise_for_status()
        self.assertNotIn("River", self.redeem(grant, key))
        self.assertIn("could not verify", self.turn("yes confirm"))
        self.assertEqual(self.db.execute("SELECT stage FROM intake WHERE call_id=%s", (self.original,)).fetchone(), ("review",))

    def test_pending_recovery_escalates_without_disclosing_draft(self):
        self.issue()
        self.new_call()
        self.turn("I am terrified")
        self.assertEqual(self.packet()["context"], {})
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_verified_recovery_escalates_with_safe_context(self):
        grant = self.issue()
        self.new_call()
        self.redeem(grant)
        self.turn("I am terrified")
        self.assertEqual(self.packet()["context"]["Intake stage"], "support")
        self.assertNotIn("River", str(self.packet()))

    def test_draft_reference_and_proxy_do_not_authorize_recovery(self):
        payload = {"actor":"proxy","scope":"intake","reference":self.reference,
                   "identity_record":"reviewed","consent_record":"reviewed"}
        self.assertEqual(self.client.post("/api/staff/access", json=payload).status_code, 401)
        self.assertEqual(self.client.post("/api/staff/access", auth=self.auth, json=payload).status_code, 422)
        self.new_call()
        self.assertIn("could not verify", self.turn(self.reference))

    def test_wrong_purpose_and_expiry(self):
        grant = self.issue()
        self.new_call("Reschedule my appointment")
        self.assertIn("could not verify", self.redeem(grant))
        self.new_call()
        self.assertIn("assistance on arrival", self.redeem(grant))
        self.db.execute("UPDATE caller_access SET expires_at=now() WHERE id=%s", (grant["id"],))
        self.assertIn("could not verify", self.turn("yes"))

    def test_cancelled_intake_cannot_be_recovered(self):
        grant = self.issue()
        self.turn("cancel")
        self.new_call()
        self.assertIn("no saved intake", self.redeem(grant))

    def test_exact_resume_is_local_and_mixed_distress_is_screened(self):
        self.intent.return_value = "other"
        self.new_call()
        self.intent.reset_mock()
        self.intent.return_value = "staff"
        self.turn("Resume my intake but something feels very wrong")
        self.intent.assert_called_once()
        self.assertEqual(self.packet()["urgency"], "Urgent")
