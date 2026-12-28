import os
from unittest.mock import patch
from test_control import Controlled
import main
import reception_memory


class History(Controlled):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified",VOCURA_SPEAK="off"))
        self.enterContext(patch.object(main,"TURNS_PER_MINUTE",180))
        self.intent.return_value="other"
        self.new_call()

    def meta(self):
        return self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s AND turn_id=%s",(self.call,self.last)).fetchone()[0]

    def test_spoken_location_variants_are_whole_questions(self):
        import public_dialogue as public
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"):
            for text,key,focus in (("सार्वजनिक शौचालय कहाँ हैं?","facilities.location","toilets"),
                                   ("drinking water कहाँ है?","facilities.location","water"),
                                   ("bathroom कहाँ है? कृपया बताइए।","facilities.location","toilets"),
                                   ("दवा की दुकान कहाँ से पहुँच सकती है?","pharmacy.location",""),
                                   ("फ़ॉार्मेसी कहाँ है?","pharmacy.location",""),
                                   ("दवा की दुकान का रास्ता कहाँ है?","pharmacy.location",""),
                                   ("कैटीन कहाँ स्थित है?","canteen.location",""),
                                   ("कैटीन कहाँ आती है?","canteen.location",""),
                                   ("कैं्टीन कब खुलती है?","canteen.hours",""),
                                   ("कैं्टीन कितने समय में खुलती है?","canteen.hours",""),
                                   ("गाड़ी की पार्किंग कहाँ है?","parking.location",""),
                                 ("Where can visitors park?","parking.location",""),
                                   ("कैंटीन कहाँ स्थित है?","canteen.location",""),
                                   ("Parking क्षेत्र कहाँ है?","parking.location","")):
                with self.subTest(text=text):
                    brief=public.project(text,[dict(public_greeting=True)],1)
                    self.assertIsNotNone(brief)
                    self.assertEqual((brief.concept,brief.facility),(key,focus))
                    self.assertIsNone(public.project(text+" I cannot breathe",[],0))
                    self.assertIsNone(public.project(text+" मेरा नंबर 12345",[],0))

    def test_unclear_return_does_not_assume_a_new_directory_request(self):
        self.say("Where is parking?")
        self.say("Where is the pharmacy?")
        self.say("Dr. Arjun Mehta की बात पर वापस कहाँ रखा जाए?")
        self.assertEqual(self.meta()["decision"]["origin"],"uncertain_revisit")
        self.say("parking की बात पर वापस चलें")
        self.assertEqual(self.meta().get("reference"),"subject")
        self.assertIn("112",self.say("मेरे सीने में दर्द है वाली बात पर वापस चलें")["reply"])

    def test_parking_hours_do_not_use_clinic_times(self):
        self.say("पार्किंग कितने समय में खुलता है?")
        self.assertEqual(self.meta().get("reference"),"unknown_hours")

    def test_retail_location_does_not_start_booking(self):
        import public_dialogue
        for question in ("क्या यहाँ book store है?", "Where is the bookstore?", "gift shop कहाँ है?"):
            self.say(question)
            self.assertEqual(self.meta().get("reference"),"unverified_amenity")
            self.assertFalse(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s",(self.call,)).fetchone())
        for text in ("book me an appointment","i collapsed at the book store","book store and a doctor"):
            self.assertFalse(public_dialogue.retail_question(text))

    def test_followup_respects_subject_and_missing_hours(self):
        from control import recall
        for text in ("and how late is it open","उसकी टाइमिंग क्या है","wo kab close hota hai"):
            self.assertEqual(recall.resolve(text,[dict(public_brief="canteen.location")]).topic,"canteen")
            self.assertEqual(recall.resolve(text,[dict(public_brief="parking.location")]).action,"unknown_hours")
            self.assertEqual(recall.resolve(text,[dict(public_brief="parking.location",
                                                       public_extra="pharmacy.hours")]).action,"which_place")
            self.assertIsNone(recall.resolve(text+" i cannot breathe",[dict(topics=["pharmacy"])]))
        self.say("Where is the pharmacy?")
        self.assertIn("pharmacy",self.say("And how late is it open?")["reply"].lower())
        self.assertEqual(self.meta().get("reference"),"guide")

    def test_lift_schedule_is_not_a_ramp_or_outpatient_schedule(self):
        self.say("Where are the public lifts located?")
        self.assertIn("confirmed hours",self.say("Do you have a wheelchair accessible lift schedule?")["reply"])
        self.assertIn("confirm wheelchair access to the lifts",self.say("Do you have a wheelchair accessible lift?")["reply"])
        self.assertIn("112",self.say("lift hours i cannot breathe")["reply"])

    def test_indirect_directions_and_opening_duration(self):
        import public_dialogue
        self.say("Where is the canteen?")
        reply=self.say("What's the best way to get there from here?")["reply"]
        self.assertIn("Block C",reply)
        for question in ("Pharmacy के खुले करने की अवधि कितनी है","दवा की दुकान के खुलने का समय क्या है"):
            self.assertEqual(public_dialogue.facility(question.lower()),"pharmacy.hours")
            self.assertIsNone(public_dialogue.facility(question.lower()+" सांस नहीं आ रही"))
        self.assertIsNone(public_dialogue.facility("pharmacy की फीस कितनी है"))
        for question in ("what are the cafeterias operating hours","what are the cafeteria's opening hours"):
            self.assertEqual(public_dialogue.facility(question),"canteen.hours")
            self.assertIsNone(public_dialogue.facility(question+" i collapsed"))

    def test_name_in_food_question_is_not_a_visit_request(self):
        self.say("Where is the canteen?")
        self.say("Dr. Anil Rao को कितनी बार दिन में खाने की ज़रूरत है?")
        self.assertEqual(self.meta()["decision"]["origin"],"uncertain_subject")
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        self.assertIn("112", self.say("Dr Rao I have chest pain after eating")["reply"])

    def test_parking_scope_is_not_ordinary_visitor_parking(self):
        import public_dialogue
        for text in ("Do you have information on accessible parking?",
                     "हवाई airport में visitor के लिए parking location कहाँ है?"):
            reply=self.say(text)["reply"]
            self.assertEqual(self.meta()["reference"],"parking_scope")
            self.assertNotIn("main lobby",reply.lower())
        self.assertIsNone(public_dialogue.facility("where is disabled parking i have chest pain"))

    def test_public_long_call(self):
        self.say("Where can I park?")
        self.assertIn("parking",self.meta().get("topics",[]))
        for _ in range(26):
            self.say("Where is the pharmacy?")
        memory=reception_memory.context(self.db,self.call,"Where can I park?")
        self.assertLessEqual(len(memory.get("history",[])),3)
        self.assertIn("park",str(memory["history"]).lower())
        result=self.say("Go back to my first question")
        self.assertIn("parking",result["reply"].lower())
        self.assertEqual(self.meta().get("revisited"),1)
        self.assertIn("pharmacy",self.say("return to turn 17")["reply"].lower())
        self.assertIn("parking",self.say("parking wali baat pe wapas chalo")["reply"].lower())

    def test_charge_after_parking(self):
        self.say("I'm coming by car. Where can I park?")
        for phrase in ("And how much does that cost?", "उसका चार्ज कितना है?", "iska charge kitna hai"):
            self.assertNotIn("500",self.say(phrase)["reply"])
            self.assertEqual(self.meta().get("reference"),"price_scope")
        self.assertIn("500",self.say("What is the consultation fee?")["reply"])

    def test_draft_is_not_replayed(self):
        self.new_call(patient=False)
        self.last=None
        self.say("Book an appointment")
        self.say("9876543210")
        answer=self.say("go back to turn 2")["reply"]
        self.assertNotIn("98765",answer.replace(" ",""))
        self.assertNotIn("98765",str(reception_memory.context(self.db,self.call,"repeat")))
        self.assertTrue(self.say("go back to turn 1, I cannot breathe")["triage"])

    def test_reset_is_a_boundary(self):
        self.say("Where is the pharmacy?")
        self.say("start over")
        result=self.say("go back to turn 1")
        self.assertNotIn("pharmacy",result["reply"].lower())
        self.assertNotIn("revisited",self.meta())

    def test_recheck_previous_offer(self):
        self.say("Please book Dr Neha Shah tomorrow at four pm")
        old=self.offered()
        self.assertTrue(old)
        self.say("Actually Dr Rao instead")
        self.assertNotEqual(old,self.offered())
        answer=self.say("go back to turn 1")["reply"]
        self.assertEqual(old,self.offered(),answer)
        self.assertEqual(self.booked(),0)
        self.say("yes confirm",heard="interrupted")
        self.assertEqual(self.booked(),0)

    def test_boundary_after_interruption(self):
        self.say("Where is the pharmacy?")
        self.say("go back to turn 1",heard="interrupted",interrupted=True)
        self.assertNotIn("revisited",self.meta())

    def test_preference_revisions_are_not_receipts(self):
        self.say("I prefer Friday morning")
        self.say("Actually Monday afternoon")
        self.assertIn("Friday",self.say("Which day did I originally mention?")["reply"])
        self.assertIn("Monday",self.say("Which day did I last mention?")["reply"])
        self.assertEqual(self.booked(),0)

    def test_recap_only_returns_public_labels(self):
        self.say("Where is the pharmacy?")
        self.say("Where can I park?")
        reply=self.say("What have we discussed?")["reply"]
        self.assertIn("parking",reply)
        self.assertIn("pharmacy",reply)
        self.assertIn("turn 1",reply)

    def test_pickup_is_a_whole_question(self):
        import public_dialogue
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"):
            for text in ("मुझे दवा लेनी है। Pharmacy कहाँ है?", "Hospital में parking available है क्या?"):
                self.assertIsNotNone(public_dialogue.project(text,[],0))
                self.assertIsNone(public_dialogue.project(text+" I took too many tablets",[],0))
            history=[dict(public_brief="parking.location")]*12
            self.assertIsNotNone(public_dialogue.project("Where is the pharmacy?",history,33))
            self.assertIsNone(public_dialogue.project("Where is the pharmacy?",history[:8],33))

    def test_spoken_ordinal_and_topic(self):
        self.say("Where is the pharmacy?")
        self.say("गाड़ी कहाँ खड़ी कर सकते हैं?")
        self.assertEqual(self.meta().get("reference"),"guide")
        self.say("पहले वाले सवाल पर वापस चलें।")
        self.assertEqual(self.meta().get("revisited"),1)
        self.say("पहले parking वाली बात पर वापस चल।")
        self.assertEqual(self.meta().get("revisited"),2)

    def test_relative_recall(self):
        self.say("Where is the pharmacy?")
        self.say("Where can I park?")
        self.assertIn("pharmacy",self.say("can we go back 2 questions?")["reply"].lower())
        self.assertEqual(self.meta()["revisited"],1)
        self.say("go back 19 steps")
        self.assertNotIn("revisited",self.meta())

    def test_partial_speech_cannot_claim_a_time(self):
        import hospital_link,waitlist
        token=hospital_link.rehearsing.set(True)
        try:
            with patch.object(waitlist.psycopg,"connect") as connect:
                with self.assertRaises(hospital_link.Rehearsal):
                    waitlist.claim(self.call,None,None)
                connect.assert_not_called()
        finally:
            hospital_link.rehearsing.reset(token)

    def test_mixed_warning_is_not_a_history_command(self):
        self.say("Where can I park?")
        self.assertTrue(self.say("Go back to parking, I can't breathe")["triage"])
        self.assertNotIn("revisited",self.meta())

    def test_more_details_after_another_topic(self):
        self.say("Where is the pharmacy?")
        for words,topic in [("Parking के बारे में कुछ अन्य जानकारी चाहती हो?", "parking"),
                            ("pharmacy ke baare mein aur batao","pharmacy"),
                            ("can you tell me more about the canteen?", "canteen")]:
            self.say(words)
            self.assertIn(topic,self.meta()["topics"])
            self.assertEqual(self.meta()["reference"],"guide")
        self.assertTrue(self.say("Tell me more about parking, I can't breathe")["triage"])

    def test_multilingual_directory_scope(self):
        import public_dialogue as guide
        from speech_rules import surface
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"):
            for raw,concept in [
                ("दवा की दुकान कब बंद होती है?", "pharmacy.hours"),
                ("medical store ki timing kya hai", "pharmacy.hours"),
                ("कैंटीन की लोकेशन बताइए", "canteen.location"),
                ("विजिटर पार्किंग कहाँ मिलेगी", "parking.location")]:
                self.assertEqual(guide.facility(surface(raw)),concept)
                self.assertEqual(guide.project(raw,[],0).concept,concept)
                for suffix in [" and I cannot breathe"," और बेहोश है"," मैंने ज्यादा गोली खाई"]:
                    self.assertIsNone(guide.facility(surface(raw+suffix)))
                    self.assertIsNone(guide.project(raw+suffix,[],0))
            self.assertEqual(guide.project("दवा की दुकान कब बंद होती है?",[],0).focus,"closing")

    def test_parking_detour_no_consultation_fee(self):
        self.new_call(patient=False)
        self.last=None
        self.say("Where is visitor parking?")
        for text in ["Parking का शुल्क कितना है?", "parking ke charges kya hain"]:
            self.assertNotIn("500",self.say(text)["reply"])
            self.assertEqual(self.meta()["reference"],"price_scope")
        self.say("दवा की दुकान कब बंद होती है?")
        self.assertIn("pharmacy",self.meta()["topics"])
        self.assertTrue(self.say("Parking का शुल्क कितना है? I cannot breathe")["triage"])

    def test_local_directory_recovery_is_one_grounded_read(self):
        self.new_call(patient=False)
        self.last=None
        self.say("Parking ka charge kitna hai?")
        for raw,key in [("सार्वजनिक lift कहाँ है?","lifts"),("टॉयलेट कहाँ है?","facilities"),
                        ("Parking स्थल कहाँ है?","parking"),("Where can I find the pharmacy?","pharmacy"),
                        ("Is there a wheelchair accessible entrance?","accessibility")]:
            self.say(raw)
            self.assertEqual(self.meta()["topics"],[key])
            self.assertNotIn("missed",self.meta().get("open") or [])
            self.assertFalse(self.meta().get("provider"))
        self.assertTrue(self.say("Is there parking here? My father is unconscious")["triage"])

    def test_ambiguous_venue_is_not_an_invented_business(self):
        self.new_call(patient=False)
        self.last=None
        for words in ("कौन सी cafe है?", "kaunsi cafe hai", "कौनसा कैफे है?"):
            self.say(words)
            self.assertEqual(self.meta()["reference"],"alternative")
            self.assertEqual(self.meta()["topics"],["canteen"])
        self.assertTrue(self.say("कौन सा cafe है? I can't breathe")["triage"])

    def test_affirmative_fragment_with_unresolved_words_is_not_consent(self):
        for words in ("हाँ, कन थारन।","yes, kuhn tharan","haan koi uljhan"):
            with self.subTest(words=words):
                self.last=None
                self.intent.return_value="book"
                self.offer()
                self.intent.return_value="other"
                result=self.say(words,bilingual=True)
                self.assertEqual(self.booked(),0,result["reply"])
                self.assertNotEqual(self.meta()["decision"]["action"],"consent")
