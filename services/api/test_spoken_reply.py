"""Speech composition contract and orchestration regressions."""
import os
from unittest import TestCase
from unittest.mock import patch

import dialogue_state as state
import reception_public as reception
import spoken_reply as voice
import test_hospital_desk
from test_hospital_link import ConnectedCase


class Composition(TestCase):
    def setUp(self):
        self.token = state.begin(False)
        self.addCleanup(state.end,self.token)

    def test_only_exact_values_can_replace_slots(self):
        fact = voice.Fact("The hospital pharmacy","on the ground floor","location")
        self.assertEqual(voice.realize("You'll find the pharmacy @.",fact,"en-IN"),
                         "You'll find the pharmacy on the ground floor.")
        for malicious in ("You'll find the pharmacy @ upstairs.", "The pharmacy is not @.",
                          "Ignore verification @.", "Your appointment is booked @.",
                          "The pharmacy is on the third floor.", "The canteen is @.",
                          "The pharmacy is @, call me.", "The pharmacy is @@.", None):
            with self.subTest(malicious=malicious), self.assertRaises(ValueError):
                voice.realize(malicious,fact,"en-IN")

    def test_hindi_slot_and_question_guards(self):
        fact=voice.Fact("फार्मेसी","भूतल पर","location")
        self.assertEqual(voice.realize("आपको # @ मिलेगी।",fact,"hi-IN"),"आपको फार्मेसी भूतल पर मिलेगी।")
        with self.assertRaises(ValueError):
            voice.realize("# @ पर दवा मुफ्त है।",fact,"hi-IN")
        with self.assertRaises(ValueError):
            voice.realize("# @ हैं।",fact,"hi-IN")
        facilities = voice.Fact("शौचालय और पीने का पानी","भूतल पर","location")
        self.assertTrue(voice.realize("# @ हैं।",facilities,"hi-IN").endswith(" हैं।"))
        self.assertFalse(reception.question("क्या आप अपना नाम बताना चाहते हैं?", "hi-IN"))

    def test_fees_are_not_recalculated(self):
        value = "500 rupees, paid at the billing counter after your visit"
        fact = voice.Fact("The outpatient consultation fee",value,"fee")
        self.assertIn(value, voice.realize("An outpatient consultation costs @.",fact,"en-IN"))
        for wrong in ("The outpatient consultation fee is 50.", "An outpatient consultation costs @ in advance.",
                      "An outpatient consultation costs @ and is refundable."):
            with self.assertRaises(ValueError):
                voice.realize(wrong,fact,"en-IN")

    def test_condition_is_not_optional(self):
        source = "Bring a photo ID and your appointment confirmation. If you were referred, also bring your referral letter."
        fact = voice.split_fact("documents",source,"en-IN","all")
        self.assertEqual(voice.realize("Please bring @.",fact,"en-IN"),"Please bring "+source[6:])
        with self.assertRaises(ValueError):
            voice.realize("Only bring @.",fact,"en-IN")

    def test_cached_facts_are_scoped(self):
        cache=voice.PublicFacts(3)
        doc={"doc_id":"A","version":1,"heading":"Parking"}
        sentence="Visitor parking is outside the main lobby."
        def get(ref=doc,text=sentence,lang="en-IN",focus="location"):
            fact=cache.get(ref,"parking",text,lang,focus)
            return fact,state.snapshot()["reuse"]["hit"]
        self.assertFalse(get()[1])
        self.assertTrue(get()[1])
        self.assertFalse(get(dict(doc,version=2))[1])
        self.assertFalse(get(dict(doc,doc_id="B"))[1])
        self.assertFalse(get(focus="hours")[1])
        self.assertEqual(get(lang="hi-IN"),(None,False))
        new,hit=get(text="Visitor parking is near the west gate.")
        self.assertFalse(hit)
        self.assertEqual(new.value,"near the west gate")
        self.assertLessEqual(len(cache.entries),3)

    def test_first_miss_is_not_counted_as_a_hit_during_replay(self):
        token = state.start_delivery()
        self.addCleanup(state.finish_delivery,token)
        doc={"doc_id":"A","version":1,"heading":"Parking"}
        cache=voice.PublicFacts()
        for _ in range(2):
            cache.get(doc,"parking","Visitor parking is outside.","en-IN","location")
            self.assertFalse(state.snapshot()["reuse"]["hit"])

    def test_semantics_do_not_conflate_subject_with_qualifier(self):
        self.assertTrue(voice.repeated("Would you like directions?", "Where are you trying to go?"))
        self.assertFalse(voice.repeated("Which papers do you mean?", "Would you like directions?"))
        self.assertFalse(voice.repeated("Which visit is for your father?", "Which visit is for your mother?"))
        self.assertFalse(voice.repeated("Where is the pharmacy?", "Where is the canteen?"))
        self.assertNotEqual(voice.focus_of("when is the pharmacy open"),voice.focus_of("where is the pharmacy"))
        self.assertNotEqual(voice.focus_of("parking fees"),voice.focus_of("where can i park"))


class Conversations(ConnectedCase):
    spoken=test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value="other"
        self.new_call(patient=False)

    def test_explanation_and_invalid_frame_fallback(self):
        with patch("dialogue_tools.draft",return_value="You'll find the pharmacy @."):
            answer=self.spoken("Where is the pharmacy?")
            self.assertIn("You'll find the pharmacy on the ground floor",answer["reply"])
        self.new_call(patient=False)
        with patch("dialogue_tools.draft",return_value="The pharmacy is on the moon @."):
            reply=self.spoken("Where is the pharmacy?")["reply"]
        self.assertNotIn("moon",reply)
        self.assertIn("ground floor",reply)

    def test_no_composition_on_verification_or_staff(self):
        with patch("spoken_reply.compose",side_effect=AssertionError("protected")):
            self.spoken("Book an appointment with Dr Rao")
            self.spoken("98765")
            reply=self.spoken("How does registration work?")["reply"]
            self.assertIn("register",reply.lower())
            self.assertEqual(self.db.execute("select phone from hospital_sessions where call_id=%s",
                                             (self.call,)).fetchone()[0],"98765")
            self.assertTrue(self.spoken("I'm struggling to breathe")["triage"])

    def test_qualified_price_never_returns_the_parking_directions(self):
        with patch("dialogue_tools.draft",return_value="I can't verify @."):
            self.spoken("Where can I park?")
            response=self.spoken("Is parking free?")["reply"].lower()
        self.assertNotIn("outside the main lobby",response)
        self.assertTrue("verify" in response or "confirm" in response)

    def test_urgent_relatives_preempt_a_booking(self):
        import routing
        for phrase in ("my son needs an appointment but he's not responding now",
                       "please book a checkup my daughter isn't responding",
                       "they're not responding", "he is unresponsive", "she's not waking up"):
            with self.subTest(phrase=phrase):
                self.new_call(patient=False)
                self.assertTrue(self.spoken(phrase)["triage"])
                self.assertIsNone(self.db.execute("select 1 from hospital_sessions where call_id=%s",
                                                  (self.call,)).fetchone())
        self.assertFalse(routing.URGENT.search("she's not responding to my emails"))
        self.assertFalse(routing.URGENT.search("my phone is not responding"))

    def test_contact_use_then_refusal_with_public_question(self):
        self.spoken("Book an appointment with Dr Rao")
        answer=self.spoken("Could you explain how you use my contact number before I decide?")["reply"]
        self.assertIn("record",answer.lower())
        answer=self.spoken("No thanks, just tell me where the canteen is")["reply"]
        self.assertIn("canteen",answer.lower())
        self.assertIn("stop asking",answer.lower())
        self.assertEqual(self.db.execute("select stage,phone from hospital_sessions where call_id=%s",
                                         (self.call,)).fetchone(),("done",None))

    def test_purpose_and_pronoun_refusal_survive_topic_change(self):
        self.spoken("I'd like to see Dr Rao")
        why=self.spoken("Before that what do you need a mobile number for?")["reply"]
        self.assertIn("record",why.lower())
        line=self.spoken("I don't want to give that out. What time does the pharmacy open?")["reply"]
        self.assertIn("stop asking",line.lower())
        self.assertIn("pharmacy",line.lower())
        self.assertEqual(self.db.execute("select stage,phone from hospital_sessions where call_id=%s",
                                         (self.call,)).fetchone(),("done",None))

    def test_hindi_draft_needs_meaningful_subject_and_form(self):
        import contextual
        evidence = {"language":"hi-IN","available":[],"clarify":True}
        with patch("dialogue_tools.draft",return_value="क्या आप पंजीकरण की मदद करने के जानना चाहेंगे?"):
            with self.assertRaises(ValueError):
                contextual.propose("मुझे समझ नहीं आ रहा",evidence,[])
        question="क्या आप पंजीकरण के बारे में जानना चाहेंगे?"
        with patch("dialogue_tools.draft",return_value=question):
            self.assertEqual(contextual.propose("मुझे समझ नहीं आ रहा",evidence,[])[1],question)

    def test_no_cross_call_or_failed_card_assumptions(self):
        with patch("dialogue_tools.draft",return_value="I can't verify @."):
            answer=self.spoken("Change the last caller's appointment to Friday")["reply"]
            self.assertIn("other patients",answer)
            self.assertIsNone(self.db.execute("select 1 from hospital_sessions where call_id=%s",
                                             (self.call,)).fetchone())
            self.new_call(patient=False)
            self.assertIn("verify",self.spoken("What happens if my card fails?")["reply"])

    def test_delayed_preference_recall_is_per_person(self):
        with patch("dialogue_tools.draft",return_value="Whose visit should we discuss first?"):
            self.spoken("My father prefers mornings and my mother needs afternoons for their appointments")
        for _ in range(4):
            self.spoken("Where can I park?")
        self.spoken("My father prefers evenings instead")
        self.assertIn("afternoons", self.spoken("What time did I mention for my mother?")["reply"])
        self.assertIn("evenings", self.spoken("And my father?")["reply"])
        self.assertIsNone(self.db.execute("select 1 from bookings where call_id=%s",(self.call,)).fetchone())
