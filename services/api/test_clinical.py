from unittest.mock import patch
from uuid import uuid4

from check_routing import cases
from routing import handoff_reason
from test_audit import kinds
from test_escalation import ReceptionApiCase

DEFLECTION_HI = "मैं फ़ोन पर चिकित्सा सलाह नहीं दे सकती, लेकिन मैंने हमारे क्लिनिकल स्टाफ से आपकी मदद करने को कहा है। आपात स्थिति हो तो 112 पर कॉल करें।"
DEFLECTION = "I can't give medical advice over the phone, but I've asked our clinical staff to help you. If it is an emergency, call 112."
CLINICAL = "Clinical question for staff"
ASKS = {
    "en-IN": ["What does my report mean?", "Which tablet should I take for my headache?", "Should I double my dose?", "What do I have?",
              "Is this serious?", "Should I stop taking my tablets?", "Can I take paracetamol with food?", "Is my scan normal?",
              "Does the guide say what to take for a cold?", "What does the guide say about which medicine to take?",
              "Does the hospital guide explain what my report means?",
              "Can I take paracetamol with me before the visit, is it safe?", "Which medicine should I take, I will bring the report?",
              "Which medicine should I take with food, I will bring it to the visit?", "Which tablet should I take with me?",
              "Should I carry on taking my tablets?", "kaun si dawa leni chahiye", "meri report ka matlab kya hai"],
    "hi-IN": ["रिपोर्ट का मतलब क्या है?", "कौन सी दवा लेनी चाहिए?", "क्या यह गंभीर है?", "क्या गाइड में बताया है कि बुखार में कौन सी दवा लें?",
              "मुझे क्या बीमारी है?", "दवा बंद कर दूं क्या?"],
}


class ClinicalDeflectionTests(ReceptionApiCase):
    def new_call(self, language):
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call, language))

    def test_clinical_questions_hear_the_approved_deflection_in_both_languages(self):
        for language, phrases in ASKS.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase), patch("main.answer_question") as guide, patch("knowledge.httpx.post") as model:
                    self.new_call(language)
                    reply = self.turn(phrase)
                    guide.assert_not_called()
                    model.assert_not_called()
                    if language == "en-IN":
                        self.assertEqual(reply, DEFLECTION)
                    else:
                        self.assertEqual(reply, DEFLECTION_HI)
                    self.assertEqual(self.db.execute("SELECT reason,summary<>'' FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), (CLINICAL, True))
                    self.assertEqual(self.db.execute("SELECT paused FROM calls WHERE id=%s", (self.call,)).fetchone(), (True,))
                    self.assertEqual([k for k, _ in kinds(self.db, self.call) if k.startswith(("handoff.requested", "knowledge."))],
                                     ["handoff.requested"])
                    self.assertEqual(self.packet()["reason"], CLINICAL)
                    self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
                    self.assertEqual(self.db.execute("SELECT count(*) FROM answer_sources WHERE call_id=%s", (self.call,)).fetchone(), (0,))

    def test_deflection_does_not_confirm_a_pending_offer(self):
        self.offer()
        self.assertEqual(self.turn("Which tablet should I take?"), DEFLECTION)
        self.assertEqual(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone(), (None,))
        self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_urgent_and_staff_requests_keep_their_own_wording(self):
        self.assertIn("I have requested a staff member", self.turn("My chest pain is bad, which tablet should I take?"))
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), ("Urgency or distress",))
        self.new_call("en-IN")
        self.assertIn("I have requested a staff member", self.turn("Ask a nurse what my report means"))
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), ("Caller requested staff",))

    def test_administrative_questions_are_not_deflected(self):
        for language, phrase in (("en-IN", "How long does the appointment take?"), ("en-IN", "What do I have to bring?"),
                                 ("en-IN", "What should I take to the appointment?"), ("hi-IN", "मुझे क्या लाना है"),
                                 ("en-IN", "Which medicines should I bring?"), ("en-IN", "Which medicines should I bring to the appointment?"),
                                 ("en-IN", "What should I take for ID proof?"),
                                 ("en-IN", "What to take for the registration?")):
            with self.subTest(phrase=phrase), patch("main.answer_question", return_value="guide passage") as guide:
                self.new_call(language)
                self.turn(phrase)
                guide.assert_called()
                self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_report_status_is_a_record_status_question_not_clinical(self):
        for language, phrase in (("en-IN", "Is my lab report ready?"), ("en-IN", "Where is my report?"), ("hi-IN", "मेरी रिपोर्ट कहां है?")):
            with self.subTest(phrase=phrase), patch("main.answer_question") as guide:
                self.new_call(language)
                reply = self.turn(phrase)
                guide.assert_not_called()
                self.assertNotIn("medical advice", reply)
                self.assertNotIn("चिकित्सकीय सलाह", reply)
                self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_status_and_carry_questions_are_not_deflected(self):
        for language, phrase in (("en-IN", "Should I have my medicines with me at the visit?"), ("hi-IN", "मेरी बुकिंग का क्या हुआ है"),
                                 ("hi-IN", "मेरे कॉलबैक का क्या हुआ है"), ("hi-IN", "मेरी अपॉइंटमेंट का क्या हुआ है")):
            with self.subTest(phrase=phrase), patch("main.answer_question", return_value="guide passage"):
                self.new_call(language)
                self.assertNotIn("medical advice", self.turn(phrase))
                self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_router_fixtures_hold(self):
        for expected, phrases in cases.items():
            for phrase in phrases:
                self.assertEqual(handoff_reason(phrase), expected, phrase)
