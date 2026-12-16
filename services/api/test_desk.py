"""The staff desk's hospital views, follow-up approvals and phone alerts, against the in-memory hospital system."""
import os
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import audit
import callers
import hospital_link
import outreach
import pager
from accounts import create
from test_hospital_link import ConnectedCase


class DeskCase(ConnectedCase):
    def setUp(self):
        super().setUp()
        for earlier in self.hospital.appointments.values():  # each test starts with an empty book
            earlier["status"] = "cancelled"
        self.hospital.messages.clear()
        self.db.execute("TRUNCATE outreach")
        self.db.execute("UPDATE outreach_rules SET automatic=false")
        self.lead = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.nurse = ("nurse-" + uuid4().hex, "fixture-password")
        create(self.db, self.nurse[0], "triage_nurse", self.nurse[1])

    def visit(self, days, status="booked", language="en", name="Asha Verma"):
        """A visit `days` from today (0 = today) in the hospital's book, in the given state."""
        today = outreach.today()
        slot = next(s for s in self.hospital.slots.values()
                    if s["status"] == "open" and s["starts"].date() == today + timedelta(days=max(days, 1)))
        if days == 0:
            slot["starts"] = datetime.combine(today, slot["starts"].time())
        patient = self.hospital.register(name, "1985-04-02", "98" + uuid4().int.__str__()[:8], language)
        appointment = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        self.hospital.appointments[appointment]["status"] = status
        return appointment, patient

    def check(self, auth=None):
        reply = self.client.post("/api/staff/outreach/check", auth=auth or self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def drafts(self, view="waiting", auth=None):
        reply = self.client.get("/api/staff/outreach", params={"view": view}, auth=auth or self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def sent(self, kind="reminder"):
        return [m for m in self.hospital.messages if m["kind"] == kind]


class FollowUpTests(DeskCase):
    def test_reminders_are_drafted_once_in_the_patients_language_from_approved_text(self):
        english, _ = self.visit(1)
        hindi, _ = self.visit(1, language="hi", name="Ravi Kumar")
        self.visit(2)  # not tomorrow: no reminder yet
        self.assertEqual(self.check()["drafted"], 2)
        self.assertEqual(self.check()["drafted"], 0)
        drafts = {d["reference"]: d for d in self.drafts()}
        self.assertEqual(set(drafts), {f"APT-{english}", f"APT-{hindi}"})
        en = drafts[f"APT-{english}"]
        self.assertEqual((en["kind"], en["name"]), ("reminder", "Asha Verma"))
        self.assertIn("tomorrow at", en["body"])
        self.assertIn(f"Ref APT-{english}", en["body"])
        self.assertTrue(any(prep in en["body"] for prep in ("Bring a list of the medicines", "Bring your current glasses")))
        hi = drafts[f"APT-{hindi}"]["body"]
        self.assertIn("कल", hi)
        self.assertTrue(any(prep in hi for prep in ("दवाइयाँ", "चश्मा")))
        self.assertNotIn("1985", en["body"] + hi)

    def test_only_a_supervisor_sends_and_each_message_goes_out_once(self):
        self.visit(1)
        self.check()
        draft = self.drafts(auth=self.nurse)[0]
        path = f"/api/staff/outreach/{draft['id']}/send"
        self.assertEqual(self.client.post(path, json={}, auth=self.desk).status_code, 403)
        self.assertEqual(self.client.post(path, json={}, auth=self.nurse).status_code, 403)
        edited = draft["body"] + " See you soon."
        reply = self.client.post(path, json={"body": edited}, auth=self.lead)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual([m["body"] for m in self.sent()], [edited])
        self.assertEqual(self.client.post(path, json={}, auth=self.lead).status_code, 409)
        self.assertEqual(self.client.post(f"/api/staff/outreach/{draft['id']}/skip", auth=self.lead).status_code, 409)
        done = self.drafts("done")[0]
        self.assertEqual((done["status"], done["decidedBy"]), ("sent", self.lead[0]))
        self.assertEqual(len(self.sent()), 1)

    def test_a_visit_that_changed_is_expired_instead_of_sent(self):
        moved, _ = self.visit(1)
        cancelled, _ = self.visit(1)
        self.check()
        by_ref = {d["reference"]: d["id"] for d in self.drafts()}
        self.hospital.appointments[moved]["status"] = "cancelled"
        reply = self.client.post(f"/api/staff/outreach/{by_ref[f'APT-{moved}']}/send", json={}, auth=self.lead)
        self.assertEqual(reply.status_code, 409)
        self.assertIn("changed", reply.json()["detail"])
        self.hospital.appointments[cancelled]["status"] = "cancelled"
        self.check()
        self.assertEqual(self.drafts(), [])
        self.assertEqual({d["status"] for d in self.drafts("done")}, {"expired"})
        self.assertEqual(self.sent(), [])

    def test_completed_and_missed_visits_today_get_their_own_messages(self):
        self.visit(0, "completed")
        self.visit(0, "no-show", name="Imran Khan")
        self.check()
        kinds = {d["kind"]: d for d in self.drafts()}
        self.assertEqual(set(kinds), {"after-visit", "missed-visit"})
        self.assertIn("112", kinds["after-visit"]["body"])
        self.assertIn("missed you", kinds["missed-visit"]["body"])
        self.assertEqual(kinds["missed-visit"]["name"], "Imran Khan")

    def test_a_kind_switched_to_automatic_sends_without_waiting_and_says_so(self):
        rule = {"kind": "reminder", "automatic": True}
        self.assertEqual(self.client.put("/api/staff/outreach/rules", json=rule, auth=self.desk).status_code, 403)
        rules = self.client.put("/api/staff/outreach/rules", json=rule, auth=self.lead).json()
        self.assertEqual(next(r for r in rules if r["kind"] == "reminder")["changedBy"], self.lead[0])
        self.visit(1)
        self.visit(0, "completed")
        self.assertEqual(self.check()["sent"], 1)
        self.assertEqual([d["kind"] for d in self.drafts()], ["after-visit"])  # still asks first
        self.assertEqual(self.drafts("done")[0]["decidedBy"], "automatic")
        self.assertEqual(len(self.sent()), 1)

    def test_send_all_clears_one_kind(self):
        for _ in range(3):
            self.visit(1)
        self.check()
        reply = self.client.post("/api/staff/outreach/send-all", json={"kind": "reminder"}, auth=self.lead)
        self.assertEqual(reply.json(), {"sent": 3, "expired": 0})
        self.assertEqual(self.drafts(), [])
        self.assertEqual(len(self.sent()), 3)


class HospitalViewTests(DeskCase):
    def test_every_role_reads_the_days_book_with_patients_named(self):
        appointment, patient = self.visit(1, name="Meera Joshi")
        tomorrow = (outreach.today() + timedelta(days=1)).isoformat()
        book = self.client.get("/api/staff/desk/day", params={"day": tomorrow}, auth=self.nurse)
        self.assertEqual(book.status_code, 200, book.text)
        names = [s["appointment"]["patient"]["name"] for d in book.json()["doctors"] for s in d["slots"] if s["appointment"]]
        self.assertIn("Meera Joshi", names)
        found = self.client.get("/api/staff/desk/patients", params={"q": "meera"}, auth=self.desk).json()
        self.assertEqual([p["id"] for p in found], [patient])
        record = self.client.get(f"/api/staff/desk/patients/{patient}", auth=self.desk).json()
        self.assertEqual((record["name"], record["calls"]), ("Meera Joshi", []))

    def test_the_link_view_lists_what_vocura_asked_in_plain_words_but_not_desk_reads(self):
        self.client.get("/api/staff/desk/day", auth=self.desk)
        link = self.client.get("/api/staff/desk/link", auth=self.nurse).json()
        self.assertTrue(link["connected"] and link["enabled"])
        actions = {r["action"] for r in link["requests"]}
        self.assertIn("Read open slots", actions)
        self.assertNotIn("/schedule", {r["path"] for r in link["requests"]})
        self.assertGreaterEqual(link["feed"]["polls"], 0)

    def test_callers_are_named_from_the_hospital_record_once_identified(self):
        call = self.new_call()
        who = callers.names([call])[call]
        self.assertEqual((who["name"], who["mrn"]), ("Asha Verma", self.hospital.patients[self.patient]["mrn"]))
        with patch("active_calls.connected_call_ids", new_callable=AsyncMock, return_value=[call]):
            rows = self.client.get("/api/staff/active-calls", auth=self.nurse).json()
        self.assertEqual(rows[0]["patient"]["name"], "Asha Verma")

    def test_without_a_hospital_the_views_say_so(self):
        with patch.dict(os.environ, HOSPITAL_API_URL=""):
            self.assertEqual(self.client.get("/api/staff/desk/day", auth=self.desk).status_code, 404)
            self.assertEqual(self.client.get("/api/staff/desk/link", auth=self.desk).json(), {"connected": False})


class PagerTests(DeskCase):
    def test_phone_alerts_say_who_should_answer_and_never_who_is_calling(self):
        title, text = pager.alert("handoff.alerted", {"nurse": "priya.nurse", "fallback": False})
        self.assertIn("priya.nurse", text)
        self.assertIn("Supervisors", pager.alert("handoff.alerted", {"nurse": None, "fallback": True})[1])
        self.assertIsNone(pager.alert("handoff.fallback", {"reason": "no_coverage"}))
        self.assertIn("Supervisors", pager.alert("handoff.fallback", {"reason": "timeout"})[1])

    def test_each_urgent_alert_rings_once(self):
        call = self.new_call()
        after = pager.latest(self.db)
        audit.record(self.db, call, "handoff.alerted", nurse="priya.nurse", fallback=False)
        audit.record(self.db, call, "handoff.fallback", reason="timeout")
        with patch.dict(os.environ, PAGER_URL="http://pager.test/topic"), patch("pager.httpx.post") as post:
            position = pager.deliver(after)
            self.assertEqual(pager.deliver(position), position)
        self.assertEqual(post.call_count, 2)
        sent = " ".join(c.kwargs["content"].decode() for c in post.call_args_list)
        self.assertNotIn("Asha", sent)
        self.assertEqual(self.client.post("/api/staff/pager/test", auth=self.desk).status_code, 403)
