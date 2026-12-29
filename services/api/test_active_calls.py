import os
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from test_escalation import ReceptionApiCase


class ActiveCallTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.connected = self.enterContext(patch("active_calls.connected_call_ids", new_callable=AsyncMock))
        self.connected.return_value = [self.call]

    def snapshot(self):
        reply = self.client.get("/api/staff/active-calls", auth=self.auth)
        reply.raise_for_status()
        self.assertEqual(reply.headers["cache-control"], "no-store")
        return reply.json()

    def test_only_connected_calls_visible_to_staff(self):
        self.assertEqual(self.client.get("/api/staff/active-calls").status_code, 401)
        self.connected.assert_not_called()
        other = uuid4()
        self.db.execute("INSERT INTO calls (id,language) VALUES (%s,'hi-IN')", (other,))
        self.assertEqual(self.snapshot(), [{"call":str(self.call),"language":"en-IN","stage":"Reception","patient":None,
            "brief":{"wanted":"Has not said what they need yet.","did":[{"kind":"quiet","text":"Still talking"}],
                     "now":"Just connected","todo":False}}])
        self.connected.return_value = [self.call, other]
        self.assertEqual({c["language"] for c in self.snapshot()}, {"hi-IN","en-IN"})
        self.connected.return_value = []
        self.assertEqual(self.snapshot(), [])

    def test_registration_offer_booking_and_handoff(self):
        def stage():
            return self.snapshot()[0]["stage"]
        self.turn("I am a new patient")
        self.assertEqual(stage(), "Registration: name")
        self.turn("Call me River")
        self.assertEqual(stage(), "Registration: visit type")
        self.turn("First consultation")
        self.assertEqual(stage(), "Registration: arrival assistance")
        self.turn("No thanks")
        self.assertEqual(stage(), "Registration: review")
        self.turn("Confirm")
        self.assertEqual(stage(), "Registration complete")
        self.offer()
        self.assertEqual(stage(), "Booking confirmation")
        self.turn("Confirm")
        self.assertEqual(stage(), "Booking confirmed")
        self.turn("Speak to staff")
        self.assertEqual(stage(), "Staff handoff")

    def test_returning_workflow_requires_current_verification(self):
        self.turn("What is my bill status?")
        self.assertEqual(self.snapshot()[0]["stage"], "Caller verification")

    def test_handoff_keeps_the_request_without_private_registration_answers(self):
        self.turn("Speak to staff")
        self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,phone,born)
                         VALUES (%s,'confirm_name','book','9876543210','1991-11-12')""", (self.call,))
        self.db.execute("""UPDATE calls SET preferred_date='2026-12-24',wanted_time='after 16:00'
                           WHERE id=%s""", (self.call,))
        brief = self.snapshot()[0]["brief"]
        self.assertEqual(brief["context"], ["Patient check unfinished", "Looking for · Thu 24 Dec, after 04:00 PM"])
        self.assertNotIn("9876543210", str(brief))
        self.assertNotIn("1991", str(brief))
        self.db.execute("UPDATE calls SET identity_disputed=true WHERE id=%s", (self.call,))
        self.assertEqual(self.snapshot()[0]["brief"]["context"],
                         ["Confirm the patient's identity with staff before continuing."])
