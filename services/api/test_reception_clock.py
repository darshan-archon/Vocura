"""A clock that is set back during a call (WSL does this) must not change what was heard, agreed or done."""
import re
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from psycopg.types.json import Jsonb

from reception import events
from test_hospital_link import SERVICE
from test_reception_event import DOB, EventCase
from test_reception_shadow import ShadowCase


def later(case, seconds=20):
    """The same as a clock set back now: what the call has stored so far gets times that lie ahead of the clock."""
    case.db.execute("UPDATE turns SET at=at+make_interval(secs=>%s) WHERE call_id=%s", (seconds, case.call))


class EventClockTests(EventCase):
    def set_back(self, seconds):
        """The same as a clock that is set back now: everything stored so far is that much later than it should be."""
        move = lambda at: events.stamp(datetime.fromisoformat(at) + timedelta(seconds=seconds))
        later(self, seconds)
        state = self.one("SELECT state FROM call_runtime WHERE call_id=%s")[0]
        for turn in state["turns"].values():
            turn["at"] = move(turn["at"])
        for response in state["responses"].values():
            response["ended_at"] = response["ended_at"] and move(response["ended_at"])
        state["offer"]["made_at"] = move(state["offer"]["made_at"])
        self.db.execute("UPDATE call_runtime SET state=%s WHERE call_id=%s", (Jsonb(state), self.call))
        for revision, event in self.db.execute("SELECT revision,event FROM reception_events WHERE call_id=%s", (self.call,)).fetchall():
            event["occurred_at"] = move(event["occurred_at"])
            self.db.execute("UPDATE reception_events SET event=%s WHERE call_id=%s AND revision=%s", (Jsonb(event), self.call, revision))

    def test_a_clock_set_back_after_the_offer_does_not_refuse_the_yes(self):
        self.offer()
        self.set_back(20)
        self.assertIn("appointment is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)

    def test_a_clock_set_back_does_not_make_an_unheard_offer_heard(self):
        self.begin()
        self.say("Book an appointment with Dr Rao")
        self.say(" ".join(self.phone))
        self.say("yes")
        self.say(DOB, heard=False)
        unheard = self.key
        self.set_back(20)
        self.assertIn("Say yes confirm to book", self.say("yes confirm", heard=False))
        self.played(unheard)  # late: the offer has been read out again since, and nobody heard that to its end
        self.assertIn("Say yes confirm to book", self.say("yes confirm", heard=False))
        self.assertEqual(self.made(), [])

    def test_event_times_follow_the_order_of_arrival(self):
        self.offer()
        self.set_back(20)
        self.say("yes confirm")
        times = [at for at, in self.db.execute("""SELECT event->>'occurred_at' FROM reception_events WHERE call_id=%s
                                                  ORDER BY revision""", (self.call,))]
        self.assertEqual(times, sorted(set(times)))


class ShadowClockTests(ShadowCase):
    def test_a_move_and_a_cancellation_are_still_seen(self):
        for ask, prompt, done, tool in (("change my doctor", "yes to move it", "moved to", "move"),
                                        ("cancel my appointment", "Shall I cancel", "is cancelled", "cancel")):
            with self.subTest(tool):
                self.new_call()
                self.turn("Dr Shah")
                self.turn("yes")
                self.turn(ask)
                offered, reply = self.say(re.search(r"\d{6}", self.hospital.code_message()["body"])[0])
                if prompt not in reply:
                    offered, reply = self.say("Dr Arjun Mehta")
                self.assertIn(prompt, reply)
                self.played(offered)
                later(self)
                key, reply = self.say("yes")
                self.assertIn(done, reply)
                self.assertEqual(self.checks(key)["operation"], ("confirmed", "accepted", True))
                after, _ = self.say("thank you")
                self.assertNotIn("operation", self.checks(after))


class AudioCheckTests(ShadowCase):
    def ask(self, **body):
        return self.client.post(f"/internal/calls/{self.call}/audio-check", headers=SERVICE,
                                json={"cue": "fading_speech", **body}).json()

    def waited(self):
        self.db.execute("UPDATE call_events SET at=at-interval '15 seconds' WHERE call_id=%s AND kind='audio.check_in'", (self.call,))

    def test_an_unanswered_check_calls_staff(self):
        self.new_call()
        self.turn("where can I park?")
        later(self)
        check = self.ask()["check_id"]
        self.waited()
        self.assertEqual(self.ask(check_id=check), {"action": "review"})

    def test_an_answered_check_does_not(self):
        self.new_call()
        check = self.ask()["check_id"]
        self.db.execute("UPDATE call_events SET at=at+interval '20 seconds' WHERE call_id=%s", (self.call,))
        self.turn("where can I park?")
        self.db.execute("UPDATE call_events SET at=at-interval '35 seconds' WHERE call_id=%s", (self.call,))
        self.db.execute("UPDATE turns SET at=at-interval '40 seconds' WHERE call_id=%s", (self.call,))
        self.assertEqual(self.ask(check_id=check), {"action": "ignore"})

    def test_an_answer_stored_before_the_upgrade_still_counts(self):
        self.new_call()
        check = self.ask()["check_id"]
        self.turn("where can I park?")
        self.db.execute("UPDATE turns SET last_event=NULL WHERE call_id=%s", (self.call,))
        with patch("main.reply_for", return_value="Hello.") as reply:
            self.turn("and the pharmacy?")
        self.assertFalse(reply.call_args.kwargs["hearing_check"])
        self.db.execute("UPDATE turns SET last_event=NULL WHERE call_id=%s", (self.call,))
        self.waited()
        self.assertEqual(self.ask(check_id=check), {"action": "ignore"})

    def test_an_unanswered_check_is_seen_after_the_upgrade(self):
        self.new_call()
        self.turn("where can I park?")
        self.db.execute("UPDATE turns SET last_event=NULL WHERE call_id=%s", (self.call,))
        check = self.ask()["check_id"]
        self.db.execute("UPDATE turns SET at=at-interval '20 seconds' WHERE call_id=%s", (self.call,))
        self.waited()
        self.assertEqual(self.ask(check_id=check), {"action": "review"})


if __name__ == "__main__":
    unittest.main()
