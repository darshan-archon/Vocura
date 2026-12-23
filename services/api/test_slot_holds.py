"""One time is on offer to one caller at a time (waitlist.claim). Fictional patients, in-memory hospital."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import psycopg

import model_gate
import waitlist
from test_hospital_link import SERVICE, ConnectedCase


class SlotHoldTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("UPDATE calls SET offered=NULL")
        self.db.execute("DELETE FROM slot_holds")
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off",
                                     MAX_ACTIVE_CALLS="200", MAX_CALLS_PER_MINUTE="200"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no other model in this test")))
        self.listener = self.enterContext(patch("listen.ask", side_effect=model_gate.Unavailable("no model")))

    def caller(self, name, language="en-IN"):
        made = self.client.post("/api/calls", json={"language": language}).json()
        patient = self.hospital.register(name, "1985-04-02", "98" + str(uuid4().int)[:8])
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, made["call"]))
        return made["call"], made.get("close_secret")

    def say(self, call, text):
        answer = self.client.post("/internal/turn", headers=SERVICE, json={"call_id": call, "turn_id": str(uuid4()), "text": text})
        answer.raise_for_status()
        return answer.json()["reply"]

    def time_of(self, call):
        return self.db.execute("SELECT clinic, offered FROM calls WHERE id=%s", (call,)).fetchone()

    def ask(self, call, text="Book an appointment with Dr Neha Shah"):
        reply = self.say(call, text)
        self.assertIsNotNone(self.time_of(call)[1], reply)
        return self.time_of(call)

    def test_callers_who_ask_in_the_same_instant_are_offered_different_times(self):
        calls = [self.caller(f"Caller {n}")[0] for n in ("One", "Two", "Three", "Four", "Five", "Six")]
        with ThreadPoolExecutor(6) as pool:
            offers = list(pool.map(self.ask, calls))
        self.assertEqual(len(set(offers)), 6, offers)
        with ThreadPoolExecutor(6) as pool:
            replies = list(pool.map(lambda c: self.say(c, "yes confirm"), calls))
        for reply in replies:
            self.assertIn("confirmed", reply)
            self.assertNotIn("another patient", reply)

    def test_someone_who_needs_a_moment_keeps_the_time_they_were_offered(self):
        slow, quick = self.caller("Slow Caller")[0], self.caller("Quick Caller")[0]
        first = self.ask(slow)
        self.assertNotEqual(self.ask(quick), first)
        self.assertIn("confirmed", self.say(quick, "yes confirm"))
        self.say(slow, "where is the pharmacy")
        self.assertIn("confirmed", self.say(slow, "yes confirm"))
        self.assertEqual(self.db.execute("SELECT clinic, starts FROM bookings WHERE call_id=%s", (slow,)).fetchone(), first)

    def test_a_time_is_free_again_when_its_caller_says_no_hangs_up_or_goes_quiet(self):
        def says_no(call, _):
            self.say(call, "no")

        def hangs_up(call, secret):
            self.assertLess(self.client.post(f"/api/calls/{call}/end", json={"secret": secret}).status_code, 300)

        def goes_quiet(call, _):
            self.db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 second' WHERE id=%s", (call,))
        for leaves in (says_no, hangs_up, goes_quiet):
            with self.subTest(leaves.__name__):
                self.db.execute("UPDATE calls SET offered=NULL")
                self.db.execute("DELETE FROM slot_holds")
                first, secret = self.caller("First Caller")
                wanted = self.ask(first)
                self.db.execute("UPDATE slot_holds SET claimed_at=claimed_at-interval '20 seconds'")
                self.assertNotEqual(self.ask(self.caller("Second Caller")[0]), wanted)
                leaves(first, secret)
                self.assertEqual(self.ask(self.caller("Third Caller")[0]), wanted)

    def test_a_second_choice_that_someone_else_is_deciding_on_is_not_promised(self):
        first, second = self.caller("First Caller")[0], self.caller("Second Caller")[0]
        self.ask(first)
        choices = self.db.execute("SELECT slot_choices FROM calls WHERE id=%s", (first,)).fetchone()[0]
        self.assertEqual(self.ask(second)[1], choices[1])
        reply = self.say(first, "option two")
        self.assertIn("Another caller is deciding on that time.", reply)
        self.assertNotIn(self.time_of(first)[1], (None, choices[1]))
        self.assertEqual(self.time_of(second)[1], choices[1])

    def fill(self, doctor, day, times=None):
        for slot in list(self.hospital.slots.values()):
            if slot["doctor_id"] == doctor and slot["starts"].date() == day and slot["status"] == "open" and (
                    times is None or times(slot["starts"])):
                self.hospital.desk_book(slot["id"])

    def test_a_day_that_fills_up_is_explained_with_what_is_left_on_it(self):
        for language, full, other in (("en-IN", "has no free time on", "Dr Arjun Mehta is free then"),
                                      ("hi-IN", "कोई समय खाली नहीं", "उस दिन डॉ अर्जुन मेहता खाली हैं")):
            with self.subTest(language):
                call = self.caller("Late Caller", language)[0]
                clinic, offered = self.ask(call)
                self.assertEqual(clinic, "h-shah")
                self.fill(3, offered.date())            # the hospital's own desk gives the whole day away meanwhile
                self.db.execute("UPDATE slots SET his_status='booked' WHERE clinic='h-shah' AND starts::date=%s", (offered.date(),))
                self.db.execute("UPDATE slots SET his_status='open' WHERE clinic='h-shah' AND starts=%s", (offered,))
                reply = self.say(call, "yes confirm")
                self.assertIn(full, reply)
                self.assertIn(other, reply)
                self.assertGreater(self.time_of(call)[1].date(), offered.date())
                self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (call,)).fetchone()[0], 0)

    def test_a_full_morning_is_not_called_a_full_day(self):
        call = self.caller("Morning Caller")[0]
        day = min(s["starts"].date() for s in self.hospital.slots.values() if s["doctor_id"] == 1 and s["status"] == "open")
        if day.isoweekday() > 5:
            day += timedelta(days=8 - day.isoweekday())
        self.fill(1, day, lambda at: at.hour < 12)
        self.db.execute("UPDATE slots SET his_status='booked' WHERE clinic='h-rao' AND starts::date=%s AND starts::time<'12:00'", (day,))
        reply = self.say(call, f"Book Dr Anil Rao on {day:%d %B} in the morning")
        self.assertIn(f"has no free time on {day:%A %B %d} morning.", reply)
        self.assertIn("is free in the afternoon", reply)

    def test_two_visits_are_not_moved_to_the_same_time(self):
        clinic, starts = self.db.execute("SELECT clinic, starts FROM slots WHERE clinic='h-iyer' AND his_status='open' ORDER BY starts LIMIT 1").fetchone()
        first, second = self.caller("First Mover")[0], self.caller("Second Mover")[0]
        with psycopg.connect() as db:
            one = waitlist.keep(db, first, clinic, None, "any", limit=1)
            two = waitlist.keep(db, second, clinic, None, "any", limit=1)
        self.assertEqual(one, [starts])
        self.assertNotEqual(one, two)

    def test_a_time_is_still_offered_when_it_cannot_be_kept(self):
        call = self.caller("Unlucky Caller")[0]
        with patch("waitlist.psycopg.connect", side_effect=psycopg.OperationalError("no more connections")):
            self.assertTrue(waitlist.claim(call, "h-shah", self.db.execute("SELECT max(starts) FROM slots").fetchone()[0]))

    def test_the_last_time_left_is_offered_to_both_and_only_one_gets_it(self):
        self.db.execute("""UPDATE slots SET his_status='booked' WHERE clinic='h-mehta' AND starts<>(
            SELECT min(starts) FROM slots WHERE clinic='h-mehta' AND his_status='open')""")
        text = "Book an appointment with Dr Arjun Mehta"
        first, second = self.caller("First Caller")[0], self.caller("Second Caller")[0]
        self.assertEqual(self.ask(first, text), self.ask(second, text))
        self.assertIn("confirmed", self.say(second, "yes confirm"))
        self.assertNotIn("confirmed", self.say(first, "yes confirm"))
