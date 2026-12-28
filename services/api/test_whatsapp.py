"""WhatsApp for patients (whatsapp.py) against a stand-in for WhatsApp and for the hospital. Nothing is really sent."""
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx

import hospital_link
import whatsapp
from test_hospital_link import ConnectedCase

SETTINGS = {"WHATSAPP_TOKEN": "wa-token", "WHATSAPP_PHONE_ID": "1055", "WHATSAPP_APP_SECRET": "wa-secret", "WHATSAPP_VERIFY_TOKEN": "wa-verify",
            "HOSPITAL_NAME": "Nivara Hospital"}


class WhatsAppTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.hospital.failures.clear()
        self.db.execute("TRUNCATE whatsapp_people, whatsapp_follows, whatsapp_calls, whatsapp_quiet, whatsapp_watches, whatsapp_inbox, rate_counters, day_requests CASCADE")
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
        for _ in range(4):
            whatsapp.tell_next()
        return self.shown()

    def test_a_call_is_confirmed_by_itself_and_every_change_follows(self):
        self.start_waha()
        old, visit = self.book(), self.book()
        call = self.called(visit=visit, end=False)
        self.assertEqual(self.carry(), [])                                  # still talking
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (call,))
        said, poll = self.carry()
        for words in ("Nivara Hospital reception", "visit is confirmed", "For Asha", f"APT-{visit}", "Send STOP"):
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
        self.assertIn("रद्द हो गई", self.carry()[0])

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
        for words in ("Nivara Hospital reception", "call 112 now", "Send STOP"):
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
