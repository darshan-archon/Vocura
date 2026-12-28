"""The staff desk's hospital views, patient messages and phone alerts, against the in-memory hospital system."""
import asyncio
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import audit
import callers
import departments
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
        self.db.execute("UPDATE outreach_rules SET paused=false")
        self.hospital.sources.clear()
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.other = ("desk-" + uuid4().hex, "fixture-password")
        create(self.db, self.other[0], "receptionist", self.other[1])
        # 8 pm today, India time: tomorrow's reminders (24 hours before 9:30 am to 4 pm visits) are all due.
        self.enterContext(patch("outreach.now", return_value=datetime.combine(outreach.today(), time(20))))

    def visit(self, days, status="booked", language="en", name="Asha Verma"):
        """A visit `days` from today (0 = today) in the hospital's book, in the given state."""
        today = outreach.today()
        if days == 0:  # the fake book starts tomorrow: add a slot today, at a doctor and time not yet used today
            used = {(s["doctor_id"], s["starts"].time()) for s in self.hospital.slots.values() if s["starts"].date() == today}
            like = next(s for s in self.hospital.slots.values() if s["starts"].date() == today + timedelta(days=1)
                        and (s["doctor_id"], s["starts"].time()) not in used)
            number = max(self.hospital.slots) + 1
            slot = self.hospital.slots[number] = {**like, "id": number, "status": "open",
                                                  "starts": datetime.combine(today, like["starts"].time())}
        else:
            slot = next(s for s in self.hospital.slots.values()
                        if s["status"] == "open" and s["starts"].date() == today + timedelta(days=days))
        patient = self.hospital.register(name, "1985-04-02", "98" + uuid4().int.__str__()[:8], language)
        appointment = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        self.hospital.appointments[appointment]["status"] = status
        return appointment, patient

    def check(self, auth=None):
        reply = self.client.post("/api/staff/outreach/check", auth=auth or self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def pause(self, kind, paused=True):
        reply = self.client.put("/api/staff/outreach/rules", json={"kind": kind, "paused": paused}, auth=self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def drafts(self, view="due", auth=None):
        reply = self.client.get("/api/staff/outreach", params={"view": view}, auth=auth or self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def sent(self, kind="reminder"):
        return [m for m in self.hospital.messages if m["kind"] == kind]


class MessageTests(DeskCase):
    """Messages send themselves when due; staff can pause a kind or stop one message."""

    def test_reminders_are_written_once_in_the_patients_language_from_approved_text(self):
        self.pause("reminder")
        english, _ = self.visit(1)
        hindi, _ = self.visit(1, language="hi", name="Ravi Kumar")
        self.visit(2)  # not tomorrow: no reminder yet
        self.assertEqual(self.check(), {"written": 2, "sent": 0})
        self.assertEqual(self.check()["written"], 0)
        due = {d["reference"]: d for d in self.drafts()}
        self.assertEqual(set(due), {f"APT-{english}", f"APT-{hindi}"})
        en = due[f"APT-{english}"]
        self.assertEqual((en["kind"], en["name"]), ("reminder", "Asha Verma"))
        self.assertIn("tomorrow at", en["body"])
        self.assertIn(f"Ref APT-{english}", en["body"])
        self.assertTrue(any(prep in en["body"] for prep in ("Bring a list of the medicines", "Bring your current glasses")))
        self.assertTrue(en["dueAt"].startswith(outreach.today().isoformat()))  # 24 hours before the visit
        hi = due[f"APT-{hindi}"]["body"]
        self.assertIn("कल", hi)
        self.assertTrue(any(prep in hi for prep in ("दवाइयाँ", "चश्मा")))
        self.assertNotIn("1985", en["body"] + hi)

    def test_messages_send_themselves_when_due_and_only_once(self):
        self.visit(1)
        self.assertEqual(self.check(), {"written": 1, "sent": 1})
        self.assertEqual(self.check(), {"written": 0, "sent": 0})
        self.assertEqual(len(self.sent()), 1)
        done = self.drafts("sent")[0]
        self.assertEqual((done["status"], done["decidedBy"]), ("sent", "Vocura"))
        self.assertEqual(self.drafts(), [])
        self.assertEqual(self.client.post(f"/api/staff/outreach/{done['id']}/send", auth=self.desk).status_code, 409)
        self.assertEqual([s for s in self.hospital.sources if s[2] != "sync"][-1][2], "messages")  # a background sync may land after

    def test_nothing_is_sent_in_quiet_hours(self):
        self.visit(1)
        with patch("outreach.now", return_value=datetime.combine(outreach.today(), time(22))):
            self.assertEqual(self.check(), {"written": 1, "sent": 0})
        self.assertEqual(self.sent(), [])

    def test_when_each_kind_is_due(self):
        visit = datetime(2026, 12, 18, 9, 30)
        self.assertEqual(outreach.due_at("reminder", visit, datetime(2026, 12, 17, 0, 42)), datetime(2026, 12, 17, 9, 30))
        self.assertEqual(outreach.due_at("reminder", visit, datetime(2026, 12, 17, 11, 0)), datetime(2026, 12, 17, 11, 0))
        self.assertEqual(outreach.due_at("reminder", datetime(2026, 12, 18, 7, 0), datetime(2026, 12, 16, 9, 0)),
                         datetime(2026, 12, 17, 8, 0))
        self.assertEqual(outreach.due_at("after-visit", visit, datetime(2026, 12, 18, 13, 5)), datetime(2026, 12, 18, 13, 5))
        self.assertEqual(outreach.due_at("missed-visit", visit, datetime(2026, 12, 18, 21, 30)), datetime(2026, 12, 19, 8, 0))

    def test_a_visit_that_changed_is_expired_instead_of_sent(self):
        self.pause("reminder")
        moved, _ = self.visit(1)
        cancelled, _ = self.visit(1)
        self.check()
        by_ref = {d["reference"]: d["id"] for d in self.drafts()}
        self.hospital.appointments[moved]["status"] = "cancelled"
        reply = self.client.post(f"/api/staff/outreach/{by_ref[f'APT-{moved}']}/send", auth=self.desk)
        self.assertEqual(reply.status_code, 409)
        self.assertIn("changed", reply.json()["detail"])
        self.hospital.appointments[cancelled]["status"] = "cancelled"
        self.check()
        self.assertEqual(self.drafts(), [])
        self.assertEqual({d["status"] for d in self.drafts("sent")}, {"expired"})
        self.assertEqual(self.sent(), [])

    def test_seen_and_missed_visits_get_their_own_messages_without_clinical_advice(self):
        self.pause("after-visit")
        self.pause("missed-visit")
        self.visit(0, "completed")
        self.visit(0, "no-show", name="Imran Khan")
        self.check()
        kinds = {d["kind"]: d for d in self.drafts()}
        self.assertEqual(set(kinds), {"after-visit", "missed-visit"})
        self.assertIn("112", kinds["after-visit"]["body"])
        self.assertIn("missed you", kinds["missed-visit"]["body"])
        self.assertEqual(kinds["missed-visit"]["name"], "Imran Khan")
        for body in (d["body"].lower() for d in kinds.values()):
            for advice in ("dose", "tablet", "take your", "your medicine", "medication", "diagnos", "treatment"):
                self.assertNotIn(advice, body)

    def test_a_paused_kind_waits_until_staff_resume_it(self):
        rules = self.pause("reminder")
        self.assertEqual(next(r for r in rules if r["kind"] == "reminder")["changedBy"], self.desk[0])
        self.visit(1)
        self.visit(0, "completed")
        self.assertEqual(self.check()["sent"], 1)  # the after-visit message still goes
        self.assertEqual([d["kind"] for d in self.drafts()], ["reminder"])
        self.pause("reminder", False)
        self.assertEqual(self.check()["sent"], 1)
        self.assertEqual(self.drafts(), [])

    def test_staff_can_stop_one_message(self):
        self.pause("reminder")
        self.visit(1)
        self.check()
        draft = self.drafts()[0]
        path = f"/api/staff/outreach/{draft['id']}/skip"
        self.assertEqual(self.client.post(path, auth=self.other).json(), {"stopped": True})
        self.assertEqual(self.client.post(path, auth=self.desk).status_code, 409)
        self.pause("reminder", False)
        self.assertEqual(self.check()["sent"], 0)
        self.assertEqual(self.drafts("sent")[0]["status"], "skipped")


class MessageDeliveryTests(DeskCase):
    """Sent means the hospital accepted it; delivered is only what its SMS gateway reports. Failures are retried."""

    def test_a_sent_message_is_queued_at_the_hospital_until_the_gateway_reports(self):
        self.visit(1)
        self.check()
        done = self.drafts("sent")[0]
        self.assertEqual((done["status"], done["delivery"], done["attempts"]), ("sent", "queued at hospital", 1))
        self.sent()[0]["status"] = "delivered"  # the gateway's receipt reached the hospital
        self.check()
        self.assertEqual(self.drafts("sent")[0]["delivery"], "delivered")

    def test_a_hospital_outage_is_retried_later_and_then_fails(self):
        self.visit(1)
        self.pause("reminder")
        self.check()  # drafted while the hospital is up
        self.pause("reminder", False)
        self.hospital.enabled = False
        outreach.send_due(self.db)
        draft = self.drafts()[0]
        self.assertEqual((draft["status"], draft["attempts"]), ("waiting", 1))
        retry = self.db.execute("SELECT retry_at > now() FROM outreach WHERE id=%s", (draft["id"],)).fetchone()[0]
        self.assertTrue(retry)  # not tried again on the very next round
        outreach.send_due(self.db)
        self.assertEqual(self.drafts()[0]["attempts"], 1)
        for _ in range(outreach.MAX_ATTEMPTS - 1):
            self.db.execute("UPDATE outreach SET retry_at = now() - interval '1 second'")
            outreach.send_due(self.db)
        failed = self.drafts("sent")[0]
        self.assertEqual((failed["status"], failed["delivery"], failed["attempts"]),
                         ("failed", "not sent", outreach.MAX_ATTEMPTS))
        self.assertEqual(self.sent(), [])


    def drafted(self, visits):
        for _ in range(visits):
            self.visit(1)
        self.pause("reminder")
        self.check()
        self.pause("reminder", False)

    def free_to_change(self):
        """Ids of the sent messages nobody holds a lock on, as another desk would find them."""
        return [i for (i,) in self.db.execute("SELECT id FROM outreach WHERE status='sent' FOR UPDATE NOWAIT")]

    def test_each_message_is_committed_before_the_next_is_sent(self):
        self.drafted(2)
        send, seen = hospital_link.send, []

        def watched(method, path, **kwargs):
            if path == "/messages":
                seen.append(len(self.free_to_change()))
            return send(method, path, **kwargs)

        with patch.object(hospital_link, "send", side_effect=watched):
            outreach.check()
        self.assertEqual(seen, [0, 1])

    def test_an_outage_while_reading_delivery_keeps_what_was_sent_and_locks_nothing(self):
        self.drafted(2)
        read, free = hospital_link.read, []

        def watched(path, **kwargs):
            if path.startswith("/messages/"):
                free.append(len(self.free_to_change()))
                raise hospital_link.Unreachable("ConnectError")
            return read(path, **kwargs)

        with patch.object(hospital_link, "read", side_effect=watched), self.assertRaises(hospital_link.Unreachable):
            outreach.check()
        self.assertEqual(free, [2])
        self.assertEqual([d["status"] for d in self.drafts("sent")], ["sent", "sent"])


class HospitalViewTests(DeskCase):
    def test_every_desk_reads_the_days_book_with_patients_named(self):
        appointment, patient = self.visit(1, name="Meera Joshi")
        tomorrow = (outreach.today() + timedelta(days=1)).isoformat()
        book = self.client.get("/api/staff/desk/day", params={"day": tomorrow}, auth=self.other)
        self.assertEqual(book.status_code, 200, book.text)
        names = [s["appointment"]["patient"]["name"] for d in book.json()["doctors"] for s in d["slots"] if s["appointment"]]
        self.assertIn("Meera Joshi", names)
        found = self.client.get("/api/staff/desk/patients", params={"q": "meera"}, auth=self.desk).json()
        self.assertEqual([p["id"] for p in found], [patient])
        record = self.client.get(f"/api/staff/desk/patients/{patient}", auth=self.desk).json()
        self.assertEqual((record["name"], record["calls"], record["due"]), ("Meera Joshi", [], []))

    def test_departments_group_doctors_with_their_week_and_waiting_list(self):
        self.visit(1, name="Kiran Rao")
        tomorrow = (outreach.today() + timedelta(days=1)).isoformat()
        reply = self.client.get("/api/staff/desk/departments", params={"day": tomorrow}, auth=self.other)
        self.assertEqual(reply.status_code, 200, reply.text)
        body = reply.json()
        self.assertEqual([d["name"] for d in body["departments"]], ["General Medicine", "Ophthalmology"])
        general = body["departments"][0]
        self.assertEqual([d["name"] for d in general["doctors"]], ["Dr Anil Rao", "Dr Kavita Iyer"])
        self.assertEqual(general["booked"], 1)
        self.assertIsNotNone(general["weekFill"])
        self.assertEqual(general["doctors"][0]["clinic"], "h-rao")
        self.assertIsNone(body["summary"], "the call summary is for today only")
        self.assertIsInstance(body["suggestions"], list)

    def test_staff_take_a_caller_off_the_waiting_list_and_the_call_shows_who(self):
        # This test needs a waiting entry, not a race with the real matcher.
        # Keep the requested date full until staff take the caller off the list.
        self.enterContext(patch("day_wait.free_time", return_value=None))
        appointment, patient = self.visit(3, name="Kiran Rao")
        self.new_call(patient=False)
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, self.call))
        wanted = outreach.today() + timedelta(days=2)
        request = self.db.execute("""INSERT INTO day_requests(call_id, his_patient, his_appointment, clinic, wanted, period, backup)
            VALUES (%s, %s, %s, 'h-rao', %s, 'any', %s) RETURNING id""", (self.call, patient, appointment, wanted,
            datetime.combine(wanted + timedelta(days=1), datetime.min.time()))).fetchone()[0]
        listed = self.client.get("/api/staff/desk/departments", auth=self.desk).json()["waitingList"]
        mine = next(r for r in listed if r["id"] == request)
        self.assertEqual((mine["status"], mine["patient"]["name"]), ("waiting", "Kiran Rao"))
        ended = self.client.post(f"/api/staff/desk/waiting/{request}/end", auth=self.desk)
        self.assertEqual(ended.status_code, 200, ended.text)
        self.assertEqual(self.db.execute("SELECT status FROM day_requests WHERE id=%s", (request,)).fetchone()[0], "ended")
        again = self.client.post(f"/api/staff/desk/waiting/{request}/end", auth=self.desk)
        self.assertEqual(again.status_code, 409)
        steps = [line["text"] for line in self.client.get(f"/api/staff/calls/{self.call}/transcript", auth=self.desk).json()["lines"]
                 if line["who"] == "step"]
        self.assertTrue(any(step.startswith("Taken off the waiting list for") and "by " in step for step in steps), steps)

    def test_a_doctors_day_has_notes_for_the_front_office_and_nothing_clinical(self):
        appointment, patient = self.visit(1, name="Kiran Rao", language="hi")
        tomorrow = (outreach.today() + timedelta(days=1)).isoformat()
        doctor = next(s["doctor_id"] for s in self.hospital.slots.values()
                      if s["id"] == self.hospital.appointments[appointment]["slot_id"])
        reply = self.client.get(f"/api/staff/desk/doctors/{doctor}/day", params={"day": tomorrow}, auth=self.desk)
        self.assertEqual(reply.status_code, 200, reply.text)
        body = reply.json()
        visit = next(p for p in body["patients"] if p["appointment"] == appointment)
        self.assertEqual(visit["patient"]["name"], "Kiran Rao")
        self.assertEqual([n["text"] for n in visit["notes"]], ["First visit to the hospital", "Prefers Hindi"])
        self.assertEqual(body["counts"]["hindi"], 1)
        self.assertNotIn("date_of_birth", reply.text)
        self.assertNotIn("phone", reply.text)

    def test_a_follow_up_without_an_earlier_visit_is_not_called_a_first_visit(self):
        appointment, _ = self.visit(1)
        doctor = next(s["doctor_id"] for s in self.hospital.slots.values() if s["id"] == self.hospital.appointments[appointment]["slot_id"])
        real = hospital_link.read
        def told(path, **query):
            data = real(path, **query)
            data["patients"] = [{**data["patients"][0], "visit_type": "follow-up", "owed": 125500}]
            return data
        with patch.object(hospital_link, "read", told):
            day = departments.brief(self.db, doctor, outreach.today() + timedelta(days=1))
        self.assertEqual([n["text"] for n in day["patients"][0]["notes"]],
                         ["Booked as a follow-up, but no earlier visit is on record", "₹1,25,500 due from an earlier visit"])
        self.assertEqual((day["counts"]["new"], day["counts"]["followUp"]), (0, 1))
        self.assertEqual([departments.rupees(n) for n in (0, 500, 1500, 98765, 12345678)], ["0", "500", "1,500", "98,765", "1,23,45,678"])

    def test_the_desk_sees_the_connection_state_and_the_hospital_sees_why_vocura_asked(self):
        self.client.get("/api/staff/desk/day", auth=self.desk)
        self.assertEqual(self.client.get("/api/staff/desk/link", auth=self.other).json(),
                         {"connected": True, "enabled": True, "problem": None, "demo": False})
        # The independent change poller may append a sync request afterwards.
        schedule = [source for method, path, source in self.hospital.sources
                    if (method, path) == ("GET", "/schedule")]
        self.assertTrue(schedule)
        self.assertEqual(schedule[-1], "desk")
        self.new_call()
        self.assertIn("Say yes confirm to book", self.turn("eye clinic tomorrow morning earliest"))
        self.turn("yes confirm")
        self.assertIn(("POST", "/appointments", "call"), self.hospital.sources)

    def test_callers_are_named_from_the_hospital_record_once_identified(self):
        call = self.new_call()
        who = callers.names([call])[call]
        self.assertEqual((who["name"], who["mrn"]), ("Asha Verma", self.hospital.patients[self.patient]["mrn"]))
        with patch("active_calls.connected_call_ids", new_callable=AsyncMock, return_value=[call]):
            rows = self.client.get("/api/staff/active-calls", auth=self.other).json()
        self.assertEqual(rows[0]["patient"]["name"], "Asha Verma")

    def test_a_long_list_of_calls_asks_the_hospital_for_its_names_once(self):
        listed = [self.new_call() for _ in range(12)]
        hospital_link.CARDS.clear()
        before = getattr(self.hospital, "name_lists", 0)
        shown = self.client.get("/api/staff/calls", auth=self.other).json()["calls"]
        named = {c["call"]: (c["patient"] or {}).get("name") for c in shown}
        self.assertEqual([named[c] for c in listed], ["Asha Verma"] * 12)
        self.assertEqual(self.hospital.name_lists - before, 1)

    def test_without_a_hospital_the_views_say_so(self):
        with patch.dict(os.environ, HOSPITAL_API_URL=""):
            self.assertEqual(self.client.get("/api/staff/desk/day", auth=self.desk).status_code, 404)
            self.assertEqual(self.client.get("/api/staff/desk/link", auth=self.desk).json(), {"connected": False})


class PagerTests(DeskCase):
    def urgent(self):
        call = self.new_call()
        self.turn("I have chest pain and cannot breathe")
        return call

    def age(self, call, seconds):
        self.db.execute("UPDATE handoffs SET fallback_at=fallback_at-%s*interval '1 second' WHERE call_id=%s", (seconds, call))
        self.db.execute("UPDATE call_events SET at=at-%s*interval '1 second' WHERE call_id=%s", (seconds, call))

    def test_phones_ring_after_a_minute_then_once_more_and_never_name_the_caller(self):
        call = self.urgent()
        after = pager.latest(self.db)
        with patch.dict(os.environ, PAGER_URL="http://pager.test/topic"), patch("pager.httpx.post") as post:
            after = pager.check(after)
            self.assertEqual(post.call_count, 0)  # every desk rings first
            self.age(call, 61)
            after = pager.check(pager.check(after))
            self.assertEqual(post.call_count, 1)
            self.age(call, 120)
            after = pager.check(pager.check(after))
            self.assertEqual(post.call_count, 2)
            self.age(call, 600)
            pager.check(after)
            self.assertEqual(post.call_count, 2)
        kinds = [k for (k,) in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s AND kind LIKE 'handoff.%%paged'",
                                                (call,))]
        self.assertEqual(kinds, ["handoff.paged", "handoff.repaged"])
        sent = " ".join(c.kwargs["content"].decode() + c.kwargs["headers"]["Title"] for c in post.call_args_list)
        self.assertNotIn("Asha", sent)
        self.assertNotIn("chest", sent)

    def test_an_accepted_caller_does_not_ring_phones_and_a_failed_connection_rings_at_once(self):
        call = self.urgent()
        self.client.post(f"/api/staff/handoffs/{call}/accept", auth=self.desk).raise_for_status()
        after = pager.latest(self.db)
        with patch.dict(os.environ, PAGER_URL="http://pager.test/topic"), patch("pager.httpx.post") as post:
            self.age(call, 300)
            after = pager.check(after)
            self.assertEqual(post.call_count, 0)
            self.db.execute("UPDATE handoffs SET accepted_by=NULL,accepted_at=NULL,fallback_at=now(),attempt=gen_random_uuid() WHERE call_id=%s",(call,))
            audit.record(self.db, call, "handoff.fallback", reason="timeout")
            pager.check(after)
            self.assertEqual(post.call_count, 1)
            self.assertIn("connection failed", post.call_args.kwargs["content"].decode())

    def test_page_failure_is_retried_after_restart_without_false_success(self):
        import httpx
        call = self.urgent()
        self.age(call, 65)
        with patch("pager.page", side_effect=httpx.ConnectError("offline")):
            pager.check()
        self.assertIsNone(self.db.execute("SELECT sent_at FROM alert_delivery WHERE call_id=%s",(call,)).fetchone()[0])
        self.assertFalse(self.db.execute("SELECT 1 FROM call_events WHERE kind='handoff.paged' AND call_id=%s",(call,)).fetchone())
        self.db.execute("UPDATE alert_delivery SET retry_at=now() WHERE call_id=%s",(call,))
        with patch("pager.page") as post:
            pager.check()
            pager.check()
            self.assertEqual(post.call_count,1)
        self.db.execute("UPDATE handoffs SET ended_at=now() WHERE call_id=%s",(call,))

    def test_without_a_pager_nothing_rings_and_any_desk_can_test_it(self):
        self.assertEqual(self.client.post("/api/staff/pager/test", auth=self.other).status_code, 404)
        with patch.dict(os.environ, PAGER_URL="http://pager.test/topic"), patch("pager.httpx.post") as post:
            self.assertEqual(self.client.post("/api/staff/pager/test", auth=self.other).json(), {"sent": True})
        self.assertEqual(post.call_count, 1)


class PagerThreadTests(IsolatedAsyncioTestCase):
    async def test_a_page_does_not_wait_behind_other_work_in_the_shared_threads(self):
        loop, release, paged = asyncio.get_running_loop(), threading.Event(), threading.Event()
        loop.set_default_executor(ThreadPoolExecutor(1))
        slow = loop.run_in_executor(None, release.wait, 10)  # a hospital lookup that takes its time
        with patch.dict(os.environ, PAGER_URL="http://pager.test/topic"), patch("pager.check", side_effect=lambda: paged.set()):
            task = asyncio.create_task(pager.worker())
            try:
                for _ in range(100):
                    if paged.is_set():
                        break
                    await asyncio.sleep(0.02)
                self.assertTrue(paged.is_set())
            finally:
                task.cancel()
                release.set()
                await asyncio.gather(task, slow, return_exceptions=True)
