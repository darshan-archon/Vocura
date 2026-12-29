"""Synthetic calls through the API. No external provider or patient records."""
import json
import unittest

import psycopg
from unittest.mock import patch
from uuid import uuid4

import main
import reception_memory
import retention
import test_hospital_desk
from test_hospital_link import ConnectedCase, SERVICE


class Conversation(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def last(self):
        return self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                               (self.call,)).fetchone()[0]

    def draft(self):
        return self.db.execute("SELECT stage,phone,failures FROM hospital_sessions WHERE call_id=%s",
                               (self.call,)).fetchone()

    def test_navigation_context_and_qualified_warnings(self):
        self.intent.return_value = "other"
        with patch("model_gate.chat",side_effect=ValueError):
            for text in ("I'm new to registration and really lost","I am new to this and completely lost"):
                self.assertFalse(self.spoken(text)["triage"])
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("I'm new to this and completely lost and I feel strange")["triage"])

    def test_indirect_withdrawal_is_not_a_request_for_typing(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        line = self.spoken("I'd rather not give that out")["reply"]
        self.assertNotIn("type",line)
        self.assertEqual(self.draft()[0], "done")
        self.assertFalse(self.draft()[1])
        self.assertIn("parking",self.spoken("Where can I park?")["reply"].lower())

    def test_pause_holds_partial_draft_until_explicit_return(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.spoken("Actually can we put that on hold?")
        self.assertTrue(self.last()["suspended"])
        self.spoken("43210")
        self.assertEqual(self.draft()[:2], ("phone", "98765"))
        self.spoken("Resume booking")
        self.spoken("yes")
        self.assertIn("Is that right", self.spoken("43210")["reply"])

    def test_provider_is_not_a_patient_even_after_a_question(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("97"+str(uuid4().int)[:8])
        self.spoken("yes")
        self.spoken("new patient")
        self.assertEqual(self.draft()[0], "name")
        for turn in ("Doctor Anil Rao", "Dr. Anil Rao"):
            reply = self.spoken(turn)["reply"]
            self.assertNotIn("I have the name as", reply)
            self.assertEqual(self.draft()[0],"name")
        self.spoken("My name is Meera Joshi")
        self.assertEqual(self.draft()[0], "confirm_name")
        self.spoken("Doctor Anil Rao")
        self.spoken("yes")
        self.assertEqual(self.draft()[0], "name")
        self.assertFalse(self.db.execute("SELECT name FROM hospital_sessions WHERE call_id=%s",(self.call,)).fetchone()[0])

    def test_registration_assistance_is_not_permission_to_start_registration(self):
        self.intent.return_value = "book"
        question = self.spoken("I got lost halfway through filling in the registration form. Could you help?")
        self.assertRegex(question["reply"], r"documents|register")
        self.assertIsNone(self.draft())
        self.assertIn("register", self.spoken("the first one")["reply"].lower())
        self.assertTrue(self.last()["sources"])
        self.assertIsNone(self.draft())

    def test_preparation_question_preserves_partial_digits_and_uses_public_guide(self):
        self.intent.return_value = "book"
        for text in ("Mummy ka first visit hai, kaunse documents leke aana padega?",
                     "Papa ke appointment ke liye kaun se papers lane honge?"):
            self.assertIn("photo", self.spoken(text)["reply"].lower())
            self.assertTrue(self.last()["sources"])
            self.assertIsNone(self.draft())
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.spoken("Kaun se documents chahiye?")
        self.assertTrue(self.last()["sources"])
        self.assertEqual(self.draft()[:2], ("phone", "98765"))

    def test_warning_wins_over_preparation_and_form_help(self):
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("I need help with my registration form and I feel strange")["triage"])
        self.new_call(patient=False)
        self.assertTrue(self.spoken("Kaunse documents chahiye, papa ko saans nahi aa rahi hai")["triage"])

    def test_worry_about_company_leads_to_grounded_option(self):
        reply = self.spoken("My aunt is worried about coming alone")["reply"]
        self.assertRegex(reply, r"come along|companion")
        if self.last().get("choices") or "choices" not in self.last() and "orchestrator" not in self.last():
            # options were offered: "the first one" picks one of them (the unified engine answered directly)
            self.assertIn("companion",self.spoken("the first one")["reply"].lower())
        self.assertIsNone(self.draft())

    def test_context_is_private_but_keeps_relevant_words(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        with patch("model_gate.chat") as chat:
            def answer(line):
                chat.return_value.json.return_value = {"message": {"content": json.dumps({"say": line})}}
            line = "What would make planning this trip easier for your mother?"
            answer(line)
            first = self.spoken("I'm trying to figure out the logistics for my mother")["reply"]
            self.assertEqual(first, line)
            self.assertIn("say", chat.call_args.kwargs["body"]["format"]["required"])
            answer("Which part of getting here worries you most?")
            self.spoken("We are both struggling to figure it out")
            message = chat.call_args.kwargs["body"]["messages"][-1]["content"]
            self.assertIn(line, message)
            self.assertNotIn("98765", message)
            self.assertEqual(self.draft(), ("phone", "98765", 0))
            self.new_call(patient=False)
            self.assertNotIn("mother", str(reception_memory.context(self.db, self.call, "what next")))

    def test_bad_tool_and_unsourced_speech_never_reach_the_caller(self):
        self.spoken("Book an appointment with Dr Rao")
        for value in ({"topics":["cancel_appointment"]}, {"say":"You're booked for next Monday."},
                      {"say":"What is your mobile number?"}, {"topics":["consultation_fee"]},
                      {"say":"What medication would you like to take?"},
                      {"say":"Can you share your OTP?"}, {"sql":"SELECT 1"}):
            with patch("model_gate.chat") as chat:
                chat.return_value.json.return_value = {"message":{"content":json.dumps(value)}}
                line = self.spoken("I'm trying to figure out the logistics for my mother")["reply"]
                chat.assert_called_once()
                self.assertNotIn(value.get("say", "SELECT"), line)
                self.assertNotIn("500", line)
                self.assertEqual(self.draft(), ("phone", None, 0))
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_late_draft_change_without_lookup_or_duplicate(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.spoken("43210")            # in two parts, so it is read back first
        with patch.object(main, "TURNS_PER_MINUTE", 150):
            for i in range(98):
                self.spoken(("Where can I park?", "What are visiting hours?")[i % 2])
            answer = self.spoken("Actually change the fourth digit of the number I gave you earlier")
            self.assertIn("digit", answer["reply"])
            self.assertEqual(self.last()["memory"]["through"], 102)
            key = str(uuid4())
            for _ in range(2):
                self.assertIn("Is that right", self.spoken("seven", turn_id=key)["reply"])
            self.assertEqual(self.draft(), ("confirm_phone", "9877543210", 0))
            self.assertEqual(self.last()["memory"]["through"], 103)
            self.assertNotIn("98775", json.dumps(self.last()))
            self.assertEqual(self.last()["memory"]["facts"]["draft.phone"]["revision"], 2)

    def test_interrupted_or_stale_digit_request_never_edits(self):
        for interrupted in (True, False):
            self.new_call(patient=False)
            self.spoken("Book an appointment with Dr Rao")
            self.spoken("98765")
            self.spoken("43210")
            self.spoken("Please change the fourth digit")
            if not interrupted:
                self.db.execute("UPDATE hospital_sessions SET updated_at=now() WHERE call_id=%s", (self.call,))
            self.spoken("seven", interrupted=interrupted)
            self.assertEqual(self.draft()[1], "9876543210")

    def test_playback_reordered_receipts_and_retention(self):
        turn_id = str(uuid4())
        self.spoken("Where can I park?", turn_id=turn_id)
        path = f"/internal/calls/{self.call}/playback"
        def send(phase, **kwargs):
            return self.client.post(path, json=dict(turn_id=turn_id, phase=phase), **kwargs)
        self.assertEqual(send("started", headers={"X-Service-Token":"invalid"}).status_code, 403)
        for phase in ["started", "interrupted", "started", "completed"]:
            self.assertEqual(send(phase, headers=SERVICE).status_code, 200)
        self.assertEqual(self.last()["playback"], "interrupted")
        self.db.execute("UPDATE calls SET opened_at=now()-interval '35 days' WHERE id=%s", (self.call,))
        retention.sweep(self.db)
        self.assertIsNone(self.last())
        self.assertFalse(send("completed", headers=SERVICE).json()["updated"])

    def test_multiple_subjects_revisions_and_uncertainty(self):
        self.spoken("Book an appointment with Dr Rao")
        with patch("desk_dialogue.plan",return_value=["unknown", "What would be easier?"]):
            self.spoken("I prefer Friday morning for my mother")
            self.spoken("I prefer Monday evening for my father")
            self.spoken("Actually Tuesday afternoon for my mother")
            self.spoken("Maybe Wednesday for my father")
        facts = self.last()["memory"]["facts"]
        self.assertEqual(facts["mother.weekday"]["value"], "tuesday")
        self.assertEqual(facts["mother.weekday"]["supersedes"], 2)
        self.assertEqual(facts["father.weekday"]["status"], "uncertain")
        self.assertIsNone(facts["father.weekday"]["value"])
        self.assertNotIn("father.weekday", str(reception_memory.context(self.db,self.call,"for my mother")))

    def test_yes_cannot_confirm_disputed_number_after_detour(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.spoken("43210")            # in two parts, so it is read back first
        self.spoken("change the fourth digit")
        self.spoken("Where can I park?")
        self.spoken("yes")
        self.assertEqual(self.draft(), ("phone", None, 0))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_a_digit_can_be_changed_after_the_date_of_birth_was_asked(self):
        """A whole number goes straight to the date of birth: "change the fourth digit" was then not heard at all."""
        for said, stage, phone, told in (("change the fourth digit", "phone", None, "repeat the full number"),
                                         ("change the fourth digit to nine", "confirm_phone", "9879543210", "Is that right")):
            with self.subTest(said):
                self.new_call(patient=False)
                self.spoken("Book an appointment with Dr Rao")
                self.assertIn("date of birth", self.spoken("9876543210")["reply"])
                self.assertIn(told, self.spoken(said)["reply"])
                self.assertEqual(self.draft(), (stage, phone, 0))

    def test_two_visits_one_sentence_no_combination(self):
        with patch("model_gate.chat") as chat:
            chat.return_value.json.return_value = {"message":{"content":json.dumps(
                "Whose appointment would you like to explore first?")}}
            result = self.spoken("My dad prefers an afternoon visit but my mother wants a morning one")
        self.assertIn("Whose", result["reply"])
        if "facts" in self.last():   # unified: one fact per person and attribute, said back in one sentence
            facts = {(f["p"], f["a"], f["v"]) for f in self.last()["facts"] if f["st"] == "current"}
            self.assertLessEqual({("father", "period", "afternoon"), ("mother", "period", "morning")}, facts)
        else:
            self.assertEqual(self.last()["author"], "model")
            memory = self.last()["memory"]
            self.assertEqual(memory["subject"], "ambiguous")
            for role, period in [("father","afternoon"), ("mother","morning")]:
                self.assertEqual(memory["facts"][role+".period"]["value"], period)
                self.assertEqual(memory["goals"]["visit."+role][1], "pending_information")
        self.assertIsNone(self.draft())

    def test_refusal_during_planning_never_covers_warning(self):
        self.spoken("Book an appointment with Dr Rao")
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.spoken("I don't feel comfortable reading that out")
        self.assertTrue(self.last()["suspended"])
        self.assertEqual(self.last()["memory"]["facts"]["call.collection"]["status"], "suspended")
        self.assertFalse(self.spoken("Where can I park?")["triage"])
        self.assertTrue(self.spoken("I don't feel comfortable reading that out and I can't breathe")["triage"])

    def test_multi_guide_is_not_a_parking_price(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("number nahi dena chahta")
        self.spoken("fees aur parking batao")
        self.assertEqual(self.last()["topics"], ["consultation_fee", "parking"])
        self.assertEqual(len(self.last()["sources"]), 2)
        self.assertNotIn("500", self.spoken("Are there parking fees?")["reply"])

    def test_pending_goal_and_historical_hints_do_not_feed_privileged_data(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("Friday morning")
        with patch.object(main, "TURNS_PER_MINUTE", 150):
            for i in range(48):
                self.spoken("Where can I park?" if i%2 else "Where is the pharmacy?")
            memory = reception_memory.context(self.db, self.call, "When did I want to come?")
            self.assertEqual(memory["facts"]["unspecified.weekday"], ["stated", "friday", 2])
            self.assertLessEqual(len(memory.get("history", [])), 3)
            self.assertIn(["book","paused"], memory["goals"])
            self.assertIsNone(self.draft()[1])

    def test_model_can_speak_directly_or_combine_verified_reads_with_a_question(self):
        with patch("model_gate.chat") as chat:
            self.spoken("book an appointment with Dr Rao")
            line = "I can help you compare doctors."
            chat.return_value.json.return_value = {"message": {"content": json.dumps({"say": line})}}
            self.assertEqual(self.spoken("I'm trying to figure out the logistics for my mother")["reply"], line)
            question = "What else would make your visit easier?"
            chat.return_value.json.return_value = {"message": {"content": json.dumps({
                "topics":["canteen"], "say":question})}}
            reply = self.spoken("Where do we go for coffee while we wait?")["reply"]
            self.assertIn("canteen", reply)
            self.assertNotIn("missed part", reply)
            if self.last().get("author") != "orchestrator":   # unified: the orchestrator reads the guide itself
                self.assertTrue(reply.endswith(question), reply)
                self.assertEqual(self.last()["tool"]["status"], "answered")
                self.assertEqual(self.last()["author"], "model+tools")
            self.assertEqual(self.draft(), ("phone", None, 0))

    def test_policy_requires_evidence_even_if_model_wants_to_pause(self):
        self.spoken("Book an appointment with Dr Rao")
        with patch("desk_dialogue.plan", return_value=["pause"]):
            line = self.spoken("Are emotional support dogs allowed in the waiting room?")["reply"]
        self.assertIn("verify", line)
        self.assertIn("staff", line)
        self.assertEqual(self.draft(), ("phone", None, 0))

    def test_activity_questions_are_not_a_dictionary_of_permitted_words(self):
        from reception_public import question
        self.assertTrue(question("What specific logistical challenge are you facing regarding your mother's care?", "en-IN"))
        self.assertTrue(question("Which arrangements are you coordinating?", "en-IN"))
        self.assertFalse(question("Which account are you using?", "en-IN"))
        self.assertFalse(question("What medication are you taking?", "en-IN"))


class Startup(unittest.IsolatedAsyncioTestCase):
    async def test_only_deadlocks_retry_and_retries_are_bounded(self):
        with patch("main.asyncio.sleep") as sleep, patch("main.schema_transaction") as migrate:
            migrate.side_effect = [psycopg.errors.DeadlockDetected(), None]
            await main.initialise_schema()
            self.assertEqual(migrate.call_count, 2)
            sleep.assert_awaited_once()
            migrate.reset_mock()
            migrate.side_effect = psycopg.errors.DeadlockDetected()
            with self.assertRaises(psycopg.errors.DeadlockDetected):
                await main.initialise_schema()
            self.assertEqual(migrate.call_count, 3)
            migrate.reset_mock()
            migrate.side_effect = psycopg.errors.InsufficientPrivilege()
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                await main.initialise_schema()
            migrate.assert_called_once()
