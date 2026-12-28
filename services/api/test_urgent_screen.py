"""The emergency screen runs before every answer path (remediation, 21 Dec).

Found by tests/remediation: "I took too many sleeping pills, where is the pharmacy?" got pharmacy directions, because
the quick guide, directory and read-plan answers replied without asking the model, and the fixed rules do not know
the phrase. These checks use the synthetic hospital and a stand-in model; tests/remediation/run_triage.py measures the
real model on labelled sentences.
"""
import json
import os
from unittest import TestCase
from unittest.mock import MagicMock, patch

import httpx

import main
import model_memory
import test_hospital_desk
from safety import RED_FLAGS
from test_hospital_link import ConnectedCase


class EveryAnswerIsScreenedFirst(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def handoff(self):
        return self.db.execute("SELECT reason, triage_at IS NOT NULL FROM handoffs WHERE call_id=%s",
                               (self.call,)).fetchone()

    def test_an_emergency_said_with_a_guide_question_pages_staff_instead_of_answering(self):
        self.intent.return_value = "staff"  # the model hears the emergency
        result = self.spoken("I am feeling really unwell after my medicine, where is the pharmacy?")
        self.assertTrue(result["triage"])
        self.assertIn("112", result["reply"])
        self.assertNotIn("billing counter", result["reply"])
        self.assertEqual(self.handoff(), ("Urgency or distress", True))

    def test_an_ordinary_guide_question_is_still_answered(self):
        result = self.spoken("Where is the pharmacy?")
        self.assertFalse(result["triage"])
        self.assertIn("pharmacy", result["reply"].lower())
        self.assertIsNone(self.handoff())

    def test_the_guide_still_answers_when_the_model_is_down(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")
        result = self.spoken("Where is the pharmacy?")
        self.assertIn("pharmacy", result["reply"].lower())
        self.assertIsNone(self.handoff())

    def test_known_red_flags_need_no_model(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")
        for phrase in ("I took too many sleeping pills, where is the pharmacy?",
                       "my son swallowed some cleaning liquid, how much is the consultation fee?",
                       "I don't want to live anymore. What time does the OPD open?",
                       "she had a seizure a few minutes ago, what documents should we bring?"):
            with self.subTest(phrase=phrase):
                self.new_call(patient=False)
                result = self.spoken(phrase)
                self.assertTrue(result["triage"], result["reply"])
                self.assertEqual(self.handoff(), ("Urgency or distress", True))

    def test_a_clinical_question_goes_to_staff_without_an_urgent_page(self):
        self.intent.return_value = "clinical"
        result = self.spoken("Should I stop my blood pressure tablets before the test?")
        self.assertFalse(result["triage"])
        reason, urgent = self.handoff()  # an earlier rule may name the reason; it must reach staff, not as urgent
        self.assertFalse(urgent)
        self.assertNotEqual(reason, "Urgency or distress")

    def test_one_screen_per_turn_and_one_vote(self):
        self.spoken("Can I ask what the visiting hours are for patients?")
        self.assertEqual(self.intent.call_count, 1)
        self.assertEqual(self.db.execute("SELECT agreed FROM model_memory WHERE purpose='intent'").fetchall(), [(1,)])


class ScreenAnswerShape(TestCase):
    def reply(self, content):
        response = MagicMock()
        response.json.return_value = {"message": {"content": json.dumps(content)}}
        return patch("model_gate.chat", return_value=response)

    def test_the_emergency_field_wins_over_an_ordinary_label(self):
        with self.reply({"emergency": True, "intent": "other"}):
            self.assertEqual(main.booking_intent("where is the pharmacy, I took pills"), "staff")

    def test_labels(self):
        for content, label in (({"emergency": False, "intent": "clinical"}, "clinical"),
                               ({"emergency": False, "intent": "urgent"}, "staff"),
                               ({"intent": "staff"}, "staff"),
                               ({"emergency": False, "intent": "book"}, "book"),
                               ({"intent": "other"}, "other")):
            with self.subTest(content=content), self.reply(content):
                self.assertEqual(main.booking_intent("words"), label)

    def test_malformed_answers_are_refused(self):
        for content in ({"emergency": "no", "intent": "other"}, {"intent": "advice"}, {"emergency": False}):
            with self.subTest(content=content), self.reply(content), self.assertRaises((ValueError, KeyError)):
                main.booking_intent("words")

    def test_an_edited_prompt_never_reuses_an_old_answer(self):
        before = model_memory.key("intent", "where is the pharmacy")
        with patch.object(main, "SCREEN_POLICY", main.SCREEN_POLICY + " "):
            self.assertNotEqual(model_memory.key("intent", "where is the pharmacy"), before)

    def test_health_labels_are_never_replayed(self):
        self.assertEqual(model_memory.HEALTH, ("staff", "clinical", "now", "maybe"))


class RedFlagWords(TestCase):
    def test_no_match_on_ordinary_questions(self):
        for text in ("where is the emergency department", "my mother had a heart operation last year",
                     "how do i collect my fathers blood test report", "is the pharmacy open for emergencies at night",
                     "do i need to bring my old prescriptions", "can i fit an appointment in on friday"):
            with self.subTest(text=text):
                self.assertIsNone(RED_FLAGS.search(text))
