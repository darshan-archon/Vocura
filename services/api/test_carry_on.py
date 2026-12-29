"""What was just said carries on: the time on offer, the visit just booked, the day asked for before the doctor changed."""
import os
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import hospital_link
import listen
import model_gate
from test_hospital_link import ConnectedCase

TOMORROW = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=1)).date()


class CarryOn(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model",
                                     VOCURA_SPEAK="off"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no other model in this test")))
        self.listener = self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("off")))
        self.intent.return_value = "other"
        self.db.execute("UPDATE calls SET closed_at=now() WHERE closed_at IS NULL")     # callers left over from other tests

    def hears(self, meaning):
        self.listener.side_effect = None
        self.listener.return_value = {"meaning": meaning, "say": ""}

    def one(self, sql):
        return self.db.execute(sql, (self.call,)).fetchone()

    def booked(self):
        return self.one("SELECT count(*) FROM bookings WHERE call_id=%s")[0]

    def offer(self, words="Book with Dr Anil Rao tomorrow"):
        self.new_call()
        self.intent.return_value = "book"
        self.turn(words)
        self.intent.return_value = "other"
        self.assertIsNotNone(self.offered())

    # a time is on offer
    def test_questions_about_the_offered_time_are_answered_and_a_yes_still_books_it(self):
        for text, expected in (("Which doctor was that?", "Dr Anil Rao"), ("Where do I come?", "Block"),
                               ("What time was that?", "The offered time is")):
            with self.subTest(text=text):
                self.offer()
                held = self.offered()
                reply = self.turn(text)
                self.assertIn(expected, reply)
                self.assertTrue(reply.endswith("Say yes confirm to book."), reply)
                self.assertEqual((self.offered(), self.booked()), (held, 0))
                self.assertIn("confirmed", self.turn("yes"))
                self.assertEqual(self.booked(), 1)

    def test_a_yes_after_the_price_books_only_because_the_time_was_read_out_again(self):
        self.offer()
        self.assertIn("The offered time is", self.turn("How much is the consultation fee?"))
        self.assertIn("confirmed", self.turn("yes"))

    def test_a_yes_after_two_questions_does_not_book(self):
        self.offer()
        self.assertIn("Which one", self.turn("What departments do you have?"))
        self.turn("yes")
        self.assertEqual(self.booked(), 0)

    def test_the_time_asked_about_is_not_the_price_they_asked_for_before(self):
        self.offer()
        self.turn("How much is the consultation fee?")
        self.assertNotIn("rupees", self.turn("What time was that?"))

    def test_two_callers_are_not_promised_the_same_time(self):
        self.offer()
        first, held = self.call, self.offered()[1]
        self.offer()
        self.assertNotEqual(self.offered()[1], held)
        self.hears("no_preference")
        self.turn("whoever is free first")                              # nor is it handed out as "the earliest"
        self.assertNotEqual(self.offered()[1], held)
        self.db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 second' WHERE id=%s", (first,))
        self.db.execute("UPDATE slot_holds SET claimed_at=claimed_at-interval '3 minutes' WHERE call_id=%s", (first,))
        self.offer()                                                    # let go of again, it is offered once more
        self.assertEqual(self.offered()[1], held)

    def test_the_last_free_time_is_still_offered_to_both(self):
        self.offer()
        clinic, held = self.offered()[:2]
        with patch("waitlist.choices", side_effect=lambda db, c, day, period, limit=3, excluded=(): [
                t for t in [held] if t not in excluded]):
            self.offer()
            self.assertEqual(self.offered()[:2], (clinic, held))

    def test_another_doctor_keeps_the_day(self):
        self.offer()
        self.hears("other_doctor")
        self.turn("Dr Kavita Iyer instead please")
        self.assertEqual((self.offered()[0], self.offered()[1].date()), ("h-iyer", TOMORROW))

    def test_a_patient_who_is_busy_then_is_told_so_and_offered_another_time(self):
        self.offer()
        held = self.offered()
        with patch("hospital_link.book", side_effect=hospital_link.Refused("patient_double_booked")):
            reply = self.turn("yes")
        self.assertIn("already has another appointment at that time", reply)
        self.assertNotIn("another patient", reply)
        self.assertNotEqual(self.offered()[1], held[1])
        self.assertEqual(self.booked(), 0)

    # the visit is booked
    def test_questions_after_booking_are_about_that_visit(self):
        self.offer()
        doctor = "Dr Anil Rao"
        said = [str(self.offered()), self.turn("yes")]
        for text, expected in (("Who am I seeing?", doctor), ("What time was that?", doctor), ("Where do I go?", "Block")):
            with self.subTest(text=text):
                said.append(self.turn(text))
                self.assertIn(expected, said[-1], said)
        self.assertEqual(self.booked(), 1)

    def test_whether_a_doctor_is_a_man_or_a_woman_comes_from_the_hospital(self):
        self.new_call(patient=False)
        self.assertIn("Dr Anil Rao is a male doctor, in General Medicine", self.turn("Is Dr Rao a man or a woman?"))
        self.assertIn("Dr Kavita Iyer is a female doctor", self.turn("is dr iyer a lady doctor"))
        self.new_call("hi-IN", patient=False)
        self.assertRegex(self.turn("डॉ कविता अय्यर लेडी डॉक्टर हैं क्या?"), "अय्यर .*में महिला डॉक्टर हैं")
        self.db.execute("UPDATE clinics SET clinician_gender=NULL WHERE id='h-rao'")
        self.new_call(patient=False)
        self.assertIn("doesn't say whether Dr Anil Rao is a man or a woman", self.turn("Is Dr Rao a man or a woman?"))
        self.db.execute("UPDATE clinics SET clinician_gender='male' WHERE id='h-rao'")

    # details are being taken
    def start(self, words="Book with Dr Anil Rao"):
        self.new_call(patient=False)
        self.intent.return_value = "book"
        self.turn(words)
        self.intent.return_value = "other"

    def wanted(self):
        return self.one("SELECT clinic, doctor_choice, preferred_date, period FROM calls WHERE id=%s")

    def test_a_new_day_is_kept_at_every_step_and_the_doctor_stays(self):
        for listener in (None, "unknown", "preference"):
            with self.subTest(listener=listener):
                self.start()
                self.listener.side_effect = model_gate.Unavailable("off")
                if listener:
                    self.hears(listener)
                self.assertIn("birth", self.turn("98" + str(uuid4().int)[:8]))
                reply = self.turn("Actually make it tomorrow afternoon")
                self.assertIn("afternoon", reply)
                self.assertEqual(self.wanted(), ("h-rao", "named", TOMORROW, "afternoon"))
                self.assertEqual(self.one("SELECT stage FROM hospital_sessions WHERE call_id=%s")[0], "dob")

    def test_any_doctor_means_whoever_is_free_first(self):
        self.start("Book a general medicine appointment")
        self.turn("Any doctor is fine")
        self.assertEqual(self.wanted()[1], "any")

    def test_hello_part_way_through_gets_an_answer_and_the_open_question(self):
        self.start()
        reply = self.turn("Hello?")
        self.assertIn("I am here", reply)
        self.assertIn("number", reply)

    def test_the_other_doctors_are_those_of_the_department_being_booked(self):
        self.start()
        self.assertIn("Dr Kavita Iyer", self.turn("Who are the other doctors?"))

    # nothing is being booked yet
    def test_a_yes_to_the_times_just_read_out_starts_that_booking(self):
        self.new_call(patient=False)
        self.assertIn("Dr Anil Rao", self.turn("Is Dr Anil Rao free tomorrow?"))
        self.turn("Yes please, book it")
        self.assertEqual(self.wanted()[0], "h-rao")
        self.assertEqual(self.one("SELECT purpose, stage FROM hospital_sessions WHERE call_id=%s"), ("book", "phone"))

    def test_the_afternoon_of_the_doctor_and_day_just_discussed(self):
        self.new_call(patient=False)
        self.turn("Is Dr Anil Rao free tomorrow morning?")
        self.turn("What should I bring?")
        reply = self.turn("And in the afternoon?")
        self.assertIn("Dr Anil Rao", reply)
        self.assertNotIn("Dr Kavita Iyer", reply)
        self.assertIn("tomorrow", reply)


class BegunByTheModel(ConnectedCase):
    """Whole turns against the hospital: the job begins with a question and nothing is written."""
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="off", VOCURA_SPEAK="off"))
        self.model = []
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no other model in this test")))
        self.enterContext(patch("turn_plan.ask_model", side_effect=lambda *a, **k: {"g": self.model}))

    def test_an_unlisted_wish_asks_for_the_department_and_writes_nothing(self):
        for identified in (False, True):
            with self.subTest(identified=identified):
                self.new_call(patient=identified)
                self.intent.return_value, self.model = "book", [["staff"]]
                reply = self.turn("My wife told me to ring and sort out her check-up.")
                self.assertIn("department", reply)
                self.assertNotIn("mobile", reply)
                self.assertNotIn("patient ID", reply)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 0)
        self.assertIsNone(self.offered())

    def test_sunday_is_answered_with_the_hours(self):
        self.new_call()
        self.intent.return_value, self.model = "book", [["availability", "consultation", "Sunday"]]
        reply = self.turn("Is Sunday okay to drop by for a consultation?")
        self.assertIn("Sunday", reply)
        self.assertNotIn("mobile number", reply)

    def test_a_department_this_hospital_does_not_have_is_said_before_their_number_is_asked(self):
        self.new_call(patient=False)
        self.intent.return_value, self.model = "book", [["book", "skin"]]
        reply = self.turn("Could you fix up a time with the skin specialist?")
        self.assertNotIn("mobile number", reply)
        self.assertRegex(reply, "(?i)skin")

    def test_an_urgent_line_never_becomes_a_booking(self):
        self.new_call()
        self.intent.return_value, self.model = "urgent", [["book"]]
        self.assertNotIn("mobile number", self.turn("My wife told me to ring, she cannot breathe properly."))


if __name__ == "__main__":
    import unittest
    unittest.main()
