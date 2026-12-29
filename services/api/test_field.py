"""Read plans, trust boundaries, per-turn evidence and real orchestrator regressions."""
import contextvars
import json
import os
import threading
import time
from unittest import TestCase
from unittest.mock import patch

import hospital_fake
import model_gate
import read_plan
import reception_memory
import runtime_trace
import test_hospital_desk
from test_hospital_link import ConnectedCase


class Boundary(TestCase):
    def test_qualified_symptoms_and_extra_clauses_never_match(self):
        for text in ("I have knee pain", "Which doctor handles severe knee pain?",
                     "Which doctor handles knee pain after a fall?",
                     "Which doctor for my knee pain and I can't breathe",
                     "Which doctor for knee pain and what medicine should I take?",
                     "Which department for knee pain, and my child is not responding",
                     "Which doctor handles knee pain and confirm my appointment",
                     "Which doctor for knee pain and shoulder pain",
                     "Which department for knee pain and give me her report",
                     "Which doctor for knee pain, and parking is it free after surgery?",
                     "घुटने में अचानक दर्द है किस डॉक्टर को दिखाऊं",
                     "Tell me about parking and what is the consultation cost for surgery?"):
            with self.subTest(text=text):
                self.assertIsNone(read_plan.parse(text))

    def test_trace_denies_extra_fields_and_unknown_providers(self):
        for attempt in (dict(stt_ms=-1), dict(stt_ms=1, transcript="private"),
                        dict(origin="a name"),dict(send_ms="123")):
            with self.assertRaises(ValueError):
                runtime_trace.Media(**attempt)

    def test_pending_queue_limit(self):
        with patch.dict(os.environ,MODEL_QUEUE_LIMIT="2"):
            gate = model_gate.Places(1)
            gate.waiting = [(0,0),(0,1)]
            self.assertFalse(gate.acquire(timeout=0))
            self.assertEqual(gate.queued(),2)

    def test_a_caller_half_way_through_goes_before_a_newer_one(self):
        """Each sentence may ask two or three things. They keep the sentence's place, they do not start again at the back."""
        gate, order, ready = model_gate.Places(1), [], threading.Barrier(3)
        gate.acquire()

        def ask(name, spoke, delay):
            model_gate.spoke_at.set(spoke)
            ready.wait(5)
            time.sleep(delay)
            gate.acquire(timeout=5)
            order.append(name)
            gate.release()
        threads = [threading.Thread(target=contextvars.copy_context().run, args=(ask, *who))
                   for who in (("newer caller", 20.0, 0), ("older caller, second question", 10.0, .1))]
        for thread in threads:
            thread.start()
        ready.wait(5)
        deadline = time.monotonic() + 5
        while gate.queued() < 2 and time.monotonic() < deadline:
            time.sleep(.01)
        gate.release()
        for thread in threads:
            thread.join(5)
        self.assertEqual(order, ["older caller, second question", "newer caller"])

    def test_everything_a_turn_asks_has_one_place(self):
        with model_gate.turn_budget(5):
            began = model_gate.spoke_at.get()
            with model_gate.turn_budget(1):
                self.assertEqual(model_gate.spoke_at.get(), began)
            self.assertEqual(model_gate.spoke_at.get(), began)
        self.assertIsNone(model_gate.spoke_at.get())

    def test_distinct_relatives(self):
        self.assertEqual(reception_memory.preferences("my older sister prefers mornings and younger sister evenings"),
            [("elder sister","my older sister prefers mornings"),("younger sister","younger sister evenings")])


class Navigation(ConnectedCase):
    spoken = test_hospital_desk.VoiceJourneyTests.spoken

    def setUp(self):
        self.enterContext(patch.dict(hospital_fake.DEPARTMENTS[1],code="bone",name="Orthopaedics"))
        super().setUp()
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="contextual"))
        self.intent.return_value="other"
        self.new_call(patient=False)

    def test_complete_detour(self):
        self.spoken("Book an appointment with Dr Rao")
        self.assertIn("registration",self.spoken("I have never been to this hospital before.")["reply"])
        self.spoken("I want to book an appointment with Dr Rao")
        self.spoken("98765")
        stop=self.spoken("We can leave that. Tell me which doctor should I go to?")
        self.assertIn("stopped",stop["reply"])
        self.assertEqual(self.db.execute("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(),("done",None))
        line=self.spoken("A department who would help me with my knee pain.")
        self.assertIn("Orthopaedics",line["reply"])
        self.assertFalse(line["triage"])
        self.assertIn("Nothing is reserved",self.spoken("yes")["reply"])
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_multi_read_is_grounded_in_correct_order(self):
        line=self.spoken("Which doctor handles knee pain, how much is the consultation, and what should I bring?")
        reply=line["reply"]
        self.assertLess(reply.index("Orthopaedics"),reply.index("500"))
        self.assertLess(reply.index("500"),reply.index("photo"))
        meta=self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s",(self.call,)).fetchone()[0]
        self.assertEqual(len(meta["sources"]),2)
        self.assertEqual(meta["memory"]["version"],2)
        self.assertEqual(len(meta["runtime"]["trace"]),24)
        self.assertNotIn("knee",json.dumps(meta["runtime"]))
        self.assertEqual([g[1] for g in meta["plan"]["goals"]],["directory","cost","documents"])

    def test_compound_unknown_and_different_relations(self):
        reply=self.spoken("Tell me about parking, and does it cost anything?")["reply"]
        self.assertIn("lobby",reply)
        self.assertIn("can't verify",reply)
        self.assertNotIn("500",reply)
        shop=self.spoken("Where is the pharmacy and what time does it close?")["reply"]
        self.assertIn("ground floor",shop)
        self.assertEqual(shop.count("10 p.m."),1)

    def test_navigation_cannot_cancel_warning(self):
        self.assertTrue(self.spoken("Which doctor handles knee pain? My mother is not responding.")["triage"])

    def test_directory_does_not_consume_partial_verification(self):
        self.spoken("Book an appointment with Dr Rao")
        self.spoken("9876")
        self.assertIn("Orthopaedics",self.spoken("Ghutne ke dard ke liye kis doctor ko dikhau?")["reply"])
        self.assertEqual(self.db.execute("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(),("phone","9876"))

    def test_nukta_spelling_cost_and_language_switch(self):
        self.new_call("hi-IN",patient=False)
        for text,word in (("डॉक्टर की फ़ीस कितनी है","500"),("फ़ार्मेसी कहाँ है","भूतल"),("फ़ॉार्मेसी कहाँ है","भूतल"),
                          ("पार्कििन फ़्री है","पुष्टि"),("ठीस और पार्किन बताओ","अगर")):
            self.assertIn(word,self.spoken(text)["reply"])
        self.assertEqual(self.spoken("इंग्लिश प्लीस")["language"],"en-IN")

    def test_never_infer_uncertain_fee_in_private_or_qualified_text(self):
        self.assertIsNone(read_plan.parse("ठीस और पार्किन बताओ"))
        self.assertIsNone(read_plan.parse("ठीस और पार्किन बताओ सांस नहीं आ रही",spoken=True))
        self.assertIsNone(read_plan.parse("ठीस और पार्किन बताओ 9876",spoken=True))

    def test_pause_and_facility_does_not_move_visit(self):
        self.spoken("Can I move my appointment?")
        reply=self.spoken("Hold off for now, is there a laboratory?")
        self.assertIn("lab facilities",reply["reply"])
        self.assertNotIn("number",reply["reply"])
        self.assertIsNone(read_plan.parse("Pause that, is there a lab, my dad collapsed"))
        self.assertIsNone(read_plan.parse("Pause that, where is my lab report"))
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_sibling_preferences_acknowledged_and_recalled(self):
        for relation,when in (("elder","mornings"),("younger","evenings")):
            reply=self.spoken(f"My {relation} daughter needs {when}.")["reply"]
            self.assertIn(when,reply)
            self.assertIn(relation,reply)
        self.assertIn("mornings",self.spoken("What did I say for my elder daughter?")["reply"])

    def test_mixed_property_requires_support(self):
        import dialogue_tools as tools
        keys=["canteen","parking"]
        text="Can we get coffee, and do we pay for parking?"
        self.assertTrue(tools.relation_gap(text,"parking",keys,"Parking is outside the lobby."))
        self.assertFalse(tools.relation_gap(text,"canteen",keys,"Canteen in block B."))
        self.assertFalse(tools.relation_gap("fees and parking","parking",keys,"Parking outside."))

    def test_audio_collision_is_conditional_not_a_claim(self):
        self.new_call("hi-IN",patient=False)
        answer=self.spoken("फेस और पार्किन बताओ")["reply"]
        for term in ("अगर","500","पार्किंग"):
            self.assertIn(term,answer)
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
