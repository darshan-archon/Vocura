import os
from unittest.mock import patch
import psycopg
from uuid import uuid4

import notifications
from notifications import deliver_due, email_one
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

    def test_mail_accepted_then_rollback_never_resends(self):
        self.db.execute("""INSERT INTO registry_profiles(patient_no,full_name,name_key,birth_date,email,source,recorded_by)
            SELECT patient_no,'Example','example','1990-01-01','patient@example.test','fixture','fixture'
            FROM demo_patients WHERE origin_call=%s""",(self.call,))
        self.db.execute("UPDATE bookings SET visit_type='Follow-up' WHERE ref=%s", (self.ref,))
        key = self.db.execute("""UPDATE visit_messages SET due_at=now() WHERE ref=%s AND kind='Reminder'
                                 RETURNING id""",(self.ref,)).fetchone()[0]
        with patch.dict(os.environ,REGISTRY_MAIL_FROM="reception@example.test"), patch("registry_mail.send_message") as send:
            with psycopg.connect() as db:
                self.assertTrue(email_one(db,False))
                db.rollback()
            with psycopg.connect() as db:
                self.assertFalse(email_one(db,False))
            send.assert_called_once()
            self.assertTrue(self.db.execute("""SELECT 1 FROM appointment_mail_guard
                WHERE source='visit_messages' AND message_id=%s""", (key,)).fetchone())

    def test_rescheduled_reminder_email_uses_only_current_slot(self):
        self.db.execute("""INSERT INTO registry_profiles(patient_no,full_name,name_key,birth_date,email,source,recorded_by)
            SELECT patient_no,'Example','example','1990-01-01','patient@example.test','fixture','fixture'
            FROM demo_patients WHERE origin_call=%s""",(self.call,))
        self.db.execute("UPDATE bookings SET visit_type='Follow-up' WHERE ref=%s",(self.ref,))
        self.authenticate("Reschedule","reschedule")
        self.turn("yes confirm")
        new_slot = self.db.execute("SELECT starts FROM bookings WHERE ref=%s",(self.ref,)).fetchone()[0]
        self.db.execute("UPDATE visit_messages SET due_at=now() WHERE kind='Reminder' AND ref=%s",(self.ref,))
        with patch.dict(os.environ,REGISTRY_MAIL_FROM="reception@example.test"), patch("registry_mail.send_message") as send:
            with psycopg.connect() as db:
                self.assertTrue(email_one(db,False))
                self.assertFalse(email_one(db,False))
            message,address = send.call_args.args
            send.assert_called_once()
            self.assertEqual(address,"patient@example.test")
            for phrase in (new_slot.strftime("%d %b %Y at %H:%M"),"previous visit summary",
                           "questions from your previous visit","Main lobby"):
                self.assertIn(phrase,message.get_content())
            self.assertNotIn(self.slot.strftime("%d %b %Y at %H:%M"),message.get_content())
        self.assertEqual(self.db.execute("""SELECT mailed_at FROM visit_messages WHERE ref=%s AND
            kind='Reminder' AND slot=%s""",(self.ref,self.slot)).fetchone(),(None,))

    def test_a_reminder_that_cannot_be_written_or_sent_does_not_block_the_next_one(self):
        first = self.call
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.offer()
        self.turn("yes confirm")
        other = self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        quiet = "UPDATE visit_messages SET mailed_at=now() WHERE kind='Reminder'"
        self.db.execute(quiet)
        self.addCleanup(self.db.execute, quiet)  # nothing left due for the other tests
        for call, ref, age, email in ((first, self.ref, 2, "first@example.test"), (self.call, other, 1, "other@example.test")):
            self.db.execute("""INSERT INTO registry_profiles(patient_no,full_name,name_key,birth_date,email,source,recorded_by)
                SELECT patient_no,'Example','example','1990-01-01',%s,'fixture','fixture' FROM demo_patients
                WHERE origin_call=%s ON CONFLICT (patient_no) DO UPDATE SET email=excluded.email""", (email, call))
            self.db.execute("""UPDATE visit_messages SET mailed_at=NULL,due_at=now()-%s*interval '1 minute'
                WHERE ref=%s AND kind='Reminder' AND current""", (age, ref))
        real = notifications.visit_details
        guides = patch("notifications.visit_details", side_effect=lambda db, ref: None if ref == self.ref else real(db, ref))
        with patch.dict(os.environ, REGISTRY_MAIL_FROM="reception@example.test"), patch("registry_mail.send_message") as send:
            with guides, self.assertLogs(level="WARNING") as logged, psycopg.connect() as db:
                self.assertTrue(email_one(db, False))  # set aside
                self.assertTrue(email_one(db, False))
            self.assertEqual(send.call_args.args[1], "other@example.test")
            self.assertNotIn(self.ref, " ".join(logged.output))
            # One the mail server refused earlier is due again: a reminder never tried still goes before it.
            self.db.execute("UPDATE visit_messages SET retry_after=now()-interval '1 second' WHERE ref=%s", (self.ref,))
            self.db.execute("UPDATE visit_messages SET mailed_at=NULL WHERE ref=%s AND kind='Reminder' AND current", (other,))
            send.reset_mock()
            with psycopg.connect() as db:
                self.assertTrue(email_one(db, False))
            self.assertEqual(send.call_args.args[1], "other@example.test")

    def test_only_approved_clinic_guide_enters_due_reminder(self):
        lead = (os.environ["SUPERVISOR_LOGIN"],os.environ["SUPERVISOR_PASSWORD"])
        path = "/api/staff/reminder-guides"
        template = next(g for g in self.client.get(path,auth=lead).json()
                        if g["clinic"]=="general" and g["visit_type"]=="New visit")
        updated = {**template,"preparation":"Fill in the new patient questionnaire"}
        self.client.put(path,json=updated,auth=self.auth).raise_for_status()  # any desk keeps the clinic guide
        self.addCleanup(lambda:self.client.put(path,json=template,auth=lead).raise_for_status())
        self.db.execute("UPDATE bookings SET visit_type='New visit' WHERE ref=%s",(self.ref,))
        self.db.execute("UPDATE visit_messages SET due_at=now() WHERE ref=%s AND kind='Reminder'",(self.ref,))
        deliver_due(self.db)
        reply = self.authenticate("Read my messages")
        self.assertIn(updated["preparation"],reply)
        self.assertIn(template["documents"],reply)
        self.assertIn(template["location"],reply)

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
