"""Synthetic service-level checks for intent, corrections, clauses and safety."""
import os
from unittest import TestCase
from unittest.mock import patch

import enquiry
import hospital_fake
import read_plan
import test_hospital_desk
from test_hospital_link import ConnectedCase


class Properties(TestCase):
    def test_time_requires_an_unambiguous_interval_and_meridiem(self):
        fact="The desk is open from 10 a.m. to 4 p.m."
        self.assertTrue(enquiry.compare("At three in the afternoon?",fact))
        self.assertFalse(enquiry.compare("At nine in the morning?",fact))
        for query in ("Is it open at 3?", "after 4 pm", "tomorrow at 2 pm", "at 4 pm", "at 12:45 pm"):
            self.assertIsNone(enquiry.compare(query,fact))
        self.assertIsNone(enquiry.compare("at 3 pm","Hours vary by service."))

    def test_no_qualified_body_part_shortcut(self):
        for raw in ("which department for wrist pain after an accident", "clinic for bleeding knee",
                    "who treats severe shoulder pain", "doctor for shoulder pain and can't breathe",
                    "which clinic do I need for wrist pain and skin rash", "what tablets for hip pain",
                    "who handles leg pain and dizziness"):
            with self.subTest(raw=raw):
                self.assertIsNone(read_plan.screened_directory(raw))

    def test_unknown_tool_cannot_execute(self):
        from types import SimpleNamespace
        context=SimpleNamespace(purpose="",suspended=False)
        with patch.object(enquiry.tools,"draft",return_value={"meaning":"book"}):
            self.assertEqual(enquiry.interpret(None,"When?",context,["appointment_hours"],{}),"unclear")


class Understanding(ConnectedCase):
    spoken=test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        self.enterContext(patch.dict(hospital_fake.DEPARTMENTS[1],code="bone",name="Orthopaedics"))
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value="other"
        self.new_call(patient=False)

    def last(self):
        return self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                               (self.call,)).fetchone()[0]

    def session(self):
        return self.db.execute("SELECT stage,purpose FROM hospital_sessions WHERE call_id=%s",(self.call,)).fetchone()

    def test_indirect_change_needs_a_new_turn(self):
        with patch.object(enquiry.tools,"draft",return_value={"meaning":"reschedule_existing_visit"}):
            self.spoken("Could we push my visit back a week?")
        self.assertEqual(self.last().get("expects"),"change_visit")
        self.assertIsNone(self.session())
        self.spoken("yes please")
        self.assertEqual(self.session(),("phone","reschedule"))
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_pause_does_not_grant_consent(self):
        with patch.object(enquiry.tools,"draft",return_value={"meaning":"reschedule_existing_visit"}):
            self.spoken("Please shift the visit to a weekday.")
        # A direct imperative legitimately starts the verification draft.
        self.assertEqual(self.session(),("phone","reschedule"))
        self.spoken("I'm in public. Can we wait?")
        self.assertTrue(self.last().get("suspended"))
        self.assertEqual(self.session(),("phone","reschedule"))
        self.assertIsNone(self.db.execute("SELECT patient FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone()[0])

    def test_facility_qualifier_and_ordinary_payment_are_different(self):
        a=self.spoken("Will the chemist accept a debit card?")["reply"]
        self.assertIn("pharmacy",a)
        self.assertNotIn("accepts cash",a)
        self.assertIn("pharmacy_payment",self.last()["open"])
        b=self.spoken("What payment methods are accepted by the billing counter?")["reply"]
        self.assertIn("UPI",b)

    def test_pronoun_is_bound_to_facility(self):
        self.spoken("Where is the canteen?")
        reply=self.spoken("Will they take UPI there?")["reply"]
        self.assertIn("canteen",reply)
        self.assertNotIn("billing counter",reply)

    def test_property_follows_subject_switch_after_abstention(self):
        self.spoken("Do they accept credit cards at the pharmacy?")
        reply=self.spoken("And at billing?")
        self.assertIn("UPI",reply["reply"])
        self.assertIsNone(self.session())
        self.assertIn("canteen",self.spoken("How about the canteen?")["reply"])
        self.assertIsNone(self.session())

    def test_general_arrival_is_not_a_record_request(self):
        self.intent.return_value="book"
        with patch.object(enquiry.tools,"draft",return_value={"meaning":"arrival_instructions"}):
            line=self.spoken("Kal kitne baje pahunchna chahiye? Appointment 10 ki hai.")
        self.assertIn("15",line["reply"])
        self.assertIsNone(self.session())

    def test_two_sources_and_unverified_requirement(self):
        answer=self.spoken("Is a referral compulsory and where is the pharmacy?")["reply"]
        self.assertIn("referral",answer.lower())
        self.assertIn("pharmacy",answer.lower())
        self.assertIn("referral_requirement",self.last()["open"])
        self.assertEqual(len(self.last()["sources"]),2)
        self.assertIsNone(self.session())

    def test_time_comparison_uses_the_guide(self):
        reply=self.spoken("Does the canteen open at five in the morning?")["reply"]
        self.assertIn("outside",reply,str(self.last())[:850])
        self.assertIn("7",reply)

    def test_directory_only_does_not_request_identity(self):
        line=self.spoken("Which department do we need for a painful wrist?")["reply"]
        self.assertIn("Orthopaedics",line)
        self.assertIsNone(self.session())

    def test_human_and_warning_win_over_qualifiers(self):
        urgent=self.spoken("Can I pay by card in the pharmacy? My dad is not responding.")
        self.assertTrue(urgent["triage"])
        self.assertIsNone(self.session())

    def test_sibling_ellipsis_and_inverse_queries_do_not_overwrite(self):
        self.spoken("My older sister would prefer afternoons.")
        self.spoken("The younger one wants mornings.")
        self.assertIn("younger sister",self.spoken("Who wanted mornings")["reply"])
        self.assertIn("elder sister",self.spoken("Who wanted afternoons")["reply"])
        facts=self.last()["memory"]["facts"]
        self.assertEqual(facts["elder sister.period"]["value"],"afternoon")
        self.assertEqual(facts["younger sister.period"]["value"],"morning")
        self.assertIsNone(self.session())

    def test_tied_preferences_do_not_pick_a_single_person(self):
        self.spoken("My son wants evenings.")
        self.spoken("My daughter wants evenings.")
        reply=self.spoken("Which one preferred evenings?")["reply"]
        self.assertIn("son",reply)
        self.assertIn("daughter",reply)

    def test_qualified_followup_retains_priority(self):
        self.spoken("Can I pay by card at the canteen?")
        self.assertTrue(self.spoken("And at the pharmacy? My friend collapsed and won't wake up.")["triage"])

    def test_new_hindi_questions_and_language(self):
        q=self.spoken("दवा की दुकान सुबह छह बजे खुली रहेगी?")
        self.assertEqual(q["language"],"hi-IN")
        self.assertIn("बाहर",q["reply"])

    def test_administrative_compound_then_missing_records(self):
        q=self.spoken("Pehle batao kya laana hai aur doctor ki fees kitni hai?")
        self.assertIn("500",q["reply"])
        self.assertEqual(set(self.last()["topics"]),{"documents","consultation_fee"})
        r=self.spoken("Lekin purane papers ghar par hain")
        self.assertIn("missing_papers",self.last().get("open",[]))
        self.assertFalse(r["triage"])
        self.assertIsNone(self.session())

    def test_browse_without_opening_a_workflow(self):
        self.intent.return_value="book"
        with patch.object(enquiry.tools,"draft",return_value={"meaning":"list_doctors"}):
            self.spoken("Without booking, which doctors see patients in General Medicine?")
        self.assertIsNone(self.session())
        self.assertIn("directory",self.last()["topics"])

    def test_no_permission_when_interpretation_failed(self):
        self.intent.return_value="book"
        with patch.object(enquiry.tools,"draft",side_effect=ValueError("unavailable")):
            reply=self.spoken("Just check the General Medicine timings, do not book yet")
        self.assertIsNone(self.session())
        self.assertNotIn("mobile",reply["reply"])
        self.assertEqual(self.last()["mode"],"clarify")

    def test_permission_is_distinct_from_payment_method(self):
        r=self.spoken("Could we settle her bill with cash?")
        self.assertIn("proxy_payment",self.last()["open"])
        self.assertIn("payment_methods",self.last()["topics"])
        self.assertIsNone(self.session())

    def test_inline_switch_keeps_question_and_safety(self):
        import conversation
        self.assertIsNone(conversation.inline_language("can the doctor speak in hindi"))
        self.assertIsNone(conversation.inline_language("do not reply in english"))
        self.assertIsNone(conversation.inline_language("talk in hindi or speak in english"))
        self.assertEqual(conversation.inline_language("reply in hindi and tell me when to arrive"),"hi-IN")
        q=self.spoken("Answer in Hindi. My brother collapsed and won't wake up.")
        self.assertTrue(q["triage"])

    def test_direct_transfer_does_not_consume_a_warning(self):
        import conversation
        self.assertFalse(conversation.direct_staff("मुझे नर्स से बात करनी है सांस नहीं आ रही"))
        self.intent.return_value="other"  # a plain transfer request is not an emergency
        result=self.spoken("कृपया रिसेप्शन से बात कराइए")
        self.assertFalse(result["triage"])
        reason=self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s",(self.call,)).fetchone()
        self.assertEqual(reason,("Caller requested staff",))

    def test_no_seating_promises(self):
        self.spoken("My mother needs a wheelchair. Is there seating by check in?")
        self.assertIn("seating",self.last()["open"])
        self.assertIn("accessibility",self.last()["topics"])
        self.assertIsNone(self.session())

    def test_followup_on_unverified_detail_has_next_step(self):
        first=self.spoken("My mother needs a wheelchair. Is there seating by check in?")
        next_reply=self.spoken("Is a chair available there for people who can't stand?")
        self.assertNotEqual(first["reply"],next_reply["reply"])
        self.assertIn("staff",next_reply["reply"])

    def test_communication_access_and_urgent_precedence(self):
        self.spoken("मुझे समझने में मुश्किल होती है, मदद मिलेगी क्या?")
        self.assertIn("communication_help",self.last()["open"])
        self.assertIsNone(self.session())
        self.assertTrue(self.spoken("I have difficulty hearing. Please help, my father just collapsed and won't wake up.")["triage"])

    def test_destination_is_not_a_document(self):
        self.assertFalse(enquiry.destinations(["which counter should i report to for lab results"]))
        self.assertFalse(enquiry.destinations(["where should i collect my report"]))
        self.spoken("May I accompany my child and where do we check in?")
        self.assertEqual(set(self.last()["topics"]),{"companions","check_in"})
        self.spoken("Which counter should we report to?")
        self.assertEqual(self.last()["topics"],["check_in"])
        self.spoken("I don't need to pick up anything. I mean where do we check in?")
        self.assertEqual(self.last()["topics"],["check_in"])

    def test_pause_discards_unaccepted_consent(self):
        with patch.object(enquiry.tools,"draft",return_value={"meaning":"reschedule_existing_visit"}):
            self.spoken("Could we push my visit back a week?")
        self.assertEqual(self.last()["expects"],"change_visit")
        self.spoken("I'd prefer to call back later when I'm with my mother")
        self.assertEqual(self.last()["mode"],"pause")
        self.assertFalse(self.last().get("expects"))
        self.spoken("yes")
        self.assertIsNone(self.session())

    def test_memory_request_does_not_drop_independent_assertions(self):
        self.spoken("My mother prefers mornings and my father needs evenings. Could you remember those?")
        facts=self.last()["memory"]["facts"]
        self.assertEqual(facts["father.period"]["value"],"evening")
        self.assertEqual(facts["mother.period"]["value"],"morning")
        reply=self.spoken("Who prefers the evenings and who needs a morning slot?")["reply"]
        self.assertIn("evenings for your father",reply)
        self.assertIn("mornings for your mother",reply)
        self.assertIsNone(self.session())

    def test_questions_are_not_preferences(self):
        for text in ("Remember, does my brother want mornings?", "Remember my wife may want mornings or afternoons",
                     "My sister can't do afternoons, remember?", "Remember if my son is free in the morning?"):
            self.assertEqual(enquiry.memory.stated_pairs(text),{})

    def test_weekday_follows_public_hours(self):
        self.assertFalse(enquiry.timetable("क्या शनिवार को ओपीडी खुली है सांस नहीं आ रही"))
        self.assertFalse(enquiry.timetable("is the clinic open on monday I feel dizzy"))
        import natural
        for token,day in natural.SCHEDULE.items():
            if day in natural.WEEKDAYS:
                self.assertTrue(enquiry.timetable(f"क्या ओ पी डी {token} को खुली है"))
        self.assertFalse(enquiry.timetable("ओ पी डी मंडे को खुली है अभी सांस नहीं आ रही"))
        self.spoken("क्या शनिवार को ओपीडी खुली है?")
        self.assertIn("opd_hours",self.last()["topics"])
        self.spoken("गुरुवार को कितने बजे से?")
        self.assertIn("opd_hours",self.last()["topics"])
        self.assertIsNone(self.session())

    def test_background_visit_does_not_trigger_identification(self):
        self.intent.return_value="book"
        self.spoken("My father would like a consultation. Where do we pay?")
        self.assertIn("consultation_fee",self.last()["topics"])
        self.spoken("No appointment today. Can I use cash for that?")
        self.assertIn("payment_methods",self.last()["topics"])
        self.assertIsNone(self.session())

    def test_public_read_cannot_resolve_a_personal_charge(self):
        for text in ("Where can I pay my outstanding consultation balance?", "Where do I pay his bill?",
                     "Can I have a refund for my consultation?", "Where to drop off blood samples by taxi?"):
            self.assertIsNone(enquiry.visit_information(None,None,None,text.lower(),{},[]))

    def test_public_transport_question_after_parking(self):
        self.spoken("अस्पताल में पार्किंग कहाँ है?")
        self.spoken("टैक्सी से कहाँ उतरना है?")
        self.assertIn("directions",self.last()["topics"])
        self.assertIsNone(self.session())
