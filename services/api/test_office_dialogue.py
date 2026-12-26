"""Caller-level regressions for scheduling, screening and staff-wait feedback."""
from datetime import time
import os
from unittest import TestCase
from unittest.mock import patch

import danger
import main
import office_language
import orchestrator
import pieces
import spoken_time
import turn_plan
from test_control import Controlled


class Meaning(TestCase):
    def test_clocks(self):
        for text, want in [
            ("May I see her at eleven fifteen?", time(11,15)),
            ("around nine thirty", time(9,30)),
            ("kal ten thirty baje", time(10,30)),
            ("at nine, actually at half past ten", time(10,30)),
            ("दस तीस बजे", time(10,30)),
            ("four forty five pm", time(16,45)),
        ]:
            with self.subTest(text=text):
                self.assertEqual(spoken_time.clock(text), (want, "at"))
        for text in ("I need thirty tablets", "three thirty days", "my number is 9 8 7 6 5"):
            self.assertIsNone(spoken_time.clock(text))

    def test_department_is_not_itself_a_drug_exposure(self):
        office = "Can I have an internal medicine appointment tomorrow? My class starts at one."
        self.assertFalse(pieces.health_part(office))
        self.assertIn("medicine", pieces.health_part(office + " I swallowed medicine."))
        self.assertTrue(pieces.health_part(office + " My chest hurts."))

    def test_context_has_to_be_fully_accounted_for(self):
        self.assertTrue(orchestrator.stated_preference("My class starts at eight"))
        self.assertFalse(orchestrator.stated_preference("My class starts at eight, I collapsed"))
        self.assertTrue(office_language.personal_schedule("Meri agli appointment kab hai"))
        self.assertFalse(office_language.personal_schedule("When is the next OPD opening time?"))

    def test_location_cannot_mask_an_unexplained_clause(self):
        for q in ("लिफ्ट किस ब्लॉक में है", "where are the elevators", "parking kahan hai"):
            self.assertEqual(office_language.parse(q).kind, "guide")
            self.assertIsNone(office_language.parse(q+" she stopped breathing"))
            self.assertIsNone(office_language.parse(q+" दर्द हो रहा है"))

    def test_uncertain_time_is_not_a_confirmation(self):
        for text in ("yes book at 9 or at 10", "can I confirm at 10:30?", "yes don't book at ten",
                     "yes book at ten unless she's away", "yes book around ten or eleven", "yes book after 10"):
            with self.subTest(text=text):
                self.assertNotEqual(getattr(office_language.parse(text),"kind",None), "timed_consent")

    def test_composite_admin_turns_do_not_hide_new_information(self):
        for simple in ("Have staff joined the call yet?", "मुझे समय फिर बता दीजिए",
                       "Mera patient number kho gaya", "मेरी रिपोर्ट तैयार है क्या"):
            self.assertIsNotNone(office_language.parse(simple), simple)
            for extra in ("my lips turned blue", "उन्हें साँस नहीं आ रही", "woh behosh hai", "and a new problem"):
                self.assertIsNone(office_language.parse(simple+" "+extra))
                self.assertIsNone(office_language.parse(extra+", "+simple))

    def test_coverage_checks_unresolved_requests(self):
        plan = turn_plan.Plan([turn_plan.Goal("info","pharmacy")], ["medications"], "words")
        self.assertTrue(orchestrator.covered_public_question(plan, "Where is the pharmacy?"))
        self.assertFalse(orchestrator.covered_public_question(plan, "Where is the pharmacy? How do I return a parcel?"))
        self.assertFalse(orchestrator.covered_public_question(plan, "Where is the pharmacy and can I speak to someone?"))


class LiveDialogue(Controlled):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_SPEAK="off"))
        self.new_call()
        # Other cases must not leave a live offer on this doctor's schedule.
        self.addCleanup(self.db.execute, "UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))

    def offer_at(self, text):
        result = self.say(text)
        self.assertIsNotNone(self.offered(), result)
        return self.offered()[1]

    def test_original_clock_survives_book_planning_and_replay(self):
        start = self.offer_at("Tomorrow at half past ten please book with Dr Neha Shah in Ophthalmology")
        self.assertEqual(start.time(), time(10,30))
        result = self.say("I confirm the ten thirty appointment")
        self.assertIn("confirmed", result["reply"])
        self.assertEqual(self.booked(),1)
        self.assertEqual(len(self.at_hospital()),1)
        self.assertEqual(self.db.execute("SELECT starts FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], start)

    def test_explicit_spoken_confirmation_and_calendar(self):
        self.offer_at("Please book Dr Neha Shah tomorrow at four pm")
        result = self.say("Yes please go ahead and book the four o'clock slot")
        self.assertEqual(self.booked(), 1, result)
        self.assertIn("4:00",self.say("What time is my booked appointment?")["reply"])

    def test_named_request_keeps_its_screen_and_time(self):
        start = self.offer_at("Tomorrow I would like the eye check with Dr Arjun Mehta at 10 am. Could you arrange it?")
        self.assertEqual(start.time(), time(10))
        self.assertEqual(self.booked(),0)
        self.assertIn("Mehta",self.say("Which doctor and time for the appointment?")["reply"])
        self.assertFalse(self.booked() or self.at_hospital())

    def test_conflicting_consent_cannot_book(self):
        self.offer_at("Dr Neha Shah tomorrow at 10 am")
        self.say("Yes confirm for today tomorrow at 10 am")
        self.assertFalse(self.booked() or self.at_hospital())

    def test_provider_on_confirmation_must_match(self):
        self.offer_at("Book Dr Kavita Iyer tomorrow at 10 am")
        self.say("Yes book my visit at ten with Dr Mehta")
        self.assertFalse(self.booked() or self.at_hospital())
        self.say("Yes confirm my visit at ten with Dr Iyer")
        self.assertEqual(self.booked(),1)

    def test_rechecking_same_clock_cannot_create_an_offer(self):
        previous = {"displayed_starts":["2027-01-01T10:00:00","2027-01-01T10:30:00"],
                    "presented":["a","b"],"mode":"public"}
        self.assertIsNone(orchestrator.schedule_followup(self.db,None,None,previous,"en-IN"))
        self.assertFalse(self.booked() or self.at_hospital())

    def test_hold_check_requires_open_handoff(self):
        self.intent.return_value="other"
        with patch.object(danger,"enabled",return_value=True), patch.object(danger,"look",return_value="now") as look:
            self.say("कोई जुड़ गया या अनुरोध कतार में है")
            self.assertTrue(look.called)

    def test_different_time_is_a_correction_never_permission(self):
        start = self.offer_at("Dr Neha Shah tomorrow at 10 am")
        self.assertEqual(start.time(), time(10))
        result = self.say("Yes book at half past ten")
        self.assertEqual(self.booked(),0)
        self.assertFalse(self.at_hospital())
        self.assertIn("10:30", result["reply"])
        self.assertEqual(self.offered()[1].time(), time(10,30))

    def test_readback_and_negation_do_not_authorize(self):
        start = self.offer_at("Dr Neha Shah tomorrow at 10 am")
        result = self.say("Please repeat the doctor's name and time. Don't book it yet.")
        self.assertIn("Neha Shah",result["reply"])
        self.assertIn("10:00",result["reply"])
        self.assertEqual(self.offered()[1],start)
        self.assertFalse(self.booked() or self.at_hospital())
        self.assertNotIn("yes confirm",result["reply"])

    def test_interruption_is_not_consent(self):
        self.offer_at("Dr Neha Shah tomorrow at 10 am")
        self.say("Yes book at 10 am",heard="interrupted",interrupted=True)
        self.assertFalse(self.booked() or self.at_hospital())

    def test_immediate_staff_question_and_upgrade(self):
        self.say("Can I speak to a receptionist please?")
        self.assertIn("nobody has joined", self.say("Has anyone joined?")["reply"])
        self.assertTrue(self.say("Am I waiting? I hear nothing.")["reply"])
        with patch.object(danger,"enabled",return_value=True), patch.object(danger,"look",return_value="now"):
            answer = self.say("क्या कोई जुड़ गया या अनुरोध कतार में है")
            self.assertTrue(answer["reply"])
            self.assertFalse(answer["triage"])
        self.assertTrue(self.say("Please book that slot now")["reply"])
        self.assertFalse(self.booked())
        self.assertEqual(self.db.execute("SELECT count(*) FROM handoffs WHERE call_id=%s",(self.call,)).fetchone()[0],1)
        alert = self.say("Where is the desk? My mother is unconscious")
        self.assertTrue(alert["triage"])
        self.assertIn("112", alert["reply"])
        self.assertTrue(self.say("Are you still there?")["reply"])

    def test_accepted_is_not_connected(self):
        self.say("I want to speak to a person")
        self.db.execute("UPDATE handoffs SET accepted_at=now(),accepted_by='test' WHERE call_id=%s",(self.call,))
        self.assertIn("waiting for the call connection", self.say("Hello?")["reply"])
        self.db.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s",(self.call,))
        self.assertEqual(self.say("Hello?")["reply"],"")

    def test_admin_with_a_warning_still_runs_secondary_screen(self):
        self.intent.return_value="other"
        with patch.object(danger,"enabled",return_value=True), patch.object(danger,"look",return_value="now") as look:
            result=self.say("Is the report ready? She is turning an unusual colour")
        self.assertTrue(look.called)
        self.assertTrue(result["triage"])

    def test_report_lookup_is_not_a_promise_and_decline_stays_private(self):
        self.intent.return_value = "other"
        self.db.execute("UPDATE calls SET his_patient=NULL WHERE id=%s", (self.call,))
        response = self.say("Is my lab report ready?")
        self.assertIn("number", response["reply"])
        self.assertEqual(self.db.execute("SELECT purpose,stage FROM hospital_sessions WHERE call_id=%s",(self.call,)).fetchone(), ("report","phone"))
        result = self.say("Please stop the report check")
        self.assertNotIn("ready",result["reply"])
        self.assertEqual(self.db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s",(self.call,)).fetchone(), ("done",))
        self.assertFalse(self.booked() or self.at_hospital())

    def test_primary_warning_is_never_downgraded(self):
        self.intent.return_value="staff"
        self.assertTrue(self.say("Is my report ready?")["triage"])
