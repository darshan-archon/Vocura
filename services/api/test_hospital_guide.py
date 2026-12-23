"""Measure first-ranked PostgreSQL evidence through the turn API using a controlled selector."""
import os
from contextlib import nullcontext
from unittest.mock import patch
from uuid import uuid4

from knowledge import seed_knowledge
from main import booking_intent
from test_escalation import ReceptionApiCase
from test_knowledge import Model


# Three independent phrasings per category. The expected key is never sent to the selector.
PROBES = [
    ("registration_policy", "Do returning patients need another registration?", "क्या दोबारा पंजीकरण जरूरी है?", "Dobara registration karna padega kya?"),
    ("department_eye", "When does the ophthalmology clinic open?", "नेत्र विभाग कब खुलता है?", "Aankh ka clinic kab khulta hai?"),
    ("doctor_shah", "Who specializes in ophthalmology?", "नेत्र रोग विशेषज्ञ कौन हैं?", "Aankhon ke specialist kaun hain?"),
    ("report_collection", "How does report collection work?", "रिपोर्ट लेने की प्रक्रिया क्या है?", "Report collection ka process kya hai?"),
    ("followup_papers", "Which papers are needed for a followup visit?", "फॉलो अप के लिए कौन से कागज़ लाऊँ?", "Followup ke liye kaunse kagaz laun?"),
    ("accessibility", "Is there a wheelchair ramp?", "व्हीलचेयर के लिए रैंप कहाँ है?", "Wheelchair ka raasta kidhar hai?"),
]


class HospitalGuideTests(ReceptionApiCase):
    def test_first_ranked_passage_across_languages(self):
        for key, english, hindi, hinglish in PROBES:
            for question, language in [(english,"en-IN"), (hindi,"hi-IN"), (hinglish,"hi-IN")]:
                with self.subTest(question=question):
                    self.call = uuid4()
                    self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call,language))
                    live = os.getenv("VOCURA_TEST_LIVE_QWEN") == "1"
                    selector = nullcontext() if live else patch("knowledge.httpx.post", side_effect=Model())
                    classifier = patch("main.booking_intent", booking_intent) if live else nullcontext()
                    with selector, classifier:
                        self.turn(question)
                    source = self.db.execute("""SELECT s.fact_key,s.lang FROM answer_sources a JOIN knowledge_sections s
                        USING(doc_id,version,heading) WHERE a.call_id=%s""", (self.call,)).fetchone()
                    self.assertEqual(source, (key,language[:2]))

    def test_public_information_is_screened_once_then_answered_from_the_guide(self):
        with patch("knowledge.httpx.post", side_effect=Model()):
            for phrase in ("Aankh ka clinic kab khulta hai?", "Which doctors specialize in ophthalmology?",
                           "क्या फिर से पंजीकरण जरूरी है?", "Where can I park?"):
                before = self.intent.call_count
                self.turn(phrase)
                self.assertEqual(self.intent.call_count, before + 1, phrase)    # the safety screen, once
        self.intent.reset_mock()
        self.intent.return_value = "staff"
        with patch("main.answer_question") as guide:
            self.turn("Which doctors specialize in ophthalmology? My eyes are unusually blurry")
            self.intent.assert_called_once()
            guide.assert_not_called()

    def test_selector_normalizes_roman_hindi_without_removing_unknown_words(self):
        from knowledge import selection_question
        text = "Netra vibhag kab khulta hai aur biopsy?"
        self.assertEqual(selection_question(text, "hi"), text)
        self.assertEqual(selection_question("Netra vibhag kab khulta hai?", "hi"), "नेत्र विभाग कब खुलता है?")
        self.assertEqual(selection_question(text, "en"), text)
        self.assertEqual(selection_question("Where is registration?", "hi"), "Where is registration?")

    def test_mixed_request_keeps_protected_billing_and_urgent_interrupt_out_of_guide(self):
        with patch("main.answer_question") as guide:
            self.assertIn("patient number", self.turn("Where is parking and what is my bill status?"))
            self.assertIn("urgent help", self.turn("Report collection ka process kya hai but saans nahi aa rahi"))
            guide.assert_not_called()

    def test_paraphrased_questions_reach_expected_evidence(self):
        # Separate probes of the five passages offered to the model, including less formal requests.
        cases = [
            ("en-IN","When can visitors come in?", "visiting_hours"),
            ("hi-IN","परिवार के मिलने का समय क्या है?", "visiting_hours"),
            ("hi-IN","Gaadi kidhar khadi karun?", "parking"),
            ("en-IN","Where can I fill my water bottle?", "facilities"),
            ("hi-IN","पानी और शौचालय किस मंजिल पर हैं?", "facilities"),
            ("hi-IN","Pani kahan milega?", "facilities"),
            ("en-IN","How do I reschedule an appointment?", "cancellation_policy"),
            ("en-IN","Where do I go to pay a bill?", "billing_process"),
            ("hi-IN","भुगतान कहां करना है?", "billing_process"),
            ("hi-IN","Report lene ka tareeka kya hai?", "report_collection"),
            ("hi-IN","Report लेने का तरीका क्या है?", "report_collection"),
            ("hi-IN","रिपोर्ट लेने का तरीका क्या है?", "report_collection"),
            ("hi-IN","Rao ka specialization kya hai?", "doctor_rao"),
            ("en-IN","What should I carry for a referral?", "referral_papers"),
        ]
        for language,question,key in cases:
            with self.subTest(question=question):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call,language))
                heading, = self.db.execute("""SELECT heading FROM knowledge_sections
                    WHERE lang=%s AND fact_key=%s AND version=3""", (language[:2],key)).fetchone()
                selector = Model(heading)
                with patch("knowledge.httpx.post", side_effect=selector):
                    reply = self.turn(question)
                # The answer is the approved passage; the section it came from is recorded for the staff console.
                self.assertEqual(self.db.execute("SELECT heading FROM answer_sources WHERE call_id=%s", (self.call,)).fetchone(), (heading,))
                self.assertIn(reply, [row["passage"] for row in selector.evidence[-1]])
                self.assertIn(heading,[row["section"] for row in selector.evidence[-1]])

    def test_language_choice_is_independent_of_script_and_common_misspellings(self):
        for language, question, fragment in [
            ("en-IN", "व्हीलचेयर के लिए रैंप कहाँ है?", "wheelchair ramp"),
            ("hi-IN", "Where is visitor parkiing?", "विज़िटर पार्किंग"),
            ("en-IN", "Cancelation policy kya hai?", "cancel or reschedule"),
        ]:
            with self.subTest(question=question):
                self.call = uuid4()
                self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call,language))
                with patch("knowledge.httpx.post", side_effect=Model()):
                    self.assertIn(fragment,self.turn(question))

    def test_polite_facility_question_does_not_consume_a_verification_attempt(self):
        self.turn("Check my appointment")
        with patch("knowledge.httpx.post", side_effect=Model()):
            reply = self.turn("Could you tell me where the wheelchair ramp is?")
        self.assertIn("wheelchair ramp",reply)
        self.assertEqual(self.db.execute("SELECT failures,access_id FROM return_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), (0,None))

    def test_facility_question_avoids_false_urgency_but_mixed_distress_interrupts(self):
        self.intent.return_value = "other"      # the fixed distress rules leave this alone, and so does the screen
        with patch("knowledge.httpx.post",side_effect=Model()):
            self.assertIn("wheelchair ramp", self.turn("Wheelchair ka raasta kidhar hai?"))
        self.assertIn("urgent help", self.turn("Wheelchair ka raasta kidhar hai? I have chest pain"))

    def test_general_preparation_does_not_assume_a_visit_type(self):
        for phrase in ("What should I bring?", "What should I bring to the visit?"):
            with self.subTest(phrase=phrase):
                model = Model("What to bring")
                with patch("knowledge.httpx.post",side_effect=model):
                    self.assertIn("photo ID", self.turn(phrase))
                headings = {row["section"] for row in model.evidence[-1]}
                self.assertFalse({"Referral paperwork","Follow-up paperwork"} & headings)

    def test_followup_paperwork_excludes_generic_document_list(self):
        model = Model()
        with patch("knowledge.httpx.post",side_effect=model):
            self.assertIn("previous visit summary",self.turn("Which papers are needed for a followup visit?"))
        if model.evidence:   # the unified engine reads the exact fact itself, without the passage model
            self.assertNotIn("Documents to bring",[row["section"] for row in model.evidence[-1]])

    def test_public_billing_procedure_during_verification(self):
        self.turn("Check my appointment")
        with patch("knowledge.httpx.post", side_effect=Model()):
            self.assertIn("billing counter", self.turn("How does the billing process work?"))
        self.assertEqual(self.db.execute("SELECT failures,access_id FROM return_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), (0,None))


class GuideUpgradeTests(ReceptionApiCase):
    def test_upgrade_retains_history_and_respects_staff_owned_versions(self):
        doc = "HOSP-GUIDE-DEPARTMENT-hi"
        with self.db.transaction(force_rollback=True):
            self.db.execute("DELETE FROM knowledge_sections WHERE doc_id=%s AND version=3", (doc,))
            self.db.execute("""INSERT INTO knowledge_sections(doc_id,version,heading,title,status,search_terms,passage)
                VALUES (%s,1,'Legacy','Demo','approved_demo','parking','Historical text')""", (doc,))
            seed_knowledge(self.db)
            self.assertEqual(self.db.execute("SELECT passage FROM knowledge_sections WHERE doc_id=%s AND version=1",
                                             (doc,)).fetchone(), ("Historical text",))
            self.assertTrue(self.db.execute("SELECT 1 FROM knowledge_sections WHERE doc_id=%s AND version=3", (doc,)).fetchone())
            self.db.execute("DELETE FROM knowledge_sections WHERE doc_id=%s AND version=3", (doc,))
            self.db.execute("UPDATE knowledge_sections SET status='withdrawn' WHERE doc_id=%s", (doc,))
            seed_knowledge(self.db)
            self.assertEqual(self.db.execute("SELECT version,status FROM knowledge_sections WHERE doc_id=%s",
                                             (doc,)).fetchall(), [(1,"withdrawn")])
