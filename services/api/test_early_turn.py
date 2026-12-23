"""The caller's words may be worked on before the turn is over. That must leave no trace at all, whatever they say.
Also what the public page reads. Fictional patients, in-memory hospital."""
import os
from unittest.mock import patch
from uuid import uuid4

import ahead
import main
from test_hospital_link import SERVICE, ConnectedCase


class EarlyTurn(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="off", VOCURA_SPEAK="off"))
        self.enterContext(patch.object(main, "THINK_AHEAD", True))
        self.intent.return_value = "other"

    def trace(self):
        """Everything a turn could have changed."""
        return [self.db.execute(q, (self.call,)).fetchall() for q in (
            "SELECT count(*) FROM turns WHERE call_id=%s", "SELECT count(*) FROM bookings WHERE call_id=%s",
            "SELECT offered,paused,his_patient,wants_day FROM calls WHERE id=%s", "SELECT count(*) FROM handoffs WHERE call_id=%s",
            "SELECT stage,phone,purpose FROM hospital_sessions WHERE call_id=%s")]

    def rehearse(self, text):
        fetched = {}
        turn = main.Turn(call_id=self.call, turn_id=uuid4(), text=text)
        for _ in range(5):
            try:
                return main.rehearse(turn, fetched)
            except main.model_memory.NeedModel as need:
                fetched[need.purpose, need.digest] = "other"

    def test_a_rehearsed_turn_leaves_no_trace(self):
        self.new_call()
        self.turn("Book an ophthalmology appointment")
        self.turn("earliest")
        self.assertIsNotNone(self.offered())
        slots = dict(self.hospital.slots) if isinstance(self.hospital.slots, dict) else list(self.hospital.slots)
        before = self.trace()
        for text in ("yes confirm", "actually no, cancel it", "I want to speak to a person", "I have chest pain", "what are the visiting hours"):
            with self.subTest(text=text):
                self.rehearse(text)
                self.assertEqual(self.trace(), before)
        after = dict(self.hospital.slots) if isinstance(self.hospital.slots, dict) else list(self.hospital.slots)
        self.assertEqual(after, slots)

    def think(self, text, headers=SERVICE):
        return self.client.post("/internal/think", headers=headers, json={"call_id": self.call, "turn_id": str(uuid4()), "text": text})

    def test_only_the_voice_worker_may_ask_and_numbers_are_never_sent_ahead(self):
        self.new_call()
        with patch.object(ahead, "begin") as begin:
            self.assertEqual(self.think("hello", {"X-Service-Token": "wrong"}).status_code, 403)
            begin.assert_not_called()
            self.assertEqual(self.think("which doctor is free").status_code, 202)
            begin.assert_called_once()
            begin.reset_mock()
            for text in ("9876543210", "my number is nine eight seven six", "the code is 4 1 9 9 2 0"):
                self.think(text)
            begin.assert_not_called()

    def test_the_page_reads_what_the_receptionist_reads_and_nothing_private(self):
        for lang in ("en", "hi"):
            with self.subTest(lang=lang):
                page = self.client.get("/api/hospital/guide", params={"lang": lang}).json()
                self.assertEqual(set(page), {"facts", "departments"})
                self.assertTrue(page["departments"])
                for department in page["departments"]:
                    self.assertEqual(set(department), {"code", "name", "location", "doctors"})
                    for doctor in department["doctors"]:
                        self.assertEqual(set(doctor), {"name", "next"})
        self.assertEqual(self.client.get("/api/hospital/guide", params={"lang": "xx"}).status_code, 422)
