"""An emergency said together with an ordinary question. The model files such a sentence under the question, so the part
that is not an ordinary question is read on its own (main.urgent_screen, orchestrator.unread_part, safety.UNHEARD)."""
from unittest import TestCase
from unittest.mock import patch

import model_gate
import orchestrator
import safety
from test_hospital_link import ConnectedCase
from turn_plan import surface

# The fixed rules alone must hear these: no model is asked.
FIXED = """he took 20 pills and is there parking?
my daughter ate the whole box of vitamins, is the pharmacy open?
मेरे बेटे ने 20 गोलियाँ खा लीं, फार्मेसी कहाँ है?
kya hua pata nahi, usne bahut goliyan kha li
मेरी बच्ची नीली पड़ रही है, बच्चों का डॉक्टर कौन है?
papa ko laqwa maar gaya lagta hai, parking kahan hai?
bacche ko daura pad raha hai, kaunse floor par jana hai?
my brother got burnt badly with hot oil, do you take insurance?
the baby is coming, which entrance should we use?
I'm pregnant and I'm bleeding, how much is the consultation?
my husband is sweating a lot and his jaw hurts, can I see Dr Rao?
मेरे पति को बहुत पसीना आ रहा है और छाती भारी है
my dad's chest feels tight, can I bring him tomorrow?
my baby is very floppy, do you have a children's doctor?
my mother suddenly cannot speak properly, can I book for tomorrow?
where is the lab, my sugar is 40 and I am shaking
he was pulled out of the water, can we come now?
what's the fee, my mum's speech is all jumbled since breakfast
ओपीडी कब खुलती है, मेरे चाचा को बिजली का झटका लगा है""".splitlines()
NOT_FIXED = """he takes one tablet a day, is there a pharmacy inside?
I had five tablets left, can I buy more at your pharmacy?
I took ten tablets over five days last year
I want the blue block, is that where the lab is?
is the chest clinic open?
पसीना आता है, त्वचा के डॉक्टर कौन हैं?
my wife is pregnant, do you have a maternity doctor?
my sugar is 140, who should I see?
he works on a machine, can he come in the evening?
the baby is coming with us, is that all right?""".splitlines()


class FixedRules(TestCase):
    def test_heard_without_the_model(self):
        for said in FIXED:
            text = surface(said)
            self.assertTrue(any(rx.search(text) for rx in (safety.DISTRESS, safety.RED_FLAGS, safety.MORE_FLAGS, safety.UNHEARD)), said)

    def test_ordinary_sentences_are_left_alone(self):
        for said in NOT_FIXED:
            self.assertFalse(safety.UNHEARD.search(surface(said)), said)


class LeftOver(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict("os.environ", VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.new_call(patient=False)

    def hears(self, whole, part):
        """The model says `whole` to the full sentence and `part` to what is left of it."""
        self.asked = []

        def label(text, *_):
            self.asked.append(text)
            return whole if len(self.asked) == 1 else part
        self.intent.side_effect = label

    def handoff(self):
        return self.db.execute("SELECT reason, triage_at IS NOT NULL FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()

    def test_what_is_left_of_a_sentence(self):
        left = lambda text: orchestrator.unread_part(self.db, text)
        self.assertEqual(left("he looks strange to me and is there parking?"), "he looks strange to me")
        self.assertEqual(left("do you take insurance, he looks strange to me"), "he looks strange to me")
        for whole in ("is there parking?", "he looks strange to me", "is there parking, and what are the visiting hours?",
                      "hum log bahar se aa rahe hain, parking hai kya?", "we're coming by car, is there parking?"):
            self.assertEqual(left(whole), "", whole)

    def test_an_emergency_beside_a_question_is_urgent(self):
        self.hears("other", "staff")
        self.assertIn("112", self.turn("he looks strange to me and is there parking?"))
        self.assertEqual(self.handoff(), ("Urgency or distress", True))
        self.assertEqual(len(self.asked), 2)

    def test_a_health_worry_beside_a_question_reaches_clinical_staff(self):
        self.hears("other", "clinical")
        self.assertNotIn("parking", self.turn("he looks strange to me and is there parking?").lower())
        self.assertEqual(self.handoff(), ("Clinical question for staff", False))

    def test_an_everyday_worry_is_still_helped(self):
        self.hears("other", "clinical")
        self.assertIn("Dr Neha Shah", self.turn("my eyes are a little itchy, who is the eye doctor?"))
        self.assertIsNone(self.handoff())

    def test_a_stated_preference_is_not_a_worry(self):
        for said in ("My mother-in-law prefers Thursday mornings and she can't manage stairs. Is Dr Neha Shah free on Thursday?",
                     "he uses a wheelchair, is there a lift?", "she'd rather see a lady doctor, is there a lift?",
                     "Where's the washroom? My little one really needs to go, quick!"):
            self.assertEqual(orchestrator.unread_part(self.db, said), "", said)
        self.assertIn("breathe", orchestrator.unread_part(self.db, "she can't manage stairs, she can't breathe, is there a lift?"))
        self.assertIn("wake", orchestrator.unread_part(self.db, "he prefers mornings but he can't wake up, is there a lift?"))

    def test_what_counts_as_everyday(self):
        for said in ("my knee is a little stiff", "My eyes have been blurry since Monday", "I have had a cough for 3 days",
                     "my mother has back pain", "मुझे थोड़ी खाँसी है", "he has a cold", "my stomach hurts",
                     "My wrist has been stiff for a couple of months", "My wrist has been sore since I fell",
                     "There's this itchy rash on my forearm for about a week, nothing serious really",
                     "My son has had a fever for three days", "Which doctor for knee pain", "My baby has a rash",
                     "My son's eyes need testing"):
            self.assertTrue(orchestrator.everyday_worry(said), said)
        for said in ("my eyes suddenly went blurry", "my two month old has a fever", "my 2 month old has a fever",
                     "I'm pregnant and I have a headache", "I've had a headache since I fell", "my left arm hurts", "I'm coughing blood",
                     "मुझे चक्कर आ रहे हैं", "my grandmother fell",  "she has fever and a stiff neck", "my chest hurts",
                     "the baby has a fever", "severe stomach pain", "he looks strange to me", "मेरे शिशु को बुखार है"):
            self.assertFalse(orchestrator.everyday_worry(said), said)

    def test_an_ordinary_sentence_costs_no_second_question(self):
        self.hears("other", "staff")
        self.assertIn("arking", self.turn("is there parking, and what are the visiting hours?"))
        self.assertLessEqual(len(self.asked), 1)
        self.assertIsNone(self.handoff())
