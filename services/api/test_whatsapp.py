"""WhatsApp for patients (whatsapp.py) against a stand-in for WhatsApp and for the hospital. Nothing is really sent."""
import hashlib
import hmac
import json
import os
import re
from datetime import date, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx

import checkins
import hospital_link
import outreach
import visit_messages
import whatsapp
from test_hospital_link import ConnectedCase

SETTINGS = {"WHATSAPP_TOKEN": "wa-token", "WHATSAPP_PHONE_ID": "1055", "WHATSAPP_APP_SECRET": "wa-secret", "WHATSAPP_VERIFY_TOKEN": "wa-verify",
            "HOSPITAL_NAME": "Nivara Hospital"}


class WhatsAppTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.hospital.failures.clear()
        self.db.execute("TRUNCATE whatsapp_people, whatsapp_follows, whatsapp_calls, whatsapp_quiet, whatsapp_watches, whatsapp_inbox, rate_counters, day_requests, checkins, outreach, whatsapp_told CASCADE")
        self.enterContext(patch.dict(os.environ, SETTINGS))
        self.staff = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.out, self.status = [], 200

        def answers(request):
            self.assertEqual(request.headers["authorization"], "Bearer wa-token")
            if request.method == "GET":
                return httpx.Response(200, json={"display_phone_number": "+1 555-010-0199"})
            if self.status == 200:
                self.out.append(json.loads(request.content))
            return httpx.Response(self.status, json={"error": {"code": 131047, "message": "private"}} if self.status != 200 else {})
        self.enterContext(patch.object(whatsapp, "transport", httpx.MockTransport(answers)))
        whatsapp.known.update(number=None, until=0.0)
        self.phone = "97" + str(uuid4().int)[:8]
        self.patient = self.hospital.register("Asha Verma", "1985-04-02", self.phone)

    def post(self, message, secret="wa-secret", phone_id="1055"):
        body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": phone_id}, "messages": [message]}}]}]}).encode()
        return self.client.post("/api/whatsapp/webhook", content=body, headers={
            "x-hub-signature-256": "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()})

    def says(self, words=None, press=None, phone=None, key=None):
        """What comes back for typed words or a pressed button: a list of (text, {title: id})."""
        self.out.clear()
        message = {"from": phone or "91" + self.phone, "id": key or "wamid." + uuid4().hex}
        if press:
            message |= {"type": "interactive", "interactive": {"type": "button_reply", "button_reply": {"id": press, "title": "x"}}}
        else:
            message |= {"type": "text", "text": {"body": words}}
        self.assertEqual(self.post(message).status_code, 200)
        return self.read()

    def read(self):
        found = []
        for message in self.out:
            inside = message.get("interactive") or {}
            action = inside.get("action") or {}
            choices = {b["reply"]["title"]: b["reply"]["id"] for b in action.get("buttons", [])}
            choices |= {r["title"]: r["id"] for s in action.get("sections", []) for r in s["rows"]}
            for title in choices:
                self.assertLessEqual(len(title), 24)
            found.append(((message.get("text") or inside)["body"] if message["type"] == "text" else inside["body"]["text"], choices))
        return found

    def book(self, last=True, doctor=1):
        free = sorted((s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == doctor), key=lambda s: s["starts"])
        visit = self.hospital.make(free[-1 if last else 0]["id"], self.patient, "new", "front desk", None)
        hospital_link.step()
        return visit

    def linked(self):
        return self.says("02/04/1985")

    def look(self):
        self.out.clear()
        self.db.execute("UPDATE whatsapp_people SET checked_at='-infinity'")
        whatsapp.tell_next()
        return self.read()

    def test_only_whatsapp_itself_is_listened_to(self):
        self.assertEqual(self.post({"from": "919", "id": "a"}, secret="guess").status_code, 401)
        self.assertEqual(self.client.post("/api/whatsapp/webhook", content=b"{}").status_code, 401)
        self.assertEqual(self.client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "no", "hub.challenge": "7"}).status_code, 403)
        good = self.client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wa-verify", "hub.challenge": "7"})
        self.assertEqual((good.status_code, good.text), (200, "7"))
        self.post({"from": "91" + self.phone, "id": "b", "type": "text", "text": {"body": "hi"}}, phone_id="999")
        self.assertEqual(self.out, [])
        self.assertEqual(self.client.get("/api/account/config").json()["whatsapp"], "15550100199")
        with patch.dict(os.environ, WHATSAPP_TOKEN=""):
            self.assertIsNone(self.client.get("/api/account/config").json()["whatsapp"])
            self.assertEqual(self.post({"from": "919", "id": "a"}).status_code, 404)

    def test_the_sandbox_carries_the_same_messages_and_only_its_secret_address_is_heard(self):
        visit, sent = self.book(), []

        def answers(request):
            self.assertEqual((request.headers["d360-api-key"], request.headers.get("authorization")), ("sand-key", None))
            sent.append((str(request.url), json.loads(request.content)))
            return httpx.Response(200, json={})
        body = lambda words: json.dumps({"entry": [{"changes": [{"field": "messages", "value": {"messages": [
            {"from": "91" + self.phone, "id": uuid4().hex, "type": "text", "text": {"body": words}}]}}]}]}).encode()
        none = dict.fromkeys(("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"), "")
        with patch.dict(os.environ, {**none, "WHATSAPP_SANDBOX_KEY": "sand-key"}), patch.object(whatsapp, "transport", httpx.MockTransport(answers)):
            self.assertEqual(self.client.get("/api/account/config").json()["whatsapp"], whatsapp.SANDBOX_NUMBER)
            path = whatsapp.sandbox_path()
            self.assertNotIn("sand-key", path)
            for wrong in ("/api/whatsapp/sandbox/guess", "/api/whatsapp/webhook"):
                self.assertEqual(self.client.post(wrong, content=body("hi")).status_code, 404)
            self.assertEqual(sent, [])
            self.assertEqual(whatsapp.listen("https://link.example/"), 200)
            self.assertEqual(sent.pop(), (whatsapp.SANDBOX + "configs/webhook", {"url": "https://link.example" + path}))
            self.assertEqual(self.client.post(path, content=body("02/04/1985")).status_code, 200)
            self.assertEqual({url for url, _ in sent}, {whatsapp.SANDBOX + "messages"})
            self.assertIn(f"APT-{visit}", str(sent))
        self.assertEqual(self.client.post(path, content=body("hi")).status_code, 404)

    def waha(self, words, chat=None, secret=True, **changes):
        """One message through WAHA, and the texts that come back."""
        self.sent.clear()
        said = {"id": uuid4().hex, "timestamp": int(datetime.now().timestamp()), "from": chat or f"91{self.phone}@c.us", "fromMe": False, "body": words}
        body = json.dumps({"event": "message", "session": "default", "payload": {**said, **changes}}).encode()
        proof = whatsapp.waha_proof(body) if secret else "guess"
        self.assertEqual(self.client.post("/api/whatsapp/waha", content=body, headers={"x-webhook-hmac": proof}).status_code, 200 if secret else 401)
        return self.shown()

    def shown(self):
        """Texts, and a poll as its title and options."""
        return [m["text"] if "text" in m else "\n".join([m["poll"]["name"], *m["poll"]["options"]]) for m in self.sent]

    def tap(self, title, poll=None, event="poll.vote", chat=None, options=None):
        """Tap an option of the last poll."""
        poll = poll or next(m for m in reversed(self.sent) if "poll" in m)
        picked = options if options is not None else [next(o for o in poll["poll"]["options"] if title in o)]
        body = json.dumps({"event": event, "session": "default", "payload": {
            "vote": {"id": uuid4().hex, "from": chat or f"91{self.phone}@c.us", "fromMe": False, "selectedOptions": picked, "timestamp": int(datetime.now().timestamp())},
            "poll": {"id": f"true_{self.phone}@lid_{poll['id']}", "fromMe": True}}}).encode()
        self.sent.clear()
        self.assertEqual(self.client.post("/api/whatsapp/waha", content=body, headers={"x-webhook-hmac": whatsapp.waha_proof(body)}).status_code, 200)
        return self.shown()

    def start_waha(self):
        self.sent, self.pn, self.no_polls, self.exists = [], f"91{self.phone}@c.us", False, True

        def answers(request):
            self.assertEqual((request.headers["x-api-key"], request.headers.get("authorization")), ("waha-key", None))
            if request.url.path == "/api/sessions/default":
                return httpx.Response(200, json={"status": "WORKING", "me": {"id": "919800000001:7@c.us"}})
            if "/lids/" in request.url.path:
                return httpx.Response(200, json={"lid": "5@lid", "pn": self.pn})
            if request.url.path == "/api/contacts/check-exists":
                return httpx.Response(200, json={"numberExists": self.exists})
            self.assertIn(request.url.path, ("/api/sendText", "/api/sendPoll"))
            if self.no_polls and request.url.path == "/api/sendPoll":
                return httpx.Response(500, json={})
            self.sent.append(json.loads(request.content))
            return httpx.Response(201, json={})
        self.enterContext(patch.dict(os.environ, WHATSAPP_WAHA_KEY="waha-key"))
        self.enterContext(patch.object(whatsapp, "transport", httpx.MockTransport(answers)))

    def test_a_linked_account_answers_only_people_who_greeted_reception(self):
        self.start_waha()
        self.assertEqual(self.client.get("/api/account/config").json()["whatsapp"], "919800000001")
        for words in ("hi", "Hi, are you coming to the reception tonight?", "1", "yes", "02/04/1985"):
            self.assertEqual(self.waha(words), [], words)
        self.assertEqual(self.db.execute("SELECT (SELECT count(*) FROM whatsapp_inbox)+(SELECT count(*) FROM whatsapp_people)").fetchone()[0], 0)
        self.assertEqual(self.waha("Hi reception", secret=False), [])
        self.assertEqual(self.waha("Hi reception", fromMe=True), [])
        self.assertEqual(self.waha("Hi reception", timestamp=1), [])
        self.assertEqual(self.waha("Hi reception", chat="123456789@g.us"), [])
        self.assertIn("date of birth", self.waha("Hi reception!", chat="5@lid")[0])
        self.assertEqual(self.sent[0]["chatId"], f"91{self.phone}@c.us")
        self.waha("stop")
        self.assertEqual(self.waha("hi"), [])
        self.assertIn("जन्मतिथि", self.waha("नमस्ते रिसेप्शन")[0])
        self.pn = None
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.waha("Hi reception", chat="6@lid"), [])

    def test_a_choice_can_be_tapped_or_typed_and_a_change_needs_yes(self):
        self.start_waha()
        visit = self.book()
        self.waha("Hi reception")
        card, choices = self.waha("02/04/1985")
        self.assertIn(f"APT-{visit}", card)
        self.assertIn("2. Cancel visit", choices)
        body, poll = self.waha("2")
        self.assertIn("Cancel this visit?", body)
        self.assertIn("Yes, cancel it", poll)
        self.assertNotIn("is cancelled", str(self.waha("2")))               # sent twice: a number never agrees
        self.assertEqual(self.hospital.appointments[visit]["status"], "booked")
        menu = self.waha("menu")[0]
        self.assertIn("4. Cancel a visit", menu)
        self.assertIn("112", menu)
        self.assertNotIn("is cancelled", str(self.waha("yes")))             # that question is no longer open
        self.waha("menu")
        self.assertIn("Cancel this visit?", self.tap("Cancel a visit")[0])
        question = self.sent[-1]
        self.assertEqual(self.tap("", options=[], poll=question), [])       # a tap taken back
        self.assertEqual(self.tap("Yes", poll={**question, "id": "SOMEBODYELSES"}), [])
        self.assertIn("type the number", self.tap("", options=[], poll=question, event="poll.vote.failed")[0])
        self.assertEqual(self.hospital.appointments[visit]["status"], "booked")
        self.assertIn("is cancelled", self.tap("Yes, cancel it", poll=question)[0])
        self.assertEqual(self.hospital.appointments[visit]["status"], "cancelled")
        self.assertIn("has changed", self.tap("Yes, cancel it", poll=question)[0])

    def test_choices_come_as_text_when_a_poll_is_not_taken(self):
        self.start_waha()
        self.no_polls = True
        self.book()
        self.waha("Hi reception")
        self.assertIn("*2*  Cancel visit", self.waha("02/04/1985")[1])
        self.assertIn("*YES*  Yes, cancel it", self.waha("2")[1])

    def test_no_visits_still_leaves_something_to_tap(self):
        self.start_waha()
        self.waha("Hi reception")
        self.assertIn("no visit booked", self.waha("02/04/1985")[0])
        self.assertIn("What would you like to do?", self.tap("More options")[0])
        self.assertIn("no visit booked", self.tap("Cancel a visit")[0])
        self.assertIn("date of birth", self.tap("Another patient")[0])

    def test_several_visits_are_one_message_and_cancelling_asks_which(self):
        self.start_waha()
        first, second = self.book(), self.book(doctor=2)
        self.waha("Hi reception")
        said = self.waha("02/04/1985")
        self.assertEqual(len(said), 2)
        for visit in (first, second):
            self.assertIn(f"APT-{visit}", said[0])
        self.assertEqual(said[1].count("Cancel visit"), 1)
        self.assertIn("Which visit?", self.tap("Cancel visit")[0])

    def test_news_never_takes_over_an_open_question(self):
        self.start_waha()
        visit = self.book()
        self.waha("Hi reception")
        self.waha("02/04/1985")
        self.waha("2")                                                      # cancel? YES or NO
        offer = whatsapp.buttons("x", ("move:1:2:3", "Yes, move it"), ("keep", "No"))
        phone = "91" + self.phone
        said = whatsapp.numbered(self.db, phone, [offer], "en", fresh=False)[0]
        self.assertEqual(said["poll"]["options"], ["1. Yes, move it", "2. No"])
        self.assertEqual(whatsapp.chosen(self.db, phone, "YES").split(":")[:2], ["gone", str(visit)])
        self.assertEqual(whatsapp.chosen(self.db, phone, "1"), "move:1:2:3")

    def test_updates_reach_a_linked_account(self):
        self.start_waha()
        self.waha("Hi reception")
        self.waha("02/04/1985")

        def news():
            self.sent.clear()
            self.db.execute("UPDATE whatsapp_people SET checked_at='-infinity'")
            whatsapp.tell_next()
            return self.shown()
        visit = self.book()
        self.assertIn("confirmed", news()[0])
        self.assertEqual(news(), [])
        free = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.move(visit, free, datetime.now())
        self.assertIn("has moved", news()[0])
        self.hospital.cancel(visit, datetime.now())
        self.assertIn("is cancelled", news()[0])
        self.assertEqual(news(), [])

    def called(self, patient=None, phone=None, visit=None, language="en-IN", end=True, **session):
        """A call on which this visit was booked (or, with `session`, changed), for the number the caller confirmed."""
        mine = self.patient
        call = self.new_call(language, patient=False)
        self.patient = mine
        patient = patient or mine
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, call))
        self.db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose,phone,patient) VALUES (%s,'done','book',%s,%s)", (call, phone or self.phone, patient))
        for name, value in session.items():
            self.db.execute(f"UPDATE hospital_sessions SET {name}=%s WHERE call_id=%s", (value, call))
        if visit:
            self.db.execute("INSERT INTO bookings(ref,call_id,his_appointment,his_patient) VALUES (%s,%s,%s,%s) ON CONFLICT (his_appointment) DO UPDATE SET call_id=excluded.call_id", (f"APT-{visit}-{uuid4().hex[:6]}", call, visit, patient))
        if end:
            self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (call,))
        return call

    def carry(self):
        """What goes out by itself now."""
        self.sent.clear()
        self.db.execute("UPDATE whatsapp_people SET checked_at='-infinity'")
        self.db.execute("UPDATE whatsapp_follows SET checked_at='-infinity'")
        while whatsapp.after_call():
            pass
        for _ in range(10):      # more rounds than any test has patients, whatever order they are taken in
            whatsapp.tell_next()
        return self.shown()

    def test_a_call_is_confirmed_by_itself_and_every_change_follows(self):
        self.start_waha()
        old, visit = self.book(), self.book()
        call = self.called(visit=visit, end=False)
        self.assertEqual(self.carry(), [])                                  # still talking
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (call,))
        said, poll = self.carry()
        for words in ("Nivara Hospital reception", "visit is confirmed", "For Asha", f"APT-{visit}", "send STOP"):
            self.assertIn(words, said)
        for words in (f"APT-{old}", "Verma", "1985", self.hospital.view(visit)["department"]):
            self.assertNotIn(words, said)
        self.assertIn("Change or cancel", poll)
        self.assertEqual({m["chatId"] for m in self.sent}, {f"91{self.phone}@c.us"})
        self.assertEqual(self.carry(), [])
        free = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.move(visit, free, datetime.now())
        moved = self.carry()[0]
        self.assertIn("has moved", moved)
        self.assertNotIn("your call", moved)
        self.assertIn("date of birth", self.tap("Change or cancel")[0])     # nothing is changed, or listed, without it
        self.assertIn(f"APT-{old}", self.waha("02/04/1985")[0])
        self.assertEqual(self.carry(), [])
        self.hospital.cancel(old, datetime.now())
        self.assertEqual(sum("is cancelled" in m for m in self.carry()), 1)
        self.waha("Another patient") and self.tap("Another patient")
        self.hospital.cancel(visit, datetime.now())
        self.assertEqual(sum("is cancelled" in m for m in self.carry()), 1)

    def test_a_visit_moved_or_cancelled_on_a_call_is_told(self):
        self.start_waha()
        visit = self.book()
        was = self.hospital.appointments[visit]["slot_id"]
        free = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.move(visit, free, datetime.now())
        self.called(target=visit, original_slot=was, change_ref=f"APT-{visit}", cancelled=False)
        self.assertIn("has moved", self.carry()[0])
        self.hospital.cancel(visit, datetime.now())
        self.called(target=visit, change_ref=f"APT-{visit}", cancelled=True)
        self.assertIn("is cancelled", self.carry()[0])
        self.db.execute("DELETE FROM whatsapp_follows")
        self.called(target=visit, change_ref=f"APT-{visit}", cancelled=True, language="hi-IN")       # the first they hear from here
        self.assertIn("is cancelled", self.carry()[0])                       # English, until they choose
        self.assertIn("रद्द हो गई", " ".join(self.tap("हिंदी में पढ़ें")))

    def test_two_patients_on_one_phone_are_both_followed(self):
        self.start_waha()
        first = self.book()
        self.called(visit=first)
        self.assertIn("For Asha", self.carry()[0])
        mother, self.patient = self.patient, self.hospital.register("Ravi Verma", "2015-01-02", self.phone)
        second = self.book()
        self.called(visit=second)
        self.assertIn("For Ravi", self.carry()[0])
        self.hospital.cancel(first, datetime.now())
        self.hospital.cancel(second, datetime.now())
        told = str(self.carry())
        self.assertTrue("For Asha" in told and "For Ravi" in told)
        self.assertNotEqual(mother, self.patient)

    def test_only_the_right_number_is_written_to_and_stop_is_remembered(self):
        self.start_waha()
        visit = self.book()
        self.called(visit=visit, phone="9000000009")                        # not this patient's number at the hospital
        disputed = self.called(visit=visit)
        self.db.execute("UPDATE calls SET identity_disputed=true WHERE id=%s", (disputed,))
        ended = self.called(visit=visit)
        self.db.execute("UPDATE calls SET closed_at=now()-interval '11 minutes' WHERE id=%s", (ended,))
        self.called()                                                       # nothing was booked
        self.assertEqual(self.carry(), [])
        self.exists = False
        self.called(visit=visit)
        self.assertEqual(self.carry(), [])
        self.assertEqual(self.db.execute("SELECT (SELECT count(*) FROM whatsapp_people)+(SELECT count(*) FROM whatsapp_follows)").fetchone()[0], 0)
        self.exists = True
        self.called(visit=visit)
        self.assertEqual(len(self.carry()), 2)
        self.assertIn("won't get", self.waha("stop")[0])
        self.called(visit=self.book())
        self.assertEqual(self.carry(), [])
        self.assertNotIn(self.phone, str(self.db.execute("SELECT * FROM whatsapp_quiet").fetchall()))
        self.waha("Hi reception")
        self.called(visit=self.book())
        self.assertIn("confirmed", self.carry()[0])

    def test_calls_cannot_be_used_to_write_to_a_number_again_and_again(self):
        self.start_waha()
        sent = 0
        for _ in range(whatsapp.CALLS_A_DAY + 2):
            self.patient = self.hospital.register("Asha Verma", "1985-04-02", self.phone)
            self.called(visit=self.book())
            sent += bool(self.carry())
        self.assertEqual(sent, whatsapp.CALLS_A_DAY)

    def cut_off(self, phone=None, urgent=True, language="en-IN"):
        """An urgent call that ended before staff answered."""
        self.db.execute("TRUNCATE callback_requests CASCADE")
        call = self.called(phone=phone or self.phone, language=language)
        self.db.execute("INSERT INTO handoffs(call_id,reason,ended_at,triage_at) VALUES (%s,'Urgency or distress',now(),%s)",
                        (call, datetime.now() if urgent else None))
        return call

    def write(self, call, **more):
        self.sent.clear()
        return self.client.post(f"/api/staff/handoffs/{call}/resolve", auth=self.staff,
                                json={"note": "Writing to them on WhatsApp", "call_back": True, "message": True, **more})

    def on_desk(self):
        return self.client.get("/api/staff/callbacks", auth=self.staff).json()[0]

    def test_staff_write_to_a_caller_whose_call_was_cut_off(self):
        self.start_waha()
        call = self.cut_off()
        listed = next(h for h in self.client.get("/api/staff/handoffs", auth=self.staff).json() if h["call"] == str(call))
        self.assertTrue(listed["canMessage"])
        self.assertEqual(self.write(call).status_code, 200)
        said, poll = self.shown()
        for words in ("Nivara Hospital reception", "call 112 now", "send STOP"):
            self.assertIn(words, said + poll)
        for private in ("Asha", "Verma", "distress", self.phone):
            self.assertNotIn(private, said + poll)
        self.assertEqual({m["chatId"] for m in self.sent}, {f"91{self.phone}@c.us"})
        row = self.on_desk()
        self.assertEqual((row["urgent"], row["state"], row["trail"][-1]["action"], row["trail"][-1]["result"]), (True, "assigned", "messaged", "sent"))
        self.assertEqual(self.client.post(f"/api/staff/callbacks/{row['id']}/message", auth=self.staff).json(), {"sent": True, "why": None})
        self.assertEqual(len(self.sent), 2)                                 # pressed twice, sent once
        first = next(m for m in self.sent if "poll" in m)
        self.assertIn("will call you on this number", self.tap("Please call me", poll=first)[0])
        self.assertIn("staff have your message", self.waha("I am at home, my son is with me")[0])
        self.assertIn("call 112 now", self.waha("he is not breathing")[0])
        trail = [(e["result"], e["note"]) for e in self.on_desk()["trail"] if e["action"] == "answered"]
        self.assertEqual(trail, [("call_me", None), ("wrote", "I am at home, my son is with me"), ("wrote", "he is not breathing")])
        self.assertEqual(self.on_desk()["state"], "assigned")               # only staff close it
        self.assertNotIn("breathing", str(self.db.execute("SELECT data FROM call_events WHERE call_id=%s", (call,)).fetchall()))
        self.assertIn("date of birth", self.waha("Hi reception")[0])        # their visits are still a separate matter
        self.assertIn("connected to Asha", self.waha("02/04/1985")[0])
        self.client.post(f"/api/staff/callbacks/{row['id']}/attempts", json={"result": "reached"}, auth=self.staff)
        self.assertIn("already closed", self.tap("fine", poll=first)[0])
        self.assertIn("What would you like", self.waha("thanks")[0])        # and words go to the menu again

    def test_a_message_that_cannot_go_out_leaves_the_caller_on_the_list(self):
        self.start_waha()
        self.exists = False
        self.assertEqual(self.write(self.cut_off()).status_code, 200)
        self.assertEqual((self.sent, self.on_desk()["trail"][-1]["result"]), ([], "failed"))
        self.assertIn("not on WhatsApp", self.on_desk()["trail"][-1]["note"])
        self.exists = True
        again = f"/api/staff/callbacks/{self.on_desk()['id']}/message"
        self.assertTrue(self.client.post(again, auth=self.staff).json()["sent"])
        self.waha("stop")
        self.write(self.cut_off())
        self.assertIn("asked us not to", self.on_desk()["trail"][-1]["note"])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.client.post(again).status_code, 401)

    def test_a_caller_who_gave_no_number_is_written_to_at_the_one_staff_type(self):
        self.start_waha()
        call = self.cut_off(language="hi-IN")
        self.db.execute("UPDATE hospital_sessions SET phone=NULL WHERE call_id=%s", (call,))
        self.assertEqual(self.write(call).status_code, 422)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.write(call, phone=self.phone).status_code, 200)
        self.assertIn("112 पर कॉल करें", self.shown()[0])
        stranger = self.tap("कॉल करें", chat="919000000009@c.us", poll=next(m for m in self.sent if "poll" in m))
        self.assertEqual(stranger, [])                                      # a poll counts only from the phone it went to
        self.assertEqual([e for e in self.on_desk()["trail"] if e["action"] == "answered"], [])

    def test_meta_lets_staff_write_only_to_people_who_wrote_today(self):
        call = self.cut_off()
        self.sent = []
        self.write(call)
        self.assertEqual(self.out, [])
        self.assertIn("wrote to us today", self.on_desk()["trail"][-1]["note"])
        self.linked()
        self.out.clear()
        self.assertTrue(self.client.post(f"/api/staff/callbacks/{self.on_desk()['id']}/message", auth=self.staff).json()["sent"])
        (_, choices), = self.read()
        self.assertIn("staff have your answer", self.says(press=choices["I'm fine now"])[0][0])

    def test_the_page_says_where_the_news_is_going(self):
        self.start_waha()
        self.client.get("/api/account/config")
        call = self.called(visit=self.book())
        self.assertEqual(whatsapp.coming(self.db, call), self.phone[-2:])
        self.assertIsNone(whatsapp.coming(self.db, self.called()))
        with patch.dict(os.environ, WHATSAPP_WAHA_KEY=""):
            self.assertIsNone(whatsapp.coming(self.db, call))
            self.assertFalse(whatsapp.after_call())

    def test_the_day_of_the_visit(self):
        visit = self.book()
        self.linked()
        slot = self.hospital.slots[self.hospital.appointments[visit]["slot_id"]]
        with patch.object(whatsapp, "now", return_value=slot["starts"] - timedelta(hours=1)):
            self.assertIn("today at", self.look()[0][0])
            self.assertEqual(self.look(), [])
            self.hospital.appointments[visit]["status"] = "arrived"
            view = {**self.hospital.view(visit), "token": 14, "room": "204"}
            place = {"appointment": view, "ahead": 2}
            self.enterContext(patch.object(self.hospital, "queue", {self.patient: [place]}, create=True))
            said = self.look()[0][0]
            self.assertIn("checked in", said)
            self.assertIn("2 ahead", said)
            place["ahead"] = 1
            self.assertEqual(self.look(), [])
            place["ahead"] = 0
            self.assertIn("You're next", self.look()[0][0])
            self.assertEqual(self.look(), [])

    def test_several_people_at_once_each_get_only_their_own(self):
        from concurrent.futures import ThreadPoolExecutor
        self.start_waha()
        free = iter(sorted((s for s in self.hospital.slots.values() if s["status"] == "open"), key=lambda s: s["starts"])[-6:])
        people = {}
        for n in range(6):
            phone = "96" + str(uuid4().int)[:8]
            patient = self.hospital.register(f"Person{n} Test", f"1980-01-{n + 10}", phone)
            people["91" + phone] = (n, self.hospital.make(next(free)["id"], patient, "new", "front desk", None))
        hospital_link.step()

        def talk(phone):
            n, _ = people[phone]
            for words in ("Hi reception", f"{n + 10}/01/1980", "2", "yes" if n % 2 else "no"):
                whatsapp.take({"from": phone, "id": uuid4().hex, "type": "text", "text": {"body": words}})
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(talk, people))
        for phone, (n, visit) in people.items():
            mine = str([m for m in self.sent if m["chatId"] == phone + "@c.us"])
            self.assertIn(f"Person{n}", mine)
            self.assertEqual({int(i) for i in re.findall(r"APT-(\d+)", mine)}, {visit})
            self.assertEqual(self.hospital.appointments[visit]["status"], "cancelled" if n % 2 else "booked")

    def test_the_date_of_birth_opens_this_numbers_patient_only(self):
        visit = self.book()
        self.assertIn("date of birth", self.says("hi")[0][0])
        self.assertIn("can't find", self.says("03/04/1985")[0][0])
        self.assertIn("can't find", self.says("02/04/1985", phone="919000000001")[0][0])
        self.assertNotIn("Asha", str(self.says(press=f"cancel:{visit}")))        # a button means nothing before that
        hello, card = self.says("2 April 1985")
        self.assertIn("Asha", hello[0])
        self.assertIn(f"APT-{visit}", card[0])
        self.assertNotIn("1985", str(self.db.execute("SELECT phone,mrn,seen,language FROM whatsapp_people").fetchall()))
        self.assertIn("Call 112", str(self.menu_footer(self.says("chest pain"))))

    def menu_footer(self, _):
        return self.out[-1]["interactive"]["footer"]

    def test_a_message_delivered_twice_is_answered_once(self):
        self.assertEqual(len(self.says("hi", key="same")), 1)
        self.assertEqual(len(self.says("hi", key="same")), 0)

    def test_cancelling_needs_a_yes_and_is_said_once(self):
        visit = self.book()
        self.linked()
        asked, choices = self.says(press=f"cancel:{visit}")[0]
        self.assertIn("Cancel this visit?", asked)
        self.assertEqual(self.hospital.appointments[visit]["status"], "booked")
        self.assertIn("stays", self.says(press=choices["No, keep it"])[0][0])
        yes = choices["Yes, cancel it"]
        self.assertIn("is cancelled", self.says(press=yes)[0][0])
        self.assertEqual(self.hospital.appointments[visit]["status"], "cancelled")
        self.assertIn("has changed", self.says(press=yes)[0][0])
        hospital_link.step()
        self.assertEqual(self.look(), [])

    def test_nobody_can_touch_another_patients_visit(self):
        mine = self.book()
        other = self.hospital.register("Somebody Else", "1990-01-01", "9111111111")
        slot = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open")
        theirs = self.hospital.make(slot, other, "new", "front desk", None)
        self.linked()
        said = self.says(press=f"gone:{theirs}:{slot}")
        self.assertIn("has changed", said[0][0])
        self.assertNotIn(f"APT-{theirs}", str(said))
        self.assertEqual(self.hospital.appointments[theirs]["status"], "booked")
        self.assertEqual(self.hospital.appointments[mine]["status"], "booked")

    def test_an_earlier_time_is_chosen_agreed_and_taken(self):
        visit = self.book()
        old = self.hospital.appointments[visit]["slot_id"]
        self.linked()
        _, times = self.says(press=f"earlier:{visit}")[0]
        choice = next(i for i in times.values() if i.startswith("slot:"))
        asked, choices = self.says(press=choice)[0]
        self.assertIn("Move your visit", asked)
        self.assertEqual(self.hospital.appointments[visit]["slot_id"], old)
        self.assertIn("has moved", self.says(press=choices["Yes, move it"])[0][0])
        new = self.hospital.appointments[visit]["slot_id"]
        self.assertLess(self.hospital.slots[new]["starts"], self.hospital.slots[old]["starts"])
        self.assertEqual(self.hospital.slots[old]["status"], "open")
        self.assertIn("has changed", self.says(press=choices["Yes, move it"])[0][0])
        hospital_link.step()
        self.assertEqual(self.look(), [])

    def test_a_time_somebody_else_took_leaves_the_visit_alone(self):
        visit = self.book()
        old = self.hospital.appointments[visit]["slot_id"]
        self.linked()
        _, times = self.says(press=f"earlier:{visit}")[0]
        slot = int(next(i for i in times.values() if i.startswith("slot:")).split(":")[3])
        self.hospital.set_slot(slot, "booked")
        self.assertIn("just taken", self.says(press=f"move:{visit}:{old}:{slot}")[0][0])
        self.assertEqual(self.hospital.appointments[visit]["slot_id"], old)

    def test_a_lost_answer_is_looked_up_and_not_asked_again(self):
        visit = self.book()
        self.linked()
        slot = self.hospital.appointments[visit]["slot_id"]
        self.hospital.timeout_after_write = True
        self.assertIn("is cancelled", self.says(press=f"gone:{visit}:{slot}")[0][0])
        self.hospital.timeout_after_write = False
        self.assertEqual(self.hospital.appointments[visit]["status"], "cancelled")

    def test_waiting_for_an_earlier_time_is_told_once_when_one_opens(self):
        visit = self.book(last=False)
        first = self.hospital.slots[self.hospital.appointments[visit]["slot_id"]]
        later = sorted((s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == first["doctor_id"]
                        and s["starts"] > first["starts"]), key=lambda s: s["starts"])[0]
        other = self.hospital.register("Early Bird", "1990-01-01", "9222222222")
        with patch.dict(self.hospital.appointments[visit], patient_id=other):       # the first time is somebody else's
            mine = self.hospital.make(later["id"], self.patient, "new", "front desk", None)
            hospital_link.step()
            self.linked()
            body, choices = self.says(press=f"earlier:{mine}")[0]
            self.assertIn("no free time", body)
            self.assertIn("message you if", self.says(press=choices["Yes, tell me"])[0][0])
            self.out.clear()
            self.assertEqual(whatsapp.offer_next(), 0)
            self.hospital.set_slot(first["id"], "open")
            self.hospital.appointments[visit]["status"] = "cancelled"
            hospital_link.step()
            with patch.object(whatsapp.day_wait, "SOON", timedelta(0)):
                self.assertEqual(whatsapp.offer_next(), 1)
                offer, choices = self.read()[0]
                self.assertIn("just opened", offer)
                self.assertEqual(whatsapp.offer_next(), 0)
            self.says(press=choices["Yes, move it"])
            self.assertEqual(self.hospital.appointments[mine]["slot_id"], first["id"])

    def test_news_of_a_booking_a_move_and_a_cancellation(self):
        self.linked()
        self.assertEqual(self.look(), [])
        visit = self.book()
        self.assertIn("confirmed", self.look()[0][0])
        self.assertEqual(self.look(), [])
        free = next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.move(visit, free, datetime.now())
        self.assertIn("has moved", self.look()[0][0])
        self.hospital.appointments[visit]["status"] = "completed"       # seen early: that is not a cancellation
        self.assertEqual(self.look(), [])
        other = self.book()
        self.look()
        self.hospital.cancel(other, datetime.now())
        self.assertIn("is cancelled", self.look()[0][0])

    def test_nothing_is_sent_after_the_day_or_after_stop(self):
        self.linked()
        self.book()
        self.db.execute("UPDATE whatsapp_people SET heard_at=now()-interval '25 hours'")
        self.assertEqual(self.look(), [])
        self.assertIn("won't get", self.says("STOP")[0][0])
        self.assertFalse(self.db.execute("SELECT 1 FROM whatsapp_people").fetchone())

    def test_the_place_in_todays_queue(self):
        visit = self.book()
        self.linked()
        self.assertIn("no visit today", self.says(press="queue")[0][0])
        view = {**self.hospital.view(visit), "token": 14, "room": "204"}
        self.enterContext(patch.object(self.hospital, "queue", {self.patient: [{"appointment": view, "ahead": 3}]}, create=True))
        said = self.says(press="queue")[0][0]
        self.assertIn("3 ahead of you", said)
        self.assertIn("14", said)

    def test_hindi_is_answered_in_hindi_and_fits_the_buttons(self):
        visit = self.book()
        self.assertRegex(self.says("नमस्ते")[0][0], "जन्मतिथि")
        self.linked()
        for press in ("menu", f"earlier:{visit}", f"cancel:{visit}", "visits"):
            for message in self.says(press=press):
                self.assertRegex(message[0], r"[\u0900-\u097f]")
        for lang, words in whatsapp.T.items():
            self.assertEqual(set(words), set(whatsapp.T["en"]))
            for key in ("yes", "keep", "b_move", "b_watch", "b_no", "b_earlier", "b_cancel", "b_queue", "b_menu", "choose", "pick"):
                self.assertLessEqual(len(words[key]), 20, (lang, key))
            for key in ("visits", "queue", "earlier", "cancel", "other", "stop", "watch"):
                self.assertLessEqual(len(words[key]), 24, (lang, key))

    def test_the_hospital_not_answering_changes_nothing_and_logs_no_details(self):
        visit = self.book()
        self.linked()
        with patch("whatsapp.hospital_link.read", side_effect=hospital_link.Unreachable("x")):
            self.assertIn("can't get an answer", self.says(press=f"cancel:{visit}")[0][0])
        self.status = 400
        with self.assertLogs(level="WARNING") as logs:
            self.says("hi")
        self.assertFalse(re.search(self.phone + "|private", str(logs.output)))

    # ---------------------------------------------------------------- after a visit (checkins.py)

    def visited(self, language="en-IN"):
        """A visit booked on a call, confirmed on WhatsApp, and marked as seen at the desk. Returns the visit and its check-in."""
        self.start_waha()
        self.addCleanup(self.tidy)
        self.model = self.enterContext(patch("checkins.sort", return_value=("not_said", False, "nothing")))
        self.intent.return_value = "other"
        visit = self.book()
        self.called(visit=visit, language=language)
        self.carry()
        done = self.client.post(f"/api/staff/desk/visits/{visit}/seen", auth=self.staff)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(self.hospital.appointments[visit]["status"], "completed")
        return visit, done.json()["checkin"]

    def tidy(self):
        """Give the doctor's times back, and let these calls be long over, for the tests that follow."""
        for visit in self.hospital.appointments.values():
            if visit["patient_id"] == self.patient and visit["status"] in ("booked", "completed"):
                visit["status"] = "cancelled"
                self.hospital.set_slot(visit["slot_id"], "open")
        self.db.execute("UPDATE calls SET closed_at=closed_at-interval '1 hour' WHERE closed_at IS NOT NULL")

    def ask_now(self, number):
        self.sent.clear()
        answer = self.client.post(f"/api/staff/checkins/{number}/ask", auth=self.staff)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json(), self.shown()

    def followup(self):
        return self.client.get("/api/staff/checkins", auth=self.staff).json()["items"][0]


    def test_after_a_visit_worse_reaches_the_desk_and_the_same_doctor_is_booked(self):
        visit, number = self.visited()
        self.assertEqual((self.followup()["state"], self.sent), ("waiting", self.sent))
        answer, said = self.ask_now(number)
        self.assertEqual(answer, {"sent": True, "why": None})
        doctor = self.hospital.view(visit)["doctor"]
        for words in ("Dear Asha", "Nivara Hospital", doctor, "How are you feeling", "call 112", "send STOP", "Worse"):
            self.assertIn(words, " ".join(said))
        for private in ("Verma", "1985", self.phone, self.hospital.view(visit)["department"]):
            self.assertNotIn(private, " ".join(said))
        self.assertEqual({m["chatId"] for m in self.sent}, {f"91{self.phone}@c.us"})
        self.assertEqual(self.client.post(f"/api/staff/checkins/{number}/ask", auth=self.staff).status_code, 409)    # asked once
        self.assertFalse(self.followup()["attention"])
        said = " ".join(self.tap("Worse"))
        for words in ("Our staff have been told", "call 112 now", "Book a follow-up", "Talk to staff"):
            self.assertIn(words, said)
        row = self.followup()
        self.assertEqual((row["state"], row["needs"], row["attention"], row["name"]), ("worse", "worse", True, "Asha Verma"))
        self.assertNotIn(self.phone, str(row))
        self.assertIn("are free", " ".join(self.tap("Book a follow-up")))
        times = next(m for m in self.sent if "poll" in m)["poll"]["options"]
        self.assertEqual((len(times), "Other times" in times[-1]), (7, True))
        before = len(self.hospital.appointments)
        sure = " ".join(self.tap(times[0]))
        self.assertIn("Book this visit for Asha?", sure)
        self.assertEqual(len(self.hospital.appointments), before)            # a time is not yet a yes
        question = next(m for m in self.sent if "poll" in m)
        booked = " ".join(self.tap("Yes, book it"))
        self.assertIn("visit is booked", booked)
        self.assertNotIn(self.hospital.view(visit)["department"], booked)
        new = self.hospital.appointments[max(self.hospital.appointments)]
        self.assertEqual((len(self.hospital.appointments), new["patient_id"], new["visit_type"], self.hospital.view(new["id"])["doctor"]),
                         (before + 1, self.patient, "follow-up", doctor))
        self.assertIn("already have this visit", " ".join(self.tap("Yes, book it", poll=question)))
        self.assertEqual(len(self.hospital.appointments), before + 1)
        self.assertEqual(self.followup()["bookedFor"], self.hospital.view(new["id"])["starts"])
        self.assertEqual(self.carry(), [])                                   # they know about it already
        self.assertEqual(self.client.post(f"/api/staff/checkins/{number}/take", auth=self.staff).status_code, 200)
        self.assertEqual(self.followup()["phone"], self.phone)
        self.assertEqual(self.client.post(f"/api/staff/checkins/{number}/done", auth=self.staff).status_code, 200)
        self.assertEqual((self.followup()["attention"], self.followup()["phone"] == self.phone), (False, False))

    def test_better_needs_nobody_and_no_does_not_book(self):
        _, number = self.visited()
        self.ask_now(number)
        self.assertIn("glad to hear", " ".join(self.tap("Better")))
        self.assertEqual((self.followup()["state"], self.followup()["attention"]), ("better", False))
        self.tap("Book a follow-up")
        self.tap("1. ")
        before = len(self.hospital.appointments)
        self.assertIn("Nothing was booked", " ".join(self.waha("no")))
        self.assertEqual(len(self.hospital.appointments), before)
        self.assertIn("will call you on this number", " ".join(self.tap("Talk to staff")))
        self.assertEqual((self.followup()["needs"], self.followup()["attention"]), ("staff", True))

    def test_their_own_words_are_screened_first_then_understood(self):
        _, number = self.visited()
        self.ask_now(number)
        self.assertIn("call 112 now", " ".join(self.waha("I have severe chest pain and cannot breathe")))
        self.assertEqual((self.followup()["state"], self.followup()["needs"]), ("urgent", "urgent"))
        self.model.assert_not_called()                                       # the rules alone
        self.client.post(f"/api/staff/checkins/{number}/done", auth=self.staff)
        self.assertFalse(self.followup()["attention"])
        self.intent.return_value = "clinical"
        self.model.return_value = ("better", False, "visit")
        day = min(s["starts"] for s in self.hospital.slots.values() if s["doctor_id"] == 1 and s["status"] == "open"
                  and s["starts"].date() > datetime.now().date())
        said = " ".join(self.waha(f"I'm feeling better but still have some pain, can I meet the same doctor on {day:%d %B}?"))
        self.assertIn("staff have your message", said)
        times = next(m for m in self.sent if "poll" in m)["poll"]["options"][:-1]
        self.assertTrue(times and all(whatsapp.when(day, "en").split(",")[0] in t for t in times), times)
        row = self.followup()
        self.assertEqual((row["state"], row["needs"], row["attention"]), ("better", "concern", True))
        self.assertIn("still have some pain", row["said"][-1]["words"])
        self.model.side_effect = httpx.ConnectError("down")                  # nobody can sort it: staff read it
        self.assertIn("staff have your message", " ".join(self.waha("it is a bit strange today")))
        self.model.side_effect, self.model.return_value, self.intent.return_value = None, ("not_said", False, "change"), "other"
        self.assertIn("date of birth", self.waha("I want to cancel my other visit")[0])      # not about this: the usual way
        self.assertNotIn("other visit", str(self.followup()["said"]))

    def test_only_people_we_know_are_asked_and_stop_is_kept(self):
        self.start_waha()
        self.addCleanup(self.tidy)
        visit = self.book()
        stranger = self.client.post(f"/api/staff/desk/visits/{visit}/seen", auth=self.staff).json()
        self.assertEqual((stranger, self.sent), ({"seen": True, "checkin": None}, []))
        _, number = self.visited()
        self.waha("stop")
        answer, said = self.ask_now(number)
        self.assertEqual((answer["sent"], said), (False, []))
        self.assertIn("asked us not to", self.followup()["problem"])
        self.assertEqual(self.client.post(f"/api/staff/checkins/{number}/ask").status_code, 401)

    def test_a_few_days_after_it_goes_by_itself_once(self):
        visit, number = self.visited()
        self.db.execute("DELETE FROM checkins")
        self.db.execute("""INSERT INTO outreach(kind,appointment,reference,patient,patient_name,mrn,language,visit_at,doctor,department,body)
            VALUES ('after-visit',%s,'r',%s,'Asha Verma',%s,'en',now(),'Dr','x','x')""", (visit, self.patient, self.hospital.patients[self.patient]["mrn"]))
        def look():
            self.sent.clear()
            checkins.last["look"] = 0.0
            while checkins.step():
                pass
            return self.shown()
        checkins.last["look"] = 0.0
        with patch.object(checkins.time, "monotonic", return_value=1000.0):
            self.assertEqual(look(), [])                                     # not before its day
            self.assertEqual(self.followup()["state"], "waiting")
            self.assertEqual(self.db.execute("""SELECT (due_at AT TIME ZONE 'Asia/Kolkata')::date-(now() AT TIME ZONE 'Asia/Kolkata')::date,
                extract(hour FROM due_at AT TIME ZONE 'Asia/Kolkata')::int FROM checkins""").fetchone(), (3, 10))
            self.db.execute("UPDATE checkins SET due_at=now()")
            self.db.execute("UPDATE outreach_rules SET paused=true WHERE kind='after-visit'")
            self.assertEqual(look(), [])
            self.db.execute("UPDATE outreach_rules SET paused=false")
            self.hospital.timeout_after_write = False
            self.assertIn("How are you feeling", " ".join(look()))
            self.assertEqual(look(), [])                                     # no answer: never asked again

    def test_a_follow_up_time_somebody_took_and_a_lost_answer(self):
        _, number = self.visited()
        self.ask_now(number)
        self.tap("same")
        self.tap("Book a follow-up")
        self.tap("1. ")
        question = next(m for m in self.sent if "poll" in m)
        slot = int(self.db.execute("SELECT choices->>'yes' FROM whatsapp_people").fetchone()[0].split(":")[2])
        self.hospital.set_slot(slot, "booked")
        self.assertIn("just taken that time", " ".join(self.tap("Yes, book it", poll=question)))
        self.tap("1. ")
        before = len(self.hospital.appointments)
        self.hospital.timeout_after_write = True
        self.assertIn("visit is booked", " ".join(self.tap("Yes, book it")))
        self.assertEqual(len(self.hospital.appointments), before + 1)

    def test_a_check_in_in_hindi(self):
        _, number = self.visited("hi-IN")
        self.waha("Hindi")
        self.assertIn("तबीयत कैसी है", " ".join(self.ask_now(number)[1]))
        self.assertIn("112", " ".join(self.tap("खराब")))
        self.assertIn("समय खाली हैं", " ".join(self.tap("फिर दिखाना है")))
        self.tap("1. ")
        self.assertIn("बुक हो गई है", " ".join(self.waha("हाँ")))

    # ---------------------------------------------------------------- their language

    def test_messages_start_in_english_and_one_tap_turns_them_all_to_hindi(self):
        visit, number = self.visited("hi-IN")
        said = " ".join(self.ask_now(number)[1])
        self.assertIn("How are you feeling", said)
        self.assertIn("हिंदी में पढ़ें", said)
        self.assertEqual(self.followup()["language"], "en")
        question = next(m for m in self.sent if "poll" in m)
        said = " ".join(self.tap("हिंदी में पढ़ें"))
        for words in ("अब से हम आपको हिंदी में", "तबीयत कैसी है", "और खराब"):
            self.assertIn(words, said)
        self.assertNotIn("Read in English", said)
        self.assertEqual(self.followup()["language"], "hi")
        self.assertIn("112", " ".join(self.tap("और खराब")))                   # the translated message can be answered
        self.assertEqual(self.followup()["state"], "worse")
        self.hospital.move(self.book(), next(s["id"] for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1), datetime.now())
        said = " ".join(self.carry())
        self.assertIn("आपकी विज़िट पक्की है", said)                               # and so is everything later
        self.assertNotIn("Read in English", said)
        said = " ".join(self.waha("english"))
        self.assertIn("write to you in English from now on", said)
        self.assertIn("English", " ".join(self.shown()))
        self.assertIn("अब से", " ".join(self.tap("हिंदी", poll=question)))          # an earlier offer still works
        self.assertEqual(self.db.execute("SELECT language,language_set,again FROM whatsapp_people WHERE phone=%s", ("91" + self.phone,)).fetchall(), [("hi", True, None)])

    def test_a_language_is_offered_until_chosen_and_an_old_message_is_not_repeated(self):
        visit = self.book()
        self.start_waha()
        self.addCleanup(self.tidy)
        self.called(visit=visit)
        self.assertIn("हिंदी में पढ़ें", " ".join(self.carry()))
        self.db.execute("UPDATE whatsapp_people SET again=jsonb_set(again,'{at}','1')")
        self.assertEqual(self.tap("हिंदी में पढ़ें"), [whatsapp.T["hi"]["switched"]])

    # ---------------------------------------------------------------- reports, and being seen again

    def look_out(self, hour=11):
        """What goes out by itself about care."""
        self.sent.clear()
        with patch("outreach.now", return_value=datetime.now().replace(hour=hour)), patch.object(checkins.time, "monotonic", return_value=1000.0):
            for _ in range(2):      # the first look notes what is new, due at the pretended hour; the real clock may be earlier
                checkins.last.update(look=0.0, care=0.0)
                self.db.execute("UPDATE checkins SET due_at=now()-interval '1 minute' WHERE state='waiting' AND kind<>'feeling' AND due_at<now()+interval '1 day'")
                while checkins.step():
                    pass
        return self.shown()

    def care_item(self, kind):
        return next(i for i in self.client.get("/api/staff/checkins", auth=self.staff).json()["items"] if i["kind"] == kind)

    def test_a_ready_report_is_told_once_without_its_name_or_result_and_can_be_discussed(self):
        visit, _ = self.visited()
        path = f"/api/staff/desk/visits/{visit}/lab"
        self.assertEqual(self.client.post(path, json={"test": "Lipid profile", "ready": False}).status_code, 401)
        self.assertEqual(self.client.post(path, json={"test": "Lipid profile", "ready": False}, auth=self.staff).status_code, 200)
        self.assertEqual(self.look_out(), [])
        self.client.post(path, json={"test": "Lipid profile", "ready": True}, auth=self.staff)
        self.assertEqual(self.look_out(hour=22), [])                         # not at night
        said = " ".join(self.look_out())
        for words in ("Dear Asha", "Your lab report is ready", "result is not shown", "Book a visit", "Talk to staff", "हिंदी में पढ़ें", "112"):
            self.assertIn(words, said)
        self.assertNotIn("Lipid", said)                                      # they have not given the date of birth
        self.assertNotIn("Verma", said)
        question = next(m for m in self.sent if "poll" in m)
        self.assertEqual(self.look_out(), [])
        self.assertEqual((self.care_item("report")["state"], self.care_item("report")["label"]), ("asked", "Lipid profile"))
        self.assertIn("are free", " ".join(self.tap("Book a visit", poll=question)))
        self.tap("1. ")
        self.assertIn("visit is booked", " ".join(self.tap("Yes, book it")))
        self.assertTrue(self.care_item("report")["bookedFor"])

    def test_the_test_is_named_to_someone_who_gave_the_date_of_birth(self):
        visit, _ = self.visited()
        self.waha("Hi reception")
        self.waha("02/04/1985")
        self.client.post(f"/api/staff/desk/visits/{visit}/lab", json={"test": "Lipid profile", "ready": True}, auth=self.staff)
        self.assertIn("Lipid profile", " ".join(self.look_out()))
        self.assertIn("Lipid profile (हिंदी)", " ".join(self.tap("हिंदी में पढ़ें")))

    def test_someone_asked_to_come_back_is_reminded_with_times_near_the_date(self):
        visit, _ = self.visited()
        days = sorted({s["starts"].date() for s in self.hospital.slots.values() if s["doctor_id"] == 1 and s["status"] == "open" and s["starts"].date() > date.today() + timedelta(days=1)})
        due = days[-1]
        made = self.client.post(f"/api/staff/desk/visits/{visit}/recalls", json={"kind": "return", "topic": "visit", "due": due.isoformat()}, auth=self.staff)
        self.assertEqual(made.status_code, 200, made.text)
        checkins.last.update(look=0.0, care=0.0)
        checkins.step()
        self.assertEqual(self.db.execute("""SELECT (care_on-(due_at AT TIME ZONE 'Asia/Kolkata')::date), extract(hour FROM due_at AT TIME ZONE 'Asia/Kolkata')::int
            FROM checkins WHERE kind='return'""").fetchone(), (3, 10))
        self.db.execute("UPDATE checkins SET due_at=now() WHERE kind='return'")
        self.db.execute("UPDATE outreach_rules SET paused=true WHERE kind='return'")
        self.assertEqual(self.look_out(), [])                                # switched off in Settings
        self.db.execute("UPDATE outreach_rules SET paused=false")
        said = " ".join(self.look_out())
        for words in ("asked to see you again around", f"{due.day} {due:%b}", "Talk to staff"):
            self.assertIn(words, said)
        first = next(m for m in self.sent if "poll" in m)["poll"]["options"][0]
        wanted = {f"{d:%a} {d.day} {d:%b}" for d in days if d >= due - checkins.NEAR}
        self.assertTrue(any(day in first for day in wanted), (first, wanted))
        self.tap(first)
        self.assertIn("visit is booked", " ".join(self.tap("Yes, book it")))
        self.assertEqual(self.look_out(), [])

    def test_nobody_with_a_visit_or_a_cancelled_reminder_is_reminded(self):
        visit, _ = self.visited()
        soon = (date.today() + timedelta(days=2)).isoformat()
        add = lambda kind, topic: self.client.post(f"/api/staff/desk/visits/{visit}/recalls", json={"kind": kind, "topic": topic, "due": soon}, auth=self.staff).json()
        number = add("vaccine", "mmr")["id"].partition("-")[2]
        checkins.last.update(look=0.0, care=0.0)
        with patch("outreach.now", return_value=datetime.now().replace(hour=23)):
            checkins.step()
        self.assertEqual(self.client.post(f"/api/staff/desk/recalls/{number}/cancel", auth=self.staff).status_code, 200)
        self.assertEqual(self.look_out(), [])
        self.assertEqual(self.db.execute("SELECT state FROM checkins WHERE kind='vaccine'").fetchone()[0], "skipped")
        self.book()
        add("long-term", "diabetes")
        self.assertEqual(self.look_out(), [])
        self.assertIn("already have a visit", self.care_item("long-term")["problem"])

    def test_a_check_up_and_a_vaccination_name_no_condition_and_stop_is_kept(self):
        visit, _ = self.visited()
        soon = date.today() + timedelta(days=2)
        self.hospital.due_again(visit, "long-term", soon, "Diabetes check-up")
        self.hospital.due_again(visit, "vaccine", soon, "MMR vaccine")
        said = " ".join(self.look_out())
        for words in ("regular check-up is due", "vaccination is due for Asha"):
            self.assertIn(words, said)
        for words in ("Diabetes", "MMR"):
            self.assertNotIn(words, said)
        self.assertIn("will call you on this number", " ".join(self.tap("Talk to staff")))
        self.assertEqual(len([i for i in self.client.get("/api/staff/checkins", auth=self.staff).json()["items"] if i["attention"]]), 1)
        self.waha("stop")
        self.hospital.due_again(visit, "report", date.today(), "Lipid profile")
        self.assertEqual(self.look_out(), [])

    def test_words_after_a_reminder_are_screened_and_say_nothing_about_a_feeling(self):
        visit, _ = self.visited()
        self.hospital.due_again(visit, "report", date.today(), "Lipid profile")
        self.look_out()
        self.model.return_value = ("better", True, "nothing")
        self.waha("I am better but what does the report say")
        self.assertEqual((self.care_item("report")["state"], self.care_item("report")["needs"]), ("wrote", "concern"))
        self.assertIn("call 112 now", " ".join(self.waha("I have severe chest pain and cannot breathe")))
        self.assertEqual(self.care_item("report")["needs"], "urgent")

    def test_a_reminder_months_ahead_keeps_the_person_known(self):
        import retention
        visit, _ = self.visited()
        self.hospital.due_again(visit, "long-term", date.today() + timedelta(days=90), "Diabetes check-up")
        self.look_out()
        for column, table in (("heard_at", "whatsapp_people"), ("created_at", "whatsapp_follows"), ("created_at", "checkins")):
            self.db.execute(f"UPDATE {table} SET {column}=now()-interval '60 days'")
        retention.sweep(self.db)
        self.assertEqual(self.db.execute("SELECT (SELECT count(*) FROM whatsapp_follows),(SELECT count(*) FROM checkins)").fetchone(), (1, 2))
        self.db.execute("DELETE FROM checkins")
        retention.sweep(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM whatsapp_follows").fetchone()[0], 0)

    def test_the_words_of_a_check_in_say_the_same_in_both_languages(self):
        self.assertEqual(set(checkins.T["en"]), set(checkins.T["hi"]))
        for lang, words in checkins.T.items():
            for key, said in words.items():
                self.assertEqual(set(re.findall(r"{\w+}", said)), set(re.findall(r"{\w+}", checkins.T["en"][key])), key)
                if key.startswith("b_"):
                    self.assertLessEqual(len(said), 20, (lang, key))
                if key in ("ask", *outreach.CARE, *checkins.FEELS, "concern", "desk", "urgent", "late"):
                    self.assertIn("112", said, (lang, key))

    # ---------------------------------------------------------------- the desk's messages (visit_messages.py)

    def note(self, visit, kind, patient=None):
        """A message of the desk that the hospital system has already taken."""
        who, starts = patient or self.patient, self.hospital.view(visit)["starts"]
        self.hospital.messages.append({"patient_id": who, "kind": outreach.HOSPITAL_KIND[kind], "body": "x", "status": "queued"})
        return self.db.execute("""INSERT INTO outreach(kind,appointment,reference,patient,patient_name,mrn,language,visit_at,doctor,department,body,
                status,decided_at,hospital_message) VALUES (%s,%s,'r',%s,'Asha Verma',%s,'en',%s,'Dr','x','x','sent',now(),%s) RETURNING id""",
            (kind, visit, who, self.hospital.patients[who]["mrn"], starts, len(self.hospital.messages))).fetchone()[0]

    def go(self, hour=10):
        self.sent.clear()
        visit_messages.last["look"] = 0.0
        at = datetime.now().replace(hour=hour, minute=0)
        with patch("outreach.now", return_value=at), patch.object(visit_messages.time, "monotonic", return_value=1000.0):
            while visit_messages.step():
                pass
        return self.shown()

    def result(self, number):
        return self.db.execute("SELECT whatsapp FROM outreach WHERE id=%s", (number,)).fetchone()[0]

    def test_a_reminder_goes_to_whatsapp_once_and_not_at_night(self):
        self.start_waha()
        self.addCleanup(self.tidy)
        visit = self.book()
        number = self.note(visit, "reminder")
        self.assertEqual((self.go(), self.result(number)), ([], None))              # nobody we know on WhatsApp
        self.called(visit=visit)
        self.carry()
        self.assertEqual(self.go(hour=22), [])
        self.assertEqual(self.go(hour=7), [])
        said = " ".join(self.go())
        for words in ("Your visit is tomorrow at", "For Asha", self.hospital.view(visit)["doctor"], "Change or cancel"):
            self.assertIn(words, said)
        for private in (self.hospital.view(visit)["department"], "Verma"):
            self.assertNotIn(private, said)
        self.assertEqual({m["chatId"] for m in self.sent}, {f"91{self.phone}@c.us"})
        self.assertEqual((self.result(number), self.go()), ("sent", []))
        listed = self.client.get("/api/staff/desk/messages", auth=self.staff).json()
        self.assertTrue(next(m for m in listed if m["kind"] == "reminder")["whatsapp"])

    def test_a_reminder_for_a_visit_that_changed_or_after_stop_stays_away(self):
        self.start_waha()
        self.addCleanup(self.tidy)
        visit = self.book()
        self.called(visit=visit)
        self.carry()
        number = self.note(visit, "reminder")
        self.hospital.cancel(visit, datetime.now())
        self.assertEqual((self.go(), self.result(number)), ([], "The visit has changed since"))
        other = self.note(self.book(), "reminder")
        self.waha("stop")
        self.assertEqual((self.go(), self.result(other)), ([], None))

    def test_a_missed_visit_is_told_and_an_after_visit_message_is_left_to_the_check_in(self):
        self.start_waha()
        self.addCleanup(self.tidy)
        visit = self.book()
        self.called(visit=visit)
        self.carry()
        self.hospital.appointments[visit]["status"] = "no-show"
        missed, after = self.note(visit, "missed-visit"), self.note(visit, "after-visit")
        said = self.go()
        self.assertEqual(len(said), 2)                                       # the message, and the choice of a language
        self.assertIn("We missed you today", said[0])
        self.assertEqual((self.result(missed), self.result(after)), ("sent", None))
        self.db.execute("UPDATE outreach SET whatsapp=NULL, decided_at=now()-interval '13 hours'")
        self.assertEqual(self.go(), [])

    def test_the_messages_page_says_what_reached_whatsapp(self):
        self.start_waha()
        self.addCleanup(self.tidy)
        visit = self.book()
        self.hospital.messages.append({"patient_id": self.patient, "kind": "confirmation", "body": "x", "status": "queued"})
        def confirmed():
            return next(m for m in self.client.get("/api/staff/desk/messages", params={"patient": self.patient}, auth=self.staff).json()
                        if m["kind"] == "confirmation")["whatsapp"]
        self.assertFalse(confirmed())
        self.called(visit=visit)
        self.carry()
        self.assertTrue(confirmed())
        self.assertEqual(set(visit_messages.T["en"]), set(visit_messages.T["hi"]))
