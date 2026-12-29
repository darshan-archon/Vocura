import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
from fastapi.testclient import TestClient

import sms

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


class CompletionTests(HospitalCase):
    def test_a_visit_is_marked_as_seen_once_and_only_on_its_day(self):
        slot, (patient, _) = self.open_slot(-1), self.patient()
        visit = self.book(slot["id"], patient).json()["id"]
        path = f"/api/v1/appointments/{visit}/complete"
        with patch.dict(os.environ, VOCURA_DEMO_NO_SMS="0"):
            self.assertEqual((self.client.post(path).status_code, self.client.post(path).json()["error"]), (409, "this_visit_is_on_a_later_day"))
        self.db.execute("UPDATE slots SET starts=date_trunc('day', now() AT TIME ZONE 'Asia/Kolkata') WHERE id=%s", (slot["id"],))
        for _ in range(2):
            self.assertEqual(self.client.post(path).json()["status"], "completed")
        self.assertEqual(self.db.execute("SELECT count(*) FROM desk_activity WHERE detail=%s", (f"APT-{visit}",)).fetchone()[0], 1)
        self.assertEqual(self.client.post(f"/api/v1/appointments/{visit}/cancel", headers={"Idempotency-Key": str(uuid4())}).status_code, 409)
        self.assertEqual(self.client.post("/api/v1/appointments/99999999/complete").status_code, 404)


class CareTests(HospitalCase):
    def visit(self, days=0):
        """A visit that is over, `days` ago."""
        slot, (patient, _) = self.open_slot(-1), self.patient()
        visit = self.book(slot["id"], patient).json()["id"]
        self.db.execute("UPDATE appointments SET status='completed' WHERE id=%s", (visit,))
        self.db.execute("UPDATE slots SET starts=(now() AT TIME ZONE 'Asia/Kolkata')::date-%s+time '00:00'+%s*interval '1 second' WHERE id=%s",
                        (days, slot["id"] % 80000, slot["id"]))
        return visit, patient, slot

    def care(self, patient):
        return self.client.get("/api/v1/patients/care", params={"ids": str(patient)}).json()

    def test_a_report_is_listed_when_it_is_ready_and_never_its_result(self):
        visit, patient, _ = self.visit()
        path, test = f"/api/v1/appointments/{visit}/lab", {"test": "Lipid profile"}
        self.assertEqual(self.client.post(path, json={"test": "Anything", "status": "processing"}).status_code, 422)
        self.client.post(path, json={**test, "status": "processing"})
        self.assertEqual(self.care(patient), [])
        for _ in range(2):
            self.assertEqual(self.client.post(path, json={**test, "status": "ready for collection"}).status_code, 200)
        found = self.care(patient)
        self.assertEqual([(i["kind"], i["label"], i["appointment_id"]) for i in found], [("report", "Lipid profile", visit)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM lab_orders WHERE appointment_id=%s", (visit,)).fetchone()[0], 1)
        self.db.execute("UPDATE lab_orders SET updated_at=now()-interval '3 days' WHERE appointment_id=%s", (visit,))
        self.assertEqual(self.care(patient), [])

    def test_a_date_to_be_seen_again_is_the_doctors_and_can_be_changed_or_taken_back(self):
        visit, patient, _ = self.visit()
        path = f"/api/v1/appointments/{visit}/recalls"
        due = lambda days: (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=days)).isoformat()
        for wrong in ({"kind": "vaccine", "topic": "diabetes", "due": due(9)}, {"kind": "return", "topic": "visit", "due": due(0)},
                      {"kind": "return", "topic": "visit", "due": due(9), "every_months": 3}):
            self.assertEqual(self.client.post(path, json=wrong).status_code, 422, wrong)
        self.client.post(path, json={"kind": "return", "topic": "visit", "due": due(9)})
        made = self.client.post(path, json={"kind": "return", "topic": "visit", "due": due(14)}).json()
        self.assertEqual([(i["id"], i["due"]) for i in self.care(patient)], [(made["id"], due(14))])
        self.assertEqual(self.client.get(f"/api/v1/patients/{patient}").json()["care"][0]["label"], "Follow-up visit")
        self.assertEqual(self.client.post(f"/api/v1/recalls/{made['id'][7:]}/cancel").status_code, 200)
        self.assertEqual(self.care(patient), [])
        booked = self.book(self.open_slot(-1)["id"], patient).json()["id"]
        self.assertEqual(self.client.post(f"/api/v1/appointments/{booked}/recalls", json={"kind": "return", "topic": "visit", "due": due(9)}).status_code, 409)

    def test_a_regular_check_up_moves_on_once_they_came_and_a_single_one_ends(self):
        from app import months_on, next_due
        day = date(2027, 1, 31)
        self.assertEqual([months_on(day, n) for n in (1, 3, 12)], [date(2027, 2, 28), date(2027, 4, 30), date(2028, 1, 31)])
        self.assertEqual(next_due(day, 3, None, date(2027, 2, 5)), day)
        self.assertEqual(next_due(day, 3, None, date(2027, 2, 20)), date(2027, 4, 30))       # nobody came: the next one is still due
        self.assertEqual(next_due(day, 3, date(2027, 1, 10), date(2027, 1, 11)), date(2027, 4, 30))
        self.assertIsNone(next_due(day, None, date(2027, 1, 10), date(2027, 1, 11)))
        self.assertIsNone(next_due(day, None, None, date(2027, 2, 20)))


class AccessTests(HospitalCase):
    def test_local_sms_skip_cannot_be_enabled_with_an_external_source(self):
        from unittest.mock import patch
        from app import demo_verification
        with patch.dict(os.environ,VOCURA_ENV="development",VOCURA_DEMO_NO_SMS="1",
                        HOSPITAL_SOURCE="",HOSPITAL_SOURCE_URL="",SMS_GATEWAY_URL=""):
            self.assertTrue(demo_verification()["synthetic"])
            for field in ("HOSPITAL_SOURCE","HOSPITAL_SOURCE_URL","SMS_GATEWAY_URL","VOCURA_ENV","VOCURA_DEMO_NO_SMS"):
                with patch.dict(os.environ,{field:"disabled"}):
                    self.assertFalse(demo_verification()["synthetic"])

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
    def test_exact_patient_number_recognition(self):
        patient, phone = self.patient()
        mrn = self.db.execute("SELECT mrn FROM patients WHERE id=%s", (patient,)).fetchone()[0]
        path = "/api/v1/patients/recognize"
        response = self.client.post(path, json={"mrn": mrn, "line": phone})
        card = response.json()["patient"]
        self.assertEqual(set(card), {"id", "first_name", "age", "same_line"})
        self.assertTrue(card["same_line"])
        self.assertEqual(card["id"], patient)
        self.assertFalse(self.client.post(path, json={"mrn": mrn}).json()["patient"]["same_line"])
        self.assertIsNone(self.client.post(path, json={"mrn": "99999999999"}).json()["patient"])
        self.assertEqual(self.client.post(path, json={"mrn": mrn[:4]}).status_code, 422)
        self.assertEqual(self.client.post(path, json={"mrn": mrn}, headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_a_taken_number_and_a_free_one_answer_alike(self):
        taken, free = "98" + str(uuid4().int)[:8], "97" + str(uuid4().int)[:8]
        self.client.post("/api/v1/patients", json={"full_name": "Alike Test", "date_of_birth": "1985-04-02", "phone": taken})
        heard = {}
        for phone in (taken, free):
            answers = [self.client.post("/api/v1/patients/identify", json={"phone": phone, "date_of_birth": f"1990-05-0{day}"})
                       for day in (1, 2, 3, 4)]
            heard[phone] = [(a.status_code, a.json()) for a in answers]
        self.assertEqual(heard[taken], heard[free])
        self.assertEqual([status for status, _ in heard[free]], [200, 200, 200, 429])
        # locked: not even the right date is answered now
        self.assertEqual(self.client.post("/api/v1/patients/identify", json={"phone": taken, "date_of_birth": "1985-04-02"}).status_code, 429)
        self.assertNotIn(free, str(self.db.execute("SELECT phone FROM phone_failures").fetchall()))

    def test_identify_counts_parallel_guesses_one_by_one(self):
        from concurrent.futures import ThreadPoolExecutor
        phone = "97" + str(uuid4().int)[:8]
        with ThreadPoolExecutor(8) as pool:
            codes = list(pool.map(lambda day: self.client.post("/api/v1/patients/identify", json={
                "phone": phone, "date_of_birth": f"1990-05-{day:02}"}).status_code, range(1, 13)))
        self.assertEqual(sorted(codes), [200] * 3 + [429] * 9)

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

    def test_ten_wrong_dates_in_a_day_lock_until_the_day_passes(self):
        patient, _ = self.patient()
        url = f"/api/v1/patients/{patient}/verify"
        right, wrong = {"date_of_birth": "1990-03-12"}, {"date_of_birth": "1991-03-12"}
        self.db.execute("""INSERT INTO verification_failures(patient_id, at)
            SELECT %s, now()-interval '2 hours' FROM generate_series(1, 9)""", (patient,))
        self.assertTrue(self.client.post(url, json=right).json()["verified"])
        self.assertEqual(self.client.post(url, json=wrong).json(), {"verified": False, "attempts_left": 0})
        locked = self.client.post(url, json=right)  # the right answer earlier did not reset the count
        self.assertEqual((locked.status_code, locked.json()["error"]), (429, "locked"))
        self.assertIn(locked.json()["retry_after_minutes"], range(1310, 1321))
        self.db.execute("UPDATE verification_failures SET at=at-interval '23 hours' WHERE patient_id=%s", (patient,))
        self.assertTrue(self.client.post(url, json=right).json()["verified"])

    def test_simultaneous_first_visits_get_one_patient_number(self):
        from concurrent.futures import ThreadPoolExecutor
        phone = "94" + str(uuid4().int)[:8]
        def register(i):
            response = self.client.post("/api/v1/patients", headers={"Idempotency-Key":str(uuid4())},
                json={"full_name":"Meera Joshi" if i % 2 else "MEERA JOSHI", "date_of_birth":"1992-08-14",
                      "phone":phone, "language":"en"})
            response.raise_for_status()
            return response.json()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(register, range(8)))
        self.assertEqual(len({r["id"] for r in results}), 1)
        self.assertEqual(sum(r["created"] for r in results), 1)

    def test_registration_gives_a_number_by_sms_and_is_not_duplicated(self):
        patient, phone = self.patient()
        mrn = self.db.execute("SELECT mrn, registered_via FROM patients WHERE id=%s", (patient,)).fetchone()
        self.assertEqual(mrn[1], "voice reception")
        sms = self.db.execute("SELECT kind, body FROM messages WHERE patient_id=%s", (patient,)).fetchall()
        self.assertEqual(sms[0][0], "registration")
        self.assertIn(" ".join(mrn[0]), sms[0][1])
        again, _ = self.patient(phone)
        self.assertEqual(again, patient)

    def test_one_number_registers_only_a_few_patients_a_day_by_voice(self):
        phone = "97" + str(uuid4().int)[:8]
        codes = [self.client.post("/api/v1/patients", json={"full_name": f"Person {letter}", "date_of_birth": "1985-04-02", "phone": phone})
                 for letter in "abcdef"]
        self.assertEqual([c.status_code for c in codes], [201] * 5 + [429])
        self.assertEqual(codes[-1].json()["error"], "too_many_registrations")

    def test_bad_phone_and_future_birth_date_are_refused(self):
        for body in ({"full_name": "A B", "date_of_birth": "1990-01-01", "phone": "12345"},
                     {"full_name": "A B", "date_of_birth": str(date.today() + timedelta(days=3)), "phone": "9876500000"}):
            self.assertEqual(self.client.post("/api/v1/patients", json=body).status_code, 422)


class AppointmentTests(HospitalCase):
    def test_future_slot_id_cannot_bypass_window(self):
        patient, _ = self.patient()
        before = self.open_slot()["id"]
        appointment = self.book(before,patient).json()["id"]
        far = self.open_slot()["id"]
        self.db.execute("UPDATE slots SET starts=starts+interval '1 year' WHERE id=%s", (far,))
        try:
            rejected = self.book(far,patient)
            moved = self.client.post(f"/api/v1/appointments/{appointment}/reschedule",
                headers={"Idempotency-Key":str(uuid4())}, json={"slot_id":far,"expected_slot":before})
            for result in (rejected,moved):
                self.assertEqual(result.status_code,409)
                self.assertIn("outside_booking_window",result.text)
            self.assertEqual(self.db.execute("SELECT slot_id FROM appointments WHERE id=%s",(appointment,)).fetchone()[0],before)
        finally:
            self.db.execute("UPDATE slots SET starts=starts-interval '1 year' WHERE id=%s", (far,))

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

    def test_change_receipt_requires_the_right_visit_action_key_and_current_state(self):
        patient, _ = self.patient()
        before = self.open_slot()["id"]
        appointment = self.book(before,patient,str(uuid4())).json()["id"]
        path = f"/api/v1/appointments/{appointment}"
        key = {"Idempotency-Key":str(uuid4())}
        get = lambda: self.client.get(path+"/receipt/reschedule",headers=key)
        self.assertEqual(get().status_code,404)
        later = self.open_slot()["id"]
        moved = self.client.post(path+"/reschedule",headers=key,json={"slot_id":later,"expected_slot":before})
        self.assertEqual(moved.status_code,200)
        self.assertEqual(get().json(),moved.json())
        self.assertEqual(self.client.get(path+"/receipt/cancel",headers=key).status_code,404)
        self.assertEqual(self.client.get(f"/api/v1/appointments/{appointment+1}/receipt/reschedule",
                                         headers=key).status_code,404)
        other = {"Idempotency-Key":str(uuid4())}
        self.assertEqual(self.client.get(path+"/receipt/reschedule",headers=other).status_code,404)
        self.client.post(path+"/cancel",headers=other,json={"expected_slot":later}).raise_for_status()
        self.assertEqual(get().status_code,409)
        self.assertEqual(self.client.get(path+"/receipt/cancel",headers=other).json()["status"],"cancelled")

    def test_a_retry_with_the_same_key_books_once(self):
        patient, _ = self.patient()
        slot = self.open_slot()["id"]
        key = str(uuid4())
        first, second = self.book(slot, patient, key), self.book(slot, patient, key)
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.assertEqual(first.json(), second.json())
        other = self.open_slot()["id"]
        self.assertEqual(self.book(other,patient,key).status_code,422)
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
        stale = self.client.post(f"/api/v1/appointments/{appointment}/cancel", json={"expected_slot":first},
                                 headers={"Idempotency-Key":str(uuid4())})
        self.assertEqual(stale.status_code,409)
        cancelled = self.client.post(f"/api/v1/appointments/{appointment}/cancel", headers={"Idempotency-Key": str(uuid4())})
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(self.db.execute("SELECT status FROM slots WHERE id=%s", (later,)).fetchone()[0], "open")
        kinds = [k for (k,) in self.db.execute("SELECT kind FROM messages WHERE patient_id=%s ORDER BY id", (patient,))]
        self.assertEqual(kinds, ["registration", "confirmation", "rescheduled", "cancelled"])

    def test_only_children_see_the_childrens_doctor(self):
        adults, visits = self.db.execute("""SELECT count(*) FILTER (WHERE p.date_of_birth < current_date - interval '16 years 1 month'), count(*)
            FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN slots s ON s.id=a.slot_id
            JOIN doctors x ON x.id=s.doctor_id JOIN departments d ON d.id=x.department_id
            WHERE d.code='child' AND a.source='front desk'""").fetchone()
        self.assertEqual(adults, 0)
        self.assertGreater(visits, 50)

    def test_bill_and_lab_status_for_a_past_visit(self):
        visit = self.db.execute("""SELECT a.patient_id FROM appointments a JOIN lab_orders l ON l.appointment_id=a.id
            JOIN bills b ON b.appointment_id=a.id JOIN slots s ON s.id=a.slot_id
            WHERE s.starts > now() - interval '50 days' LIMIT 1""").fetchone()[0]
        recent = self.client.get(f"/api/v1/patients/{visit}/visits").json()
        self.assertTrue(any(v["lab"] and v["bill"] for v in recent))

    def test_place_in_the_queue_counts_only_who_is_waiting_for_the_same_doctor(self):
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        doctor, other = [i for (i,) in self.db.execute("SELECT id FROM doctors ORDER BY id LIMIT 2")]
        self.db.execute("UPDATE appointments a SET status='completed' FROM slots s WHERE s.id=a.slot_id AND a.status='arrived'")
        made = []
        for who, status, token in ((doctor, "arrived", 901), (doctor, "completed", 902), (other, "arrived", 903), (doctor, "arrived", 904),
                                   (doctor, "arrived", 905), (doctor, "booked", None)):
            patient = self.patient()[0]
            slot = self.db.execute("INSERT INTO slots(doctor_id,starts,status) VALUES (%s,%s,'booked') RETURNING id",
                                   (who, datetime.combine(today, datetime.min.time()) + timedelta(minutes=1 + len(made)))).fetchone()[0]
            self.db.execute("INSERT INTO appointments(slot_id,patient_id,visit_type,status,source,token) VALUES (%s,%s,'new',%s,'front desk',%s)",
                            (slot, patient, status, token))
            made.append(patient)
        ask = lambda patient: self.client.get(f"/api/v1/patients/{patient}/queue").json()
        self.assertEqual([ask(p)[0]["ahead"] for p in (made[0], made[3], made[4], made[5])], [0, 1, 2, None])
        self.assertEqual(ask(made[4])[0]["appointment"]["token"], 905)
        self.assertEqual(ask(made[1]), [])          # already seen
        self.assertEqual(ask(self.patient()[0]), [])

    def test_a_verification_code_goes_out_as_sms(self):
        patient, _ = self.patient()
        sent = self.client.post("/api/v1/messages", json={"patient_id": patient, "kind": "verification",
                                                          "body": "Your code is 1 2 3 4 5 6."})
        self.assertEqual(sent.status_code, 201)
        self.assertEqual(self.db.execute("SELECT kind FROM messages WHERE patient_id=%s ORDER BY id DESC", (patient,)).fetchone()[0],
                         "verification")

    def test_codes_are_limited_to_five_an_hour_and_twelve_a_day(self):
        patient, _ = self.patient()
        def code(kind="verification"):
            return self.client.post("/api/v1/messages", json={"patient_id": patient, "kind": kind, "body": "Code 1234."})
        def age(hours):
            self.db.execute("UPDATE messages SET created_at=created_at-%s*interval '1 hour' WHERE patient_id=%s", (hours, patient))
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda _: code().status_code, range(8)))
        self.assertEqual(sorted(answers), [201] * 5 + [429] * 3)
        self.assertEqual(code().json(), {"error": "too_many_codes"})
        self.assertEqual(code("reminder").status_code, 201)
        age(2)
        self.assertEqual([code().status_code for _ in range(5)], [201] * 5)
        age(2)
        self.assertEqual([code().status_code for _ in range(3)], [201, 201, 429])
        age(21)
        self.assertEqual(code().status_code, 201)

    def test_the_server_keeps_no_access_log_of_phone_numbers(self):
        self.assertIn('"--no-access-log"', (Path(__file__).parent / "Dockerfile").read_text())

    def test_an_approved_reminder_is_sent_once_however_often_it_is_retried(self):
        patient, _ = self.patient()
        message = {"patient_id": patient, "kind": "reminder", "body": "Reminder: your visit is tomorrow."}
        for _ in range(2):
            self.assertEqual(self.client.post("/api/v1/messages", json=message, headers={"Idempotency-Key": "o-1"}).status_code, 201)
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages WHERE patient_id=%s AND kind='reminder'",
                                         (patient,)).fetchone()[0], 1)
        self.assertEqual(self.client.post("/api/v1/messages", json={**message, "kind": "marketing"}).status_code, 422)


class DayClockTests(HospitalCase):
    def test_the_demo_clock_checks_patients_in_sees_them_and_marks_a_few_missed(self):
        import simulate
        from app import now
        # Tomorrow may be a closure or Sunday. Simulate the next actual clinic day.
        slot = self.db.execute("""SELECT id, starts FROM slots WHERE status='open' AND starts::date>%s
                               ORDER BY starts,id LIMIT 1""", (now().date(),)).fetchone()
        self.assertIsNotNone(slot, "Expected a future clinic session in the demo fixture")
        patient, _ = self.patient()
        appointment = self.book(slot[0], patient).json()["id"]
        missed, early, seen_after = simulate.timing(appointment)
        status = lambda: self.db.execute("SELECT status FROM appointments WHERE id=%s", (appointment,)).fetchone()[0]
        starts = slot[1]
        simulate.step(self.db, starts - timedelta(minutes=30))
        self.assertEqual(status(), "booked", "nothing happens before the patient is due")
        simulate.step(self.db, starts + timedelta(minutes=40))
        self.assertEqual(status(), "no-show" if missed else "completed")
        if not missed:
            self.assertEqual(self.db.execute("SELECT status FROM bills WHERE appointment_id=%s", (appointment,)).fetchone()[0], "payment due")
        actors = {a for (a,) in self.db.execute("SELECT actor FROM desk_activity WHERE detail=%s", (f"APT-{appointment}",))}
        self.assertEqual(actors, {"demo clock"})
        before = status()
        simulate.step(self.db, starts + timedelta(hours=2))
        self.assertEqual(status(), before, "a finished visit is left alone")
        self.assertEqual(simulate.step(self.db, starts + timedelta(hours=2)), 0, "the day is up to date")

    def test_about_one_visit_in_fourteen_is_missed_and_timings_stay_in_range(self):
        import simulate
        timings = [simulate.timing(n) for n in range(1, 1401)]
        self.assertTrue(60 <= sum(m for m, _, _ in timings) <= 140)
        self.assertTrue(all(5 <= e <= 25 and 10 <= s <= 25 for _, e, s in timings))


class FrontOfficeReadTests(HospitalCase):
    def test_a_move_from_the_waiting_list_sends_its_own_text(self):
        patient, _ = self.patient()
        first, later = self.open_slot(0)["id"], self.open_slot(5)["id"]
        appointment = self.book(later, patient).json()["id"]
        moved = self.client.post(f"/api/v1/appointments/{appointment}/reschedule", json={"slot_id": first, "reason": "waitlist"},
                                 headers={"Idempotency-Key": str(uuid4())})
        self.assertEqual(moved.json()["slot_id"], first)
        kind, body = self.db.execute("SELECT kind, body FROM messages WHERE patient_id=%s ORDER BY id DESC LIMIT 1", (patient,)).fetchone()
        self.assertEqual(kind, "waitlist")
        self.assertIn("A time opened on the day you asked for", body)
        refused = self.client.post(f"/api/v1/appointments/{appointment}/reschedule", json={"slot_id": later, "reason": "staff"},
                                   headers={"Idempotency-Key": str(uuid4())})
        self.assertEqual(refused.status_code, 422)

    def test_departments_overview_counts_each_doctors_day_and_week(self):
        slot = self.open_slot()
        patient, _ = self.patient()
        self.book(slot["id"], patient)
        day = slot["starts"][:10]
        overview = self.client.get("/api/v1/departments/overview", params={"day": day}).json()
        self.assertEqual(overview["day"], day)
        doctor_id = self.db.execute("SELECT doctor_id FROM slots WHERE id=%s", (slot["id"],)).fetchone()[0]
        doctor = next(d for d in overview["doctors"] if d["id"] == doctor_id)
        booked = self.db.execute("""SELECT count(*) FROM appointments a JOIN slots s ON s.id=a.slot_id
            WHERE s.doctor_id=%s AND s.starts::date=%s AND a.status IN ('booked','arrived','completed','no-show')""", (doctor["id"], day)).fetchone()[0]
        self.assertEqual(doctor["booked"], booked)
        self.assertGreaterEqual(doctor["by_voice"], 1)
        self.assertGreaterEqual(doctor["week_slots"], doctor["week_booked"])
        self.assertEqual(len(overview["doctors"]), 10)
        for key in ("department", "department_code", "location", "free_left", "next_free"):
            self.assertIn(key, doctor)

        # History: every department, every day in the window, and today's counts agree with the book.
        history = self.client.get("/api/v1/departments/history", params={"days": 7}).json()
        self.assertEqual(len(history["departments"]), self.db.execute("SELECT count(*) FROM departments").fetchone()[0])
        for group in history["departments"]:
            self.assertEqual(len(group["days"]), 7)
            for row in group["days"]:
                self.assertLessEqual(row["seen"] + row["missed"], row["booked"])
        self.assertEqual(self.client.get("/api/v1/departments/history", params={"days": 3}).status_code, 422)
        code = self.db.execute("""SELECT dp.code FROM slots s JOIN doctors d ON d.id=s.doctor_id JOIN departments dp
            ON dp.id=d.department_id WHERE s.id=%s""", (slot["id"],)).fetchone()[0]
        until = self.client.get("/api/v1/departments/history", params={"days": 7, "until": day}).json()
        today = next(g for g in until["departments"] if g["code"] == code)["days"][-1]
        self.assertEqual(today["day"], day)
        self.assertGreaterEqual(today["by_voice"], 1)

    def test_a_doctors_day_lists_patients_with_front_office_facts_only(self):
        slot = self.open_slot()
        patient, phone = self.patient()
        self.book(slot["id"], patient)
        doctor = self.db.execute("SELECT doctor_id FROM slots WHERE id=%s", (slot["id"],)).fetchone()[0]
        day = self.client.get(f"/api/v1/doctors/{doctor}/day", params={"day": slot["starts"][:10]}).json()
        self.assertEqual(day["doctor"]["id"], doctor)
        mine = next(p for p in day["patients"] if p["patient"]["id"] == patient)
        self.assertTrue(mine["new_to_hospital"])
        self.assertEqual(mine["missed_before"], 0)
        self.assertIsNone(mine["last_visit"])
        self.assertEqual(mine["source"], "voice reception")
        self.assertNotIn(phone, str(day))
        self.assertNotIn("1990-03-12", str(day))
        self.assertNotIn("date_of_birth", str(day))
        self.assertEqual(self.client.get("/api/v1/doctors/99999/day").status_code, 404)

    def test_the_bill_for_todays_visit_is_not_money_owed_from_an_earlier_one(self):
        first = self.open_slot()
        doctor = self.db.execute("SELECT doctor_id FROM slots WHERE id=%s", (first["id"],)).fetchone()[0]
        patient, _ = self.patient()
        visit = self.book(first["id"], patient).json()["id"]
        self.db.execute("INSERT INTO bills VALUES (%s,500,'payment due')", (visit,))
        def owed(slot):
            day = self.client.get(f"/api/v1/doctors/{slot[1]}/day", params={"day": slot[2]}).json()
            return next(p["owed"] for p in day["patients"] if p["patient"]["id"] == patient and p["starts"][:10] == slot[2])
        self.assertEqual(owed((first["id"], doctor, first["starts"][:10])), 0)
        later = self.db.execute("""SELECT id, doctor_id, starts::date::text FROM slots WHERE status='open' AND starts::date>%s::date
            ORDER BY starts LIMIT 1""", (first["starts"][:10],)).fetchone()
        self.assertIn(self.book(later[0], patient).status_code, (200, 201))
        self.assertEqual(owed(later), 500)

    def test_the_day_book_names_each_booked_patient_without_private_details(self):
        slot = self.open_slot()
        patient, phone = self.patient()
        self.book(slot["id"], patient)
        day = self.client.get("/api/v1/schedule", params={"day": slot["starts"][:10]}).json()
        booked = next(s for d in day["doctors"] for s in d["slots"] if s["id"] == slot["id"])
        self.assertEqual(booked["status"], "booked")
        who = booked["appointment"]["patient"]
        self.assertEqual((who["id"], who["name"]), (patient, "Test Patient"))
        self.assertNotIn(phone, str(day))
        self.assertNotIn("1990-03-12", str(day))
        self.assertEqual(booked["appointment"]["source"], "voice reception")

    def test_patients_are_found_by_name_mrn_or_phone_ending_with_the_number_masked(self):
        patient, phone = self.patient()
        mrn = self.db.execute("SELECT mrn FROM patients WHERE id=%s", (patient,)).fetchone()[0]
        for query in (mrn, phone[-4:], "test pat"):
            found = self.client.get("/api/v1/patients", params={"q": query}).json()
            self.assertIn(patient, [p["id"] for p in found], query)
        mine = next(p for p in self.client.get("/api/v1/patients", params={"q": mrn}).json() if p["id"] == patient)
        self.assertEqual(mine["phone"], "•••••• " + phone[-4:])
        record = self.client.get(f"/api/v1/patients/{patient}").json()
        self.assertEqual(record["messages"][0]["kind"], "registration")
        self.assertNotIn("date_of_birth", record)

    def test_names_for_a_list_come_in_one_answer_with_nothing_else(self):
        first, second = self.patient()[0], self.patient()[0]
        found = self.client.get("/api/v1/patients/names", params={"ids": f"{second},{first},999999999"}).json()
        self.assertEqual([p["id"] for p in found], sorted([first, second]))
        self.assertEqual(set(found[0]), {"id", "name", "mrn"})
        for wrong in ("", "1;2", "abc", ",".join(["1"] * 501)):
            self.assertEqual(self.client.get("/api/v1/patients/names", params={"ids": wrong}).status_code, 422, wrong[:9])

    def test_staff_screens_see_that_a_code_was_sent_but_never_the_code(self):
        patient, _ = self.patient()
        self.client.post("/api/v1/messages", json={"patient_id": patient, "kind": "verification", "body": "Your code is 482913."})
        shown = self.client.get("/api/v1/messages", params={"patient": patient}).json()[0]
        self.assertEqual(shown["body"], "Your code is ••••••.")

    def test_front_desk_actions_are_readable_by_the_connected_system(self):
        slot = self.open_slot()
        patient, _ = self.patient()
        made = self.book(slot["id"], patient).json()["id"]
        self.db.execute("INSERT INTO desk_activity(actor,action,detail) VALUES ('meena','arrive',%s)", (f"APT-{made}",))
        latest = self.client.get("/api/v1/activity").json()[0]
        self.assertEqual((latest["actor"], latest["action"], latest["detail"]), ("meena", "arrive", f"APT-{made}"))
        self.assertEqual(latest["patient"]["name"], "Test Patient")
        self.assertIn("booked_by_voice", self.client.get("/api/v1/today").json())


if __name__ == "__main__":
    unittest.main()


class MessageDeliveryTests(HospitalCase):
    """A message is queued when written; only the SMS gateway's receipt says delivered or failed, once."""

    def test_queued_until_the_gateway_reports_and_final_after(self):
        patient, _ = self.patient()
        made = self.client.post("/api/v1/messages", headers={"Idempotency-Key": uuid4().hex},
                                json={"patient_id": patient, "kind": "reminder", "body": "Reminder text"})
        self.assertEqual(made.status_code, 201, made.text)
        body = made.json()
        self.assertEqual((body["sent"], body["status"]), (True, "queued"))
        message = body["message_id"]
        self.assertEqual(self.client.get(f"/api/v1/messages/{message}").json()["status"], "queued")
        receipt = self.client.post(f"/api/v1/messages/{message}/delivery", json={"status": "delivered"})
        self.assertEqual(receipt.json(), {"id": message, "status": "delivered"})
        late = self.client.post(f"/api/v1/messages/{message}/delivery", json={"status": "failed"})
        self.assertEqual(late.json()["status"], "unchanged")
        self.assertEqual(self.client.get(f"/api/v1/messages/{message}").json()["status"], "delivered")
        self.assertEqual(self.client.get("/api/v1/messages/999999999").status_code, 404)


class TextSendingTests(HospitalCase):
    """Texts reach an SMS company only when one is set up; each is sent once, and never a day late (sms.py)."""

    def setUp(self):
        super().setUp()
        from app import connect
        self.connect = connect
        self.got, self.answers = [], []
        test = self

        class Company(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                test.got.append((self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                code, body = test.answers.pop(0) if test.answers else (200, b"{}")
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Company)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.enterContext(patch.dict(os.environ, SMS_GATEWAY_URL=f"http://127.0.0.1:{server.server_port}/send", SMS_GATEWAY_TOKEN="company-key"))
        with self.connect() as db:
            db.execute("UPDATE messages SET handed_over_at=now()")      # texts of the other tests

    def text(self, kind="reminder", body="Reminder text"):
        patient, _ = self.patient()
        with self.connect() as db:
            db.execute("UPDATE messages SET handed_over_at=now()")
        return self.client.post("/api/v1/messages", headers={"Idempotency-Key": uuid4().hex},
                                json={"patient_id": patient, "kind": kind, "body": body}).json()["message_id"]

    def status(self, message):
        return self.client.get(f"/api/v1/messages/{message}").json()["status"]

    def test_taken_once_then_delivered(self):
        message = self.text(body="कल सुबह 10 बजे")
        self.assertEqual(sms.send_due(self.connect), 1)
        self.assertEqual(sms.send_due(self.connect), 0)
        key, sent = self.got[0]
        self.assertEqual((key, sent["id"], sent["text"]), ("Bearer company-key", message, "कल सुबह 10 बजे"))
        self.assertRegex(sent["to"], r"^\+91\d{10}$")
        self.assertEqual(self.status(message), "queued")
        self.client.post(f"/api/v1/messages/{message}/delivery", json={"status": "delivered"})
        self.assertEqual(self.status(message), "delivered")

    def test_no_answer_is_tried_again_and_a_refusal_is_final(self):
        message = self.text()
        self.answers = [(503, b""), (200, b'{"status": "delivered"}')]
        self.assertEqual(sms.send_due(self.connect), 0)
        self.assertEqual(sms.send_due(self.connect), 0)          # not at once
        with self.connect() as db:
            db.execute("UPDATE messages SET next_try=now() WHERE id=%s", (message,))
        self.assertEqual(sms.send_due(self.connect), 1)
        self.assertEqual(self.status(message), "delivered")
        refused = self.text()
        self.answers = [(422, b"")]
        sms.send_due(self.connect)
        self.assertEqual(self.status(refused), "failed")

    def test_old_texts_are_not_sent_late(self):
        message = self.text()
        with self.connect() as db:
            db.execute("UPDATE messages SET created_at=now()-interval '2 days' WHERE id=%s", (message,))
        self.assertEqual(sms.send_due(self.connect), 0)
        self.assertEqual(self.got, [])

    def test_an_open_line_is_refused(self):
        with patch.dict(os.environ, SMS_GATEWAY_URL="http://sms.example.com/send"), self.assertRaises(SystemExit):
            sms.check()
