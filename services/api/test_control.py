"""The controller on real turns: what a yes may do, who may speak for a call, and what is left when something fails.
The reducer's own rules are in test_control_reducer.py and test_control_sequences.py."""
import os
from unittest.mock import patch
from uuid import uuid4

import hospital_desk
import hospital_link
import main
import retention
from control import gate, store
from test_hospital_link import SERVICE, ConnectedCase


class Controlled(ConnectedCase):
    mode = "on"

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, self.hospital, "timeout_after_write", False)
        mode = patch.dict(os.environ, VOCURA_CONTROL=self.mode)
        mode.start()
        self.addCleanup(mode.stop)
        self.last = None

    def say(self, text, heard="completed", key=None, epoch=0, **more):
        """A turn as the voice worker sends it: with what became of the last reply."""
        key = str(key or uuid4())
        body = {"call_id": self.call, "turn_id": key, "text": text, "owner_epoch": epoch, **more}
        if heard and self.last:
            body["heard"] = {"turn_id": self.last, "phase": heard}
        answer = self.client.post("/internal/turn", headers=SERVICE, json=body)
        self.last = key
        return answer.json() if answer.status_code == 200 else answer

    def offer(self):
        self.new_call()
        reply = self.say("eye clinic earliest")["reply"]
        self.assertIn("Ophthalmology", reply)
        return reply

    def booked(self, call=None):
        return self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s AND cancelled_at IS NULL", (call or self.call,)).fetchone()[0]

    def at_hospital(self):
        return [a for a in self.hospital.appointments.values() if a["patient_id"] == self.patient and a["status"] == "booked"]

    def state(self):
        return store.stored(self.db, self.call)

    def events(self, kind=None):
        return [e for (e,) in self.db.execute("SELECT event FROM control_events WHERE call_id=%s ORDER BY revision", (self.call,)) if kind in (None, e["kind"])]

    def checks(self):
        return self.db.execute("SELECT point, reason, enforced FROM control_checks WHERE call_id=%s ORDER BY id", (self.call,)).fetchall()

    def replays(self):
        self.assertEqual(store.rebuild(self.db, self.call), self.state())


class Agreeing(Controlled):
    def test_a_booking_can_be_followed_from_the_offer_to_the_write(self):
        self.offer()
        offered_by = self.last
        self.assertIn("confirmed", self.say("yes confirm")["reply"])
        said_yes = self.last
        self.assertEqual((self.booked(), len(self.at_hospital())), (1, 1))
        offer, tool = self.events("offer.made")[0], self.events("tool.proposed")[0]
        self.assertEqual((offer["turn_id"], offer["payload"]["response_id"]), (offered_by, f"r:{offered_by}"))
        self.assertEqual(self.events("playback.completed")[0]["payload"]["response_id"], f"r:{offered_by}")
        self.assertEqual((tool["turn_id"], tool["payload"]["offer_id"], tool["payload"]["digest"]), (said_yes, offer["payload"]["offer_id"], offer["payload"]["digest"]))
        self.assertEqual(self.state()["operations"][said_yes]["status"], "confirmed")
        self.assertIsNone(self.state()["offer"])
        self.replays()

    def test_an_offer_that_was_not_heard_to_the_end_cannot_be_agreed_to(self):
        for phase in ("started", "suppressed"):
            with self.subTest(phase=phase):
                self.offer()
                reply = self.say("yes confirm", heard=phase)["reply"]
                self.assertIn("offered time is", reply)
                self.assertEqual((self.booked(), self.at_hospital()), (0, []))
                self.assertIn(("book", "offer_unheard", True), self.checks())
                self.assertIn("confirmed", self.say("yes confirm")["reply"])       # read out again, heard, and agreed to
                self.assertEqual(self.booked(), 1)
                self.replays()

    def test_an_offer_with_no_word_of_its_playback_cannot_be_agreed_to(self):
        self.offer()
        self.say("yes confirm", heard=None)
        self.assertEqual(self.booked(), 0)

    def test_a_question_in_between_does_not_take_the_offer_away(self):
        self.offer()
        self.say("is there parking")
        self.assertIsNotNone(self.state()["offer"])
        self.assertIn("confirmed", self.say("yes confirm")["reply"])

    def test_a_yes_does_not_count_for_a_time_or_a_patient_that_changed_since(self):
        for change in ("UPDATE calls SET offered=slot_choices[2] WHERE id=%s", "patient"):
            with self.subTest(change=change[:7]):
                self.offer()
                if change == "patient":
                    other = self.hospital.register("Ravi Verma", "1980-01-01", "97" + str(uuid4().int)[:8])
                    self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (other, self.call))
                else:
                    self.db.execute(change, (self.call,))
                self.say("yes confirm")
                self.assertEqual(self.booked(), 0)
                self.assertIn(("book", "offer_mismatch", True), self.checks())

    def test_a_yes_after_the_offer_lapsed_books_nothing(self):
        self.offer()
        self.db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 second' WHERE id=%s", (self.call,))
        self.say("yes confirm")
        self.assertEqual(self.booked(), 0)

    def test_a_no_takes_the_offer_away(self):
        self.offer()
        self.say("no thanks")
        self.assertIsNone(self.state()["offer"])
        self.say("yes confirm")
        self.assertEqual(self.booked(), 0)

    def test_the_same_turn_delivered_twice_books_once(self):
        self.offer()
        key, offered = uuid4(), self.last
        first = self.say("yes confirm", key=key)["reply"]
        before = len(self.events())
        self.last = offered
        self.assertEqual(self.say("yes confirm", key=key)["reply"], first)
        self.assertEqual((self.booked(), len(self.at_hospital()), len(self.events())), (1, 1, before))

    def test_a_person_comes_when_the_yes_never_counts(self):
        self.offer()
        for _ in range(3):
            self.say("yes confirm", heard="suppressed")
        self.assertEqual(self.booked(), 0)
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), ("Confirmation needs staff",))

    def test_nothing_the_caller_said_is_kept_in_the_events(self):
        self.offer()
        self.say("yes confirm")
        kept = str(self.events()) + str(self.state())
        for word in ("confirm", "eye clinic", "Asha", "Ophthalmology"):
            self.assertNotIn(word, kept.replace("confirmed", ""))


class MovingAndCancelling(Controlled):
    def visit(self):
        self.offer()
        self.say("yes confirm")
        made = self.at_hospital()[0]
        self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,patient,target,original_slot,code_digest,code_until) VALUES (%s,'cancel','cancel',%s,%s,%s,'verified',now()+interval '5 minutes')
            ON CONFLICT(call_id) DO UPDATE SET stage='cancel',purpose='cancel',patient=excluded.patient,target=excluded.target,original_slot=excluded.original_slot,code_digest='verified',code_until=excluded.code_until""",
                        (self.call, self.patient, made["id"], made["slot_id"]))
        return made["id"]

    def test_a_visit_is_cancelled_only_after_the_question_was_heard(self):
        visit = self.visit()
        reply = self.say("yes cancel it")["reply"]              # the question itself was never read out on this call
        self.assertIn("Shall I cancel your appointment", reply)
        self.assertEqual(self.hospital.appointments[visit]["status"], "booked")
        self.say("yes cancel it", heard="suppressed")
        self.assertEqual(self.hospital.appointments[visit]["status"], "booked")
        self.assertIn("cancelled", self.say("yes cancel it")["reply"])
        self.assertEqual(self.hospital.appointments[visit]["status"], "cancelled")
        self.replays()

    def test_a_cancellation_without_an_answer_stays_open_and_goes_to_staff(self):
        self.visit()
        self.say("yes cancel it")
        with patch.object(hospital_desk, "change_visit", side_effect=hospital_link.Unreachable("no answer")):
            self.say("yes cancel it")
        self.assertIn("unknown", [o["status"] for o in self.state()["operations"].values()])
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.assertEqual(hospital_desk.change_outcome(self.db, self.call), "rejected")      # the hospital, asked later: never made
        self.replays()


class NoAnswer(Controlled):
    def lose(self, made):
        self.offer()
        if made:
            self.hospital.timeout_after_write = True
            lost = self.say("yes confirm")
        else:
            real = hospital_link.request
            def down(method, path, **more):
                if method == "POST":
                    raise hospital_link.Unreachable("down")
                return real(method, path, **more)
            with patch.object(hospital_link, "request", down):
                lost = self.say("yes confirm")
        self.assertEqual(lost.status_code, 503)
        self.assertEqual([o["status"] for o in self.state()["operations"].values()], ["unknown"])
        self.hospital.timeout_after_write = False

    def test_a_booking_that_was_made_is_found_and_not_made_again(self):
        self.lose(made=True)
        self.assertIn("did go through", self.say("yes")["reply"])
        self.assertEqual((self.booked(), len(self.at_hospital())), (1, 1))
        self.assertEqual([o["status"] for o in self.state()["operations"].values()], ["confirmed"])
        self.replays()

    def test_a_booking_that_was_not_made_is_made_once_on_the_next_yes(self):
        self.lose(made=False)
        self.assertIn("confirmed", self.say("yes")["reply"])
        self.assertEqual((self.booked(), len(self.at_hospital())), (1, 1))
        self.assertEqual(sorted(o["status"] for o in self.state()["operations"].values()), ["confirmed", "rejected"])
        self.replays()


class WhoSpeaks(Controlled):
    def claim(self):
        return self.client.post(f"/internal/calls/{self.call}/owner", headers=SERVICE).json()["epoch"]

    def test_a_replaced_voice_worker_cannot_book_and_is_still_heard_for_danger(self):
        self.new_call()
        old = self.claim()
        self.say("eye clinic earliest", epoch=old)
        offered, new = self.last, self.claim()
        self.assertGreater(new, old)
        self.assertEqual(self.say("yes confirm", epoch=old)["reply"], "")
        self.assertEqual(self.booked(), 0)
        self.last = offered
        self.assertIn("confirmed", self.say("yes confirm", epoch=new)["reply"])
        self.assertTrue(self.say("my father is unconscious", epoch=old)["triage"])
        self.replays()

    def test_the_claim_needs_the_service_token(self):
        self.new_call()
        self.assertEqual(self.client.post(f"/internal/calls/{self.call}/owner", headers={"X-Service-Token": "x"}).status_code, 403)

    def test_danger_ends_the_offer(self):
        self.offer()
        self.assertTrue(self.say("wait, my father is unconscious")["triage"])
        self.assertIsNone(self.state()["offer"])
        self.assertTrue(self.state()["staff"]["urgent"])
        self.say("yes confirm")
        self.assertEqual(self.booked(), 0)
        self.replays()

    def test_the_staff_side_is_followed_from_request_to_handback(self):
        self.offer()
        self.say("speak to staff")
        phase = lambda: self.state()["staff"]["phase"]
        self.assertEqual((phase(), self.state()["offer"]), ("requested", None))
        steps = (("accepted_at=now(),accepted_by='desk'", "claimed"), ("joined_at=now()", "connected"), ("lost_at=now()", "recovering"),
                 ("lost_at=NULL", "connected"), ("resolved_at=now(),resolved_by='desk'", "resolved"))
        for change, expected in steps:
            self.db.execute(f"UPDATE handoffs SET {change} WHERE call_id=%s", (self.call,))
            gate.follow(self.db, self.call)
            self.assertEqual(phase(), expected)
            self.assertEqual(self.state()["staff"]["muted"], expected in ("connected", "recovering"))
        self.replays()

    def test_the_end_of_the_call_is_the_end_of_the_offer(self):
        self.offer()
        main.close_locked(self.db, self.call)
        self.assertEqual((self.state()["lifecycle"], self.state()["offer"]), ("closed", None))
        self.replays()


class Failing(Controlled):
    def test_when_the_controller_fails_nothing_is_booked_and_danger_still_rings(self):
        self.offer()
        with patch("control.reducer.reduce", side_effect=RuntimeError("broken")):
            self.say("yes confirm")
            self.assertEqual((self.booked(), self.at_hospital()), (0, []))
            self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), ("Confirmation needs staff",))
            self.assertTrue(self.say("my father is unconscious")["triage"])
        self.assertTrue(any(reason.startswith("fault_") for _, reason, _ in self.checks()))

    def test_no_path_reaches_the_hospital_around_the_gate(self):
        token = gate.enforcing.set(True)
        self.addCleanup(gate.enforcing.reset, token)
        with self.assertRaises(gate.NotCleared):
            hospital_desk.change_visit("cancel", {"id": 1, "slot_id": 1, "patient_id": 1}, uuid4())
        with patch.object(gate, "refused", return_value=""), patch.object(gate, "begin", lambda db, turn, fingerprint: (gate.enforcing.set(True), turn)[1]):
            self.offer()
            self.say("yes confirm")
        self.assertEqual(self.at_hospital(), [])

    def test_the_events_go_when_the_words_go(self):
        self.offer()
        self.db.execute("UPDATE calls SET opened_at=now()-interval '40 days' WHERE id=%s", (self.call,))
        retention.sweep(self.db, 30)
        self.assertIsNone(self.state())
        self.assertEqual(self.events(), [])


class Shadow(Controlled):
    mode = "shadow"

    def test_it_notes_what_it_would_refuse_and_changes_nothing(self):
        self.offer()
        self.assertIn("confirmed", self.say("yes confirm", heard="suppressed")["reply"])
        self.assertEqual(self.booked(), 1)
        self.assertEqual(self.checks(), [("book", "offer_unheard", False)])
        self.replays()

    def test_a_fault_in_it_does_not_reach_the_call(self):
        with patch("control.reducer.reduce", side_effect=RuntimeError("broken")):
            self.offer()
            self.assertIn("confirmed", self.say("yes confirm")["reply"])
        self.assertEqual(self.booked(), 1)
        self.assertTrue(self.checks())


class Off(Controlled):
    mode = "off"

    def test_the_mode_is_kept_for_the_whole_call(self):
        self.offer()
        with patch.dict(os.environ, VOCURA_CONTROL="on"):
            self.assertIn("confirmed", self.say("yes confirm", heard="suppressed")["reply"])
        self.assertEqual((self.booked(), self.events()), (1, []))
