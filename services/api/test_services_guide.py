"""Everyday questions about the hospital (HOSP-GUIDE-SERVICES), answered from the approved text in English and Hindi."""
import json
import re
import unittest
from pathlib import Path

import dialogue_tools
from speech_rules import surface
from test_real_calls import RealCallCase

ASKED = {  # topic -> questions in English, romanized Hindi and Hindi
    "wifi": ("Do you have WiFi?", "WiFi ka password kya hai?", "क्या यहाँ वाई-फ़ाई है?"),
    "help_desk": ("Where is the help desk?", "Help desk kahan hai?", "हेल्प डेस्क कहाँ है?"),
    "lost_property": ("I left behind my umbrella, where do I ask?", "Mera bag kho gaya hai", "मेरा बैग खो गया है, कहाँ पूछूँ?"),
    "luggage": ("Can I leave my bags somewhere?", "Saman kahan rakh sakte hain?", "सामान कहाँ रख सकते हैं?"),
    "phone_charging": ("Is there a charging point?", "Phone charge kahan karein?", "फ़ोन चार्ज कहाँ करें?"),
    "baby_room": ("Is there a baby feeding room?", "Baby care room kahan hai?", "दूध पिलाने की जगह है क्या?"),
    "lab_hours": ("When does the laboratory open?", "Lab kab khulta hai?", "लैब कब खुलती है?"),
    "home_collection": ("Do you do home sample collection?", "Ghar se sample lete hain kya?", "क्या घर से सैंपल लेते हैं?"),
    "imaging": ("Where do I go for an ultrasound?", "X-ray kahan hota hai?", "अल्ट्रासाउंड कहाँ होता है?"),
    "blood_bank": ("Where is the blood bank?", "Blood bank kahan hai?", "ब्लड बैंक कहाँ है?"),
    "vaccination": ("When is the vaccination clinic?", "Vaccination clinic kab khulta hai?", "टीकाकरण कब होता है?"),
    "health_checkup": ("Do you have health checkup packages?", "Health checkup package hai kya?", "क्या हेल्थ चेकअप पैकेज है?"),
    "room_types": ("Do you have private rooms?", "Private room milega kya?", "क्या प्राइवेट कमरा मिलेगा?"),
    "admission": ("What is the admission process?", "Admission desk kahan hai?", "भर्ती डेस्क कहाँ है?"),
    "attendant_stay": ("Can my wife stay overnight?", "Kya main raat ko ruk sakta hoon?", "क्या मैं रात को रुक सकता हूँ?"),
    "discharge": ("How long does discharge take?", "Discharge process kya hai?", "डिस्चार्ज में कितना समय लगता है?"),
    "refunds": ("How do I get a refund?", "Paise wapas kaise milenge?", "पैसे वापस कैसे मिलेंगे?"),
    "duplicate_receipt": ("Can I get a copy of my receipt?", "Duplicate receipt milegi kya?", "रसीद की कॉपी मिलेगी क्या?"),
    "government_schemes": ("Do you accept Ayushman cards?", "Sarkari yojana chalti hai kya?", "क्या आयुष्मान कार्ड चलता है?"),
    "records_copy": ("How do I get a copy of my medical records?", "Records office kahan hai?", "मेडिकल रिकॉर्ड की कॉपी कैसे मिलेगी?"),
    "medical_certificate": ("Can I get a medical certificate?", "Medical certificate milega kya?", "क्या मेडिकल सर्टिफिकेट मिलेगा?"),
    "feedback": ("How can I make a complaint?", "Shikayat kahan karein?", "शिकायत कहाँ करें?"),
    "online_consultation": ("Do you offer video consultations?", "Online consultation hota hai kya?", "क्या ऑनलाइन परामर्श होता है?"),
    "walk_in": ("Can I come without an appointment?", "Bina appointment ke aa sakte hain?", "क्या बिना अपॉइंटमेंट आ सकते हैं?"),
    "late_arrival": ("What if I am running late?", "Agar late ho jaye to?", "अगर देर हो जाए तो क्या होगा?"),
    "missed_visit": ("What happens if I miss my appointment?", "Appointment miss ho jaye to?", "अपॉइंटमेंट छूट जाए तो क्या होगा?"),
    "queue": ("How long will I have to wait?", "Kitna wait karna padega?", "कितना इंतज़ार करना पड़ेगा?"),
    "public_holidays": ("Are you open on Diwali?", "Public holiday par khula hai kya?", "क्या राष्ट्रीय छुट्टी पर ओपीडी खुली है?"),
    "medicine_refill": ("I need a medicine refill", "Dawai ka refill chahiye", "मुझे दवा की रिफिल चाहिए"),
    "smoking": ("Is there a smoking area?", "Smoking allowed hai kya?", "क्या धूम्रपान की जगह है?"),
    "photography": ("Can I take photos in the ward?", "Kya photography kar sakte hain?", "क्या फोटो ले सकते हैं?"),
}
GUIDE = {lang: next(d for d in json.loads(Path(f"knowledge/hospital-guide-{lang}.json").read_text(encoding="utf8"))["documents"]
                    if d["document_id"] == f"HOSP-GUIDE-SERVICES-{lang}") for lang in ("en", "hi")}
PASSAGE = {(lang, s["fact_key"]): s["passage"] for lang, doc in GUIDE.items() for s in doc["sections"]}
NOT_ASKED = """I need an eye appointment | book a visit for my mother on Thursday | she cannot walk |
    I need an X-ray of my chest, it hurts | my report is late | take my number | I am a new patient | cancel my appointment |
    I am not well | I have lost a lot of blood | my baby is not feeding | can I come on Monday | I can't come on Monday | she was discharged yesterday |
    I smoke ten a day | please wait | I have a late meeting, evening is better | where can I find a parking attendant |
    is there a mobile charge for paying online | मुझे देर शाम का समय चाहिए | later please"""


class TopicTests(unittest.TestCase):
    def test_both_languages_have_every_topic_once(self):
        for doc in GUIDE.values():
            self.assertEqual(sorted(s["fact_key"] for s in doc["sections"]), sorted([*ASKED, "emergency_department"]))  # that page: test_fewer_alarms.py
        self.assertEqual(set(ASKED), dialogue_tools.SERVICES)

    def test_the_same_figures_in_both_languages(self):
        for key in ASKED:
            self.assertEqual(re.findall(r"\d{2,}", PASSAGE["hi", key]) and sorted(re.findall(r"\d{2,}", PASSAGE["hi", key])),
                             [n for n in sorted(re.findall(r"\d{2,}", PASSAGE["en", key])) if n in PASSAGE["hi", key]])

    def test_the_words_find_the_topic(self):
        for key, questions in ASKED.items():
            for text in questions:
                with self.subTest(text):
                    self.assertEqual(dialogue_tools.mentions(text), [key])

    def test_other_sentences_are_left_alone(self):
        for text in NOT_ASKED.split("|"):
            with self.subTest(text.strip()):
                self.assertFalse(set(dialogue_tools.mentions(text)) & dialogue_tools.SERVICES)

    def test_a_price_or_time_we_do_not_have_is_not_covered_up(self):
        for text, key, want in (("How much is a baby care room?", "baby_room", True), ("Is the WiFi free?", "wifi", False),
                                ("What are the smoking area timings?", "smoking", True), ("How much are X-ray timings?", "imaging", True)):
            self.assertEqual(dialogue_tools.unsupported(surface(text), [key]), want, text)


class ServicesGuideTests(RealCallCase):
    def test_heard_on_a_call_and_the_booking_goes_on(self):
        self.eyes()
        self.say("the earliest")
        for key in ("wifi", "home_collection", "late_arrival", "public_holidays"):
            with self.subTest(key):
                self.assertIn(PASSAGE["en", key], self.say(ASKED[key][0]))
                self.assertEqual(self.made(), [])

    def test_a_question_about_the_offer_does_not_count_as_a_yes(self):
        for text, key in (("How do I get a refund?", "refunds"),
                          ("Can I walk in without an appointment?", "walk_in")):
            with self.subTest(text):
                before = len(self.made())
                self.eyes()
                offer = self.say("the earliest")
                held = self.offered()[1]
                self.assertIn("Say yes confirm", offer)
                self.assertIn(PASSAGE["en", key], self.say(text))
                self.assertEqual(len(self.made()), before)
                self.say("yes confirm")
                self.assertIn(self.offered()[1], (held, None))  # nothing but the time that was read out
                self.assertLessEqual(len(self.made()), before + 1)

    def test_heard_in_hindi(self):
        self.begin(language="hi-IN")
        for key in ("wifi", "imaging", "walk_in", "refunds"):
            with self.subTest(key):
                self.assertIn(PASSAGE["hi", key], self.say(ASKED[key][2]))
