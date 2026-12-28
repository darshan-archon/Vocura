""""Is it booked?" and bookings whose answer from the hospital was lost (booking_check). Fictional patients, in-memory hospital."""
import os
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx

import audit
import booking_check
import hindi
import call_summary
import hospital_link
import main
import model_gate
import waitlist
from test_hospital_link import SERVICE, ConnectedCase

ASKING = ("Is it booked?", "hello? is it booked?", "did it go through?", "so am I confirmed?", "is my appointment booked?", "did you book it?",
          "it's booked right?", "my appointment is confirmed, right?", "has the booking gone through?", "ok so is that booked for my mother?",
          "kya book ho gaya?", "appointment pakka hai na?", "क्या बुक हो गया?", "अपॉइंटमेंट पक्का है ना?")
NOT_ASKING = ("is it serious", "it is confirmed", "did he go through surgery", "book it", "is he confirmed covid positive?", "did it go through his leg?",
              "is the doctor booked?", "बुक हो गया", "it went through his hand", "बुक कर दीजिए", "is she fixed", "was his arm fixed")


class WordingTests(TestCase):
    def test_only_whole_questions_about_the_booking(self):
        for said in ASKING:
            self.assertTrue(booking_check.asked(said), said)
        for said in NOT_ASKING:
            self.assertFalse(booking_check.asked(said), said)


class BookingCheckTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("DELETE FROM slot_holds")
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off",
                                     MAX_ACTIVE_CALLS="200", MAX_CALLS_PER_MINUTE="200"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("no model")))
        self.new_call()

    def offer(self):
        self.turn("Book an appointment with Dr Neha Shah")
        self.assertIsNotNone(self.offered()[1])

    def test_questions_about_the_visit_just_booked_need_no_number(self):
        self.new_call()
        self.intent.return_value = "other"
        self.assertNotIn("You will see", self.turn("what time is my appointment?"))      # nothing booked yet: the usual checks
        self.new_call()
        self.offer()
        self.turn("yes confirm")
        for asks in ("Just checking my upcoming appointments. Who am I seeing and at what time?",
                     "What time is my appointment?", "when should I come?", "which doctor is it with?", "मुझे कब आना है?", "अपॉइंटमेंट कितने बजे है?",
                     "sorry, what day was that?", "and what date is my appointment?", "किस तारीख को आना है?"):
            self.assertIn("You will see Dr Neha Shah on", self.turn(asks), asks)
        for other in ("when does the pharmacy open?", "which doctor is good for my knee?", "what day is it today?", "when is my son's appointment?"):
            self.assertNotIn("You will see", self.turn(other), other)
        self.new_call()
        self.turn("it's for my mother")
        self.offer()
        self.turn("yes confirm")
        self.assertIn("You will see Dr Neha Shah on", self.turn("when is my mother's appointment?"))

    def booked_call(self):
        self.new_call()
        self.intent.return_value = "other"
        self.offer()
        self.assertIn("is confirmed", self.turn("yes confirm"))

    def test_a_goodbye_never_makes_a_booked_visit_sound_dropped(self):
        self.booked_call()
        self.turn("cancel my appointment")
        self.assertIn("nothing has been changed", self.turn("no thanks, bye"))

    def test_a_next_visit_on_the_call_is_never_answered_as_booked(self):
        for asks in ("I want to book another appointment with Dr Anil Rao", "also book my son with Dr Kavita Iyer", "book me with Dr Anil Rao too",
                     "एक और अपॉइंटमेंट चाहिए", "मेरे बेटे को भी दिखाना है", "Dr Anil Rao ke saath appointment chahiye", "I need an appointment"):
            self.booked_call()
            self.intent.return_value = "book"
            reply = self.turn(asks)
            self.assertRegex(reply, "Is this one for the same patient|What mobile number|mobile number", asks)
            self.assertNotIn("is booked", reply)
            self.assertNotIn("इस उत्तर", hindi.localize(reply))
            self.assertFalse(self.db.execute("SELECT paused FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        for again in ("yes book it", "ok book that", "please book"):
            self.booked_call()
            self.intent.return_value = "book"
            self.assertIn("You will see Dr Neha Shah on", self.turn(again), again)

    def lose(self, *, written):
        """A "yes" whose answer never arrives. Returns what the voice line then reads out."""
        turn = str(uuid4())
        with patch.object(self.hospital, "timeout_after_write", True) if written else patch.object(
                hospital_link, "send", side_effect=hospital_link.Unreachable("ConnectError")):
            lost = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": self.call, "turn_id": turn, "text": "yes confirm"})
            self.assertEqual(lost.status_code, 503)
            if written:
                return turn
        return self.client.get(f"/internal/calls/{self.call}/outcome", params={"turn_id": turn}, headers=SERVICE).json()["reply"]

    def down(self):
        return patch.object(hospital_link, "send", side_effect=hospital_link.Unreachable("ConnectError"))

    def visits(self):
        return len([a for a in self.hospital.appointments.values() if a["patient_id"] == self.patient and a["status"] == "booked"])

    def kinds(self):
        return [k for (k,) in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq", (self.call,))]

    def hang_up_a_while_ago(self):
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
        self.db.execute("UPDATE call_events SET at=at-interval '1 minute' WHERE call_id=%s", (self.call,))

    # the question, at different moments of a call
    def test_the_answer_comes_from_the_record_at_every_step(self):
        self.assertIn("Nothing has been booked on this call yet", self.turn("did it go through?"))
        self.offer()
        reply = self.turn("is it booked?")
        self.assertTrue(reply.startswith("Not yet."), reply)
        self.assertIsNotNone(self.offered()[1])                 # asking does not let the time go
        self.assertIn("confirmed", self.turn("yes confirm"))
        self.assertIn("Yes, it is booked. You will see Dr Neha Shah", self.turn("did it go through?"))
        self.assertEqual(self.visits(), 1)

    def test_asking_while_details_are_open_repeats_the_open_question(self):
        self.new_call(patient=False)
        self.turn("Book an appointment with Dr Neha Shah")
        reply = self.turn("is it booked?")
        self.assertTrue(reply.startswith("Not yet.") and "number" in reply, reply)

    def test_it_never_pages_anyone(self):
        for said in ASKING:
            self.turn(said)
        self.assertNotIn("handoff.requested", self.kinds())

    # the hospital's answer was lost
    def test_not_made_and_asked_again(self):
        self.offer()
        self.assertEqual(self.lose(written=False), booking_check.UNCLEAR)
        reply = self.turn("hello? is it booked?")
        self.assertTrue(reply.startswith("That booking did not go through."), reply)
        self.assertIn("confirmed", self.turn("yes confirm"))
        self.assertEqual(self.visits(), 1)

    def test_try_again_requires_a_readback_after_unknown_delivery(self):
        self.offer()
        self.lose(written=False)
        self.assertIn("offered time", self.turn("yes, try again"))
        self.assertEqual(self.visits(), 0)
        self.assertIn("confirmed", self.turn("yes, try again"))
        self.assertEqual(self.visits(), 1)

    def test_check_again_after_recovery_is_not_consent(self):
        self.offer()
        self.lose(written=False)
        self.assertIn("offered time",self.turn("yes, try again"))
        self.turn("check again")
        self.assertEqual(self.visits(),0)

    def test_made_after_all(self):
        self.offer()
        self.lose(written=True)
        for payload in ({}, [None], [{}], [{"id":1},{"id":2}]):
            with patch.object(hospital_link, "request",return_value=payload):
                self.assertEqual(booking_check.settle(self.db,self.call)[0], "no answer")
            self.assertEqual(self.visits(),1)  # written remotely, unconfirmed locally
            self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        reply = self.turn("did it go through?")
        self.assertTrue(reply.startswith("It did go through.") and "confirmed" in reply, reply)
        self.assertEqual(self.visits(), 1)
        self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_a_second_yes_goes_out_under_the_first_key(self):
        self.offer()
        first = self.lose(written=True)
        # Its list of changes can show the time as taken before it knows the booking: it is theirs, not another patient's
        self.db.execute("UPDATE slots SET his_status='booked' WHERE (clinic,starts)=(SELECT clinic,offered FROM calls WHERE id=%s)", (self.call,))
        with patch.object(hospital_link, "find", return_value=None):        # the hospital has not got to it yet
            self.assertIn("offered time", self.turn("yes confirm"))
            self.assertIn("confirmed", self.turn("yes confirm"))
        self.assertEqual(self.visits(), 1)
        self.assertEqual([a["key"] for a in self.hospital.appointments.values() if a["patient_id"] == self.patient], [first])

    def test_still_down_goes_to_a_person_and_the_caller_is_never_left_in_silence(self):
        self.offer()
        self.lose(written=False)
        with self.down():
            self.assertEqual(self.turn("yes, try again"), booking_check.STILL_UNCLEAR)
            self.db.execute("UPDATE turns SET at=at-interval '8 seconds' WHERE call_id=%s", (self.call,))
            self.assertEqual(self.turn("hello?"), main.STILL_HERE)
            self.assertEqual(self.turn("I have terrible chest pain"), main.ALERTED)
        self.assertIsNotNone(self.db.execute("SELECT triage_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(self.visits(), 0)

    def test_someone_waiting_for_staff_is_answered_when_the_model_fails(self):
        self.new_call()
        self.turn("I want to talk to a person")
        self.intent.side_effect = httpx.ConnectError("model down")
        words = "could my cousin maybe drop off some paperwork, number 7"
        self.assertEqual(self.turn(words), "", "quiet so soon after the last words")
        self.db.execute("UPDATE turns SET at=at-interval '25 seconds' WHERE call_id=%s", (self.call,))
        self.assertEqual(self.turn(words), main.STILL_HERE)

    def test_an_emergency_comes_before_the_booking(self):
        self.offer()
        self.lose(written=True)
        self.assertIn("112", self.turn("my father has chest pain"))

    # and the caller hung up
    def test_made_after_all_is_kept_and_confirmed_by_text(self):
        self.offer()
        self.lose(written=True)
        self.hang_up_a_while_ago()
        booking_check.settle_open()
        booking_check.settle_open()
        self.assertEqual(self.kinds().count("booking.reconciled"), 1)
        self.assertEqual(self.db.execute("""SELECT count(*) FROM visit_messages m JOIN bookings b USING(ref)
            WHERE b.call_id=%s AND m.kind='Confirmation'""", (self.call,)).fetchone()[0], 1)

    def test_a_booking_that_cannot_be_kept_does_not_stop_the_others_being_asked(self):
        keys = []
        for _ in range(2):
            self.call, key = str(uuid4()), str(uuid4())
            keys.append(key)
            self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
            audit.record(self.db, self.call, "booking.unknown", key=key)
            self.hang_up_a_while_ago()
            self.addCleanup(audit.record, self.db, self.call, "booking.not_made")  # leave nothing open for the other tests
        with patch.object(waitlist, "adopt", return_value=None), patch.object(hospital_link, "find", return_value={"id": 1}) as find:
            booking_check.settle_open()
        self.assertLessEqual(set(keys), {c.args[0] for c in find.call_args_list})
        with patch.object(hospital_link, "find", side_effect=hospital_link.Unreachable("ConnectError")) as find:
            booking_check.settle_open()
        self.assertLessEqual(set(keys), {c.args[0] for c in find.call_args_list})  # independent recovery

    def test_not_made_leaves_staff_a_reason_to_ring_back(self):
        self.offer()
        self.lose(written=False)
        self.hang_up_a_while_ago()
        with self.down():
            booking_check.settle_open()
        self.assertNotIn("booking.not_made", self.kinds())      # nobody knows yet
        booking_check.settle_open()
        booking_check.settle_open()
        self.assertEqual(self.kinds().count("booking.not_made"), 1)
        self.assertIn("Call them back", call_summary.summaries(self.db, [self.call])[str(self.call)]["next"]["text"])

class UnclearOfferTests(ConnectedCase):
    offer=BookingCheckTests.offer
    visits=BookingCheckTests.visits

    def test_hindi_booking_confirmation_variants(self):
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"))
        for phrase,commit in [("हाँ पक्का है?",False),("हाँ पक्का है",False),
                              ("हाँ पक्का?",False),("haan pakka hai",False),
                              ("हा पक्का",False),("हा पका",False),("हाँ पक्का नहीं",False),("हाँ पक्का",True)]:
            with self.subTest(phrase=phrase):
                self.new_call()
                self.intent.return_value="other"
                self.offer()
                before=self.visits()
                key=str(uuid4())
                reply=self.turn(phrase,key)
                decision=self.db.execute("SELECT dialogue->'decision' FROM turns WHERE turn_id=%s",(key,)).fetchone()[0]
                self.assertEqual(self.visits(),before+int(commit),(phrase,decision,reply))

    def test_unclear_affirmation_needs_explicit_confirmation(self):
        self.enterContext(patch.dict(os.environ,VOCURA_CONVERSATION_ENGINE="unified"))
        self.new_call()
        self.intent.return_value="other"
        self.offer()
        original=self.offered()
        uid=str(uuid4())
        self.turn("हाँ पका",uid)
        meta=self.db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(uid,)).fetchone()[0]
        self.assertEqual(meta.get("screened_by"),"unclear_consent")
        self.assertEqual(self.visits(),0)
        self.assertEqual(self.offered(),original)
        self.assertIn("confirmed",self.turn("yes confirm"))
        self.assertEqual(self.visits(),1)

class FarewellTests(ConnectedCase):
    # Separate synthetic hospital so this visit cannot exhaust the booking-check slots.
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified",
                                     VOCURA_LISTEN="model", VOCURA_SPEAK="off"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("offline")))
        self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("offline")))
    booked_call = BookingCheckTests.booked_call
    offer = BookingCheckTests.offer

    def test_booked_thanks_needs_playout_and_preserves_visit(self):
        from test_hospital_link import SERVICE
        self.booked_call()
        for thanks in ("thank you", "थैंक यू सो मच।", "धन्यवाद", "Thank you, goodbye.", "धन्यवाद। अलविदा।", "thanks, bye"):
            key=str(uuid4())
            self.turn(thanks,key)
            self.assertFalse(self.db.execute("SELECT closed_at IS NOT NULL FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
            meta=self.db.execute("SELECT dialogue FROM turns WHERE call_id=%s AND turn_id=%s",
                                 (self.call,key)).fetchone()[0]
            self.assertTrue(meta.get("farewell"),(thanks,meta.get("social")))
            if thanks in ("Thank you, goodbye.", "धन्यवाद। अलविदा।"):
                self.assertEqual(meta.get("screened_by"),"closed_answer")
            last=thanks=="thanks, bye"
            response=self.client.post(f"/internal/calls/{self.call}/playback",headers=SERVICE,
                                      json={"turn_id":key,"phase":"completed" if last else "interrupted"})
            self.assertEqual(bool(response.json().get("ended")),last,(thanks,response.json()))
            self.assertTrue(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s AND cancelled_at IS NULL",
                                            (self.call,)).fetchone())

    def test_fragment_after_thanks_requires_another_turn(self):
        self.booked_call()
        uid=str(uuid4())
        self.turn("धन्यवाद अललिता",uid)
        meta=self.db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(uid,)).fetchone()[0]
        self.assertTrue(meta.get("closing_clarification"),meta.get("decision"))
        self.assertFalse(meta.get("farewell"))
        self.assertIn("goodbye",self.turn("goodbye").lower())

    def test_after_visit_closing_requires_two_anchors(self):
        import steps
        self.booked_call()
        for unsafe in ("धन्यवाद अलविता?", "अलविता", "धन्यवाद अलविता नहीं", "धन्यराध अलविदा नहीं", "धन्यराध अलविता",
                       "धन्यवाद अलविता सीने में दर्द", "धन्यवाद अगली तारीख"):
            self.assertFalse(steps.closing_after_visit(self.db,self.call,unsafe))
        for line in ("धन्यवाद अल्विता", "धन्यवाद अलवेदा", "धन्यराद अलविदा", "धन्यराध अलविदा", "धन्यवाद अलविद"):
            self.assertTrue(steps.closing_after_visit(self.db,self.call,line))
        uid=str(uuid4())
        self.turn("धन्यवाद अलविता",uid)
        meta=self.db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(uid,)).fetchone()[0]
        self.assertTrue(meta.get("farewell"))
        self.assertTrue(meta.get("visit_closing"))

    def test_goodbye_with_danger_is_not_a_closing(self):
        self.booked_call()
        self.assertIn("112",self.turn("Thank you, goodbye, I have chest pain"))
        self.assertIn("handoff.requested", [row[0] for row in self.db.execute(
            "SELECT kind FROM call_events WHERE call_id=%s",(self.call,))])

    def test_typed_goodbye_closes_without_waiting_for_a_voice_receipt(self):
        made=self.client.post("/api/calls",json={"language":"en-IN"}).json()
        call=made["call"]
        r=self.client.post(f"/api/calls/{call}/text",json={"turn_id":str(uuid4()),
                           "secret":made["close_secret"],"text":"goodbye"})
        self.assertTrue(r.json().get("ended"),r.json())
        self.assertTrue(self.db.execute("SELECT closed_at IS NOT NULL FROM calls WHERE id=%s",
                                        (call,)).fetchone()[0])
