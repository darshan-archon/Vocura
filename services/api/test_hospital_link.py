import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
from fastapi.testclient import TestClient
from synthetic_media import SpokenClient

import hospital_link
import model_gate
from hospital_fake import Hospital
import orchestrator
from main import app

SERVICE = {"X-Service-Token": os.environ.get("SERVICE_TOKEN", "")}


class ConnectedCase(unittest.TestCase):
    """Vocura connected to a hospital system (an in-memory stand-in with the same API)."""

    @classmethod
    def setUpClass(cls):
        cls.schema = "connected_" + uuid4().hex
        with psycopg.connect() as db:
            db.execute("CREATE SCHEMA " + cls.schema)
        cls.addClassCleanup(cls.drop_schema)
        cls.hospital = Hospital()
        hospital_link.CARDS.clear()  # every stand-in hospital numbers its patients from 1
        cls.enterClassContext(patch.dict(os.environ, PGOPTIONS="-c search_path=" + cls.schema,
                                         HOSPITAL_API_URL="http://hospital.test", HOSPITAL_API_KEY="test-hospital-key"))
        cls.enterClassContext(patch.object(hospital_link, "transport", cls.hospital.transport))
        cls.client = cls.enterClassContext(SpokenClient(app))

    @classmethod
    def drop_schema(cls):
        with psycopg.connect() as db:
            db.execute("DROP SCHEMA " + cls.schema + " CASCADE")

    def setUp(self):
        self.hospital.enabled = True
        self.hospital.timeout_after_write = False
        self.db = self.enterContext(psycopg.connect(autocommit=True))
        self.db.execute("TRUNCATE model_memory")  # each test decides what the model says
        self.everyone_hung_up()
        self.intent = self.enterContext(patch("main.booking_intent", return_value="book"))
        hospital_link.step(full=True)

    def everyone_hung_up(self):
        """Earlier tests' callers hold no line, place in the queue or share of the per-minute limits."""
        self.db.execute("UPDATE call_queue SET state='left', left_at=now() WHERE state='waiting'")
        self.db.execute("""UPDATE calls SET closed_at=coalesce(closed_at, now()), opened_at=opened_at-interval '1 hour'
            WHERE closed_at IS NULL OR opened_at>now()-interval '1 minute'""")
        self.db.execute("TRUNCATE rate_counters")

    def new_call(self, language="en-IN", patient=True):
        made = self.client.post("/api/calls", json={"language": language})
        self.assertEqual(made.status_code, 200, made.text)
        self.call = made.json()["call"]
        if patient:
            self.patient = self.hospital.register("Asha Verma", "1985-04-02", "98" + uuid4().int.__str__()[:8])
            self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (self.patient, self.call))
        return self.call

    def turn(self, text, key=None):
        response = self.client.post("/internal/turn", headers=SERVICE,
                                    json={"call_id": self.call, "turn_id": str(key or uuid4()), "text": text})
        response.raise_for_status()
        return response.json()["reply"]

    def offered(self):
        return self.db.execute("""SELECT c.clinic, c.offered, s.his_id FROM calls c
            JOIN slots s ON s.clinic=c.clinic AND s.starts=c.offered WHERE c.id=%s""", (self.call,)).fetchone()


class BreakerTests(unittest.TestCase):
    """A hospital that has stopped answering must not cost every caller the full timeout."""

    def setUp(self):
        self.enterContext(patch.dict(os.environ, HOSPITAL_API_URL="http://hospital.test", HOSPITAL_API_KEY="test-hospital-key"))
        self.enterContext(patch.object(hospital_link, "transport", None))
        self.enterContext(patch.object(hospital_link, "BREAKER", model_gate.Breaker(60)))
        self.asked, self.answer = 0, httpx.ReadTimeout("no answer")
        self.enterContext(patch.object(hospital_link, "hospital_client", return_value=self))

    def request(self, *_, **__):
        self.asked += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def ask(self):
        try:
            return hospital_link.request("GET", "/departments")
        except hospital_link.Unreachable:
            return None

    def test_it_stops_asking_and_one_question_finds_it_back(self):
        for _ in range(8):
            self.assertIsNone(self.ask())
        self.assertEqual(self.asked, 3)
        hospital_link.BREAKER.seconds, self.answer = 0, httpx.Response(200, json=[])
        self.assertEqual(self.ask(), [])
        self.assertEqual(self.ask(), [])
        self.assertEqual(self.asked, 5)

    def test_an_error_it_answers_with_does_not_shut_out_the_others(self):
        self.answer = httpx.Response(500, json={})
        for _ in range(5):
            self.assertIsNone(self.ask())
        self.assertEqual(self.asked, 5)


class CodeTests(ConnectedCase):
    def test_a_code_that_cannot_be_sent_brings_a_person_instead_of_an_error(self):
        import hospital_desk
        import main
        for failure in (hospital_link.Refused("too_many_codes"), hospital_link.Unreachable("ReadTimeout")):
            self.new_call()
            self.db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose) VALUES (%s,'done','book')", (self.call,))
            with patch("permission.to_book", return_value="code"), patch.object(hospital_desk, "send_code", side_effect=failure):
                reply = hospital_desk.permitted(self.db, self.call, "en-IN", main.request_handoff)
            self.assertIn("could not send a code", reply)
            self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                             "Patient verification needs staff assistance")


class CatalogueTests(ConnectedCase):
    def test_the_hospital_doctors_are_the_clinics(self):
        active = [row[0] for row in self.db.execute("SELECT id FROM clinics WHERE active ORDER BY his_doctor")]
        self.assertEqual(active, ["h-rao", "h-iyer", "h-shah", "h-mehta"])
        self.assertEqual([c["id"] for c in self.client.get("/api/clinics").json()], active)
        self.assertTrue(self.client.get("/api/hospital").json()["connected"])
        copied = self.db.execute("SELECT count(*) FROM slots WHERE his_id IS NOT NULL").fetchone()[0]
        self.assertEqual(copied, len(self.hospital.slots))

    def test_a_slot_changed_twice_between_reads_keeps_its_last_state(self):
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open")
        self.hospital.set_slot(slot["id"], "booked")
        self.hospital.set_slot(slot["id"], "open")  # booked and cancelled before Vocura's next read
        hospital_link.step()
        self.assertEqual(self.db.execute("SELECT his_status FROM slots WHERE his_id=%s", (slot["id"],)).fetchone()[0], "open")

    def test_a_new_call_starts_with_a_hospital_doctor(self):
        self.new_call(patient=False)
        self.assertEqual(self.db.execute("SELECT clinic FROM calls WHERE id=%s", (self.call,)).fetchone()[0], "h-rao")

    def test_a_slot_booked_at_the_front_desk_stops_being_offered(self):
        self.new_call()
        self.turn("eye clinic earliest")
        clinic, starts, slot = self.offered()
        self.turn("no")
        self.hospital.desk_book(slot)
        hospital_link.step()
        self.turn("eye clinic earliest")
        self.assertNotEqual(self.offered()[1:], (starts, slot))
        self.assertEqual(self.db.execute("SELECT his_status FROM slots WHERE his_id=%s", (slot,)).fetchone()[0], "booked")

    def test_one_department_offers_whichever_doctor_is_free_first(self):
        first = min((s for s in self.hospital.slots.values() if s["status"] == "open"), key=lambda s: (s["starts"], s["doctor_id"]))
        for s in self.hospital.slots.values():  # Dr Shah's whole first day goes, so Dr Mehta is free first
            if s["doctor_id"] == 3 and s["starts"].date() == first["starts"].date() and s["status"] == "open":
                self.hospital.desk_book(s["id"])
        hospital_link.step()
        self.new_call()
        self.assertIn("Which doctor", self.turn("I want to see an eye specialist"))
        reply = self.turn("earliest")
        self.assertIn("Ophthalmology with Dr Arjun Mehta has an appointment on", reply)
        reply = self.turn("Dr Shah please")
        self.assertIn("Ophthalmology with Dr Neha Shah", reply)

    def test_the_doctor_free_on_the_asked_day_wins_over_an_earlier_day(self):
        days = sorted({s["starts"].date() for s in self.hospital.slots.values()})
        for s in self.hospital.slots.values():  # Dr Shah is away on the first day, Dr Mehta on the second
            if (s["doctor_id"], s["starts"].date()) in ((3, days[0]), (4, days[1])) and s["status"] == "open":
                self.hospital.desk_book(s["id"])
        hospital_link.step()
        self.new_call()
        asked = days[1].strftime("%A").lower()
        self.assertIn("Which doctor", self.turn(f"eye clinic on {asked} morning"))
        reply = self.turn("any doctor")
        self.assertIn("Ophthalmology with Dr Neha Shah has an appointment on " + days[1].strftime("%A %B %d"), reply)

    def test_an_unknown_doctor_hears_the_departments(self):
        self.new_call()
        reply = self.turn("book an appointment with dr smith")
        if orchestrator.enabled():        # says so, instead of asking for a department as if no name had been given
            self.assertEqual(reply, "I can't find a Dr Smith here. What is the problem, or which department do you need?")
        else:
            self.assertEqual(reply, "Which department would you like: General Medicine or Ophthalmology?")


class BookingTests(ConnectedCase):
    def test_a_booking_is_made_in_the_hospital_under_the_turn_id(self):
        self.new_call()
        self.assertIn("Say yes confirm to book", self.turn("eye clinic tomorrow morning earliest"))
        clinic, starts, slot = self.offered()
        key = uuid4()
        reply = self.turn("yes book it", key)
        self.assertIn("Your Ophthalmology appointment is confirmed.", reply)
        from returning import spoken
        doctor = self.db.execute("SELECT clinician FROM clinics WHERE id=%s", (clinic,)).fetchone()[0]
        self.assertIn(f"You will see {doctor} on {spoken(starts)}.", reply)
        self.assertIn("First floor, Block B", reply)
        self.assertIn("Bring your current glasses.", reply)
        self.assertNotIn("waitlist", reply)
        made = [a for a in self.hospital.appointments.values() if a["key"] == str(key)]
        self.assertEqual([(a["slot_id"], a["patient_id"], a["source"]) for a in made], [(slot, self.patient, "voice reception")])
        local = self.db.execute("SELECT clinic, starts, his_appointment FROM bookings WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(local, (clinic, starts, made[0]["id"]))

    def test_a_slot_taken_since_the_offer_is_not_booked(self):
        self.new_call()
        self.turn("general medicine earliest")
        clinic, starts, slot = self.offered()
        self.hospital.desk_book(slot)  # hospital staff book it before the caller says yes
        reply = self.turn("yes confirm")
        self.assertIn("another patient has taken that slot", reply)
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertFalse([a for a in self.hospital.appointments.values() if a["patient_id"] == self.patient])
        self.assertEqual(self.db.execute("SELECT his_status FROM slots WHERE his_id=%s", (slot,)).fetchone()[0], "booked")

    def test_a_retry_after_a_sync_keeps_the_booking_whose_answer_was_lost(self):
        self.new_call()
        self.turn("eye clinic earliest")
        self.hospital.timeout_after_write = True
        key = uuid4()
        lost = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": self.call, "turn_id": str(key), "text": "yes confirm"})
        self.assertEqual(lost.status_code, 503)
        self.hospital.timeout_after_write = False
        hospital_link.step()  # the caller's own slot now looks taken
        reply = self.turn("yes confirm", key)
        self.assertIn("Ophthalmology appointment is confirmed", reply)
        self.assertEqual(self.turn("yes confirm", key), reply)
        made = [a["id"] for a in self.hospital.appointments.values() if a["key"] == str(key)]
        self.assertEqual(self.db.execute("SELECT his_appointment FROM bookings WHERE call_id=%s", (self.call,)).fetchall(), [(made[0],)])
        self.assertEqual(len(made), 1)
        self.assertEqual(self.db.execute("SELECT status FROM booking_attempts WHERE turn_id=%s", (key,)).fetchall(), [("succeeded",)])

    def test_a_lost_answer_is_settled_from_the_hospital(self):
        self.new_call()
        self.turn("eye clinic earliest")
        self.hospital.timeout_after_write = True
        key = uuid4()
        lost = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": self.call, "turn_id": str(key), "text": "yes confirm"})
        self.assertEqual(lost.status_code, 503)
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.hospital.timeout_after_write = False
        outcome = self.client.get(f"/internal/calls/{self.call}/outcome", params={"turn_id": str(key)}, headers=SERVICE).json()
        self.assertEqual(outcome["status"], "succeeded")
        self.assertIn("Ophthalmology appointment is confirmed", outcome["reply"])
        appointment = next(a for a in self.hospital.appointments.values() if a["key"] == str(key))
        self.assertEqual(self.db.execute("SELECT his_appointment FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0],
                         appointment["id"])
        again = self.client.get(f"/internal/calls/{self.call}/outcome", params={"turn_id": str(key)}, headers=SERVICE).json()
        self.assertEqual(again["status"], "succeeded")
        self.assertEqual(len([a for a in self.hospital.appointments.values() if a["patient_id"] == self.patient]), 1)

    def test_hindi_callers_hear_the_hospital_names_in_hindi(self):
        self.new_call("hi-IN")
        offer = self.turn("मुझे कल आँखों के डॉक्टर को दिखाना है")
        self.assertIn("नेत्र रोग विभाग", offer)
        self.assertRegex(offer, "डॉ (नेहा शाह|अर्जुन मेहता)")
        self.assertIn("डॉ अर्जुन मेहता", self.turn("डॉ अर्जुन मेहता"))
        confirmed = self.turn("हाँ बुक कर दीजिए")
        self.assertIn("नेत्र रोग विभाग में आपके अपॉइंटमेंट की पुष्टि हो गई है।", confirmed)
        self.assertIn("अपना मौजूदा चश्मा साथ लाएँ।", confirmed)
        self.assertNotRegex(confirmed, "[A-Za-z]")


class SwitchTests(ConnectedCase):
    def test_switched_off_calls_go_to_staff(self):
        self.hospital.enabled = False
        hospital_link.step()
        self.new_call()
        reply = self.turn("I want to book an appointment")
        self.assertIn("asked a staff member to take your call", reply)
        self.assertNotIn("front desk", reply)
        reason = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertEqual(reason, "Voice booking switched off")
        self.hospital.enabled = True
        hospital_link.step()
        self.assertFalse(hospital_link.switched_off(self.db))

    def test_switched_off_between_offer_and_yes(self):
        self.new_call()
        self.turn("general medicine earliest")
        self.hospital.enabled = False
        reply = self.turn("yes confirm")
        self.assertIn("asked a staff member to take your call", reply)
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())


if __name__ == "__main__":
    unittest.main()
