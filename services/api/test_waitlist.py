from concurrent.futures import ThreadPoolExecutor
import os
import registry_mail
from unittest.mock import patch
import psycopg
from notifications import email_one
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

    def test_guides_follow_visit_and_waitlist_offers_use_email(self):
        first, follow = self.verified(), self.verified()
        for patient,kind,expected in [(first,"referral","referral letter"),(follow,"Follow-up","previous visit summary")]:
            slot = patient(clinic="eye").json()["slots"][0]
            visit = patient("book",clinic="eye",slot=slot,visit_type=kind).json()["visit"]
            self.assertIn(expected,visit["documents"])
            self.assertIn("Eye clinic",visit["location"])
            self.assertTrue(visit["preparation"])
        waiting = self.verified()
        offer = waiting("join",clinic="eye",visit_type="referral").json()["offer"]
        self.db.execute("""INSERT INTO registry_profiles(patient_no,full_name,name_key,birth_date,email,source,recorded_by)
            SELECT patient,'Example','example','1990-01-01','offer@example.test','fixture','fixture'
            FROM appointment_waitlist WHERE id=%s""",(offer["id"],))
        with patch.dict(os.environ,REGISTRY_MAIL_FROM="reception@example.test"), patch("registry_mail.send_message") as send:
            send.side_effect = registry_mail.NotSubmitted("relay unavailable")
            with psycopg.connect() as db:
                self.assertFalse(email_one(db,True))
                self.assertFalse(email_one(db,True))
            send.assert_called_once()
            self.db.execute("UPDATE appointment_waitlist SET retry_after=now() WHERE id=%s",(offer["id"],))
            send.reset_mock(side_effect=True)
            with psycopg.connect() as db:
                self.assertTrue(email_one(db,True))
                self.assertFalse(email_one(db,True))
            msg,address = send.call_args.args
            self.assertEqual(address,"offer@example.test")
            self.assertIn("Accept by",msg.get_content())
        result = waiting("accept",offer=offer["id"]).json()["visit"]
        self.assertEqual(result["visit_type"],"referral")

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
        self.db.execute("UPDATE bookings SET cancelled_at=now() WHERE ref=%s",(ref,))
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
        self.assertEqual(1,self.db.execute("SELECT count(*) FROM bookings WHERE starts=%s AND cancelled_at IS NOT NULL",(slot,)).fetchone()[0])
        self.assertEqual(1,self.db.execute("SELECT count(*) FROM bookings WHERE starts=%s AND cancelled_at IS NULL",(slot,)).fetchone()[0])

    def test_decline_advances_offer(self):
        self.exercise_queue(False)

    def test_expiry_advances_offer(self):
        self.exercise_queue(True)
