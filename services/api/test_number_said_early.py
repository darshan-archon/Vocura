"""A mobile number given before it was asked for, or together with something else (hospital_desk.number_in, use_number)."""
from unittest.mock import patch

import hospital_desk
import model_gate
from test_hospital_link import ConnectedCase


class NumberSaidEarly(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict("os.environ", VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def test_reading_the_number(self):
        for said, found in {"My number is 9876502201, I need to see a skin doctor": ("9876502201", False),
                            "9876502202": ("9876502202", True), "yes, it's 98765 02202": ("9876502202", True),
                            "nine eight double seven six five zero two two one": ("9877650221", True),
                            "मेरा नंबर 98765 02201 है, आँखों के डॉक्टर को दिखाना है": ("9876502201", False),
                            "9876502201 or 9876502202": (None, False), "he took 10 pills at 9 8 7": (None, False),
                            "4 April 1985": (None, False)}.items():
            self.assertEqual(hospital_desk.number_in(said), found, said)

    def test_with_the_request(self):
        reply = self.turn("My number is 9876502201, I need to see an eye doctor")
        self.assertIn("date of birth", reply)           # a whole number needs no readback: the date of birth has to match it

    def test_as_the_answer_to_an_offer_to_book(self):
        self.assertIn("?", self.turn("Is Dr Neha Shah free tomorrow?"))
        reply = self.turn("9876502202")
        self.assertIn("date of birth", reply)

    def test_together_with_a_question(self):
        self.turn("I want to see Dr Neha Shah")
        reply = self.turn("my number is 9876502209 and is there parking?")
        self.assertIn("arking", reply)
        self.assertIn("9 8 7 6 5, 0 2 2 0 9", reply)
        self.assertIn("date of birth", self.turn("yes"))

    def test_nothing_else_said_with_it_is_dropped(self):
        self.assertEqual(hospital_desk.without_number("my number is 9876502213, he took 20 pills and is there parking?"),
                         "he took 20 pills, is there parking")
        self.assertIn("he is odd", hospital_desk.without_number("my number is 9876502213 he is odd and is there parking?"))

    def test_the_number_is_hidden_in_the_transcript(self):
        self.turn("My number is 9876502201, I need to see an eye doctor")
        said = self.db.execute("SELECT said FROM turns WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.assertNotIn("98765", said)

    def test_who_and_another_doctor(self):
        self.turn("I want to see Dr Anil Rao")
        self.assertIn("Dr Anil Rao, in General Medicine", self.turn("Who will I be seeing?"))
        self.assertIn("Dr Kavita Iyer", self.turn("I want to change the doctor"))

    def test_okay_after_an_answer_and_goodbye(self):
        self.turn("What are the visiting hours?")
        self.assertNotIn("How can I help", self.turn("okay"))
        self.assertIn("oodbye", self.turn("okay, I'll hang up now"))
