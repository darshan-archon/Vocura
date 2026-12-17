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
        self.call_from(device)
        self.assertIsNone(self.opening()["welcome"])
        other = str(uuid4())
        self.dropped(other, minutes_ago=40)
        self.call_from(other)
        self.assertIsNone(self.opening()["welcome"])

    def test_a_different_browser_is_a_new_caller(self):
        self.dropped(str(uuid4()))
        self.call_from(str(uuid4()))
        self.assertEqual((self.opening()["firstTime"], self.opening()["welcome"]), (True, None))


if __name__ == "__main__":
    import unittest
    unittest.main()
