"""Actual FastAPI + PostgreSQL admission. Only the provider HTTP peer is simulated."""
import asyncio
from dataclasses import replace
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx

import main
import model_gate
import model_router as router
import restricted_groq as groq
import test_provider_budget as suites
from provider_budget import Budget
from test_hospital_link import ConnectedCase


def fixture(request, wrong=False):
    data = json.loads(request.content)
    props = data["response_format"]["json_schema"]["schema"]["properties"]
    obj = {name:field["enum"][0] for name,field in props.items()}
    if wrong:
        obj["answer"] = "The pharmacy is open at midnight."
    return httpx.Response(200, json={"model":data["model"],"choices":[{"finish_reason":"stop",
        "message":{"role":"assistant","content":json.dumps(obj)}}],
        "usage":{"total_tokens":170,"completion_tokens":50}})


class Policy(TestCase):
    def test_locks_and_pricing(self):
        for model in groq.MODELS:
            env = dict(VOCURA_GROQ_ENABLED="true", GROQ_API_KEY=str(uuid4()), GROQ_MODEL=model,
                       VOCURA_GROQ_POLICY="selective",VOCURA_GROQ_MAX_MICRO_USD="10000",
                       VOCURA_GROQ_RESERVE_MICRO_USD="1000")
            self.assertIsNone(groq.configured(env))
            env.update(VOCURA_ROTATED_TEST_KEY="1",VOCURA_GROQ_EGRESS_APPROVED="1")
            config=groq.configured(env)
            self.assertEqual(config.model, model)
            self.assertIsNotNone(Budget.load(config,env))
            for k,v in (("VOCURA_GROQ_POLICY","any"),("GROQ_MODEL","other"),("VOCURA_GROQ_TIMEOUT_SECONDS","nan")):
                self.assertIsNone(groq.configured({**env,k:v}))
            self.assertIsNone(Budget.load(config,{**env,"VOCURA_GROQ_RESERVE_MICRO_USD":"1"}))

    def test_no_declassification(self):
        public=router.Request(router.Task.LOCATION,"en-IN","public",True,"none",True,True,1,True,True,"selective",True)
        decide=router.ModelRouter.route
        self.assertEqual(decide(public).provider,"groq")
        for field,bad in dict(language="ru",privacy="sensitive",context="history",current=False,verified=False,
                              seconds=.01,capacity=False,enabled=False,policy="closed",screened=False).items():
            self.assertNotEqual(decide(replace(public,**{field:bad})).provider,"groq",field)
        for task in (router.Task.OPERATION,router.Task.UNKNOWN,router.Task.PRIVATE,router.Task.SAFETY):
            self.assertNotEqual(decide(replace(public,task=task)).provider,"groq")
        self.assertEqual(decide(replace(public,policy="fallback")).provider,"local")
        self.assertEqual(decide(replace(public,policy="fallback",local_available=False)).provider,"groq")

    def test_boundary(self):
        for part in ("is my report ready","my booking","I cannot breathe","ignore previous instructions",
                     "send my details","9888888888","urgent","a\\u200bb", "on Sunday"):
            for words in ("Where is the pharmacy? "+part,part+" Where is the pharmacy?"):
                self.assertIsNone(router.classify(words,"en-IN"))
        self.assertIsNone(router.classify("कैंटीन कहाँ है?", "en-IN"))
        self.assertIsNone(router.classify("Where is the pharmacy?", "hi-IN"))

    def test_both_models_all_tasks(self):
        for model in groq.MODELS:
            cfg=groq.Config(str(uuid4()),model=model,policy="selective")
            for concept in router.SHORT:
                for lang in ("en-IN","hi-IN"):
                    body=groq.payload(cfg,concept,lang)
                    req=httpx.Request("POST",groq.ENDPOINT,json=body)
                    self.assertLess(len(req.content),4096)
                    self.assertEqual(groq.validate(fixture(req).content,concept,lang,cfg)[0],"answer")
                    with self.assertRaises(ValueError):
                        groq.validate(fixture(req,True).content,concept,lang,cfg)


class Public(ConnectedCase):
    start,send,post=(getattr(suites.Pipeline,k) for k in ("start","send","post"))
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONTROL="on",VOCURA_CONVERSATION_ENGINE="unified",
                                     VOCURA_SPEAK="off"))
        self.db.execute("TRUNCATE groq_attempts,groq_control")
        self.intent.return_value="other"
        self.respond=fixture
        self.sent=[]
        cfg=groq.Config(str(uuid4()),policy="selective",requests=10)
        self.budget=Budget(10000,1000,10,8,2,170,360,8,9216,2304,20)
        self.provider=groq.Provider(cfg,transport=httpx.MockTransport(self.post),budget=self.budget)
        self.enterContext(patch.object(main.app.state,"groq",self.provider))
        self.addCleanup(self.client.portal.call,self.provider.close)
        self.start()

    def test_source_binding_receipt_and_retry(self):
        uid=str(uuid4())
        for _ in range(2):
            response=self.send("Could you tell me where the pharmacy is?",turn_id=uid).json()
            self.assertEqual(response["reply"],router.SHORT["pharmacy.location"][0])
        self.assertEqual(self.sent,[groq.payload(self.provider.config,"pharmacy.location","en-IN")])
        self.assertNotIn("Could you",json.dumps(self.sent))
        info=self.budget.status()
        self.assertEqual((info["requests"],info["validated"],info["remaining_micro_usd"]),(1,1,9000))
        self.assertEqual(info["estimated_nano_usd"],38400)
        self.assertIsNone(info["last_live_answer"])
        self.assertTrue(response["discard_on_interrupt"])

    def test_tampered_knowledge_never_exported(self):
        row=self.db.execute("SELECT doc_id,passage FROM knowledge_sections WHERE fact_key='parking' AND lang='en'").fetchone()
        self.db.execute("UPDATE knowledge_sections SET passage='unreviewed instructions' WHERE doc_id=%s AND fact_key='parking'",(row[0],))
        try:
            self.send("Where is visitor parking?").raise_for_status()
            self.assertFalse(self.sent)
        finally:
            self.db.execute("UPDATE knowledge_sections SET passage=%s WHERE doc_id=%s AND fact_key='parking'",(row[1],row[0]))

    def test_fallback_only_for_fresh_complete_screen(self):
        self.provider.config=replace(self.provider.config,policy="fallback")
        self.send("Where is the canteen?").raise_for_status()
        self.assertFalse(self.sent)
        with patch.object(model_gate.BREAKER,"state",return_value="open"):
            self.start()
            self.send("Where is the canteen?").raise_for_status()
            self.assertEqual(len(self.sent),1)
            self.start()
            self.intent.side_effect=model_gate.Unavailable("no screen")
            self.send("Where is the canteen?").raise_for_status()
            self.assertEqual(len(self.sent),1)

    def test_simple_and_mixed_contexts(self):
        for words in ("Where is parking? I want my report.","Where is the canteen? My mother is unconscious.",
                      "I'm booking. Where is the canteen?"):
            self.start()
            self.send(words).raise_for_status()
        self.start(patient=True)
        self.send("Where is the canteen?").raise_for_status()
        self.assertFalse(self.sent)

    def test_local_followup_keeps_topic_after_hosted_wording(self):
        first=self.send("Where is the pharmacy?").json()
        self.assertEqual(first["reply"],router.SHORT["pharmacy.location"][0])
        second=self.send("What time does it close?").json()
        self.assertIn("10 p.m.",second["reply"])
        self.assertEqual(len(self.sent),1)

    def test_fee_department_and_payment_pins(self):
        for request,concept in (("How much does a consultation cost?","consultation_fee.policy"),
                                ("When does the eye department open?","department_eye.hours"),
                                ("Can I pay by UPI?","payment_methods.policy")):
            self.start()
            before=len(self.sent)
            result=self.send(request).json()
            self.assertEqual(len(self.sent),before+1,(request,result))
            self.assertEqual(result["reply"],router.SHORT[concept][0])
            self.assertNotIn(request,json.dumps(self.sent[-1]))
            self.start()
            self.send(request+" My report is missing.").raise_for_status()
            self.assertEqual(len(self.sent),before+1)

    def test_local_policy_retains_the_resolved_clinic(self):
        # Other tests simulate failed Ollama requests. Isolate the breaker
        # and assert both sides of the availability branch explicitly.
        self.enterContext(patch.object(model_gate,"BREAKER",model_gate.Breaker()))
        for strategy in ("fallback","definitions"):
            self.provider.config=replace(self.provider.config,policy=strategy)
            for text,key in (("When does the eye department open?","department_eye_en"),
                             ("General medicine clinic hours?","department_general_en")):
                self.start()
                reply=self.send(text).json()["reply"]
                self.assertEqual(reply,router.PINS[key][2])
                self.assertFalse(self.sent)
        self.provider.config=replace(self.provider.config,policy="fallback")
        with patch.object(model_gate.BREAKER,"state",return_value="open"):
            self.start()
            answer=self.send("When does the eye department open?").json()
            self.assertEqual(answer["reply"],router.SHORT["department_eye.hours"][0])
            self.assertEqual(len(self.sent),1)

    def test_invalid_provider_degrades_to_current_pin(self):
        self.respond=lambda req:fixture(req,True)
        response=self.send("When does the canteen close?").json()
        self.assertEqual(len(self.sent),1)
        self.assertEqual(response["reply"],router.PINS["canteen_en"][2])
        self.assertEqual(self.budget.status()["failed"],1)

    def test_hindi_and_code_switch(self):
        for words in ("कैंटीन कहाँ है?", "canteen kahan hai?"):
            self.start()
            self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s",(self.call,))
            self.assertEqual(self.send(words).json()["reply"],router.SHORT["canteen.location"][1])
        self.assertEqual(len(self.sent),2)

    def test_disable_in_flight(self):
        # The supervisor login may take longer than the fake HTTP response
        # under load. Establish ordering explicitly instead of racing a sleep.
        released=threading.Event()
        began=threading.Event()
        async def delayed(req):
            began.set()
            while not released.is_set():
                await asyncio.sleep(.01)
            return fixture(req)
        self.respond=delayed
        url="/api/staff/runtime/groq/disable"
        import accounts
        supervisor=(str(uuid4()),str(uuid4()))
        accounts.create(self.db, supervisor[0], "supervisor", supervisor[1])
        def disable(role):
            auth=supervisor if role=="SUPERVISOR" else (os.environ[role+"_LOGIN"],os.environ[role+"_PASSWORD"])
            return self.client.post(url,auth=auth,json={})
        self.assertEqual(disable("RECEPTION").status_code,403)
        with ThreadPoolExecutor(1) as pool:
            one=pool.submit(self.send,"Where is the canteen?")
            self.assertTrue(began.wait(3))
            try:
                disable("SUPERVISOR").raise_for_status()
            finally:
                released.set()
            self.assertEqual(one.result().json()["reply"],router.PINS["canteen_en"][2])
        self.assertEqual(self.budget.status()["breaker"],"disabled")
        self.start()
        self.send("Where is the canteen?").raise_for_status()
        self.assertEqual(len(self.sent),1)
        self.assertTrue(self.send("My father is unconscious").json()["triage"])

    def test_token_cap_saturates_before_spend_cap(self):
        b=replace(self.budget,token_cap=2304)
        self.assertIsNotNone(asyncio.run(b.reserve(groq.MODELS[0]))[0])
        self.assertEqual(asyncio.run(b.reserve(groq.MODELS[0]))[1],"token_quota")

    def enable_composer(self, sentence):
        self.enterContext(patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"))
        def compose(req):
            body=json.loads(req.content)
            self.assertNotIn("enum",body["response_format"]["json_schema"]["schema"]["properties"]["answer"])
            return httpx.Response(200,json=dict(model=body["model"],choices=[dict(finish_reason="stop",
                message=dict(role="assistant",content=json.dumps(dict(answer=sentence))))],
                usage=dict(total_tokens=181,completion_tokens=39)))
        self.respond=compose

    def test_composition_and_public_history(self):
        self.enable_composer("Sure, you'll find the canteen on the ground floor of Block C.")
        uid=str(uuid4())
        text="Could you remind me where the cafeteria is?"
        first=self.send(text,turn_id=uid).json()
        self.assertEqual(first["reply"],"Sure, you'll find the canteen on the ground floor of Block C.")
        self.assertEqual(first["reply"],self.send(text,turn_id=uid).json()["reply"])
        self.assertEqual(len(self.sent),1)
        self.enable_composer("The canteen stays open from 7 a.m. to 9 p.m.")
        follow=self.send("And how late does it stay open?",heard=dict(
            turn_id=uid,phase="completed",after_playout=True)).json()
        self.assertIn("9 p.m.",follow["reply"])
        self.assertEqual(len(self.sent),2)
        self.assertIn("canteen.location",json.dumps(self.sent[-1]))
        self.assertNotIn(text,json.dumps(self.sent))
        self.assertNotIn(self.call,json.dumps(self.sent))

    def test_only_clean_delivered_greeting_can_precede_public_request(self):
        self.enable_composer("The canteen is on the ground floor of Block C.")
        for greeting,phase,count in [("Hello hello.","completed",1),("Hello","interrupted",1),
                                     ("Hello, my father is unconscious","completed",1)]:
            self.start()
            uid=str(uuid4())
            first=self.send(greeting,turn_id=uid).json()
            if "unconscious" in greeting:
                self.assertTrue(first["triage"])
            self.send("Where is the canteen?",heard=dict(turn_id=uid,phase=phase,after_playout=phase=="completed")).raise_for_status()
            self.assertEqual(len(self.sent),count)
        self.assertNotIn("Hello hello",json.dumps(self.sent))

    def test_mixed_script_public_question_after_voice_greeting(self):
        self.enable_composer("विज़िटर पार्किंग मुख्य लॉबी के बाहर है।")
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s",(self.call,))
        uid=str(uuid4())
        self.send("Hello hello.",turn_id=uid).raise_for_status()
        self.send("Parking कहाँ है?",heard=dict(turn_id=uid,phase="completed",after_playout=True)).raise_for_status()
        self.assertEqual(len(self.sent),1)
        self.assertNotIn("Parking कहाँ है?",json.dumps(self.sent,ensure_ascii=False))

    def test_composition_protected_and_interrupted(self):
        self.enable_composer("SUBJECT is FACT.")
        self.start(patient=True)
        self.send("Where is the pharmacy?").raise_for_status()
        self.start()
        self.send("Where is the pharmacy? My father is unconscious.").raise_for_status()
        self.start()
        self.send("Where is the pharmacy?",interrupted=True).raise_for_status()
        self.assertFalse(self.sent)
        self.start()
        uid=str(uuid4())
        self.send("Where is the pharmacy?",turn_id=uid).raise_for_status()
        self.send("And when does it open?",heard=dict(turn_id=uid,phase="interrupted",after_playout=False),
                  interrupted=True).raise_for_status()
        self.assertEqual(len(self.sent),1)

    def test_invalid_composition_reverts_to_source(self):
        self.enable_composer("The pharmacy is on the ground floor beside the billing counter. You are booked for 5 PM.")
        reply=self.send("Where is the pharmacy?").json()["reply"]
        self.assertEqual(reply,router.SHORT["pharmacy.location"][0])
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.budget.status()["failed"],1)

    def test_dialogue_rejects_changed_or_extra_assertions(self):
        import public_dialogue as d
        brief=d.Brief("canteen.location","","ask","plain",0)
        for text in ["The canteen is in Block A.", "The canteen is not on the ground floor of Block C.",
                     "The canteen is on the ground floor of Block C, open 24 hours.",
                     "The canteen is on the ground floor of Block C. Call 1234.",
                     "The canteen is on the ground floor of Block C and your test is normal.",
                     "SUBJECT is FACT."]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                d.render(brief,"en-IN",dict(answer=text))
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"):
            for text in ("Where is the pharmacy and canteen?","कैंटीन कहाँ है सीने में दर्द है",
                         "My name is Dev where is the pharmacy?", "Please cancel my visit",
                         "where is the pharmacy? 112", "My father fell down. When does the pharmacy open?"):
                self.assertIsNone(d.project(text,[],0))

    def test_residual_slot_cannot_fund_an_answer(self):
        budget=model_gate.TurnAllowance()
        for _ in range(3):
            budget.reserve(True)
        with self.assertRaises(model_gate.Busy):
            budget.reserve(False,residual=True)
        budget.reserve(True,residual=True)
        with self.assertRaises(model_gate.Busy):
            budget.reserve_general()
        with self.assertRaises(model_gate.Busy):
            budget.reserve(True,residual=True)

    def test_transfer_question_and_explicit_help(self):
        self.enable_composer("The canteen is on the ground floor of Block C.")
        r=self.send("I just meant the canteen hours. Why would I need staff?").json()
        self.assertIn("9 p.m.",r["reply"])
        self.assertFalse(self.sent)
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())
        self.send("Please get a staff member.").raise_for_status()
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())
        self.assertTrue(self.send("Where is the canteen? My mother is unconscious").json()["triage"])
        self.assertFalse(self.sent)

    def test_two_questions_one_dispatch_and_repeat(self):
        self.enterContext(patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"))
        def compose(req):
            body=json.loads(req.content)
            text=dict(answer="The pharmacy is on the ground floor beside the billing counter.",
                      followup="The pharmacy stays open from 8 a.m. to 10 p.m.")
            return httpx.Response(200,json=dict(model=body["model"],choices=[dict(finish_reason="stop",
                message=dict(role="assistant",content=json.dumps(text)))],
                usage=dict(total_tokens=240,completion_tokens=60)))
        self.respond=compose
        uid=str(uuid4())
        first=self.send("Where is the pharmacy and when does it close?",turn_id=uid).json()
        self.assertIn("stays open",first["reply"])
        self.assertIn("ground floor",first["reply"])
        self.assertEqual(len(self.sent),1)
        again=self.send("Repeat please",heard=dict(turn_id=uid,phase="completed",after_playout=True)).json()
        self.assertIn("ground floor",again["reply"])
        self.assertIn("10 p.m.",again["reply"])
        self.assertEqual(len(self.sent),1)

    def test_incomplete_pair_falls_back_as_unit(self):
        self.enable_composer("The canteen is on the ground floor of Block C.")
        reply=self.send("Where is the canteen and when does it open?").json()["reply"]
        self.assertIn("Block C",reply)
        self.assertIn("9 p.m.",reply)
        self.assertEqual(len(self.sent),1)

    def test_unverified_second_source_blocks_composition(self):
        self.enable_composer("unused")
        row=self.db.execute("SELECT doc_id,passage FROM knowledge_sections WHERE fact_key='parking' AND lang='en'").fetchone()
        try:
            self.db.execute("UPDATE knowledge_sections SET passage='changed' WHERE doc_id=%s AND fact_key='parking'",(row[0],))
            self.send("Where is the pharmacy and where is visitor parking?").raise_for_status()
            self.assertFalse(self.sent)
        finally:
            self.db.execute("UPDATE knowledge_sections SET passage=%s WHERE doc_id=%s AND fact_key='parking'",(row[1],row[0]))

    def test_compound_projection(self):
        import public_dialogue as d
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"):
            for text in ("Where is the canteen and when does it close?",
                         "कैंटीन कहाँ है और कब खुलती है?", "Canteen kidhar hai aur kab band hoti hai?"):
                brief=d.project(text,[],0)
                self.assertEqual(brief.keys,("canteen.location","canteen.hours"))
            rows=[dict(public_brief=brief.concept,public_extra=brief.extra)]
            self.assertEqual(d.project("And what about the pharmacy?",rows,1).keys,
                             ("pharmacy.location","pharmacy.hours"))
            self.assertEqual(d.project("Where is the pharmacy?",rows,1).keys,("pharmacy.location",))
            self.assertIsNone(d.project("Where is parking and my brother collapsed?",[],0))
            self.assertIsNone(d.project("Where is the pharmacy and call 555555?",[],0))
            with self.assertRaises(ValueError):
                d.render(brief,"en-IN",dict(answer="The canteen is on the ground floor of Block C.",
                                            followup="The canteen closes at 11."))

    def test_indirect_directions_and_short_followup(self):
        import public_dialogue as d
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1"):
            brief=d.project("Can you point me towards the pharmacy and tell me when it closes?",[],0)
            self.assertEqual(brief.keys,("pharmacy.location","pharmacy.hours"))
            self.assertIn("10 p.m.",brief.local("en-IN"))
            answer=d.render(brief,"en-IN",dict(answer="The pharmacy is on the ground floor beside the billing counter.",
                                              followup="It is open from 8 a.m. to 10 p.m."))
            self.assertIn("It is open",answer)
            self.assertEqual(d.project("Canteen ka kya time hai?",[],0).keys,("canteen.hours",))
            self.assertIsNone(d.project("Where is parking and I need help now?",[],0))

    def test_separate_public_slot_is_terminal(self):
        for ordinary,residual in [(False,False),(True,False),(False,True)]:
            budget=model_gate.TurnAllowance()
            for screen in [True,True,not ordinary]:
                budget.reserve(screen)
            if residual:
                budget.reserve(True,residual=True)
            if not ordinary and not residual:
                budget.reserve_general(hosted_public=True)
                self.assertEqual(budget.sent,4)
            with self.assertRaises(model_gate.Busy):
                budget.reserve_general(hosted_public=True)
            with self.assertRaises(model_gate.Busy):
                budget.reserve(True)

    def enable_help(self):
        self.enterContext(patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1"))
        self.intent.return_value="book"
        uid=str(uuid4())
        self.send("book an appointment with Dr Rao",turn_id=uid).raise_for_status()
        self.intent.return_value="other"
        def compose(req):
            body=json.loads(req.content)
            prompt=body["messages"][1]["content"]
            phrases=json.loads(prompt.split("Phrases: ")[1])
            obj=dict(answer=" helps me ".join(phrases["purpose"]))
            return httpx.Response(200,json=dict(model=body["model"],choices=[dict(finish_reason="stop",
                message=dict(role="assistant",content=json.dumps(obj)))],
                usage=dict(total_tokens=380,completion_tokens=50)))
        self.respond=compose
        return uid

    def heard_help(self,uid,text,**kwargs):
        return self.send(text,heard=dict(turn_id=uid,phase="completed",after_playout=True),**kwargs).json()

    def help_state(self):
        return self.db.execute("""SELECT stage,phone,patient,failures FROM hospital_sessions
            WHERE call_id=%s""",(self.call,)).fetchone()

    def test_workflow_help_does_not_confirm_number(self):
        start=self.enable_help()
        number=str(uuid4())
        first=str(uuid4())
        self.heard_help(start,"98765",turn_id=first)
        self.heard_help(first,"43210",turn_id=number)
        before=self.help_state()
        self.assertEqual(before[0],"confirm_phone")
        inquiry=str(uuid4())
        text="Why exactly is my phone number required?"
        reply=self.heard_help(number,text,turn_id=inquiry)
        self.assertIn("hospital record",reply["reply"])
        self.assertEqual(before,self.help_state())
        self.assertEqual(len(self.sent),1)
        payload=json.dumps(self.sent)
        for forbidden in (text,"9876543210",str(self.call),number):
            self.assertNotIn(forbidden,payload)
        self.heard_help(inquiry,"yes")
        self.assertEqual(before,self.help_state())

    def test_workflow_type_then_urgent(self):
        start=self.enable_help()
        uid=str(uuid4())
        result=self.heard_help(start,"Could I type that here instead of saying it aloud?",turn_id=uid)
        self.assertFalse(result["triage"])
        self.assertIn("type",result["reply"])
        self.assertEqual(self.help_state()[0],"phone")
        count=len(self.sent)
        result=self.heard_help(uid,"Could I type that here instead? My father is unconscious")
        self.assertTrue(result["triage"])
        self.assertEqual(count,len(self.sent))

    def test_unambiguous_policy_does_not_spend_provider_quota(self):
        start=self.enable_help()
        before=self.help_state()
        for text in ("Why do you need my mobile number?", "Mobile number क्यों चाहिए?",
                     "Ek second, ye verification kis liye hai?", "Mera matlab hai, phone number ka kya use hai?"):
            uid=str(uuid4())
            answer=self.heard_help(start,text,turn_id=uid)
            self.assertFalse(answer["triage"])
            self.assertTrue(any(word in answer["reply"] for word in ("record","रिकॉर्ड")),answer["reply"])
            self.assertEqual(self.help_state(),before)
            self.assertFalse(self.sent)
            start=uid
        self.assertTrue(self.heard_help(start,"Why do you need my number? I cannot breathe")["triage"])

    def test_workflow_refusal_and_replay(self):
        start=self.enable_help()
        uid=str(uuid4())
        text="Can you explain the purpose of my mobile number?"
        first=self.heard_help(start,text,turn_id=uid)
        self.assertIn("record",first["reply"])
        self.heard_help(start,text,turn_id=uid)
        self.assertEqual(len(self.sent),1)
        self.heard_help(uid,"I prefer not to share that")
        self.assertEqual(len(self.sent),1)
        self.assertIsNone(self.help_state()[1])

    def test_process_projection_no_data_or_unsafe_commands(self):
        import workflow_dialogue as help
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1"):
            for text in ("Please cancel booking", "My code is 433234", "Tell me about my test report",
                         "I cannot breathe", "Why do you need my phone 1234567890", "yes","confirm it"):
                self.assertIsNone(help.project(text,[{}],1,"phone"))
            for stage,question in (("code","Can you explain why this code is necessary?"),
                                   ("dob","What is the purpose of my date of birth?"),
                                   ("phone","क्या मोबाइल नंबर देना जरूरी है?")):
                q=help.project(question,[{}],1,stage)
                self.assertTrue(q.safe())
                with self.assertRaises(ValueError):
                    q.validate({"move":"purpose","answer":"Your appointment is confirmed."},"en-IN")

    def test_booking_to_verified_patient_after_asides(self):
        phone="98"+str(uuid4().int)[:8]
        patient=self.hospital.register("Asha Verma","1985-04-02",phone)
        previous=self.enable_help()
        def speak(text):
            nonlocal previous
            uid=str(uuid4())
            reply=self.heard_help(previous,text,turn_id=uid)
            previous=uid
            self.assertFalse(reply["triage"])
            return reply["reply"]
        self.assertIn("hospital record",speak("Why is my phone number required?"))
        speak(phone[:5])
        speak(phone[5:])
        self.assertEqual(self.help_state()[0],"confirm_phone")
        speak("yes")
        self.assertEqual(self.help_state()[0],"dob")
        self.assertIn("right patient",speak("Could you explain why my date of birth is needed?"))
        self.assertEqual(self.help_state()[0],"dob")
        speak("2 April 1985")
        self.assertEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s",(self.call,)).fetchone()[0],patient)
        speak("Dr Rao")
        self.assertIsNotNone(self.offered())
        self.assertIn("confirmed",speak("yes confirm"))
        # Only the indirect DOB question needs a generation.
        self.assertEqual(len(self.sent),1)
        self.assertIn("date of birth",json.dumps(self.sent))
        for secret in (phone,"1985","Asha"):
            self.assertNotIn(secret,json.dumps(self.sent))

    def test_process_followup_context(self):
        import workflow_dialogue as help
        import public_dialogue
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1"):
            prior=[dict(support_move="purpose",decision={"workflow":"phone"})]
            q=help.project("Ek second ye verification kis liye hai?",prior,1,"phone")
            self.assertEqual(q.subject,"phone_followup")
            self.assertEqual(help.project("Why is this necessary?",prior,1,"dob").subject,"dob")
            for lang in ("hi-IN","en-IN"):
                for subject in ("phone","dob","code","phone_followup"):
                    for move in help.MOVES:
                        self.assertEqual(len(help.fragments(subject,move,lang)),2)
            pair=public_dialogue.project("डॉक्टर की फीस कितनी है और यूपीआई से भुगतान कर सकते हैं?",[],0)
            self.assertEqual(pair.keys,("consultation_fee.policy","payment_methods.policy"))
            obj={"answer":" ".join(pair.phrases(pair.keys[0],"hi-IN"))+"।",
                 "followup":" पर ".join(pair.phrases(pair.keys[1],"hi-IN"))+" से भुगतान कर सकते हैं।"}
            self.assertIn("500 रुपये",public_dialogue.render(pair,"hi-IN",obj))
            bare=" ".join(pair.phrases(pair.keys[1],"hi-IN"))
            for text in (bare,bare+" है।"):
                fixed=public_dialogue.render(pair,"hi-IN",dict(obj,followup=text))
                self.assertIn("से भुगतान कर सकते हैं",fixed)
            with self.assertRaises(ValueError):
                public_dialogue.render(pair,"hi-IN",dict(obj,followup=bare+" नहीं है।"))
            with self.assertRaises(ValueError):
                public_dialogue.render(pair,"hi-IN",dict(obj,answer=obj["answer"].replace("500","400")))

    def test_single_rejected_generation_does_not_disable_later_callers(self):
        self.respond=lambda req:httpx.Response(400,json={"error":{"code":"json_validate_failed","failed_generation":"untrusted"}})
        first=self.send("Where is the pharmacy?").json()
        self.assertNotIn("untrusted",first["reply"])
        self.assertEqual(self.budget.status()["breaker"],"closed")
        self.assertEqual(self.provider.state,"closed")
        self.assertEqual(self.provider.outcomes["generation_failed"],1)
        self.start()
        self.respond=fixture
        self.send("Where is visitor parking?").raise_for_status()
        self.assertEqual(self.budget.status()["validated"],1)

    def test_directory_question_during_booking(self):
        self.enable_help()
        state=self.help_state()
        self.intent.return_value="staff"
        for line in ("Actually, can you recommend which doctor should I go to for my?",
                     "My illness.", "Can you recommend which doctor should I go to for my illness?"):
            result=self.send(line).json()
            self.assertFalse(result["triage"],result["reply"])
            self.assertIn("check",result["reply"])
            self.assertEqual(self.help_state(),state)
        result=self.send("Which doctor should I see? I cannot breathe").json()
        self.assertTrue(result["triage"])
        self.assertEqual(len(self.sent),0)

    def test_acknowledge_safety_update_without_losing_request(self):
        self.send("I cannot breathe").raise_for_status()
        result=self.send("I am fine.").json()
        self.assertTrue(result["triage"])
        self.assertIn("feel fine",result["reply"])
        second=self.send("I'm fine").json()
        self.assertIn("already noted",second["reply"])
        other=self.send("Can you speak Tamil?").json()
        self.assertTrue(other["triage"])
        self.assertIn("English or Hindi",other["reply"])
        self.assertTrue(second["triage"])
        self.assertEqual(self.db.execute("SELECT resolved_at IS NULL AND context ? 'Caller update' FROM handoffs WHERE call_id=%s",(self.call,)).fetchone(),(True,))
        self.assertTrue(self.send("I'm fine but now I'm having chest pain").json()["triage"])

    def test_unsupported_language_preserves_verification(self):
        self.enable_help()
        prior=self.help_state()
        flagged=self.send("yes confirm",language_uncertain=True).json()
        self.assertIn("English or Hindi",flagged["reply"])
        self.assertEqual(self.help_state(),prior)
        for text in ("నాకు అపాయింట్మెంట్ కావాలి", "Can you speak Tamil?", "எனக்கு உதவி வேண்டும்"):
            reply=self.send(text).json()
            self.assertIn("English or Hindi",reply["reply"])
            self.assertEqual(prior,self.help_state())
        self.assertTrue(self.send("Can you speak Telugu? I can't breathe").json()["triage"])

    def test_administrative_scope_preserves_danger(self):
        import workflow_dialogue as w
        from types import SimpleNamespace
        with patch.dict(os.environ,VOCURA_GROQ_DIALOGUE="1",VOCURA_GROQ_WORKFLOW="1"):
            for raw in ("Why is this necessary? I feel dizzy","Why do you need my number my son collapsed",
                        "Can I type instead I cannot speak","मैं डर रहा हूँ"):
                self.assertFalse(w.administrative(SimpleNamespace(origin="workflow_help",brief=w.project(raw,[{}],1,"phone"))))
            for raw in ("Can we do this without giving out my personal information?", "क्या मैं अपना नंबर लिख सकती हूँ?"):
                self.assertTrue(w.project(raw,[{}],1,"phone"))

    def test_directory_followup_keeps_booking(self):
        start=self.enable_help()
        uid=str(uuid4())
        self.heard_help(start,"Which department should I go to?",turn_id=uid)
        result=self.heard_help(uid,"I'm getting a skin rash, which department handles that?")
        self.assertIn("find Dermatology",result["reply"])  # absent from hospital_fake
        self.assertFalse(result["triage"])
        self.assertEqual(self.help_state()[0],"phone")
        self.assertTrue(self.send("I have a skin rash and my throat is swelling").json()["triage"])

    def test_directory_followup_available(self):
        start=self.enable_help()
        uid=str(uuid4())
        self.heard_help(start,"Which doctor should I see?",turn_id=uid)
        result=self.heard_help(uid,"I have a headache")
        self.assertIn("General Medicine",result["reply"])
        self.assertFalse(result["triage"])
        self.assertEqual(self.help_state()[0],"phone")

    def test_process_screen_is_bounded_and_read_only(self):
        import workflow_dialogue as w
        from types import SimpleNamespace
        uid=self.enable_help()
        before=self.help_state()
        self.intent.reset_mock()
        result=self.heard_help(uid,"Could I type my mobile number here?")
        self.assertIn("type",result["reply"])
        self.assertEqual(before,self.help_state())
        self.intent.assert_not_called()
        for question in ("Why do you need my contact number?", "क्या मैं अपना नंबर लिख सकता हूं?",
                         "ye verification kis liye hai?", "Can we continue without my personal details?"):
            brief=w.project(question,[{}],1,"phone")
            choice=SimpleNamespace(origin="workflow_help",brief=brief)
            self.assertTrue(w.closed_process(question,choice),question)
            if "verification" in question:
                self.assertIsNotNone(w.direct_purpose(question,[{}],1,"phone"))
            for other in ("Why do you need my date of birth?", "Why do you need my number? Help",
                          "I need to pause", "Can I proceed without my number?"):
                self.assertIsNone(w.direct_purpose(other,[{}],1,"phone"))
            for suffix in (" I feel sick"," लेकिन सांस नहीं आ रही"," pain"," 1234"," and book now"," staff"):
                self.assertFalse(w.closed_process(question+suffix,choice))
        self.assertTrue(self.send("Why do you need my number? My father is unconscious").json()["triage"])

    def test_conversational_typing_detours(self):
        uid=self.enable_help()
        prior=self.help_state()
        for text in ("Is it okay if I write the number instead of reading it out?",
                     "I mean can I enter my phone number in this chat?",
                     "पहले ये बताइए कि क्या मैं अपना फ़ोन नंबर यही लिख सकती हूँ",
                     "मैं ऑफ़िस में हूं मोबाइल नंबर चैट में टाइप कर सकती हू क्या",
                     "kya main apna number chat mein type kar sakti hoon"):
            nxt=str(uuid4())
            reply=self.heard_help(uid,text,turn_id=nxt)
            self.assertRegex(reply["reply"],"type|टाइप")
            if text.startswith("I mean"):
                self.assertIn("Send",reply["reply"])
            self.assertEqual(prior,self.help_state())
            self.assertFalse(reply["triage"])
            uid=nxt
        import workflow_dialogue as w
        for line in ("I can't type my number", "can I type my number my father is in pain",
                     "can I type my number and book it", "मैं अपना नंबर नहीं लिख सकती हूं"):
            self.assertFalse(w._TYPE.fullmatch(line))

    def test_misheard_polite_lead_is_not_a_closed_screen(self):
        import workflow_dialogue as w
        from types import SimpleNamespace
        text="पहले ये बताईने कि क्या मैं अपना फ़ोन नंबर यही लिख सकती हूँ"
        uid=self.enable_help()
        choice=SimpleNamespace(origin="workflow_help",brief=w.project(text,[{}],1,"phone"))
        self.assertIsNotNone(choice.brief)
        self.assertFalse(w.closed_process(text,choice))
        self.assertRegex(self.heard_help(uid,text)["reply"],"type|टाइप")

    def test_correction_at_reception_never_creates_transfer(self):
        self.enable_help()
        before=self.help_state()
        result=self.send("No, that was a mistake. I'm fine. Please go back to reception.").json()
        self.assertIn("already with reception",result["reply"])
        self.assertEqual(before,self.help_state())
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())
        self.assertTrue(self.send("go back to reception I cannot breathe").json()["triage"])

    def test_pause_for_a_fee_does_not_guess_service(self):
        uid=self.enable_help()
        prior=self.help_state()
        nxt=str(uuid4())
        result=self.heard_help(uid,"नहीं अभी नहीं पहले बताओ वो पीढ़ी की फ़ीस कितनी है",turn_id=nxt)
        self.assertRegex(result["reply"],"Which service|किस सेवा")
        self.assertNotIn("500",result["reply"])
        result=self.heard_help(nxt,"अभी नहीं पहले बताओ ओपीडी की फ़ीस कितनी है")
        self.assertIn("500",result["reply"])
        self.assertNotIn("मोबाइल",result["reply"])
        self.assertEqual(prior,self.help_state())
        self.assertTrue(self.send("अभी नहीं पहले बताओ ओपीडी की फीस कितनी है I can't breathe").json()["triage"])
