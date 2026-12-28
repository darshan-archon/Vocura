"""Small faults found while the 2.0-plus and 4.0 branches were joined. See docs/MERGE-2.0-PLUS.md."""
import asyncio
import os
import unittest
from unittest.mock import patch

import httpx

import dialogue_tools
import hospital_desk
import main
import model_gate
from test_hospital_link import ConnectedCase, SERVICE


class AudioCheck(ConnectedCase):
    """An "are you still there?" that nobody answered goes to staff; one that was answered does not."""
    def ask(self, **body):
        return self.client.post(f"/internal/calls/{self.call}/audio-check", headers=SERVICE,
                                json={"cue": "fading_speech", **body}).json()

    def waited(self):
        self.db.execute("UPDATE call_events SET at=at-interval '15 seconds' WHERE call_id=%s AND kind='audio.check_in'", (self.call,))

    def test_an_unanswered_check_calls_staff(self):
        self.new_call(patient=False)
        check = self.ask()["check_id"]
        self.waited()
        self.assertEqual(self.ask(check_id=check), {"action": "review"})

    def test_an_answered_check_does_not(self):
        """Judged by the order of events, not by clocks that two connections may have read a moment apart."""
        self.new_call(patient=False)
        check = self.ask()["check_id"]
        self.db.execute("UPDATE call_events SET at=at+interval '20 seconds' WHERE call_id=%s", (self.call,))
        self.turn("where can I park?")
        self.db.execute("UPDATE call_events SET at=at-interval '35 seconds' WHERE call_id=%s", (self.call,))
        self.db.execute("UPDATE turns SET at=at-interval '40 seconds' WHERE call_id=%s", (self.call,))
        self.assertEqual(self.ask(check_id=check), {"action": "ignore"})


class ModelWindow(unittest.TestCase):
    """Ollama cuts a request that is too long without saying so. The safety screen must never judge half a sentence."""
    body = {"model": "m", "messages": [{"role": "user", "content": "my chest hurts " * 200}], "options": {"num_predict": 8}}

    def test_a_request_that_may_not_fit_is_refused(self):
        with patch.dict(model_gate.OPTIONS, num_ctx=256), patch.object(httpx, "post") as post, self.assertRaises(ValueError):
            model_gate.chat(body=self.body)
        post.assert_not_called()

    def test_nothing_changes_without_the_setting(self):
        with patch.dict(model_gate.OPTIONS):
            model_gate.OPTIONS.pop("num_ctx", None)
            self.assertTrue(model_gate.fits(self.body["messages"], 8))


class GuideWording(unittest.TestCase):
    def test_topics_are_known_by_everyday_wording(self):
        for text, topics in (("how long does a discharge take", {"discharge"}), ("how long will it take to get discharged", {"discharge"}),
                             ("परामर्श शुल्क कितना है", {"consultation_fee"}), ("do you do vaccinations", {"vaccination"}),
                             ("can we get our child vaccinated", {"vaccination"})):
            with self.subTest(text=text):
                self.assertEqual(set(dialogue_tools.mentions(text)), topics)

    def test_two_questions_in_mixed_letters(self):
        self.assertEqual(set(dialogue_tools.mentions("discharge में कितना समय लगता है और fees कितनी है?")), {"discharge", "consultation_fee"})

    def test_yes_and_new_patient_is_one_answer(self):
        for text in ("yes, new patient", "yes new patient please", "yes, i am a new patient", "जी हाँ, नया मरीज़", "हाँ, मैं नया patient हूँ", "नए मरीज़ हैं"):
            with self.subTest(text=text):
                self.assertTrue(hospital_desk.NEW_REQUEST.fullmatch(text))
        for text in ("yes new patient with chest pain", "no, not a new patient", "yes, my new patient is bleeding"):
            with self.subTest(text=text):
                self.assertFalse(hospital_desk.NEW_REQUEST.fullmatch(text))

    def test_an_illness_is_not_a_topic(self):
        for text in ("how long does the discharge from my ear last", "how long will this discharge continue", "do you have a vaccine reaction ward"):
            with self.subTest(text=text):
                self.assertFalse({"discharge", "vaccination"} & set(dialogue_tools.mentions(text)))


class EngineSetting(unittest.TestCase):
    def test_the_old_setting_is_not_ignored_in_silence(self):
        async def start():
            async with main.lifespan(main.app):
                pass
        with patch.dict(os.environ, V2S_ENGINE="event"), self.assertLogs(level="WARNING") as log:
            asyncio.run(start())
        self.assertTrue(any("V2S_ENGINE has no effect" in line for line in log.output))


if __name__ == "__main__":
    unittest.main()
