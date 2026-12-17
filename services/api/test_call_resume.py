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
        self.assertTrue(welcome.startswith("Welcome back, Asha. Your last call ended before we finished booking "), welcome)
        self.assertTrue(welcome.endswith("Shall we carry on?"))
        self.assertEqual(self.db.execute("SELECT resumed_from::text, his_patient FROM calls WHERE id=%s", (self.call,)).fetchone(),
                         (earlier, patient))
        self.assertTrue(self.db.execute("SELECT 1 FROM call_events WHERE call_id=%s AND kind='call.resumed'", (self.call,)).fetchone())
        reply = self.turn("yes please")
        self.assertIsNotNone(self.offered(), reply)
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
                         "Welcome back. Your last call ended before we finished changing your appointment. Shall we carry on?")
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(self.turn("yes"), hospital_desk.ASK_PHONE)
        self.assertEqual(self.db.execute("SELECT purpose, request FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone(),
                         ("reschedule", "move my appointment"))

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

    def test_a_booking_made_just_before_the_line_dropped_is_confirmed_on_the_call_back(self):
        device = str(uuid4())
        earlier, _ = self.dropped(device)
        audit.record(self.db, earlier, "booking.succeeded", operation="book", slot="2026-12-21T10:30:00", ref="APT-2")
        self.db.execute("UPDATE call_events SET at=now()-interval '2 minutes 20 seconds' WHERE call_id=%s AND kind='booking.succeeded'", (earlier,))
        self.call_from(device)
        welcome = self.opening()["welcome"]
        self.assertTrue(welcome.startswith("Welcome back. Your last call ended just after your appointment was booked. It is booked"), welcome)
        self.assertIn("Monday, 21 December at 10:30 AM", welcome)
        self.assertNotIn("Asha", welcome)
        self.assertTrue(welcome.endswith("How else can I help?"))
        self.assertFalse(self.db.execute("SELECT resume_pending FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_a_call_still_connected_is_not_a_dropped_call(self):
        """Two tabs, or a second line from the same phone: the first call is live, so nothing carries over."""
        device = str(uuid4())
        live = self.call_from(device)["call"]
        self.db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose) VALUES (%s,'done','book')", (live,))
        self.db.execute("UPDATE calls SET slots_asked=true, opened_at=now()-interval '5 minutes' WHERE id=%s", (live,))
        audit.record(self.db, live, "turn.received")
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])

    def phone_call(self, number):
        made = self.client.post("/api/calls", json={"language": "en-IN", "channel": "phone", "caller": number})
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
                        (earlier, patient))
        self.db.execute("UPDATE calls SET his_patient=%s, slots_asked=true WHERE id=%s", (patient, earlier))
        self.client.post(f"/api/calls/{earlier}/end", json={"secret": body["close_secret"]}).raise_for_status()
        self.phone_call("0" + number[-10:])  # the same number, written another way
        welcome = self.opening()["welcome"]
        self.assertTrue(welcome.startswith("Welcome back. Your last call ended before we finished booking"), welcome)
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

    def test_a_caller_who_hung_up_waiting_for_staff_goes_straight_back_to_staff(self):
        device = str(uuid4())
        earlier, request = self.hung_up_waiting(device)
        self.assertIsNotNone(self.db.execute("SELECT ended_at FROM handoffs WHERE call_id=%s", (earlier,)).fetchone()[0])
        self.call_from(device)
        self.assertEqual(self.opening()["welcome"], "Welcome back. Your last call ended while you were waiting for a member "
                         "of staff, so I have asked them to join this call now. Please stay on the line.")
        reason, summary = self.db.execute("SELECT reason, summary FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(reason, "Caller requested staff")
        self.assertEqual(summary, "Called back after hanging up while waiting for staff. Earlier: Caller was asking about a bill.")
        self.assertEqual(self.db.execute("SELECT resolved_by, resolution FROM handoffs WHERE call_id=%s", (earlier,)).fetchone(),
                         ("vocura", "Caller called back"))
        self.assertEqual(self.db.execute("SELECT state, outcome, phone FROM callback_requests WHERE id=%s", (request,)).fetchone(),
                         ("cancelled", "Caller called back", None))
        # A third call does not go to staff again: the earlier request was settled by the second call.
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
        earlier, _ = self.hung_up_waiting(device)
        self.db.execute("UPDATE handoffs SET joined_at=now()-interval '1 minute' WHERE call_id=%s", (earlier,))
        self.call_from(device)
        self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_hindi_call_backs(self):
        device = str(uuid4())
        self.hung_up_waiting(device)
        made = self.client.post("/api/calls", json={"language": "hi-IN", "device": device}).json()
        self.call = made["call"]
        self.assertIn("स्टाफ", self.opening()["welcome"])

    def test_a_different_browser_is_a_new_caller(self):
        self.dropped(str(uuid4()))
        self.call_from(str(uuid4()))
        self.assertEqual((self.opening()["firstTime"], self.opening()["welcome"]), (True, None))


if __name__ == "__main__":
    import unittest
    unittest.main()
