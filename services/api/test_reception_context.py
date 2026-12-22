"""reception/context_builder.py against hand-made memory, reducer states built by the real reducer, and a fake database."""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from test_reception_extract import stubs

with mock.patch.dict(sys.modules, stubs()):
    from reception import context_builder
from reception import events, memory_manager, reducer, state

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
CALL = "11111111-1111-4111-8111-111111111111"


CLINICS = [("h-shah", "Ophthalmology", "Dr Neha Shah", "eye", "डॉ नेहा शाह")]


class Db:
    """Turns newest first as (turn_id, reply, dialogue, said). The words said must never be asked for."""
    def __init__(self, turns=(), stage=None):
        self.turns, self.stage = list(turns), stage

    def execute(self, sql, params=()):
        assert sql.lstrip().upper().startswith("SELECT"), sql
        if "FROM turns" in sql:
            assert "said" not in sql, sql
            rows = [row[:3] for row in self.turns[:12]]
        elif "FROM clinics" in sql:
            rows = CLINICS
        elif "hospital_sessions" in sql:
            rows = [(self.stage,)] if self.stage else []
        else:
            rows = [(NOW,)]
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: rows[0] if rows else None)


def turn(n, said="", reply="Sure.", mode="public", topics=()):
    return (f"t{n}", reply, {"mode": mode, "topics": list(topics)}, said)


def memory(**changes):
    task = {"id": "t1", "goal": "book", "status": "pending", "offer": None, "outcome": None, "refused": 0, "preferences": {
        "department": {"value": "ophthalmology", "source_turn": 3}, "after_local": {"value": "17:00", "source_turn": 5}}}
    return {"schema": 1, "revision": 4, "turn": 5, "active": "s1", "question": None,
            "subjects": {"s1": {"relation": "mother", "revision": 0, "tasks": [task]}}, **changes}


def run(*steps, call=None):
    """A reducer state after (seconds before now, kind, turn id, source, payload) steps."""
    current = state.initial(CALL, "shadow")
    for number, (ago, kind, turn_id, source, payload) in enumerate(steps):
        current, _ = reducer.reduce(current, events.make(
            kind, CALL, source, turn_id=turn_id, owner_epoch=0, generation=current["generation"],
            at=events.stamp(NOW - timedelta(seconds=ago)), event_id=f"00000000-0000-4000-8000-{number:012d}", **payload))
    return current


def offered(playback="completed", tool="book", expires=300, extra=()):
    turn_id = "22222222-2222-4222-8222-222222222222"
    steps = [(40, "turn.submitted", turn_id, "voice", {"digest": "a" * 64, "interrupted": False}),
             (35, "response.approved", turn_id, "api", {"response_id": "r1", "protected": False}),
             (30, "offer.made", turn_id, "api", {"offer_id": "offer:" + tool, "offer_revision": 2, "tool": tool,
                                                 "digest": "b" * 64, "response_id": "r1",
                                                 "expires_at": events.stamp(NOW + timedelta(seconds=expires))})]
    if playback:
        steps.append((20, "playback." + playback, turn_id, "voice", {"response_id": "r1"}))
    return run(*steps, *extra)


def build(db=None, mem=None, runtime=None, language="en-IN"):
    return context_builder.build(db or Db(), CALL, mem or memory(), runtime, language)


class Context(unittest.TestCase):
    def test_task_state(self):
        found = build()
        self.assertEqual((found["active_subject"], found["relation"], found["goal"]), ("s1", "mother", "book"))
        self.assertEqual(found["preferences"]["after_local"], {"value": "17:00", "source_turn": 5})
        self.assertEqual(found["pending"], ["need_day"])
        self.assertIsNone(found["previous_offer"])
        self.assertIs(found["can_confirm"], False)

    def test_empty_memory(self):
        found = build(mem={"schema": 1, "revision": 0, "turn": 0, "active": "s1", "question": None, "subjects": {}})
        self.assertIsNone(found["goal"])
        self.assertEqual(found["preferences"], {})

    def test_completed_playback_can_be_confirmed(self):
        found = build(runtime=offered())
        self.assertIs(found["can_confirm"], True)
        self.assertEqual(found["previous_offer"], {"revision": 2, "playback": "completed"})

    def test_reducer_refusals_block_confirmation(self):
        later = "33333333-3333-4333-8333-333333333333"
        cases = {"unheard": offered(None), "started": offered("started"), "interrupted": offered("interrupted"),
                 "expired": offered(expires=-1), "not a write tool": offered(tool="read"),
                 "staff": offered(extra=[(10, "staff.accepted", None, "api", {"attempt": "a1"})]),
                 "urgent": offered(extra=[(10, "safety.urgent", None, "api", {"reason": "urgent"})]),
                 "closed": offered(extra=[(10, "call.closed", None, "api", {"reason": "hangup"})]),
                 "unknown write": offered(extra=[
                     (15, "turn.submitted", later, "voice", {"digest": "c" * 64, "interrupted": False}),
                     (12, "tool.proposed", later, "api", {"operation_id": later, "tool": "book", "write": True,
                                                          "digest": "b" * 64, "offer_id": "offer:book",
                                                          "offer_revision": 2}),
                     (11, "operation.reconciled", later, "api", {"operation_id": later, "outcome": "unknown"})]),
                 "no runtime": None}
        for name, runtime in cases.items():
            with self.subTest(name):
                self.assertIs(build(runtime=runtime)["can_confirm"], False)

    def test_runtime_state_is_not_changed(self):
        runtime = offered()
        before = state.dumps(runtime)
        build(runtime=runtime)
        self.assertEqual(state.dumps(runtime), before)

    def test_pending_items(self):
        mem = memory(question={"about": "subject", "options": ["mother", "father"]})
        mem["subjects"]["s2"] = {"relation": "father", "revision": 0, "tasks": [
            {"id": "t2", "goal": "cancel", "status": "suspended", "preferences": {}, "offer": None, "outcome": None, "refused": 0}]}
        found = build(Db(stage="dob"), mem)
        self.assertEqual(found["pending"], ["clarify_subject", "verify_identity", "need_day"])
        self.assertEqual(found["other_tasks"], [{"subject": "s2", "relation": "father", "goal": "cancel",
                                                 "status": "suspended"}])

    def test_the_callers_words_never_reach_the_context(self):
        leaks = [
            "I'm Asha Verma, where can I park", "main Asha Verma hoon, parking kahan hai", "मैं आशा वर्मा हूँ, पार्किंग कहाँ है",
            "my number is nine eight four five oh one two three four five", "mera number nau aath chaar paanch ek do teen",
            "मेरा नंबर नौ आठ चार पाँच एक दो तीन", "dob twelve march nineteen eighty five",
            "janam tithi baarah march unnees sau pachasi", "जन्म तारीख बारह मार्च उन्नीस सौ पचासी",
            "asha at gmail dot com", "asha at gmail dot com pe bhej do", "आशा एट जीमेल डॉट कॉम",
            "my father has HIV", "mere papa ko HIV hai", "मेरे पापा को एचआईवी है"]
        for said in leaks:
            with self.subTest(said=said):
                found = build(Db([turn(1, said, reply=f"You said {said}?", topics=["parking", said])]))
                text = json.dumps(found, ensure_ascii=False)
                for word in said.split():
                    if len(word) > 3 and word.lower() not in "parking":
                        self.assertNotIn(word.lower(), text.lower())
                self.assertEqual(found["fragments"], [{"mode": "public", "topics": ["parking"]}])

    def test_fragments_are_closed_metadata(self):
        turns = [turn(9, mode="public", topics=["parking", "Asha", "canteen", "parking"]),
                 turn(8, mode="Asha Verma", topics=["parking"]), ("t7", "Sure.", None, ""),
                 ("t6", "Sure.", {"topics": ["parking"]}, ""), turn(5, mode="clarify", topics=["repair"]),
                 turn(4, mode="workflow"), turn(3, mode="aside", topics=["lifts"]), turn(2, mode="pause"),
                 turn(1, mode="reset"), turn(0, topics=["pharmacy"])]
        found = build(Db(turns))
        self.assertEqual(found["fragments"], [
            {"mode": "aside", "topics": ["lifts"]}, {"mode": "workflow", "topics": []},
            {"mode": "clarify", "topics": []}, {"mode": "public", "topics": ["parking", "canteen"]}])
        self.assertNotIn("topics", found)
        self.assertEqual(build(Db([turn(1, mode="Asha")]))["previous"], "workflow")

    def test_last_question_is_a_key(self):
        reask = context_builder.desk_dialogue.hospital_desk.REASK["dob"]
        for reply, key in ((reask, "requested_field"), ("I have the name as Asha Verma. Is that right?", "readback"),
                           ("Are you comfortable continuing?", None), ("Asha Verma, which day?", None)):
            with self.subTest(reply=reply):
                found = build(Db([turn(1, reply=reply)]))
                self.assertNotIn("Asha", json.dumps(found))
                if key:
                    self.assertEqual(found["last_question"], key)
                else:
                    self.assertIn(found.get("last_question"), (None, *context_builder.QUESTIONS))
        interrupted = offered(None, extra=[(10, "playback.interrupted", None, "voice", {"response_id": "r:t1"})])
        self.assertNotIn("last_question", build(Db([turn(1, reply=reask)]), runtime=interrupted))

    def test_only_safe_preferences_are_sent(self):
        mem = memory()
        task = mem["subjects"]["s1"]["tasks"][0]
        task["preferences"] = {key: {"value": value, "source_turn": 2} for key, value in (
            ("department", "asha verma"), ("doctor", "h-asha"), ("day", "12 march 1985"), ("period", "morning"),
            ("after_local", "9845012345"), ("visit_type", "my father has HIV"), ("note", "Asha"))}
        mem["subjects"]["s1"]["relation"] = "Asha Verma"
        mem["question"] = {"about": "Asha Verma", "options": ["Asha"]}
        found = build(mem=mem, language="Asha")
        self.assertEqual(found["preferences"], {"period": {"value": "morning", "source_turn": 2}})
        self.assertEqual((found["relation"], found["language"]), (None, None))
        self.assertNotIn("Asha", json.dumps(found))
        task["preferences"] = {"department": {"value": "eye", "source_turn": 2},
                               "doctor": {"value": "h-shah", "source_turn": "Asha"}}
        self.assertEqual(build(mem=mem)["preferences"], {"department": {"value": "eye", "source_turn": 2},
                                                         "doctor": {"value": "h-shah", "source_turn": None}})

    def test_a_detour_keeps_the_interrupted_task_in_view(self):
        held, _ = memory_manager.merge(memory_manager.initial(), 1, [
            {"kind": "subject", "relation": "mother"}, {"kind": "start", "goal": "book"},
            {"kind": "prefer", "key": "day", "value": "2030-01-07"}, {"kind": "detour", "goal": "information"}])
        found = build(mem=held)
        self.assertEqual((found["relation"], found["goal"], found["status"], found["detour"]),
                         ("mother", "book", "suspended", True))
        self.assertEqual(found["preferences"]["day"]["value"], "2030-01-07")

    def test_budget_drops_old_fragments_and_keeps_the_task(self):
        mem = memory()
        for n, relation in enumerate("father wife husband daughter son sister brother grandmother relative grandfather mother father wife husband".split(), 2):
            mem["subjects"][f"s{n}"] = {"relation": relation, "revision": 0, "tasks": [
                {"id": f"t{n}", "goal": "register", "status": "suspended", "preferences": {}, "offer": None, "outcome": None, "refused": 0}]}
        topics = ["cancellation_policy", "registration_policy", "consultation_fee", "report_collection"]
        found = build(Db([turn(n, topics=topics) for n in range(4)]), mem, language="hi-IN")
        self.assertLessEqual(len(json.dumps(found, ensure_ascii=False, separators=(",", ":"))), 1600)
        self.assertEqual(found["preferences"], mem["subjects"]["s1"]["tasks"][0]["preferences"])
        self.assertLess(len(found["fragments"]), 4)


if __name__ == "__main__":
    unittest.main()
