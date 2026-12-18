import os

from hospital_desk import ASK_PHONE
from test_hospital_link import ConnectedCase


class CallHistoryTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])

    def transcript(self, call):
        reply = self.client.get(f"/api/staff/calls/{call}/transcript", auth=self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_a_booked_call_has_a_transcript_in_order_with_its_steps(self):
        call = self.new_call()
        self.assertIn("Which doctor", self.turn("eye clinic tomorrow morning"))
        self.turn("Dr Mehta")
        self.turn("yes confirm")
        body = self.transcript(call)
        who = [line["who"] for line in body["lines"]]
        self.assertEqual(who[:2], ["caller", "vocura"])
        self.assertEqual(body["lines"][0]["text"], "eye clinic tomorrow morning")
        booked = next(i for i, line in enumerate(body["lines"]) if line["who"] == "step" and line["text"].startswith("Booked"))
        confirm = max(i for i, line in enumerate(body["lines"]) if line["who"] == "caller")
        self.assertLess(confirm, booked)
        self.assertEqual(body["lines"][-1]["who"], "vocura")
        self.assertTrue(body["recorded"])
        listed = next(c for c in self.client.get("/api/staff/calls", auth=self.desk).json()["calls"] if c["call"] == call)
        self.assertEqual((listed["outcome"], listed["asked"], listed["turns"], listed["handledBy"]),
                         ("Booked", "eye clinic tomorrow morning", 3, "Vocura"))
        self.assertEqual(listed["patient"]["name"], "Asha Verma")

    def test_private_answers_never_reach_the_transcript(self):
        call = self.new_call(patient=False)
        asked = self.turn("I want to book an appointment")
        self.assertIn(ASK_PHONE.split("?")[0], asked)
        self.turn("9 8 4 5 0 1 2 3 4 5")
        said = [line["text"] for line in self.transcript(call)["lines"] if line["who"] == "caller"]
        self.assertEqual(said[1], "••••••2345")
        self.assertNotIn("98450", repr(self.transcript(call)))

    def test_urgent_calls_show_who_answered_and_the_card_shows_what_was_said(self):
        call = self.new_call()
        self.turn("I have chest pain and cannot breathe")
        card = next(i for i in self.client.get("/api/staff/handoffs", auth=self.desk).json() if i["call"] == call)
        self.assertEqual(card["lastSaid"], ["I have chest pain and cannot breathe"])
        listed = self.client.get("/api/staff/calls", auth=self.desk).json()
        item = next(c for c in listed["calls"] if c["call"] == call)
        self.assertEqual((item["outcome"], item["flags"]), ("Urgent", ["urgent"]))
        self.assertGreaterEqual(listed["today"]["urgent"], 1)
        steps = [line["text"] for line in self.transcript(call)["lines"] if line["who"] == "step"]
        self.assertEqual(steps[:2], ["Asked for staff: Urgent", "Urgent request added to the staff queue"])

    def test_unknown_calls_and_strangers_are_refused(self):
        self.assertEqual(self.client.get("/api/staff/calls/00000000-0000-0000-0000-000000000000/transcript",
                                         auth=self.desk).status_code, 404)
        self.assertEqual(self.client.get("/api/staff/calls").status_code, 401)
