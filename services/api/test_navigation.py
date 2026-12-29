from unittest.mock import patch
import os
import hospital_desk
import permission
import hospital_link
import test_hospital_desk as desk
from test_hospital_link import ConnectedCase


class NavigationTests(ConnectedCase):
    turn_full = desk.VoiceJourneyTests.turn_full
    known_caller = desk.VoiceJourneyTests.known_caller
    identify = desk.VoiceJourneyTests.identify

    def visit(self, ask="reschedule my appointment"):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 3)
        key = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        desk.hospital_link_step()
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")
        self.identify(phone, ask=ask)
        return self.hospital.appointments[key], phone

    def demo(self):
        self.enterContext(patch.dict(os.environ, VOCURA_ENV="development", DEV_NO_PASSWORD="1",
                          VOCURA_DEMO_NO_SMS="1", HOSPITAL_API_URL="http://hospital:8100"))

    def test_spoken_reschedule_screen_is_whole_turn_only(self):
        import steps
        for raw in ("मेरा अपॉंटमेंट रिशेड्यूल करना है","अपॉइंटमेंट री शेड्यूल करना है"):
            self.assertTrue(steps.scheduling_fields(raw,None))
            self.assertFalse(steps.scheduling_fields(raw+" सांस नहीं आ रही",None))
            self.assertFalse(steps.scheduling_fields(raw,"move"))

    def test_demo_move(self):
        self.demo()
        visit, _ = self.visit()
        before = len(self.hospital.messages)
        old = visit["slot_id"]
        self.assertIn("can see you", self.turn("2 april 1985"))
        self.assertEqual(visit["slot_id"], old)
        self.assertFalse(any(m["kind"]=="verification" for m in self.hospital.messages[before:]))
        self.assertIn("moved to", self.turn("yes"))
        self.assertNotEqual(visit["slot_id"], old)

        import orchestrator
        if orchestrator.enabled():
            from uuid import uuid4
            key=str(uuid4())
            self.turn("धन्यवाद अलवेदा",key)
            meta=self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s AND turn_id=%s",
                                 (self.call,key)).fetchone()[0]
            self.assertTrue(meta.get("farewell"),meta.get("decision"))
            self.assertTrue(meta.get("visit_closing"))
            for said,ends in (("Thank you, what time was it?",False),("धन्यवाद",True)):
                key=str(uuid4())
                self.turn(said,key)
                meta=self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s AND turn_id=%s",
                                     (self.call,key)).fetchone()[0]
                self.assertEqual(bool(meta.get("farewell")),ends,said)

    def test_demo_cancel(self):
        self.demo()
        visit, _ = self.visit("cancel my appointment")
        self.assertIn("Shall I cancel", self.turn("2 april 1985"))
        self.assertNotEqual(visit["status"], "cancelled")
        self.turn("yes")
        self.assertEqual(visit["status"], "cancelled")

    def test_demo_bill(self):
        self.demo()
        self.visit("bill status")
        self.assertNotIn("six digit", self.turn("2 april 1985"))
        self.assertEqual(hospital_desk.session(self.db,self.call)[7],"local-demo")

    def test_production_requires_code(self):
        self.demo()
        self.enterContext(patch.dict(os.environ,VOCURA_ENV="production"))
        self.visit()
        self.assertIn("six digit", self.turn("2 april 1985"))
        self.assertNotIn("local-demo",permission.accepted_proofs())

    def test_back_from_code(self):
        visit, phone = self.visit()
        self.assertIn("six digit",self.turn("2 april 1985"))
        self.turn("I did not receive the OTP")
        self.assertIn("correct", self.turn("Actually, it's a different phone number."))
        self.assertIn("mobile",self.turn("yes"))
        self.assertIn("right",self.turn("9876543210"))
        self.assertIn("registered", self.turn("yes"))
        self.assertIn("right",self.turn(phone))
        self.assertIn("birth",self.turn("yes"))
        self.assertIn("six digit",self.turn("2 april 1985"))
        self.assertIn("mobile",self.turn("go back"))
        row=hospital_desk.session(self.db,self.call)
        self.assertEqual(row[0],"phone")
        self.assertIsNone(row[7])
        self.assertIsNone(row[4])

    def test_cancel_workflow(self):
        visit, _ = self.visit()
        self.turn("2 april 1985")
        self.turn("cancel")
        row = hospital_desk.session(self.db,self.call)
        self.assertEqual(row[0],"done")
        self.assertTrue(all(row[n] is None for n in (2,4,7,9,10)))
        self.assertEqual(visit["status"],"booked")

    def test_switch_workflow(self):
        self.visit()
        self.turn("2 april 1985")
        self.turn("Actually, I want to book instead")
        self.assertEqual(hospital_desk.session(self.db,self.call)[:2],("phone","book"))

    def test_back_before_dob(self):
        self.visit()
        self.turn("नहीं पीछे जाओ")
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"phone")

    def test_back_after_demo(self):
        self.demo()
        visit, _ = self.visit()
        self.turn("2 april 1985")
        old=visit["slot_id"]
        self.turn("go back one step")
        self.turn("yes")
        self.assertEqual(visit["slot_id"],old)

    def test_expired_code_back_and_replay(self):
        import re
        visit, phone = self.visit()
        self.turn("2 april 1985")
        previous = re.search(r"\d{6}",self.hospital.messages[-1]["body"])[0]
        self.db.execute("UPDATE hospital_sessions SET code_until=now()-interval '1 minute' WHERE call_id=%s",(self.call,))
        self.turn("no go back")
        self.turn(phone)
        self.turn("yes")
        self.turn("2 april 1985")
        self.assertIn("does not match", self.turn(previous))
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"code")

    def test_wrong_dob_returns_to_dob(self):
        self.visit()
        self.turn("2 april 1985")
        self.assertIn("birth", self.turn("I gave you the wrong date of birth"))
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"dob")

    def test_skip_and_uncertain_are_not_consent(self):
        self.visit()
        self.turn("2 april 1985")
        for text in ("skip this", "I don't want to start again", "No, the other one"):
            self.turn(text)
            self.assertEqual(hospital_desk.session(self.db,self.call)[0],"code")

    def test_disable_demo_blocks_pending_change(self):
        self.demo()
        visit, _ = self.visit()
        old=visit["slot_id"]
        self.turn("2 april 1985")
        with patch.dict(os.environ,VOCURA_DEMO_NO_SMS="0"):
            self.turn("yes")
        self.assertEqual(visit["slot_id"],old)

    def test_interrupted_and_duplicate_back(self):
        from uuid import uuid4
        from test_hospital_link import SERVICE
        self.visit()
        self.turn("2 april 1985")
        key = str(uuid4())
        body = dict(call_id=self.call,turn_id=key,text="No, go back",interrupted=True)
        for _ in range(2):
            result = self.client.post("/internal/turn",headers=SERVICE,json=body)
            self.assertEqual(result.status_code,200)
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"phone")
        self.assertEqual(self.db.execute("SELECT count(*) FROM call_events WHERE call_id=%s AND kind='verification.invalidated'",(self.call,)).fetchone()[0],1)

    def test_typed_navigation(self):
        from uuid import uuid4
        made = self.client.post("/api/calls",json={"language":"en-IN"}).json()
        self.call = made["call"]
        self.turn("Book an appointment with Dr Rao")
        self.turn("9876543210")
        response=self.client.post(f"/api/calls/{self.call}/text", json={
            "secret":made["close_secret"],"turn_id":str(uuid4()),"text":"no go back"})
        response.raise_for_status()
        self.assertEqual(hospital_desk.session(self.db,self.call)[:3],("phone","book",None))

    def test_change_registration_name(self):
        from uuid import uuid4
        self.new_call(patient=False)
        self.identify("97"+str(uuid4().int)[:8])
        self.turn("14 august 1992")
        self.turn("yes")
        self.turn("my name is meera joshi")
        self.turn("correct my name")
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"name")
        self.assertIn("Priya",self.turn("my name is priya joshi"))

    def test_no_redirection_and_duplicate_resend(self):
        from uuid import uuid4
        self.visit()
        self.turn("2 april 1985")
        old = hospital_desk.session(self.db,self.call)
        before=len(self.hospital.messages)
        key=uuid4()
        self.turn("resend the code",key)
        self.turn("resend the code",key)
        self.assertEqual(len(self.hospital.messages),before+1)
        self.assertNotEqual(old[7],hospital_desk.session(self.db,self.call)[7])
        self.assertEqual(old[4],hospital_desk.session(self.db,self.call)[4])

    def test_delayed_verification_send_and_back(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        started, release = Event(), Event()
        visit, _ = self.visit()
        old = visit["slot_id"]
        send = hospital_link.send
        def slow(method, path, *args, **kw):
            if method == "POST" and path == "/messages":
                started.set()
                if not release.wait(10):
                    raise AssertionError("Verification send never released")
            return send(method,path,*args,**kw)
        with patch.object(hospital_link,"send",side_effect=slow), ThreadPoolExecutor(2) as pool:
            original = pool.submit(self.turn,"2 april 1985")
            try:
                self.assertTrue(started.wait(10))
                correction = pool.submit(self.turn,"go back")
            finally:
                release.set()
            original.result(timeout=20)
            correction.result(timeout=20)
        row = hospital_desk.session(self.db,self.call)
        self.assertEqual(row[0],"phone")
        self.assertIsNone(row[7])
        self.assertEqual(old,visit["slot_id"])

    def test_wrong_number_is_not_a_registered_contact_edit(self):
        visit, phone = self.visit()
        _, other = self.known_caller()
        self.turn("2 april 1985")
        self.turn("use my other number")
        self.turn(other)
        before = len(self.hospital.messages)
        self.assertIn("registered",self.turn("yes"))
        self.assertEqual(len(self.hospital.messages),before)
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"phone")

    def test_danger_supersedes_navigation(self):
        self.visit()
        self.turn("2 april 1985")
        self.turn("Go back, I can't breathe")
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s AND triage_at IS NOT NULL",(self.call,)).fetchone())

    def test_late_back_cannot_modify_challenge(self):
        from uuid import uuid4
        from test_hospital_link import SERVICE
        self.visit()
        self.turn("2 april 1985")
        previous = hospital_desk.session(self.db,self.call)
        result=self.client.post("/internal/turn",headers=SERVICE,json={
            "call_id":self.call,"turn_id":str(uuid4()),"text":"go back","late":True})
        result.raise_for_status()
        self.assertEqual(hospital_desk.session(self.db,self.call),previous)


class MoveDraftTests(ConnectedCase):
    turn_full = NavigationTests.turn_full
    known_caller = NavigationTests.known_caller
    identify = NavigationTests.identify
    visit = NavigationTests.visit
    demo = NavigationTests.demo

    def move_fixture(self, booking=False):
        self.demo()
        visit, _ = self.visit("book an appointment with Dr Rao" if booking else "reschedule my appointment")
        self.turn("2 april 1985")
        return visit, min(s["starts"].date() for s in self.hospital.slots.values())

    def replacement(self):
        key = hospital_desk.session(self.db,self.call)[10]
        return self.hospital.slots[key]["starts"] if key else None

    def test_interrupted_booking_switch_and_split_date(self):
        from datetime import timedelta
        from test_hospital_link import SERVICE
        from uuid import uuid4
        visit, first = self.move_fixture(True)
        old = visit["slot_id"]
        later = first + timedelta(days=2)
        self.client.post("/internal/turn",headers=SERVICE,json=dict(
            call_id=self.call, turn_id=str(uuid4()), interrupted=True,
            text="I want to. Dr. I want to reschedule.")).raise_for_status()
        self.assertEqual(hospital_desk.session(self.db,self.call)[0],"move")
        self.turn("I want to reschedule.")
        self.assertIsNone(self.replacement())
        self.turn(f"{later.day}th.")
        self.turn(later.strftime("%B."))
        self.assertEqual(self.replacement().date(),later)
        self.turn("Move it today after tomorrow.")
        self.assertIsNone(self.replacement())
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())
        self.turn("yes")
        self.assertEqual(visit["slot_id"],old)
        self.turn("day after tomorrow")
        self.assertEqual(self.replacement().date(),first+timedelta(days=1))
        response = self.turn("yes")
        self.assertIn("moved to",response,(response,self.db.execute(
            "SELECT point,reason FROM control_checks WHERE call_id=%s",(self.call,)).fetchall()))
        self.assertEqual(self.hospital.slots[visit["slot_id"]]["starts"].date(),first+timedelta(days=1))

    def test_move_unavailable_day_and_recover(self):
        from datetime import timedelta
        visit, first = self.move_fixture()
        old = visit["slot_id"]
        self.turn((first+timedelta(days=9)).strftime("%d %B"))
        self.assertIsNone(self.replacement())
        self.turn("yes")
        self.assertEqual(visit["slot_id"],old)
        back=self.turn("go back to the date")
        new=self.turn("parson")
        self.assertIsNotNone(self.replacement(),(first,back,new))
        self.assertEqual(self.replacement().date(),first+timedelta(days=1))

    def test_move_time_keeps_corrected_day(self):
        from datetime import timedelta
        _, first = self.move_fixture()
        day = first + timedelta(days=2)
        self.turn(day.strftime("%d %B"))
        self.turn("10:30 am")
        self.assertEqual(self.replacement().date(),day)
        self.assertEqual(self.replacement().strftime("%H:%M"),"10:30")

    def test_reopen_middle_offer_after_corrections(self):
        from datetime import timedelta
        visit, first = self.move_fixture()
        original = visit["slot_id"]
        first_offer = self.replacement()
        self.turn((first+timedelta(days=3)).strftime("%d %B"))
        middle = self.replacement()
        self.assertNotEqual(first_offer,middle)
        self.turn((first+timedelta(days=4)).strftime("%d %B"))
        self.assertNotEqual(self.replacement(),middle)
        self.turn("go back to the second option")
        self.assertEqual(self.replacement(),middle)
        self.turn("पहला विकल्प")
        self.assertEqual(self.replacement(),first_offer)
        self.assertEqual(visit["slot_id"],original)
        self.turn("go back to the beginning")
        self.turn("yes")
        self.assertEqual(visit["slot_id"],original)
        self.assertIsNone(self.db.execute("SELECT move_choices FROM hospital_sessions WHERE call_id=%s",(self.call,)).fetchone()[0])

    def test_unavailable_previous_choice_cannot_be_accepted(self):
        visit, first = self.move_fixture()
        original = visit["slot_id"]
        choice = hospital_desk.session(self.db,self.call)[10]
        self.turn("day after tomorrow")
        self.db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s",(choice,))
        self.turn("show me the first option")
        self.assertIsNone(self.replacement())
        self.turn("yes")
        self.assertEqual(visit["slot_id"],original)

    def test_back_through_move_then_reverify(self):
        visit, first = self.move_fixture()
        original = visit["slot_id"]
        self.turn("go back")
        self.assertIsNone(self.replacement())
        self.assertIn("Shah", self.turn("peeche jao"))
        self.turn("go back")
        state = hospital_desk.session(self.db,self.call)
        self.assertEqual(state[0],"dob")
        self.assertIsNone(state[7])
        self.assertIsNone(state[10])
        self.assertEqual(visit["slot_id"],original)

    def test_joined_date_correction_not_an_emergency_but_symptoms_are(self):
        visit, _ = self.move_fixture()
        old = visit["slot_id"]
        outcome = self.turn_full("29th December. Move it today after tomorrow.")
        self.assertIn("two dates",outcome["reply"])
        self.assertFalse(outcome.get("pending_offer"))
        self.assertFalse(outcome.get("triage"))
        self.assertTrue(self.turn_full("Move it today after tomorrow, I can't breathe")["triage"])
        self.assertEqual(visit["slot_id"],old)

    def test_closed_schedule_is_not_free_speech(self):
        import steps
        for text,stage in (("schedule an ophthalmology appointment",None),
                           ("general medicine में अपॉइंटमेंट बुक करना है",None),
                           ("मुझे general medicine में अपॉइंटमेंट चाहिए",None),
                           ("मुझे अपनी अपॉइंटमेंट का समय बदलना है",None),
                           ("मेरा अपॉइंटमेंट रीशेड्यूल करना है",None),
                           ("मुझे जनरल मेडिसिन का पॉइंटमेंट चाहिए",None),
                           ("मुझे जनरल मेडिसन का अपॉइंट्टमेंट चाहिए",None),
                           ("कल सुबह का समय चाहिए","phone"),("i prefer monday afternoon","phone"),
                           ("mujhe kal subah chahiye","phone"),
                           ("please repeat","move"),("दोबारा बताइए","move"),
                           ("रिपीट प्लीज़","move"),("repeat प्लीज","move"),
                           ("प्लीज़ repeat","move"),("रिपीट please","move")):
            self.assertTrue(steps.scheduling_fields(text,stage),text)
            for suffix in (" but my father collapsed"," सांस नहीं आ रही"," urgent"," and cancel it"):
                self.assertFalse(steps.scheduling_fields(text+suffix,stage))
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None,return_value="other")
        self.assertIn("mobile",self.turn("Please book a General Medicine appointment"))
        self.assertTrue(self.turn_full("Tomorrow afternoon, I can't breathe")["triage"])

    def test_temporal_adverb_only_changes_navigation(self):
        from control import navigation
        from speech_rules import surface
        for utterance in ("Now go back.", "Please go back now.", "No, go back."):
            self.assertEqual(navigation.classify(surface(utterance),"code",None,{}),navigation.Edit.BACK)
        for utterance in ("Don't go back", "Go back pain", "Now cancel", "Now yes",
                          "Now go back I can't breathe", "I do not want to go back now"):
            self.assertIsNone(navigation.classify(surface(utterance),"code",None,{}))

    def test_linked_move_slip(self):
        import main
        self.demo()
        visit,_=self.visit()
        self.assertFalse(main.call_progress(self.db,self.call).get("change"))
        self.turn("2 april 1985")
        change=main.call_progress(self.db,self.call)["change"]
        self.assertTrue(change, hospital_desk.session(self.db,self.call)[:2])
        self.assertEqual(change["reference"],f"APT-{visit['id']}")
        self.assertIsNone(change["changedTo"])
        for text in ("Please repeat.", "दोबारा बताइए।","रिपीट प्लीज़।"):
            response=self.turn_full(text)
            self.assertFalse(response.get("triage"))
            self.assertEqual(main.call_progress(self.db,self.call)["change"],change)
        self.db.execute("UPDATE hospital_sessions SET code_until=now()-interval '1 minute' WHERE call_id=%s",(self.call,))
        self.assertFalse(main.call_progress(self.db,self.call).get("change"))

    def test_direct_bilingual_intake(self):
        self.demo()
        for text,purpose in [("मुझे General Medicine में appointment चाहिए।","book"),
                             ("General Medicine में Appointment बुक करना है।","book"),
                             ("मुझे अपनी अपॉइंटमेंट का समय बदलना है।","reschedule"),
                             ("मेरा appointment reschedule करना है।","reschedule")]:
            self.new_call(patient=False)
            self.intent.configure_mock(side_effect=None,return_value="other")
            result=self.turn_full(text)
            step=hospital_desk.session(self.db,self.call)
            self.assertEqual(step and step[:2],("phone",purpose),result["reply"])

    def test_mixed_ordinal_after_transliteration(self):
        import doctor_choice,conversation,steps
        from speech_rules import surface
        for i,prefix in enumerate(("First","Second","Third")):
            phrase=conversation.as_said(prefix+" वाले Doctor please.")
            self.assertEqual(doctor_choice.position(surface(phrase)),i,phrase)
            self.assertIsNone(doctor_choice.position(surface(phrase+" I can't breathe")))
        self.assertEqual(doctor_choice.position(surface("1st Dr.")),0)
        self.assertEqual(doctor_choice.position(surface("2nd वाले Doctor please")),1)
        for text in ("2nd","3rd december","1st doctor नहीं","not the 2nd doctor","3rd doctor can't breathe"):
            self.assertIsNone(doctor_choice.position(text))
        self.assertTrue(steps.scheduling_fields("2 april 1985","dob"))
        self.assertFalse(steps.scheduling_fields("2 april 1985 chest pain","dob"))
        self.assertFalse(steps.scheduling_fields("2 april 1985","phone"))

    def test_detour_requires_replaying_the_move(self):
        self.demo()
        visit,_=self.visit()
        old=visit["slot_id"]
        self.assertIn("can see you",self.turn("2 april 1985"))
        import orchestrator
        answer=self.turn("Parking please.").lower()
        if orchestrator.enabled():
            self.assertIn("parking",answer)
        else:
            self.assertTrue("parking" in answer or "could not verify" in answer)
        self.assertEqual(old,visit["slot_id"])
        self.turn("yes")
        self.assertEqual(old,visit["slot_id"])
        self.assertIn("can see you",self.turn("दोबारा बताइए।"))
        self.assertEqual(old,visit["slot_id"])
        self.assertIn("moved to",self.turn("जी हाँ।"))
        self.assertNotEqual(old,visit["slot_id"])


# ConnectedCase shares its finite five-day appointment inventory per class.
# Isolate the extra writes from date-navigation fixtures.
class ProtectedReadbackTests(ConnectedCase):
    turn_full = NavigationTests.turn_full
    known_caller = NavigationTests.known_caller
    identify = NavigationTests.identify
    visit = NavigationTests.visit
    demo = NavigationTests.demo
    move_fixture = MoveDraftTests.move_fixture

    def test_unclear_move_must_not_search_again(self):
        visit,_=self.move_fixture()
        before=hospital_desk.session(self.db,self.call)[10]
        old=visit["slot_id"]
        with patch.object(hospital_desk.waitlist,"keep",side_effect=AssertionError("fresh search")):
            current=self.hospital.view(visit["id"])
            self.assertIn("can see you",hospital_desk.propose_move(
                self.db,self.call,"unclear follow up",current,before))
            self.turn("टे बीट प्लीज़")
            self.assertEqual(before,hospital_desk.session(self.db,self.call)[10])
            self.assertEqual(old,visit["slot_id"])

    def test_unclear_readback_can_recover_without_changing_the_visit(self):
        self.demo()
        visit,_=self.visit()
        old=visit["slot_id"]
        self.assertIn("can see you",self.turn("2 april 1985"))
        self.turn("डेबीट प्लीज़")
        self.assertEqual(old,visit["slot_id"])
        self.assertIn("can see you",self.turn("दोबारा बताइए।"))
        self.assertEqual(old,visit["slot_id"])
        self.assertIn("moved to",self.turn("जी हाँ।"))
        self.assertNotEqual(old,visit["slot_id"])

    def test_repeated_move_does_not_wait_for_generated_wording(self):
        import voice
        self.move_fixture()
        reply=self.turn("Please repeat.")
        self.assertIn("can see you",reply)
        with patch.dict(os.environ,VOCURA_SPEAK="model"):
            line,how=voice.speak("","Please repeat.",reply)
        self.assertEqual(how,"exact")
        import re
        clocks=r"\d{1,2}:\d{2} [AP]M"
        expected=re.findall(clocks,reply)
        self.assertEqual(len(expected),2)
        from datetime import datetime
        def times(values):
            return [datetime.strptime(v,"%I:%M %p").time() for v in values]
        self.assertEqual(times(re.findall(clocks,line)),times(expected))
        self.assertIn("instead",line)

    def test_full_move_command_and_danger_are_distinct(self):
        visit,_=self.move_fixture()
        old=visit["slot_id"]
        self.assertTrue(self.turn_full("Yes move it, I cannot breathe")["triage"])
        self.assertEqual(old,visit["slot_id"])
        visit,_=self.move_fixture()
        old=visit["slot_id"]
        self.intent.reset_mock()
        result=self.turn_full("Yes, move it.")
        self.assertIn("moved to",result["reply"])
        self.assertNotEqual(old,visit["slot_id"])
        import orchestrator
        if orchestrator.enabled():
            self.intent.assert_not_called()
