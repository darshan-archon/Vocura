"""What staff see of a new-engine call: requests to the hospital by state, and what the caller asked for."""
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import journey
from reception import events
from test_hospital_link import ConnectedCase
from test_reception_shadow import ShadowCase

CALL = uuid4()
T0 = datetime(2026, 12, 24, 9, tzinfo=timezone.utc)


def stored(*made):
    """(event, at) rows as reception_events returns them."""
    return [(dict(events.make(kind, CALL, "voice" if kind.startswith("playback") else "api", turn_id=turn, **payload)),
             T0 + timedelta(seconds=n)) for n, (kind, turn, payload) in enumerate(made)]


def offer(tool="book", revision=1, turn=None):
    turn = turn or uuid4()
    return ("offer.made", turn, dict(offer_id="offer:" + tool, offer_revision=revision, tool=tool, digest="a" * 64,
                                     response_id=f"r:{turn}", expires_at=events.stamp(T0 + timedelta(minutes=5))))


def cleared(reason, tool="book", revision=1):
    return "offer.cleared", None, dict(offer_id="offer:" + tool, offer_revision=revision, reason=reason)


def proposed(operation, tool="book", write=True):
    return "tool.proposed", uuid4(), dict(operation_id=operation, tool=tool, digest="a" * 64, write=write,
                                          offer_id=None, offer_revision=None)


def settled(operation, outcome):
    return "operation.reconciled", None, dict(operation_id=operation, outcome=outcome)


class ActionTests(unittest.TestCase):
    def states(self, *made):
        return [(action["tool"], action["state"]) for action in journey.actions(stored(*made))]

    def test_offered_sent_and_settled_are_three_different_things(self):
        self.assertEqual(self.states(offer()), [("book", "offered")])
        self.assertEqual(self.states(offer(), proposed("o1")), [("book", "sent")])
        for outcome in ("confirmed", "rejected", "unknown"):
            self.assertEqual(self.states(offer(), proposed("o1"), settled("o1", outcome)), [("book", outcome)])
        self.assertEqual(self.states(offer(), proposed("o1"), settled("o1", "unknown"), settled("o1", "confirmed")),
                         [("book", "confirmed")])

    def test_an_offer_read_out_again_is_one_request(self):
        self.assertEqual(self.states(offer(), offer(revision=2), offer(revision=3)), [("book", "offered")])

    def test_an_offer_that_ended_says_so_and_a_new_one_is_new(self):
        self.assertEqual(self.states(offer(), cleared("expired"), offer(revision=2)), [("book", "expired"), ("book", "offered")])
        self.assertEqual(self.states(offer(), cleared("withdrawn")), [("book", "dropped")])
        self.assertEqual(self.states(offer(), ("call.closed", None, dict(reason="ended"))), [("book", "dropped")])

    def test_clearing_the_offer_that_was_sent_does_not_change_its_state(self):
        self.assertEqual(self.states(offer(), proposed("o1"), cleared("operation_rejected"), settled("o1", "rejected")),
                         [("book", "rejected")])

    def test_a_write_without_an_offer_and_a_lookup(self):
        self.assertEqual(self.states(proposed("o1", "register"), proposed("o2", "read", write=False)), [("register", "sent")])

    def test_what_was_heard_of_each_reply(self):
        one, two = uuid4(), uuid4()
        rows = stored(("playback.completed", one, dict(response_id=f"r:{one}")),
                      ("playback.interrupted", two, dict(response_id=f"r:{two}", last_completed_phrase=None)))
        self.assertEqual(journey.heard(rows), {str(one): "completed", str(two): "interrupted"})


class StaffViewTests(ShadowCase):
    def setUp(self):
        super().setUp()
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.new_call()

    def get(self, what):
        answer = self.client.get(f"/api/staff/calls/{self.call}/{what}", auth=self.desk)
        answer.raise_for_status()
        return answer.json()

    def test_a_booking_for_a_relative_is_followed_from_offer_to_confirmation(self):
        self.turn("book eye clinic for my mother tomorrow morning earliest")
        view = self.get("transcript")
        self.assertEqual([(a["tool"], a["state"]) for a in view["actions"]], [("book", "offered")])
        mother = next(note for note in view["notes"] if note["person"] == "mother")
        values = [item["value"] for item in mother["items"]]
        self.assertIn("Ophthalmology", values)
        self.assertIn("mornings", " ".join(values))
        self.assertIn("Wants to book a visit for their mother.", view["summary"]["wanted"])
        self.turn("yes book it")
        self.assertEqual([(a["tool"], a["state"]) for a in self.get("transcript")["actions"]], [("book", "confirmed")])

    def test_only_closed_words_and_catalogue_names_are_shown(self):
        self.turn("my name is Kavita Rao and my number is 9812345678, eye clinic with Dr Shah tomorrow")
        self.db.execute("""UPDATE conversation_subjects SET tasks=jsonb_set(tasks,'{0,preferences}',
            '{"department":{"value":"kavita rao","source_turn":1},"doctor":{"value":"kavita","source_turn":1},
              "period":{"value":"9812345678","source_turn":1}}') WHERE call_id=%s AND tasks<>'[]'""", (self.call,))
        found = self.get("transcript")
        shown = json.dumps([found["notes"], found.get("actions")]).lower()
        for private in ("kavita", "98123", "my name"):
            self.assertNotIn(private, shown)


class LegacyViewTests(ConnectedCase):
    def test_a_call_without_those_rows_shows_only_the_notes_of_this_version(self):
        desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        with patch("reception.orchestrator.ENGINE", "legacy"):
            self.new_call()
            self.turn("eye clinic tomorrow morning earliest")
        timeline = self.client.get(f"/api/staff/calls/{self.call}/timeline", auth=desk).json()
        self.assertEqual(set(timeline), {"call", "events", "fields"})
        transcript = self.client.get(f"/api/staff/calls/{self.call}/transcript", auth=desk).json()
        self.assertNotIn("actions", transcript)
        self.assertNotIn("not heard", {line.get("playback") for line in transcript["lines"]})  # nothing is known, so nothing is claimed
