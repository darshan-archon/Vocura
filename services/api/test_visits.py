import os
from uuid import uuid4

from test_escalation import ReceptionApiCase


class VisitCase(ReceptionApiCase):
    def setUp(self):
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
