"""A second hospital, shaped nothing like the demo one, plugged in through a mapping file (source.py). Its database is a
SQLite file with its own table names, its own words and a unique rule on live visits; our copy is a schema in Postgres."""
import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

KEY = "test-integration-key"
MAPPING = '''
name = "Lakeside Clinic"
[read]
departments = "SELECT code AS id, code, label AS name, wing AS location FROM unit"
doctors = "SELECT emp AS id, title || ' ' || surname AS name, unit AS department_id, cabin AS room, sex AS gender FROM medic WHERE left_on IS NULL"
slots = "SELECT n AS id, emp AS doctor_id, day || ' ' || hour || ':00' AS starts, state AS status FROM diary"
patients = "SELECT uhid AS id, uhid AS mrn, person AS name, replace(replace(mobile,' ',''),'-','') AS phone, dob AS date_of_birth, sex FROM person"
appointments = "SELECT visit AS id, emp AS doctor_id, day || ' ' || hour || ':00' AS starts, uhid AS patient_id, state AS status, kind AS visit_type FROM visit"
bills = "SELECT visit AS appointment_id, rupees AS amount, paid AS status FROM bill"
labs = "SELECT n AS id, visit AS appointment_id, test, ready AS status FROM lab"
[values.slot_status]
open = ["FREE"]
booked = ["TAKEN"]
blocked = ["LEAVE"]
[values.appointment_status]
booked = ["S"]
arrived = ["A"]
completed = ["D"]
cancelled = ["X"]
no-show = ["N"]
[values.visit_type]
new = ["NW"]
follow-up = ["FU"]
[values.gender]
female = ["F"]
male = ["M"]
[values.bill_status]
settled = ["Y"]
"payment due" = ["N"]
[values.lab_status]
"ready for collection" = ["Y"]
processing = ["N"]
[write]
register = "INSERT INTO person(uhid,person,mobile,dob,sex) SELECT 'LC-' || (count(*)+1), :name, :phone, date(:date_of_birth), :sex FROM person"
book = ["UPDATE diary SET state='TAKEN' WHERE n=:slot AND state='FREE'",
        "INSERT INTO visit(emp,day,hour,uhid,state,kind) VALUES (:doctor, date(:day), substr(:time,1,5), :patient, 'S', :visit_type)"]
move = ["UPDATE diary SET state='TAKEN' WHERE n=:slot AND state='FREE'",
        "UPDATE visit SET emp=:doctor, day=date(:day), hour=substr(:time,1,5) WHERE visit=:appointment AND state='S'",
        "UPDATE diary SET state='FREE' WHERE n=:old_slot"]
cancel = ["UPDATE visit SET state='X' WHERE visit=:appointment AND state='S'", "UPDATE diary SET state='FREE' WHERE n=:slot"]
'''


def lakeside(path):
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE unit(code TEXT PRIMARY KEY, label TEXT, wing TEXT);
        CREATE TABLE medic(emp TEXT PRIMARY KEY, title TEXT, surname TEXT, unit TEXT, cabin TEXT, sex TEXT, left_on TEXT);
        CREATE TABLE diary(n INTEGER PRIMARY KEY, emp TEXT, day TEXT, hour TEXT, state TEXT);
        CREATE TABLE person(uhid TEXT PRIMARY KEY, person TEXT, mobile TEXT, dob TEXT, sex TEXT);
        CREATE TABLE visit(visit INTEGER PRIMARY KEY, emp TEXT, day TEXT, hour TEXT, uhid TEXT, state TEXT, kind TEXT);
        CREATE UNIQUE INDEX one_live ON visit(emp, day, hour) WHERE state<>'X';
        CREATE TABLE bill(visit INTEGER, rupees REAL, paid TEXT);
        CREATE TABLE lab(n INTEGER PRIMARY KEY, visit INTEGER, test TEXT, ready TEXT);
        INSERT INTO unit VALUES ('CAR','Cardiology','East wing'),('GYN','Obstetrics & Gynaecology','West wing');
        INSERT INTO medic VALUES ('E7','Dr.','Leela Menon','CAR','101','F',NULL),('E9','Dr.','Omar Sheikh','GYN','204','M',NULL),
            ('E2','Dr.','Gone Away','CAR','1','M','2020-01-01');
        INSERT INTO person VALUES ('LC-1','Rohan  Das','98765 43210','1990-03-12','M'),('LC-2','Mira Das','+91-9876543210','1992-05-01','F'),
            ('LC-3','No Phone','', NULL,'F');""")
    today = date.today()
    for offset in range(-3, 6):
        for emp in ("E7", "E9"):
            for hour in ("09:30", "09:45", "10:00", "10:15"):
                db.execute("INSERT INTO diary(emp,day,hour,state) VALUES (?,?,?,'FREE')",
                           (emp, (today + timedelta(days=offset)).isoformat(), hour))
    tomorrow, before = (today + timedelta(days=1)).isoformat(), (today - timedelta(days=2)).isoformat()
    db.execute("INSERT INTO visit VALUES (501,'E7',?,'09:30','LC-1','S','FU')", (tomorrow,))
    db.execute("UPDATE diary SET state='TAKEN' WHERE emp='E7' AND day=? AND hour='09:30'", (tomorrow,))
    db.execute("INSERT INTO visit VALUES (502,'E9',?,'10:00','LC-1','D','NW')", (before,))
    db.execute("INSERT INTO bill VALUES (502,750.0,'N')")
    db.execute("INSERT INTO lab VALUES (1,502,'Echo','Y')")
    db.commit()
    db.close()


class SourceCase(unittest.TestCase):
    def setUp(self):
        import source
        folder = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.file, mapping = str(Path(folder) / "his.db"), Path(folder) / "map.toml"
        lakeside(self.file)
        mapping.write_text(MAPPING, encoding="utf-8")
        schema = "hospital_test_" + uuid4().hex[:12]
        with psycopg.connect(dbname=os.environ.get("HOSPITAL_DB", "hospital"), autocommit=True) as db:
            db.execute("CREATE SCHEMA " + schema)
        self.addCleanup(self.drop, schema)
        self.enterContext(patch.dict(os.environ, PGOPTIONS="-c search_path=" + schema, INTEGRATION_KEY=KEY,
                                     HOSPITAL_SOURCE=str(mapping), HOSPITAL_SOURCE_URL="sqlite:///" + self.file))
        import app
        self.app, self.his = app, source
        self.client = self.enterContext(TestClient(app.app))
        self.client.headers["Authorization"] = "Bearer " + KEY
        self.addCleanup(lambda: [s.engine.dispose() for s in source._active.values()] and source._active.clear())
        self.source = source.active()
        self.refresh()
        self.db = self.enterContext(app.connect(autocommit=True))
        self.theirs = sqlite3.connect(self.file, isolation_level=None)
        self.addCleanup(self.theirs.close)

    @staticmethod
    def drop(schema):
        with psycopg.connect(dbname=os.environ.get("HOSPITAL_DB", "hospital"), autocommit=True) as db:
            db.execute("DROP SCHEMA " + schema + " CASCADE")

    def refresh(self):
        return self.his.refresh(self.app.connect, self.source)

    def get(self, path, **params):
        found = self.client.get("/api/v1" + path, params=params)
        self.assertEqual(found.status_code, 200, found.text)
        return found.json()

    def post(self, path, body, key=None):
        return self.client.post("/api/v1" + path, json=body, headers={"Idempotency-Key": key or str(uuid4())})

    def patient(self, name="Rohan"):
        return next(p["id"] for p in self.get("/patients/lookup", phone="+91 98765 43210")["patients"] if p["first_name"] == name)

    def free(self, n=0):
        """A free time on another hour than Rohan's own visit."""
        return [s for s in self.get("/slots")["slots"] if "T09:30" not in s["starts"]][n]


class ReadTests(SourceCase):
    def test_the_catalogue_is_theirs_in_our_words(self):
        self.assertEqual([(d["code"], d["name"]) for d in self.get("/departments")],
                         [("car", "Cardiology"), ("gyn", "Obstetrics & Gynaecology")])
        doctors = self.get("/doctors")
        self.assertEqual([(d["name"], d["gender"], d["room"]) for d in doctors],
                         [("Dr Leela Menon", "female", "101"), ("Dr Omar Sheikh", "male", "204")])  # not the one who left

    def test_a_taken_time_is_never_offered(self):
        visit = self.theirs.execute("SELECT day || 'T' || hour || ':00' FROM visit WHERE visit=501").fetchone()[0]
        leela = self.get("/doctors")[0]["id"]
        self.assertNotIn((leela, visit), [(s["doctor_id"], s["starts"]) for s in self.get("/slots")["slots"]])

    def test_a_caller_is_found_by_number_however_it_was_typed_in_and_checked_by_birth_date(self):
        self.assertEqual([p["first_name"] for p in self.get("/patients/lookup", phone="9876543210")["patients"]], ["Rohan", "Mira"])
        self.assertEqual(self.get("/patients/lookup", phone="9000000000")["patients"], [])
        rohan = self.patient()
        self.assertFalse(self.post(f"/patients/{rohan}/verify", {"date_of_birth": "1990-03-13"}).json()["verified"])
        self.assertTrue(self.post(f"/patients/{rohan}/verify", {"date_of_birth": "1990-03-12"}).json()["verified"])

    def test_someone_without_a_birth_date_on_record_is_never_verified(self):
        self.assertEqual([p["name"] for p in self.get("/patients", q="no phone")], ["No Phone"])
        them = self.get("/patients", q="no phone")[0]["id"]
        self.assertFalse(self.post(f"/patients/{them}/verify", {"date_of_birth": "1990-03-12"}).json()["verified"])

    def test_only_the_patients_who_are_needed_are_copied(self):
        self.assertEqual({r[0] for r in self.db.execute("SELECT source_id FROM patients")}, {"LC-1"})

    def test_bill_and_report_of_a_past_visit(self):
        visit = self.get(f"/patients/{self.patient()}/visits")[0]
        self.assertEqual((visit["bill"], visit["lab"]), ({"amount": 750, "status": "payment due"},
                                                         [{"test": "Echo", "status": "ready for collection"}]))

    def test_what_the_hospital_changes_reaches_the_change_feed(self):
        before = self.get("/changes")["cursor"]
        self.theirs.execute("UPDATE visit SET state='X' WHERE visit=501")
        self.theirs.execute("UPDATE diary SET state='FREE' WHERE state='TAKEN'")
        self.theirs.execute("UPDATE diary SET state='LEAVE' WHERE emp='E9' AND day=(SELECT max(day) FROM diary)")
        self.refresh()
        changed = [c["slot_status"] for c in self.get("/changes", after=before)["changes"]]
        self.assertEqual(sorted(changed), ["blocked"] * 4 + ["open"])
        self.assertEqual(self.refresh()["changed"], 0)  # and says nothing when nothing changed

    def test_staff_pages_work_on_the_copy(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        doctors = self.get("/schedule", day=tomorrow)["doctors"]
        self.assertEqual([d["name"] for d in doctors], ["Dr Leela Menon", "Dr Omar Sheikh"])
        self.assertEqual(doctors[0]["slots"][0]["appointment"]["patient"]["name"], "Rohan Das")
        self.assertEqual(doctors[0]["slots"][0]["appointment"]["visit_type"], "follow-up")
        self.get("/departments/overview", day=tomorrow)
        self.get("/departments/history")
        self.assertEqual(self.get(f"/doctors/{doctors[0]['id']}/day", day=tomorrow)["patients"][0]["owed"], 750)


class WriteTests(SourceCase):
    def test_booking_reaches_the_hospital_first(self):
        slot = self.free()
        made = self.post("/appointments", {"slot_id": slot["id"], "patient_id": self.patient(), "visit_type": "follow-up"})
        self.assertEqual(made.status_code, 201, made.text)
        row = self.theirs.execute("SELECT uhid, day || 'T' || hour || ':00', state, kind FROM visit ORDER BY visit DESC").fetchone()
        self.assertEqual(row, ("LC-1", slot["starts"], "S", "FU"))
        self.assertNotIn(slot["id"], [s["id"] for s in self.get("/slots")["slots"]])
        self.refresh()  # and the copy agrees with what it reads back
        self.assertEqual(len(self.get(f"/patients/{self.patient()}/appointments")), 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM appointments WHERE source='voice reception'").fetchone()[0], 1)

    def test_a_time_the_hospital_gave_away_a_moment_ago_is_refused(self):
        slot = self.free()
        self.theirs.execute("UPDATE diary SET state='TAKEN' WHERE n=(SELECT min(n) FROM diary WHERE state='FREE' AND day || 'T' || hour || ':00'=?)",
                            (slot["starts"],))
        refused = self.post("/appointments", {"slot_id": slot["id"], "patient_id": self.patient()})
        self.assertEqual((refused.status_code, refused.json()["error"]), (409, "slot_taken"))
        self.assertEqual(self.theirs.execute("SELECT count(*) FROM visit").fetchone()[0], 2)

    def test_two_callers_cannot_both_have_the_last_time(self):
        slot, people = self.free()["id"], [self.patient(), self.patient("Mira")]
        with ThreadPoolExecutor(2) as both:
            said = list(both.map(lambda p: self.post("/appointments", {"slot_id": slot, "patient_id": p}).status_code, people))
        self.assertEqual(sorted(said), [201, 409])

    def test_moving_and_cancelling(self):
        rohan = self.patient()
        visit, new = self.get(f"/patients/{rohan}/appointments")[0], self.free(3)
        moved = self.post(f"/appointments/{visit['id']}/reschedule", {"slot_id": new["id"], "expected_slot": visit["slot_id"]})
        self.assertEqual((moved.status_code, moved.json()["starts"]), (200, new["starts"]), moved.text)
        self.assertEqual(self.theirs.execute("SELECT day || 'T' || hour || ':00' FROM visit WHERE visit=501").fetchone()[0], new["starts"])
        self.assertIn(visit["slot_id"], [s["id"] for s in self.get("/slots")["slots"]])
        gone = self.post(f"/appointments/{visit['id']}/cancel", {"expected_slot": new["id"]})
        self.assertEqual((gone.status_code, gone.json()["status"]), (200, "cancelled"), gone.text)
        self.assertEqual(self.theirs.execute("SELECT state FROM visit WHERE visit=501").fetchone()[0], "X")
        self.assertEqual(self.get(f"/patients/{rohan}/appointments"), [])

    def test_a_visit_the_desk_already_cancelled_is_not_shown_as_live(self):
        rohan = self.patient()
        self.theirs.execute("UPDATE visit SET state='X' WHERE visit=501")
        self.assertEqual(self.get(f"/patients/{rohan}/appointments"), [])  # read again for this caller, before any refresh

    def test_registering_once(self):
        new = {"full_name": "Asha Verma", "date_of_birth": "1988-07-04", "phone": "9123456780", "sex": "F"}
        first, again = self.post("/patients", new), self.post("/patients", new)
        self.assertEqual((first.status_code, again.status_code), (201, 200), first.text)
        self.assertEqual(first.json()["id"], again.json()["id"])
        self.assertEqual(self.theirs.execute("SELECT uhid, dob FROM person WHERE mobile='9123456780'").fetchall(), [("LC-4", "1988-07-04")])
        self.assertEqual(first.json()["mrn"], "LC-4")

    def test_a_booking_whose_answer_was_lost_is_found_not_made_twice(self):
        slot, rohan, once = self.free()["id"], self.patient(), str(uuid4())
        real = self.source.visit
        with patch.object(self.source, "visit", side_effect=[None, self.his.Down("cut off")]):
            lost = self.post("/appointments", {"slot_id": slot, "patient_id": rohan}, once)
        self.assertEqual((lost.status_code, lost.json()), (503, {"error": "hospital_unavailable"}))
        self.assertEqual(self.theirs.execute("SELECT count(*) FROM visit").fetchone()[0], 3)  # it did happen there
        self.source.visit = real
        found = self.get("/appointments", idempotency_key=once)
        self.assertEqual(len(found), 1)
        self.assertEqual(self.post("/appointments", {"slot_id": slot, "patient_id": rohan}, str(uuid4())).status_code, 409)
        self.assertEqual(self.theirs.execute("SELECT count(*) FROM visit").fetchone()[0], 3)

    def test_the_same_request_again_after_a_lost_answer_books_once(self):
        slot, rohan, once = self.free()["id"], self.patient(), str(uuid4())
        with patch.object(self.source, "visit", side_effect=[None, self.his.Down("cut off")]):
            self.assertEqual(self.post("/appointments", {"slot_id": slot, "patient_id": rohan}, once).status_code, 503)
        self.assertEqual(self.post("/appointments", {"slot_id": slot, "patient_id": rohan}, once).status_code, 201)
        self.assertEqual(self.theirs.execute("SELECT count(*) FROM visit").fetchone()[0], 3)

    def test_an_old_reading_never_undoes_a_new_booking(self):
        """The hospital was read just before the booking; applying that reading afterwards must leave the booking alone."""
        rohan, slot, read, go = self.patient(), self.free()["id"], threading.Event(), threading.Event()
        among = self.source.among

        def slow(kind, *rest):
            if kind == "patients":
                read.set()
                go.wait(10)
            return among(kind, *rest)
        with patch.object(self.source, "among", side_effect=slow):
            old = threading.Thread(target=self.refresh)
            old.start()
            self.assertTrue(read.wait(10))
            self.assertEqual(self.post("/appointments", {"slot_id": slot, "patient_id": rohan}).status_code, 201)
            go.set()
            old.join(10)
        self.assertEqual(self.db.execute("SELECT status FROM slots WHERE id=%s", (slot,)).fetchone()[0], "booked")
        self.assertEqual(self.db.execute("SELECT status FROM appointments WHERE slot_id=%s", (slot,)).fetchone()[0], "booked")


class TroubleTests(SourceCase):
    def test_a_hospital_that_does_not_answer_is_not_a_no(self):
        slot, rohan = self.free()["id"], self.patient()
        with patch.object(self.source, "run", side_effect=self.his.Down("gone")):
            said = self.post("/appointments", {"slot_id": slot, "patient_id": rohan})
        self.assertEqual((said.status_code, said.json()), (503, {"error": "hospital_unavailable"}))

    def test_an_old_copy_stops_being_followed(self):
        self.db.execute("UPDATE source_state SET refreshed_at=now()-interval '1 hour', problem='no answer'")
        self.assertEqual(self.client.get("/api/v1/changes").status_code, 503)
        self.assertEqual(self.client.get("/api/v1/slots").status_code, 503)     # nor may a full read of an old copy

    def test_an_empty_answer_does_not_cancel_everyone(self):
        with patch.dict(self.source.queries, appointments=self.source.queries["appointments"] + " WHERE 1=0"):
            with self.assertRaises(self.his.MappingError):
                self.refresh()
        self.assertEqual(self.db.execute("SELECT status FROM appointments WHERE source_id='501'").fetchone()[0], "booked")

    def test_read_only_hospitals_send_the_booking_to_staff(self):
        with patch.dict(self.source.writes, clear=True):
            said = self.post("/appointments", {"slot_id": self.free()["id"], "patient_id": self.patient()})
        self.assertEqual((said.status_code, said.json()["error"]), (403, "integration_disabled"))

    def test_the_demo_screens_cannot_change_a_connected_hospital(self):
        import views
        self.client.cookies.set("desk", views.signed("someone"))
        self.assertEqual(self.client.post("/queue/1/arrive", follow_redirects=False).status_code, 409)
        self.assertIn("Lakeside Clinic", self.client.get("/book").text)


class MappingTests(unittest.TestCase):
    def said(self, change):
        import tomllib
        import source
        mapping = tomllib.loads(MAPPING)
        change(mapping)
        with self.assertRaises(source.MappingError) as told:
            source.Source(mapping, "sqlite://")
        return str(told.exception)

    def test_mistakes_are_explained(self):
        self.assertIn("needs a SELECT for patients", self.said(lambda m: m["read"].pop("patients")))
        self.assertIn("either 'slots'", self.said(lambda m: m["read"].pop("slots")))
        self.assertIn("uses :who", self.said(lambda m: m["write"].update(book="INSERT INTO x VALUES (:who)")))
        self.assertIn("Use only: open, booked, blocked", self.said(lambda m: m["values"]["slot_status"].update(maybe=["?"])))

    def test_times_however_a_database_gives_them(self):
        import source
        self.assertEqual(str(source.clock(timedelta(hours=9, minutes=30))), "09:30:00")
        self.assertEqual(str(source.clock("9:30")), "09:30:00")
        self.assertEqual(source.moment("2026-12-23 09:30:00"), datetime(2026, 12, 23, 9, 30))
        self.assertEqual(source.born("1990-03-12 00:00:00"), date(1990, 3, 12))
        self.assertEqual(source.digits("+91-98765 43210"), "9876543210")


if __name__ == "__main__":
    unittest.main()
