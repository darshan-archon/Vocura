import os
from unittest.mock import patch
from uuid import uuid4

from test_escalation import ReceptionApiCase


class VisitCase(ReceptionApiCase):
    def setUp(self):
        # The 15 second reminder worker would deliver mid-test. Tests here set delivery themselves.
        self.enterContext(patch("notifications.dispatch"))
        super().setUp()
        self.auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.offer()
        self.turn("yes confirm")
        self.ref = self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]

    def arrive_today(self):
        slot = self.db.execute("""INSERT INTO slots VALUES (date_trunc('day',now() AT TIME ZONE 'Asia/Kolkata')
            + interval '18 hours' + nextval('events_seq_seq') * interval '1 second') RETURNING starts""").fetchone()[0]
        self.db.execute("UPDATE bookings SET starts=%s WHERE ref=%s", (slot,self.ref))

    def verify(self, phrase, scope="visit"):
        response = self.client.post("/api/staff/access", auth=self.auth, json={"reference": self.ref,
            "identity_record":self.reviewed_identity(self.ref),"actor":"patient","scope":scope})
        response.raise_for_status()
        grant = response.json()
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.assertIn("six digit", self.turn(phrase))
        return self.turn(f"{grant['patient']} {grant['code']}")

    def update(self, status):
        return self.client.post(f"/api/staff/visits/{self.ref}/status", auth=self.auth, json={"status":status})

    def check_in(self):
        self.arrive_today()
        self.assertIn("confirm to check in", self.verify("Check me in"))
        self.assertIn("checked in", self.turn("yes confirm"))


class VisitTests(VisitCase):
    def test_cancel_request_survives_verification_and_requires_confirmation(self):
        self.assertIn("confirm to cancel", self.verify("Please cancel my booking"))
        self.assertIn("unchanged", self.turn("no"))
        self.assertIsNone(self.db.execute("SELECT cancelled_at FROM bookings WHERE ref=%s", (self.ref,)).fetchone()[0])
        self.assertIn("confirm to cancel", self.turn("मेरा अपॉइंटमेंट रद्द करें"))
        self.assertIn("yes confirm to cancel", self.turn("yes"))
        key = uuid4()
        reply = self.turn("yes confirm to cancel", key)
        self.assertIn("has been cancelled", reply)
        self.assertEqual(self.turn("yes confirm to cancel", key), reply)
        self.assertEqual(self.db.execute("SELECT starts,cancelled_at IS NOT NULL FROM bookings WHERE ref=%s",
                                         (self.ref,)).fetchone(), (None,True))
        self.assertEqual(self.db.execute("SELECT count(*) FROM notice_outbox WHERE ref=%s AND kind='cancellation'",
                                         (self.ref,)).fetchone()[0], 1)

    def test_split_spoken_cancellation_after_verification(self):
        self.assertIn("confirm to cancel", self.verify("Cancel my appointment"))
        self.intent.reset_mock()
        self.assertIn("yes confirm to cancel", self.turn("Yes"))
        self.assertIsNone(self.db.execute("SELECT cancelled_at FROM bookings WHERE ref=%s", (self.ref,)).fetchone()[0])
        self.assertIn("has been cancelled", self.turn("Confirm to cancel"))

    def test_cancel_confirmation_is_bound_to_the_time_the_patient_heard(self):
        self.assertIn("confirm to cancel", self.verify("Cancel my appointment"))
        self.arrive_today()
        self.assertNotIn("has been cancelled", self.turn("yes confirm"))
        self.assertIsNone(self.db.execute("SELECT cancelled_at FROM bookings WHERE ref=%s", (self.ref,)).fetchone()[0])

    def test_patient_queue_and_staff_transitions(self):
        self.check_in()
        self.assertIn("0 patients ahead", self.turn("What is my queue position"))
        self.assertEqual(self.update("Completed").status_code,409)
        self.assertEqual(self.update("In progress").status_code,200)
        self.assertIn("In progress", self.turn("visit status"))
        self.assertEqual(self.update("Completed").status_code,200)
        self.assertEqual(self.update("Completed").status_code,200)
        self.assertIn("Completed", self.turn("visit status"))

    def test_queue_counts_only_waiting_patients_ahead(self):
        self.check_in()
        first = self.ref
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.offer()
        self.turn("yes confirm")
        self.ref = self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.check_in()
        self.assertIn("1 patient ahead", self.turn("queue status"))
        self.ref = first
        self.update("In progress").raise_for_status()
        self.assertIn("0 patients ahead", self.turn("queue status"))

    def test_reminder_status_survives_verification_and_check_in(self):
        # tomorrow's visit is due its reminder at once: the sender may already have run while the caller was being verified
        self.assertRegex(self.verify("What is my reminder status?"), "Your reminder is (?:pending|in your messages)")
        self.db.execute("UPDATE visit_messages SET delivered_at=NULL WHERE ref=%s AND kind='Reminder'", (self.ref,))
        self.assertIn("pending", self.turn("reminder status"))
        self.db.execute("UPDATE visit_messages SET delivered_at=now() WHERE ref=%s AND kind='Reminder'",(self.ref,))
        self.assertIn("in your messages",self.turn("reminder status"))
        self.check_in()
        self.assertIn("no upcoming reminder", self.turn("reminder status"))
        self.assertFalse(self.db.execute("SELECT 1 FROM notice_outbox WHERE ref=%s AND kind='reminder' AND status='pending'", (self.ref,)).fetchone())

    def test_future_arrival_rejected(self):
        self.assertIn("appointment date", self.verify("Check me in"))
        self.assertIn("appointment date", self.turn("yes confirm"))
        self.assertEqual(self.update("In progress").status_code,404)

    def test_queue_lookup_and_decline_do_not_check_in(self):
        self.arrive_today()
        self.assertIn("not checked in", self.verify("queue status"))
        self.assertIn("not checked in", self.turn("yes confirm"))
        self.turn("check me in")
        self.turn("cancel")
        self.assertIn("not checked in", self.turn("yes confirm"))

    def test_view_only_access_and_staff_authentication(self):
        self.arrive_today()
        self.assertIn("could not verify",self.verify("Check me in","view"))
        self.assertEqual(self.client.post(f"/api/staff/visits/{self.ref}/status",
                                         json={"status":"In progress"}).status_code,401)

    def test_distress_before_arrival_confirmation(self):
        self.arrive_today()
        self.verify("Check me in")
        self.turn("I am terrified")
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.turn("yes confirm"), "")
        self.assertEqual(self.update("In progress").status_code,404)
