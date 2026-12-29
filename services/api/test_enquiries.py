"""Synthetic conversation contracts through authenticated HTTP and disposable PostgreSQL."""
import json
from uuid import uuid4

import httpx

import hospital_link
import public_schedule
import test_hospital_desk
from test_hospital_link import ConnectedCase, SERVICE


UNIFIED = test_hospital_desk.UNIFIED


class EnquiryTests(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        super().setUp()
        self.intent.return_value = "other"
        opened = self.client.post("/api/calls", json={}).raise_for_status().json()
        self.call, self.secret = opened["call"], opened["close_secret"]

    def one(self, query):
        return self.db.execute(query, (self.call,)).fetchone()

    def meta(self):
        return self.one("SELECT dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1")[0]

    def draft(self):
        return self.one("SELECT stage,phone,failures FROM hospital_sessions WHERE call_id=%s")

    def transfer(self):
        return self.client.post(f"/api/calls/{self.call}/transfer", json={"secret": self.secret}).raise_for_status().json()

    def typed(self, text):
        return self.client.post(f"/api/calls/{self.call}/text", json=dict(
            text=text, secret=self.secret, turn_id=str(uuid4()))).raise_for_status().json()

    def test_public_times_leave_private_state_untouched_even_through_a_detour(self):
        self.spoken("I need an eye appointment for my father")
        self.spoken("98765")
        before = self.one("SELECT clinic,doctor_choice,preferred_date,period,offered FROM calls WHERE id=%s")
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("Iyer", self.spoken("Who is in General Medicine?")["reply"])
        morning = self.spoken("Is Dr Rao available tomorrow morning?")
        self.assertRegex(morning["reply"], "(?i)0?9:30 a\\.?m")
        self.assertFalse(self.one("SELECT offered FROM calls WHERE id=%s")[0])
        self.assertNotRegex(morning["reply"], "(?i)confirmed|(?<!not )booked|(?<!is )reserved")
        self.assertTrue(morning["conversational"])
        self.assertTrue(morning["interruptible"])
        self.assertTrue(morning["awaiting_digits"])
        self.assertIn("photo ID", self.spoken("What should I bring?")["reply"])
        other = self.spoken("And that doctor in the afternoon?")
        self.assertIn("Dr Anil Rao", other["reply"])
        self.assertRegex(other["reply"], "(?i)0?4(?::00)? p\\.?m")
        self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertEqual(before, self.one("SELECT clinic,doctor_choice,preferred_date,period,offered FROM calls WHERE id=%s"))
        self.assertEqual(self.meta()["party"], "father")
        self.assertNotIn("98765", json.dumps(self.meta()))
        data = self.client.get(f"/internal/calls/{self.call}/transfer", headers=SERVICE).raise_for_status().json()
        self.assertFalse(data["cloudAllowed"])
        self.assertTrue(data["conversational"])
        self.assertIn("last 5", self.spoken("back to booking")["reply"])

    def test_no_availability_from_stale_or_disabled_link(self):
        # The live follower may legitimately recover our test hospital
        # between UPDATE and HTTP. Hold step()'s session lock just across
        # fault injection and observation, leaving normal reads unlocked.
        self.db.execute("SELECT pg_advisory_lock(870047)")
        try:
            for change in ("problem='network'", "synced_at=now()-interval '5 minutes'",
                           "enabled=false", "full_sync_at=now()-interval '15 minutes'"):
                with self.subTest(change=change):
                    self.db.execute("UPDATE hospital_link SET enabled=true,problem=NULL,synced_at=now(),full_sync_at=now()")
                    self.db.execute("UPDATE hospital_link SET " + change)
                    self.assertFalse(public_schedule.current(self.db))
                    self.assertEqual(self.spoken("Is Dr Iyer available tomorrow?")["reply"], public_schedule.STALE)
                    self.assertIsNone(self.draft())
        finally:
            self.db.execute("SELECT pg_advisory_unlock(870047)")
        hospital_link.step(full=True)
        self.assertIn("Iyer", self.spoken("Is Dr Iyer available tomorrow?")["reply"])

    def test_earliest_rechecks_blocked_times(self):
        self.assertRegex(self.spoken("Is Dr Rao free tomorrow?")["reply"], r"09:30 AM|9:30 a\.m\.")
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-rao' AND starts::time='09:30'")
        self.assertRegex(self.spoken("Is he free tomorrow morning?")["reply"], r"10:00 AM|10 a\.m\.")
        self.assertIsNone(self.draft())

    def test_second_doctor_means_the_one_heard_not_catalogue_order(self):
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-rao' AND starts::time='09:30'")
        reply = self.spoken("Any General Medicine doctors free tomorrow?")["reply"]
        self.assertLess(reply.index("Iyer"), reply.index("Rao"))
        self.assertEqual(self.meta()["presented"], ["h-iyer", "h-rao"])
        reply = self.spoken("What about the second one?")["reply"]
        self.assertIn("Dr Anil Rao", reply)
        self.assertNotIn("Iyer", reply)
        self.assertIsNone(self.draft())

    def test_changed_roster_cannot_silently_replace_an_ordinal(self):
        self.spoken("Who is in general medicine?")
        self.db.execute("UPDATE clinics SET active=false WHERE id='h-iyer'")
        reply = self.spoken("How about the second one tomorrow?")["reply"]
        self.assertNotIn("Rao", reply)
        self.assertIsNone(self.draft())

    def test_translation_requeries_the_same_public_subject(self):
        self.spoken("Is Dr Rao free tomorrow?")
        resp = self.spoken("Hindi mein batao")
        self.assertIn("राव", resp["reply"])
        self.assertNotIn("पुष्टि नहीं हो सकी", resp["reply"])
        self.assertIn("Dr Anil Rao", self.spoken("Okay English mein explain karo")["reply"])
        self.assertIsNone(self.draft())

    def test_safety_and_staff_requests_override_schedule_context(self):
        for phrase in ("Is Dr Rao available? I can't breathe", "Tomorrow morning but my chest hurts",
                       "डॉक्टर कब हैं मुझे सांस नहीं आ रही"):
            self.new_call(patient=False)
            self.assertTrue(self.spoken(phrase)["triage"])
            self.assertIsNone(self.draft())
        self.new_call(patient=False)
        self.spoken("Please connect me to a receptionist")
        self.assertIsNotNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))

    def test_free_content_must_still_be_screened(self):
        self.intent.return_value = "staff"
        self.assertTrue(self.spoken("Is Dr Rao available tomorrow, something feels strange")["triage"])
        self.intent.assert_called_once()

    def test_unknown_language_is_not_a_safe_public_request_during_outage(self):
        self.intent.side_effect = httpx.ReadTimeout("offline")
        self.assertIn("Rao", self.spoken("Could I check if Dr Rao is free tomorrow?")["reply"])
        self.spoken("Could I check if Dr Rao is free tomorrow, something happened at home")
        self.assertIsNotNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))

    def test_clarification_uses_the_prior_choice_contract_even_if_its_words_change(self):
        self.spoken("book an eye appointment")
        self.spoken("can i ask a question")
        self.spoken("I still don't get it")
        self.assertEqual(self.meta()["expects"], "identity_or_schedule")
        self.db.execute("UPDATE turns SET reply='Which part is puzzling you?' WHERE call_id=%s", (self.call,))
        self.assertIn("choose a doctor", self.spoken("the second one")["reply"])

    def test_browsing_does_not_allow_booking_on_an_acknowledgement(self):
        asked = self.spoken("Is Dr Rao available tomorrow?")["reply"]
        self.spoken("yes")
        if "would you like me to book" in asked.lower():
            # the caller agreed to an explicit offer: only identity may start, nothing is held or booked
            self.assertIn(self.draft(), {None, ("phone", None, 0)})
        else:
            self.assertIsNone(self.draft())
        self.assertEqual(self.one("SELECT offered,his_patient FROM calls WHERE id=%s"), (None, None))
        self.assertIsNone(self.one("SELECT 1 FROM bookings WHERE call_id=%s"))

    def test_credential_is_not_consent_and_interruption_does_not_resume(self):
        self.spoken("book an eye appointment")
        self.spoken("98765")
        self.spoken("I would rather not say it aloud")
        self.assertTrue(self.transfer()["verificationPaused"])
        self.spoken("Is Dr Iyer available tomorrow morning?")
        self.spoken("43210")
        self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertIn("comfortable", self.typed("resume booking")["reply"])
        self.assertNotIn("verificationPaused", self.transfer())
        self.spoken("yes", interrupted=True)
        self.assertTrue(self.meta().get("suspended"))
        self.assertIn("comfortable", self.typed("resume booking")["reply"])
        self.assertIn("last 5", self.typed("yes")["reply"])
        self.assertFalse(self.meta().get("suspended"))
        self.typed("43210")
        self.assertEqual(self.draft(), ("confirm_phone", "9876543210", 0))

    def test_booking_from_public_options_requires_identity_an_offer_and_explicit_consent(self):
        patient = self.hospital.register("Asha Verma", "1985-04-02", "9876543210")
        self.spoken("Which eye doctors are available tomorrow morning?")
        second = self.meta()["presented"][1]
        self.assertIn("Nothing is reserved", self.spoken("please book the second one")["reply"])
        self.assertIsNone(self.offered())
        self.spoken("9876543210")
        self.spoken("yes")
        result = self.spoken("2 april 1985")
        self.assertIn("Say yes confirm", result["reply"])
        clinic, starts, slot = self.offered()
        self.assertEqual(clinic, second)
        self.assertNotIn("interruptible", result)
        self.assertIsNone(self.one("SELECT 1 FROM bookings WHERE call_id=%s"))
        key = str(uuid4())
        answer = self.spoken("yes book it", turn_id=key)
        self.assertIn("appointment is confirmed", answer["reply"])
        self.assertNotIn("interruptible", answer)
        self.assertEqual(self.spoken("yes book it", turn_id=key)["reply"], answer["reply"])
        self.assertEqual(self.one("SELECT count(*) FROM bookings WHERE call_id=%s"), (1,))
        made = [a for a in self.hospital.appointments.values() if a["key"] == key]
        self.assertEqual([(a["slot_id"], a["patient_id"]) for a in made], [(slot, patient)])

    def test_spoken_department_homophone_and_short_selection(self):
        self.spoken("Which I doctors are available tomorrow morning?")
        self.assertEqual(self.meta()["presented"], ["h-shah", "h-mehta"])
        self.assertIn("Mehta", self.spoken("second one")["reply"])
        if UNIFIED:     # picking one of the times read out starts the booking, and asks who it is for
            self.assertEqual(self.draft(), ("phone", None, 0))
            self.assertIsNone(self.one("SELECT offered FROM calls WHERE id=%s")[0])
        else:
            self.assertIsNone(self.draft())
        self.new_call(patient=False)
        self.spoken("Can I check which doctors are available tomorrow morning?")
        self.assertNotEqual((self.meta().get("enquiry") or {}).get("clinics"), ["h-shah", "h-mehta"])
        self.assertNotEqual(self.meta().get("presented"), ["h-shah", "h-mehta"])

    def test_paused_browse_selection_is_bound_to_an_uninterrupted_consent(self):
        self.spoken("book an eye appointment")
        self.spoken("98765")
        self.spoken("I would rather not say it out loud")
        before = self.one("SELECT clinic,preferred_date FROM calls WHERE id=%s")
        self.spoken("Which eye doctors are available tomorrow morning?")
        self.assertIn("comfortable", self.spoken("please book the second one")["reply"])
        self.assertEqual(before, self.one("SELECT clinic,preferred_date FROM calls WHERE id=%s"))
        self.assertIn("last 5", self.spoken("yes")["reply"])
        self.assertEqual(self.one("SELECT clinic,offered FROM calls WHERE id=%s"), ("h-mehta", None))
        self.assertEqual(self.draft(), ("phone", "98765", 0))

    def test_a_staff_request_is_distinct_from_asking_about_someones_schedule(self):
        self.spoken("book an eye appointment")
        self.spoken("Do I need to share my number just to see when someone is free?")
        self.assertIsNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))
        self.spoken("Could you get me someone please")
        self.assertIsNotNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))

    def test_short_spoken_collision_cannot_fall_into_the_guide_after_documents(self):
        self.spoken("book an eye appointment")
        self.spoken("98765")
        self.spoken("What should I bring?")
        if UNIFIED:     # after "what should I bring?" the unified engine hears a question about paying
            self.assertIn("UPI", self.spoken("What about paying?")["reply"])
        else:
            self.assertIn("health concern", self.spoken("What about paying?")["reply"])
            self.assertEqual(self.meta()["expects"], "health_or_payment")
            self.assertIn("UPI", self.spoken("I meant payment.")["reply"])
        self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertIn("UPI", self.typed("What about paying?")["reply"])
        self.assertIn("UPI" if UNIFIED else "health concern", self.spoken("How about pay?")["reply"])
        self.assertTrue(self.spoken("I have chest pain")["triage"])
        self.assertTrue(self.transfer()["urgentRecorded"])

    def test_a_changed_slot_cannot_start_verification_until_selected_again(self):
        self.spoken("Is Dr Rao available tomorrow morning?")
        self.db.execute("UPDATE slots SET his_status='blocked' WHERE clinic='h-rao' AND starts::time='09:30'")
        reply = self.spoken("Book that")["reply"]
        self.assertIn("schedule has changed", reply)
        self.assertIn("10:00 AM", reply)
        self.assertIsNone(self.draft())
        self.assertIn("Nothing is reserved", self.spoken("Book that")["reply"])
        self.assertEqual(self.draft()[0], "phone")

    def test_public_fee_is_scoped_and_acknowledgement_does_not_restart(self):
        self.spoken("Book an eye appointment")
        self.spoken("98765")
        for query in ("Could you tell me the fees before we decide?", "OPD ki fees kitni hai?"):
            answer = self.spoken(query)["reply"]
            self.assertIn("500", answer)
            self.assertEqual(self.meta()["topics"], ["consultation_fee"])
            self.assertTrue(self.meta()["sources"])
        self.assertNotIn("500", self.spoken("What are the parking charges?")["reply"])
        self.assertIn("last 5 digits" if UNIFIED else "welcome", self.typed("Okay thanks")["reply"])
        self.assertEqual(self.draft(), ("phone", "98765", 0))
        self.assertTrue(self.spoken("Thanks, my chest hurts")["triage"])

    def test_visit_planning_choices_are_public_tools_and_expire(self):
        reply = self.spoken("We're planning the logistics of our trip")
        self.assertRegex(reply["reply"].lower(), r"directions|taxis and autos|main lobby")
        self.assertEqual(self.meta()["choices"], ["directions", "documents"])
        self.assertIn("photo ID", self.spoken("second one")["reply"])
        self.assertEqual(self.meta()["topics"], ["documents"])
        self.assertTrue(self.meta()["sources"])
        self.assertIsNone(self.draft())
        self.assertIsNone(self.one("SELECT 1 FROM bookings WHERE call_id=%s"))
        self.spoken("My cousin is driving us")
        self.assertEqual(self.meta()["choices"], ["directions", "parking"])
        self.assertIn("parking", self.spoken("both please")["reply"].lower())
        self.assertEqual(self.meta()["topics"], ["directions", "parking"])
        self.assertIsNone(self.draft())

    def test_mixed_time_correction_after_a_pause_never_confirms_or_erases_digits(self):
        self.new_call("hi-IN", patient=False)
        self.spoken("नमस्ते मुझे कल जनरल मेडिसिन में अपॉइंटमेंट बुक करनी है")
        self.spoken("98765")
        self.spoken("एक सेकंड प्लीज़")
        for phrase in ("एक्चुअली मुझे फ़्राइडे मॉर्निंग में चाहिए", "मुझे फ़्राडे मॉर्निंग में चाहिए",
                       "एक चोली मुझे फ्राइडे मॉर्निंग में चाहिए"):
            answer = self.spoken(phrase)["reply"]
            self.assertIn("शुक्रवार", answer)
            self.assertIn("सुबह", answer)
            self.assertEqual(self.draft(), ("phone", "98765", 0))
            self.assertIsNone(self.offered())
        self.assertTrue(self.spoken("मुझे फ्राडे मॉर्निंग में चाहिए लेकिन सांस नहीं आ रही")["triage"])
