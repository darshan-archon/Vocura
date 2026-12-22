import re
from unittest.mock import patch

from test_api import HospitalCase


class DeskCase(HospitalCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict("os.environ", DESK_LOGIN="front.desk", DESK_PASSWORD="desk-secret"))
        self.enterContext(patch("views.NO_PASSWORD", False))
        self.client.cookies.clear()

    def sign_in(self):
        signed = self.client.post("/sign-in", data={"username": "front.desk", "password": "desk-secret"}, follow_redirects=False)
        self.assertEqual(signed.headers["location"], "/")

    def slot_day(self, slot):
        return slot["starts"][:10]


class SignInTests(DeskCase):
    def test_screens_need_a_staff_sign_in(self):
        self.assertEqual(self.client.get("/book", follow_redirects=False).headers["location"], "/sign-in")
        wrong = self.client.post("/sign-in", data={"username": "front.desk", "password": "guess"}, follow_redirects=False)
        self.assertIn("failed", wrong.headers["location"])
        self.assertEqual(self.client.get("/book", follow_redirects=False).status_code, 303)
        self.sign_in()
        self.assertEqual(self.client.get("/book").status_code, 200)

    def test_a_forged_cookie_is_refused(self):
        self.client.cookies.set("desk", "front.desk.0000")
        self.assertEqual(self.client.get("/queue", follow_redirects=False).status_code, 303)

    def test_the_api_does_not_use_the_staff_sign_in(self):
        self.assertEqual(self.client.get("/api/v1/departments").status_code, 200)


class BookTests(DeskCase):
    def test_a_voice_booking_shows_on_the_book_with_its_badge(self):
        self.sign_in()
        slot = self.open_slot()
        patient, _ = self.patient()
        self.assertEqual(self.book(slot["id"], patient).status_code, 201)
        page = self.client.get("/book", params={"day": self.slot_day(slot)}).text
        cell = re.search(r'<td class="taken voice[^"]*"[^>]*>(.*?)</td>', page, re.S)
        self.assertIsNotNone(cell)
        self.assertIn("Test Patient", cell.group(1))
        self.assertIn("Vocura", cell.group(1))

    def test_the_desk_books_by_hand_and_the_patient_gets_a_text(self):
        self.sign_in()
        slot = self.open_slot(3)
        patient, phone = self.patient()
        made = self.client.post("/book/new", data={"slot": slot["id"], "patient": patient, "visit_type": "follow-up"},
                                follow_redirects=False)
        self.assertIn("/book?day=", made.headers["location"])
        source, kind = self.db.execute("""SELECT a.source, a.visit_type FROM appointments a WHERE a.slot_id=%s""",
                                       (slot["id"],)).fetchone()
        self.assertEqual((source, kind), ("front desk", "follow-up"))
        text = self.db.execute("SELECT body FROM messages WHERE phone=%s AND kind='confirmation'", (phone,)).fetchone()
        self.assertIsNotNone(text)
        again = self.client.post("/book/new", data={"slot": slot["id"], "patient": patient}, follow_redirects=False)
        self.assertIn("error=slot_taken", again.headers["location"])

    def test_the_desk_registers_a_walk_in_and_finds_them(self):
        self.sign_in()
        made = self.client.post("/patients/new", data={"full_name": "Walk In Person", "date_of_birth": "1988-07-01",
                                                       "phone": "98765 43210", "sex": "F"}, follow_redirects=False)
        self.assertRegex(made.headers["location"], r"^/patients/\d+$")
        self.assertIn("Walk In Person", self.client.get("/patients", params={"q": "9876543210"}).text)
        self.assertEqual(self.db.execute("SELECT registered_via FROM patients WHERE phone='9876543210'").fetchone()[0], "front desk")

    def test_a_blocked_slot_is_not_offered(self):
        self.sign_in()
        slot = self.open_slot(5)
        self.client.post(f"/slots/{slot['id']}/block")
        offered = [s["id"] for s in self.client.get("/api/v1/slots").json()["slots"]]
        self.assertNotIn(slot["id"], offered)
        self.client.post(f"/slots/{slot['id']}/unblock")
        self.assertIn(slot["id"], [s["id"] for s in self.client.get("/api/v1/slots").json()["slots"]])


class QueueTests(DeskCase):
    def test_check_in_gives_the_next_token_and_seeing_raises_a_bill(self):
        self.sign_in()
        today = self.db.execute("""SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id
            WHERE s.starts::date=(now() AT TIME ZONE 'Asia/Kolkata')::date AND a.status='booked' ORDER BY s.starts LIMIT 2""").fetchall()
        # No booked visits may remain after closing time or on a holiday.
        # Fill gaps in this test class's disposable schema only.
        for minutes in range(len(today), 2):
            today.append(self.db.execute("""WITH extra AS (
                INSERT INTO slots(doctor_id, starts, status)
                SELECT min(id), (now() AT TIME ZONE 'Asia/Kolkata')::date + time '17:41'
                    + %s * interval '1 minute', 'booked' FROM doctors RETURNING id)
                INSERT INTO appointments(slot_id,patient_id,visit_type,source)
                SELECT extra.id, (SELECT min(id) FROM patients), 'new', 'front desk' FROM extra
                RETURNING id""", (minutes,)).fetchone())
        # The seeded day fills in as the clock moves, so count those already seen rather than assume none.
        seen = self.db.execute("""SELECT count(*) FROM appointments a JOIN slots s ON s.id=a.slot_id
            WHERE s.starts::date=(now() AT TIME ZONE 'Asia/Kolkata')::date AND a.status='completed'""").fetchone()[0]
        for (appointment,) in today:
            self.client.post(f"/queue/{appointment}/arrive")
        tokens = [self.db.execute("SELECT token FROM appointments WHERE id=%s", (a,)).fetchone()[0] for (a,) in today]
        self.assertEqual(tokens[1], tokens[0] + 1)
        self.client.post(f"/queue/{today[0][0]}/complete")
        self.assertEqual(self.db.execute("SELECT status FROM bills WHERE appointment_id=%s", (today[0][0],)).fetchone()[0], "payment due")
        self.assertIn(f"{seen + 1} seen", self.client.get("/queue").text)


class IntegrationSwitchTests(DeskCase):
    def test_switching_vocura_off_refuses_its_calls_until_switched_on(self):
        self.sign_in()
        self.client.post("/integrations/vocura", data={"enabled": "off"})
        refused = self.client.get("/api/v1/departments")
        self.assertEqual((refused.status_code, refused.json()["error"]), (403, "integration_disabled"))
        self.assertIn("switched off by front.desk", self.client.get("/integrations").text)
        self.client.post("/integrations/vocura", data={"enabled": "on"})
        self.assertEqual(self.client.get("/api/v1/departments").status_code, 200)

    def test_every_screen_renders(self):
        self.sign_in()
        patient, _ = self.patient()
        for path in ("/book", "/queue", "/patients", f"/patients/{patient}", "/billing", "/messages", "/integrations",
                     f"/book/new?slot={self.open_slot()['id']}&q=Test"):
            self.assertEqual(self.client.get(path).status_code, 200, path)


class IntegrationLogTests(DeskCase):
    def test_the_integrations_screen_shows_what_vocura_did_and_why_but_not_desk_reads(self):
        self.sign_in()
        slot = self.open_slot()
        patient, _ = self.patient()
        self.db.execute("TRUNCATE api_log")
        self.client.headers["X-Vocura-Source"] = "call"
        self.assertEqual(self.book(slot["id"], patient).status_code, 201)
        self.assertEqual(self.book(slot["id"], patient, key="another").status_code, 409)  # the slot is taken now
        self.client.headers["X-Vocura-Source"] = "desk"
        self.client.get("/api/v1/schedule")
        self.client.headers["X-Vocura-Source"] = "sync"
        self.client.get("/api/v1/changes", params={"after": 0})
        del self.client.headers["X-Vocura-Source"]
        rows = self.db.execute("SELECT source, action, status, patient_id, error FROM api_log ORDER BY id").fetchall()
        self.assertEqual(rows, [("call", "Booked an appointment", 201, patient, None),
                                ("call", "Booked an appointment", 409, None, "slot_taken")])
        page = self.client.get("/integrations").text
        self.assertIn("What Vocura did", page)
        self.assertIn("Test Patient", page)
        self.assertIn("On a call", page)
        self.assertIn("Slot taken", page)
        self.assertIn("POST /api/v1/appointments → 409", page)
        self.assertNotIn("Read the day", page)

    def test_the_log_keeps_only_a_well_formed_trace(self):
        self.db.execute("TRUNCATE api_log")
        self.client.headers["X-Vocura-Source"] = "call"
        for trace in ("0123456789abcdef", "0123456789ABCDEF", "Asha Verma 98765", "0123456789abcdef0", None):
            self.client.get("/api/v1/departments", headers={"X-Trace-Id": trace} if trace else {})
        del self.client.headers["X-Vocura-Source"]
        self.assertEqual([row[0] for row in self.db.execute("SELECT trace FROM api_log ORDER BY id").fetchall()],
                         ["0123456789abcdef", None, None, None, None])
