import os
from uuid import uuid4

from notifications import deliver_due
from test_escalation import ReceptionApiCase


class NotificationTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.offer()
        self.key = uuid4()
        self.turn("yes confirm", self.key)
        self.ref, self.slot = self.db.execute("SELECT ref,starts FROM bookings WHERE call_id=%s", (self.call,)).fetchone()
        self.auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])

    def authenticate(self, action, scope="view", actor="patient"):
        record = "proxy-" + self.ref if actor == "proxy" else self.reviewed_identity(self.ref)
        if actor == "proxy":
            lead = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
            self.client.post("/api/staff/consents", auth=lead, json={"reference":self.ref,
                "proxy_identity":record, "scope":scope, "record":record}).raise_for_status()
        grant = self.client.post("/api/staff/access", auth=self.auth, json={"reference": self.ref, "actor": actor,
            "scope": scope, "identity_record":record, "consent_record":record if actor=="proxy" else ""})
        grant.raise_for_status()
        data = grant.json()
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.assertIn("six digit", self.turn(action))
        return self.turn(f"{data['patient']} {data['code']}")

    def test_confirmation_and_timed_reminder_are_idempotent(self):
        self.turn("yes confirm", self.key)
        rows = self.db.execute("""SELECT kind,delivered_at IS NOT NULL FROM visit_messages WHERE ref=%s
            ORDER BY id""", (self.ref,)).fetchall()
        self.assertEqual([row[0] for row in rows], ["Confirmation", "Reminder"])
        self.assertTrue(rows[0][1])
        self.db.execute("""UPDATE visit_messages SET delivered_at=NULL,due_at=now()+interval '1 hour'
            WHERE ref=%s AND kind='Reminder'""", (self.ref,))
        deliver_due(self.db)
        self.assertNotIn("Reminder for", self.authenticate("Read my messages"))
        self.db.execute("UPDATE visit_messages SET due_at=now() WHERE ref=%s AND kind='Reminder'", (self.ref,))
        deliver_due(self.db)
        first = self.db.execute("SELECT delivered_at FROM visit_messages WHERE ref=%s AND kind='Reminder'", (self.ref,)).fetchone()
        deliver_due(self.db)
        self.assertIsNotNone(first[0])
        self.assertEqual(first,self.db.execute("SELECT delivered_at FROM visit_messages WHERE ref=%s AND kind='Reminder'",
                                              (self.ref,)).fetchone())
        reply = self.turn("Read my messages")
        self.assertIn("Confirmation for", reply)
        self.assertIn("Reminder for", reply)

    def test_reschedule_replaces_messages_only_on_confirmation(self):
        self.assertIn("confirm to reschedule", self.authenticate("Reschedule", "reschedule"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM visit_messages WHERE ref=%s", (self.ref,)).fetchone(), (2,))
        key = uuid4()
        self.turn("yes confirm", key)
        self.turn("yes confirm", key)
        rows = self.db.execute("SELECT kind,slot FROM visit_messages WHERE ref=%s AND current ORDER BY id",
                               (self.ref,)).fetchall()
        self.assertEqual([x[0] for x in rows], ["Time changed", "Reminder"])
        self.assertNotEqual(rows[0][1], self.slot)
        self.assertEqual(rows[0][1], rows[1][1])
        self.assertNotIn("Confirmation for", self.turn("Read my messages"))

    def test_past_reminder_is_never_delivered(self):
        self.db.execute("""UPDATE visit_messages SET due_at=now()-interval '2 days',
            slot=(now() AT TIME ZONE 'Asia/Kolkata')-interval '1 hour',delivered_at=NULL
            WHERE ref=%s AND kind='Reminder'""", (self.ref,))
        deliver_due(self.db)
        self.assertEqual(self.db.execute("SELECT delivered_at FROM visit_messages WHERE ref=%s AND kind='Reminder'",
                                         (self.ref,)).fetchone(), (None,))

    def test_proxy_cannot_read_inbox(self):
        self.assertIn("could not verify", self.authenticate("Read my reminders", actor="proxy"))

    def test_patient_reads_only_their_own_current_slot(self):
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.offer()
        self.turn("yes confirm")
        other = self.db.execute("SELECT starts FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        result = self.authenticate("Read my appointment messages")
        self.assertIn(self.slot.strftime("%A %B %d at %I:%M %p"), result)
        self.assertNotIn(other.strftime("%A %B %d at %I:%M %p"), result)
