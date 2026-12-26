"""Dates and clock times as people say them (spoken_time), and what the desk does with them. Fictional patients."""
import os
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import model_gate
import spoken_time
from test_hospital_link import SERVICE, ConnectedCase

TODAY = date(2026, 12, 23)
DATES = {
    "on 28 December": "12-28", "December 28": "12-28", "the 28th of december": "12-28", "twenty eighth of December": "12-28",
    "on the 28th": "12-28", "Can I book Dr Kapoor on the 29th?": "12-29", "what about 4 January?": "01-04", "january 5th": "01-05",
    "28 दिसंबर को": "12-28", "अट्ठाईस दिसंबर को": "12-28", "28 तारीख को": "12-28", "28 tareekh ko milna hai": "12-28",
    "5 को आ सकते हैं": "01-05", "the twenty eighth": "12-28", "on the fifth": "01-05", "28/12": "12-28", "28/12/2026": "12-28",
    "friday the 25th": "12-25", "on the 2nd": "01-02", "december twenty eight": "12-28", "28 december at 4 pm": "12-28",
    "30th December?": "12-30", "on 5 March": "03-05", "the 2nd": None, "the second one": None, "the 5th floor": None,
    "4 April 1985": None, "born on 4 april": None, "april 4 1985": None, "4/4/1985": None, "my visit on 3 December": None,
    "the first one": None, "98765 43210": None, "I may come": None, "5 people": None, "two days": None, "the third option": None, "change the fourth digit": None, "actually change the fourth digit of the number": None,
    "the 28th please": "12-28", "is the 28th free": "12-28", "the fifth letter is a": None,
    "4 April 85": None,
}
TIMES = {
    "tomorrow at 4 pm": "16:00 at", "at four": "16:00 at", "4:30 pm": "16:30 at", "4 30 p m": "16:30 at",
    "at 4.30 p.m.": "16:30 at", "half past four": "16:30 at", "quarter to five": "16:45 at", "at 11 in the morning": "11:00 at",
    "11 in the morning": "11:00 at", "after 4": "16:00 after", "after half past three": "15:30 after", "before 11": "11:00 before",
    "चार बजे": "16:00 at", "शाम चार बजे": "16:00 at", "साढ़े दस बजे": "10:30 at", "char baje": "16:00 at",
    "sadhe char baje": "16:30 at", "4 baje ke baad": "16:00 after", "11 बजे से पहले": "11:00 before", "ढाई बजे": "14:30 at",
    "10 am": "10:00 at", "around ten": "10:00 at", "at noon": "12:00 at", "at 16:00": "16:00 at", "do you have 4:15?": "16:15 at",
    "5 o'clock": "17:00 at", "सुबह 9 बजे": "09:00 at", "after 5 pm": "17:00 after", "by 12": "12:00 before",
    "पौने पांच बजे": "16:45 at", "between 4 and 5": "16:00 after", "9 in the morning": "09:00 at",
    "at 7 in the evening": "19:00 at", "after two days": None, "at 5 december": None, "after 2 weeks": None, "9876543210": None,
    "9 8 7 6 5": None, "at 9 8 7 6 5": None, "I have two kids": None, "about 5 people": None, "4 april 1985": None,
    "the first one": None, "do you have parking": None, "i would like one": None, "for 3 days": None,
    "my number is 98765 43210": None, "about one and a half": None, "by one of the doctors": None,
}


class ReadingTests(TestCase):
    def test_scheduling_limit(self):
        for text in ("next year","agle saal", "अगले साल", "in 22 days", "4 weeks later", "एक साल बाद",
                     "29 December 2027", "2027-01-14", "14/01/2027", "31 February", "July 2"):
            self.assertTrue(spoken_time.outside_booking_window(text, TODAY), text)
        for text in ("date of birth 12 March 1985", "13 January 2027", "2027-01-13", "pain for 30 days", "in 21 days"):
            self.assertFalse(spoken_time.outside_booking_window(text, TODAY), text)

    def test_relative_request_is_not_first_available(self):
        for text in ("in 2 weeks", "in two weeks", "do hafte baad", "दो हफ्ते बाद", "14 din baad", "14 दिन बाद"):
            self.assertEqual(spoken_time.calendar_day(text, TODAY), TODAY + timedelta(days=14))
        self.assertIsNone(spoken_time.calendar_day("pain for 14 days", TODAY))

    def test_dates(self):
        for said, expected in DATES.items():
            with self.subTest(said=said):
                day = spoken_time.calendar_day(said, TODAY)
                self.assertEqual(day and day.strftime("%m-%d"), expected)

    def test_clock_times(self):
        for said, expected in TIMES.items():
            with self.subTest(said=said):
                found = spoken_time.clock(said)
                self.assertEqual(found and f"{found[0]:%H:%M} {found[1]}", expected)

    def test_a_birthday_without_its_year(self):
        for said in ("4 April", "it's the 4th of April", "April 4th", "4 अप्रैल", "मेरी जन्म तारीख 4 अप्रैल है"):
            self.assertTrue(spoken_time.only_a_date(said), said)
        for said in ("4 April 1985", "can I come on 28 December", "28 december ko aana hai", "1985", "yes"):
            self.assertFalse(spoken_time.only_a_date(said), said)


class DeskTimeTests(ConnectedCase):
    """The in-memory hospital has Dr Neha Shah free at several times a day; the model is down, so nothing here is its guess."""
    def setUp(self):
        super().setUp()
        self.db.execute("DELETE FROM slot_holds")
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off",
                                     MAX_ACTIVE_CALLS="200", MAX_CALLS_PER_MINUTE="200"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("no model")))
        made = self.client.post("/api/calls", json={"language": "en-IN"}).json()
        self.call = made["call"]
        # The class shares a hospital. A previous open call still reserves its
        # offer via calls.offered even when there is no slot_holds row.
        self.addCleanup(self.db.execute, "UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))

    def say(self, text):
        answer = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": self.call, "turn_id": str(uuid4()), "text": text})
        answer.raise_for_status()
        return answer.json()["reply"]

    def known(self):
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (self.hospital.register("Tara Example", "1985-04-02", "98" + str(uuid4().int)[:8]), self.call))

    def offered(self):
        slot = self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
        return slot

    def free(self, clinic="h-shah"):
        return [r[0] for r in self.db.execute("""SELECT s.starts FROM schedulable_slots s WHERE clinic=%s AND starts>now()
            AND NOT EXISTS(SELECT 1 FROM bookings b WHERE b.clinic=s.clinic AND b.starts=s.starts AND b.cancelled_at IS NULL) ORDER BY 1""", (clinic,))]

    def test_future_correction_withdraws_offer(self):
        self.known()
        self.say("Book an appointment with Dr Neha Shah")
        self.assertIsNotNone(self.offered())
        self.assertIn("21 days", self.say("Actually can we do this in a year?"))
        self.assertIsNone(self.offered())
        self.assertNotIn("booked", self.say("yes").lower())
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.say("Actually tomorrow please")
        self.assertIsNotNone(self.offered())

    def test_future_inventory_is_hidden_not_deleted(self):
        start = self.free()[0]
        far = start + timedelta(days=365)
        self.db.execute("""INSERT INTO slots (clinic,starts,his_status) VALUES ('h-shah',%s,'open')""", (far,))
        try:
            self.assertNotIn(far, self.free())
            self.assertTrue(self.db.execute("SELECT 1 FROM slots WHERE clinic='h-shah' AND starts=%s",(far,)).fetchone())
        finally:
            self.db.execute("DELETE FROM slots WHERE clinic='h-shah' AND starts=%s",(far,))

    def test_clipped_appointment_is_a_request_not_consent(self):
        reply = self.say("मुझे जनरल मेडिसिन का पॉइंटमेंट चाहिए")
        self.assertRegex(reply, "mobile|मोबाइल")
        self.assertIsNone(self.offered())

    def test_clipped_appointment_preserves_danger(self):
        self.say("मुझे जनरल मेडिसिन का पॉइंटमेंट चाहिए सांस नहीं आ रही")
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s AND resolved_at IS NULL", (self.call,)).fetchone())

    def test_future_request_before_verification(self):
        self.assertIn("21 days", self.say("Can I book an appointment next year?"))
        self.assertIsNone(self.offered())

    def test_the_time_named_is_the_time_offered_or_said_to_be_taken(self):
        self.known()
        self.say("Book an appointment with Dr Neha Shah")
        first = self.offered()
        other = next(s for s in self.free() if s.date() == first.date() and s > first + timedelta(minutes=20))
        reply = self.say(f"what about {other:%I:%M %p}".replace(" 0", " "))
        self.assertEqual(self.offered(), other, reply)
        self.assertNotIn("confirmed", reply)
        self.assertIn("confirmed", self.say("yes confirm"))

    def test_naming_another_time_is_never_a_yes_to_the_one_on_offer(self):
        self.known()
        self.say("Book an appointment with Dr Neha Shah")
        first = self.offered()
        for said in ("3:07 pm works for me", "yes 3:07 pm is good"):
            reply = self.say(said)
            self.assertNotIn("confirmed", reply, said)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 0)
        self.assertIsNotNone(first)

    def test_change_day_keeps_every_spoken_time_visible(self):
        import main
        self.known()
        self.say("Book an appointment with Dr Neha Shah")
        dates=sorted({s.date() for s in self.free()})
        target=dates[-1]
        answer=self.say(f"I want to book for {target:%d %B}.")
        offered=self.offered()
        self.assertEqual(offered.date(),target,answer)
        choices=self.db.execute("SELECT slot_choices FROM calls WHERE id=%s",(self.call,)).fetchone()[0]
        self.assertGreater(len(choices),1)
        panel=main.call_progress(self.db,self.call)["times"]
        self.assertEqual(panel["offer"],main.iso(offered))
        self.assertEqual(panel["slots"][:len(choices)],[main.iso(s) for s in choices])
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_the_last_of_the_times_read_out(self):
        self.known()
        self.say("Book an appointment with Dr Neha Shah")
        choices = list(self.db.execute("SELECT slot_choices FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertGreater(len(choices), 1)
        self.say("the last one")
        self.assertEqual(self.offered(), choices[-1])

    def test_a_date_of_birth_in_two_parts(self):
        self.say("Book an appointment with Dr Neha Shah")
        phone = "98" + str(uuid4().int)[:8]
        self.say(phone)
        self.say("yes")
        self.say("new patient")
        self.say("my name is Meera Shah")
        self.say("yes")
        self.assertEqual(self.say("4 April"), "And which year?")
        reply = self.say("1985")
        self.assertIn("registered", reply)
        self.assertEqual(self.db.execute("SELECT born_part FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()[0], None)

    def test_a_patient_who_shares_a_surname_with_a_doctor(self):
        import department_guide
        import natural

        for surname in ("shah", "rao"):
            self.assertIsNone(natural.clinic_choice(surname))       # only the hospital's own list says who Dr Rao is
            self.assertIsNone(department_guide.classify(surname, prompted=True))
