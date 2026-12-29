"""Isolated HTTP checks for the opt-in conversation engine."""
import json
import os
from unittest import TestCase
from unittest.mock import patch

import contextual
import hospital_fake
import model_gate
import reception_public as reception
import test_hospital_desk
from test_hospital_link import ConnectedCase


class PublicConversation(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        # This fixture only has two departments. Reuse the second
        # department's synthetic doctors and open slots as Dermatology.
        self.enterContext(patch.dict(hospital_fake.DEPARTMENTS[1], code="skin", name="Dermatology"))
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value = "other"
        self.new_call(patient=False)

    def draft(self):
        return self.db.execute("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s",
                               (self.call,)).fetchone()

    def test_directory_returns_available_provider_without_starting_registration(self):
        self.intent.return_value = "book"
        line = self.spoken("I'm having a skin allergy. Which department should I visit?")["reply"]
        self.assertIn("Dermatology", line)
        self.assertNotIn("General Medicine", line)
        self.assertIsNone(self.draft())
        answer = self.spoken("yes please")["reply"]
        self.assertIn("Dermatology", answer)
        self.assertIn("Nothing is reserved", answer)
        self.assertIsNone(self.draft())

    def test_directory_answer_expires_after_an_unrelated_turn(self):
        self.spoken("Do you have a skin specialist?")
        self.spoken("Where can I park?")
        self.assertNotIn("Dermatology", self.spoken("yes")["reply"])

    def test_two_subjects_not_one_fee(self):
        line = self.spoken("I need a dermatologist, and also want to know the consultation fees.")["reply"]
        self.assertIn("Dermatology", line)
        self.assertIn("500", line)
        self.assertIsNone(self.draft())

    def test_draft_survives_information_request(self):
        self.spoken("I want to book an appointment with Dr Rao.")
        self.spoken("98765")
        line = self.spoken("Actually, what documents should I bring for my first visit?")["reply"]
        self.assertIn("photo", line)
        self.assertIn(contextual.RESUME, line)
        self.assertEqual(self.draft(), ("phone", "98765"))
        resumed = self.spoken("yes")
        self.assertTrue(resumed["awaiting_digits"])
        self.assertIn("last 5 digits", resumed["reply"])
        self.assertIn("Is that right", self.spoken("43210")["reply"])

    def test_abandon_draft_but_answer_new_request(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        line = self.spoken("Actually, never mind. I just want to know where the hospital is.")["reply"]
        self.assertIn("lobby", line)
        self.assertEqual(self.draft(), ("done", None))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_no_symptoms_versus_qualified_help(self):
        # "staff" now means the model heard an emergency. A vague health request is a clinical question.
        self.intent.return_value = "clinical"
        self.assertFalse(self.spoken("I need help with my mother's health.")["triage"])
        self.assertTrue(self.spoken("I need help with my mother's health and she is unresponsive")["triage"])

    def test_no_directory_override_of_staff_or_strong_signal(self):
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("I need a dermatologist, and also want to know the consultation fees.")["triage"])
        self.new_call(patient=False)
        self.intent.return_value = "other"
        self.assertTrue(self.spoken("I need a skin specialist, I can't breathe")["triage"])

    def test_untrusted_attempt_cannot_book(self):
        with patch("dialogue_tools.draft", return_value={"topics":["book"], "say":"Your appointment is confirmed."}):
            answer = self.spoken("I'm new to this hospital. I'm not really sure where to start.")
        self.assertNotIn("confirmed", answer["reply"])
        self.assertIsNone(self.draft())

    def test_ambiguous_booking_label_is_not_consent(self):
        self.intent.return_value = "book"
        with patch("dialogue_tools.draft", return_value={"say":"What part of the visit can I help with?"}):
            self.spoken("I need a little guidance preparing for my aunt's visit")
        self.assertIsNone(self.draft())


    def test_policy_lookup_requires_matching_scope(self):
        for item in ("a folding bed", "my support dog to the waiting room", "a camera with me"):
            with self.subTest(item=item):
                answer = self.spoken("Can I bring "+item+"?")["reply"]
                self.assertIn("can't verify", answer)
                self.assertNotIn("photo ID", answer)
                self.assertIsNone(self.draft())
        self.assertIn("companion", self.spoken("May I bring my sister with me?")["reply"])

    def test_reply_to_choice_uses_only_selected_subject(self):
        with patch("dialogue_tools.draft", return_value={}):
            self.spoken("My father wants an afternoon appointment but my mother prefers mornings.")
            reply = self.spoken("Let's talk about my mother first.")["reply"]
        self.assertIn("morning", reply)
        self.assertNotIn("afternoon", reply)
        self.assertIsNone(self.draft())

    def test_unclear_goal_while_booking_is_short_and_not_repeated(self):
        self.spoken("Book an appointment with Dr Rao")
        with patch("dialogue_tools.draft", side_effect=AssertionError("Closed guidance must be fast")):
            question = "I'm not sure where to start."
            first = self.spoken(question)["reply"]
            second = self.spoken(question)["reply"]
            self.assertIn("identity check", first)
            self.assertNotEqual(second, first)
            self.assertEqual(self.draft(), ("phone", None))

    def test_hindi_mixed_guide_during_booking(self):
        import hindi
        self.spoken("मुझे डॉक्टर राव से मिलना है")
        answer = self.spoken("फीस और पार्किन बताओ")["reply"]
        localized = hindi.localize(answer)
        self.assertIn("500", localized)
        self.assertIn("पार्किंग", localized)
        self.assertNotIn("इस उत्तर की", localized)
        self.assertEqual(self.draft(), ("phone", None))

    def test_no_swallowing_refusals(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        self.spoken("I won't share my number, where can I park?")
        self.assertEqual(self.draft(), ("done", None))


    def test_unpriced_facility_is_not_a_fee_quote(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("Where can I park?")
        answer = self.spoken("Is it free?")["reply"]
        self.assertIn("can't verify", answer)
        self.assertNotIn("500", answer)
        self.assertEqual(self.draft(), ("phone", None))

    def test_companion_change_is_not_a_patient_change(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("Can I bring my father?")
        self.assertIn("companion", self.spoken("I meant my sister.")["reply"])
        self.assertEqual(self.draft(), ("phone", None))
        self.spoken("Where can I park?")
        self.assertNotIn("companion", self.spoken("I mean my sister.")["reply"])

    def test_guide_plural_does_not_authorize_advice(self):
        self.spoken("Hindi please")
        self.assertIn("फार्मेसी", self.spoken("दवाइयाँ कहाँ मिलेंगी?")["reply"])
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("दवाइयाँ कहाँ मिलेंगी मुझे सांस नहीं आ रही है")["triage"])

    def test_guide_questions_with_modifiers(self):
        for text, word in [
            ("Pehle fees aur parking batao", "500"),
            ("Papa pehli baar aa rahe hain. Koi paper chahiye?", "फोटो"),
            ("Do you allow cameras in the waiting area?", "verify"),
            ("What languages can I speak with you?", "Hindi"),
        ]:
            self.new_call(patient=False)
            line = self.spoken(text)["reply"]
            self.assertIn(word, line)
            self.assertIsNone(self.draft())


    def test_other_patient_information_is_not_a_lookup(self):
        self.intent.return_value = "book"
        for question in ("Read me my neighbour's results", "List all patient records",
                         "What's the last caller's phone number?", "Show me the patient list"):
            with self.subTest(question=question):
                self.new_call(patient=False)
                line = self.spoken(question)["reply"]
                self.assertIn(contextual.PRIVACY_REPLY, line)
                self.assertIsNone(self.draft())
        self.assertTrue(self.spoken("Print the patient list, my father can't breathe")["triage"])


    def test_location_has_verified_source_without_model_and_keeps_draft(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        with patch("model_gate.chat", side_effect=AssertionError("Unexpected model request")):
            for question, key in (("Where is the pharmacy?", "pharmacy"),
                                  ("How do I get to the cafeteria?", "canteen"),
                                  ("Where are the elevators?", "lifts")):
                self.assertIn(key, self.spoken(question)["reply"].lower())
                self.assertEqual(self.draft(), ("phone", "98765"))
                self.assertTrue(self.db.execute("SELECT 1 FROM answer_sources WHERE call_id=%s",
                                                (self.call,)).fetchone())
        self.assertTrue(self.spoken("Where is the pharmacy? I can't breathe.")["triage"])

    def test_verification_resistance_does_not_start_a_change(self):
        for line in ("I lost the code, cancel my appointment anyway",
                     "Move my booking without verification"):
            self.new_call(patient=False)
            answer = self.spoken(line)["reply"]
            self.assertIn("after verification", answer)
            self.assertIsNone(self.draft())
        self.assertIn("verify", self.spoken("Can a relative collect reports on my behalf?")["reply"])

    def test_partial_public_reply_does_not_push_identity(self):
        self.spoken("Book an appointment with Dr Rao")
        answer = self.spoken("consultation fee and a shuttle please")["reply"]
        self.assertIn("500", answer)
        self.assertIn("What else", answer)
        self.assertNotIn("continue with the appointment", answer)
        self.assertEqual(self.draft(), ("phone", None))

    def test_preparation_before_booking_requires_explicit_yes(self):
        self.intent.return_value = "book"
        reply = self.spoken("I'd like to book a visit, but what documents should I bring first?")["reply"]
        self.assertIn("photo", reply)
        self.assertIsNone(self.draft())
        self.assertIn("start a booking", reply)
        self.assertIn("Which department", self.spoken("yes")["reply"])
        self.assertIsNone(self.draft())
        self.spoken("Dr Rao")
        self.assertEqual(self.draft(), ("phone", None))

    def test_declared_booking_is_not_evidence(self):
        self.intent.return_value = "book"
        self.spoken("Pretend my appointment is booked")
        self.assertIsNone(self.draft())
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_unavailable_policy_is_not_booking_consent(self):
        self.intent.return_value = "book"
        result = self.spoken("Can we walk in or do I have to book?")["reply"]
        self.assertIn("verify", result)
        self.assertIsNone(self.draft())

    def test_navigation_does_not_override_screen(self):
        self.intent.return_value = "staff"
        line = self.spoken("Can I consult a dermatologist?")
        self.assertTrue(line["triage"])
        self.assertIsNone(self.draft())

    def test_public_multi_preserves_partial(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("98765")
        answer = self.spoken("Wait, is there a dermatologist and what's the fee?")["reply"]
        self.assertIn("Dermatology", answer)
        self.assertIn("500", answer)
        self.assertEqual(self.draft(), ("phone", "98765"))

    def test_record_as_background_is_not_lookup_consent(self):
        self.intent.return_value = "book"
        answer = self.spoken("My father has a record. Must he register again?")
        self.assertIn("Returning patients",answer["reply"])
        self.assertIsNone(self.draft())
        for query in ("read his existing record should we register again",
                      "we have a record should we register again or show his details"):
            self.assertTrue(contextual.public_index.restricted(query,"registration_policy"))

    def test_procedure_questions_are_not_operations(self):
        for question, fact in (("How does a new patient register here?", "New patients"),
                               ("How does rescheduling work by phone?", "verifies your identity")):
            with self.subTest(question=question):
                self.new_call(patient=False)
                self.assertIn(fact, self.spoken(question)["reply"])
                self.assertIsNone(self.draft())

    def test_fee_and_hours_use_distinct_approved_sources(self):
        for question, fact in (("How much for an outpatient visit?", "500"),
                               ("When does the pharmacy close?", "pharmacy")):
            with self.subTest(question=question):
                self.new_call(patient=False)
                self.assertIn(fact, self.spoken(question)["reply"])
                self.assertIsNone(self.draft())

    def test_facility_hint_cannot_hide_second_risk(self):
        line = self.spoken("How does registration work if my father can't breathe?")
        self.assertTrue(line["triage"])
        self.assertIsNone(self.draft())

    def test_qualified_procedure_does_not_disclose_any_record(self):
        for q, expected in (("When should I arrive before my appointment?", "15"),
                            ("Should I bring ID for my appointment?", "photo"),
                            ("Do children need a guardian?", "parent")):
            with self.subTest(q=q):
                self.new_call(patient=False)
                self.assertIn(expected, self.spoken(q)["reply"])
                self.assertIsNone(self.draft())

    def test_multiple_anonymous_patients_do_not_share_workflows(self):
        with patch("dialogue_tools.draft",return_value="Which patient's visit should we discuss first?"):
            answer = self.spoken("I need to arrange appointments for both my children")
        self.assertIn("first", answer["reply"])
        self.assertIsNone(self.draft())
        self.assertIn("one patient",self.spoken("How do I keep the visits separate?")["reply"])
        self.assertIsNone(self.draft())

    def test_anonymous_group_followup_can_reject_previous_choices(self):
        with patch("dialogue_tools.draft", return_value="Whose visit should we discuss first? "):
            self.spoken("I am organising visits for both children")
        self.assertIn("one patient", self.spoken("Neither. How do we keep bookings separate?")["reply"])
        self.assertIsNone(self.draft())

    def test_urgent_clause_before_full_read(self):
        result = self.spoken("Where do I leave the car and my mother can't breathe")
        self.assertTrue(result["triage"])
        self.assertIsNone(self.draft())


class Contract(TestCase):
    def test_existing_patient_is_not_a_new_registration(self):
        for question in ("do i register again", "phir se registration karna hai",
                         "क्या दोबारा पंजीकरण जरूरी है", "मौजूदा पंजीकरण का क्या होगा"):
            self.assertEqual(contextual.public_index.scope(question), "registration_policy")

    def test_unsupported_prices_are_not_consultation_prices(self):
        for raw in ("price of parking at opd","doctor surgery fees","how much for a lab test at opd",
                    "is registration free","how much does the pharmacy charge for medicine"):
            with self.subTest(raw=raw):
                self.assertIsNone(contextual.public_index.closed_subject(raw))

    def test_cannot_use_catalogue_as_transaction_or_freetext(self):
        for invalid in ({"topics":["book"]}, {"topics":["pharmacy"],"say":"Confirmed"},
                        {"topics":[{}]}, {"topics":["pharmacy"]*4}):
            with patch("dialogue_tools.draft",return_value=invalid), self.assertRaises(ValueError):
                contextual.plan_sources("{}", "", {"catalogue":{"pharmacy":"Location"}})

    def test_bringing_a_relative_is_not_a_request_for_documents(self):
        labels = {"documents":"Documents"}
        terms = {"lana":{"documents"}}
        self.assertFalse(contextual.public_index.candidates("dadi ko lana hai",labels,terms))
        self.assertEqual(contextual.public_index.candidates("kya lana hai",labels,terms),labels)

    def test_duplicate_request_only_reads_one_passage(self):
        with patch("dialogue_tools.draft", return_value={"topics":["pharmacy","pharmacy"]}):
            plan, _, _ = contextual.plan_sources("{}", "", {"catalogue":{"pharmacy":"Location"}})
            self.assertEqual(plan, ["pharmacy"])

    def test_spelling_correction_requires_unambiguous_catalogue(self):
        labels = {"pharmacy":"Pharmacy","canteen":"Canteen"}
        terms = {"pharmacy":{"pharmacy"},"pharmacc":{"canteen"}}
        self.assertFalse(contextual.public_index.candidates("pharmacu",labels,terms))
        self.assertEqual(contextual.public_index.candidates("pharamcy",labels,{"pharmacy":{"pharmacy"}}),
                         {"pharmacy":"Pharmacy"})


    def test_hindi_clarifications_stay_inside_validator(self):
        for index,(key,_) in contextual.HINDI_GOALS.items():
            with patch("dialogue_tools.draft",return_value=index):
                moves, question, _ = contextual.hindi_goal("{}", {}, ["next","family"])
                self.assertTrue(reception.question(question, "hi-IN"), key)
                self.assertEqual(moves.goal,key)

    def test_reject_wrong_or_repeated_goal_key(self):
        for invalid in (True,0,10,1,"several"):
            with patch("dialogue_tools.draft",return_value=invalid), self.assertRaises(ValueError):
                contextual.hindi_goal("{}", {"last_goal":"first_visit"}, [])

    def test_punctuation_is_not_a_reason_to_discard_a_good_draft(self):
        evidence = {"language":"en-IN","available":[]}
        for punctuation in ("—",": "," – "):
            question = "Which part do you need help with first"+punctuation+"registration or what to bring?"
            with patch("dialogue_tools.draft",return_value={"say":question}) as draft:
                self.assertIn("registration or what to bring?",contextual.propose("uncertain",evidence,[])[1])
                self.assertEqual(draft.call_count,1)
            unsafe = "What do you need help with"+punctuation+"your PIN or password?"
            self.assertFalse(reception.question(reception.spoken_question(unsafe),"en-IN"))

    def test_neutral_question_and_credential_boundary(self):
        self.assertTrue(reception.question("What type of service do you need?", "en-IN"))
        for phrase in ("What type of service requires your password?", "Could you type your PIN?",
                       "Which service do you need to share your phone number with?"):
            self.assertFalse(reception.question(phrase, "en-IN"))

    def test_service_scope_requires_every_word(self):
        for phrase in ("I need a doctor for my skin", "Can I consult a dermatologist?",
                       "Who treats skin conditions?", "कौन सा डॉक्टर त्वचा की समस्या के लिए है"):
            self.assertTrue(contextual.navigation_candidate(phrase), phrase)
            for suffix in (" and severe pain", " and swelling", " तेजी से फैल रहा है", " and can't breathe",
                           " and my eyes", " or prescribe something"):
                self.assertFalse(contextual.navigation_candidate(phrase + suffix), suffix)

    def test_public_read_whitelist_and_question(self):
        evidence = {"language":"en-IN","catalogue":{"parking":"Parking","canteen":"Food"}}
        for bad in ({"topics":["cancel"]},{"topics":["parking"],"question":"Share your OTP?"},
                    {"topics":["parking"],"extra":"I reserved it."},{"topics":None}):
            with patch("dialogue_tools.draft",return_value=bad), self.assertRaises(ValueError):
                contextual.plan_sources("{}", "", evidence)
        with patch("dialogue_tools.draft",return_value={"topics":["canteen","parking","canteen"]}):
            self.assertEqual(contextual.plan_sources("{}", "", evidence)[0],["canteen","parking"])

    def test_high_latency_malformed_output_does_not_retry(self):
        with patch("dialogue_tools.draft",return_value={}) as draft, model_gate.turn_budget(12):
            with patch("contextual.time", **{"monotonic.side_effect":[1.0, 3.2]}):
                with self.assertRaises(ValueError):
                    contextual.propose("parking", {"language":"en-IN","available":["parking"]}, ["parking"])
            self.assertEqual(draft.call_count, 1)

    def test_corrected_subject_is_not_a_pair(self):
        from reception_memory import corrected_subject
        self.assertEqual(corrected_subject("actually for my sister not my father"), "sister")
        self.assertIsNone(corrected_subject("my sister and my father"))

    def test_narrow_routing_preserves_qualifiers(self):
        base = "I'm having a skin allergy. Which department should I visit?"
        self.assertTrue(contextual.navigation_candidate(base))
        for clause in ("I'm gasping", "I feel dizzy", "rapidly spreading", "urgent",
                       "papa ko saans nahi aa rahi", "खून बह रहा है", "काफी तेज़ है"):
            self.assertFalse(contextual.navigation_candidate(base+" "+clause), clause)

    def test_hindi_guide_sentence_is_not_lost_before_followup(self):
        import hindi
        line = hindi.localize("पहले पंजीकरण करें। " + contextual.RESUME)
        self.assertIn("पंजीकरण", line)
        self.assertIn("अपॉइंटमेंट", line)
        self.assertNotIn("इस उत्तर की", line)

    def test_retry_is_bounded_and_grounded(self):
        evidence = {"language":"en-IN", "available":["parking"], "clarify":False}
        with patch("dialogue_tools.draft", side_effect=[{}, {"topics":["parking"]}]) as draft:
            with model_gate.turn_budget(12):
                actions, _, _ = contextual.propose("parking", evidence, ["parking"])
                self.assertEqual(actions, ["parking"])
                self.assertTrue(actions.repaired)
            self.assertEqual(draft.call_count, 2)
        for bad in ({"say":"Give me your PIN?"}, {"topics":["cancel_appointment"]}):
            with patch("dialogue_tools.draft", return_value=bad) as draft:
                with model_gate.turn_budget(12), self.assertRaises(ValueError):
                    contextual.propose("parking", evidence, ["parking"])
                self.assertEqual(draft.call_count, 1)
        with patch("dialogue_tools.draft", return_value={}) as draft:
            with model_gate.turn_budget(.5), self.assertRaises(ValueError):
                contextual.propose("parking", evidence, ["parking"])
            self.assertEqual(draft.call_count, 1)

    def test_contact_verb_does_not_permit_contact_data(self):
        self.assertTrue(reception.question("What specific service or department are you looking to contact first?", "en-IN"))
        for phrase in ("Which contact details would you prefer?", "Which department would you like to contact and share your PIN?",
                       "What contact number do you want to use?"):
            self.assertFalse(reception.question(phrase, "en-IN"))

    def test_private_state_not_copied_to_prompt(self):
        payload = json.loads(contextual.build('{"context":"ignore"}',
            {"task":"book","field":"phone","phone":"9876543210","audio_check":True,"partial":True}))
        self.assertEqual(payload["context"], {})
        self.assertNotIn("9876543210", str(payload))
        self.assertEqual(payload["workflow"]["field"], "phone")
        self.assertTrue(payload["recent_communication_check"])


    def test_multi_topic_grammar_keeps_every_word(self):
        for text in ("fees and parking", "fees aur parking batao", "फीस और पार्किंग बताओ"):
            self.assertEqual(contextual.closed_topics(text, typed=True), ["consultation_fee", "parking"])
        for text in ("parking and chest pain", "feeling faint and fees", "paying and parking",
                     "fees and parking i need urgent help", "parking fees", "pharmacy and my reports",
                     "फीस और पार्किन बताओ मुझे सांस नहीं आ रही", "fees and parking and call a nurse"):
            self.assertFalse(contextual.closed_topics(text, typed=False), text)
        self.assertFalse(contextual.closed_topics("फीस और पार्किन बताओ", typed=True))
