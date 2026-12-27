"""A caller whose call dropped picks up where they left off when they call back from the same browser soon after."""
from uuid import uuid4

import audit
import hospital_desk
from test_hospital_link import SERVICE, ConnectedCase


class CallBackTests(ConnectedCase):
    def call_from(self, device):
        made = self.client.post("/api/calls", json={"language": "en-IN", "device": device})
        self.assertEqual(made.status_code, 200, made.text)
        body = made.json()
        self.call = body["call"]
        return body

    def opening(self):
        return self.client.get(f"/internal/calls/{self.call}/transfer", headers=SERVICE).json()

    def dropped(self, device, purpose="book", identified=True, minutes_ago=2):
        """A call from this browser that ended part way through."""
        body = self.call_from(device)
        patient = self.hospital.register("Asha Verma", "1985-04-02", "98" + str(uuid4().int)[:8]) if identified else None
        self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,patient,name,request)
            VALUES (%s,'done',%s,%s,%s,%s)""", (self.call, purpose, patient, "Asha Verma" if identified else None,
                                                 "move my appointment" if purpose == "reschedule" else None))
        self.db.execute("UPDATE calls SET his_patient=%s, slots_asked=true WHERE id=%s", (patient, self.call))
        self.client.post(f"/api/calls/{self.call}/end", json={"secret": body["close_secret"]}).raise_for_status()
        self.db.execute("UPDATE calls SET closed_at=now()-make_interval(mins=>%s) WHERE id=%s", (minutes_ago, self.call))
        return self.call, patient

    def test_a_first_call_hears_what_the_receptionist_can_do_and_a_later_one_does_not(self):
        device = str(uuid4())
        self.call_from(device)
        self.assertEqual((self.opening()["firstTime"], self.opening()["welcome"]), (True, None))
        self.call_from(device)
        self.assertEqual((self.opening()["firstTime"], self.opening()["welcome"]), (False, None))
        self.call_from("")  # no browser id (the phone line): the usual greeting
        self.assertEqual(self.opening()["firstTime"], False)

    def test_a_dropped_booking_carries_on_with_a_yes(self):
        device = str(uuid4())
        earlier, patient = self.dropped(device)
        self.call_from(device)
        welcome = self.opening()["welcome"]
        self.assertNotIn("Asha", welcome)
        self.assertIn("start fresh", welcome)
        self.assertEqual(self.db.execute("SELECT resumed_from::text, his_patient FROM calls WHERE id=%s", (self.call,)).fetchone(),
                         (earlier, None))
        self.assertTrue(self.db.execute("SELECT 1 FROM call_events WHERE call_id=%s AND kind='call.resumed'", (self.call,)).fetchone())
        reply = self.turn("yes please")
        self.assertEqual(reply, hospital_desk.ASK_PHONE)
        self.assertFalse(self.db.execute("SELECT resume_pending FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_saying_no_starts_afresh_and_forgets_who_called(self):
        device = str(uuid4())
        self.dropped(device)
        self.call_from(device)
        self.assertEqual(self.turn("no"), "No problem. How can I help you today?")
        self.assertEqual(self.db.execute("SELECT his_patient, resume_pending, slots_asked FROM calls WHERE id=%s",
                                         (self.call,)).fetchone(), (None, False, False))
        self.assertIsNone(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone())

    def test_a_change_asks_for_the_mobile_number_again(self):
        device = str(uuid4())
        self.dropped(device, purpose="reschedule")
        self.call_from(device)
        self.assertEqual(self.opening()["welcome"],
                         "Welcome back. Shall we continue the previous request, or start fresh?")
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(self.turn("yes"), hospital_desk.ASK_PHONE)
        self.assertEqual(self.db.execute("SELECT purpose, request FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone(),
                         ("reschedule", None))

    def test_a_finished_or_old_call_is_not_carried_on(self):
        device = str(uuid4())
        earlier, _ = self.dropped(device)
        audit.record(self.db, earlier, "booking.succeeded", operation="book", slot="2026-12-18T09:30:00", ref="APT-1")
        # Booked five minutes before the call ended: the caller heard the end, so there is nothing to tell them.
        self.db.execute("UPDATE call_events SET at=now()-interval '7 minutes' WHERE call_id=%s AND kind='booking.succeeded'", (earlier,))
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])
        other = str(uuid4())
        self.dropped(other, minutes_ago=40)
        self.call_from(other)
        self.assertIsNone(self.opening()["welcome"])

    def test_a_completed_action_is_not_disclosed_on_a_shared_device(self):
        device = str(uuid4())
        earlier, _ = self.dropped(device)
        audit.record(self.db, earlier, "booking.succeeded", operation="book", slot="2026-12-21T10:30:00", ref="APT-2")
        self.db.execute("UPDATE call_events SET at=now()-interval '2 minutes 20 seconds' WHERE call_id=%s AND kind='booking.succeeded'", (earlier,))
        self.call_from(device)
        welcome = self.opening()["welcome"]
        self.assertIn("ask staff to check", welcome)
        self.assertNotIn("10:30", welcome)
        self.assertNotIn("Asha", welcome)
        self.assertFalse(self.db.execute("SELECT resume_pending FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_a_call_still_connected_is_not_a_dropped_call(self):
        """Two tabs, or a second line from the same phone: the first call is live, so nothing carries over."""
        device = str(uuid4())
        live = self.call_from(device)["call"]
        self.db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose) VALUES (%s,'done','book')", (live,))
        self.db.execute("UPDATE calls SET slots_asked=true, opened_at=now()-interval '5 minutes' WHERE id=%s", (live,))
        # No recent events: quiet is not disconnected.
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])

    def test_browser_cannot_impersonate_bridge(self):
        self.assertEqual(self.client.post("/api/calls", json={"channel":"phone","caller":"9876543210"}).status_code,403)
        import resume
        self.assertNotEqual(resume.caller_key("web","tel:9876543210"),resume.caller_key("phone",number="9876543210"))

    def phone_call(self, number):
        made = self.client.post("/api/calls", headers=SERVICE, json={"language": "en-IN", "channel": "phone", "caller": number})
        self.assertEqual(made.status_code, 200, made.text)
        body = made.json()
        self.call = body["call"]
        return body

    def test_the_phone_line_remembers_the_number_and_never_says_the_name(self):
        number = "+91 98" + str(uuid4().int)[:8]
        body = self.phone_call(number)
        earlier = self.call
        patient = self.hospital.register("Asha Verma", "1985-04-02", number[-10:])
        self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,patient,name) VALUES (%s,'done','book',%s,'Asha Verma')""",
                        (earlier, None))
        self.db.execute("UPDATE calls SET his_patient=%s, slots_asked=true WHERE id=%s", (patient, earlier))
        self.client.post(f"/api/calls/{earlier}/end", json={"secret": body["close_secret"]}).raise_for_status()
        self.phone_call("0" + number[-10:])  # the same number, written another way
        welcome = self.opening()["welcome"]
        self.assertIn("start fresh", welcome)
        self.assertEqual(self.db.execute("SELECT resumed_from::text FROM calls WHERE id=%s", (self.call,)).fetchone()[0], earlier)
        self.phone_call("+91 97" + str(uuid4().int)[:8])  # another number: a new caller
        self.assertIsNone(self.opening()["welcome"])
        self.phone_call("")  # no number from the network: nothing to go on
        self.assertIsNone(self.opening()["welcome"])

    def hung_up_waiting(self, device, reason="Caller requested staff", urgent=False):
        """A call that asked for staff and ended before anyone joined, with an open call-back request."""
        body = self.call_from(device)
        earlier = self.call
        self.db.execute("INSERT INTO handoffs(call_id,reason,summary) VALUES (%s,%s,'Caller was asking about a bill.')", (earlier, reason))
        if urgent:
            self.db.execute("UPDATE handoffs SET triage_at=now() WHERE call_id=%s", (earlier,))
        request = self.db.execute("""INSERT INTO callback_requests(call_id, source, phone, language, reason, urgent)
            VALUES (%s,'queue','9876543210','en-IN','',%s) RETURNING id""", (earlier, urgent)).fetchone()[0]
        self.client.post(f"/api/calls/{earlier}/end", json={"secret": body["close_secret"]}).raise_for_status()
        return earlier, request

    def test_after_a_request_that_was_not_urgent_the_next_call_starts_normally(self):
        """The owner's call of 27 December: a number that was not heard sent the next two calls to staff, in silence."""
        for reason in ("Patient verification failed", "Clinical question for staff", "Caller requested staff"):
            with self.subTest(reason):
                device = str(uuid4())
                earlier, request = self.hung_up_waiting(device, reason=reason)
                self.call_from(device)
                self.assertIsNone(self.opening()["welcome"])
                self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
                self.assertTrue(self.turn("I need an eye appointment"))
                self.assertIsNone(self.db.execute("SELECT resolved_at FROM handoffs WHERE call_id=%s", (earlier,)).fetchone()[0])
                self.assertEqual(self.db.execute("SELECT state FROM callback_requests WHERE id=%s", (request,)).fetchone()[0], "queued")

    def test_a_question_that_staff_marked_urgent_stays_urgent(self):
        device = str(uuid4())
        self.hung_up_waiting(device, reason="Clinical question for staff", urgent=True)
        self.call_from(device)
        self.assertIn("112", self.opening()["welcome"])

    def test_a_caller_who_hung_up_before_an_uncertain_safety_check_was_answered_goes_back_to_staff(self):
        device = str(uuid4())
        earlier, request = self.hung_up_waiting(device, reason="Safety screening unavailable")
        self.assertIsNotNone(self.db.execute("SELECT ended_at FROM handoffs WHERE call_id=%s", (earlier,)).fetchone()[0])
        self.call_from(device)
        self.assertIn("asked hospital staff", self.opening()["welcome"])
        self.assertNotIn("last call", self.opening()["welcome"])
        reason, summary = self.db.execute("SELECT reason, summary FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(reason, "Safety screening unavailable")
        self.assertIn("Verify identity", summary)
        self.assertEqual(self.db.execute("SELECT resolved_by, resolution FROM handoffs WHERE call_id=%s", (earlier,)).fetchone(),
                         (None, None))
        self.assertEqual(self.db.execute("SELECT state, outcome, phone FROM callback_requests WHERE id=%s", (request,)).fetchone(),
                         ("queued", None, "9876543210"))
        # A third call does not go to staff again: a linked call is already active.
        self.call_from(device)
        self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_urgent_stays_urgent_with_112(self):
        device = str(uuid4())
        self.hung_up_waiting(device, reason="Urgency or distress", urgent=True)
        self.call_from(device)
        welcome = self.opening()["welcome"]
        self.assertIn("urgent help", welcome)
        self.assertIn("112", welcome)
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "Urgency or distress")

    def test_staff_who_already_answered_are_not_asked_again(self):
        device = str(uuid4())
        earlier, _ = self.hung_up_waiting(device, reason="Urgency or distress", urgent=True)
        self.db.execute("UPDATE handoffs SET confirmed_at=now(),joined_at=now()-interval '1 minute' WHERE call_id=%s", (earlier,))
        self.call_from(device)
        self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_hindi_call_backs(self):
        device = str(uuid4())
        self.hung_up_waiting(device, reason="Urgency or distress", urgent=True)
        made = self.client.post("/api/calls", json={"language": "hi-IN", "device": device}).json()
        self.call = made["call"]
        self.assertIn("स्टाफ", self.opening()["welcome"])

    def close(self, admission):
        self.client.post(f"/api/calls/{admission['call']}/end",
                         json={"secret":admission["close_secret"]}).raise_for_status()

    def interrupted_booking(self, device):
        body = self.call_from(device)
        number = "98" + str(uuid4().int)[:8]
        patient = self.hospital.register("Asha Verma","1985-04-02",number)
        self.assertIn("mobile", self.turn("Book an appointment with Dr Rao tomorrow morning"))
        self.assertIn("Is that right", self.turn(number))
        self.assertIn("birth", self.turn("yes"))
        self.assertIn("confirm", self.turn("2 April 1985"))
        self.assertTrue(self.offered())
        self.close(body)
        return body["call"], number, patient

    def test_reverify_after_two_drops_and_reprice_offer(self):
        device = str(uuid4())
        source, phone, patient = self.interrupted_booking(device)
        second = self.call_from(device)
        self.assertIn("start fresh", self.turn("Hello"))
        self.assertIn("start fresh", self.turn("My call got disconnected"))
        self.assertEqual(self.turn("continue please"),hospital_desk.ASK_PHONE)
        self.assertIn("last 5 digits",self.turn(phone[:5]))
        self.close(second)
        self.call_from(device)
        self.assertIn("start fresh",self.opening()["welcome"])
        self.assertEqual(self.turn("pick up where we left off"),hospital_desk.ASK_PHONE)
        self.assertEqual(self.db.execute("""SELECT resumed_from::text,his_patient,doctor_choice,period,
            offered,preferred_date FROM calls WHERE id=%s""",(self.call,)).fetchone(),
            (source,None,None,"any",None,None))
        self.turn(phone)
        self.turn("yes")
        self.assertIn("verification",self.turn("Actually make that afternoon"))
        reply = self.turn("2 April 1985")
        self.assertIn("Dr Anil Rao",reply)
        self.assertEqual(self.db.execute("SELECT his_patient,period,doctor_choice FROM calls WHERE id=%s",
                                         (self.call,)).fetchone(),(patient,"afternoon","named"))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        key = uuid4()
        booked = self.turn("yes confirm",key)
        self.assertIn("confirmed",booked)
        self.assertEqual(self.turn("yes confirm",key),booked)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",
                                         (self.call,)).fetchone()[0],1)

    def test_shared_device_wrong_patient_gets_no_earlier_preferences(self):
        device = str(uuid4())
        self.interrupted_booking(device)
        phone = "97" + str(uuid4().int)[:8]
        self.hospital.register("Maya Singh","1980-01-15",phone)
        self.call_from(device)
        self.turn("continue")
        self.turn(phone)
        self.turn("yes")
        reply = self.turn("15 January 1980")
        self.assertIn("How can I help", reply)
        self.assertNotIn("Rao",reply)
        self.assertEqual(self.db.execute("SELECT resumed_from,doctor_choice,offered FROM calls WHERE id=%s",
                                        (self.call,)).fetchone(), (None,None,None))

    def test_no_extension_no_competing_resume_no_withdrawn_request(self):
        device = str(uuid4())
        earlier,_ = self.dropped(device)
        second = self.call_from(device)
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])
        self.call = second["call"]
        self.db.execute("UPDATE calls SET closed_at=now()-interval '31 minutes' WHERE id=%s",(earlier,))
        self.assertIn("start again", self.turn("yes"))
        self.assertIsNone(self.db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone())
        device = str(uuid4())
        self.dropped(device)
        body = self.call_from(device)
        self.turn("continue")
        self.turn("never mind")
        self.close(body)
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])

    def test_urgent_return_outranks_later_routine_wait_and_never_describes_the_prior_call(self):
        device = str(uuid4())
        first,_ = self.hung_up_waiting(device, reason="Needs staff assistance", urgent=True)
        self.call_from(device)
        self.assertIn("112", self.opening()["welcome"])
        self.assertNotIn("last call",self.opening()["welcome"])
        self.assertTrue(self.opening()["urgentRecorded"])

    def test_absence_must_be_confirmed_before_recovery_and_a_fresh_offer_requires_review(self):
        import main
        device = str(uuid4())
        first = self.client.post("/api/calls",json={"device":device,"request_id":str(uuid4())}).json()
        self.call = first["call"]
        self.turn("Book with Dr Rao")
        self.db.execute("UPDATE calls SET browser_seen=now()-interval '65 seconds' WHERE id=%s",(self.call,))
        main.reconcile_calls()
        self.assertIsNone(self.db.execute("SELECT closed_at FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        main.reconcile_calls([self.call])
        self.call_from(device)
        self.assertIn("start fresh",self.opening()["welcome"])
        self.turn("continue")
        self.assertTrue(self.opening()["awaiting_digits"])
        self.turn("98765")
        prompt = self.opening()
        self.assertIn("last 5 digits",prompt["welcome"])
        self.assertNotIn("98765",prompt["welcome"])
        self.assertFalse(prompt["cloudAllowed"])
        self.turn("43210")
        self.assertTrue(self.opening()["reviewFirst"])
        self.new_call()
        self.turn("Dr Rao")
        self.assertTrue(self.opening()["reviewFirst"])

    def test_fast_redial_waits_for_closure_then_offers_fresh_verification(self):
        device = str(uuid4())
        first = self.call_from(device)
        self.turn("Book an appointment")
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])
        self.assertIn("cannot safely resume",self.turn("My call dropped"))
        self.close(first)
        self.assertIn("start fresh", self.turn("We got disconnected"))
        self.assertEqual(self.turn("continue"),hospital_desk.ASK_PHONE)
        self.assertEqual(self.turn("hold on"),hospital_desk.WAIT_FOR_DIGITS)
        self.assertIn("stopped", self.turn("never mind"))
        self.assertEqual(self.db.execute("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(),("done",None))

    def test_a_different_browser_is_a_new_caller(self):
        self.dropped(str(uuid4()))
        self.call_from(str(uuid4()))
        self.assertEqual((self.opening()["firstTime"], self.opening()["welcome"]), (True, None))


if __name__ == "__main__":
    import unittest
    unittest.main()
