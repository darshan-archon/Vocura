"""What must go on working when something else is slow, down, or happens at the same moment.

Each of these failed on the code of 24 December 2026 before the change it names (docs/TEST_AND_BENCHMARK_REPORT.md)."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

import hospital_link
import main
import model_gate
from test_hospital_link import SERVICE, ConnectedCase


class SlowHospital(ConnectedCase):
    """A booking waits for the hospital's answer. Nobody else may wait with it."""

    def slow(self, seconds):
        real, started = self.hospital.handle, threading.Event()

        def handle(request):
            if request.method == "POST" and request.url.path.endswith("/appointments"):
                started.set()
                time.sleep(seconds)
            return real(request)
        return patch.object(hospital_link, "transport", httpx.MockTransport(handle)), started

    def test_an_emergency_on_another_call_does_not_wait_for_somebody_elses_booking(self):
        self.new_call()
        self.turn("eye clinic earliest")
        booking = self.call
        other = self.client.post("/api/calls", json={"language": "en-IN"}).json()["call"]
        slow, started = self.slow(3)
        with slow, ThreadPoolExecutor(1) as pool:
            booked = pool.submit(self.turn, "yes confirm")
            self.assertTrue(started.wait(5))
            began = time.monotonic()
            answer = self.client.post("/internal/turn", headers=SERVICE, json={
                "call_id": other, "turn_id": str(uuid4()), "text": "my father is unconscious"})
            waited = time.monotonic() - began
            self.assertIn("confirmed", booked.result())
        self.assertTrue(answer.json()["triage"])
        self.assertLess(waited, 1, "the emergency waited for the other caller's booking")
        self.assertTrue(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (booking,)).fetchone())


    def test_slow_bookings_do_not_use_up_the_places_of_ordinary_questions(self):
        bookings = []
        for _ in range(4):                      # more than there are places
            self.new_call()
            self.turn("eye clinic earliest")
            bookings.append(self.call)
        other = self.client.post("/api/calls", json={"language": "en-IN"}).json()["call"]
        say = lambda call, text: self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": call, "turn_id": str(uuid4()), "text": text})
        slow, started = self.slow(3)
        with slow, ThreadPoolExecutor(4) as pool, ThreadPoolExecutor(4) as again:
            waiting = [pool.submit(say, call, "yes confirm") for call in bookings]
            self.assertTrue(started.wait(5))
            time.sleep(.5)
            # The same callers speak again meanwhile. They wait for their own booking, and nobody else may wait with them.
            waiting += [again.submit(say, call, "hello") for call in bookings]
            time.sleep(.3)
            began = time.monotonic()
            self.assertEqual(say(other, "hello").status_code, 200)
            self.assertLess(time.monotonic() - began, 1.5)
            [w.result() for w in waiting]
        self.assertTrue(main.ordinary_transactions.acquire(timeout=1), "a place was lost")
        main.ordinary_transactions.release()


class TalkingOverEachOther(ConnectedCase):
    """Two things said at almost the same moment: whichever is stored first, neither goes unread."""

    def test_words_overtaken_by_a_later_turn_are_still_checked_for_danger(self):
        self.new_call(patient=False)
        call = self.call
        self.turn("my son was playing with my medicines")
        entered, go = threading.Event(), threading.Event()

        def slow_look(text, mark=.5):
            entered.set()
            go.wait(5)
            return "now"
        with patch.dict(os.environ, VOCURA_SECOND_LOOK="on"), patch.object(main.danger, "look", slow_look), ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.client.post, "/internal/turn", headers=SERVICE, json={
                "call_id": call, "turn_id": str(uuid4()), "text": "he is not himself at all"})
            self.assertTrue(entered.wait(5))
            self.client.post("/internal/turn", headers=SERVICE, json={"call_id": call, "turn_id": str(uuid4()), "text": "hello"})
            go.set()
            answer = first.result()
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (call,)).fetchone(), "nobody was called")


class LongCalls(ConnectedCase):
    """Fifteen minutes is a limit on talking to a machine, not on being helped by a person."""

    def age(self, minutes):
        self.db.execute("UPDATE calls SET opened_at=now()-%s*interval '1 minute' WHERE id=%s", (minutes, self.call))

    def test_a_call_that_staff_were_asked_for_is_not_cut_off(self):
        self.new_call(patient=False)
        self.turn("my father is unconscious")
        self.age(16)
        main.reconcile_calls()
        self.assertIsNone(self.db.execute("SELECT closed_at FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_danger_in_the_sixteenth_minute_still_reaches_somebody(self):
        self.new_call(patient=False)
        self.turn("what are your timings")
        self.age(15.05)
        answer = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": "my father is unconscious"})
        self.assertEqual(answer.status_code, 200)
        self.assertTrue(answer.json()["triage"])

    def test_the_limit_starts_again_when_staff_hand_the_call_back(self):
        self.new_call(patient=False)
        self.turn("speak to staff")
        self.age(40)
        self.db.execute("UPDATE calls SET paused=false WHERE id=%s", (self.call,))
        self.db.execute("UPDATE handoffs SET resolved_at=now(),resolved_by='x',resolution='x' WHERE call_id=%s", (self.call,))
        live, left = self.db.execute("SELECT call_live(c), call_seconds_left(c) FROM calls c WHERE id=%s", (self.call,)).fetchone()
        self.assertTrue(live)
        self.assertGreater(left, 14 * 60)


class ModelDown(ConnectedCase):
    """The model does not answer, and what was said only makes sense with what came before it."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, VOCURA_SECOND_LOOK="on"))
        down = model_gate.Unavailable("down")
        self.intent.side_effect = down
        self.enterContext(patch.object(main.danger, "look", side_effect=down))

    def told(self, *lines):
        """The reason a person was called, or None. The earlier lines are stored as said while the model still answered."""
        self.new_call(patient=False)
        for line in lines[:-1]:
            self.db.execute("""INSERT INTO turns(call_id,turn_id,reply,input_digest,said,decided_by)
                VALUES (%s,%s,'I see. Anything else?','x',%s,'model')""", (self.call, uuid4(), line))
        self.turn(lines[-1])
        row = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
        return row and row[0]

    def test_a_short_answer_after_a_health_matter_goes_to_a_person(self):
        for lines in (("my mother has a pain", "her chest"), ("my son was playing with my medicines", "he is asleep now"),
                      ("she drank something", "from under the sink"), ("पापा को चक्कर आ रहा है", "नहीं, अब और ज़्यादा")):
            self.assertTrue(self.told(*lines), lines)

    def test_an_ordinary_answer_after_an_everyday_matter_does_not(self):
        for lines in (("my knee hurts", "yes"), ("I need a skin doctor for a rash", "tomorrow morning"), ("my father takes sugar tablets", "is there parking")):
            self.assertIsNone(self.told(*lines), lines)

    def test_only_the_question_about_danger_fails(self):
        """The first screen answers "an ordinary request", and the second question gets no answer: not a clean bill."""
        self.intent.side_effect = None
        self.intent.return_value = "other"
        self.assertEqual(self.told("he drank something from the shed and looks strange"), "Safety screening unavailable")
        self.assertIsNone(self.told("is there parking"))

    def test_a_caller_past_the_limit_is_still_read_by_the_fixed_rules(self):
        with patch.object(main, "TURNS_PER_MINUTE", 0):
            self.assertEqual(self.told("my father is unconscious"), "Urgency or distress")
            self.assertEqual(self.told("he drank something from the shed and looks strange"), "Safety screening unavailable")
            self.assertIsNone(self.told("is there parking"))


class SaidWhileTheLineWasDown(ConnectedCase):
    """The API was away for a moment. What was said then is read for danger afterwards, and for nothing else."""

    def late(self, text):
        return self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": text, "late": True}).raise_for_status().json()

    def test_a_late_yes_books_nothing_and_leaves_the_offer(self):
        self.new_call()
        self.turn("eye clinic earliest")
        before = self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
        self.assertIsNotNone(before)
        self.assertEqual(self.late("yes confirm")["reply"], "")
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertEqual(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0], before)

    def test_a_late_emergency_rings(self):
        self.new_call()
        self.assertTrue(self.late("my father is unconscious")["triage"])


# How the version of 24 December 2026 (52a375a) announces a change of a booking: it runs this whenever it starts.
BEFORE = """
CREATE OR REPLACE FUNCTION publish_booking_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(870042);
    INSERT INTO booking_updates(ref,starts) VALUES (NEW.ref,NEW.starts);
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER booking_changed AFTER INSERT OR UPDATE OF starts ON bookings
FOR EACH ROW EXECUTE FUNCTION publish_booking_change();
CREATE OR REPLACE FUNCTION publish_visit_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(870042);
    INSERT INTO booking_updates(ref,starts) SELECT ref,starts FROM bookings WHERE ref=NEW.ref;
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER visit_changed AFTER INSERT OR UPDATE OF status,follow_up ON visits
FOR EACH ROW EXECUTE FUNCTION publish_visit_change();
"""


class GoingBack(ConnectedCase):
    """The version before this one must start on this database, and every booking is announced once under either."""

    def announced(self):
        self.new_call()
        self.turn("eye clinic earliest")
        self.turn("yes confirm")
        ref = self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        return self.db.execute("SELECT count(*) FROM booking_updates WHERE ref=%s", (ref,)).fetchone()[0]

    def test_the_old_version_starts_and_so_does_this_one_again(self):
        once = self.announced()
        self.assertGreater(once, 0)
        self.db.execute(BEFORE)
        self.assertEqual(self.announced(), once, "after going back")
        with open("schema.sql", encoding="utf-8") as file:
            self.db.execute(file.read())
        self.assertEqual(self.announced(), once, "after coming forward again")
