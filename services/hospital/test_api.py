import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

KEY = "test-integration-key"


class HospitalCase(unittest.TestCase):
    """Each class gets its own schema in the hospital database, seeded the same way as a fresh hospital."""

    @classmethod
    def setUpClass(cls):
        cls.schema = "hospital_test_" + uuid4().hex[:12]
        with psycopg.connect(dbname=os.environ.get("HOSPITAL_DB", "hospital"), autocommit=True) as db:
            db.execute("CREATE SCHEMA " + cls.schema)
        cls.addClassCleanup(cls.drop)
        cls.enterClassContext(patch.dict(os.environ, PGOPTIONS="-c search_path=" + cls.schema, INTEGRATION_KEY=KEY))
        from app import app
        cls.client = cls.enterClassContext(TestClient(app))
        cls.client.headers["Authorization"] = "Bearer " + KEY

    @classmethod
    def drop(cls):
        with psycopg.connect(dbname=os.environ.get("HOSPITAL_DB", "hospital"), autocommit=True) as db:
            db.execute("DROP SCHEMA " + cls.schema + " CASCADE")

    def setUp(self):
        from app import connect
        self.db = self.enterContext(connect(autocommit=True))

    def open_slot(self, offset=0):
        return self.client.get("/api/v1/slots").json()["slots"][offset]

    def patient(self, phone=None):
        phone = phone or "9" + uuid4().int.__str__()[:9]
        made = self.client.post("/api/v1/patients", json={"full_name": "Test Patient", "date_of_birth": "1990-03-12",
                                                          "phone": phone, "language": "en"})
        self.assertIn(made.status_code, (200, 201), made.text)
        return made.json()["id"], phone

    def book(self, slot, patient, key=None):
        return self.client.post("/api/v1/appointments", json={"slot_id": slot, "patient_id": patient},
                                headers={"Idempotency-Key": key or str(uuid4())})


class SeedTests(HospitalCase):
    def test_the_hospital_looks_lived_in(self):
        counts = self.db.execute("""SELECT (SELECT count(*) FROM departments), (SELECT count(*) FROM doctors),
            (SELECT count(*) FROM patients)""").fetchone()
        self.assertEqual(counts, (6, 10, 400))
        week = self.db.execute("""SELECT avg((status='booked')::int) FROM slots
            WHERE starts > now() AT TIME ZONE 'Asia/Kolkata' AND starts < (now() AT TIME ZONE 'Asia/Kolkata') + interval '7 days'""").fetchone()[0]
        self.assertTrue(0.2 < week < 0.5, week)
        self.assertTrue(self.db.execute("SELECT count(*) FROM appointments WHERE status='completed'").fetchone()[0] > 100)
        self.assertGreater(len(self.client.get("/api/v1/slots").json()["slots"]), 500)

    def test_shared_phone_numbers_exist_as_in_families(self):
        self.assertTrue(self.db.execute("SELECT 1 FROM patients GROUP BY phone HAVING count(*)>1 LIMIT 1").fetchone())


class AccessTests(HospitalCase):
    def test_a_key_is_required(self):
        self.assertEqual(self.client.get("/api/v1/doctors", headers={"Authorization": ""}).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/doctors", headers={"Authorization": "Bearer wrong"}).json(),
                         {"error": "unknown_key"})

    def test_switching_the_integration_off_refuses_every_call(self):
        self.db.execute("UPDATE integrations SET enabled=false")
        try:
            refused = self.client.get("/api/v1/doctors")
            self.assertEqual((refused.status_code, refused.json()), (403, {"error": "integration_disabled"}))
        finally:
            self.db.execute("UPDATE integrations SET enabled=true")
        self.assertEqual(self.client.get("/api/v1/doctors").status_code, 200)


class PatientTests(HospitalCase):
    def test_lookup_shows_first_names_only(self):
        phone = self.db.execute("SELECT phone FROM patients GROUP BY phone HAVING count(*)>1 LIMIT 1").fetchone()[0]
        found = self.client.get("/api/v1/patients/lookup", params={"phone": "+91 " + phone}).json()["patients"]
        self.assertGreater(len(found), 1)
        self.assertEqual(set(found[0]), {"id", "first_name"})
        self.assertNotIn(" ", found[0]["first_name"])

    def test_date_of_birth_verifies_and_locks_after_three_misses(self):
        patient, _ = self.patient()
        url = f"/api/v1/patients/{patient}/verify"
        self.assertTrue(self.client.post(url, json={"date_of_birth": "1990-03-12"}).json()["verified"])
        for _ in range(3):
            self.assertFalse(self.client.post(url, json={"date_of_birth": "1991-03-12"}).json()["verified"])
        locked = self.client.post(url, json={"date_of_birth": "1990-03-12"})
        self.assertEqual((locked.status_code, locked.json()["error"]), (429, "locked"))

    def test_registration_gives_a_number_by_sms_and_is_not_duplicated(self):
        patient, phone = self.patient()
        mrn = self.db.execute("SELECT mrn, registered_via FROM patients WHERE id=%s", (patient,)).fetchone()
        self.assertEqual(mrn[1], "voice reception")
        sms = self.db.execute("SELECT kind, body FROM messages WHERE patient_id=%s", (patient,)).fetchall()
        self.assertEqual(sms[0][0], "registration")
        self.assertIn(" ".join(mrn[0]), sms[0][1])
        again, _ = self.patient(phone)
        self.assertEqual(again, patient)

    def test_bad_phone_and_future_birth_date_are_refused(self):
        for body in ({"full_name": "A B", "date_of_birth": "1990-01-01", "phone": "12345"},
                     {"full_name": "A B", "date_of_birth": str(date.today() + timedelta(days=3)), "phone": "9876500000"}):
            self.assertEqual(self.client.post("/api/v1/patients", json=body).status_code, 422)


class AppointmentTests(HospitalCase):
    def test_booking_takes_the_slot_records_a_change_and_texts_the_patient(self):
        patient, _ = self.patient()
        slot = self.open_slot()
        cursor = self.client.get("/api/v1/changes", params={"after": 0}).json()["cursor"]
        made = self.book(slot["id"], patient)
        self.assertEqual(made.status_code, 201, made.text)
        body = made.json()
        self.assertEqual((body["slot_id"], body["status"], body["source"]), (slot["id"], "booked", "voice reception"))
        self.assertEqual(self.db.execute("SELECT status FROM slots WHERE id=%s", (slot["id"],)).fetchone()[0], "booked")
        feed = self.client.get("/api/v1/changes", params={"after": cursor}).json()
        self.assertEqual([(c["slot_id"], c["slot_status"]) for c in feed["changes"]], [(slot["id"], "booked")])
        sms = self.db.execute("SELECT body FROM messages WHERE patient_id=%s AND kind='confirmation'", (patient,)).fetchone()[0]
        self.assertIn(body["reference"], sms)

    def test_a_retry_with_the_same_key_books_once(self):
        patient, _ = self.patient()
        slot = self.open_slot()["id"]
        key = str(uuid4())
        first, second = self.book(slot, patient, key), self.book(slot, patient, key)
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.db.execute("SELECT count(*) FROM appointments WHERE slot_id=%s", (slot,)).fetchone()[0], 1)
        self.assertEqual(self.client.get("/api/v1/appointments", params={"idempotency_key": key}).json()[0]["id"],
                         first.json()["id"])

    def test_a_taken_slot_is_refused_and_a_key_is_required(self):
        patient, _ = self.patient()
        other, _ = self.patient()
        slot = self.open_slot()["id"]
        self.assertEqual(self.book(slot, patient).status_code, 201)
        taken = self.book(slot, other)
        self.assertEqual((taken.status_code, taken.json()), (409, {"error": "slot_taken"}))
        missing = self.client.post("/api/v1/appointments", json={"slot_id": slot, "patient_id": other})
        self.assertEqual(missing.status_code, 400)

    def test_reschedule_and_cancel_free_the_old_slot(self):
        patient, _ = self.patient()
        first, later = self.open_slot(0)["id"], self.open_slot(5)["id"]
        appointment = self.book(first, patient).json()["id"]
        moved = self.client.post(f"/api/v1/appointments/{appointment}/reschedule", json={"slot_id": later},
                                 headers={"Idempotency-Key": str(uuid4())})
        self.assertEqual(moved.json()["slot_id"], later)
        statuses = dict(self.db.execute("SELECT id, status FROM slots WHERE id=ANY(%s)", ([first, later],)).fetchall())
        self.assertEqual(statuses, {first: "open", later: "booked"})
        upcoming = self.client.get(f"/api/v1/patients/{patient}/appointments").json()
        self.assertEqual([a["id"] for a in upcoming], [appointment])
        cancelled = self.client.post(f"/api/v1/appointments/{appointment}/cancel", headers={"Idempotency-Key": str(uuid4())})
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(self.db.execute("SELECT status FROM slots WHERE id=%s", (later,)).fetchone()[0], "open")
        kinds = [k for (k,) in self.db.execute("SELECT kind FROM messages WHERE patient_id=%s ORDER BY id", (patient,))]
        self.assertEqual(kinds, ["registration", "confirmation", "rescheduled", "cancelled"])

    def test_bill_and_lab_status_for_a_past_visit(self):
        visit = self.db.execute("""SELECT a.patient_id FROM appointments a JOIN lab_orders l ON l.appointment_id=a.id
            JOIN bills b ON b.appointment_id=a.id JOIN slots s ON s.id=a.slot_id
            WHERE s.starts > now() - interval '50 days' LIMIT 1""").fetchone()[0]
        recent = self.client.get(f"/api/v1/patients/{visit}/visits").json()
        self.assertTrue(any(v["lab"] and v["bill"] for v in recent))

    def test_a_verification_code_goes_out_as_sms(self):
        patient, _ = self.patient()
        sent = self.client.post("/api/v1/messages", json={"patient_id": patient, "kind": "verification",
                                                          "body": "Your code is 1 2 3 4 5 6."})
        self.assertEqual(sent.status_code, 201)
        self.assertEqual(self.db.execute("SELECT kind FROM messages WHERE patient_id=%s ORDER BY id DESC", (patient,)).fetchone()[0],
                         "verification")


if __name__ == "__main__":
    unittest.main()
