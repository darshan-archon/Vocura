"""Speech-style conversation through /internal/turn in the synthetic linked hospital."""
import json
from unittest.mock import patch

import httpx

import dialogue_tools
import model_gate
from test_hospital_link import ConnectedCase
import test_hospital_desk as journey


class ContinuityTests(ConnectedCase):
    spoken = journey.VoiceJourneyTests.spoken
    turn_full = journey.VoiceJourneyTests.turn_full

    def setUp(self):
        super().setUp()
        self.new_call(patient=False)
        self.intent.return_value = "other"
        self.spoken("book an appointment with Dr Rao")

    def last(self):
        return self.db.execute("""SELECT dialogue FROM turns WHERE call_id=%s
                               ORDER BY at DESC LIMIT 1""", (self.call,)).fetchone()[0]

    def draft(self):
        return self.db.execute("""SELECT stage,phone,failures FROM hospital_sessions
                               WHERE call_id=%s""", (self.call,)).fetchone()

    def test_progressive_clarification_retains_partial_and_answers_ordinal(self):
        self.spoken("98765")
        self.spoken("can i ask a question")
        self.assertIn("identity check", self.spoken("I still don't get it")["reply"])
        self.assertEqual(self.last()["choices"], ["identity", "scheduling"])
        self.assertIn("choose a doctor", self.spoken("the second one")["reply"])
        self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertIn("last 5", self.spoken("back to booking")["reply"])

    def test_earlier_question_is_distinct_from_last_across_subjects(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for question, fragment in [
                ("Can I ask about paying?", "UPI"), ("insurance", "insurance desk"),
                ("can you go over the previous one again", "UPI"),
                ("do I need to get there early", "15 minutes"),
                ("the papers for a follow up visit", "summary")]:
            self.assertIn(fragment, self.spoken(question)["reply"])
        self.assertEqual(self.draft(), ("phone", None, 0))

    def test_defer_and_ask_purpose_does_not_restart(self):
        self.spoken("I need a moment to think about sharing my details")
        self.assertTrue(self.last()["suspended"])
        reply = self.spoken("What is this information actually used for?")["reply"]
        self.assertIn("hospital record", reply)
        self.assertNotIn("comfortable continuing", reply)
        self.spoken("yes")
        self.assertTrue(self.last()["suspended"])
        self.spoken("9876543210")
        self.assertEqual(self.draft(), ("phone", None, 0))

    def test_privacy_pause_survives_model_outage_without_masking_other_speech(self):
        self.spoken("98765")
        self.intent.side_effect = httpx.ReadTimeout("busy")
        for phrase in ["I need a moment to figure out what I'm comfortable sharing.",
                       "Give me some time before giving my contact details",
                       "Can I have a minute to decide whether to share my number"]:
            reply = self.spoken(phrase)
            self.assertIn("general questions", reply["reply"])
            self.assertTrue(self.last()["suspended"])
            self.assertLessEqual({d["purpose"] for d in self.last()["dispatch"]}, {"intent"})  # only the safety screen
            self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.assertTrue(self.spoken("Give me time before sharing my number I can't breathe")["triage"])

    def test_ambiguity_prompts_one_short_model_question_no_credentials(self):
        self.spoken("98765")
        question = "Which part of the appointment process would you like help with?"
        with patch("model_gate.chat") as chat:
            chat.return_value.status_code = 200
            chat.return_value.json.return_value = {"message": {"content": json.dumps(question)}}
            reply = self.spoken("I'm a little confused about where to start")["reply"]
        self.assertEqual(question, reply)
        self.assertEqual(self.last()["author"], "model")
        self.assertLessEqual(chat.call_count, 2)   # unified: one structured read of the turn, then the reply
        self.assertNotIn("98765", str(chat.call_args))
        self.assertEqual(self.draft(), ("phone", "98765", 0))

    def test_optional_draft_never_extends_parent_deadline(self):
        left = []

        def answer(body, **kwargs):
            left.append(model_gate.remaining())
            raise httpx.ReadTimeout("simulated")
        with model_gate.turn_budget(.75), patch("model_gate.chat", side_effect=answer):
            with self.assertRaises(httpx.ReadTimeout):
                dialogue_tools.propose("can you help", {"language":"en-IN","clarify":True})
        self.assertEqual(len(left), 1)
        self.assertLessEqual(left[0], 0.75)

    def test_new_public_shortcuts_never_hide_additional_speech(self):
        for text in ["do i need to get there early I can't breathe",
                     "aur dawai kahan se milegi I can't breathe",
                     "मुझे समझ नहीं आया I can't breathe",
                     "what should i carry and i can't breathe"]:
            with self.subTest(text=text):
                self.new_call(patient=False)
                self.assertTrue(self.spoken(text)["triage"])

    def test_pharmacy_location_is_not_medication_advice(self):
        self.spoken("Hindi please")
        self.assertIn("फार्मेसी", self.spoken("aur dawai kahan se milegi")["reply"])
        repair = self.spoken("मुझे समझ नहीं आया")
        self.assertFalse(repair["triage"])
        self.assertIn("फार्मेसी", repair["reply"])
        self.assertIn("है। यह सुबह", repair["reply"])
        self.assertIn("दस बजे", repair["reply"])
        self.assertEqual(self.draft(), ("phone", None, 0))
        self.spoken("kaun si dawai lena hai")
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_failed_optional_draft_does_not_turn_into_staff_or_repeat(self):
        with patch("desk_dialogue.plan", side_effect=httpx.ReadTimeout("simulated")):
            first = self.spoken("I'm not sure where to start")
            second = self.spoken("I'm not sure where to start")
        self.assertNotEqual(first["reply"], second["reply"])
        self.assertNotIn("digits", second["reply"])
        self.assertEqual(self.draft(), ("phone", None, 0))
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_no_earlier_public_subject_clarifies_without_guessing(self):
        self.spoken("what should i carry")
        reply = self.spoken("can you go over the previous one again")["reply"]
        self.assertIn("Which subject", reply)
        self.assertFalse(self.last().get("sources"))
        self.assertEqual(self.draft(), ("phone", None, 0))

    def test_hold_during_aside_never_discards_the_partial_number(self):
        self.spoken("98765")
        self.spoken("what departments are available")
        self.assertIn("Take your time", self.spoken("hold on please")["reply"])
        self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertIn("last 5", self.spoken("resume booking")["reply"])

    def test_retrieval_references_are_not_inherited_by_unrelated_subjects(self):
        self.spoken("where can i eat")
        reply = self.spoken("is it open after six?")["reply"]
        self.assertIn("canteen", reply)
        self.assertNotIn("Outpatient clinics", reply)
        reply = self.spoken("Is there a bus stop nearby?")["reply"]
        self.assertRegex(reply, r"verify|couldn't (?:confirm|find)")
        self.assertNotIn("canteen", reply)
        self.assertFalse(self.last().get("sources"))

    def test_process_followup_never_spends_consent_or_a_verification_attempt(self):
        self.spoken("98765")
        self.spoken("I need a moment to think about sharing my details")
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for text in ["what was that first step again", "remind me of the next step for booking"]:
            reply = self.spoken(text)["reply"]
            self.assertNotIn("digits", reply)
            self.assertTrue(self.last()["suspended"])
            self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertTrue(self.spoken("what is the first step I can't breathe")["triage"])

    def test_unavailable_phone_does_not_page_staff_or_grant_access(self):
        with patch("desk_dialogue.plan",side_effect=AssertionError("unnecessary inference")):
            self.spoken("hang on I don't have my phone with me")
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.assertEqual(self.draft(), ("phone", None, 0))

    def test_repair_preserves_policy_conditions_and_does_not_loop(self):
        self.spoken("can my mother come with me")
        reply = self.spoken("I still don't get it")["reply"]
        self.assertIn("Children must come with a parent", reply)
        again = self.spoken("I still don't get it")["reply"]
        self.assertNotEqual(reply, again)
        self.assertIn("staff", again)
        self.assertEqual(self.draft(), ("phone", None, 0))

    def test_qualified_opening_times_are_never_cut_short(self):
        source = "The canteen is on the ground floor and is open from 7 a.m. to 9 p.m."
        self.assertIn("floor. It is open", dialogue_tools.explain_passage(source))
        limited = source + " Closed on Saturdays."
        self.assertEqual(dialogue_tools.explain_passage(limited), limited)
        self.assertIsNone(dialogue_tools.PLACE_HOURS.fullmatch(limited))

    def test_price_cannot_be_inferred_from_a_location(self):
        answer = self.spoken("is parking free?")["reply"]
        self.assertRegex(answer, r"verify|couldn't confirm")
        self.assertNotIn("outside", answer)
        self.assertFalse(self.last().get("sources"))

    def test_tool_permissions_follow_the_callers_message(self):
        for phrase in ["my mobile is unavailable", "help me with this part", "cash or cards"]:
            choices = dialogue_tools.options(phrase, {"task": "book"})
            self.assertNotIn("person", choices)
            self.assertNotIn("departments", choices)
        self.assertIn("person", dialogue_tools.options("can i talk to someone", {}))
        self.assertIn("departments", dialogue_tools.options("what clinics are there", {}))

    def test_change_of_language_uses_current_public_fact_and_keeps_draft(self):
        self.spoken("98765")
        self.spoken("where can i eat")
        answer = self.spoken("Hindi please")
        self.assertIn("कैंटीन", answer["reply"])
        self.assertTrue(answer["conversational"])
        self.assertEqual(self.draft(), ("phone", "98765", 0))

    def test_end_draft_after_a_detour_does_not_cancel_a_visit(self):
        self.spoken("98765")
        self.spoken("what departments are available")
        self.assertIn("stopped", self.spoken("Never mind, let's leave it here")["reply"])
        self.assertEqual(self.draft(), ("done", None, 0))
