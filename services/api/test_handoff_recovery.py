"""Taking back a request for staff: only a plain, unclaimed one. Clinical and urgent requests stay with staff."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

import audit
import dialogue_state
import handoff_recovery as recovery
import main
from hindi import localize
from test_hospital_link import SERVICE, ConnectedCase

WIRED = hasattr(main, "handoff_recovery")
KINDS = audit.KINDS | {"handoff.withdrawn", "handoff.correction"}


class Recovery(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("audit.KINDS", KINDS))
        self.intent.return_value = "other"
        made = self.client.post("/api/calls", json={}).raise_for_status().json()
        self.call, self.secret = made["call"], made["close_secret"]

    def one(self, query):
        return self.db.execute(query, (self.call,)).fetchone()

    def ask(self, reason="Caller requested staff"):
        with self.db.transaction():
            main.request_handoff(self.db, self.call, reason)
        return self.one("SELECT attempt FROM handoffs WHERE call_id=%s")[0]

    def heard(self, text, screened=False):
        token = dialogue_state.begin()
        try:
            if screened:
                dialogue_state.step("intent", "model")
            recovery.heard(self.db, self.call, text)
        finally:
            dialogue_state.end(token)

    def correct(self, attempt=None):
        with self.db.transaction():
            return recovery.correct(self.db, self.call, main.archive_resolved, attempt=attempt)

    def paused(self):
        return self.one("SELECT paused FROM calls WHERE id=%s")[0]


class Rules(Recovery):
    def test_a_plain_request_can_be_taken_back_once(self):
        attempt = self.ask()
        self.heard("Can I talk to a real person please")
        self.assertEqual(recovery.mode(self.db, self.call), "withdraw")
        self.assertIsNone(self.correct(uuid4()))
        self.assertTrue(self.paused())
        self.assertEqual(self.correct(attempt), "resumed")
        self.assertFalse(self.paused())
        self.assertIsNone(self.one("SELECT offered FROM calls WHERE id=%s")[0])
        self.assertIsNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))
        self.assertIn("Caller withdrew", self.one("SELECT episode->>'resolution' FROM handoff_archive WHERE call_id=%s")[0])
        self.assertIsNone(self.correct(attempt))
        self.assertIsNone(recovery.mode(self.db, self.call))

    def test_a_clinical_or_urgent_request_is_only_noted(self):
        for reason in ("Urgency or distress", "Clinical question for staff", "Safety screening unavailable",
                       "Patient identity correction"):
            with self.subTest(reason=reason):
                self.setUp()
                self.ask(reason)
                before = self.one("SELECT reason, triage_at, attempt FROM handoffs WHERE call_id=%s")
                self.assertEqual(recovery.mode(self.db, self.call), "review")
                self.assertEqual([self.correct(), self.correct()], ["review", "review"])
                self.assertEqual(recovery.mode(self.db, self.call), "noted")
                self.assertTrue(self.paused())
                self.assertEqual(self.one("SELECT reason, triage_at, attempt FROM handoffs WHERE call_id=%s"), before)
                self.assertIn("Verify", self.one("SELECT context->>'Caller correction' FROM handoffs WHERE call_id=%s")[0])
                self.assertEqual(self.one("""SELECT count(*) FROM call_events WHERE call_id=%s
                    AND kind='handoff.correction'""")[0], 1)

    def test_an_urgent_upgrade_beats_an_older_button(self):
        old = self.ask()
        self.ask("Urgency or distress")
        self.assertIsNone(self.correct(old))
        self.assertEqual(self.correct(), "review")
        self.assertIsNotNone(self.one("SELECT triage_at FROM handoffs WHERE call_id=%s")[0])

    def test_words_nobody_screened_keep_the_request(self):
        for text in ("my arm feels weird, get me a human", "I have fever, connect me to a nurse", "Cough cough",
                     "मुझे बुखार है स्टाफ से बात कराओ"):
            with self.subTest(text=text):
                self.setUp()
                self.ask()
                self.heard(text)
                self.assertEqual(recovery.mode(self.db, self.call), "review")
                self.assertEqual(self.correct(), "review")
                self.assertTrue(self.paused())

    def test_a_screened_ordinary_remark_does_not_block_it_but_a_clinical_one_does(self):
        self.ask()
        self.heard("I only wanted to know about the parking", screened=True)
        self.heard("okay thanks")
        self.assertEqual(recovery.mode(self.db, self.call), "withdraw")
        self.heard("which tablet should I take", screened=True)
        self.assertEqual(recovery.mode(self.db, self.call), "review")

    def test_nothing_changes_once_staff_have_it_or_a_screen_is_running(self):
        self.ask()
        self.db.execute("INSERT INTO pending_screens(call_id,turn_id,input_digest) VALUES (%s,%s,'test')", (self.call, uuid4()))
        self.assertEqual((recovery.mode(self.db, self.call), self.correct()), (None, None))
        self.db.execute("DELETE FROM pending_screens WHERE call_id=%s", (self.call,))
        self.db.execute("UPDATE handoffs SET accepted_at=now() WHERE call_id=%s", (self.call,))
        self.assertEqual((recovery.mode(self.db, self.call), self.correct()), (None, None))
        self.assertTrue(self.paused())

    def test_a_request_staff_once_accepted_is_only_noted_after_its_release(self):
        attempt = self.ask()
        self.db.execute("UPDATE handoffs SET accepted_by='nurse1', accepted_at=now() WHERE call_id=%s", (self.call,))
        released = self.client.post(f"/api/calls/{self.call}/assist",
                                    json={"secret": self.secret, "action": "audio_failed", "attempt": str(attempt)})
        self.assertEqual(released.status_code, 200, released.text)
        self.assertEqual(recovery.mode(self.db, self.call), "review")
        self.assertEqual(self.correct(), "review")
        self.assertTrue(self.paused())
        self.assertIsNotNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s AND resolved_at IS NULL"))

    def test_a_disputed_identity_is_not_handed_back(self):
        self.ask()
        self.db.execute("UPDATE calls SET identity_disputed=true WHERE id=%s", (self.call,))
        self.assertEqual(self.correct(), "review")
        self.assertTrue(self.paused())

    def test_only_a_whole_sentence_takes_it_back(self):
        def say(text):
            return recovery.control(self.db, SimpleNamespace(call_id=self.call, text=text), main.archive_resolved)
        self.ask()
        for text in ("back to reception but my chest feels tight", "yes", "I don't need staff to tell me I am ill",
                     "it was a mistake to take those tablets", "this is an accident", "it was an accident", "गलती से हो गया",
                     "galti se ho gaya"):
            self.assertIsNone(say(text), text)
        self.assertEqual(say("Sorry, that was a mistake."), recovery.RESUMED)
        for text in ("cancel the staff request", "मुझे स्टाफ की ज़रूरत नहीं है", "galti se dab gaya", "I don't need staff anymore"):
            self.ask()
            self.assertEqual(say(text), recovery.RESUMED, text)
        self.ask("Urgency or distress")
        self.assertEqual(say("back to reception"), recovery.REVIEW)

    def test_the_replies_have_reviewed_hindi(self):
        for reply in (recovery.RESUMED, recovery.REVIEW):
            self.assertNotRegex(localize(reply), "[A-Za-z]|पुष्टि नहीं हो सकी")


@unittest.skipUnless(WIRED, "docs/v2s/PORT-WIRING.md is not applied to main.py yet")
class ThroughTheApi(Recovery):
    def post(self, path, **body):
        return self.client.post(f"/api/calls/{self.call}/{path}", json={"secret": self.secret, **body})

    def assist(self, action, **body):
        return self.post("assist", action=action, **body)

    def state(self):
        return self.post("transfer").raise_for_status().json()

    def say(self, text):
        response = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": text, "bilingual": True})
        return response.raise_for_status().json()

    def test_the_button_takes_back_a_request_and_keeps_the_draft(self):
        self.say("book an appointment")
        self.say("98765")
        attempt = self.assist("staff").json()["attempt"]
        self.assertEqual(self.state()["correctionMode"], "withdraw")
        self.assertEqual(self.assist("correct", attempt=attempt, secret="wrong").status_code, 404)
        self.assertEqual(self.assist("correct", attempt=str(uuid4())).status_code, 409)
        self.assertEqual(self.assist("correct").status_code, 409)
        self.assertEqual(self.assist("correct", attempt=attempt).json()["correction"], "resumed")
        self.assertNotIn("correctionMode", self.state())
        self.assertEqual(self.one("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s"), ("phone", "98765"))
        self.assertEqual(self.assist("correct", attempt=attempt).status_code, 409)

    def test_urgent_stays_urgent_and_public_questions_are_answered(self):
        old = self.assist("staff").json()["attempt"]
        current = self.assist("urgent").json()["attempt"]
        self.assertEqual(self.assist("correct", attempt=old).status_code, 409)
        self.assertEqual(self.say("can i pay by card")["reply"], "")
        noted = self.assist("correct", attempt=current).raise_for_status().json()
        self.assertEqual((noted["correction"], noted["correctionMode"], noted["urgentRecorded"]), ("review", "noted", True))
        self.assertIn("UPI", self.say("can i pay by card")["reply"])
        self.assertEqual(self.say("book an appointment")["reply"], "")
        self.assertTrue(self.paused())
        self.assertTrue(self.state()["urgentRecorded"])

    @unittest.skipUnless(hasattr(main, "wants_a_person"), "docs/v2s/PORT-WIRING.md, 1b")
    def test_the_screen_reads_a_request_with_other_words_and_staff_are_the_fallback(self):
        for text in ("my father is acting strange, I want a person", "मुझे चक्कर आ रहे हैं किसी से बात करा दो"):
            for answer, reason in (("staff", "Urgency or distress"), ("other", "Caller requested staff"),
                                   ("book", "Caller requested staff"), (httpx.ReadTimeout("down"), "Safety screening unavailable")):
                with self.subTest(text=text, answer=answer):
                    self.setUp()
                    self.intent.side_effect = answer if isinstance(answer, Exception) else None
                    self.intent.return_value = answer
                    self.say(text)
                    self.assertTrue(self.intent.called)
                    self.assertEqual(self.one("SELECT reason FROM handoffs WHERE call_id=%s")[0], reason)

    def test_by_voice(self):
        self.say("can i talk to a real person please")
        self.assertIn("back with reception", self.say("sorry that was a mistake")["reply"])
        self.assertFalse(self.paused())
        self.say("my arm feels weird get me a human")
        self.assertIn("noted the correction", self.say("back to reception")["reply"])
        self.assertTrue(self.paused())

    def test_a_new_concern_or_a_failed_screen_while_waiting_blocks_it(self):
        for text, failure in (("I'm coughing", None), ("which tablet should I take", None),
                              ("my father is acting strange since lunch", httpx.ReadTimeout("model unavailable"))):
            with self.subTest(text=text):
                self.setUp()
                attempt = self.assist("staff").json()["attempt"]
                self.intent.side_effect = failure
                self.say(text)
                self.assertEqual(self.assist("correct", attempt=attempt).json()["correction"], "review")
                self.assertTrue(self.paused())

    def test_a_lost_screen_is_not_a_voluntary_request(self):
        attempt = self.assist("staff").json()["attempt"]
        self.db.execute("INSERT INTO pending_screens(call_id,turn_id,input_digest) VALUES (%s,%s,'test')", (self.call, uuid4()))
        self.assertNotIn("correctionMode", self.state())
        self.assertEqual(self.assist("correct", attempt=attempt).status_code, 409)
        with self.db.transaction():
            main.recover_screens(self.db, self.call)
        self.assertEqual(self.state()["correctionMode"], "review")

    def test_a_warning_in_the_same_breath_still_wins(self):
        self.assist("staff")
        self.assertTrue(self.say("back to reception I can't breathe")["triage"])
        self.assertEqual(self.state()["correctionMode"], "review")


if __name__ == "__main__":
    unittest.main()
