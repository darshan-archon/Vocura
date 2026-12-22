"""The reducer against the worked examples of contract v2. See contracts/v2/README.md."""
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from reception import events, reducer
from reception import state as states

BASE = datetime(2026, 1, 5, 9, tzinfo=timezone.utc)
FIELDS = {"event.rejected": {"reason"}, "turn.process": {"turn_id", "generation"}, "playback.play": {"response_id", "generation"},
          "playback.stop": {"generation"}, "offer.readback": {"offer_id", "offer_revision"},
          "operation.send": {"operation_id", "tool", "digest"}, "operation.reconcile": {"operation_id"},
          "staff.request": {"reason", "urgent"}, "review.open": {"reason"}, "assistant.mute": set(), "assistant.unmute": set(),
          "media.close": set(), "snapshot.refresh": set()}
STATE = {"schema", "call_id", "engine", "lifecycle", "revision", "epoch", "generation", "seen", "turns", "responses", "offer", "offers", "offer_responses",
         "operations", "staff"}


def read(name):
    """The api image holds only services/api, so a synced copy wins over the original."""
    here = Path(__file__).resolve()
    path = here.parent / "reception" / name
    if not path.is_file():
        path = here.parents[2] / "contracts" / "v2" / name
    return json.loads(path.read_text(encoding="utf-8"))


def uid(*parts):
    return str(uuid5(NAMESPACE_URL, "/".join(map(str, parts))))


def moment(seconds):
    return events.stamp(BASE + timedelta(seconds=seconds))


def expand(sequence, call):
    made = []
    for i, short in enumerate(sequence["events"]):
        if "same_as" in short:
            made.append(copy.deepcopy(made[short["same_as"]]))
            continue
        rules = events.KINDS[short["kind"]]["payload"]
        payload = {**{k: None for k, rule in rules.items() if rule.endswith("?")}, **short["payload"]}
        if "digest" in payload:  # one letter in the file stands for the whole digest
            payload["digest"] *= 64
        if "expires_at" in payload:
            payload["expires_at"] = moment(payload["expires_at"])
        made.append(events.validate({"schema": 1, "event_id": uid(sequence["name"], i), "call_id": short.get("call", call),
            "turn_id": uid(sequence["name"], short["turn"]) if "turn" in short else None, "kind": short["kind"],
            "source": short["source"], "ownership_epoch": short["epoch"], "generation": short["generation"], "source_seq": i,
            "occurred_at": moment(short["at"]), "payload": payload}))
    return made


def lookup(state, sequence, path, expected):
    """The actual and expected value at a dotted path. Turn labels and seconds are expanded."""
    parts = path.split(".")
    if parts[0] == "turns" and len(parts) > 1:
        parts[1] = uid(sequence, parts[1])
    for part in parts:
        state = state[part]
    if parts[-1] == "turn_id" and expected is not None:
        expected = uid(sequence, expected)
    if parts[-1] in ("at", "ended_at", "expires_at") and expected is not None:
        expected = moment(expected)
    return state, expected


class SequenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = read("sequences.json")
        cls.call, cls.sequences = data["call_id"], data["sequences"]

    def run_events(self, made, twice=False, restart=False):
        state, effects = states.initial(self.call, "shadow"), []
        for event in made:
            before = copy.deepcopy((state, event))
            after, out = reducer.reduce(state, event)
            self.assertEqual((state, event), before, "reduce changed its input")
            if twice:
                again, extra = reducer.reduce(after, event)
                self.assertEqual((again, extra), (after, []), "a redelivery did something")
                after = again
            if restart:
                saved = states.dumps(after)
                after = states.loads(saved)
                self.assertEqual(states.dumps(after), saved)
            state = after
            effects.append(out)
        return state, effects

    def check_shape(self, event, effects, state):
        self.assertEqual(set(state), STATE)
        for n, effect in enumerate(effects):
            kind = effect["kind"]
            self.assertEqual(effect["id"], f"{event['event_id']}:{n}")
            self.assertEqual(set(effect), {"id", "kind"} | FIELDS[kind], kind)
            if kind == "turn.process":
                self.assertEqual(effect["turn_id"], event["turn_id"])
            for name in ("response_id", "operation_id", "offer_id", "digest"):
                if name in effect and name in event["payload"]:
                    self.assertEqual(effect[name], event["payload"][name], kind)

    def test_effects_and_state(self):
        for sequence in self.sequences:
            with self.subTest(sequence["name"]):
                made = expand(sequence, self.call)
                self.assertEqual(len(made), len(sequence["effects"]))
                state, effects = states.initial(self.call, "shadow"), []
                for event in made:
                    state, out = reducer.reduce(state, event)
                    self.check_shape(event, out, state)
                    effects.append([e["kind"] + (":" + e["reason"] if e["kind"] == "event.rejected" else "") for e in out])
                self.assertEqual(list(enumerate(effects)), list(enumerate(sequence["effects"])))
                for path, expected in sequence["state"].items():
                    actual, expected = lookup(state, sequence["name"], path, expected)
                    self.assertEqual(actual, expected, path)

    def test_duplicate_delivery_changes_nothing(self):
        for sequence in self.sequences:
            with self.subTest(sequence["name"]):
                made = expand(sequence, self.call)
                self.assertEqual(self.run_events(made, twice=True), self.run_events(made))

    def test_restart_after_every_event_gives_the_same_bytes(self):
        for sequence in self.sequences:
            with self.subTest(sequence["name"]):
                made = expand(sequence, self.call)
                state, effects = self.run_events(made)
                resumed, again = self.run_events(made, restart=True)
                self.assertEqual((states.dumps(resumed), again), (states.dumps(state), effects))


class FixtureTests(unittest.TestCase):
    def test_the_api_accepts_and_refuses_the_fixtures(self):
        fixtures = read("fixtures.json")
        for case in fixtures["valid"]:
            with self.subTest(case["name"]):
                self.assertEqual(events.validate(case["event"]), case["event"])
        for case in fixtures["invalid"]:
            with self.subTest(case["name"]):
                with self.assertRaises(events.Invalid) as refused:
                    events.validate(case["event"])
                self.assertEqual(str(refused.exception), case["field"])


if __name__ == "__main__":
    unittest.main()
