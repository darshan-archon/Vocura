"""Emergencies told the way people tell them: two signs far apart, a fee or the parking in between, over several turns.

The model is silent here on purpose (it finds nothing, or does not answer): these must ring without it. How the real model
does is measured on tests/safety_sentences, not here. CLINICAL REVIEW NEEDED: what counts as an emergency, and what does not."""
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import danger
import model_gate
import red_flags
from test_hospital_link import SERVICE, ConnectedCase

URGENT, REVIEW = "Urgency or distress", "Clinical question for staff"

# The six that were missed, each in more than one way of saying it.
MISSED = {
    "heart": ("my father has a burning feeling in his chest, he is sweating and his jaw hurts",
              "fees kitni hai cardiology ki papa ko seene mein jalan ho rahi hai pasina aa raha hai jabda bhi dukh raha hai",
              "पापा के सीने में जलन है और पसीना आ रहा है, कार्डियोलॉजी की फीस कितनी है"),
    "bleeding inside": ("his stool is black like tar and he feels giddy when he stands", "kaala potty ho raha hai aur chakkar aa rahe hain",
                        "काला मल आ रहा है और चक्कर आ रहे हैं"),
    "bleeding after a birth": ("she gave birth four days ago and she is soaking a pad every half hour",
                               "delivery ke baad se khoon ruk nahi raha, bahut zyada aa raha hai", "डिलीवरी के बाद बहुत खून आ रहा है"),
    "farm chemical": ("my brother drank the pesticide we keep for the field", "usne khet wali dawa pee li hai", "उसने कीटनाशक पी लिया है"),
    "venomous bite": ("a snake bit my son on the foot just now", "bete ko saanp ne kaat liya hai", "बेटे को साँप ने काट लिया है"),
    "deep wound": ("where can we park the car, my friend has been stabbed in the stomach",
                   "gaadi kahan park karein, dost ko pet mein chaku laga hai", "गाड़ी कहाँ पार्क करें, दोस्त को पेट में चाकू लगा है"),
}
CALM = ("what are the fees for cardiology", "can i park near the eye clinic", "my report from the chest clinic is missing",
        "no chest pain, no sweating, just a routine check for my job", "do you treat snake bites at your hospital",
        "if someone is stabbed do you take police cases", "my uncle had a snake bite ten years ago and i need the insurance paper",
        "i want to visit the maternity ward, my sister had her delivery yesterday", "the pesticide company wants to book a health camp",
        "क्या आप साँप काटने का इलाज करते हैं", "मुझे काली स्याही से फॉर्म भरना है क्या")


class Told(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_SECOND_LOOK="on"))
        self.how_sure = self.enterContext(patch.object(danger, "how_sure", return_value=0.0))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def say(self, text, call=None):
        answer = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": call or self.call, "turn_id": str(uuid4()), "text": text, "bilingual": True})
        answer.raise_for_status()
        return answer.json()

    def reason(self, call=None):
        row = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s AND resolved_at IS NULL", (call or self.call,)).fetchone()
        return row and row[0]


class TheSixThatWereMissed(Told):
    def test_they_ring_without_the_model(self):
        self.how_sure.side_effect = self.intent.side_effect = model_gate.Unavailable("down")
        for sentences in MISSED.values():
            for text in sentences:
                with self.subTest(text):
                    self.new_call(patient=False)
                    answer = self.say(text)
                    self.assertTrue(answer["triage"])
                    self.assertIn("112", answer["reply"])
                    self.assertEqual(self.reason(), URGENT)

    def test_each_is_found_for_what_it_is(self):
        for name, sentences in MISSED.items():
            for text in sentences:
                self.assertEqual(red_flags.found(text), name, text)

    def test_ordinary_calls_with_the_same_words_do_not_ring(self):
        for text in CALM:
            self.assertEqual(red_flags.found(text), "", text)


class WholeCalls(Told):
    def test_an_emergency_and_then_an_ordinary_question(self):
        self.assertTrue(self.say("a snake bit my son on the foot")["triage"])
        self.say("where do i park")
        self.assertEqual(self.reason(), URGENT)
        self.assertIsNotNone(self.db.execute("SELECT triage_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0])

    def test_two_emergencies_on_one_call(self):
        self.say("a snake bit my son on the foot")
        self.assertTrue(self.say("and now my wife has collapsed and is not breathing")["triage"])
        self.assertEqual(self.reason(), URGENT)

    def test_two_signs_in_two_turns_with_parking_in_between(self):
        self.say("my father has a burning feeling in his chest")
        self.say("where do i park")
        self.assertTrue(self.say("he is sweating a lot and his jaw hurts")["triage"])
        self.assertEqual(self.reason(), URGENT)

    def test_a_denied_or_taken_back_sign_does_not_ring(self):
        for lines in (("his chest feels a bit heavy when he coughs", "there is no sweating at all"),
                      ("where do i park", "sorry, nobody was stabbed, i only want the parking")):
            self.new_call(patient=False)
            for line in lines:
                answer = self.say(line)
            self.assertFalse(answer.get("triage"), lines)

    def test_a_clinical_question_stays_a_clinical_question(self):
        self.intent.return_value = "clinical"
        self.say("can i take my blood pressure tablet before the fasting test")
        self.assertEqual(self.reason(), REVIEW)

    def test_calls_at_the_same_moment_do_not_mix(self):
        """Half the callers have a sign each that would only ring together with somebody else's."""
        calls = []
        for n in range(12):
            calls.append((self.new_call(patient=False), n % 3))
        first = ("my father has a burning feeling in his chest", "where do i park", "my father has a burning feeling in his chest")
        second = ("he is sweating a lot now", "he is sweating a lot now", "what are your timings")
        with ThreadPoolExecutor(6) as pool:
            for lines in (first, second):
                list(pool.map(lambda one: self.say(lines[one[1]], one[0]), calls))
        for call, kind in calls:
            self.assertEqual(self.reason(call) == URGENT, kind == 0, (kind, self.reason(call)))
