"""models.py: roles reach the local model as before, and failures look as callers expect. No database needed."""
import dataclasses
import json
import os
import unittest
from unittest.mock import patch

import httpx

import knowledge
import main
import model_gate
import model_memory
import models
from reception import model_router as mr


def said(value, status=200):
    return httpx.Response(status, json={"message": {"content": json.dumps(value)}},
                          request=httpx.Request("POST", "http://model"))


class ModelsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, OLLAMA_URL="http://model"))
        self.enterContext(patch.object(model_gate, "BREAKER", model_gate.Breaker()))
        self.addCleanup(models.dialogue.cache_clear)
        models.dialogue.cache_clear()

    def test_the_safety_screen_is_sent_exactly_as_before_and_goes_first(self):
        with patch.object(model_gate, "chat", return_value=said({"intent": "staff"})) as chat:
            self.assertEqual(main.booking_intent("my eyes are red"), "staff")
        body = chat.call_args.args[0]
        self.assertEqual({k: v for k, v in body.items() if k != "messages"},
                         {"model": "qwen3.5:4b", "think": False, "stream": False, "format": "json",
                          "options": {"temperature": 0, "num_predict": 96}})
        self.assertEqual(body["messages"], [{"role": "system", "content": main.INTENT_PROMPT},
                                            {"role": "user", "content": "my eyes are red"}])
        self.assertEqual(chat.call_args.kwargs["priority"], model_gate.SCREEN)

    def test_a_passage_choice_waits_behind_the_screen(self):
        with patch.object(model_gate, "chat", return_value=said(1)) as chat:
            self.assertEqual(knowledge.pick("parking?", [{"id": 1}]), 1)
        self.assertEqual(chat.call_args.kwargs["priority"], model_gate.GUIDE)
        self.assertEqual(chat.call_args.args[0]["format"], {"type": "integer", "enum": [0, 1]})

    def test_every_failure_is_one_callers_already_handle(self):
        cases = [(httpx.ReadTimeout("slow"), httpx.ReadTimeout), (httpx.ConnectError("down"), model_gate.Unavailable),
                 (model_gate.Busy("full"), model_gate.Busy), (model_gate.Unavailable("open"), model_gate.Unavailable)]
        for raised, expected in cases:
            with self.subTest(raised=raised), patch.object(model_gate, "chat", side_effect=raised), \
                    self.assertRaises(expected):
                main.booking_intent("hello")
        for status in (404, 429, 500):
            with self.subTest(status=status), patch.object(model_gate, "chat", return_value=said({}, status)), \
                    self.assertRaises(httpx.HTTPError):
                main.booking_intent("hello")
        broken = httpx.Response(200, json={"message": {"content": "{not json"}})
        with patch.object(model_gate, "chat", return_value=broken), self.assertRaises(ValueError):
            main.booking_intent("hello")

    def test_another_dialogue_model_changes_only_dialogue_and_its_keys(self):
        keys = {purpose: model_memory.key(purpose, "hello") for purpose in model_memory.VERSIONS}
        models.dialogue.cache_clear()
        with patch.dict(os.environ, VOCURA_DIALOGUE_MODEL="qwen2.5:3b"):
            with patch.object(model_gate, "chat", return_value=said("Which department?")) as chat:
                models.ask("clarify", "system", "user", {"type": "string"}, 35)
                self.assertEqual(chat.call_args.args[0]["model"], "qwen2.5:3b")
                models.ask("classify", "system", "user", "json", 8)
                self.assertEqual(chat.call_args.args[0]["model"], "qwen3.5:4b")
            changed = {purpose for purpose in keys if model_memory.key(purpose, "hello") != keys[purpose]}
        self.assertEqual(changed, {"dialogue", "plan", "interpret", "answer"})

    def test_a_missing_model_is_reported_and_startup_goes_on(self):
        self.enterContext(patch.dict(models.state))
        with patch.object(model_gate, "warm") as warm, \
                patch.object(httpx, "get", return_value=httpx.Response(200, json={"models": []},
                                                                      request=httpx.Request("GET", "http://model"))), \
                self.assertLogs(level="ERROR"):
            models.warm()
        warm.assert_called_once_with("qwen3.5:4b")
        self.assertEqual(models.snapshot()["not_ready"], ["qwen3.5:4b"])

    def test_only_the_missing_model_is_named_and_the_check_is_fresh(self):
        self.enterContext(patch.dict(models.state))
        installed = {"models": [{"name": "qwen3.5:4b"}]}
        reply = lambda *a, **k: httpx.Response(200, json=installed, request=httpx.Request("GET", "http://model"))
        with patch.dict(os.environ, VOCURA_DIALOGUE_MODEL="qwen2.5:3b"), patch.object(httpx, "get", side_effect=reply):
            self.assertEqual(models.check(), ["qwen2.5:3b"])
            installed["models"].append({"name": "qwen2.5:3b"})
            self.assertEqual(models.check(), [])

    def test_the_main_model_setting_reaches_every_role_and_every_key(self):
        keys = {purpose: model_memory.key(purpose, "hello") for purpose in model_memory.VERSIONS}
        models.dialogue.cache_clear()
        settings = dataclasses.replace(models.router.settings, llm_model="qwen2.5:3b")
        with patch.dict(os.environ), patch.object(models, "router", mr.Router(models.registry, settings)):
            os.environ.pop("VOCURA_DIALOGUE_MODEL", None)
            self.assertEqual({models.version(role) for role in ("classify", "select_evidence", "plan", "clarify")},
                             {"ollama/qwen2.5:3b"})
            for purpose, key in keys.items():
                self.assertNotEqual(model_memory.key(purpose, "hello"), key)


if __name__ == "__main__":
    unittest.main()
