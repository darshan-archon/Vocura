from datetime import date
from uuid import uuid4

import hindi
import natural
from test_escalation import ReceptionApiCase

CLINICS = [("general", "General medicine", "Dr Rao"), ("eye", "Eye clinic", "Dr Shah")]


class NaturalPhrasingTests(ReceptionApiCase):
    """Everyday caller wording reaches the right clinic and confirmation without weakening safety screening."""

    def test_plain_booking_request_offers_a_slot_without_the_intent_model(self):
        self.intent.return_value = "other"      # the screen need not call it a booking for it to be one
        self.assertIn("confirm to book", self.turn("I want to book an appointment"))

    def test_everyday_clinic_names_pick_the_clinic(self):
        for text in ("I want to book an eye appointment", "Book an appointment with the eye doctor",
                     "I need an appointment for an eye checkup", "Eye clinic", "I clinic", "iClinic", "आंखों के डॉक्टर से मिलना है"):
            with self.subTest(text=text):
                self.db.execute("UPDATE calls SET offered=NULL,clinic='general' WHERE id=%s", (self.call,))
                self.assertIn("Eye clinic with Dr Shah", self.turn(text))
        self.db.execute("UPDATE calls SET offered=NULL,clinic='eye' WHERE id=%s", (self.call,))
        self.assertIn("General medicine with Dr Rao", self.turn("I need to see a general physician"))

    def test_natural_confirmation_books_the_pending_offer(self):
        for text in ("yes", "yes please", "okay book it", "हाँ बुक कर दीजिए"):
            with self.subTest(text=text):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
                self.assertIn("confirm to book", self.turn("Book an appointment"))
                self.assertIn("appointment is confirmed", self.turn(text))

    def test_plain_yes_without_an_offer_books_nothing(self):
        self.assertEqual("How can I help you today?", self.turn("yes"))
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_ordinal_reply_picks_that_option(self):
        offer = self.turn("Book an appointment")
        second = offer.split("Say option two for ")[1].split(".")[0]
        self.assertIn(second, self.turn("the second one"))

    def test_day_and_time_of_day_are_used(self):
        reply = self.turn("Can I see Dr Shah tomorrow morning")
        self.assertIn("Eye clinic with Dr Shah", reply)
        day, period = self.db.execute("SELECT preferred_date,period FROM calls WHERE id=%s", (self.call,)).fetchone()
        self.assertIsNotNone(day)
        self.assertEqual("morning", period)
        self.assertIn("AM", reply.split("Say yes confirm")[0])

    def test_full_morning_offers_the_nearest_morning_and_keeps_the_waitlist(self):
        first = self.turn("Book an appointment for tomorrow morning")
        day = self.db.execute("SELECT preferred_date FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
        mornings = self.db.execute("""SELECT starts FROM slots WHERE clinic='general' AND starts::date=%s
            AND starts::time<'12:00'""", (day,)).fetchall()
        if not mornings:  # tomorrow can be a weekend with no seeded clinic hours
            self.db.execute("INSERT INTO slots(clinic,starts) VALUES ('general',%s::date + time '09:30')", (day,))
            mornings = self.db.execute("SELECT starts FROM slots WHERE clinic='general' AND starts::date=%s AND starts::time<'12:00'", (day,)).fetchall()
        self.assertTrue(mornings, first)
        for (starts,) in mornings:  # fill tomorrow morning with other callers' bookings
            other = uuid4()
            self.db.execute("INSERT INTO calls(id) VALUES (%s)", (other,))
            self.db.execute("INSERT INTO bookings(ref,call_id,starts) VALUES (%s,%s,%s)", ("V-T" + other.hex[:9].upper(), other, starts))
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        reply = self.turn("Book an appointment for tomorrow morning")
        self.assertIn("There are no available slots for those preferences.", reply)
        self.assertIn("The next available time for General medicine with Dr Rao is", reply)
        self.assertIn("AM India time", reply)
        self.assertIn("Say join waitlist", reply)
        self.assertNotIn("इस उत्तर", hindi.localize(reply))
        self.assertIn("appointment is confirmed", self.turn("yes"))

    def test_unknown_specialty_or_doctor_still_asks_to_choose(self):
        self.intent.return_value = "book"  # what the intent model says for a booking it cannot place
        self.assertIn("Please choose", self.turn("Book a cardiology appointment"))
        self.assertIn("Please choose", self.turn("Book an appointment with Dr Smith"))
        self.assertNotIn("Please choose", self.turn("I want an appointment in the morning"))

    def test_symptoms_still_go_through_screening(self):
        self.intent.return_value = "staff"
        self.assertIn("urgent help", self.turn("My eyes are red and itchy, can I see the eye doctor"))
        self.intent.assert_called_once()


class NaturalHelperTests(ReceptionApiCase):
    def test_routine_vocabulary_has_no_symptom_words(self):
        for text in ("my eyes are red and itchy can i see the eye doctor", "i feel dizzy and want a doctor",
                     "i need to see a doctor urgently", "check my appointment", "i am a new patient"):
            with self.subTest(text=text):
                self.assertFalse(natural.routine_booking(text))

    def test_plain_appointment_changes_skip_screening_but_symptoms_do_not(self):
        for text in ("i need to reschedule my appointment", "can i move my appointment to friday", "when is my appointment",
                     "cancel my appointment", "मुझे अपना अपॉइंटमेंट बदलना है", "मेरा अपॉइंटमेंट कब है"):
            with self.subTest(text=text):
                self.assertTrue(natural.routine_change(text))
        for text in ("cancel my appointment my son is having a seizure", "when is my appointment i feel dizzy",
                     "move my appointment i have a fever", "reschedule", "मेरा अपॉइंटमेंट बदलना है मुझे बुखार है"):
            with self.subTest(text=text):
                self.assertFalse(natural.routine_change(text))

    def test_plain_questions_about_the_hospital_skip_screening_but_worries_do_not(self):
        for text in ("what should i bring", "where is the eye clinic", "which floor is orthopaedics on",
                     "which doctors do you have", "मुझे क्या लाना है", "आँखों का विभाग कहाँ है"):
            with self.subTest(text=text):
                self.assertTrue(natural.plain_question(text))
        for text in ("where do i go for chest pain", "what should i bring my son has a fever", "what should i take for fever",
                     "bring", "मुझे क्या लाना है मुझे बुखार है"):
            with self.subTest(text=text):
                self.assertFalse(natural.plain_question(text))

    def test_when(self):
        today = date(2026, 12, 15)  # a Tuesday
        self.assertEqual((date(2026, 12, 16), "morning"), natural.when("tomorrow morning", today))
        self.assertEqual((date(2026, 12, 18), None), natural.when("on friday", today))
        self.assertEqual((date(2026, 12, 17), "afternoon"), natural.when("परसों शाम", today))
        self.assertEqual((None, None), natural.when("मुझे निकलना है", today))

    def test_offer_reply_never_turns_a_refusal_into_a_yes(self):
        for text in ("no", "no thanks", "not that one", "cancel", "what time", "yes but in the afternoon"):
            with self.subTest(text=text):
                self.assertNotEqual("yes confirm", natural.offer_reply(text))
