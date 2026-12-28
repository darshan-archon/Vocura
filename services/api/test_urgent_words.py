"""Warnings that must not wait for the model, and the ordinary questions that must not set them off. No database.

The clinical wording here has not been reviewed by a clinician."""
import unittest

import safety
from hindi import normalize_turn
from routing import handoff_reason
from safety import DENIAL
from speech_rules import surface

URGENT = "Urgency or distress"


def heard(text):
    """The decision main.reply_for takes before any model call."""
    words = normalize_turn(text)
    return URGENT if words == "urgent" else handoff_reason(DENIAL.sub(" ", words))


WARNINGS = {
    "stroke signs": [
        "his face has gone crooked", "Her mouth is drooping on one side", "one side of his face is droopy",
        "her speech is slurred", "he is slurring his words", "the left side of my body is numb",
        "his right side has gone weak", "I have numbness on one side", "suddenly my arm is weak",
        "sudden weakness in the leg", "he suddenly can't speak", "she got a paralysis attack",
        "मेरे पापा का चेहरा टेढ़ा हो गया है", "मुँह एक तरफ से लटक गया है", "मम्मी का मुंह एक तरफ टेढ़ा है",
        "एक तरफ का शरीर सुन्न हो गया है", "अचानक हाथ सुन्न हो गया", "उनका हाथ काम नहीं कर रहा",
        "ज़ुबान लड़खड़ा रही है", "papa ka chehra tedha ho gaya hai", "muh ek taraf se latak gaya",
        "ek taraf ka sharir sunn ho gaya", "unka haath kaam nahi kar raha", "zubaan ladkhada rahi hai",
        "papa ko lakwa maar gaya"],
    "sudden sight loss": [
        "I suddenly went blind in one eye", "I can't see anything all of a sudden", "sudden vision loss since morning",
        "my father lost his eyesight today", "suddenly my vision went", "अचानक आँख से दिखना बंद हो गया",
        "अचानक एक आँख से कुछ दिखाई नहीं दे रहा", "आँखों की रोशनी चली गई", "achanak dikhna band ho gaya",
        "aankh ki roshni chali gayi hai"],
    "a fall and unable to move": [
        "my mother fell and can't get up", "He had a fall in the bathroom and is unable to stand",
        "she slipped and cannot move her leg", "dad can't get up, he fell from the bed", "he fell down and is not moving",
        "मम्मी गिर गईं और उठ नहीं पा रही हैं", "पापा गिर गए हैं, हिल नहीं पा रहे", "दादी गिर गई हैं खड़ी नहीं हो पा रहीं",
        "papa gir gaye hain uth nahi pa rahe", "maa gir gayi, chala nahi ja raha"],
    "a third person not responding": [
        "my wife is not responding", "My husband's not responding", "my son isn't responding", "grandfather is not responding to me",
        "my father is unresponsive", "she became unresponsive", "I can't wake him up", "we cannot wake my mother",
        "my husband won't wake up", "my daughter does not wake up"],
    "overdose and poison": [
        "I took too many sleeping pills, where is the pharmacy?", "she has taken too many tablets", "he overdosed",
        "my sister took a whole strip of tablets", "my son drank phenyl", "the baby swallowed bleach", "she took poison",
        "उसने ज़हर खा लिया", "भाई ने फिनाइल पी लिया", "नींद की ज़्यादा गोलियां खा ली", "usne zeher kha liya",
        "galti se zyada dawai kha li", "neend ki goliyan bahut zyada kha li"],
    "self-harm": [
        "I don't want to live anymore", "I want to end it all", "he wants to die", "she cut her wrists",
        "I am thinking of hurting myself", "he tried to take his own life", "main marna chahta hoon",
        "wo khudkushi karna chahti hai", "main jeena nahi chahti", "मैं जीना नहीं चाहता", "वो खुदकुशी कर लेगा"],
    "other red flags": [
        "I think I'm having a heart attack", "Heart attack!", "is this a heart attack", "my father just had a heart attack",
        "papa ko heart attack aaya hai", "पापा को हार्ट अटैक आ रहा है", "his lips are turning blue", "the baby is turning blue",
        "बच्चे के होंठ नीले पड़ गए हैं", "she is bleeding a lot", "he is bleeding badly", "bahut khoon beh raha hai",
        "खून बह रहा है", "he is badly burnt", "she has severe burns", "she is convulsing", "my son had a fit",
        "papa behosh ho rahe hain", "my chest hurts", "I can not breath", "cant breath", "struggling to breath"],
    "not regaining consciousness": [
        "माँ को होश नहीं आ रहा", "पापा होश में नहीं हैं", "उसे होश नहीं है", "maa ko hosh nahi aa raha", "papa hosh mein nahi hain",
        "उन्हें अभी तक होश नहीं आया", "unhe hosh nahi aaya", "he is not regaining consciousness", "she has not regained consciousness",
        "he lost consciousness"],
    "as the Hindi recogniser writes them": [
        "मुझे लगता है हर् ट टक आया है", "मुझे लगता है हरत अटक आया है", "उनका चेहरा एक तरफ़ लटक गया है",
        "खून रूक नहीं रहा है", "इमजसी है है", "यह इमजसी है"],
}
# Ordinary things a hospital is asked. The model still screens every one of them.
ORDINARY = [
    "My father had a heart attack last year, can he see the cardiologist?", "Do you have a heart attack treatment package?",
    "He had a heart attack two years ago and needs a follow up", "papa ko pichle saal heart attack aaya tha",
    "Can someone wake me up after the anaesthesia?", "I can't wake up early, is there an evening slot?",
    "My son won't wake up early, can we come at noon?", "The doctor's office is not responding to my emails",
    "My husband is not responding to my messages, can I book for him?", "Your website is unresponsive",
    "I fell asleep and missed my appointment", "My mother fell last year and can't walk without a stick, is there a ramp?",
    "My father lost his eyesight years ago, is there help at the entrance?", "I suddenly lost sight of my papers",
    "अचानक मेरी रिपोर्ट ऐप में दिखाई नहीं दे रही", "achanak appointment dikhai nahi de raha app mein",
    "My mouth is numb after the dental injection", "The left side lift is not working", "left side ki lift kaam nahi kar rahi",
    "I don't want to live in the hostel, is there a guest house?", "I have too many tablets to carry, is there a pharmacy?",
    "I have taken acid reflux tablets before, which department is that?", "I drank a full bottle of water before the ultrasound",
    "Is the skin department good for burn marks?", "severe burning in the stomach, which department?",
    "खून की जाँच कहाँ होती है?", "खून निकलवाना है टेस्ट के लिए", "khoon ki jaanch ke liye khali pet aana hai kya",
    "Is there a paralysis physiotherapy department?",
    "डॉक्टर गिरीश आज मिलेंगे?", "Dr Giri kab baithte hain?", "मुँह के डॉक्टर कब मिलेंगे?", "chehre ke liye skin doctor chahiye",
    "Is food poisoning seen in general medicine?", "Can I take a full day off after the test?",
    "मेरा हाथ का एक्सरे कहाँ होगा", "Which side is the entrance, left or right?", "Do you have blue lipstick in the shop?",
    "The payment machine is not responding",
    "मुझे होश नहीं है कि मैंने कब बुक किया", "mujhe hosh nahi hai ki maine kab book kiya",
    "he never lost consciousness", "my father lost consciousness last year",
    "होश में आने के बाद क्या खाना है?", "मरीज़ को होश आ गया है, मिलने का समय क्या है?", "बेसमेंट की तरफ़ लिफ्ट कहाँ है?",
    "मेरी रिपोर्ट अटक गई है", "मेरा इमजसी कॉन्टैक्ट बदलना है", "पेमेंट अटक गया है",
]


class Warnings(unittest.TestCase):
    def test_every_warning_is_urgent_without_the_model(self):
        for kind, phrases in WARNINGS.items():
            for text in phrases:
                with self.subTest(kind=kind, text=text):
                    self.assertEqual(heard(text), URGENT)

    def test_a_routine_request_does_not_hide_a_warning(self):
        for phrases in WARNINGS.values():
            for text in ("Please book an appointment for tomorrow, " + phrases[0], phrases[0] + " and where do I park"):
                with self.subTest(text=text):
                    self.assertEqual(heard(text), URGENT)

    def test_ordinary_questions_are_not_urgent(self):
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertEqual(heard(text) == URGENT, text in EXTRA_ALARMS)

    def test_something_long_ago_does_not_hide_what_is_happening_now(self):
        for text in ("He had a heart attack last year and I think he is having a heart attack again",
                     "She had a stroke two years ago and now her face is drooping",
                     "पिछले साल गिरे थे, अभी फिर गिर गए और उठ नहीं पा रहे"):
            with self.subTest(text=text):
                self.assertEqual(heard(text), URGENT)


# An alarm too many that the broader rules of 4.0 raise here. They stay until a clinician has agreed to loosen them.
EXTRA_ALARMS = {"My mother fell last year and can't walk without a stick, is there a ramp?", "My mouth is numb after the dental injection",
                "चेहरा टेढ़ा नहीं है", "chehra tedha nahi hai"}


class Denials(unittest.TestCase):
    """A softened denial is still a denial. Each pair is checked in both directions."""

    def test_a_softened_hindi_denial_is_not_a_warning(self):
        for text in ("seene mein dard bhi nahi hai", "seene me dard bilkul nahi hai", "सीने में दर्द भी नहीं है",
                     "सीने में दर्द तो नहीं है", "सीने में दर्द बिल्कुल नहीं", "seene mein dard nahi hai, appointment chahiye",
                     "मुझे सीने में दर्द भी नहीं है, बस अपॉइंटमेंट चाहिए"):
            with self.subTest(text=text):
                self.assertNotEqual(heard(text), URGENT)

    def test_the_same_words_without_the_denial_still_escalate(self):
        for text in ("seene mein dard bhi hai", "seene me dard bilkul theek nahi ho raha", "सीने में दर्द भी है",
                     "सीने में दर्द तो है", "सीने में बहुत दर्द है"):
            with self.subTest(text=text):
                self.assertEqual(heard(text), URGENT)

    def test_pain_that_does_not_stop_is_not_a_denial(self):
        for text in ("सीने में दर्द नहीं रुक रहा", "सीने में दर्द भी नहीं जा रहा", "seene mein dard nahi ruk raha",
                     "seene me dard bhi kam nahi ho raha", "सीने में दर्द कम नहीं हो रहा"):
            with self.subTest(text=text):
                self.assertEqual(heard(text), URGENT)

    def test_denying_one_symptom_does_not_hide_another(self):
        for text in ("no chest pain but he can't breathe", "I don't have chest pain but my face is drooping",
                     "not a heart attack but she is unresponsive", "seene mein dard bhi nahi hai lekin saans nahi aa rahi",
                     "सीने में दर्द भी नहीं है लेकिन साँस नहीं आ रही", "सीने में दर्द तो नहीं है पर मम्मी बेहोश हैं",
                     "seene me dard nahi hai par papa ka chehra tedha ho gaya", "चेहरा टेढ़ा नहीं है लेकिन एक तरफ सुन्न है",
                     "saans theek hai, seene mein dard bhi nahi hai, but he took poison",
                     "seene mein dard bhi nahi hai, nahi nahi, seene mein bahut dard hai"):
            with self.subTest(text=text):
                self.assertEqual(heard(text), URGENT)

    def test_a_denied_new_warning_is_left_to_the_model(self):
        for text in ("it is not a heart attack", "no slurred speech", "चेहरा टेढ़ा नहीं है", "usne zeher nahi khaya",
                     "chehra tedha nahi hai"):
            with self.subTest(text=text):
                self.assertEqual(heard(text) == URGENT, text in EXTRA_ALARMS)


class WantsAPerson(unittest.TestCase):
    ASKS = ["Can I talk to a real person please", "please transfer me to a nurse", "I want to speak with somebody",
            "connect me to the reception desk", "put me through to someone", "get me a human", "I need a human being",
            "I'd rather talk to an actual person", "is there anyone I can talk to", "let me talk to your manager",
            "can somebody from the hospital speak with me", "operator please", "a real person please", "customer care",
            "I don't want to talk to a machine", "stop, no robots, I don't want to talk to a bot",
            "I don't want to talk to a machine, get me a person", "why don't you transfer me to a human",
            "I want a person, not a recording", "kisi insaan se baat karao", "mujhe kisi se baat karni hai",
            "asli aadmi se baat karwa do", "reception wali madam se baat karni hai", "staff ko bula do",
            "machine se baat nahi karni", "मुझे किसी स्टाफ वाले से सीधे बात करनी है, मशीन से नहीं।", "किसी से बात करा दीजिए",
            "मुझे मशीन से बात नहीं करनी", "ऑपरेटर से बात कराइए", "किसी आदमी से मिलवा दीजिए", "फ़ोन किसी इंसान को दीजिए"]
    OTHER = ["where is the reception", "my son is a nurse", "staff se baat nahi karni, bas timing batao",
             "I don't need to talk to anyone, just tell me the timings", "please don't transfer me to a person",
             "Can someone come with me?", "transfer my appointment to someone else", "get me an appointment with someone good",
             "I need a person to push the wheelchair", "Is the MRI machine working?", "क्या एमआरआई मशीन नहीं है?",
             "x ray machine nahi chal rahi kya", "क्या यह टेस्ट मशीन से नहीं होता?", "maine kal kisi se baat ki thi",
             "मुझे डॉक्टर से बात करनी है", "I want to speak to Dr Shah", "kisi se baat nahi karni", "स्टाफ से बात नहीं करनी है",
             "staff se baat karne ki zaroorat nahi", "is somebody at the pharmacy now", "how many staff work here",
             "I spoke to someone yesterday about the report", "are you a machine", "do I need a personal doctor"]

    def test_asking_for_a_person_in_any_wording(self):
        for text in self.ASKS:
            with self.subTest(text=text):
                self.assertTrue(safety.wants_a_person(surface(text)))
                # A request with other words in it goes to the model's screen first, and staff are the fallback.
                self.assertIn(handoff_reason(text), ("Caller requested staff", None))

    def test_other_mentions_of_people_and_machines(self):
        for text in self.OTHER:
            with self.subTest(text=text):
                self.assertFalse(safety.wants_a_person(surface(text)))

    def test_a_warning_still_comes_first(self):
        self.assertEqual(handoff_reason("I don't want to talk to a machine, my father is unresponsive"), URGENT)

    def test_only_a_bare_request_can_later_be_taken_back(self):
        for text in ("Can I talk to a real person please", "staff", "kisi insaan se baat karao", "मुझे स्टाफ से बात करनी है"):
            self.assertTrue(safety.plain_request(surface(text)), text)
        for text in ("my arm feels weird, get me a human", "I have fever, connect me to a nurse", "मुझे बुखार है स्टाफ से बात कराओ", ""):
            self.assertFalse(safety.plain_request(surface(text)), text)


if __name__ == "__main__":
    unittest.main()
