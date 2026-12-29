"""What went wrong on the first real telephone call: a yes said over the read-back, a bare "I see", asking for the
appointment twice, a doctor's name inside a garbled sentence, and waiting for a rewording that is always thrown away."""
from unittest.mock import patch
from uuid import uuid4

import hospital_desk
import steps
import voice
from test_carry_on import CarryOn as Base
from test_hospital_link import SERVICE

NUMBER = "9812345670"
READ_BACK = "I heard 9 8 1 2 3, 4 5 6 7 0. Is that right?"


class PhoneCall(Base):
    def over(self, text):
        """The caller speaks while our reply is still playing."""
        response = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": text, "interrupted": True})
        response.raise_for_status()
        return response.json()["reply"]

    def stage(self):
        return self.one("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s")

    def asked_for_number(self):
        self.new_call(patient=False)
        self.intent.return_value = "book"
        self.turn("I want an eye appointment")
        self.assertEqual(self.stage()[0], "phone")

    def read_back(self):
        self.asked_for_number()
        # A number assembled from separate turns still needs a read-back.
        self.assertIn("last 5 digits", self.turn(NUMBER[:5]))
        self.assertEqual(self.turn(NUMBER[5:]), READ_BACK)

    def test_a_yes_over_the_number_hears_the_whole_number_again(self):
        for text in ("जी।", "yes", "Right."):
            with self.subTest(text=text):
                self.read_back()
                self.assertEqual(self.over(text), READ_BACK)
                self.assertEqual(self.stage(), ("confirm_phone", NUMBER))   # not taken as a yes
                self.assertIn("date of birth", self.turn("जी।"))            # and one yes is now enough

    def test_a_bare_i_see_never_throws_the_number_away(self):
        for meaning in ("correction", "no"):
            for say in (self.turn, self.over):
                with self.subTest(meaning=meaning, say=say.__name__):
                    self.read_back()
                    self.hears(meaning)
                    self.assertEqual(say("अच्छा।"), READ_BACK)
                    self.assertEqual(self.stage(), ("confirm_phone", NUMBER))

    def test_a_real_no_still_asks_for_the_number(self):
        for text in ("No.", "नहीं।", "Nah.", "Hmm, I stopped using that one."):
            with self.subTest(text=text):
                self.read_back()
                self.hears("no")
                self.turn(text)
                self.assertEqual(self.stage(), ("phone", None))

    def test_asking_for_the_appointment_again_gets_the_open_question(self):
        for text in ("I want appointment.", "अच्छा। I want appointment.", "Hello. I want an appointment."):
            for say in (self.turn, self.over):
                with self.subTest(text=text, say=say.__name__):
                    self.asked_for_number()
                    self.intent.reset_mock()
                    self.listener.reset_mock()
                    reply = say(text)
                    self.assertTrue(reply.endswith(hospital_desk.ASK_PHONE_AGAIN), reply)
                    self.assertNotIn("pause here", reply)
                    self.intent.assert_called_once()        # the safety screen still reads it
                    self.listener.assert_not_called()

    def test_anything_said_with_it_is_still_screened(self):
        for text in ("Pain. I want appointment.", "Bleeding, I want an appointment."):
            with self.subTest(text=text):
                self.asked_for_number()
                self.intent.reset_mock()
                self.turn(text)
                self.assertTrue(self.intent.called or self.one("SELECT count(*) FROM handoffs WHERE call_id=%s")[0])

    def doctors_offered(self):
        self.new_call()
        self.intent.return_value = "book"
        # A direct booking now offers the earliest time. Asking for the
        # department's options still opens the actual doctor menu.
        reply = self.turn("General Medicine")
        self.assertIn("Which doctor would you like", reply)
        self.intent.return_value = "other"
        return reply

    def test_the_one_doctor_named_in_a_garbled_answer_is_offered(self):
        self.doctors_offered()
        reply = self.turn("हाँ। bed you fix Kavita Iyer.")
        self.assertIn("Dr Kavita Iyer has an appointment", reply)
        self.assertEqual(self.booked(), 0)

    def test_the_named_doctor_is_not_left_to_the_listener(self):
        # The real model read this sentence as small talk, asked "do you have a preference?" and then offered the other doctor.
        self.doctors_offered()
        self.listener.reset_mock()
        self.listener.side_effect = None
        self.listener.return_value = {"meaning": "talk", "say": ""}
        self.assertIn("Dr Kavita Iyer has an appointment", self.turn("हाँ। bed you fix Kavita Iyer."))
        self.listener.assert_not_called()

    def test_a_question_or_an_exception_does_not_pick_the_doctor(self):
        for text in ("Tell me about Kavita Iyer", "anyone except Kavita Iyer", "not Kavita Iyer"):
            with self.subTest(text=text):
                self.doctors_offered()
                self.assertNotIn("Dr Kavita Iyer has an appointment", self.turn(text))
                self.assertEqual(self.booked(), 0)

    def test_a_question_that_names_a_doctor_is_left_for_the_listener(self):
        menu = [(1, "General Medicine", "Dr Anil Rao", "", ""), (2, "General Medicine", "Dr Kavita Iyer", "", "")]
        self.assertEqual(steps.the_one_named(menu, "fix Kavita Iyer"), menu[1])
        for text in ("Is Kavita Iyer good?", "is Kavita Iyer good", "Kavita Iyer is better", "Kavita Iyer or Anil Rao"):
            self.assertIsNone(steps.the_one_named(menu, text), text)

    def test_two_doctors_or_a_no_is_asked_again(self):
        for text in ("bed fix Kavita Iyer Anil Rao", "bed fix not Kavita Iyer", "bed fix Kavita Iyer नहीं"):
            with self.subTest(text=text):
                self.doctors_offered()
                self.turn(text)
                self.assertIsNone(self.offered())

    def held(self, *pieces):
        """The first pieces of a number, each answered with a request for the rest."""
        self.asked_for_number()
        for piece in pieces:
            reply = self.turn(piece)
            self.assertIn("Please say the last", reply)
        return reply

    def test_the_last_digit_after_a_pause_completes_the_number(self):
        # 28 December: nine digits, a pause, and the tenth. The nine were thrown away and "0." was put to the model.
        for say in (self.turn, self.over):
            with self.subTest(say=say.__name__):
                reply = self.held("981234567")
                self.assertIn("I heard 9 8 1 2 3 4 5 6 7.", reply)
                self.listener.reset_mock()
                self.intent.reset_mock()
                self.assertEqual(say("0."), READ_BACK)
                self.listener.assert_not_called()
                self.intent.assert_not_called()

    def test_a_number_may_come_in_any_number_of_pieces(self):
        for pieces, last in ((("98123",), "45670"), (("98123", "456"), "70"), (("9812", "345", "67"), "0"),
                             (("98 1 2 3 4 5 6",), "seven zero")):
            with self.subTest(pieces=pieces):
                self.held(*pieces)
                self.assertEqual(self.turn(last), READ_BACK)

    def test_the_whole_number_again_replaces_what_was_held(self):
        for first in ("98123", "981234567"):
            with self.subTest(first=first):
                self.held(first)
                self.assertEqual(self.turn(NUMBER), READ_BACK)

    def test_starting_again_replaces_what_was_held(self):
        self.held("98124", "99")                # misheard, and now too many digits to belong together
        self.assertIn("Please say the last 5 digits", self.turn("98123"))
        self.assertEqual(self.turn("45670"), READ_BACK)

    def test_digits_are_kept_through_a_hello_or_an_unclear_word(self):
        for text in ("Hello.", "Queen's drop.", "हां।", "What did you say?", "Can you repeat that?"):
            for meaning in ("unknown", "talk"):
                with self.subTest(text=text, meaning=meaning):
                    self.held("98123")
                    self.hears(meaning)
                    self.intent.return_value = "other"
                    self.assertIn("Please say the last 5 digits.", self.turn(text))
                    self.assertEqual(self.stage(), ("phone", "98123"))
                    self.assertEqual(self.turn("45670"), READ_BACK)

    def test_a_lone_digit_is_not_a_number_when_nothing_is_held(self):
        self.asked_for_number()
        self.turn("0.")
        self.assertEqual(self.stage(), ("phone", None))

    def test_symptoms_said_while_digits_are_held_are_still_screened(self):
        self.held("98123")
        self.intent.reset_mock()
        self.turn("My chest feels tight, 45670")
        self.assertTrue(self.intent.called or self.one("SELECT count(*) FROM handoffs WHERE call_id=%s")[0])

    def test_digits_that_were_held_never_reach_the_transcript(self):
        self.held("981234567")
        self.turn("0")
        said = self.db.execute("SELECT said FROM turns WHERE call_id=%s", (self.call,)).fetchall()
        self.assertNotIn("981234567", "".join(row[0] or "" for row in said).replace(" ", ""))


class NoWastedWording(Base):
    def test_fixed_identity_questions_are_not_sent_to_the_model(self):
        with patch.dict("os.environ", VOCURA_SPEAK="model"), patch("model_gate.chat") as chat:
            for draft in (hospital_desk.ASK_PHONE_AGAIN, "Yes, I am here. " + hospital_desk.ASK_PHONE_AGAIN,
                          "I have your appointment request. I need this to check the patient record. " + hospital_desk.ASK_PHONE_AGAIN,
                          "What mobile number should I use for the patient?",
                          "Thank you. I heard Aruna. Please say the first name and the last name together."):
                text, how = voice.speak("", "Hello", draft)
                self.assertEqual(how, "exact")
                self.assertNotIn("digit at a time", text)
            chat.assert_not_called()
            voice.speak("", "Is there parking?", "Parking is free for visitors. " + hospital_desk.ASK_PHONE_AGAIN)
            chat.assert_called_once()


del Base
