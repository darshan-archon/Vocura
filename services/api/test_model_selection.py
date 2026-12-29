"""No provider calls. Exercise the same integration and validation for every supported tag."""
import httpx
import os
import unittest
from unittest.mock import patch

import desk_dialogue
import dialogue_tools
import knowledge
import main
import model_gate
import model_memory
import test_hospital_desk
from test_hospital_link import ConnectedCase


class ModelSelection(unittest.TestCase):
    def test_safe_clarification_and_private_requests(self):
        evidence = dict(language="en-IN", task="book", clarify=True)
        question = "What part of the booking process would you like explained?"
        with patch.object(dialogue_tools, "propose") as propose:
            propose.return_value = (["unknown"], question, None)
            self.assertIn(question, desk_dialogue.plan("I'm unsure", evidence))
            for unsafe in ("What is your name?", "What is your phone number?",
                           "Which of your details would you like explained?",
                           "What time would you like to book?"):
                propose.return_value = (["unknown"], unsafe, None)
                with self.assertRaises(ValueError):
                    desk_dialogue.plan("I'm unsure", evidence)

    def test_requests(self):
        for name in sorted(model_gate.SUPPORTED):
            with patch.dict(os.environ, VOCURA_MODEL=name, VOCURA_DIALOGUE_MODEL=""), patch("model_gate.chat") as chat:
                result = chat.return_value.json.return_value = {"message": {"content": '{"intent":"other"}'}}
                self.assertEqual(main.booking_intent("hello"), "other")
                result["message"]["content"] = "1"
                self.assertEqual(knowledge.pick("where", [{}]), 1)
                result["message"]["content"] = '{"topics":["parking"]}'
                self.assertEqual(dialogue_tools.propose("car", {"available":["parking"]})[0], ["parking"])
                self.assertEqual([c.kwargs["body"]["model"] for c in chat.call_args_list], [name]*3)
                result["message"]["content"] = '{"topics":["book_without_verification"]}'
                with self.assertRaises(ValueError):
                    dialogue_tools.propose("car", {"available":["parking"]})
                result["message"]["content"] = "{}"
                with self.assertRaises(KeyError):
                    main.booking_intent("unknown")

    def test_cache_and_override(self):
        self.assertEqual(model_memory.MODEL, model_gate.model())
        keys = set()
        for name in model_gate.SUPPORTED:
            with patch.object(model_memory, "MODEL", name):
                keys.add(model_memory.key("intent", "hello"))
        self.assertIn("qwen2.5:3b", model_gate.SUPPORTED)
        self.assertEqual(len(keys), len(model_gate.SUPPORTED))
        with patch.dict(os.environ, VOCURA_MODEL="", VOCURA_DIALOGUE_MODEL="qwen2.5:3b"):
            self.assertEqual(model_gate.model(), "qwen3.5:4b")
            self.assertEqual(dialogue_tools.model(), "qwen2.5:3b")
        with patch.dict(os.environ, VOCURA_MODEL="unknown"):
            with self.assertRaises(ValueError):
                model_gate.model()



class ReceptionBoundaries(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def test_privacy_objection_and_feedback_do_not_depend_on_model(self):
        self.new_call(patient=False)
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("stop asking", self.spoken("I really don't feel comfortable giving that out")["reply"])
        self.assertIsNone(self.db.execute("SELECT phone FROM hospital_sessions WHERE call_id=%s",
                                          (self.call,)).fetchone()[0])
        self.assertFalse(self.spoken("I'm getting annoyed, that doesn't help")["triage"])
        self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.assertTrue(self.spoken("I'm frustrated, that doesn't help, I can't breathe")["triage"])

    def test_added_free_speech_must_be_screened(self):
        self.new_call(patient=False)
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("That doesn't help, something is very wrong")["triage"])
        self.intent.assert_called_once()

    def test_pause_never_consumes_digits_or_masks_a_warning(self):
        self.new_call(patient=False)
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.intent.side_effect = AssertionError("No model needed")
        self.assertIn("Take your time", self.spoken("I need a moment")["reply"])
        self.assertEqual(self.db.execute("SELECT phone,failures FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), ("98765", 0))
        self.assertTrue(self.spoken("I need a moment, I can't breathe")["triage"])

    def test_no_openings(self):
        self.new_call(patient=False)
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-rao'")
        self.assertRegex(self.spoken("Is Dr Rao free tomorrow morning?")["reply"], r"don't see an opening|no free slots")
        self.assertIsNone(self.offered())

    def test_unavailable_ordinal_survives_language_switch_without_collecting_identity(self):
        self.new_call(patient=False)
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-mehta'")
        self.spoken("Which eye doctors are available tomorrow morning?")
        self.assertIn("didn't list", self.spoken("What about the second one?")["reply"])
        self.assertIn("विकल्प", self.spoken("Hindi mein batao")["reply"])
        self.assertIn("didn't list", self.spoken("Okay English mein explain karo")["reply"])
        self.assertIn("doctor or department", self.spoken("Book that")["reply"])
        self.assertIsNone(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone())
        self.assertIn("Shah", self.spoken("Is Dr Shah free tomorrow morning?")["reply"])
        self.assertIn("mobile", self.spoken("Book that")["reply"])

    def test_stop_unresolved_public_selection(self):
        self.new_call(patient=False)
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-mehta'")
        self.spoken("Which eye doctors are available tomorrow morning?")
        self.spoken("What about the second one?")
        self.assertIn("Nothing is reserved", self.spoken("Book that")["reply"])
        self.assertIn("stopped", self.spoken("stop")["reply"])
        self.assertIsNone(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone())

    def test_parking_lookup_after_privacy_refusal(self):
        self.new_call(patient=False)
        self.spoken("I need an appointment")
        self.spoken("I don't want to share my number")
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("parking", self.spoken("Where can I park?")["reply"].lower())
        self.assertTrue(self.spoken("Where can I park, he can't breathe")["triage"])
