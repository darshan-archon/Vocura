"""Cross-channel contract and mutation invariants, through authenticated FastAPI routes."""
import os
from unittest.mock import patch
from uuid import uuid4

import office_language
import danger
from test_control import Controlled


class DecisionPaths(Controlled):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified",VOCURA_SPEAK="off"))
        self.intent.return_value="book"

    def start(self,typed):
        self.typed=typed
        made=self.client.post("/api/calls",json={"language":"en-IN"}).json()
        self.call,self.secret,self.last=made["call"],made["close_secret"],None
        self.patient=self.hospital.register("Test Visitor","1985-04-02","98"+str(uuid4().int)[:8])
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s",(self.patient,self.call))
        self.addCleanup(self.db.execute,"UPDATE calls SET closed_at=now() WHERE id=%s",(self.call,))

    def submit(self,text,retry=False):
        key=str(uuid4())
        shown=self.last
        def send():
            self.last=shown
            if self.typed:
                r=self.client.post(f"/api/calls/{self.call}/text",json=dict(
                    turn_id=key,displayed_turn=shown,text=text,secret=self.secret))
                r.raise_for_status()
                self.last=key
                return r.json()["reply"]
            return self.say(text,key=key)["reply"]
        reply=send()
        if retry:
            self.assertEqual(send(),reply)
        meta=self.db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(key,)).fetchone()[0]
        return reply,meta["decision"]

    def check_path(self,typed):
        # Independent classes have separate fake hospitals. Reusing the same
        # slot in a shared hospital tests competition rather than parity.
        self.start(typed)
        seq=[]
        for n,msg in enumerate(("Book Dr Neha Shah tomorrow at four pm","I'll wait before confirming.",
                "That suits me. Yes, confirm the four pm slot.")):
            reply,choice=self.submit(msg,retry=True)
            self.assertEqual(choice["base_version"],n)
            self.assertEqual(choice["version"],n+1)
            seq.append(choice["action"])
            if n==0:
                offer=self.offered()
                self.assertTrue(offer,reply)
            if n==1:
                self.assertEqual(self.offered(),offer)
            self.assertEqual(self.booked(),int(n==2),(typed,msg,choice,reply,self.checks(),str(offer)))
        self.assertEqual(seq[1:],["hold","consent"])
        self.assertEqual(seq,["workflow","hold","consent"])

    def test_voice_path(self):
        self.check_path(False)

    def test_pause_never_converts_a_bare_acknowledgement(self):
        for typed in (False,True):
            self.start(typed)
            self.submit("Book Dr Neha Shah tomorrow at four pm")
            before=self.offered()
            self.assertTrue(before)
            self.submit("Wait, don't book it yet.")
            _,choice=self.submit("yes")
            self.assertEqual(choice["action"],"clarify")
            self.assertEqual(self.offered(),before)
            self.assertEqual(self.booked(),0)

    def test_policy_and_waiting_parity(self):
        self.intent.return_value="other"
        for typed in (True,False):
            self.start(typed)
            reply,choice=self.submit("What is the consultation fee?")
            self.assertIn("500",reply)
            self.assertEqual(choice["subject"],"consultation_fee")
            reply,choice=self.submit("What about the amount again?")
            self.assertIn("500",reply)
            self.submit("Please connect me to the receptionist")
            with patch.object(danger,"enabled",return_value=True),patch.object(danger,"look",return_value="now"):
                reply,choice=self.submit("Hello ji, abhi request pending hai kya? Mujhe koi sunai nahi de raha.")
                self.assertEqual(choice["action"],"staff_status")
                self.assertFalse(choice["urgent"])
                self.assertEqual(choice["handoff"],"waiting")
                reply,choice=self.submit("I can't hear anyone and my mother can't breathe")
                self.assertTrue(choice["urgent"])
                self.assertEqual(self.booked(),0)

    def test_nonconsent_cannot_create_a_booking(self):
        self.intent.return_value="other"
        for text in ("Please hold that for a moment.","Let me ask my family first.",
                     "Sounds good, but first tell me the fee.","Wait, don't book it yet.",
                     "I'll think about it.","Don't give me another time.","I'll confirm later."):
            with self.subTest(msg=text):
                self.start(False)
                self.submit("Book Dr Neha Shah tomorrow at four pm")
                before=self.offered()
                self.assertTrue(before)
                reply,choice=self.submit(text)
                self.assertEqual(self.booked(),0)
                self.assertEqual(self.offered(),before,(text,choice,reply))
                if "fee" not in text:
                    self.assertEqual(choice["action"],"hold",reply)
                else:
                    self.assertIn("500",reply)

    def test_alert_after_status_and_interruption(self):
        for typed in (False,True):
            self.start(typed)
            self.intent.return_value="other"
            self.submit("Please connect me to a receptionist")
            reply,_=self.submit("My father is unconscious")
            self.assertIn("112",reply)
            reply,_=self.submit("Is anyone there?")
            self.assertTrue(reply)
            reply,meta=self.submit("My father is not breathing",retry=True)
            self.assertTrue(meta["urgent"])
            self.assertIn("112",reply)
            if not typed:
                reply=self.say("My father is not breathing",heard="interrupted",interrupted=True)
                self.assertIn("112",reply["reply"])
            self.assertEqual(self.booked(),0)

    def test_bounded_arrival_and_confirmation(self):
        text="माताजी को कार से उतरने में मदद चाहिए। पहुँचने पर किससे संपर्क करें?"
        self.assertEqual(office_language.policy_subject(text,()),"accessibility")
        for extra in (" साँस नहीं आ रही"," अभी गिर गई हैं"," बेहोश हैं"," now"," दर्द है"):
            self.assertIsNone(office_language.policy_subject(text+extra,()))
        self.assertIsNone(office_language.policy_subject("गाड़ी से उतरने में मदद चाहिए",()))
        approval="हाँ जी, साढ़े नौ ठीक है। यह समय पक्का कर दीजिए"
        self.assertEqual(office_language.parse(approval).kind,"timed_consent")
        for suffix in ("?", " मत कीजिए", " या दस बजे", " कल नहीं"):
            frame=office_language.parse(approval+suffix)
            self.assertFalse(frame and frame.kind=="timed_consent")

    def test_scope_excludes_unknown_and_mixed_clauses(self):
        for extra in (" breath", " I fell", " chest pain", " bleeding", " saans nahi aa rahi", " बेहोश"):
            self.assertFalse(office_language.line_status("I cannot hear anyone"+extra))
            self.assertIsNone(office_language.policy_subject("When are routine blood reports ready"+extra,()))
            self.assertIsNone(office_language.appointment_act("Yes, confirm the four pm slot"+extra))
        for text in ("Is my urine report ready?","What does my urine result mean?",
                     "Is his routine blood report ready today?","How high is my blood sugar?"):
            self.assertIsNone(office_language.policy_subject(text,()))
        for text in ("Yes, that works.","That one is fine, please confirm.","Okay ji, book the four PM slot."):
            self.assertIsNotNone(office_language.appointment_act(text),text)
            self.assertIn(office_language.appointment_act(text).kind,("explicit_consent","timed_consent"),text)


class TypedDecisionPath(Controlled):
    start = DecisionPaths.start
    submit = DecisionPaths.submit
    check_path = DecisionPaths.check_path

    def test_typed_path(self):
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified",VOCURA_SPEAK="off"))
        self.intent.return_value="book"
        self.check_path(True)


del Controlled
