"""Reception turns through the API. Synthetic patients and isolated hospital only."""
import json
from unittest.mock import Mock, patch
from uuid import uuid4

import desk_dialogue
import orchestrator
import test_hospital_desk as journey
from test_hospital_link import ConnectedCase


# Reuse the journey client helpers without duplicating the existing suite.
class ConversationTests(ConnectedCase):
    spoken = journey.VoiceJourneyTests.spoken
    turn_full = journey.VoiceJourneyTests.turn_full
    known_caller = journey.VoiceJourneyTests.known_caller
    identify = journey.VoiceJourneyTests.identify

    def setUp(self):
        super().setUp()
        self.new_call(patient=False)
        self.spoken("book an appointment with Dr Rao")

    def state(self):
        return self.db.execute("""SELECT stage,failures,phone,patient,name,code_digest,offered
            FROM hospital_sessions h JOIN calls c ON c.id=h.call_id WHERE h.call_id=%s""",
            (self.call,)).fetchone()

    def test_first_voice_greeting_without_cloud(self):
        import os
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="0",VOCURA_CONVERSATION_ENGINE="unified"):
            for greeting in ("Hello? Hello?", "हैलो हैलो", "हैल हैलो", "हेलो हैलो", "हैो हैलो", "Hello, I need an appointment"):
                self.new_call(patient=False)
                self.spoken(greeting)
                row=self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                    (self.call,)).fetchone()[0]
                self.assertEqual(bool(row.get("public_greeting")), "appointment" not in greeting)

    def test_retail_question_preserves_partial_phone(self):
        self.spoken("98765")
        before=self.state()
        self.assertIn("shop",self.spoken("Is there a book store here?")["reply"])
        self.assertEqual(self.state(),before)
        self.assertIn("Is that right",self.spoken("43210")["reply"])

    def test_ambiguous_service_audio_requires_new_intent(self):
        import os, steps
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call(patient=False)
            self.intent.return_value="other"
            heard="Please Bokeh general medicine appointment"
            self.assertIn("reschedule",self.spoken(heard)["reply"])
            self.assertIsNone(self.state())
            self.assertFalse(steps.ambiguous_booking(heard.lower()+" i cannot breathe"))
            self.assertTrue(self.spoken("book an appointment with Dr Rao")["awaiting_digits"])

    def test_clipped_fee_after_parking_is_not_consultation(self):
        import os
        from control import recall
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call("hi-IN",patient=False)
            self.intent.return_value="other"
            self.spoken("हैलो हैलो")
            self.spoken("पार्किंग कहाँ है")
            reply=self.spoken("शुल्क कितना है")["reply"]
            self.assertIn("पार्किंग",reply)
            self.assertNotIn("500",reply)
            self.assertIsNone(self.state())
        self.assertIsNone(recall.resolve("शुल्क कितना है",[]))
        self.assertFalse(recall.resolve("शुल्क कितना है",[
            dict(public_brief="parking.location",public_extra="pharmacy.hours")]).topic)

    def test_equipment_is_not_entrance_access(self):
        import os
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call(patient=False)
            self.intent.return_value="other"
            self.spoken("Where are the public lifts located?")
            self.assertIn("wheelchair availability",self.spoken("Do you have a wheelchair available?")["reply"])
            self.assertIn("ramp",self.spoken("Where is the wheelchair accessible entrance?")["reply"])
            self.assertTrue(self.spoken("Do you have a wheelchair available? I cannot breathe")["triage"])

    def test_unclear_parking_does_not_begin_identity_or_swallow_distress(self):
        import os
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call("hi-IN",patient=False)
            self.intent.return_value="book"
            reply=self.spoken("विजिटर के लिए पार्क इन लोकेशन")
            self.assertIn("पार्किंग",reply["reply"])
            self.assertIsNone(self.state())
            self.assertTrue(self.spoken("सांस नहीं आ रही पार्किंग कितना है")["triage"])

    def test_unclear_spoken_subject_does_not_fall_back_to_opd(self):
        import os
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call("hi-IN",patient=False)
            self.intent.return_value="other"
            self.spoken("फार्मेसी कहाँ है")
            for phrase in ("कैडीन कितने समय में खुलती है","वहाँ वाली दुकान कब खुलती है"):
                self.assertIn("किस जगह",self.spoken(phrase)["reply"])
            self.assertTrue(self.spoken("सीने में दर्द है दुकान कब खुलती है")["triage"])

    def test_pharmacy_repair_and_directions(self):
        import os, public_dialogue as guide
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call("hi-IN",patient=False)
            self.intent.return_value="other"
            self.spoken("हैलो हैलो")
            self.assertIn("बिल",self.spoken("फ़ॉार्मेसी कहाँ है")["reply"])
            self.assertIn("बिल",self.spoken("दवा की दुकान का रास्ता कहाँ है?")["reply"])
            self.assertIn("खुलने",self.spoken("फ़ार्मेसी की कितनी बजाव प्राप्त होती है")["reply"])
            self.assertIn("खुलने",self.spoken("थार्मेसी की कितनी बजाव प्राप्त होती है")["reply"])
            self.assertIn("फार्मेसी",self.spoken("बंद होने का समय")["reply"])
            for unclear in ("हारमेसी की कितनी बजाव प्राप्त होती है","कैं्टींग कब खुलती है",
                            "हार्मेसी की कितनी बजाव प्राप्त होती है","फ़ार्मेसी कितनी बजावू रही हैं"):
                self.assertTrue(guide.unclear_hours(unclear),unclear)
                self.assertFalse(guide.unclear_hours(unclear+" सांस नहीं आ रही"))
            self.assertIn("बिल",self.spoken("फ़ॉर्मेसी कहाँ है")["reply"])
            self.assertFalse(guide.unclear_hours("थार्मेसी की कितनी बजाव प्राप्त होती है सांस नहीं आ रही"))
            self.assertIn("फार्मेसी",self.spoken("बंद होने का समय")["reply"])
            restart="फ़ार्मेसी की बात पर आप फ़ार्मेसी की कितनी बजा प्राप्त होती है"
            self.assertIn("खुलने",self.spoken(restart)["reply"])
            self.assertFalse(guide.unclear_hours(restart+" नहीं"))
            self.assertFalse(guide.unclear_hours("कैंटीन की बात पर आप फार्मेसी की कितनी बजा प्राप्त होती है"))
            self.assertFalse(guide.unclear_hours("फार्मेसी कितनी दवा प्राप्त होती है"))
            self.assertFalse(guide.unclear_hours("कैंटीन कितने बजे बेहोश हो गया"))
            broken="Pharmacy की खुली थी क्योंकि कितनी बजावों के पास थी"
            self.assertIn("बंद",self.spoken(broken)["reply"])
            self.assertIn("फार्मेसी",self.spoken("बंद होने का समय")["reply"])
            self.assertIn("बिल",self.spoken("दवा की दुकान कहाँ से पहुँच सकती है?")["reply"])
            self.assertIsNone(self.state())
            self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())
            for extra in (" दवा कितनी लूँ"," i cannot breathe"," 10 mg"," नहीं"," staff"):
                self.assertFalse(guide.unclear_hours(broken.lower()+extra))
            self.assertIn("112",self.spoken(broken+" सांस नहीं आ रही")["reply"])

    def test_dropped_reschedule_prefix_requires_clear_action(self):
        import os, steps
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call("hi-IN",patient=False)
            self.intent.return_value="other"
            result=self.spoken("मेरा अपॉइंटमेंट शेड्यूल करना है")
            self.assertIn("समय बदलना",result["reply"])
            self.assertFalse(result["awaiting_digits"])
            self.assertIsNone(self.state())
            self.assertTrue(self.spoken("मुझे अपनी अपॉइंटमेंट का समय बदलना है")["awaiting_digits"])
            self.assertEqual(self.db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s",
                                             (self.call,)).fetchone(),("reschedule",))
        self.assertTrue(steps.scheduling_fields("दो बाह बताइए","move"))
        for phrase in ("दो", "दो बाह बताइए नहीं", "दो बाह बताइए सांस नहीं आ रही"):
            self.assertFalse(steps.scheduling_fields(phrase,"move"))
        self.assertFalse(steps.scheduling_fields("दो बाह बताइए","phone"))

    def test_unknown_spoken_operation_cannot_start_identity_collection(self):
        import os
        with patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"):
            self.new_call("hi-IN",patient=False)
            self.intent.return_value="other"
            result=self.spoken("मेरा अपॉइंटमेंट विशेल करना है")
            self.assertFalse(result["awaiting_digits"])
            self.assertIsNone(self.state())
            self.assertTrue(self.spoken("मुझे अपनी अपॉइंटमेंट का समय बदलना है")["awaiting_digits"])

    def test_clipped_purpose_question_preserves_verification(self):
        reply = self.spoken("What do you need my number?")["reply"]
        self.assertIn("record", reply.lower())
        self.assertEqual(self.state()[:3], ("phone", 0, None))
        self.assertFalse(desk_dialogue.WHY.fullmatch("what do you need my number for i cannot breathe"))

    def test_declining_does_not_burn_attempts_or_use_old_fragments(self):
        self.spoken("98765")
        self.assertIn("comfortable", self.spoken("why u need my number")["reply"])
        declined = self.spoken("no")
        self.assertFalse(declined["awaiting_digits"])
        self.assertIn("stop asking", declined["reply"])
        self.assertEqual(self.state(), ("done", 0, None, None, None, None, None))
        self.assertIn("Ophthalmology", self.spoken("what departments do you have")["reply"])
        self.assertIn("comfortable", self.spoken("let's get back to booking")["reply"])
        self.assertFalse(self.spoken("yes", interrupted=True)["awaiting_digits"])
        self.spoken("resume booking")
        self.assertTrue(self.spoken("yes")["awaiting_digits"])
        self.assertNotIn("Is that right", self.spoken("43210")["reply"])

    def test_private_data_does_not_enter_the_dialogue_prompt(self):
        self.spoken("98765")
        plan = self.enterContext(patch("desk_dialogue.plan", return_value=["family"]))
        self.assertIn("patient's details", self.spoken("there are two of us and I am calling on their behalf")["reply"])
        self.assertEqual(self.state()[:3], ("phone", 0, "98765"))
        self.assertNotIn("98765", str(plan.call_args))
        self.assertTrue(plan.call_args.args[1]["partial"])
        self.assertIn("Is that right", self.spoken("43210")["reply"])

    def test_readback_aside_cannot_authorize_lookup(self):
        self.spoken("98888")
        self.spoken("88888")
        self.spoken("could i ask a question")
        self.assertIn("Was the number correct", self.spoken("yes")["reply"])
        self.assertEqual(self.state()[0], "confirm_phone")
        self.spoken("I prefer not to share that")
        self.assertIsNone(self.state()[2])

    def test_correct_devanagari_spelling_needs_another_readback(self):
        self.spoken("9988776655")
        self.spoken("yes")
        self.spoken("new patient")
        self.spoken("मेरा नाम प्रिय गुप्ता है")
        self.assertEqual(self.state()[4],"प्रिय गुप्ता")
        result=self.spoken("प्रिया गुप्ता")
        self.assertIn("प्रिया गुप्ता",result["reply"])
        self.assertEqual(self.state()[4],"प्रिया गुप्ता")
        self.assertEqual(self.state()[0],"confirm_name")
        self.assertIsNone(self.state()[3])

    def test_readback_refusal_is_never_a_new_name(self):
        self.spoken("9988776655")
        self.spoken("yes")
        self.spoken("new patient")
        self.assertEqual(self.state()[0], "name")
        self.enterContext(patch("desk_dialogue.plan", return_value=["unknown", "Are you asking about registration?"]))
        self.assertEqual(self.spoken("could you explain more")["reply"], "Are you asking about registration?")
        self.assertEqual(self.state()[4], None)
        self.spoken("please don't register me")
        self.assertEqual(self.state()[0], "done")
        self.assertIsNone(self.state()[4])

    def test_replayed_directory_question_cannot_book_or_count_twice(self):
        self.spoken("tomorrow morning")
        key = str(uuid4())
        for _ in range(2):
            answer = self.spoken("Actually before booking can you tell me what departments are available?", turn_id=key)
            self.assertIn("General Medicine", answer["reply"])
        row = self.db.execute("""SELECT period,preferred_date IS NOT NULL,(SELECT count(*) FROM turns
            WHERE turn_id=%s) FROM calls WHERE id=%s""", (key, self.call)).fetchone()
        self.assertEqual(row, ("morning", True, 1))
        self.assertEqual(self.state()[:2], ("phone", 0))
        self.assertTrue(self.spoken("back to booking")["awaiting_digits"])

    def test_clarify_and_return_from_unrelated_question(self):
        self.enterContext(patch("desk_dialogue.plan", return_value=["offtopic"]))
        self.assertIn("hospital reception", self.spoken("did you watch the match")["reply"])
        self.assertIn("mobile", self.spoken("yes")["reply"])
        self.assertEqual(self.state()[:2], ("phone", 0))

    def test_compound_asks_two_public_things_without_spending_an_attempt(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        with patch("knowledge.pick", return_value=1):
            reply = self.spoken("where is parking and why do you need my number")["reply"]
        self.assertIn("parking", reply.lower())
        self.assertRegex(reply, "hospital record|patient's record")
        self.assertEqual(self.state()[:2], ("phone", 0))

    def test_language_switch_and_stop(self):
        self.assertIn("रिकॉर्ड", self.spoken("आपको मेरा नंबर क्यों चाहिए")["reply"])
        self.assertRegex(self.spoken("मैं अपना नंबर नहीं देना चाहता")["reply"], r"दोबारा|नहीं माँगूँगी")
        self.assertFalse(self.spoken("what can you do")["awaiting_digits"])

    def test_hindi_capabilities_after_refusal(self):
        self.spoken("मैं अपना नंबर नहीं देना चाहता")
        self.intent.reset_mock()
        result=self.spoken("आप क्या कर सकते हो")
        self.assertRegex(result["reply"],"जानकारी|appointment|अपॉइंटमेंट")
        self.assertNotIn("मोबाइल",result["reply"])
        if orchestrator.enabled():  # legacy always runs its model screen
            self.assertNotIn("समझ नहीं",result["reply"])
            self.intent.assert_not_called()
        self.assertTrue(self.spoken("आप क्या कर सकते हो I can't breathe")["triage"])

    def test_policy_question_does_not_ask_for_the_number(self):
        reply = self.spoken("Why would you need a phone number?")["reply"]
        self.assertIn("record", reply)
        self.assertNotIn("ten digit", reply)
        self.assertIsNone(self.state()[2])

    def test_warning_during_objection_still_wins(self):
        self.assertTrue(self.spoken("I won't share that and I can't breathe")["triage"])
        self.assertIsNone(self.state()[6])

    def test_model_cannot_grant_consent_or_invent_patient_facts(self):
        for text in ("Dr Smith is free at noon", "Give me your OTP", "Can I book it?"):
            result = Mock(status_code=200)
            result.json.return_value = {"message": {"content": json.dumps({"act": "unknown", "ask": text})}}
            with patch("model_gate.chat", return_value=result):
                self.assertEqual(desk_dialogue.plan("question", {"language": "en-IN"}), ["unknown"])
        self.assertIsNone(self.state()[6])

    def test_no_booking_after_casual_yes_to_an_aside(self):
        _, phone = self.known_caller()
        self.spoken(phone)
        self.spoken("yes")
        self.spoken("2 april 1985")
        offer = self.spoken("Dr Anil Rao")
        self.assertTrue(offer["pending_offer"])
        original = self.state()[6]
        self.assertIn("Ophthalmology", self.spoken("what departments do you have")["reply"])
        self.assertIn("confirm", self.spoken("yes")["reply"])
        self.assertEqual(self.state()[6], original)
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("confirmed", self.spoken("yes confirm")["reply"])

    def test_model_never_overrules_the_safety_screen(self):
        self.intent.return_value = "staff"
        with patch("desk_dialogue.plan", side_effect=AssertionError("planner cannot suppress safety")):
            self.assertTrue(self.spoken("I need to ask you about a strange feeling")["triage"])

    def test_no_credential_request_after_language_switch_on_public_detour(self):
        self.spoken("can I ask a question")
        self.assertNotIn("मोबाइल", self.spoken("Hindi please")["reply"])
        self.assertEqual(self.spoken("English please")["reply"].count("Of course"), 1)
        self.assertEqual(self.state()[:2], ("phone", 0))

    def test_planner_failure_preserves_partial_number(self):
        self.spoken("98765")
        self.intent.return_value = "other"
        with patch("desk_dialogue.plan", side_effect=ValueError("malformed plan")):
            self.assertIn("continue", self.spoken("I was wondering about something unusual")["reply"])
        self.assertEqual(self.state()[:3], ("phone", 0, "98765"))

    def test_direct_human_request_cannot_be_lost_to_a_planner_timeout(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.spoken("could somebody else help us please")
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_anonymous_question_keeps_the_booking_optional(self):
        self.intent.return_value = "other"
        with patch("desk_dialogue.plan", side_effect=AssertionError("known privacy boundary")):
            answer = self.spoken("what if I want to stay anonymous")["reply"]
        self.assertIn("general questions", answer)
        self.assertEqual(self.state()[:3], ("phone", 0, None))

    def test_asking_about_current_task_is_not_a_policy_search(self):
        self.intent.return_value = "other"
        with patch("desk_dialogue.plan", side_effect=AssertionError("live task state is known")):
            status = self.spoken("I am confused about where we are in scheduling")["reply"]
            self.assertIn("identity check", status)
            steps = self.spoken("What do we need to do before you show the slots")["reply"]
            self.assertIn("patient record", steps)
            self.assertEqual(self.state()[:3], ("phone", 0, None))

    def test_waiting_for_a_relative_is_not_booking_for_them(self):
        self.intent.return_value = "other"
        self.spoken("98765")
        self.assertIn("Take your time", self.spoken("could we wait until my father arrives")["reply"])
        self.assertEqual(self.state()[:3], ("phone", 0, "98765"))
        answer = self.spoken("the appointment is for my father")["reply"]
        self.assertIn("patient's details", answer)
        self.assertIn("earlier digits", answer)
        self.assertEqual(self.state()[:3], ("phone", 0, None))
        self.assertNotIn("Is that right", self.spoken("43210")["reply"])

    def test_line_check_does_not_restart_the_interview(self):
        self.assertEqual(self.spoken("can you hear me")["reply"], "Yes, I am here.")
        self.assertEqual(self.state()[:3], ("phone", 0, None))

    def test_model_can_discuss_a_decision_without_committing_or_discarding_it(self):
        self.intent.return_value = "other"
        self.spoken("98765")
        question = "Would you like to discuss your options first?"
        with patch("desk_dialogue.plan", return_value=["decide", question]):
            answer = self.spoken("can we decide about this another day")["reply"]
        self.assertTrue(answer.endswith(question), answer)
        self.assertIn("haven't booked", answer)
        self.assertEqual(self.state()[:3], ("phone", 0, "98765"))
        self.assertIn("Is that right", self.spoken("43210")["reply"])

    def test_original_question_is_allowed_but_claims_are_not(self):
        for unsafe in ("Would you like to confirm your booking?", "What are your details?",
                       "Do you have your information?", "Your appointment is booked."):
            self.assertFalse(desk_dialogue.valid_question(unsafe))

        self.assertTrue(desk_dialogue.valid_question("Which part of the visit would you like help with?"))
        result = Mock(status_code=200)
        question = "Which department or service are you hoping to visit?"
        result.json.return_value = {"message": {"content": json.dumps({"act": "ask", "question": question})}}
        with patch("model_gate.chat", return_value=result):
            self.assertEqual(desk_dialogue.plan("unsure", {"language": "en-IN"}), ["unknown", question])
            self.assertEqual(desk_dialogue.plan("unsure", {"language": "hi-IN"}), ["unknown"])

    def test_public_explanation_not_repeat_and_no_lookup(self):
        self.intent.return_value = "other"
        first = self.spoken("can you tell me how this works")
        second = self.spoken("can you give me an idea of the steps")
        self.assertNotEqual(first["reply"], second["reply"])
        self.assertIn("registration", second["reply"])
        self.assertIn("new appointment", self.spoken("how do the different types of visits work")["reply"])
        self.assertEqual(self.state()[:3], ("phone", 0, None))

    def test_doctor_enquiry_after_refusal_does_not_collect_details(self):
        self.spoken("I won't give my number")
        self.intent.return_value = "other"
        answer = self.spoken("mujhe bas doctors ke baare mein jaanna tha")
        self.assertIn("Ophthalmology", answer["reply"])
        self.assertFalse(answer["awaiting_digits"])
        self.assertIsNone(self.state()[2])

class CallCompletion(ConnectedCase):
    spoken = journey.VoiceJourneyTests.spoken

    def test_clear_hindi_goodbye_never_enters_fragment_recovery(self):
        if not orchestrator.enabled():
            self.skipTest("unified only")
        self.intent.return_value="other"
        for closing in ("धन्यवाद अलविदा","शुक्रिया। अलविदा।"):
            self.new_call("hi-IN",patient=False)
            self.spoken("फार्मेसी कहाँ है")
            result=self.spoken(closing)
            self.assertNotIn("समाप्त करने",result["reply"])
            uid,meta=self.db.execute("SELECT turn_id,dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                     (self.call,)).fetchone()
            self.assertTrue(meta.get("farewell"),meta.get("decision"))
            receipt=self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                                     json=dict(turn_id=str(uid),phase="completed"))
            self.assertTrue(receipt.json().get("ended"))

    def test_public_misheard_hindi_close_requires_explicit_goodbye(self):
        if not orchestrator.enabled():
            self.skipTest("unified only")
        self.new_call("hi-IN",patient=False)
        self.intent.return_value="other"
        self.spoken("दवा की दुकान कब बंद होती है")
        self.assertIn("अलविदा",self.spoken("धन्यवाद अललीिदा")["reply"])
        for expected in (False,True):
            if expected:
                self.spoken("अलविदा")
            uid,meta=self.db.execute("SELECT turn_id,dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                     (self.call,)).fetchone()
            self.assertEqual(bool(meta.get("farewell")),expected)
            result=self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                                    json=dict(turn_id=str(uid),phase="completed"))
            self.assertEqual(bool(result.json().get("ended")),expected)

    def test_repeated_spoken_farewell_requires_heard_clarification(self):
        if not orchestrator.enabled():
            self.skipTest("unified only")
        self.intent.return_value="other"
        for playback,answer,expected in (("completed","अलवेदा",True),
                                         ("interrupted","अलवेदा",False),
                                         ("completed","अलवेदा एक और सवाल",False)):
            self.new_call("hi-IN",patient=False)
            self.spoken("फार्मेसी कहाँ है")
            self.assertIn("अलविदा",self.spoken("धन्यवाद अलदिदा")["reply"])
            def last():
                return self.db.execute("SELECT turn_id,dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                       (self.call,)).fetchone()
            uid,meta=last()
            self.assertFalse(meta.get("farewell"))
            self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                             json=dict(turn_id=str(uid),phase=playback)).raise_for_status()
            self.spoken(answer)
            uid,meta=last()
            self.assertEqual(bool(meta.get("farewell")),expected)
            if expected:
                res=self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                                     json=dict(turn_id=str(uid),phase="completed"))
                self.assertTrue(res.json()["ended"])

    def test_interrupted_goodbye_is_not_a_false_disconnect(self):
        if not orchestrator.enabled():
            self.skipTest("unified only")
        self.new_call(patient=False)
        self.intent.return_value="other"
        self.spoken("Where is the pharmacy located?")
        result=self.spoken("Thank you, goodbye.",interrupted=True)
        self.assertNotIn("Take care, goodbye",result["reply"])
        self.assertFalse(self.db.execute("SELECT closed_at FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        uid=str(uuid4())
        res=self.client.post("/internal/turn",headers=journey.SERVICE,json=dict(
            call_id=self.call,turn_id=uid,text="Goodbye.",bilingual=True))
        res.raise_for_status()
        receipt=self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                                 json=dict(turn_id=uid,phase="completed"))
        self.assertTrue(receipt.json().get("ended"))

    def test_farewell_playout(self):
        if not orchestrator.enabled():
            self.skipTest("unified only")
        for phase,follow in [("completed",False),("interrupted",False),("completed",True)]:
            self.new_call(patient=False)
            uid=str(uuid4())
            res=self.client.post("/internal/turn",headers=journey.SERVICE,json=dict(
                call_id=self.call,turn_id=uid,text="thanks, bye",bilingual=True))
            res.raise_for_status()
            if follow:
                self.spoken("book an appointment with Dr Rao")
            r=self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                               json=dict(turn_id=uid,phase=phase))
            r.raise_for_status()
            closed=phase=="completed" and not follow
            self.assertEqual(bool(r.json().get("ended")),closed,(r.json(),res.json()))
            for token,expected in [(uid,closed),(str(uuid4()),False)]:
                replay=self.client.post(f"/internal/calls/{self.call}/playback",headers=journey.SERVICE,
                                        json=dict(turn_id=token,phase="completed"))
                replay.raise_for_status()
                self.assertFalse(replay.json()["updated"])
                self.assertEqual(bool(replay.json().get("ended")),expected)
            self.assertEqual(self.db.execute("SELECT closed_at IS NOT NULL FROM calls WHERE id=%s",
                                            (self.call,)).fetchone()[0],closed)

    def test_uncertain_ordinal_repeats_without_selecting_or_transferring(self):
        self.new_call("hi-IN")
        self.intent.return_value="other"
        self.spoken("जनरल मेडिसिन")
        self.intent.return_value="clinical"
        answer=self.spoken("हर्स्ट वाले डॉक्टर प्लीज़")
        self.assertFalse(answer["triage"])
        self.assertIn("अनिल राव",answer["reply"])
        self.assertEqual(self.db.execute("SELECT offered,paused FROM calls WHERE id=%s",
                                        (self.call,)).fetchone(),(None,False))
        repair=self.spoken("फ़र्स्ट वाल एक डॉक्टर प्लीज़")
        self.assertFalse(repair["triage"])
        self.assertIn("अनिल राव",repair["reply"])
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        reply=self.spoken("हस वाले डॉक्टर प्लीज़")
        self.assertFalse(reply["triage"])
        self.assertIn("अनिल राव",reply["reply"])
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        self.assertTrue(self.spoken("हर्स्ट वाले डॉक्टर प्लीज़ मुझे सांस नहीं आ रही")["triage"])

    def test_speech_directory_hints_follow_the_authoritative_menu(self):
        self.new_call("hi-IN")
        self.intent.return_value="other"
        menu=self.spoken("जनरल मेडिसिन")
        self.assertTrue(menu.get("directory_prompt"))
        self.assertFalse(self.spoken("पहला डॉक्टर").get("directory_prompt"))

    def test_lost_halant_requires_a_complete_doctor_selection(self):
        import doctor_choice
        for phrase in ("फ़र्सट", "फ़र्सट वाले डॉक्टर नहीं", "फ़र्सट वाले डॉक्टर या दूसरा"):
            self.assertIsNone(doctor_choice.position(phrase))
        self.new_call("hi-IN")
        self.intent.return_value="other"
        self.spoken("जनरल मेडिसिन")
        self.spoken("फ़र्सट वाले डॉक्टर प्लीज़")
        clinic,slot=self.db.execute("SELECT clinic,offered FROM calls WHERE id=%s",(self.call,)).fetchone()
        self.assertEqual(clinic,"h-rao")
        self.assertIsNotNone(slot)

    def test_doctor_ordinal_not_reinterpreted_by_listener(self):
        self.new_call("hi-IN")
        self.intent.return_value="other"
        self.spoken("जनरल मेडिसिन")
        with patch("listen.ask", return_value={"meaning":"preference","say":""}) as listener:
            self.spoken("फ़र्सस्ट वाले डॉक्टर प्लीज़")
            listener.assert_not_called()
        clinic,slot=self.db.execute("SELECT clinic,offered FROM calls WHERE id=%s",(self.call,)).fetchone()
        self.assertEqual(clinic,"h-rao")
        self.assertIsNotNone(slot)

    def test_offer_beyond_first_page(self):
        import main
        self.new_call(patient=False)
        row=self.db.execute("""SELECT clinic,array_agg(starts ORDER BY starts) FROM schedulable_slots
            WHERE starts>now()+interval '1 day' GROUP BY clinic HAVING count(*)>12 LIMIT 1""").fetchone()
        self.assertIsNotNone(row)
        clinic,slots=row
        options=slots[7:10]
        self.db.execute("""UPDATE calls SET slots_asked=true,clinic=%s,slot_choices=%s
                      WHERE id=%s""",(clinic,options,self.call))
        panel=main.free_times(self.db,self.call,options[0])
        self.assertEqual(panel["slots"][:3],[main.iso(s) for s in options])
        self.assertEqual(panel["options"],panel["slots"][:3])
