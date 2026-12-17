from test_visits import VisitCase
import asyncio
import json
from types import SimpleNamespace

from main import events


class FollowUpTests(VisitCase):
    def finish_visit(self):
        self.check_in()
        self.update("In progress").raise_for_status()
        self.update("Completed").raise_for_status()

    def close(self):
        return self.client.post(f"/api/staff/visits/{self.ref}/callback/close", auth=self.auth,json={"outcome":"Reached patient"})

    def test_later_call_requests_callback_and_staff_closes_it(self):
        self.finish_visit()
        self.intent.reset_mock()
        self.assertIn("request a callback", self.verify("Follow up on my visit"))
        self.intent.assert_not_called()
        self.assertEqual(self.close().status_code, 409)
        self.assertIn("with reception", self.turn("request a call back"))
        self.intent.assert_not_called()
        self.assertEqual(self.client.post(f"/api/staff/visits/{self.ref}/callback/close").status_code, 401)
        rows=self.client.get("/api/staff/followups",auth=self.auth).json()
        item=next(r for r in rows if r["reference"]==self.ref)
        owner = item["owner"]  # one desk role: the desk account with the fewest open callbacks
        self.assertEqual((item["outcome"], self.db.execute("SELECT active FROM staff_accounts WHERE username=%s",
                                                           (owner,)).fetchone()), (None, (True,)))
        self.assertEqual(self.client.post(f"/api/staff/visits/{self.ref}/callback/close",auth=self.auth).status_code,422)
        self.close().raise_for_status()
        self.close().raise_for_status()
        self.assertIn("Reached patient", self.turn("follow up status"))
        self.assertEqual(self.db.execute("SELECT owner,outcome,closed_by FROM followups WHERE ref=%s",
            (self.ref,)).fetchone(),(owner,"Reached patient",self.auth[0]))

    def test_visitdesk_status_does_not_request_callback(self):
        self.finish_visit()
        self.verify("reminder status")
        self.assertIn("request a callback", self.turn("follow up status"))
        self.assertEqual(self.close().status_code,409)
        self.assertIn("with reception", self.turn("request a callback"))
        self.close().raise_for_status()
        self.assertIn("Reached patient", self.turn("follow up status"))

    def test_patient_can_decline_or_withdraw(self):
        self.finish_visit()
        self.assertIn("declined", self.turn("no follow up"))
        self.turn("call me back")
        self.assertIn("declined", self.turn("cancel callback"))
        self.assertEqual(self.close().status_code, 409)

    def test_followup_requires_completed_visit(self):
        self.assertIn("when staff mark", self.verify("Follow up"))
        self.assertIn("when staff mark", self.turn("call me back"))
        self.assertEqual(self.close().status_code, 409)

    def test_distress_preempts_post_visit_callback(self):
        self.finish_visit()
        self.turn("I am terrified, call me back")
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.db.execute("SELECT follow_up FROM visits WHERE ref=%s",(self.ref,)).fetchone(), ("Offered",))

    def test_staff_event_feed_shows_callback(self):
        self.finish_visit()
        self.turn("request callback")
        async def snapshot():
            stream = (await events(SimpleNamespace(headers={}), "", {"username": self.auth[0]})).body_iterator
            try:
                return json.loads((await anext(stream)).split("data: ", 1)[1])
            finally:
                await stream.aclose()
        row = next(r for r in asyncio.run(snapshot()) if r["reference"] == self.ref)
        self.assertEqual((row["visitStatus"], row["followUp"]), ("Completed","Requested"))
