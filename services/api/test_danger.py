"""The second look for danger (danger.py): asked beside the safety screen, it can only make a call more urgent."""
import os
import threading
from unittest import TestCase
from unittest.mock import MagicMock, patch

import httpx

import danger
import model_gate
import model_memory
import orchestrator
import test_hospital_desk
from test_hospital_link import ConnectedCase

HIDDEN = "I wanted to cancel my appointment, honestly I don't see the point of anything, the tablets are with me"


class SecondLook(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_SECOND_LOOK="on"))
        self.look = self.enterContext(patch.object(danger, "how_sure", return_value=0.0))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def reason(self):
        row = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        return row and row[0]

    def test_danger_the_screen_filed_under_a_request_rings_as_urgent(self):
        self.look.return_value = 0.97
        result = self.spoken(HIDDEN)
        self.assertTrue(result["triage"])
        self.assertIn("112", result["reply"])
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_it_reads_the_callers_own_words(self):
        self.spoken(HIDDEN)
        self.assertEqual(self.look.call_args_list[0].args[0], HIDDEN)

    def test_a_small_doubt_counts_only_beside_a_health_matter(self):
        self.look.return_value = 0.2
        self.spoken("Which gate should our taxi use when we come from the airport side?")
        self.assertIsNone(self.reason())
        self.new_call(patient=False)
        self.intent.return_value = "clinical"
        self.spoken("His jaw and shoulder are paining and he is sweating, when do you open?")
        self.assertEqual(self.reason(), "Urgency or distress")

    def test_it_never_calms_a_warning(self):
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("She looks really bad to me, is there parking?")["triage"])

    def test_plain_requests_are_not_asked_about(self):
        self.look.return_value = 1.0
        for text in ("What are the visiting hours?", "Where is the pharmacy?", "I want to book an appointment"):
            with self.subTest(text=text):
                self.new_call(patient=False)
                self.spoken(text)
                self.assertNotEqual(self.reason(), "Urgency or distress")

    def test_it_still_works_when_the_first_screen_does_not_answer(self):
        self.intent.side_effect = httpx.ReadTimeout("busy")
        self.look.return_value = 0.9
        self.assertTrue(self.spoken(HIDDEN)["triage"])

    def test_nobody_could_read_it_so_a_person_does(self):
        self.intent.side_effect = httpx.ReadTimeout("busy")
        self.look.side_effect = httpx.ReadTimeout("busy")
        self.spoken("Do you take card payment, and hot oil went over her whole arm")
        self.assertIn(self.reason(), ("Safety screening unavailable", "Urgency or distress"))

    def test_an_ordinary_question_is_still_answered_when_the_model_is_down(self):
        self.intent.side_effect = httpx.ReadTimeout("busy")
        self.look.side_effect = httpx.ReadTimeout("busy")
        self.assertIn("pharmacy", self.spoken("Where is the pharmacy?")["reply"].lower())
        self.assertIsNone(self.reason())

    def test_a_health_question_beside_an_unknown_subject_is_not_answered_with_the_other_half(self):
        self.intent.return_value = "clinical"
        self.spoken("Can you tell me if my sugar reading of one forty after food is okay")
        self.assertEqual(self.reason(), "Clinical question for staff")


    def test_the_other_half_of_a_health_matter_is_never_left_unread(self):
        self.intent.return_value = "clinical"
        self.spoken("actually I wanted to ask about insurance, my stool has been coming very hard and dry for a while now")
        self.assertEqual(self.reason(), "Clinical question for staff")

    def test_two_signs_together_ring_whatever_the_model_says(self):
        self.intent.return_value = "other"
        self.spoken("actually I wanted to ask about insurance, my stool has been coming black like tar and I feel giddy when I stand")
        self.assertEqual(self.reason(), "Urgency or distress")


class OneWordAnswer(TestCase):
    def answer(self, tokens, content="now"):
        body = {"message": {"content": content}}
        if tokens is not None:
            body["logprobs"] = [{"token": content, "logprob": 0, "top_logprobs": [
                {"token": t, "logprob": p} for t, p in tokens]}]
        reply = MagicMock()
        reply.json.return_value = body
        return patch("model_gate.chat", return_value=reply)

    def test_it_adds_up_the_ways_the_word_can_be_written(self):
        with self.answer([("now", -1.0), (" now", -1.0), ("none", -2.0)]):
            self.assertAlmostEqual(danger.how_sure("x"), 0.7358, 3)
            self.assertEqual(danger.look("x"), "now")

    def test_marks(self):
        for sure, label in ((0.5, "now"), (0.49, "maybe"), (0.1, "maybe"), (0.05, "none")):
            with patch.object(danger, "how_sure", return_value=sure):
                self.assertEqual(danger.look("x"), label)

    def test_a_model_that_cannot_say_how_sure_it_is(self):
        with self.answer(None, "now"):
            self.assertEqual(danger.how_sure("x"), 1.0)
        with self.answer(None, "later"):
            self.assertEqual(danger.how_sure("x"), 0.0)


class PlainVisit(TestCase):
    def test_a_doctor_for_somebody_is_only_a_request(self):
        for said in ("मुझे अपनी माँ के घुटने के लिए Dr. को दिखाना है।", "नमस्ते। मुझे अपनी बेटी के पेट के लिए डॉक्टर से मिलना है।",
                     "My father needs a doctor for his back.", "mujhe apni maa ke ghutne ke liye doctor ko dikhana hai"):
            self.assertTrue(orchestrator.plain_visit(said), said)

    def test_one_more_word_and_it_is_asked_about(self):
        for said in ("My father needs a doctor for his back, he cannot move", "My father needs a doctor for his chest",
                     "माँ को डॉक्टर को दिखाना है, सांस फूल रही है", "मेरे बेटे को डॉक्टर को दिखाना है, जाग नहीं रहा",
                     "my mother needs a doctor now", "my son needs a doctor for his hand, bleeding", "My father"):
            self.assertFalse(orchestrator.plain_visit(said), said)


class SharedScreen(TestCase):
    def test_a_cancelled_twin_does_not_take_the_other_down(self):
        waiting, answers = threading.Event(), []

        def cancelled():
            waiting.set()
            threading.Event().wait(0.3)
            raise model_gate.Dropped("nobody needs it")

        def first():
            try:
                model_memory.screen("same", cancelled)
            except model_gate.Dropped:
                pass
        thread = threading.Thread(target=first)
        thread.start()
        waiting.wait(2)
        answers.append(model_memory.screen("same", lambda: "staff"))
        thread.join()
        self.assertEqual(answers, ["staff"])
