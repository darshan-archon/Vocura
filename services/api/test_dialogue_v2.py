"""Through normal API entry points with the synthetic linked hospital."""
import json
from unittest.mock import patch
from uuid import uuid4

import desk_dialogue
import dialogue_tools
import test_hospital_desk as journey
from test_hospital_link import ConnectedCase


class DialogueTests(ConnectedCase):
    spoken = journey.VoiceJourneyTests.spoken
    turn_full = journey.VoiceJourneyTests.turn_full
    known_caller = journey.VoiceJourneyTests.known_caller

    def setUp(self):
        super().setUp()
        self.new_call(patient=False)
        self.intent.return_value = "other"
        self.spoken("book an appointment with Dr Rao")

    def last(self):
        return self.db.execute("""SELECT dialogue FROM turns WHERE call_id=%s
            ORDER BY at DESC LIMIT 1""", (self.call,)).fetchone()[0]

    def workflow(self):
        return self.db.execute("""SELECT stage,failures,phone FROM hospital_sessions
            WHERE call_id=%s""", (self.call,)).fetchone()

    def test_multiple_sources_no_collection_and_replay(self):
        key = str(uuid4())
        for _ in range(2):
            result = self.spoken("Where can I park and where is the pharmacy?", turn_id=key)
            self.assertIn("Visitor parking", result["reply"])
            self.assertIn("pharmacy", result["reply"])
        self.assertEqual([s["heading"] for s in self.last()["sources"]], ["Parking", "Pharmacy"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM turns WHERE turn_id=%s", (key,)).fetchone()[0], 1)
        self.assertEqual(self.workflow(), ("phone", 0, None))
        self.assertIn("pharmacy", self.spoken("you didn't answer the second part")["reply"])
        self.assertIn("parking", self.spoken("the first one")["reply"])

    def test_public_aside_preserves_private_capture_and_reconnect(self):
        self.spoken("98765")
        data = self.spoken("How much is a consultation and how can I pay?")
        self.assertTrue(data["conversational"])
        self.assertTrue(data["awaiting_digits"])
        from main import voice_transfer
        import os
        status = voice_transfer(self.call, os.environ["SERVICE_TOKEN"])
        self.assertFalse(status["cloudAllowed"])
        self.assertTrue(status["conversational"])
        self.assertNotIn("mobile", status["welcome"])
        self.assertEqual(self.workflow(), ("phone", 0, "98765"))
        self.assertNotIn("98765", json.dumps(self.last()))
        resumed = self.spoken("resume booking")
        self.assertFalse(resumed.get("conversational"))
        self.assertIn("last 5", resumed["reply"])

    def test_inferred_refusal_freezes_collection_even_after_aside(self):
        with patch("desk_dialogue.plan", return_value=["decline"]):
            self.spoken("I feel awkward giving this out")
        self.assertTrue(self.last()["suspended"])
        self.spoken("can I see the visiting hours")
        self.assertNotIn("digits", self.spoken("okay")["reply"])
        self.spoken("9876543210")
        self.assertEqual(self.workflow(), ("phone", 0, None))
        self.assertIn("comfortable", self.spoken("could we return to booking")["reply"])
        self.spoken("yes", interrupted=True)
        self.assertTrue(self.last()["suspended"])
        self.spoken("resume booking")
        self.assertIn("mobile", self.spoken("yes")["reply"])
        self.assertFalse(self.last().get("suspended"))
        self.assertIn("date of birth", self.spoken("9876543210")["reply"])

    def test_unexpected_query_reaches_model_and_remembers_verified_topics(self):
        self.spoken("parking aur pharmacy kahan hai")
        with patch("desk_dialogue.plan", return_value=["companions", "lifts"]) as plan:
            result = self.spoken("we might come together and she cannot manage getting around easily")
        self.assertIn("companion", result["reply"])
        self.assertIn("Lifts", result["reply"])
        if plan.call_args:   # the legacy tool planner; the unified engine reads the same turn itself
            context = plan.call_args.args[1]
            self.assertIn(["parking", "pharmacy"], context["recent"])
            self.assertNotIn("98765", json.dumps(context))
            self.assertEqual(self.last()["steps"]["dialogue"], "model")
            self.assertEqual(len(self.last()["sources"]), 2)
        else:
            self.assertGreaterEqual(len(self.last()["sources"]), 2)
        self.assertEqual(self.workflow()[:2], ("phone", 0))

    def test_generated_clarification_and_repeated_repair(self):
        with patch("dialogue_tools.propose", return_value=(
                ["unknown"], "Which part of the appointment process would you like help with?", "Sorry for the confusion.")):
            line = "I was wondering if you could help me figure this out"
            first = self.spoken(line)
            self.assertTrue(first["reply"].startswith("Sorry for the confusion. Which part"))
            self.assertEqual(self.last()["author"], "model")
            self.assertNotEqual(first["reply"], self.spoken(line)["reply"])
        self.assertEqual(self.workflow(), ("phone", 0, None))

    def test_no_unverified_action_or_factual_output(self):
        for fake in [{"topics": ["cancel"]}, {"topics": ["booking_confirmed"]},
                     {"topics": ["documents"] * 4}, {"topics": [None]}]:
            with self.subTest(fake=fake), patch("model_gate.chat") as chat:
                chat.return_value.status_code = 200
                chat.return_value.json.return_value = {"message":{"content":json.dumps(fake)}}
                with self.assertRaises(ValueError):
                    dialogue_tools.propose("hello", {"language":"en-IN", "available":["documents"]})
        with patch("dialogue_tools.propose", return_value=(["unknown"], "Can I take your code?", "You are booked.")):
            reply = self.spoken("I'd like you to work something out for me")["reply"]
            self.assertNotIn("booked", reply)
            self.assertNotIn("code", reply)
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_hindi_generation_is_reviewable_and_language_bound(self):
        self.spoken("Hindi please")
        with patch("dialogue_tools.propose", return_value=(
                ["unknown"], "आप किस विभाग के बारे में जानना चाहते हैं?", "जी, मैं समझ रही हूँ।")):
            reply = self.spoken("मुझे एक बात समझ में नहीं आ रही है")["reply"]
        self.assertIn("किस विभाग", reply)
        self.assertNotIn("पुष्टि नहीं हो सकी", reply)
        self.assertFalse(desk_dialogue.valid_question("क्या आप अपना नंबर बताएंगे?", "hi-IN"))

    def test_human_and_warning_precede_model(self):
        with patch("desk_dialogue.plan", side_effect=AssertionError("planner must not run")):
            self.spoken("please transfer me to the receptionist")
            self.assertIsNotNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
            self.new_call(patient=False)
            self.assertTrue(self.spoken("where is parking and the pharmacy I can't breathe")["triage"])

    def test_sources_checked_again_after_withdrawal(self):
        self.spoken("where is parking and where is the pharmacy")
        key = "WHERE doc_id=%s AND version=%s AND heading=%s"
        for doc, version, heading, status in self.db.execute(
                "SELECT doc_id,version,heading,status FROM knowledge_sections WHERE fact_key='pharmacy'").fetchall():
            self.addCleanup(self.db.execute, "UPDATE knowledge_sections SET status=%s " + key,
                            (status, doc, version, heading))
            self.db.execute("UPDATE knowledge_sections SET status='withdrawn' " + key, (doc, version, heading))
        self.assertNotIn("ground floor", self.spoken("the second one")["reply"])
        self.assertEqual(self.last()["open"], ["pharmacy"])

    def test_refusal_and_independent_question(self):
        self.spoken("98765")
        reply = self.spoken("I don't want to share my number but where is the pharmacy?")["reply"]
        self.assertIn("pharmacy", reply)
        self.assertRegex(reply, r"stop asking|won't ask")
        self.assertEqual(self.workflow(), ("done", 0, None))
        self.assertNotIn("digits", self.spoken("okay")["reply"])

    def test_guide_does_not_override_a_clarification(self):
        with patch("desk_dialogue.plan", return_value=["guide", "help", "Which part would you like help with?"]), \
                patch("desk_dialogue.answer_question", side_effect=AssertionError("extra model lookup")):
            reply = self.spoken("I haven't figured this out yet")["reply"]
        self.assertIn("Which part", reply)
        self.assertNotIn("could not verify", reply)

    def test_planner_cannot_pick_unrelated_fee(self):
        allowed = dialogue_tools.index(self.db, "en-IN", "Are my details private?", [])
        self.assertNotIn("consultation_fee", allowed)
        self.assertNotIn("guide", dialogue_tools.options("I feel lost", {}))
        self.assertNotIn("recap", dialogue_tools.options("I'm not sure", {"task":"book", "has_day":True}))
        self.assertNotIn("recap", dialogue_tools.options("I am still wondering", {"task":"book"}))
        for generic in ("I feel lost here", "Can someone help with the next step?",
                        "I am getting confused", "I am a patient here"):
            self.assertEqual(dialogue_tools.index(self.db, "en-IN", generic, []), [])
        self.assertIn("directions", dialogue_tools.index(self.db, "en-IN", "How do I get there?", []))

    def test_deferral_preserves_verification_and_allows_exploration(self):
        self.spoken("98765")
        self.assertIn("time", self.spoken("could we leave this bit for now")["reply"])
        self.assertIn("personal details", self.spoken("what services can I get without an appointment")["reply"])
        self.assertEqual(self.workflow(), ("phone", 0, "98765"))

    def test_recap_uses_the_active_request_only(self):
        self.new_call(patient=False)
        self.spoken("book an appointment at the eye clinic on Friday morning")
        self.spoken("where is the pharmacy")
        recap = self.spoken("What do you remember from earlier?")["reply"]
        self.assertIn("Ophthalmology", recap)
        self.assertIn("Friday", recap)
        self.assertIn("morning", recap)
        self.assertEqual(self.workflow(), ("phone", 0, None))
        self.new_call(patient=False)
        self.spoken("book an appointment with Dr Rao")
        self.assertNotIn("Ophthalmology", self.spoken("What do you remember from earlier?")["reply"])

    def test_hindi_refusal_after_partial_and_language_switch(self):
        self.spoken("98765")
        self.spoken("sharing personal information really isn't for me")
        switched = self.spoken("Can we speak in Hindi please?")
        self.assertNotIn("5", switched["reply"])
        self.assertTrue(switched["conversational"])
        self.assertTrue(self.last()["suspended"])
        self.assertIn("दोबारा", self.spoken("मैं अपना नं्बर नहीं देना चाहता")["reply"])
        self.assertEqual(self.workflow(), ("done", 0, None))

    def test_directory_is_read_only_mid_verification(self):
        self.spoken("98765")
        self.assertIn("Ophthalmology", self.spoken("Which department should we ask about for eye tests?")["reply"])
        self.assertEqual(self.workflow(), ("phone", 0, "98765"))
        self.assertIn("last 5", self.spoken("resume booking")["reply"])

    def test_indirect_public_retrieval_on_planner_outage(self):
        import httpx
        with patch("desk_dialogue.plan", side_effect=httpx.ReadTimeout("simulated")):
            reply = self.spoken("Is there anywhere for her to get a cup of tea?")
        self.assertIn("canteen", reply["reply"])
        self.assertIn(self.last().get("recovery", "unavailable"), {"unavailable"})
        self.assertEqual(self.workflow(), ("phone", 0, None))
        self.assertFalse(dialogue_tools.fallback("not tea", {"available": ["canteen"]}))
        self.assertFalse(dialogue_tools.fallback("what about that", {"available": ["canteen"]}))
