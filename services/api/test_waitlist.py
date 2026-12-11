from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from uuid import uuid4

from registry import hashed
from test_escalation import ReceptionApiCase


class AppointmentTests(ReceptionApiCase):
    def verified(self):
        owner, ticket, token = uuid4(), uuid4(), token_hex(32)
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (owner,))
        patient = self.db.execute("INSERT INTO demo_patients(origin_call) VALUES (%s) RETURNING patient_no",
                                  (owner,)).fetchone()[0]
        self.db.execute("""INSERT INTO registry_requests(id,secret_hash,mode,full_name,name_key,birth_date,
            email,state,patient_no) VALUES(%s,%s,'lookup','Demo','demo','2000-01-01','','verified',%s)""",
            (ticket,hashed(token),patient))
        def action(command="view", **kwargs):
            return self.client.post(f"/api/registry/requests/{ticket}/appointments",
                headers={"X-Registry-Token":token}, json={"action":command,**kwargs})
        return action

    def test_voice_chooses_second_time(self):
        reply = self.turn("Book an appointment")
        self.assertIn("option two",reply)
        second = self.db.execute("SELECT slot_choices[2] FROM calls WHERE id=%s",(self.call,)).fetchone()[0]
        self.assertIn(second.strftime("%I:%M %p"),self.turn("option two"))
        self.assertIn("confirmed",self.turn("yes confirm"))
        self.assertEqual(second,self.db.execute("SELECT starts FROM bookings WHERE call_id=%s",(self.call,)).fetchone()[0])

    def test_verified_voice_can_claim_waitlist_opening(self):
        self.assertIn("identification",self.turn("join waitlist").lower())
        patient = self.db.execute("INSERT INTO demo_patients(origin_call) VALUES(%s) RETURNING patient_no",
                                  (self.call,)).fetchone()[0]
        self.db.execute("UPDATE calls SET registry_patient=%s,registry_mode=NULL WHERE id=%s",
                        (patient,self.call))
        self.assertIn("Waitlist offer from",self.turn("join waitlist"))
        self.assertIn("Accept by",self.turn("waitlist status"))
        self.assertIn("Your reference is",self.turn("accept waitlist offer"))

    def exercise_queue(self, expire):
        first, second, outsider = (self.verified() for _ in range(3))
        slot = outsider(clinic="eye",period="afternoon").json()["slots"][0]
        prefs = {"day":slot[:10],"period":"afternoon","clinic":"eye"}
        slot = outsider(**prefs).json()["slots"][0]
        ref = outsider("book",slot=slot,**prefs).json()["message"].split()[-1]
        for patient in (first,second):
            result = patient("join",**prefs).json()
            self.assertTrue(result["waiting"])
            self.assertIsNone(result["offer"])
        self.db.execute("UPDATE bookings SET starts=NULL,cancelled_at=now() WHERE ref=%s",(ref,))
        offer = first(**prefs).json()["offer"]
        self.assertEqual(slot,offer["slot"])
        self.assertIsNone(second(**prefs).json()["offer"])
        self.assertEqual(409,second("accept",offer=offer["id"],**prefs).status_code)
        if expire:
            self.db.execute("UPDATE appointment_waitlist SET expires=now() WHERE id=%s",(offer["id"],))
        else:
            first("decline",offer=offer["id"],**prefs).raise_for_status()
        next_offer = second(**prefs).json()["offer"]
        self.assertEqual(slot,next_offer["slot"])
        stranger = self.verified()
        with ThreadPoolExecutor(3) as pool:
            rival = pool.submit(stranger,"book",slot=slot,**prefs)
            claims = [pool.submit(second,"accept",offer=next_offer["id"],**prefs) for _ in range(2)]
            self.assertEqual(409,rival.result().status_code)
            messages = [claim.result().json()["message"] for claim in claims]
        self.assertEqual(messages[0],messages[1])
        self.assertEqual(1,self.db.execute("SELECT count(*) FROM bookings WHERE starts=%s",(slot,)).fetchone()[0])

    def test_decline_advances_offer(self):
        self.exercise_queue(False)

    def test_expiry_advances_offer(self):
        self.exercise_queue(True)
