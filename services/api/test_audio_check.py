import os
from test_escalation import ControlledMediaCase


class CueTests(ControlledMediaCase):
    def setUp(self):
        super().setUp()
        self.call = self.client.post("/api/calls",json={}).json()["call"]
        self.path = f"/internal/calls/{self.call}/audio-check"
        self.headers = {"X-Service-Token":os.environ["SERVICE_TOKEN"]}

    def post(self, check=None, cue="repeated_sound"):
        res = self.client.post(self.path, headers=self.headers, json={"cue":cue, "check_id":check})
        res.raise_for_status()
        return res.json()

    def age(self):
        self.db.execute("UPDATE call_events SET at=now()-interval '20 seconds' WHERE call_id=%s AND kind='audio.check_in'",(self.call,))

    def test_worker_only_and_no_recordings(self):
        self.assertEqual(self.client.post(self.path, headers={"X-Service-Token":"invalid"},json={"cue":"fading_speech"}).status_code,403)
        for extra in ({"audio":"bytes"}, {"cue":"urgent"}, {"score":1}):
            self.assertEqual(self.client.post(self.path, headers=self.headers,json={"cue":"repeated_sound",**extra}).status_code,422)

    def test_no_urgent_inference_no_offer_and_no_duplicate(self):
        self.offer()
        self.db.execute("UPDATE turns SET at=now()-interval '1 minute' WHERE call_id=%s",(self.call,))
        key = self.post()["check_id"]
        self.assertEqual(self.post()["action"],"ignore")
        self.assertEqual(self.post(key)["action"],"ignore")
        self.age()
        self.assertEqual(self.post(key+1)["action"],"ignore")
        self.assertEqual(self.post(key,"fading_speech")["action"],"ignore")
        self.assertEqual(self.post(key)["action"],"review")
        self.assertEqual(self.post(key)["action"],"ignore")
        self.assertEqual(self.db.execute("""SELECT c.paused,c.offered,h.triage_at FROM calls c JOIN handoffs h
            ON c.id=h.call_id WHERE c.id=%s""",(self.call,)).fetchone(),(True,None,None))
        self.turn("I have chest pain")
        self.assertEqual(self.packet()["urgency"],"Urgent")

    def test_late_check_after_answer_closed_call_or_handoff(self):
        key = self.post()["check_id"]
        self.age()
        self.turn("Thank you")
        self.assertEqual(self.post(key)["action"],"ignore")
        self.turn("I have chest pain")
        self.assertEqual(self.post(key)["action"],"ignore")
        self.assertEqual(self.packet()["urgency"],"Urgent")
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s",(self.call,))
        self.assertEqual(self.client.post(self.path, headers=self.headers,json={"cue":"fading_speech"}).status_code,404)

    def test_typed_response_cancels_check_and_old_id_cannot_release_new_check(self):
        from uuid import uuid4
        active = self.client.post("/api/calls",json={}).json()
        self.call = active["call"]
        self.path = f"/internal/calls/{self.call}/audio-check"
        key = self.post(cue="fading_speech")["check_id"]
        self.age()
        result = self.client.post(f"/api/calls/{self.call}/text",json={
            "turn_id":str(uuid4()),"secret":active["close_secret"],"text":"Thanks"})
        result.raise_for_status()
        self.assertEqual(self.post(key,"fading_speech")["action"],"ignore")
        self.db.execute("UPDATE call_events SET at=now()-interval '60 seconds' WHERE call_id=%s",(self.call,))
        self.assertEqual(self.post(key,"fading_speech")["action"],"ignore")
        new = self.post(cue="fading_speech")["check_id"]
        self.assertNotEqual(new,key)
        self.assertEqual(self.post(key,"fading_speech")["action"],"ignore")
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())

    def test_hearing_response_never_confirms_a_booking(self):
        from uuid import uuid4
        self.offer()
        self.post()
        key = uuid4()
        first = self.turn("yes", key)
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertEqual(first, self.turn("yes", key))
        self.assertIn("confirm", first.lower())
        self.turn("yes confirm")
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",
                                        (self.call,)).fetchone()[0], 1)

    def test_unrelated_talk_during_check_cannot_continue_workflow(self):
        self.offer()
        self.post()
        self.turn("yes confirm no wait")
        self.assertEqual(self.db.execute("""SELECT c.paused, c.offered, h.triage_at FROM calls c
            JOIN handoffs h ON h.call_id=c.id WHERE c.id=%s""", (self.call,)).fetchone(), (True, None, None))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_hindi_typed_acknowledgement_is_not_booking_consent(self):
        from uuid import uuid4
        active = self.client.post("/api/calls", json={"language":"hi-IN"}).json()
        self.call = active["call"]
        self.path = f"/internal/calls/{self.call}/audio-check"
        self.db.execute("UPDATE calls SET language='en-IN' WHERE id=%s", (self.call,))
        self.offer()
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
        key = self.post()["check_id"]
        answer = self.client.post(f"/api/calls/{self.call}/text", json={
            "turn_id":str(uuid4()), "secret":active["close_secret"], "text":"हाँ"})
        answer.raise_for_status()
        self.assertRegex(answer.json()["reply"], "पुष्टि|बुक कर दूँ")
        self.assertEqual(self.post(key)["action"], "ignore")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_check_with_additional_warning_is_urgent(self):
        self.offer()
        self.post()
        self.turn("Yes I can hear you but papa बेहोश हो गए हैं")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_simultaneous_timeout_requests_are_idempotent(self):
        from concurrent.futures import ThreadPoolExecutor
        key = self.post()["check_id"]
        self.age()
        with ThreadPoolExecutor(2) as pool:
            actions = [x["action"] for x in pool.map(self.post,[key,key])]
        self.assertEqual(sorted(actions),["ignore","review"])
        self.assertEqual(self.db.execute("""SELECT count(*) FROM call_events WHERE call_id=%s
            AND kind='audio.unanswered'""",(self.call,)).fetchone()[0],1)
