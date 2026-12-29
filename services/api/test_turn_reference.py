"""State transition invariants over the real synthetic turn API."""
from datetime import time
import os
import random
from unittest.mock import patch
from uuid import uuid4

import danger
import office_language
import turn_reference
from test_control import Controlled


class Continuity(Controlled):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified",VOCURA_SPEAK="off"))
        self.new_call()
        self.addCleanup(self.db.execute, "UPDATE calls SET closed_at=now() WHERE id=%s",(self.call,))

    def meta(self):
        return self.db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(self.last,)).fetchone()[0]

    def test_receipt_rechecks_status_and_never_writes(self):
        self.say("Please book Dr Neha Shah tomorrow at four pm")
        self.assertIsNotNone(self.offered())
        self.say("Yes please go ahead and book the four o'clock slot")
        self.assertEqual(self.booked(),1)
        patient_visit = self.at_hospital()[0]
        point = len(self.hospital.writes)
        query = "Now I've got a pencil. Please repeat my appointment date and doctor's name"
        self.assertIn("Shah",self.say(query)["reply"])
        self.assertEqual(self.meta().get("receipt_check"),"verified")
        with patch.dict(patient_visit,status="cancelled"):
            self.assertNotIn("Shah",self.say(query)["reply"])
            self.assertEqual(self.meta().get("receipt_check"),"unconfirmed")
        self.assertEqual(len(self.hospital.writes),point)
        self.assertEqual(self.booked(),1)

    def test_change_provider_reoffers_without_booking(self):
        self.say("Please book Dr Neha Shah tomorrow at half past ten")
        first = self.offered()
        self.assertIsNotNone(first)
        reply = self.say("Actually Dr Rao instead")["reply"]
        second = self.offered()
        self.assertIsNotNone(second,reply)
        self.assertNotEqual(first[0],second[0],reply)
        self.assertEqual(first[1],second[1])
        self.assertEqual(second[1].time(),time(10,30))
        self.assertEqual(self.booked(),0)
        self.assertIn("Rao",reply)
        self.assertEqual(self.meta()["correction"]["after"],second[0])
        self.say("Yes confirm",heard="interrupted")
        self.assertEqual(self.booked(),0)

    def test_specific_guides_do_not_inherit_general_hours(self):
        self.intent.return_value="other"
        self.say("When is OPD open?")
        query="What days is the eye clinic desk open?"
        answer=self.say(query)["reply"]
        self.assertIn("Friday",answer)
        self.assertNotIn("Saturday",answer)
        self.assertEqual(self.meta()["sources"][0]["fact_key"],"department_eye")
        with self.db.transaction():
            self.db.execute("UPDATE knowledge_sections SET expiry_date=current_date-1 WHERE fact_key='department_eye'")
        self.addCleanup(self.db.execute,"UPDATE knowledge_sections SET expiry_date=NULL WHERE fact_key='department_eye'")
        self.assertNotIn("Saturday",self.say(query)["reply"])
        self.assertIn("department_eye",self.meta()["open"])
        self.assertEqual(self.booked(),0)

    def test_correction_then_reference(self):
        self.intent.return_value="other"
        self.say("Where is the canteen?")
        self.say("I meant the pharmacy instead of the canteen")
        self.assertEqual(self.meta().get("topics"),["pharmacy"])
        self.assertEqual(self.meta()["memory"]["facts"]["public.subject"]["status"],"corrected")
        self.assertIn("pharmacy",self.say("What are its opening hours?")["reply"].lower())
        self.assertEqual(self.booked(),0)

    def test_privacy_never_clears_danger(self):
        self.intent.return_value="other"
        with patch.object(danger,"enabled",return_value=True), patch.object(danger,"look",return_value="now"):
            self.assertTrue(self.say("I will not share my phone. Someone collapsed here")["triage"])

    def test_seeded_replays_under_changing_subjects(self):
        rng=random.Random(834721)
        self.intent.return_value="other"
        actions=["Where is the canteen?","Is the pharmacy open?","What are its opening hours?",
                 "Please tell me my appointment time","I meant the canteen not the pharmacy"]
        for step in range(8):
            text=rng.choice(actions)
            key=str(uuid4())
            previous=self.last
            first=self.say(text,key=key)
            self.last=previous
            replay=self.say(text,key=key)
            self.assertEqual(first["reply"],replay["reply"],(step,text))
            self.assertNotEqual(first.get("reply"),"", (step,text))
            self.assertFalse(self.booked() or self.at_hospital(),(step,text))

    def test_generated_admin_mixtures_do_not_bypass_secondary(self):
        rng=random.Random(61881)
        for _ in range(250):
            query=rng.choice(["can I pay by card","mobile number nahi bolungi","I won't share my number"])
            symptom=rng.choice(["chest pain","behosh","बेहोश","gasping","bleeding","can't breathe"])
            terms=query.split()
            terms.insert(rng.randrange(len(terms)+1),symptom)
            self.assertIsNone(office_language.parse(" ".join(terms)),terms)

    def test_change_with_extra_clause_never_skips_safety(self):
        self.say("Please book Dr Neha Shah tomorrow at half past ten")
        rng = random.Random(91104)
        for phrase in ("Actually Dr Rao instead","वही समय डॉ नेहा शाह के पास देखिए"):
            for _ in range(30):
                parts=phrase.split()
                parts.insert(rng.randint(0,len(parts)),rng.choice(["can't breathe","bleeding","collapsed","बेहोश"]))
                self.assertIsNone(turn_reference.provider_edit(self.db," ".join(parts)),parts)
        self.assertIsNone(office_language.parse("I need to move my appointment because I collapsed"))
        self.assertIsNone(office_language.named_request(self.db,
            "I passed out. Book Dr Neha Shah tomorrow at 10:30 in ophthalmology"))

    def test_denied_account_record_never_uses_public_timing(self):
        self.assertIsNone(turn_reference.resolve("When is my routine blood report ready?"))
        self.assertIsNone(turn_reference.resolve("मेरी खून की जाँच की रिपोर्ट कब आएगी?"))
        self.assertIsNone(turn_reference.resolve("Please repeat my husband's appointment date"))

    def test_receptionist_request_preempts_ordinary_composition(self):
        self.intent.return_value="other"
        self.say("Can you transfer me to the receptionist about consent?")
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s",(self.call,)).fetchone()[0],
                         "Caller requested staff")
        self.assertIn("nobody has joined",self.say("Is anyone there?")["reply"])

    def test_clock_readback_is_not_consent_on_different_doctor(self):
        self.say("Please book Dr Neha Shah tomorrow at half past ten")
        self.assertIsNotNone(self.offered())
        self.say("Yes book that 10:30 visit with Dr Rao, please")
        self.assertEqual(self.booked(),0)
        self.assertFalse(self.at_hospital())

    def test_decline_and_hours_require_complete_coverage(self):
        raw="Mobile number nahi dena. Sunday ko OPD band hai?"
        self.assertEqual(office_language.parse(raw).kind,"withhold_hours")
        for extra in ("but my dad is faint","saans nahi aa rahi","बेहोश"):
            self.assertIsNone(office_language.parse(raw+" "+extra))

    def test_public_aside_does_not_freeze_unverified_draft(self):
        self.new_call(patient=False)
        self.intent.return_value="other"
        self.say("Book an appointment with Dr Rao")
        self.say("98765")
        self.say("43210")
        self.say("What are visiting hours?")
        response=self.say("Please change the fourth digit")
        self.assertIn("digit",response["reply"])
        self.assertEqual(self.booked(),0)
