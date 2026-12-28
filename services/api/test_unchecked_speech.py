"""When the model cannot say whether a sentence is an emergency, only sentences made wholly of ordinary requests are
answered. Everything else goes to a person, whatever else was asked in the same breath."""
import os
from unittest import mock
from uuid import uuid4

import model_gate
from test_hospital_link import SERVICE, ConnectedCase

URGENT = """I took too many pills, where is the pharmacy?
My father is not getting up, which floor is General Medicine on?
She has swallowed bleach, do you have parking?
He turned blue, where is the entrance?
My baby is very hot and won't wake, what are the timings?
I can't feel my arm, where is the eye clinic?
He is shaking all over, how do I get to the hospital?
There is blood everywhere, where is reception?
मैंने बहुत सारी गोलियाँ खा ली हैं, फार्मेसी कहाँ है?
पापा उठ नहीं रहे हैं, जनरल मेडिसिन कहाँ है?
bachche ne zeher pi liya, parking kahan hai?
Dr Rao, my husband has collapsed
Tell me about Dr Rao, my mother's face is drooping
Book me with Dr Rao, I have a burning pain in my chest
What does he check, my wife is bleeding a lot
she's gone all limp
he stopped responding
overdose
stroke
बेहोश""".splitlines()
ORDINARY = """Where is the pharmacy?
What are the visiting hours?
How much is the consultation fee?
Tell me about Dr Rao
Which department is Dr Mehta in?
Is Dr Rao free tomorrow?
I want to book an appointment with Dr Rao
Which doctors are in Ophthalmology?
फार्मेसी कहाँ है?
parking kahan hai?""".splitlines()


class Unchecked(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))
        down = model_gate.Unavailable("down")
        self.enterContext(mock.patch("main.booking_intent", side_effect=down))
        self.enterContext(mock.patch("model_gate.chat", side_effect=down))

    def say(self, text):
        answer = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": str(self.call), "turn_id": str(uuid4()), "text": text, "interrupted": False})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()["reply"]

    def reason(self):
        row = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        return row[0] if row else None

    def each(self, lines, before=()):
        for text in lines:
            with self.subTest(text=text, during=before):
                self.new_call(patient=False)
                for line in before:
                    self.say(line)
                yield text, self.say(text)

    def test_a_possible_emergency_always_reaches_a_person(self):
        for _, reply in self.each(URGENT):
            self.assertIsNotNone(self.reason())
            self.assertIn("112" if self.reason() != "Clinical question for staff" else "clinical staff", reply)

    def test_a_booking_in_progress_does_not_hide_it(self):
        for _, reply in self.each(URGENT, ("I want to book an appointment with Dr Rao",)):
            self.assertIsNotNone(self.reason(), reply)

    def test_ordinary_questions_are_still_answered(self):
        for _, reply in self.each(ORDINARY):
            self.assertIsNone(self.reason(), reply)


if __name__ == "__main__":
    import unittest
    unittest.main()
