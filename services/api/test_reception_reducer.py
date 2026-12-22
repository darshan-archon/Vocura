"""The reception reducer, tested rule by rule against contracts/v2/README.md."""
import ast
import json
import random
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from uuid import UUID

from reception import actions, events, reducer
from reception.state import CONSENT_TOOLS, MUTED_PHASES, PHASES, STATUS_RANK, dumps, initial, loads

CALL, OTHER_CALL = str(UUID(int=1)), str(UUID(int=2))
A, B = "a" * 64, "b" * 64
KINDS = events.KINDS


def turn(n):
    return str(UUID(int=1000 + n))


def at(second):
    return f"2026-01-01T{second // 3600:02d}:{second // 60 % 60:02d}:{second % 60:02d}.000000Z"


def kinds(effects):
    return [e["kind"] for e in effects]


class Call:
    """Drives one call, and checks on every step what must hold for any event."""

    def __init__(self, test):
        self.test, self.state, self.clock, self.last, self.log = test, initial(CALL, "v2"), 0, None, []

    def event(self, kind, source=None, turn_id=None, epoch=None, generation=None, second=None, call_id=CALL, **payload):
        self.clock = self.clock + 1 if second is None else second
        rule = KINDS[kind]
        # Not events.make: its `epoch` argument hides the payload field of owner.changed.
        if "new_epoch" in payload:
            payload["epoch"] = payload.pop("new_epoch")
        payload = {**{field: None for field, spec in rule["payload"].items() if spec.endswith("?")}, **payload}
        return events.validate({
            "schema": 1, "event_id": str(UUID(int=10**6 + len(self.log))), "call_id": call_id,
            "turn_id": turn(1) if turn_id is None and rule.get("turn") else turn_id, "kind": kind,
            "source": source or rule["sources"][0], "source_seq": len(self.log),
            "ownership_epoch": self.state["epoch"] if epoch is None else epoch,
            "generation": self.state["generation"] if generation is None else generation,
            "occurred_at": at(self.clock), "payload": payload})

    def apply(self, event):
        test, before = self.test, deepcopy((self.state, event))
        state, effects = reducer.reduce(self.state, event)
        test.assertEqual((self.state, event), before, "inputs changed")
        test.assertEqual(reducer.reduce(loads(dumps(self.state)), event), (state, effects), "restart differs")
        test.assertEqual(loads(dumps(state)), state)
        test.assertEqual([e["id"] for e in effects], [f"{event['event_id']}:{n}" for n in range(len(effects))])
        test.assertEqual(state["revision"], len(state["seen"]))
        test.assertEqual(state["staff"]["muted"], state["staff"]["phase"] in MUTED_PHASES)
        test.assertEqual(reducer.reduce(state, event), (state, []), "a repeat did something")
        if "event.rejected" in kinds(effects):
            test.assertEqual(kinds(effects).count("event.rejected"), 1)
            test.assertEqual({**state, "seen": 0, "revision": 0}, {**self.state, "seen": 0, "revision": 0})
        self.state, self.last = state, event
        self.log.append(event)
        return [{k: v for k, v in e.items() if k != "id"} for e in effects]

    def do(self, kind, **fields):
        return self.apply(self.event(kind, **fields))

    # Shorthands
    def turn(self, n, digest=A, interrupted=False, **fields):
        return self.do("turn.submitted", turn_id=turn(n), digest=digest, interrupted=interrupted, **fields)

    def approve(self, response_id="r1", protected=False, **fields):
        return self.do("response.approved", response_id=response_id, protected=protected, **fields)

    def play(self, status, response_id="r1", **fields):
        return self.do("playback." + status, response_id=response_id, **fields)

    def offer(self, offer_id="o1", revision=1, response_id="r1", expires=1000, tool="book", digest=A, **fields):
        return self.do("offer.made", offer_id=offer_id, offer_revision=revision, response_id=response_id, tool=tool, digest=digest,
                       expires_at=at(expires), **fields)

    def propose(self, operation_id="op1", tool="book", digest=A, write=True, offer_id="o1", revision=1, n=2, **fields):
        return self.do("tool.proposed", operation_id=operation_id, tool=tool, digest=digest, write=write,
                       offer_id=offer_id, offer_revision=revision, turn_id=turn(n), **fields)

    def settle(self, outcome, operation_id="op1"):
        return self.do("operation.reconciled", operation_id=operation_id, outcome=outcome)

    def staff(self, kind, attempt="t1", **fields):
        return self.do(kind, attempt=attempt, **fields)

    def close(self):
        return self.do("call.closed", reason="ended")

    @property
    def phase(self):
        return self.state["staff"]["phase"]


class Base(unittest.TestCase):
    def setUp(self):
        self.call = Call(self)

    def rejected(self, effects, reason, *more):
        self.assertEqual(effects[0], {"kind": "event.rejected", "reason": reason})
        self.assertEqual(kinds(effects[1:]), list(more))

    def heard_offer(self, call=None, source="voice"):
        """Turn 1, an offer the caller heard to the end, then turn 2 answering it."""
        call = call or self.call
        call.turn(1)
        call.approve()
        call.offer()
        call.play("started")
        call.play("completed")
        call.turn(2, source=source)
        return call

    def in_phase(self, phase, reason="caller_asked"):
        call = Call(self)
        if phase == "none":
            return call
        call.do("staff.requested", reason=reason)
        if phase == "review":
            call.close()
        elif phase == "resolved":
            call.do("staff.resolved")
        else:
            path = {"requested": [], "claimed": ["staff.accepted"], "checking": ["staff.accepted", "media.checking"],
                    "connected": ["staff.accepted", "media.checking", "staff.connected"],
                    "recovering": ["staff.accepted", "media.checking", "staff.connected", "media.lost"]}[phase]
            for kind in path:
                call.staff(kind)
        self.assertEqual(call.phase, phase)
        return call


class Modules(unittest.TestCase):
    def test_contract_and_code_agree(self):
        self.assertEqual(set(reducer.HANDLERS), set(KINDS))
        self.assertEqual(CONSENT_TOOLS, set(events.CONTRACT["consent_tools"]))

    def test_effects_refuse_unknown_kinds_and_fields(self):
        self.assertEqual(actions.effect("x:0", "media.close"), {"id": "x:0", "kind": "media.close"})
        for kind, fields in (("media.open", {}), ("media.close", {"reason": "a"}), ("event.rejected", {})):
            with self.assertRaises(ValueError):
                actions.effect("x:0", kind, **fields)

    def test_state_json(self):
        state = initial(CALL, "v2")
        self.assertEqual(set(state), {"schema", "call_id", "engine", "lifecycle", "revision", "epoch", "generation",
                                      "seen", "turns", "responses", "offer", "offers", "offer_responses", "operations", "staff"})
        self.assertEqual(dumps({"b": 1, "a": [1, 2]}), '{"a":[1,2],"b":1}')
        self.assertEqual(loads(dumps(state)), state)
        with self.assertRaises(ValueError):
            dumps({"a": float("nan")})

    def test_imports(self):
        banned = {"time", "random", "socket", "http", "urllib", "os", "logging"}
        own = {"reception.state", "reception.actions", "reception.reducer"}
        for name in ("state", "actions", "reducer"):
            tree = ast.parse((Path(reducer.__file__).with_name(name + ".py")).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    self.assertEqual(node.level, 0)
                    modules = [node.module]
                    if node.module == "reception":
                        modules = ["reception." + alias.name for alias in node.names]
                else:
                    continue
                for module in modules:
                    top = module.split(".")[0]
                    self.assertTrue(module in own or top in sys.stdlib_module_names, module)
                    self.assertNotIn(top, banned)


class Envelope(Base):
    def test_duplicate_returns_the_same_state(self):
        self.call.turn(1)
        state, effects = reducer.reduce(self.call.state, self.call.last)
        self.assertIs(state, self.call.state)
        self.assertEqual(effects, [])

    def test_duplicate_is_checked_before_everything(self):
        self.call.turn(1)
        repeat = {**self.call.last, "call_id": OTHER_CALL}
        self.assertEqual(reducer.reduce(self.call.state, repeat), (self.call.state, []))

    def test_rejection_counts_as_seen(self):
        self.rejected(self.call.do("staff.resolved", call_id=OTHER_CALL), "wrong_call")
        self.assertEqual((self.call.state["revision"], len(self.call.state["seen"])), (1, 1))

    def test_wrong_call_comes_before_owner(self):
        self.rejected(self.call.play("started", call_id=OTHER_CALL, epoch=9), "wrong_call")

    def test_owner(self):
        call = self.call
        self.assertEqual(call.do("owner.changed", new_epoch=2),
                         [{"kind": "playback.stop", "generation": 1}, {"kind": "snapshot.refresh"}])
        self.assertEqual((call.state["epoch"], call.state["generation"]), (2, 1))
        self.rejected(call.turn(1, epoch=1), "stale_owner")
        self.rejected(call.turn(1, epoch=3), "unknown_owner", "snapshot.refresh")
        self.assertEqual(kinds(call.turn(1, epoch=0, source="typed")), ["turn.process"])
        self.assertEqual(kinds(call.turn(2, epoch=2)), ["turn.process"])
        for epoch in (1, 2):
            self.rejected(call.do("owner.changed", new_epoch=epoch), "stale_owner")

    def test_owner_is_checked_on_a_closed_call(self):
        self.call.close()
        self.rejected(self.call.play("started", epoch=1), "unknown_owner", "snapshot.refresh")

    def test_closed_call(self):
        allowed = {"operation.reconciled", "staff.resolved", "safety.urgent"}
        samples = sample_payloads()
        for kind in KINDS:
            call = Call(self)
            call.close()
            effects = call.do(kind, **samples[kind])
            closed = {"kind": "event.rejected", "reason": "call_closed"} in effects
            self.assertEqual(closed, kind not in allowed and not kind.startswith("playback."), kind)


def sample_payloads():
    values = {"id": "x1", "id?": None, "code": "some_reason", "digest": A, "int": 1, "int?": None, "time": at(900),
              "bool": True, "tool": "book", "outcome": "unknown"}
    return {kind: {"new_epoch" if field == "epoch" else field: values[rule] for field, rule in spec["payload"].items()}
            for kind, spec in KINDS.items()}


class Turns(Base):
    def test_new_turn(self):
        self.assertEqual(self.call.turn(1, second=5), [{"kind": "turn.process", "turn_id": turn(1), "generation": 1}])
        self.assertEqual(self.call.state["turns"][turn(1)],
                         {"digest": A, "interrupted": False, "source": "voice", "at": at(5), "order": 1})
        self.call.turn(2, source="typed")
        self.assertEqual(self.call.state["turns"][turn(2)]["order"], 2)

    def test_known_turn(self):
        self.call.turn(1)
        self.assertEqual(self.call.turn(1), [])
        self.rejected(self.call.turn(1, digest=B), "turn_conflict")
        self.rejected(self.call.turn(1, interrupted=True), "turn_conflict")
        self.assertEqual(self.call.state["generation"], 1)

    def test_stops_what_is_playing(self):
        for status, protected, stops in ((None, False, True), ("started", False, True), ("completed", False, False),
                                         ("unknown", False, False), ("interrupted", False, False),
                                         (None, True, False), ("started", True, False)):
            with self.subTest(status=status, protected=protected):
                call = Call(self)
                call.turn(1)
                call.approve(protected=protected)
                if status:
                    call.play(status)
                effects = call.turn(2)
                self.assertEqual(kinds(effects), ["playback.stop"] * stops + ["turn.process"])
                self.assertEqual({e["generation"] for e in effects}, {call.state["generation"]})

    def test_muted_turn_is_stored_not_processed(self):
        call = self.in_phase("connected")
        self.assertEqual(call.turn(1), [])
        self.assertIn(turn(1), call.state["turns"])


class Responses(Base):
    def test_approved(self):
        self.call.turn(1)
        self.assertEqual(self.call.approve(), [{"kind": "playback.play", "response_id": "r1", "generation": 1}])
        self.assertEqual(self.call.state["responses"]["r1"],
                         {"turn_id": turn(1), "protected": False, "status": "approved", "ended_at": None})
        self.assertEqual(self.call.approve(), [])
        self.assertEqual(self.call.approve(generation=0), [])

    def test_stale_generation(self):
        self.call.turn(1)
        self.rejected(self.call.approve(generation=0), "stale_generation")
        self.assertEqual(self.call.approve(generation=0, protected=True),
                         [{"kind": "playback.play", "response_id": "r1", "generation": 1}])

    def test_muted(self):
        call = self.in_phase("checking")
        self.rejected(call.approve(generation=0), "stale_generation")
        self.assertEqual(call.approve(), [])
        self.assertEqual(call.state["responses"]["r1"]["status"], "approved")
        self.assertEqual(call.approve("r2", protected=True), [])

    def test_receipt_before_approval(self):
        for muted in (False, True):
            call = self.in_phase("connected") if muted else Call(self)
            self.assertEqual(call.play("completed", second=50), [])
            self.assertEqual(call.state["responses"]["r1"],
                             {"turn_id": None, "protected": False, "status": "completed", "ended_at": at(50)})
            self.assertEqual(call.approve(protected=True), [])
            self.assertEqual(call.state["responses"]["r1"],
                             {"turn_id": turn(1), "protected": True, "status": "completed", "ended_at": at(50)})

    def test_status_only_moves_up(self):
        order = sorted(STATUS_RANK, key=STATUS_RANK.get)
        self.assertEqual(order, ["approved", "started", "completed", "unknown", "interrupted"])
        for first in order[1:]:
            for second in order[1:]:
                call = Call(self)
                call.play(first, second=10)
                generation = call.state["generation"]
                self.assertEqual(call.play(second, second=20), [])
                response = call.state["responses"]["r1"]
                raised = STATUS_RANK[second] > STATUS_RANK[first]
                self.assertEqual(response["status"], second if raised else first)
                ended = None if response["status"] == "started" else at(20 if raised else 10)
                self.assertEqual(response["ended_at"], ended)
                self.assertEqual(call.state["generation"] - generation, int(raised and second == "interrupted"))

    def test_late_completion_after_interruption(self):
        self.call.turn(1)
        self.call.approve()
        self.call.play("interrupted")
        self.call.play("completed")
        self.assertEqual(self.call.state["responses"]["r1"]["status"], "interrupted")
        self.assertEqual(self.call.state["generation"], 2)

    def test_interruption_after_close_keeps_the_generation(self):
        self.call.close()
        self.assertEqual(self.call.play("interrupted"), [])
        self.assertEqual(self.call.state["responses"]["r1"]["status"], "interrupted")
        self.assertEqual(self.call.state["generation"], 1)


class Offers(Base):
    def clear(self, offer_id="o1", revision=1):
        return self.call.do("offer.cleared", offer_id=offer_id, offer_revision=revision, reason="changed")

    def test_made(self):
        self.rejected(self.call.offer(), "stale_turn")  # nobody has spoken yet
        self.call.turn(1)
        self.assertEqual(self.call.offer(revision=2), [])
        self.assertEqual(self.call.state["offer"], {
            "offer_id": "o1", "offer_revision": 2, "tool": "book", "digest": A, "response_id": "r1", "turn_id": turn(1),
            "made_at": self.call.last["occurred_at"], "expires_at": at(1000)})
        self.rejected(self.call.offer(revision=2), "stale_offer")
        self.rejected(self.call.offer(revision=1), "stale_offer")
        self.assertEqual(self.call.offer(revision=3, response_id="r2"), [])
        self.assertEqual(self.call.offer("o2", revision=1, response_id="r3"), [])
        self.assertEqual(self.call.state["offer"]["offer_id"], "o2")
        self.rejected(self.call.offer(revision=3), "stale_offer")
        self.call.turn(2)
        self.rejected(self.call.offer(revision=4), "stale_turn")

    def test_one_response_carries_one_offer(self):
        self.call.turn(1)
        self.call.offer()
        self.rejected(self.call.offer(revision=2, digest=B), "response_reused")
        self.rejected(self.call.offer("o2"), "response_reused")
        self.assertEqual(self.call.state["offer"]["digest"], A)

    def test_no_offer_while_staff_or_urgent(self):
        for phase in ("checking", "connected", "recovering"):
            call = self.in_phase(phase)
            call.turn(1)
            self.rejected(call.offer(), "staff_in_control")
            call.staff("staff.handback")
            self.assertIsNone(call.state["offer"])
        self.call.do("safety.urgent", reason="chest_pain")
        self.call.turn(1)
        self.rejected(self.call.offer(), "urgent_open")

    def test_cleared(self):
        self.call.turn(1)
        self.call.offer(revision=2)
        self.rejected(self.clear(revision=1), "stale_offer")
        self.assertEqual(self.clear("o2"), [])
        self.assertEqual(self.call.state["offer"]["offer_id"], "o1")
        self.assertEqual(self.clear(revision=2), [])
        self.assertIsNone(self.call.state["offer"])
        for offer_id, revision in (("o1", 2), ("o2", 1)):  # withdrawn, the second before it was made
            self.rejected(self.call.offer(offer_id, revision=revision), "stale_offer")

    def test_staff_involvement_ends_the_offer(self):
        for steps in ((("staff.requested", {"reason": "caller_asked"}),), (("safety.urgent", {"reason": "chest_pain"}),),
                      (("staff.accepted", {"attempt": "t1"}),)):
            call = self.heard_offer(Call(self))
            for kind, payload in steps:
                call.do(kind, **payload)
            self.assertIsNone(call.state["offer"], steps)


class Tools(Base):
    SEND = [{"kind": "operation.send", "operation_id": "op1", "tool": "book", "digest": A}]

    def test_consented_write(self):
        for source in ("voice", "typed"):
            call = self.heard_offer(Call(self), source)
            self.assertEqual(call.propose(), self.SEND)
            self.assertIsNone(call.state["offer"])
            self.assertEqual(call.state["operations"]["op1"], {"tool": "book", "digest": A, "write": True,
                                                               "turn_id": turn(2), "status": "pending", "unknowns": 0})

    def test_same_operation_twice(self):
        call = self.heard_offer()
        call.propose()
        self.assertEqual(call.propose(), [])
        self.rejected(call.propose(digest=B), "operation_conflict")
        self.rejected(call.propose(tool="move"), "operation_conflict")
        call.settle("confirmed")
        self.assertEqual(call.propose(), [])

    def test_read(self):
        self.assertEqual(kinds(self.call.propose(tool="read", write=False, n=9)), ["operation.send"])
        self.assertFalse(self.call.state["operations"]["op1"]["write"])
        self.assertEqual(kinds(self.call.propose("op2", tool="read", write=False)), ["operation.send"])

    def test_invalid_tool(self):
        call = self.heard_offer()
        for tool in sorted(CONSENT_TOOLS):
            self.rejected(call.propose(tool=tool, write=False), "invalid_tool")
        self.rejected(call.propose(tool="read", write=True), "invalid_tool")

    def test_staff_in_control(self):
        for phase in sorted(MUTED_PHASES):
            call = self.in_phase(phase)
            call.turn(1)
            self.rejected(call.propose(tool="callback", n=1), "staff_in_control")

    def test_one_write_at_a_time(self):
        call = self.call
        call.turn(1)
        call.propose(tool="read", write=False, operation_id="r", n=1)
        self.assertEqual(kinds(call.propose(tool="register", n=1)), ["operation.send"])
        self.rejected(call.propose("op2", tool="callback", n=1), "operation_outstanding")
        call.settle("unknown")
        self.rejected(call.propose("op2", tool="callback", n=1), "operation_outstanding")
        call.settle("rejected")
        self.assertEqual(kinds(call.propose("op2", tool="callback", n=1)), ["operation.send"])

    def test_stale_turn(self):
        call = self.heard_offer()
        self.rejected(call.propose(n=1), "stale_turn")
        self.rejected(call.propose(n=9), "stale_turn")

    def test_plain_write_needs_and_keeps_no_offer(self):
        call = self.heard_offer()
        self.assertEqual(kinds(call.propose(tool="send_code", offer_id=None, revision=None)), ["operation.send"])
        self.assertIsNotNone(call.state["offer"])

    def test_offer_mismatch(self):
        call = self.heard_offer()
        for offer_id, revision in (("o2", 1), ("o1", 2), (None, None), ("o1", None)):
            self.rejected(call.propose(offer_id=offer_id, revision=revision), "offer_mismatch")
        self.rejected(call.propose(tool="cancel"), "offer_mismatch")
        self.rejected(call.propose(digest=B), "offer_mismatch")
        call.do("offer.cleared", offer_id="o1", offer_revision=1, reason="changed")
        self.rejected(call.propose(offer_id=None, revision=None), "offer_mismatch")

    def test_offer_expired(self):
        call = self.heard_offer()
        for second in (1000, 1001):
            effects = call.propose(second=second)
            self.rejected(effects, "offer_expired", "offer.readback")
            self.assertEqual(effects[1], {"kind": "offer.readback", "offer_id": "o1", "offer_revision": 1})
        self.assertEqual(call.propose(second=999), self.SEND)

    def test_no_fresh_consent(self):
        self.call.turn(1)
        self.call.approve()
        self.call.offer()
        self.call.play("completed")
        self.rejected(self.call.propose(n=1), "no_fresh_consent")

    def test_an_answer_from_before_the_offer_is_not_consent(self):
        for second, sent in ((29, False), (30, False), (31, True)):
            call = Call(self)
            call.turn(1)
            call.approve()
            call.offer(second=30)
            call.turn(2, source="typed", second=second)
            effects = call.propose(second=40)
            self.assertEqual(effects == self.SEND, sent)
            if not sent:
                self.rejected(effects, "no_fresh_consent")

    def test_hearing_an_earlier_reply_is_not_hearing_the_offer(self):
        call = self.call
        call.turn(1)
        call.approve()
        call.play("completed")
        call.turn(2)
        self.assertEqual(call.offer(turn_id=turn(2)), [])  # cites r1, which was played before this offer existed
        call.turn(3)
        self.rejected(call.propose(n=3), "offer_unheard", "offer.readback")

    def test_interrupted_turn(self):
        for source in ("voice", "typed"):
            call = Call(self)
            call.turn(1)
            call.offer()
            call.play("completed")
            call.turn(2, interrupted=True, source=source)
            self.rejected(call.propose(), "offer_unheard", "offer.readback")

    def test_offer_must_be_heard(self):
        for status in (None, "started", "unknown", "interrupted"):
            for source in ("voice", "typed"):
                with self.subTest(status=status, source=source):
                    call = Call(self)
                    call.turn(1)
                    call.approve()
                    call.offer()
                    if status:
                        call.play(status)
                    call.turn(2, source=source)
                    if source == "typed":
                        self.assertEqual(call.propose(), self.SEND)
                    else:
                        self.rejected(call.propose(), "offer_unheard", "offer.readback")

    def test_offer_heard_no_later_than_the_answer(self):
        for ended, heard in ((49, True), (50, True), (51, False)):
            call = Call(self)
            call.turn(1)
            call.approve()
            call.offer()
            call.turn(2, second=50)
            call.play("completed", second=ended)
            effects = call.propose(second=60)
            self.assertEqual(effects == self.SEND, heard)
            if not heard:
                self.rejected(effects, "offer_unheard", "offer.readback")

    def test_only_an_approved_response_counts_as_heard(self):
        for source in ("voice", "typed"):
            call = Call(self)
            call.turn(1)
            call.offer()
            call.play("completed")
            call.turn(2, source=source)
            self.rejected(call.propose(), "offer_unheard", "offer.readback")

    def test_an_offer_made_after_the_reply_ended_was_not_heard(self):
        self.call.turn(1)
        self.call.approve()
        self.call.play("completed")
        self.call.offer()
        self.call.turn(2)
        self.rejected(self.call.propose(), "offer_unheard", "offer.readback")

    def test_an_open_urgent_request_stops_every_write(self):
        call = self.heard_offer()
        call.do("safety.urgent", reason="chest_pain")
        self.rejected(call.propose(), "urgent_open")

    def test_only_read_is_not_a_write(self):
        self.call.turn(1)
        for tool in events.CONTRACT["tools"]:
            effects = self.call.propose(tool=tool, write=tool == "read")
            self.assertEqual(effects[0].get("reason"), "invalid_tool", tool)

    def test_first_failure_wins(self):
        call = self.in_phase("connected")
        self.rejected(call.propose(n=9), "staff_in_control")
        call = Call(self)
        call.turn(1)
        call.offer()
        call.turn(2, interrupted=True)
        self.rejected(call.propose(offer_id="o9", second=2000), "offer_mismatch")
        self.rejected(call.propose(second=2000), "offer_expired", "offer.readback")


class Reconciling(Base):
    def test_unknown_operation(self):
        self.rejected(self.call.settle("confirmed"), "unknown_operation")

    def test_outcomes(self):
        for outcome, other in (("confirmed", "rejected"), ("rejected", "confirmed")):
            call = self.heard_offer(Call(self))
            call.propose()
            self.assertEqual(call.settle(outcome), [])
            self.assertEqual(call.settle(outcome), [])
            self.rejected(call.settle(other), "operation_settled")
            self.rejected(call.settle("unknown"), "operation_settled")
            self.assertEqual(call.state["operations"]["op1"]["status"], outcome)

    def test_unknown_outcomes(self):
        call = self.heard_offer()
        call.propose()
        self.assertEqual(call.settle("unknown"), [{"kind": "operation.reconcile", "operation_id": "op1"}])
        for count in (2, 3):
            self.assertEqual(call.settle("unknown"), [{"kind": "review.open", "reason": "operation_unknown"}])
            self.assertEqual(call.state["operations"]["op1"]["unknowns"], count)
        self.assertEqual(call.settle("confirmed"), [])
        self.assertEqual(call.state["operations"]["op1"]["status"], "confirmed")

    def test_result_after_close(self):
        call = self.heard_offer()
        call.propose()
        call.close()
        self.assertEqual(kinds(call.settle("unknown")), ["operation.reconcile"])
        self.assertEqual(call.settle("confirmed"), [])
        self.assertEqual(call.state["operations"]["op1"]["status"], "confirmed")


class Closing(Base):
    def test_close(self):
        call = self.heard_offer()
        self.assertEqual(call.close(), [{"kind": "media.close"}])
        self.assertEqual((call.state["lifecycle"], call.state["offer"], call.state["generation"]), ("closed", None, 3))
        self.rejected(call.close(), "call_closed")

    def test_open_writes_in_id_order(self):
        state = initial(CALL, "v2")
        for key, status, write in (("z", "pending", True), ("b", "unknown", True), ("a", "confirmed", True),
                                   ("c", "rejected", True), ("d", "pending", False)):
            state["operations"][key] = {"tool": "callback" if write else "read", "digest": A, "write": write,
                                        "turn_id": turn(1), "status": status, "unknowns": 0}
        self.call.state = state
        self.assertEqual(self.call.close(), [{"kind": "media.close"},
                                             {"kind": "operation.reconcile", "operation_id": "b"},
                                             {"kind": "operation.reconcile", "operation_id": "z"}])

    def test_staff_phase(self):
        for phase in PHASES:
            if phase == "review":
                continue
            call = self.in_phase(phase)
            effects = call.close()
            if phase in ("none", "resolved"):
                self.assertEqual((effects, call.phase), ([{"kind": "media.close"}], phase))
            else:
                self.assertEqual(effects, [{"kind": "media.close"}, {"kind": "review.open", "reason": "caller_asked"}])
                self.assertEqual((call.phase, call.state["staff"]["attempt"]), ("review", None))


class Staff(Base):
    def test_requested(self):
        for phase in PHASES[:-2] + ("resolved",):
            call = self.in_phase(phase)
            before = call.state["staff"]
            effects = call.do("staff.requested", reason="second")
            if phase in ("none", "resolved"):
                self.assertEqual(effects, [{"kind": "staff.request", "reason": "second", "urgent": False}])
                self.assertEqual(call.state["staff"], {"phase": "requested", "attempt": None, "urgent": False,
                                                       "reason": "second", "muted": False})
            else:
                self.assertEqual((effects, call.state["staff"]), ([], before))

    def test_urgent_on_an_active_call(self):
        for phase in PHASES[:-2] + ("resolved",):
            call = self.in_phase(phase)
            before, generation = call.state["staff"], call.state["generation"]
            self.assertEqual(call.do("safety.urgent", reason="chest_pain"),
                             [{"kind": "playback.stop", "generation": generation + 1},
                              {"kind": "staff.request", "reason": "chest_pain", "urgent": True}])
            target = "requested" if phase in ("none", "resolved") else phase
            self.assertEqual(call.state["staff"], {**before, "phase": target, "urgent": True, "reason": "chest_pain"})
            self.assertEqual(call.do("safety.urgent", reason="other"), [])
            self.assertEqual(call.state["staff"]["reason"], "chest_pain")
            self.assertEqual(call.state["generation"], generation + 1)

    def test_urgent_on_a_closed_call(self):
        for phase in ("none", "resolved", "review"):
            call = self.in_phase(phase)
            if phase != "review":
                call.close()
            generation = call.state["generation"]
            self.assertEqual(call.do("safety.urgent", reason="chest_pain"),
                             [{"kind": "review.open", "reason": "chest_pain"}])
            self.assertEqual((call.phase, call.state["staff"]["urgent"]), ("review", True))
            self.assertEqual(call.do("safety.urgent", reason="chest_pain"), [])
            self.assertEqual(call.state["generation"], generation)

    def test_accepted(self):
        for phase in PHASES:
            if phase == "review":
                continue
            call = self.in_phase(phase)
            if phase in ("none", "resolved", "requested"):
                self.assertEqual(call.staff("staff.accepted", "t7"), [])
                self.assertEqual((call.phase, call.state["staff"]["attempt"]), ("claimed", "t7"))
            else:
                self.assertEqual(call.staff("staff.accepted"), [])
                self.rejected(call.staff("staff.accepted", "t7"), "stale_attempt")
                self.assertEqual(call.phase, phase)

    def test_attempt_steps(self):
        unmute = ["assistant.unmute"]
        steps = {
            "media.checking": ("checking", {"claimed": ["playback.stop", "assistant.mute"]}),
            "staff.connected": ("connected", {"checking": [], "recovering": []}),
            "media.lost": ("recovering", {"connected": []}),
            "staff.failed": ("requested", {"claimed": ["staff.request"], "checking": ["staff.request"] + unmute,
                                           "recovering": ["staff.request"] + unmute}),
            "staff.handback": ("none", {"claimed": [], "checking": unmute, "connected": unmute,
                                        "recovering": unmute}),
        }
        for kind, (target, sources) in steps.items():
            for phase in ("none", "requested", "claimed", "checking", "connected", "recovering", "resolved"):
                with self.subTest(kind=kind, phase=phase):
                    call = self.in_phase(phase)
                    generation = call.state["generation"]
                    self.rejected(call.staff(kind, "t9"), "stale_attempt")
                    effects = call.staff(kind)
                    if phase in ("none", "requested", "resolved"):
                        self.rejected(effects, "stale_attempt")
                    elif phase in sources:
                        self.assertEqual((kinds(effects), call.phase), (sources[phase], target))
                        self.assertEqual(call.state["generation"] - generation, int(kind == "media.checking"))
                        kept = "t1" if target in MUTED_PHASES else None
                        self.assertEqual(call.state["staff"]["attempt"], kept)
                    elif phase == target:
                        self.assertEqual(effects, [])
                    else:
                        self.rejected(effects, "invalid_transition")

    def test_failed_keeps_urgency_and_names_a_reason(self):
        self.call.staff("staff.accepted")
        self.assertEqual(self.call.staff("staff.failed"),
                         [{"kind": "staff.request", "reason": "connection_failed", "urgent": False}])
        self.assertEqual(self.call.state["staff"]["reason"], "connection_failed")
        call = self.in_phase("claimed")
        call.do("safety.urgent", reason="chest_pain")
        self.assertEqual(call.staff("staff.failed"), [{"kind": "staff.request", "reason": "chest_pain", "urgent": True}])

    def test_handback_clears_everything(self):
        call = self.in_phase("connected")
        call.do("safety.urgent", reason="chest_pain")
        call.staff("staff.handback")
        self.assertEqual(call.state["staff"], initial(CALL, "v2")["staff"])

    def test_resolved(self):
        for phase in PHASES:
            call = self.in_phase(phase)
            effects = call.do("staff.resolved")
            self.assertEqual(kinds(effects), ["assistant.unmute"] if phase in MUTED_PHASES else [])
            self.assertEqual(call.phase, "none" if phase == "none" else "resolved")
            self.assertEqual((call.state["staff"]["attempt"], call.state["staff"]["urgent"]), (None, False))


class Sequences(Base):
    def test_duplicate_delivery_of_every_kind(self):
        samples = sample_payloads()
        for kind in KINDS:
            call = self.in_phase("claimed")
            payload = {**samples[kind], **({"attempt": "t1"} if "attempt" in samples[kind] else {})}
            event = call.event(kind, **payload)
            call.apply(event)
            self.assertEqual(reducer.reduce(call.state, event), (call.state, []), kind)

    def test_replay_equals_stepping(self):
        call = self.heard_offer()
        call.propose()
        call.close()
        state, effects = reducer.replay(initial(CALL, "v2"), call.log)
        self.assertEqual(state, call.state)
        self.assertEqual(effects, reducer.replay(initial(CALL, "v2"), call.log + call.log)[1])
        self.assertEqual(reducer.replay(state, []), (state, []))


class Fuzz(unittest.TestCase):
    CALLS, STEPS = 300, 80

    def random_event(self, rng, state, number, second):
        weights = {"turn.submitted": 5, "offer.made": 4, "tool.proposed": 8, "playback.completed": 5,
                   "response.approved": 3, "call.closed": 0.2, "owner.changed": 0.3, "safety.urgent": 0.2, "staff.requested": 0.3, "staff.accepted": 0.3, "offer.cleared": 0.5, "operation.reconciled": 4}
        kind = rng.choices(list(KINDS), [weights.get(k, 1) for k in KINDS])[0]
        rule = KINDS[kind]
        newest = len(state["turns"])
        turn_id = turn(newest + 1 if kind == "turn.submitted" and rng.random() < .9
                       else max(1, newest - rng.choice((0, 0, 0, 1)))) if rule.get("turn") else None
        values = {"id": "x", "code": rng.choice(("a", "b")), "digest": rng.choice((A, A, A, B)),
                  "int": rng.randint(1, 3), "bool": rng.random() < .2, "time": at(second + rng.randint(0, 40)),
                  "tool": rng.choice(events.CONTRACT["tools"]), "outcome": rng.choice(events.CONTRACT["outcomes"])}
        payload = {field: values[spec.rstrip("?")] for field, spec in rule["payload"].items()}
        offer = state["offer"]
        if kind in ("offer.made", "offer.cleared"):
            payload["offer_revision"] = max(1, max(state["offers"].values(), default=0) + rng.choice((1, 1, 1, 0, -1)))
        for field, names in (("response_id", 40), ("operation_id", 25), ("offer_id", 2), ("attempt", 2)):
            if field in payload:
                payload[field] = f"{field[0]}{rng.randrange(names)}"
        if kind == "offer.made" and rng.random() < .9:
            payload["response_id"] = f"r{number}"
        # Lean towards ids that matter, or random events would almost never reach an accepted booking.
        if kind in ("playback.completed", "response.approved") and offer and rng.random() < .85:
            payload["response_id"] = offer["response_id"]
        waiting = sorted(k for k, o in state["operations"].items() if o["status"] in ("pending", "unknown"))
        if kind == "operation.reconciled" and waiting and rng.random() < .7:
            payload["operation_id"] = rng.choice(waiting)
        if kind == "tool.proposed":
            payload["write"] = (payload["tool"] != "read") == (rng.random() < .95)
            if state["offer"] and rng.random() < .9:
                payload.update({k: offer[k] for k in ("offer_id", "offer_revision")})
                if rng.random() < .8:
                    payload.update(tool=offer["tool"], digest=offer["digest"], write=offer["tool"] != "read")
        if kind == "response.approved" and offer and rng.random() < .9:
            turn_id = offer["turn_id"]
        if kind == "owner.changed":
            payload["epoch"] = state["epoch"] + rng.randint(0, 1)
        return events.validate({
            "schema": 1, "event_id": str(UUID(int=10**6 + number)),
            "call_id": CALL if rng.random() < .99 else OTHER_CALL, "turn_id": turn_id, "kind": kind,
            "source": rng.choice(rule["sources"]), "source_seq": number,
            "ownership_epoch": max(0, state["epoch"] + rng.choice((0,) * 18 + (1, -1))),
            "generation": max(0, state["generation"] - rng.choice((0, 0, 0, 1))), "occurred_at": at(second),
            "payload": payload})

    def assert_consent(self, before, event):
        offer, spoken, payload = before["offer"], before["turns"][event["turn_id"]], event["payload"]
        for field in ("offer_id", "offer_revision", "tool", "digest"):
            self.assertEqual(offer[field], payload[field])
        self.assertGreater(spoken["at"], offer["made_at"])
        self.assertTrue(payload["write"])
        self.assertLess(event["occurred_at"], offer["expires_at"])
        self.assertEqual(spoken["order"], max(t["order"] for t in before["turns"].values()))
        self.assertGreater(spoken["order"], before["turns"][offer["turn_id"]]["order"])
        self.assertFalse(spoken["interrupted"] or before["staff"]["muted"] or before["staff"]["urgent"])
        self.assertFalse([o for o in before["operations"].values()
                          if o["write"] and o["status"] in ("pending", "unknown")])
        heard = before["responses"][offer["response_id"]]
        self.assertEqual(heard["turn_id"], offer["turn_id"])
        if spoken["source"] == "voice":
            self.assertEqual(heard["status"], "completed")
            self.assertGreater(heard["ended_at"], offer["made_at"])
            self.assertLessEqual(heard["ended_at"], spoken["at"])

    def test_invariants(self):
        rng, consented, played = random.Random(20260101), 0, 0
        for _ in range(self.CALLS):
            state, log, sent, used, tainted = initial(CALL, "v2"), [], set(), set(), set()
            for number in range(self.STEPS):
                event = rng.choice(log) if log and rng.random() < .05 else self.random_event(rng, state, number, number)
                log.append(event)
                before, text = state, dumps(state)
                state, effects = reducer.reduce(state, event)
                self.assertEqual(dumps(before), text)
                self.assertEqual(loads(dumps(state)), state)
                self.assertEqual(state["revision"], len(state["seen"]))
                self.assertEqual(state["staff"]["muted"], state["staff"]["phase"] in MUTED_PHASES)
                # Independent of the reducer: words said while staff or an alert held the call are never consent.
                if (before["staff"]["muted"] or before["staff"]["urgent"]) and event["kind"] in ("turn.submitted", "offer.made"):
                    tainted.add(event["turn_id"])
                if event["kind"] == "staff.accepted" and state["staff"] != before["staff"]:
                    tainted.update(state["turns"])
                for e in effects:
                    if e["kind"] == "playback.play":
                        played += 1
                        self.assertFalse(state["staff"]["muted"])
                    if e["kind"] == "operation.send":
                        self.assertNotIn(e["operation_id"], sent)
                        sent.add(e["operation_id"])
                        if e["tool"] in CONSENT_TOOLS:
                            consented += 1
                            self.assert_consent(before, event)
                            self.assertNotIn(event["turn_id"], tainted)
                            offer = (event["payload"]["offer_id"], event["payload"]["offer_revision"])
                            self.assertNotIn(offer, used, "one offer, two operations")
                            used.add(offer)
            self.assertEqual(reducer.replay(initial(CALL, "v2"), log)[0], state)
        self.assertGreater(consented, 10, "the fuzz never reached a consented write")
        self.assertGreater(played, 10)


if __name__ == "__main__":
    unittest.main()
