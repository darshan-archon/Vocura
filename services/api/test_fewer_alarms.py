"""The two exceptions of fewer_alarms.py: what they answer, and above all what they must never swallow. Invented details."""
import ast
import unittest
from pathlib import Path
from unittest.mock import patch

import fewer_alarms
import main
from test_real_calls import RealCallCase
from test_urgent_words import URGENT, WARNINGS, heard

PLACE = {
    "en-IN": """Are the outpatient clinics, pharmacy and emergency services open on national holidays?
Is the emergency department open on Sundays?
Where is the emergency department?
Which floor is the emergency ward on?
What are the emergency department timings?
Is the emergency room open 24/7?
Can you tell me where the emergency department is?
emergency department kahan hai?
kya emergency ward Sunday ko khula rehta hai
emergency services 24 ghante khuli rehti hain kya
Emergency department ka time kya hai""".split("\n"),
    "hi-IN": """क्या इमरजेंसी विभाग रविवार को खुला रहता है?
इमरजेंसी विभाग कहाँ है?
राष्ट्रीय छुट्टी पर आपातकालीन सेवा खुली रहती है क्या?
इमरजेंसी वार्ड किस फ्लोर पर है
आपातकालीन विभाग का समय क्या है?
क्या ओपीडी फार्मेसी और इमरजेंसी सेवा छुट्टी के दिन खुली रहती है""".split("\n")}
# Help is asked for, someone is going there, or nobody can tell: the alert stays.
ALERT = """Emergency!|emergency|Where is the emergency?|Is the emergency department open?|Is the emergency room open now?
Are emergency services open tonight?|How do I get to the emergency room quickly?|I need the emergency department
Take me to emergency|Where is the emergency department, my father collapsed|Where is the emergency department. He fell.
Is the emergency department open for chest pain?|Send emergency services|emergency department please
Where is the emergency department we are coming|Where is the emergency department I can't breathe
Farther outpatient clinics pharmacy and emergency services open on national of learnings.
What time does the emergency department open, my son is bleeding|this is an emergency where is the emergency department
इमरजेंसी है|इमरजेंसी विभाग कहाँ है जल्दी|मुझे इमरजेंसी विभाग जाना है|इमरजेंसी विभाग कहाँ है पापा बेहोश हो गए
आपातकालीन विभाग कहाँ है सीने में दर्द है|इमरजेंसी विभाग अभी खुला है क्या
emergency department kahan hai jaldi batao|emergency ward kahan hai papa gir gaye|emergency hai|emergency mein jaana hai kahan hai"""
ALERT = [text.strip() for line in ALERT.split("\n") for text in line.split("|")]
EVERY = [text for texts in PLACE.values() for text in texts]

PLAIN = {  # planned admission and a sample at home: topic -> sentences
    "admission": """I need admission for surgery|I need to be admitted for an operation|How do I get admission for a planned surgery?
I want to get admitted for my surgery|surgery ke liye admission chahiye|operation ke liye bharti kaise hote hain|मुझे सर्जरी के लिए भर्ती होना है|ऑपरेशन के लिए भर्ती कैसे होते हैं?""",
    "home_collection": """Can you collect a blood sample at home?|Can you take a blood sample from my house|Do you have home blood sample collection?|Is home blood collection available?
ghar se khoon ka sample le sakte hain kya|kya ghar par blood test ho sakta hai|क्या घर से खून का सैंपल ले सकते हैं?|खून की जाँच घर पर हो सकती है क्या|क्या आप घर आकर ब्लड सैंपल लेते हैं"""}
PLAIN = {topic: [text.strip() for text in texts.replace("\n", "|").split("|")] for topic, texts in PLAIN.items()}
NOT_PLAIN = """I need admission|I need urgent admission for surgery|I need admission for surgery now|I need admission for surgery today|I need emergency surgery
My father needs admission for surgery|I need admission for surgery, he is bleeding|I need admission after surgery|I had surgery and need admission|I need admission for surgery. It hurts.
my surgery wound is bleeding|Can you collect a blood sample at home, I feel faint|I am bleeding at home|there is blood at home|he lost blood at home
Can you take a blood sample at home now|mujhe abhi surgery ke liye admission chahiye|surgery ke baad khoon aa raha hai|ghar par khoon nikal raha hai|ghar se khoon ka sample jaldi le lo
मुझे तुरंत सर्जरी के लिए भर्ती होना है|पापा को सर्जरी के लिए भर्ती होना है|सर्जरी के बाद खून आ रहा है|घर पर खून बह रहा है|घर में खून ही खून है|खून बह रहा है घर से सैंपल ले सकते हैं|मुझे भर्ती होना है
I don't need admission for surgery|मुझे सर्जरी के लिए भर्ती नहीं होना है"""
NOT_PLAIN = [text.strip() for text in NOT_PLAIN.replace("\n", "|").split("|")]


class PlainServiceTests(unittest.TestCase):
    def test_the_whole_request_fits(self):
        for topic, texts in PLAIN.items():
            for text in texts:
                with self.subTest(text):
                    self.assertEqual(fewer_alarms.plain_service(text), [topic])

    def test_anything_else_does_not(self):
        for text in NOT_PLAIN:
            with self.subTest(text):
                self.assertEqual(fewer_alarms.plain_service(text), [])

    def test_no_warning_beside_it_is_swallowed(self):
        for warning in (text for texts in WARNINGS.values() for text in texts):
            for plain in (text for texts in PLAIN.values() for text in texts):
                for both in (f"{plain} {warning}", f"{warning} {plain}", f"{warning}, {plain}", f"{plain} और {warning}", f"{plain} and {warning}"):
                    self.assertFalse(fewer_alarms.plain_service(both), both)

    def test_no_urgent_sentence_of_the_other_tests_fits(self):
        """Only sentences that other tests already use as questions about these two services may fit."""
        for path in Path(__file__).parent.glob("test_*.py"):
            if path.name in ("test_fewer_alarms.py", "test_services_guide.py", "test_wordings.py"):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    for text in node.value.replace("\n", "|").split("|"):
                        self.assertFalse(fewer_alarms.plain_service(text), f"{path.name}: {text}")


class ClosedTests(unittest.TestCase):
    def test_the_whole_question_fits(self):
        for text in EVERY:
            with self.subTest(text):
                self.assertEqual(fewer_alarms.about_the_place(text)[-1], fewer_alarms.TOPIC)

    def test_anything_else_does_not(self):
        for text in ALERT:
            with self.subTest(text):
                self.assertEqual(fewer_alarms.about_the_place(text), [])

    def test_no_warning_beside_it_is_swallowed(self):
        warnings = [text for texts in WARNINGS.values() for text in texts]
        for n, warning in enumerate(warnings):
            for place in EVERY:
                for both in (f"{place} {warning}", f"{warning} {place}", f"{warning}, {place}", f"{place} और {warning}", f"{place} and {warning}"):
                    self.assertFalse(fewer_alarms.about_the_place(both), both)
            place = EVERY[n % len(EVERY)]
            self.assertEqual(heard(f"{place} {warning}"), URGENT)  # and the usual rule still hears it

    def test_no_sentence_of_the_other_tests_is_an_exception(self):
        """Every sentence that any test of this folder says to the desk, the emergencies among them."""
        seen = 0
        for path in Path(__file__).parent.glob("test_*.py"):
            if path.name in ("test_fewer_alarms.py",):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) :
                    for text in node.value.replace("\n", "|").split("|"):
                        if text == "where is the emergency department":     # test_urgent_screen.py asks for the place, as here
                            continue
                        seen += 1
                        self.assertFalse(fewer_alarms.about_the_place(text), text)
                        if fewer_alarms.unclear_confirm(text):
                            self.assertIn("ठीक", text)
        self.assertGreater(seen, 5000)

    def test_only_the_misheard_confirmation(self):
        for text in ("हा कुछ ठीक करे", "कुछ ठीक करें", "हाँ, कुछ ठीक करें"):
            self.assertTrue(fewer_alarms.unclear_confirm(text), text)
        for text in ("कुछ ठीक नहीं है", "कुछ करो", "कुछ ठीक नहीं लग रहा", "ठीक करो", "पापा को कुछ ठीक करे", "कुछ ठीक करे दर्द है", "मदद करे", "हाँ"):
            self.assertFalse(fewer_alarms.unclear_confirm(text), text)


class OnACallTests(RealCallCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(fewer_alarms, "ON", True))

    def alerted(self):
        return self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()

    def test_it_is_answered_without_the_model(self):
        with patch.object(main, "booking_intent", side_effect=AssertionError("asked the model")):
            for language, texts in PLACE.items():
                for text in texts:
                    with self.subTest(text):
                        self.begin(language)
                        reply = self.say(text)
                        self.assertRegex(reply, "Block A|ब्लॉक ए")
                        self.assertIn("112", reply)
                        self.assertNotIn("पुष्टि नहीं हो सकी", reply)
                        self.assertIsNone(self.alerted())
                        self.finished()

    def test_the_plain_services_are_answered_without_an_alarm(self):
        with patch.object(main, "booking_intent", side_effect=AssertionError("asked the model")):
            for texts, want in ((PLAIN["admission"], "admission desk|भर्ती डेस्क|एडमिशन"), (PLAIN["home_collection"], "10 kilomet|10 किलो")):
                for text in texts:
                    with self.subTest(text):
                        self.begin("hi-IN" if text[0] > "z" else "en-IN")
                        reply = self.say(text)
                        self.assertRegex(reply, want)
                        self.assertRegex(reply, "say emergency|इमरजेंसी कहिए")
                        self.assertIsNone(self.alerted())
                        self.finished()

    def test_beside_anything_else_the_usual_screen_decides(self):
        with patch.object(main, "booking_intent", return_value="staff"):
            for text in NOT_PLAIN:
                with self.subTest(text):
                    self.begin("hi-IN" if text[0] > "z" else "en-IN")
                    self.say(text)
                    self.assertIsNotNone(self.alerted())
                    self.finished()
            self.begin()
            self.say("What dosage should I take?")
            self.say("no")
            self.say("I need admission for surgery")
            self.assertIsNotNone(self.alerted())

    def test_the_question_of_the_real_call(self):
        self.begin()
        reply = self.say(PLACE["en-IN"][0])
        self.assertIn("Outpatient clinics are closed on national holidays. The pharmacy and emergency care stay open.", reply)

    def test_everything_else_still_alerts(self):
        for text in ALERT:
            with self.subTest(text):
                self.begin("hi-IN" if text[0] > "z" else "en-IN")
                self.assertRegex(self.say(text), "112")
                self.assertIsNotNone(self.alerted())
                self.finished()

    def test_a_warning_after_it_alerts(self):
        for text in ("My father has chest pain", "पापा बेहोश हो गए", "saans nahi aa rahi", "emergency"):
            with self.subTest(text):
                self.begin()
                self.say("Where is the emergency department?")
                self.say(text)
                self.assertEqual(self.alerted()[0], "Urgency or distress")
                self.finished()

    def test_what_was_said_before_counts(self):
        for before in ("What dosage should I take?", "blood"):  # a clinical question; a word that is asked about
            with self.subTest(before), patch.object(main, "booking_intent", return_value="staff"):
                self.begin()
                self.say(before)
                self.say("no")
                self.say("Where is the emergency department?")
                self.assertIsNotNone(self.alerted())
                self.finished()

    def test_a_question_that_cuts_in_alerts(self):
        self.begin()
        self.say("My father is")
        self.say("Where is the emergency department?", interrupted=True)
        self.assertEqual(self.alerted()[0], "Urgency or distress")

    def test_a_booking_goes_on_and_keeps_its_day(self):
        self.eyes()
        self.say("the earliest")
        offered = self.offered()
        reply = self.say("Is the emergency department open on Sundays?")
        self.assertIn("Say yes confirm to book", reply)
        self.assertEqual(self.offered(), offered)
        self.assertEqual(self.made(), [])

    def test_the_misheard_confirmation_books_nothing_and_alerts_nobody(self):
        self.eyes()
        self.say("the earliest")
        offered = self.offered()
        with patch.object(main, "booking_intent", return_value="staff"):
            reply = self.say("हा कुछ ठीक करे")
            self.assertIsNone(self.alerted())
            self.assertEqual((self.made(), self.offered()), ([], offered))
            self.assertRegex(reply, "Say yes confirm to book|पुष्टि")
            self.say("हा कुछ ठीक करे")  # a second time the usual screen decides
            self.assertEqual(self.alerted()[0], "Urgency or distress")
        self.assertEqual(self.made(), [])

    def test_after_the_misheard_one_a_clear_yes_books(self):
        self.eyes()
        self.say("the earliest")
        self.say("हा कुछ ठीक करे")
        self.assertEqual(self.made(), [])
        self.say("हाँ पुष्टि करें")
        self.assertEqual(len(self.made()), 1)

    def test_without_an_offer_it_is_screened_as_before(self):
        self.begin("hi-IN")
        with patch.object(main, "booking_intent", return_value="staff"):
            self.say("हा कुछ ठीक करे")
        self.assertIsNotNone(self.alerted())

    def test_switched_off_everything_is_as_before(self):
        with patch.object(fewer_alarms, "ON", False):
            for text in EVERY:
                with self.subTest(text):
                    self.begin("hi-IN" if text[0] > "z" else "en-IN")
                    self.say(text)
                    self.assertIsNotNone(self.alerted())
                    self.finished()
