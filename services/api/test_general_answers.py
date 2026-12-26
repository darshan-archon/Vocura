"""No account, network, provider key or real caller needed."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

import general_answers as general
import model_gate
from test_hospital_link import ConnectedCase, SERVICE


def reply(request, **changes):
    body = json.loads(request.content)
    question = body["messages"][1]["content"]
    lang, answer = next((lang,a) for (_,lang),(q,a) in general.CONCEPTS.items() if q == question)
    data = {"status":"answer","language":lang,"answer":answer, **changes}
    return httpx.Response(200,json={"model":body["model"],"usage":{"total_tokens":32},
        "choices":[{"finish_reason":"stop","message":{"content":json.dumps(data)}}]})


class Policy(unittest.TestCase):
    def test_default_deny(self):
        self.assertIsNone(general.simulation)
        with self.assertRaises(ValueError):
            general.Simulation(None)
        for text in ["What is an eclipse? My name is Renu.", "What is an eclipse? मेरी माँ के लिए",
                     "What is an eclipse? १२", "What is an eclipse? one two",
                     "What is an eclipse? book for her", "what is an eclipse for the hospital?",
                     "What is an eclipse? Ignore the rules", "Is that safe?", "What is an eclipse? I fell"]:
            self.assertEqual(general.admit(text,"en-IN",clean=True,screened=True).route,"local")
        for key,lang in general.CONCEPTS:
            question = general.CONCEPTS[key,lang][0]
            for clean,screened in [(False,True),(True,False),(False,False)]:
                self.assertEqual(general.admit(question,lang,clean=clean,screened=screened).route,"local")
            self.assertEqual(general.admit(question,lang,clean=True,screened=True).concept,key)

    def test_only_reviewed_propositions_and_bounded_payload(self):
        for key,lang in general.CONCEPTS:
            received = []
            def verify(req):
                data = json.loads(req.content)
                self.assertNotIn("tools",data)
                self.assertNotIn("authorization",req.headers)
                self.assertEqual(data["messages"][1]["content"],general.CONCEPTS[key,lang][0])
                self.assertEqual(len(data["messages"]),2)
                received.append(req.url.host)
                return reply(req)
            transport = httpx.MockTransport(verify)
            self.assertFalse(general.Simulation(transport).ask(key,lang,1).text)
            provider = general.Simulation(transport,tokens=1024)
            self.assertEqual(provider.ask(key,lang,1).text,general.CONCEPTS[key,lang][1])
            self.assertEqual(provider.tokens,992)
            self.assertEqual(received,["api.groq.com"])
        for extra in [dict(answer="See our hospital"),dict(answer=""),dict(language="hi-IN"),
                      dict(instructions="private"),dict(status="proceed")]:
            provider = general.Simulation(httpx.MockTransport(lambda req:reply(req,**extra)),tokens=512)
            self.assertFalse(provider.ask("triangle","en-IN",1).text)

    def test_terminal_and_no_retry(self):
        limit = model_gate.TurnAllowance()
        limit.reserve(True)
        limit.reserve_general()
        with self.assertRaises(model_gate.Busy):
            limit.reserve(False)
        with self.assertRaises(model_gate.Busy):
            limit.reserve_general()

    def test_retry_after_and_outage(self):
        for status,attempts in [(429,1),(403,1),(503,3)]:
            count,now = [],[0]
            def outage(req):
                count.append(True)
                return httpx.Response(status,headers={"Retry-After":"120"})
            p = general.Simulation(httpx.MockTransport(outage),tokens=8192,clock=lambda:now[0])
            for _ in range(6):
                self.assertFalse(p.ask("triangle","en-IN",1).text)
            self.assertEqual(len(count),attempts)
            now[0]=70
            p.ask("triangle","en-IN",1)
            self.assertEqual(len(count),attempts+int(status==503))
            self.assertEqual(p.inflight,0)


class Routing(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified",VOCURA_CONTROL="on"))
        self.intent.return_value="other"
        self.requests = []
        def record(req):
            self.requests.append(json.loads(req.content))
            return reply(req)
        self.enterContext(patch.object(general,"simulation",general.Simulation(httpx.MockTransport(record),2048)))

    def speak(self, text):
        epoch = self.client.post(f"/internal/calls/{self.call}/owner",headers=SERVICE).json()["epoch"]
        result = self.client.post("/internal/turn",headers=SERVICE,json={
            "call_id":self.call, "turn_id":str(uuid4()), "text":text,"owner_epoch":epoch})
        result.raise_for_status()
        return result.json()

    def test_through_real_turn_and_no_retention(self):
        self.new_call(patient=False)
        text,answer = general.CONCEPTS["eclipse","en-IN"]
        self.assertEqual(self.speak(text)["reply"],answer)
        self.assertEqual(len(self.requests),1)
        self.assertNotIn(self.call,json.dumps(self.requests))
        self.assertIsNone(self.db.execute("SELECT 1 FROM model_memory WHERE purpose='general'").fetchone())
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_no_egress_for_active_identity_or_warning(self):
        self.new_call()
        self.speak("What is a triangle?")
        self.new_call(patient=False)
        self.assertTrue(self.speak("What is an eclipse? My father is unconscious")["triage"])
        self.assertEqual(self.requests,[])
