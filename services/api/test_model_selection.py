"""No provider calls. Exercise the same integration and validation for both tags."""
import os
import unittest
from unittest.mock import patch

import dialogue_tools
import knowledge
import main
import model_gate
import model_memory
import test_hospital_desk
from test_hospital_link import ConnectedCase


class ModelSelection(unittest.TestCase):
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
        self.assertEqual(len(keys), 2)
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
        self.spoken("Book an appointment")
        self.spoken("98765")
        self.intent.side_effect = AssertionError("No inference for a closed objection")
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
        self.spoken("Book an appointment")
        self.spoken("98765")
        self.intent.side_effect = AssertionError("No model needed")
        self.assertIn("Take your time", self.spoken("I need a moment")["reply"])
        self.assertEqual(self.db.execute("SELECT phone,failures FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), ("98765", 0))
        self.assertTrue(self.spoken("I need a moment, I can't breathe")["triage"])

    def test_no_openings(self):
        self.new_call(patient=False)
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-rao'")
        self.assertIn("don't see an opening", self.spoken("Is Dr Rao free tomorrow morning?")["reply"])
        self.assertIsNone(self.offered())
