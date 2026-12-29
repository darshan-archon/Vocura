"""Reproduce dropped corrections and lifecycle races against real HTTP and disposable SQL."""
from uuid import uuid4
from unittest.mock import patch

import httpx

import model_gate

import test_hospital_desk
from test_hospital_link import ConnectedCase


class CallerControlTests(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.intent.return_value = "other"
        data = self.client.post("/api/calls", json={}).raise_for_status().json()
        self.call = data["call"]
        self.secret = data["close_secret"]

    def post(self, path, **body):
        return self.client.post(f"/api/calls/{self.call}/{path}", json={"secret": self.secret, **body})

    def assist(self, action, **body):
        return self.post("assist", action=action, **body)

    def state(self):
        return self.post("transfer").raise_for_status().json()

    def one(self, query):
        return self.db.execute(query, (self.call,)).fetchone()

    def test_unclaimed_voluntary_request_can_resume_original_draft(self):
        self.spoken("book an appointment with Dr Rao")
        self.spoken("98765")
        attempt = self.assist("staff").json()["attempt"]
        self.assertEqual(self.state()["correctionMode"], "withdraw")
        self.assertEqual(self.assist("correct", attempt=attempt, secret="wrong").status_code, 404)
        self.assertEqual(self.assist("correct", attempt=str(uuid4())).status_code, 409)
        self.assertEqual(self.assist("correct").status_code, 409)
        self.assertEqual(self.assist("correct", attempt=attempt).json()["correction"], "resumed")
        self.assertIsNone(self.state()["phase"])
        self.assertEqual(self.one("SELECT paused,offered FROM calls WHERE id=%s"), (False, None))
        self.assertEqual(self.one("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s"), ("phone", "98765"))
        self.assertEqual(self.one("SELECT count(*) FROM handoff_archive WHERE call_id=%s"), (1,))
        self.assertEqual(self.assist("correct", attempt=attempt).status_code, 409)
        self.assertIn("UPI", self.spoken("can i pay by card")["reply"])

    def test_urgent_upgrade_blocks_stale_withdrawal_and_keeps_review(self):
        old = self.assist("staff").json()["attempt"]
        current = self.assist("urgent").json()["attempt"]
        self.assertEqual(self.assist("correct", attempt=old).status_code, 409)
        for _ in range(2):
            result = self.assist("correct", attempt=current).raise_for_status().json()
            self.assertEqual(result["correction"], "review")
            self.assertTrue(result["urgentRecorded"])
        self.assertEqual(self.state()["correctionMode"], "noted")
        self.assertEqual(self.one("SELECT count(*) FROM call_events WHERE call_id=%s AND kind='handoff.correction'"), (1,))
        self.assertTrue(self.one("SELECT context ? 'Caller correction' FROM handoffs WHERE call_id=%s")[0])
        self.assertIn("UPI", self.spoken("what about payment")["reply"])
        self.spoken("book an appointment with Dr Rao")
        self.assertTrue(self.one("SELECT paused FROM calls WHERE id=%s")[0])
        self.assertIsNone(self.one("SELECT 1 FROM bookings WHERE call_id=%s"))
        self.assertTrue(self.state()["urgentRecorded"])

    def test_interrupted_screen_cannot_be_withdrawn_as_a_voluntary_transfer(self):
        import main
        attempt = self.assist("staff").json()["attempt"]
        self.db.execute("INSERT INTO pending_screens(call_id,turn_id,input_digest) VALUES (%s,%s,'test')",
                        (self.call, uuid4()))
        self.assertNotIn("correctionMode", self.state())
        self.assertEqual(self.assist("correct", attempt=attempt).status_code, 409)
        main.recover_screens(self.db, self.call)
        self.assertEqual(self.state()["correctionMode"], "review")
        self.assertEqual(self.assist("correct", attempt=attempt).json()["correction"], "review")
        self.assertTrue(self.one("SELECT paused FROM calls WHERE id=%s")[0])

    def test_new_clinical_review_blocks_withdrawal_of_voluntary_request(self):
        attempt = self.assist("staff").json()["attempt"]
        self.spoken("I'm coughing")
        self.assertEqual(self.state()["correctionMode"], "review")
        self.assertEqual(self.assist("correct", attempt=attempt).json()["correction"], "review")
        self.assertTrue(self.one("SELECT paused FROM calls WHERE id=%s")[0])

    def test_hangup_must_be_reconfirmed_after_an_upgrade(self):
        self.assist("staff")
        self.spoken("end the call")
        self.assist("urgent")
        self.spoken("yes hang up")
        self.assertTrue(self.state()["urgentRecorded"])
        self.spoken("yes hang up")
        self.assertTrue(self.state()["ended"])

    def test_hindi_hangup_requires_a_second_turn(self):
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
        self.assist("staff")
        self.assertIn("बंद", self.spoken("कॉल बंद करो")["reply"])
        self.assertNotIn("ended", self.state())
        self.spoken("हाँ कॉल बंद करो")
        self.assertTrue(self.state()["ended"])

    def test_slow_screen_skips_optional_second_decode_only(self):
        with patch("model_gate.PLACES", model_gate.Places(1)), patch("dialogue_tools.DRAFT_SECONDS", 0), \
                patch("desk_dialogue.plan", side_effect=AssertionError("no second decode")):
            text = self.spoken("My family is travelling and we are trying to organise the trip")["reply"]
            self.assertRegex(text, r"directions|Taxis and autos|main lobby")
            self.assertIn("what to bring", text)
            self.intent.assert_called_once()
            self.assertIsNone(self.one("SELECT 1 FROM hospital_sessions WHERE call_id=%s"))
            self.assertTrue(self.spoken("I can't breathe")["triage"])

    def test_no_reclaim_after_a_desk_accepts(self):
        attempt = self.assist("staff").json()["attempt"]
        self.db.execute("UPDATE handoffs SET accepted_at=now() WHERE call_id=%s", (self.call,))
        self.assertNotIn("correctionMode", self.state())
        self.assertEqual(self.assist("correct", attempt=attempt).status_code, 409)
        self.spoken("back to reception")
        self.assertTrue(self.one("SELECT paused FROM calls WHERE id=%s")[0])

    def test_spoken_hangup_preserves_urgent_record_and_is_idempotent(self):
        self.assist("urgent")
        self.assertIn("yes, hang up", self.spoken("please end the call")["reply"])
        self.assertIn("yes, hang up", self.spoken("Confirm and call.")["reply"])
        self.assertIn("yes, hang up", self.spoken("yes")["reply"])
        self.assertNotIn("ended", self.state())
        self.spoken("confirm end call", interrupted=True)
        self.assertNotIn("ended", self.state())
        self.spoken("yes end the call")
        self.assertTrue(self.state()["ended"])
        self.assertEqual(self.post("transfer", secret="other").status_code, 404)
        self.assertTrue(self.post("end").json()["ended"])
        self.assertEqual(self.one("SELECT ended_at IS NOT NULL,triage_at IS NOT NULL,resolved_at IS NULL "
                                  "FROM handoffs WHERE call_id=%s"), (True, True, True))

    def test_explicit_private_preference_stops_collection_even_during_outage(self):
        self.spoken("book an appointment with Dr Rao")
        self.spoken("98765")
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("stop asking", self.spoken("I'd prefer to keep my information private for now")["reply"])
        self.assertEqual(self.one("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s"), ("done", None))
        self.assertIsNone(self.state()["phase"])

    def test_old_hangup_prompt_never_closes_on_late_confirmation(self):
        self.assist("staff")
        self.spoken("end the call")
        self.db.execute("UPDATE turns SET at=at-interval '45 seconds' WHERE call_id=%s", (self.call,))
        self.spoken("confirm end call")
        self.assertNotIn("ended", self.state())

    def test_urgent_words_override_hangup_or_correction(self):
        self.assist("staff")
        self.spoken("end the call")
        self.spoken("confirm end call I can't breathe")
        self.assertTrue(self.state()["urgentRecorded"])
        self.assertEqual(self.state()["correctionMode"], "review")

    def test_compound_correction_keeps_urgent_review(self):
        self.assist("urgent")
        reply=self.spoken("No, that was a mistake. I'm fine. Please go back to reception.")
        self.assertIn("noted",reply["reply"])
        self.assertTrue(self.state()["urgentRecorded"])
        self.assertEqual(self.state()["correctionMode"],"noted")

    def test_correction_cannot_consume_unknown_words(self):
        import handoff_recovery as rec
        from speech_rules import surface
        for text in ("I'm fine", "I'm fine but I have chest pain", "back to reception I'm not okay",
                     "it was a mistake I feel faint", "I'm fine go back to reception she fell"):
            self.assertFalse(rec.correction_request(surface(text)))
        self.assist("staff")
        self.assertIn("back with reception",self.spoken("That was a misunderstanding.")["reply"])

    def test_voice_can_explain_a_misunderstanding(self):
        self.assist("staff")
        self.assertIn("back with reception", self.spoken("back to reception")["reply"])
        self.assertIsNone(self.state()["phase"])
        self.assist("urgent")
        reply = self.spoken("no I meant payment")
        self.assertIn("UPI", reply["reply"])
        self.assertTrue(self.state()["urgentRecorded"])

    def test_audio_collision_clarifies_before_a_model_or_a_write(self):
        self.spoken("book an appointment with Dr Rao")
        self.spoken("98765")
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        for text in ("What about peeing?", "What about Ping?"):
            self.assertIn("health concern", self.spoken(text)["reply"])
            self.assertIn("UPI", self.spoken("payment")["reply"])
            self.assertIsNone(self.state()["phase"])
            self.assertEqual(self.one("SELECT phone,failures FROM hospital_sessions WHERE call_id=%s"), ("98765", 0))

    def test_recognizer_breath_for_breathe_is_still_urgent_without_a_model(self):
        self.intent.side_effect = AssertionError("warning must precede any model")
        for phrase in ("I cannot breath", "he can't breath", "cant breath",
                       "I meant payment but I can not breath", "struggling to breath"):
            with self.subTest(text=phrase):
                self.new_call(patient=False)
                self.assertTrue(self.spoken(phrase)["triage"])

    def test_collision_must_not_hide_a_possible_symptom(self):
        self.spoken("What about Ping?")
        self.assertTrue(self.spoken("Actually I have chest pain")["triage"])
        self.assertTrue(self.state()["urgentRecorded"])

    def test_repeat_ambiguous_sound_reaches_review(self):
        self.spoken("what about peeing")
        self.spoken("what about peeing")
        self.assertTrue(self.state()["phase"])
        self.assertFalse(self.state()["urgentRecorded"])

    def test_no_question_frame_hides_urgent_content(self):
        for text in ("Can I use a card I can't breathe", "I'm not sure how to start I have chest pain",
                     "no i meant payment but I can't breathe", "what about peeing my chest hurts"):
            with self.subTest(text=text):
                self.new_call(patient=False)
                self.assertTrue(self.spoken(text)["triage"])

    def test_optional_generation_yields_capacity_to_the_screen(self):
        gate = model_gate.Places(2)
        self.assertTrue(gate.acquire(priority=model_gate.SCREEN))
        self.assertFalse(gate.acquire(priority=model_gate.DRAFT, blocking=False))
        self.assertTrue(gate.acquire(priority=model_gate.SCREEN, blocking=False))
        gate.release()
        gate.release()
        self.assertTrue(gate.acquire(priority=model_gate.DRAFT, blocking=False))
        gate.release()

    def test_what_a_caller_wants_is_read_on_a_busy_line_too(self):
        """Six Hindi callers at once: the question "what do they want?" was refused as soon as one other caller had a
        place at the model, and the caller heard "I didn't catch part of that". It has to wait its turn instead."""
        import threading
        import dialogue_tools
        import pass_on
        import turn_plan
        answer = httpx.Response(200, json={"message": {"content": '{"kind": "other"}'}}, request=httpx.Request("POST", "http://model"))
        for ask in (lambda: turn_plan.ask_model("kal subah Dr Rao ke saath time chahiye", {}),
                    lambda: dialogue_tools.draft({"type": "object"}, "p", "t", 10), lambda: pass_on.sorted_by_model("hello")):
            for size in (1, 2):
                gate = model_gate.Places(size)
                with self.subTest(size=size), patch("model_gate.PLACES", gate), patch("model_gate.BREAKER", model_gate.Breaker()), patch("model_gate.post", return_value=answer) as post, \
                        patch.dict("os.environ", OLLAMA_URL="http://model"):
                    for _ in range(size):
                        self.assertTrue(gate.acquire(priority=model_gate.SCREEN))
                    threading.Timer(.2, gate.release).start()
                    self.assertTrue(ask())
                    post.assert_called_once()

    def test_hindi_pause_on_ctc_variants_does_not_consume_a_number(self):
        self.spoken("book an appointment with Dr Rao")
        self.spoken("98765")
        self.intent.side_effect = AssertionError("closed pause")
        for phrase in ("एक सेकेड प्लीज़", "एक सेकेणड प्लीज़"):
            self.assertIn("time", self.spoken(phrase)["reply"])
            self.assertEqual(self.one("SELECT phone,failures FROM hospital_sessions WHERE call_id=%s"), ("98765", 0))
        self.assertTrue(self.spoken("एक सेकेड प्लीज़ मुझे सांस नहीं आ रही है")["triage"])

    def test_read_only_question_admission_is_closed_over_the_entire_input(self):
        import dialogue_tools
        for topic, phrase in {
                "lifts": "will there be a lift inside",
                "accessibility": "my sister uses a wheelchair is there a ramp",
                "documents": "do both of us need to bring any documents",
                "companions": "can my friend accompany me",
                "insurance": "who can i ask about insurance paperwork",
                "arrival": "how early should we arrive"}.items():
            self.assertEqual(dialogue_tools.public_question(phrase), topic)
            for extra in ("i cannot breathe", "दर्द", "i fell", "urgent", "help", "i feel dizzy",
                          "no", "confirm", "cancel", "please get staff"):
                self.assertIsNone(dialogue_tools.public_question(phrase + " " + extra))
        self.assertIsNone(dialogue_tools.public_question("what if the wheelchair ramp is broken"))

    def test_travel_context_is_not_permission_to_collect_identity(self):
        self.intent.return_value = "book"
        reply = self.spoken("My brother is driving us and I have to make arrangements")["reply"]
        self.assertIn("parking", reply)
        self.assertNotIn("mobile", reply)
        self.assertIsNone(self.one("SELECT 1 FROM hospital_sessions WHERE call_id=%s"))
        self.assertIn("Which department", self.spoken("Before travelling I would like to book an appointment")["reply"])

    def test_logistics_cannot_override_safety_screen(self):
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("Something is different about our trip today")["triage"])

    def test_opening_and_directions_are_not_identity_requests(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("mind", self.spoken("Hello, can you answer some general questions?")["reply"])
        self.assertIn("Where", self.spoken("How do we get around the building?")["reply"])
        self.assertIn("500", self.spoken("I'd like to know how much an OPD consultation costs")["reply"])
        self.assertIn("UPI", self.spoken("What are our options for paying?")["reply"])
        self.assertIn("Visiting hours", self.spoken("We also need to know about visiting hours")["reply"])
        self.assertIsNone(self.one("SELECT 1 FROM hospital_sessions WHERE call_id=%s"))
        self.assertTrue(self.spoken("What are my options for paying, my chest hurts")["triage"])

    def test_a_location_cannot_stand_in_for_equipment_availability(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        answer = self.spoken("Where could we borrow a wheelchair at the hospital?")["reply"]
        self.assertRegex(answer, r"can't confirm wheelchair availability|step-free entrance|ramp")
        self.assertNotRegex(answer, r"wheelchairs? (?:is|are) available")   # a location is not equipment availability
        self.assertIn("outpatient reception", answer)
        self.assertIn("500", self.spoken("How much would you charge for my consultation?")["reply"])
        self.assertIn("500", self.spoken("What is the cost for an outpatient consultation?")["reply"])
        self.assertIn("UPI", self.spoken("Are debit cards accepted here?")["reply"])
        self.assertTrue(self.spoken("Can you get me a wheelchair, I can't breathe")["triage"])

    def test_a_process_question_must_not_start_booking(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("mind", self.spoken("Hi, is it alright if I ask a couple of things before I decide?")["reply"])
        self.assertIn("department", self.spoken("I wouldn't know which doctor to ask for honestly")["reply"])
        self.assertIn("General Medicine", self.spoken("Could you tell me which departments you have first?")["reply"])
        reply = self.spoken("Alright, if I just want an appointment, how does that work?")["reply"]
        self.assertIn("record", reply)
        self.assertIsNone(self.one("SELECT 1 FROM hospital_sessions WHERE call_id=%s"))
        self.assertIsNone(self.state()["phase"])

    def test_payment_correction_must_not_swallow_negation_or_pain(self):
        self.spoken("book an appointment with Dr Rao")
        self.spoken("what about ping")
        self.spoken("I said pain")
        self.assertTrue(self.state()["phase"])
        self.assertIsNone(self.one("SELECT 1 FROM bookings WHERE call_id=%s"))

    def test_process_questions_under_pressure_keep_draft(self):
        self.spoken("book an appointment with Dr Rao")
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        with patch("desk_dialogue.plan", side_effect=httpx.ReadTimeout("loaded")):
            self.assertIn("identity check", self.spoken("I'm finding this a little confusing")["reply"])
        self.assertIn("hospital", self.spoken("What if I wanted to ask about the hospital first?")["reply"])
        self.assertIn("500", self.spoken("How much does a consultation cost?")["reply"])
        self.assertIn("canteen", self.spoken("Where can I get coffee?")["reply"])
        self.assertEqual(self.one("SELECT stage,failures FROM hospital_sessions WHERE call_id=%s"), ("phone", 0))
