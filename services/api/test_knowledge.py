import json
import os
import random
import re
import string
from unittest.mock import patch
from uuid import uuid4

import httpx

from knowledge import seed_knowledge
from test_audit import kinds
from test_escalation import ReceptionApiCase

SUP = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
CASES = [  # category, English question, English heading, Hindi question, Hindi heading, English fragment, Hindi fragment
    ("POLICY", "What is the cancellation policy?", "Cancel or reschedule",
     "अपॉइंटमेंट रद्द कैसे करें?", "अपॉइंटमेंट रद्द करना या बदलना", "by phone after the hospital verifies", "फोन पर अपॉइंटमेंट रद्द"),
    ("POLICY", "Can someone else call for me?", "Someone calling for the patient",
     "क्या मेरी ओर से कोई और कॉल कर सकता है?", "मरीज की ओर से कॉल", "recorded the patient's consent", "सहमति दर्ज"),
    ("DEPARTMENT", "Where is the eye clinic?", "Eye clinic",
     "नेत्र क्लिनिक कहाँ है?", "नेत्र क्लिनिक", "Eye clinic is open Monday to Friday", "नेत्र क्लिनिक सोमवार से शुक्रवार"),
    ("DOCTOR", "Which doctor is in the eye clinic?", "Dr Shah",
     "नेत्र क्लिनिक में कौन सा डॉक्टर है?", "डॉ शाह", "Dr Shah sees patients in the Eye clinic", "डॉ शाह नेत्र क्लिनिक"),
    ("DOCTOR", "Who is Dr Rao?", "Dr Rao",
     "डॉ राव कौन हैं?", "डॉ राव", "Dr Rao sees patients in the General medicine clinic", "डॉ राव जनरल मेडिसिन"),
    ("PROCEDURE", "How do I register as a new patient?", "New patient registration",
     "नए मरीज का पंजीकरण कैसे होता है?", "नए मरीज का पंजीकरण", "New patients can register during this call", "नए मरीज इस कॉल के दौरान"),
    ("PROCEDURE", "Where do I check in?", "Check in",
     "चेक इन कहां करना है?", "चेक इन", "check in at the outpatient reception desk in the main lobby", "चेक इन करें"),
    ("PREPARATION", "What documents should I bring?", "Documents to bring",
     "मुझे कौन से दस्तावेज लाने हैं?", "साथ लाने के दस्तावेज", "Bring a photo ID and your appointment confirmation", "फोटो पहचान पत्र और अपॉइंटमेंट की पुष्टि"),
    ("FAQ", "Where is parking?", "Parking",
     "पार्किंग कहां है?", "पार्किंग", "Visitor parking is outside the main lobby", "विज़िटर पार्किंग"),
]


class Model:
    """Select the matching evidence ID, or abstain if the requested section is absent."""
    def __init__(self, heading=None):
        self.heading, self.evidence = heading, []

    def __call__(self, url, **kwargs):
        self.evidence.append(json.loads(kwargs["json"]["messages"][1]["content"])["evidence"])
        wanted = [e["id"] for e in self.evidence[-1] if self.heading in (None, e["section"])]
        answer = wanted[0] if wanted else 0
        return httpx.Response(200, json={"message": {"content": json.dumps(answer)}},
                              request=httpx.Request("POST", "http://model"))


class KnowledgeTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.word = "".join(random.choices(string.ascii_lowercase, k=12))  # topic nothing else in the shared schema mentions

    def new_call(self, language="en-IN"):
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call, language))

    def ask(self, text, heading=None, language="en-IN"):
        self.new_call(language)
        with patch("knowledge.httpx.post", side_effect=Model(heading)) as model:
            return self.turn(text), model

    def test_invalid_selection_cannot_supply_an_answer(self):
        for invalid in (True, -1, 6, "1", "invented", None, 1.0, {"answer": 1}, [1]):
            with self.subTest(invalid=invalid):
                self.new_call()
                reply = httpx.Response(200, json={"message":{"content":json.dumps(invalid)}},
                                       request=httpx.Request("POST","http://model"))
                with patch("knowledge.httpx.post",return_value=reply):
                    said = self.turn("Where is parking?")
                    self.assertRegex(said, r"could not verify|^Visitor parking is outside the main lobby\.")
                # unified: the exact approved fact is read by its key, so the invalid model selection is never used
                self.assertEqual(self.events()[0][0],
                                 "knowledge.answered" if said.startswith("Visitor parking") else "knowledge.abstained")

    def events(self):
        return [(k, d) for k, d in kinds(self.db, self.call)]

    def add(self, doc, version=1, heading=None, passage=None, lang="en", status="approved",
            effective="current_date", expiry="NULL", fact_key=None, terms=None):
        heading, passage, terms = heading or "Opening", passage or f"{self.word} is nine.", terms or self.word
        self.db.execute(f"""INSERT INTO knowledge_sections(doc_id,version,heading,title,status,search_terms,passage,
            lang,effective_date,expiry_date,fact_key,category) VALUES (%s,%s,%s,'Fixture guide',%s,%s,%s,%s,{effective},{expiry},%s,'faq')""",
            (doc, version, heading, status, terms, passage, lang, fact_key))

    def doc(self):
        return "FIX-" + uuid4().hex[:8]

    def test_every_category_answers_in_both_languages_with_audited_source(self):
        for category, en_q, en_head, hi_q, hi_head, en_part, hi_part in CASES:
            for language, question, heading, part, lang in (("en-IN", en_q, en_head, en_part, "en"), ("hi-IN", hi_q, hi_head, hi_part, "hi")):
                with self.subTest(category=category, language=language, question=question):
                    reply, model = self.ask(question, heading, language)
                    self.assertIn(part, reply)
                    self.assertNotIn("हिंदी भाषा में पुष्टि", reply)
                    ((kind, data),) = self.events()
                    self.assertEqual((kind, data["doc_id"], data["version"], data["heading"], data["lang"]),
                                     ("knowledge.answered", f"HOSP-GUIDE-{category}-{lang}", 3, heading, lang))
                    self.assertEqual(self.db.execute("SELECT doc_id,version FROM answer_sources WHERE call_id=%s", (self.call,)).fetchone(),
                                     (data["doc_id"], 3))
                    if language == "hi-IN":
                        self.assertNotIn("स्रोत", reply)  # the source is audited, not read aloud
                        self.assertIsNone(re.search(r"[A-Za-z]{3}", reply.replace("OPD", "")))
                    else:
                        self.assertNotIn("Source:", reply)  # the source is audited, not read aloud

    def test_callers_only_see_passages_in_their_own_language(self):
        for language, ascii_only in (("en-IN", True), ("hi-IN", False)):
            reply, model = self.ask("What documents should I bring?" if ascii_only else "मुझे क्या लाना है", None, language)
            passages = [e["passage"] for e in model.side_effect.evidence[0]]
            self.assertTrue(passages)
            for passage in passages:
                self.assertEqual(bool(re.search("[ऀ-ॿ]", passage)), not ascii_only)
        self.assertIn("फोटो पहचान पत्र", reply)

    def test_old_outpatient_guide_still_answers(self):
        reply, _ = self.ask("What should I bring to the visit?", "What to bring")
        self.assertIn("appointment confirmation and a photo ID", reply)
        self.assertEqual(self.events()[0][1]["doc_id"], "DEMO-OPD-001")

    def test_superseded_version_is_served_and_old_one_is_not(self):
        doc = self.doc()
        self.add(doc, 1, passage=f"{self.word} is nine.")
        guide = {"document_id": doc, "version": 2, "title": "Fixture guide", "sections": [
            {"heading": "Opening", "search_terms": self.word, "passage": f"{self.word} is ten."}]}
        self.client.post("/api/staff/guides", json=guide, auth=SUP).raise_for_status()
        reply, model = self.ask(f"What is {self.word}?")
        self.assertEqual(reply, f"{self.word} is ten.")
        self.assertNotIn("nine", json.dumps(model.side_effect.evidence))
        self.assertEqual(self.events()[0][1]["version"], 2)

    def test_withdrawn_newest_version_abstains_without_resurrecting_old_one(self):
        doc = self.doc()
        self.add(doc, 1, passage=f"{self.word} is nine.")
        self.client.post("/api/staff/guides", auth=SUP, json={"document_id": doc, "version": 2, "title": "Fixture guide", "sections": [
            {"heading": "Opening", "search_terms": self.word, "passage": f"{self.word} is ten."}]}).raise_for_status()
        self.client.post(f"/api/staff/guides/{doc}/2/withdraw", auth=SUP).raise_for_status()
        reply, model = self.ask(f"What is {self.word}?")
        self.assertIn("could not verify", reply)
        model.assert_not_called()
        self.assertEqual([k for k, _ in self.events()], ["knowledge.abstained"])

    def test_withdrawal_survives_restart_reseed_and_does_not_revive_older_version(self):
        self.client.post("/api/staff/guides", auth=SUP, json={"document_id": "HOSP-GUIDE-FAQ-en", "version": 4, "title": "Hospital Guide: FAQ",
            "sections": [{"heading": "Parking", "search_terms": "parking park car", "passage": "Parking is on level two."}]}).raise_for_status()
        self.client.post("/api/staff/guides/HOSP-GUIDE-FAQ-en/4/withdraw", auth=SUP).raise_for_status()
        self.addCleanup(self.db.execute, "DELETE FROM knowledge_sections WHERE doc_id='HOSP-GUIDE-FAQ-en' AND version=4")
        for _ in range(2):
            seed_knowledge(self.db)
        self.assertEqual(self.db.execute("SELECT status FROM knowledge_sections WHERE doc_id='HOSP-GUIDE-FAQ-en' AND heading='Parking' ORDER BY version").fetchall(),
                         [("approved_demo",), ("withdrawn",)])
        reply, model = self.ask("Where is parking?")
        self.assertRegex(reply, r"could not verify|couldn't confirm")
        self.assertNotIn("outside the main lobby", reply)   # a withdrawn fact is never spoken
        self.assertNotIn("outside the main lobby", json.dumps(model.side_effect.evidence))
        self.assertNotIn("level two", json.dumps(model.side_effect.evidence))

    def test_withdrawn_seeded_version_stays_withdrawn_after_reseed(self):
        self.db.execute("UPDATE knowledge_sections SET status='withdrawn' WHERE doc_id='HOSP-GUIDE-FAQ-hi'")
        self.addCleanup(self.db.execute, "UPDATE knowledge_sections SET status='approved_demo' WHERE doc_id='HOSP-GUIDE-FAQ-hi'")
        seed_knowledge(self.db)
        self.assertEqual(self.db.execute("SELECT DISTINCT status FROM knowledge_sections WHERE doc_id='HOSP-GUIDE-FAQ-hi'").fetchall(), [("withdrawn",)])
        reply, _ = self.ask("पार्किंग कहां है?", None, "hi-IN")
        self.assertIn("स्टाफ", reply)

    def test_expired_and_future_dated_content_abstains(self):
        self.add(self.doc(), heading="Past", passage=f"{self.word} past rule.", expiry="current_date-1")
        self.add(self.doc(), heading="Future", passage=f"{self.word} future rule.", effective="current_date+1")
        self.add(self.doc(), heading="Today", passage=f"{self.word} last day rule.", expiry="current_date")
        reply, model = self.ask(f"What is the {self.word} rule?")
        self.assertEqual([e["passage"] for e in model.side_effect.evidence[0]], [f"{self.word} last day rule."])
        self.assertIn("last day", reply)

    def test_future_version_does_not_hide_current_one_until_effective(self):
        doc = self.doc()
        self.add(doc, 1, passage=f"{self.word} is nine.")
        self.add(doc, 2, passage=f"{self.word} is ten.", effective="current_date+1")
        reply, _ = self.ask(f"What is {self.word}?")
        self.assertIn(f"{self.word} is nine.", reply)
        self.db.execute("UPDATE knowledge_sections SET effective_date=current_date WHERE doc_id=%s AND version=2", (doc,))
        reply, _ = self.ask(f"What is {self.word}?")
        self.assertIn(f"{self.word} is ten.", reply)

    def test_missing_topic_abstains_with_staff_route_in_both_languages(self):
        reply, model = self.ask("Is there an ATM?", "none")
        self.assertRegex(reply, r"^I could not verify that in the approved hospital guide\. Say staff to speak with reception\.$|"
                                r"^I couldn't find an ATM in the hospital information I have.*[Rr]eception can check")
        self.assertEqual(self.events(), [("knowledge.abstained", {"lang": "en"})])
        reply, _ = self.ask("एटीएम कहाँ है?", None, "hi-IN")
        self.assertIn("स्टाफ", reply)
        self.assertNotIn("हिंदी भाषा में पुष्टि", reply)
        self.assertEqual(self.events(), [("knowledge.abstained", {"lang": "hi"})])

    def test_model_failure_abstains_and_records(self):
        self.new_call()
        with patch("knowledge.httpx.post", side_effect=httpx.ConnectError("down")):
            self.assertIn("could not verify", self.turn("What documents should I bring?"))
        self.assertEqual([k for k, _ in self.events()], ["knowledge.abstained"])

    def test_staff_word_after_abstain_reaches_the_human_handoff(self):
        self.ask("Where is the cafeteria?")
        self.assertIn("requested a staff member", self.turn("staff"))
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), ("Caller requested staff",))
        for phrase in ("स्टाफ", "स्टाफ से बात कराएँ"):
            with self.subTest(phrase=phrase):
                self.ask("कैंटीन कहाँ है?", None, "hi-IN")
                self.assertIn("कर्मचारी", self.turn(phrase))
                self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), ("Caller requested staff",))

    def test_conflicting_approved_documents_abstain_without_asking_the_model(self):
        a, b = self.doc(), self.doc()
        self.add(a, passage=f"{self.word} is in Hall A.", fact_key=self.word)
        self.add(b, passage=f"{self.word} is in Hall B.", fact_key=self.word)
        reply, model = self.ask(f"Where is {self.word}?")
        self.assertIn("could not verify", reply)
        model.assert_not_called()
        ((kind, data),) = self.events()
        self.assertEqual((kind, data["fact_key"], data["lang"], sorted(data["doc_ids"].split(","))), ("knowledge.conflict", self.word, "en", sorted([a, b])))
        self.assertEqual(self.db.execute("SELECT count(*) FROM answer_sources WHERE call_id=%s", (self.call,)).fetchone(), (0,))

    def test_same_fact_key_with_identical_text_or_in_other_language_is_not_a_conflict(self):
        a, b, c = self.doc(), self.doc(), self.doc()
        self.add(a, passage=f"{self.word} is in Hall A.", fact_key=self.word)
        self.add(b, passage=f"{self.word} is in Hall A.", fact_key=self.word)
        self.add(c, passage=f"{self.word} हॉल बी में है।", lang="hi", fact_key=self.word)
        reply, model = self.ask(f"Where is {self.word}?")
        self.assertIn("Hall A", reply)
        self.assertEqual(self.events()[0][0], "knowledge.answered")

    def test_availability_and_status_questions_never_reach_the_guide(self):
        for language, phrases in (("en-IN", ["Is Dr Rao available tomorrow?", "Is Dr Shah free today?", "What is my queue position?",
                                             "Where is my bill?", "What is the status of my report?", "What is my waitlist position?",
                                             "Which slots are available?"]),
                                  ("hi-IN", ["क्या डॉक्टर राव उपलब्ध हैं?", "मेरे आगे कितने मरीज हैं?", "मेरी रिपोर्ट कहां है?",
                                             "मेरा बिल कहां है?", "प्रतीक्षा सूची में मेरी स्थिति क्या है?", "कौन से स्लॉट खाली हैं?"])):
            for phrase in phrases:
                with self.subTest(phrase=phrase), patch("main.answer_question") as guide:
                    self.new_call(language)
                    self.turn(phrase)
                    guide.assert_not_called()
                    self.assertEqual(self.db.execute("SELECT count(*) FROM call_events WHERE call_id=%s AND kind LIKE 'knowledge.%%'", (self.call,)).fetchone(), (0,))

    def test_hindi_question_words_reach_the_guide_and_english_ones_still_do(self):
        for language, phrase in (("hi-IN", "पार्किंग कहां है?"), ("hi-IN", "डॉक्टर कौन हैं"), ("hi-IN", "मुझे क्या लाना है"),
                                 ("en-IN", "What should I bring?")):
            with self.subTest(phrase=phrase), patch("main.answer_question", return_value="guide") as guide:
                self.new_call(language)
                self.turn(phrase)
                guide.assert_called_once()
                self.assertEqual(guide.call_args.args[2], language)

    def test_hindi_gate_does_not_steal_booking_commands(self):
        self.intent.return_value = "book"
        self.new_call("hi-IN")
        with patch("main.answer_question") as guide:
            self.assertIn("भारतीय समय", self.turn("अगला अपॉइंटमेंट बुक करें"))
            guide.assert_not_called()

    def test_further_live_status_phrasings_never_reach_the_guide(self):
        for language, phrases in (("en-IN", ["when can I see Dr Rao", "is there an appointment tomorrow", "does Dr Rao have any openings",
                                             "how many people are ahead of me", "how long is the wait", "where are my test results",
                                             "how much is the invoice"]),
                                  ("hi-IN", ["डॉक्टर की उपलब्धता क्या है", "मेरे बिल की स्थिति क्या है", "मेरे भुगतान की स्थिति क्या है", "कितना इंतजार करना होगा",
                                             "कितना इंतज़ार करना होगा", "मेरी रिपोर्ट्स कहां हैं", "मेरा नंबर कब आएगा"])):
            for phrase in phrases:
                with self.subTest(phrase=phrase), patch("main.answer_question") as guide, patch("knowledge.httpx.post") as model:
                    self.new_call(language)
                    self.turn(phrase)
                    guide.assert_not_called()
                    model.assert_not_called()
                    self.assertEqual(self.db.execute("SELECT count(*) FROM call_events WHERE call_id=%s AND kind LIKE 'knowledge.%%'", (self.call,)).fetchone(), (0,))
                    self.assertEqual(self.db.execute("SELECT count(*) FROM answer_sources WHERE call_id=%s", (self.call,)).fetchone(), (0,))

    def test_conflict_is_found_even_when_the_other_document_ranks_below_the_top_five(self):
        a, b = self.doc(), self.doc()
        self.add(a, heading="Main", passage=f"{self.word} {self.word} {self.word} is in Hall A.", fact_key=self.word)
        for i in range(4):  # four stronger matches that do not share the fact, so Main is 5th and Weak 6th
            self.add(self.doc(), heading=f"Filler {i}", passage=f"{self.word} {self.word} {self.word} {self.word} extra {i}.")
        self.add(b, heading="Weak", passage="Quiet Hall B note.", terms=self.word, fact_key=self.word)
        reply, model = self.ask(f"Where is {self.word}?")
        model.assert_not_called()
        self.assertEqual(self.events()[0][0], "knowledge.conflict")
        self.assertEqual(sorted(self.events()[0][1]["doc_ids"].split(",")), sorted([a, b]))
