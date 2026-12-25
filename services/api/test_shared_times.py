from uuid import uuid4

import psycopg

import waitlist
from main import call_progress
from notifications import visit_details
from test_escalation import ReceptionApiCase


class SharedTimesTests(ReceptionApiCase):
    """Two clinics can see patients at the same time: a slot is a clinic's time, not a time in the whole hospital."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with psycopg.connect(autocommit=True) as db:
            db.execute("UPDATE clinics SET hours=(SELECT hours FROM clinics WHERE id='general') WHERE id='eye'")
            waitlist.ensure_slots(db)

    def setUp(self):
        super().setUp()
        self.intent.return_value = "book"

    def call_in(self, text):
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        offer = self.turn(text)
        self.assertIn("confirm to book", offer)
        return self.call, self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]

    def test_both_clinics_book_the_same_time(self):
        shared = set(waitlist.choices(self.db, "general", None, "any", limit=30))
        time = min(shared.intersection(waitlist.choices(self.db, "eye", None, "any", limit=30)))
        calls = {}
        for clinic, said in (("general", "general medicine"), ("eye", "eye clinic")):
            self.call = calls[clinic] = uuid4()
            self.db.execute("""INSERT INTO calls(id,clinic,offered,slot_choices,offer_expires_at)
                VALUES (%s,%s,%s,ARRAY[%s::timestamp],now()+interval '3 minutes')""", (self.call, clinic, time, time))
            self.assertIn("Say yes confirm to book", self.turn("repeat that"))     # a time nobody read out cannot be agreed to
            self.assertIn(said + " appointment is confirmed", self.turn("yes confirm"))
        self.assertEqual(self.db.execute("SELECT clinic,starts FROM bookings WHERE call_id=ANY(%s) ORDER BY clinic",
                                         (list(calls.values()),)).fetchall(), [("eye", time), ("general", time)])

    def test_a_booked_time_stays_open_in_the_other_clinic(self):
        call, time = self.call_in("Book an appointment")
        self.assertIn("appointment is confirmed", self.turn("yes confirm"))
        day = time.date()
        self.assertNotIn(time, waitlist.choices(self.db, "general", day, "any", limit=10))
        self.assertIn(time, waitlist.choices(self.db, "eye", day, "any", limit=10))

    def test_the_booking_shows_its_own_clinic_everywhere(self):
        call, _ = self.call_in("Book an eye clinic appointment")
        self.assertIn("appointment is confirmed", self.turn("yes confirm"))
        ref = self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (call,)).fetchone()[0]
        self.assertEqual(call_progress(self.db, call)["booking"]["clinic"], "Eye clinic · Dr Shah")
        self.assertEqual(visit_details(self.db, ref)["clinic"], "Eye clinic")

    def test_a_time_without_a_clinic_is_refused_when_two_clinics_share_it(self):
        time = waitlist.choices(self.db, "eye", None, "any", limit=1)[0]
        other = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
        with self.assertRaisesRegex(psycopg.errors.RaiseException, "needs a clinic"):
            self.db.execute("INSERT INTO bookings(ref,call_id,starts) VALUES ('V-SHARED0001',%s,%s)", (other, time))

    def test_an_offer_must_be_in_the_calls_clinic(self):
        time = waitlist.choices(self.db, "eye", None, "any", limit=1)[0].replace(hour=7, minute=15)
        self.db.execute("INSERT INTO slots(clinic,starts) VALUES ('eye',%s)", (time,))  # an eye-only time
        self.db.execute("UPDATE calls SET clinic='eye',offered=%s WHERE id=%s", (time, self.call))
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            self.db.execute("UPDATE calls SET clinic='general' WHERE id=%s", (self.call,))
