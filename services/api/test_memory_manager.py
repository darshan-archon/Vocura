"""Conversation memory: what a caller asked for, for whom, and what makes an offer stale."""
import json
import random
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

from reception import memory_manager as mm

try:
    import psycopg
except ImportError:  # the storage tests run in the lab; everything else runs anywhere
    psycopg, ConnectedCase = None, unittest.TestCase
else:
    from test_hospital_link import ConnectedCase

DAYS = ("2030-01-07", "2030-01-08", "2030-01-09")


def subject(relation):
    return {"kind": "subject", "relation": relation}


def start(goal="book"):
    return {"kind": "start", "goal": goal}


def prefer(key, value):
    return {"kind": "prefer", "key": key, "value": value}


def forget(key):
    return {"kind": "forget", "key": key}


HER = {"kind": "reference", "word": "her"}
DETOUR = {"kind": "detour", "goal": "information"}
RESUME = {"kind": "resume"}
WITHDRAW = {"kind": "withdraw"}
UNSETTLE = {"kind": "unsettle"}


def wanted(memory):
    """The active task's preferences, without where they came from."""
    return mm.wanted(mm.active_task(memory)[1])


def all_tasks(memory):
    return [task for one in memory["subjects"].values() for task in one["tasks"]]


class Talk(unittest.TestCase):
    def setUp(self):
        self.memory, self.turn, self.effects = mm.initial(), 0, []

    def say(self, *proposals):
        before = deepcopy(self.memory)
        given, self.turn = self.memory, self.turn + 1
        self.memory, self.effects = mm.merge(given, self.turn, list(proposals))
        self.assertEqual(given, before, "the input was changed")
        self.assertEqual(json.loads(json.dumps(self.memory)), self.memory)
        return self.effects

    def fact(self, kind, **fields):
        before = deepcopy(self.memory)
        given = self.memory
        self.memory, self.effects = mm.record(given, {"kind": kind, **fields})
        self.assertEqual(given, before, "the input was changed")
        return self.effects

    def offered(self, offer_id="offer:book", revision=1, **changes):
        self.fact("offer_made", **{"offer_id": offer_id, "offer_revision": revision,
                                   "memory_revision": self.memory["revision"],
                                   "preferences": wanted(self.memory), **changes})
        return self.offer

    def outcome(self, task, result, operation="op1"):
        return self.fact("outcome", task=task, operation_id=operation, outcome=result)

    @property
    def subject(self):
        return mm.active_task(self.memory)[0]

    @property
    def task(self):
        return mm.active_task(self.memory)[1]

    @property
    def offer(self):
        return self.task and self.task["offer"]

    def invalid(self, reason, offer_id="offer:book", revision=1):
        return {"kind": "offer.invalidate", "offer_id": offer_id, "offer_revision": revision, "reason": reason}


class MergeTests(Talk):
    def test_a_new_call_is_about_the_caller_and_has_no_task(self):
        self.assertEqual(mm.initial(), {"schema": 1, "revision": 0, "turn": 0, "active": "s1", "question": None,
                                        "subjects": {"s1": {"relation": "self", "revision": 0, "tasks": []}}})
        self.assertEqual(mm.active_task(self.memory), (self.memory["subjects"]["s1"], None))

    def test_a_task_keeps_each_preference_with_its_turn(self):
        self.say(start(), prefer("department", "ophthalmology"))
        self.say(prefer("after_local", "17:00"))
        self.assertEqual(self.task, {"id": "t1", "goal": "book", "status": "pending", "offer": None, "outcome": None, "refused": 0,
                                     "preferences": {"department": {"value": "ophthalmology", "source_turn": 1},
                                                     "after_local": {"value": "17:00", "source_turn": 2}}})
        self.assertEqual((self.memory["revision"], self.memory["turn"]), (2, 2))

    def test_the_same_or_an_older_turn_again_does_nothing(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.say(prefer("day", DAYS[1]))
        for turn in (1, 2):
            self.assertEqual(mm.merge(self.memory, turn, [prefer("day", DAYS[2])]), (self.memory, []))

    def test_a_turn_that_changes_nothing_keeps_the_revision(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.say()
        self.say(start(), prefer("day", DAYS[0]))
        self.assertEqual((self.memory["revision"], self.memory["turn"]), (1, 3))
        self.assertEqual(self.task["preferences"]["day"]["source_turn"], 1)

    def test_bad_proposals_are_refused_and_nothing_of_the_turn_is_kept(self):
        self.say(start())
        before = deepcopy(self.memory)
        bad = [None, "start", {}, {"kind": []}, {"kind": "outcome"}, {"kind": "offer_made"}, {"kind": "start"},
               {**start(), "consent": True}, start("refund"), start(["book"]), start("information "),
               {"kind": "detour", "goal": "book"}, {**RESUME, "id": "t1"}, {**UNSETTLE, "reason": "x"}, subject("neighbour"), subject(None),
               subject("Mother"), {"kind": "reference", "word": ""}, {"kind": "reference", "word": "her 5550100"},
               {"kind": "reference", "word": 3}, forget("name"), prefer("name", "x"), prefer("phone", "5550100")]
        values = {"department": ["", "Eye", "eye ", " eye", "e", "ward 4", "a" * 61, "eye\n", "eye  clinic", "eye (ent",
                                 "one two three four five six seven", None, 3],
                  "doctor": [3, True, "", "3", "Dr One", "h-one two", "H-one", "h-one\n", "h" * 65, None],
                  "day": ["2030-02-30", "20300107", "2030-1-7", "tomorrow", "2030-01-07\n", "२०३०-०१-०७",
                          20300107, None],
                  "period": ["evening", "Morning", None, ["any"]],
                  "after_local": ["24:00", "17:60", "5:00", "17:00:00", "17:00\n", "१७:००", None, 17],
                  "visit_type": ["new", "New Visit", "", None, {}]}
        bad += [prefer(key, value) for key, several in values.items() for value in several]
        for proposal in bad:
            with self.subTest(proposal=proposal), self.assertRaises(ValueError) as refused:
                mm.merge(self.memory, 2, [prefer("day", DAYS[0]), proposal])
            self.assertNotIn("5550100", str(refused.exception))
        for turn, proposals in ((True, []), ("2", []), (-1, []), (2, None), (2, {"kind": "resume"})):
            with self.subTest(turn=turn, proposals=proposals), self.assertRaises(ValueError):
                mm.merge(self.memory, turn, proposals)
        self.assertEqual(self.memory, before)

    def test_good_values_are_accepted(self):
        self.say(start())
        good = {"department": ["eye clinic", "ent", "ear, nose & throat", "women's health", "obstetrics/gynaecology",
                               "ear nose throat (ent)"],
                "doctor": ["eye", "h-one"], "day": ["2028-02-29"], "period": ["morning", "afternoon", "any"],
                "after_local": ["00:00", "23:59"], "visit_type": ["New visit", "Follow-up", "referral", "General visit"]}
        for key, values in good.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.say(prefer(key, value))
                    self.assertEqual(wanted(self.memory)[key], value)

    def test_a_preference_without_a_task_starts_nothing(self):
        self.say(prefer("day", DAYS[0]), forget("day"), RESUME, WITHDRAW)
        self.assertEqual({**self.memory, "turn": 0}, mm.initial())


class CorrectionTests(Talk):
    def test_a_correction_replaces_the_value_and_the_offer(self):
        self.say(start(), prefer("day", DAYS[0]), prefer("period", "morning"))
        self.assertTrue(self.offered())
        self.assertEqual(self.say(prefer("day", DAYS[1])), [self.invalid("preference_changed")])
        self.assertIsNone(self.offer)
        self.assertEqual(wanted(self.memory), {"day": DAYS[1], "period": "morning"})
        self.assertEqual(self.task["preferences"]["day"]["source_turn"], 2)

    def test_saying_the_same_again_keeps_the_offer(self):
        self.say(start(), prefer("day", DAYS[0]), prefer("department", "eye"), prefer("doctor", "h-two"))
        self.offered()
        self.assertEqual(self.say(start(), prefer("department", "eye"), prefer("day", DAYS[0])), [])
        self.assertTrue(self.offer)
        self.assertEqual(wanted(self.memory)["doctor"], "h-two")

    def test_changing_a_value_and_back_in_one_turn_still_ends_the_offer(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.offered()
        self.assertEqual(self.say(prefer("day", DAYS[1]), prefer("day", DAYS[0])), [self.invalid("preference_changed")])

    def test_forgetting_a_preference_ends_the_offer_even_if_it_was_not_set(self):
        self.say(start(), prefer("day", DAYS[0]))
        for key, left in (("doctor", {"day": DAYS[0]}), ("day", {})):
            self.offered()
            self.assertEqual(self.say(forget(key)), [self.invalid("preference_changed")])
            self.assertEqual(wanted(self.memory), left)

    def test_a_refused_doctor_stays_refused_until_a_doctor_is_named(self):
        self.say(start(), prefer("doctor", "h-one"))
        self.say(forget("doctor"), prefer("not_doctor", ["h-one"]))
        self.say(prefer("not_doctor", ["h-two"]))
        self.say(prefer("day", DAYS[0]))
        self.assertEqual(wanted(self.memory), {"not_doctor": ["h-one", "h-two"], "day": DAYS[0]})
        self.say(prefer("doctor", "h-one"))
        self.assertEqual(wanted(self.memory), {"doctor": "h-one", "day": DAYS[0]})

    def test_a_missed_turn_ends_the_offer(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.offered()
        after, effects = mm.merge(self.memory, self.memory["turn"] + 2, [])
        self.assertEqual(effects, [self.invalid("turn_missed")])
        self.assertIsNone(after["subjects"]["s1"]["tasks"][0]["offer"])
        self.assertIsNotNone(mm.merge(self.memory, self.memory["turn"] + 1, [])[0]["subjects"]["s1"]["tasks"][0]["offer"])

    def test_something_unclear_ends_the_offer_and_changes_nothing_else(self):
        self.say(UNSETTLE)
        self.assertEqual((self.memory["revision"], self.memory["turn"]), (0, 1))
        self.say(start(), prefer("day", DAYS[0]))
        before = deepcopy(self.task)
        self.offered()
        self.assertEqual(self.say(UNSETTLE), [self.invalid("unsettled")])
        self.assertEqual(self.task, {**before, "refused": self.memory["turn"]})
        self.say(DETOUR)
        during = self.memory["revision"]
        self.assertEqual(self.say(UNSETTLE), [])
        self.assertEqual((self.task["goal"], self.memory["revision"]), ("information", during + 1))

    def test_corrections_at_turns_10_20_and_30(self):
        self.say(subject("mother"), start(), prefer("department", "eye"), prefer("day", DAYS[0]))
        for revision, (turn, day) in enumerate(((10, DAYS[1]), (20, DAYS[2]), (30, DAYS[0])), 1):
            while self.turn < turn - 1:
                self.assertEqual(self.say(), [])
            self.offered(revision=revision)
            self.assertEqual(self.say(prefer("day", day)), [self.invalid("preference_changed", revision=revision)])
            self.assertEqual((self.turn, self.task["preferences"]["day"]), (turn, {"value": day, "source_turn": turn}))
            self.assertEqual((self.subject["relation"], self.task["id"], len(all_tasks(self.memory))), ("mother", "t1", 1))
            self.assertEqual(self.task["preferences"]["department"]["source_turn"], 1)

    def test_a_new_department_drops_the_doctor(self):
        self.say(start(), prefer("department", "eye"), prefer("doctor", "h-two"))
        self.say(prefer("department", "general medicine"))
        self.assertEqual(wanted(self.memory), {"department": "general medicine"})
        self.say(prefer("doctor", "h-one"))
        self.say(forget("department"))
        self.assertEqual(wanted(self.memory), {})

    def test_a_doctor_given_with_the_new_department_stays(self):
        both = [prefer("department", "eye"), prefer("doctor", "h-two")]
        for proposals in (both, both[::-1]):
            for before in ("h-one", "h-two"):  # h-two: the same doctor as before is still a doctor given now
                with self.subTest(proposals=proposals, before=before):
                    self.setUp()
                    self.say(start(), prefer("department", "general medicine"), prefer("doctor", before))
                    self.say(*proposals)
                    self.assertEqual(wanted(self.memory), {"department": "eye", "doctor": "h-two"})


class SubjectTests(Talk):
    def test_each_subject_gets_its_own_task_back_and_never_the_others_offer(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.offered()
        effects = self.say(subject("mother"), start(), prefer("day", DAYS[1]))
        self.assertEqual(effects, [self.invalid("subject_changed"),
                                   {"kind": "task.suspended", "subject": "s1", "task": "t1"}])
        self.assertEqual((wanted(self.memory), self.offer), ({"day": DAYS[1]}, None))
        self.offered(revision=2)
        effects = self.say(subject("self"), prefer("period", "morning"))
        self.assertEqual(effects, [self.invalid("subject_changed", revision=2),
                                   {"kind": "task.suspended", "subject": "s2", "task": "t2"},
                                   {"kind": "task.resumed", "subject": "s1", "task": "t1"}])
        self.assertEqual((wanted(self.memory), self.offer), ({"day": DAYS[0], "period": "morning"}, None))
        self.say(subject("mother"))
        self.assertEqual((self.subject["relation"], wanted(self.memory), self.offer), ("mother", {"day": DAYS[1]}, None))

    def test_naming_the_current_subject_again_changes_nothing(self):
        self.say(subject("mother"), start())
        self.offered()
        revision = self.memory["revision"]
        self.assertEqual(self.say(subject("mother")), [])
        self.assertTrue(self.offer)
        self.assertEqual(self.memory["revision"], revision)

    def test_only_a_changed_subject_gets_a_new_revision(self):
        self.say(start())
        self.say(subject("mother"), start())
        before = self.memory["subjects"]["s1"]["revision"]
        self.say(prefer("day", DAYS[0]))
        self.assertEqual((self.memory["subjects"]["s1"]["revision"], self.subject["revision"]), (before, 2))

    def test_her_means_the_only_relative(self):
        self.say(subject("mother"), start())
        self.say(subject("self"), start("check"))
        self.say(HER, prefer("day", DAYS[0]))
        self.assertEqual((self.subject["relation"], wanted(self.memory)), ("mother", {"day": DAYS[0]}))

    def test_her_with_two_relatives_asks_and_applies_nothing(self):
        self.say(subject("mother"), start(), prefer("day", DAYS[0]))
        self.say(subject("daughter"), start(), prefer("day", DAYS[1]))
        self.offered()
        before = deepcopy(self.memory)
        question = {"about": "subject", "options": ["mother", "daughter"]}
        effects = self.say(prefer("day", DAYS[2]), WITHDRAW, HER, subject("sister"))
        self.assertEqual(effects, [{"kind": "clarify", **question}])
        self.assertEqual(self.memory, {**before, "turn": 3, "revision": before["revision"] + 1, "question": question})
        self.say()
        self.assertEqual(self.memory["question"], question)
        self.say(subject("mother"), HER, prefer("day", DAYS[2]))
        self.assertEqual((self.memory["question"], self.subject["relation"], wanted(self.memory)),
                         (None, "mother", {"day": DAYS[2]}))
        self.say(subject("daughter"))
        self.assertEqual(wanted(self.memory), {"day": DAYS[1]})

    def test_naming_the_current_subject_also_answers_the_question(self):
        self.say(subject("mother"))
        self.say(subject("daughter"))
        self.say(HER)
        self.say(subject("daughter"))
        self.assertIsNone(self.memory["question"])

    def test_her_with_nobody_named_asks_without_options(self):
        self.assertEqual(self.say(start(), HER), [{"kind": "clarify", "about": "subject", "options": []}])
        self.assertIsNone(self.task)


class TaskTests(Talk):
    def test_a_detour_ends_the_offer_and_the_task_comes_back(self):
        for back in (RESUME, start(), prefer("day", DAYS[1])):
            with self.subTest(back=back):
                self.setUp()
                self.say(start(), prefer("day", DAYS[0]))
                self.offered()
                suspended = {"kind": "task.suspended", "subject": "s1", "task": "t1"}
                self.assertEqual(self.say(DETOUR), [self.invalid("task_suspended"), suspended])
                self.assertEqual(self.task["goal"], "information")
                self.assertEqual(self.say(back), [{"kind": "task.resumed", "subject": "s1", "task": "t1"}])
                self.assertEqual((self.task["id"], self.offer, len(self.subject["tasks"])), ("t1", None, 1))

    def test_the_most_recently_suspended_task_resumes(self):
        for goal in ("book", "check", "move"):
            self.say(start(goal))
        self.say(RESUME)
        self.assertEqual(self.task["goal"], "check")
        self.say(RESUME)
        self.assertEqual(self.task["goal"], "move")
        self.say(start("book"))
        self.say(RESUME)
        self.assertEqual(self.task["goal"], "move")

    def test_resume_stays_with_the_active_subject(self):
        self.say(start())
        self.say(subject("mother"))
        self.say(RESUME)
        self.assertEqual((self.subject["relation"], self.task), ("mother", None))

    def test_withdraw_then_return_starts_clean(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.offered()
        self.assertEqual(self.say(WITHDRAW), [self.invalid("task_withdrawn")])
        self.say(RESUME)
        self.assertIsNone(self.task)
        self.say(start())
        self.assertEqual((self.task["id"], wanted(self.memory), self.offer), ("t2", {}, None))
        self.assertEqual(self.subject["tasks"][0]["status"], "withdrawn")

    def test_withdrawing_during_a_detour_means_the_task(self):
        self.say(start(), prefer("day", DAYS[0]))
        self.say(DETOUR)
        self.say(WITHDRAW)
        self.assertEqual([(t["goal"], t["status"]) for t in self.subject["tasks"] if t["goal"] == "book"],
                         [("book", "withdrawn")])

    def test_long_calls_stay_small(self):
        for _ in range(60):
            self.say(start(), prefer("day", DAYS[0]))
            self.say(DETOUR)
            self.say(WITHDRAW)
        self.assertLessEqual(len(all_tasks(self.memory)), mm.KEPT + 1)
        self.say(start())
        ids = [task["id"] for task in all_tasks(self.memory)]
        self.assertEqual(len(ids), len(set(ids)))


class FactTests(Talk):
    def setUp(self):
        super().setUp()
        self.say(start(), prefer("day", DAYS[0]))

    def test_an_offer_attaches_with_the_preferences_it_was_made_for(self):
        self.assertEqual(self.offered(), {"id": "offer:book", "revision": 1, "preferences": {"day": DAYS[0]}})
        self.assertEqual(self.memory["turn"], 1)

    def test_a_late_offer_does_not_attach(self):
        computed_at = self.memory["revision"]
        self.assertIsNone(self.offered(preferences={"day": DAYS[1]}))
        self.assertIsNone(self.offered(preferences={}))
        self.offered()
        self.assertEqual(self.offered(revision=1)["revision"], 1)
        self.say(prefer("day", DAYS[1]))
        self.say(prefer("day", DAYS[0]))
        self.assertIsNone(self.offered(memory_revision=computed_at))  # same preferences, but it was invalidated
        self.say(subject("mother"), start(), prefer("day", DAYS[0]))
        self.assertIsNone(self.offered(memory_revision=computed_at))  # same preferences, another person

    def test_an_offer_needs_a_task_that_can_be_confirmed(self):
        self.say(start("check"))
        self.assertIsNone(self.offered())
        self.say(WITHDRAW)
        self.say(WITHDRAW)
        before = self.memory
        self.assertEqual(self.fact("offer_made", offer_id="offer:book", offer_revision=1, preferences={},
                                   memory_revision=before["revision"]), [])
        self.assertEqual(self.memory, before)

    def test_a_newer_offer_replaces_the_old_one(self):
        self.offered()
        self.assertEqual(self.offered(revision=2)["revision"], 2)
        self.assertEqual(self.effects, [])
        self.offered("offer:other")
        self.assertEqual(self.effects, [self.invalid("superseded", revision=2)])

    def test_clearing_an_older_offer_leaves_the_newer(self):
        self.offered(revision=2)
        self.fact("offer_cleared", offer_id="offer:book", offer_revision=1)
        self.assertTrue(self.offer)
        self.fact("offer_cleared", offer_id="offer:book", offer_revision=2)
        self.assertIsNone(self.offer)
        self.assertEqual(self.task["status"], "pending")

    def test_a_completed_operation_ends_the_task(self):
        self.offered()
        self.assertEqual(self.outcome("t1", "completed"), [self.invalid("outcome")])
        self.assertIsNone(self.task)
        done = self.subject["tasks"][0]
        self.assertEqual((done["status"], done["outcome"]), ("completed", {"operation_id": "op1", "result": "completed"}))
        before = self.memory
        for late in ("unknown", "rejected", "completed"):
            self.assertEqual(self.outcome("t1", late), [])
        self.assertEqual(self.memory, before)

    def test_an_outcome_reaches_its_own_task_after_the_subject_changed(self):
        self.say(subject("mother"), start())
        self.outcome("t1", "completed")
        self.assertEqual([(t["id"], t["status"]) for t in all_tasks(self.memory)], [("t1", "completed"), ("t2", "pending")])

    def test_unknown_leaves_only_by_a_verified_fact(self):
        self.outcome("t1", "unknown")
        frozen = deepcopy(self.subject["tasks"][0])
        self.say(prefer("day", DAYS[1]), forget("day"))
        self.say(RESUME)
        self.say(WITHDRAW)
        self.say(start(), prefer("day", DAYS[2]))
        self.say(subject("mother"))
        self.say(subject("self"))
        self.outcome("t1", "completed", "op2")  # another operation proves nothing about this one
        self.assertEqual(self.memory["subjects"]["s1"]["tasks"][0], frozen)
        self.assertEqual(self.task["id"], "t2")
        self.assertIsNone(self.offered())  # a second booking may not be confirmed while the first is unknown
        self.outcome("t1", "completed")
        self.assertEqual(self.subject["tasks"][0]["status"], "completed")
        self.assertTrue(self.offered())

    def test_a_rejected_operation_returns_the_task_once(self):
        self.outcome("t1", "unknown")
        self.outcome("t1", "rejected")
        self.assertEqual((self.task["id"], wanted(self.memory)), ("t1", {"day": DAYS[0]}))
        self.outcome("t1", "unknown")  # delivered late
        self.assertEqual(self.task["status"], "pending")

    def test_a_rejected_operation_waits_while_another_task_is_pending(self):
        self.outcome("t1", "unknown")
        self.say(start("check"))
        self.outcome("t1", "rejected")
        self.assertEqual(self.task["goal"], "check")
        self.say(RESUME)
        self.assertEqual(self.task["id"], "t1")

    def test_a_booking_that_went_through_after_withdrawal_is_not_forgotten(self):
        self.say(WITHDRAW)
        self.outcome("t1", "rejected")
        self.assertEqual(self.subject["tasks"][0]["status"], "withdrawn")
        self.outcome("t1", "completed", "op2")
        self.assertEqual(self.subject["tasks"][0]["status"], "completed")

    def test_malformed_facts_are_refused(self):
        offer = {"kind": "offer_made", "offer_id": "o", "offer_revision": 1, "memory_revision": 1, "preferences": {}}
        done = {"kind": "outcome", "task": "t1", "operation_id": "op", "outcome": "completed"}
        for fact in (None, {}, start(), {**offer, "offer_id": "two words"}, {**offer, "offer_revision": True},
                     {**offer, "preferences": {"name": "x"}}, {**offer, "preferences": None}, {**offer, "extra": 1},
                     {**done, "outcome": "confirmed"}, {**done, "operation_id": None}, {**done, "task": 1}):
            with self.subTest(fact=fact), self.assertRaises(ValueError):
                mm.record(self.memory, fact)


class RandomTests(Talk):
    CHOICES = {"department": ("eye", "general medicine"), "doctor": ("h-one", "h-two", "h-three"), "day": DAYS,
               "not_doctor": (["h-one"], ["h-two"]),
               "period": ("morning", "afternoon", "any"), "after_local": ("09:00", "17:00"),
               "visit_type": ("New visit", "referral")}

    def proposal(self, rng):
        key = rng.choice(list(self.CHOICES))
        return rng.choice([subject(rng.choice(["self", "mother", "father"])), HER, start(rng.choice(mm.GOALS)), DETOUR,
                           RESUME, WITHDRAW, UNSETTLE, forget(key), prefer(key, rng.choice(self.CHOICES[key])),
                           prefer(key, rng.choice(self.CHOICES[key]))])

    def check(self, before, proposals=()):
        tasks = all_tasks(self.memory)
        self.assertEqual(json.loads(json.dumps(self.memory)), self.memory)
        pending = [task for task in tasks if task["status"] == "pending"]
        self.assertLessEqual(len(pending), 1)
        self.assertEqual(pending, [self.task] if self.task else [])
        self.assertEqual(len({task["id"] for task in tasks}), len(tasks))
        for task in tasks:
            if task["offer"]:
                self.assertEqual((task["status"], task["offer"]["preferences"]), ("pending", mm.wanted(task)))
        old = {task["id"]: task["offer"] for task in all_tasks(before) if task["offer"]}
        for task_id, offer in old.items():
            now = next((task["offer"] for task in tasks if task["id"] == task_id), None)
            if not now or now["id"] != offer["id"]:  # a higher revision of the same offer needs no announcement
                ended = [(e["offer_id"], e["offer_revision"]) for e in self.effects if e["kind"] == "offer.invalidate"]
                self.assertIn((offer["id"], offer["revision"]), ended)
        same = {**self.memory, "turn": 0} == {**before, "turn": 0}
        self.assertEqual(self.memory["revision"], before["revision"] + (not same))
        # Nothing crosses subjects: a subject neither active before nor named by the turn is untouched.
        if not any(p["kind"] in ("subject", "reference") for p in proposals):
            for name, one in before["subjects"].items():
                if name != before["active"]:
                    self.assertEqual(self.memory["subjects"][name], one)

    def test_random_calls_keep_the_rules(self):
        for seed in range(150):
            rng = random.Random(seed)
            self.setUp()
            for step in range(60):
                before = self.memory
                proposals = [self.proposal(rng) for _ in range(rng.choice((0, 1, 1, 2, 3)))]
                with self.subTest(seed=seed, step=step):
                    self.say(*proposals)
                    self.assertEqual(mm.merge(before, self.turn, proposals), (self.memory, self.effects))
                    self.check(before, proposals)
                    if self.task and rng.random() < 0.5:
                        before = self.memory
                        self.offered(revision=step + 1)
                        self.check(before)
                    tasks = [t for t in all_tasks(self.memory) if t["goal"] in ("book", "move", "cancel")]
                    if tasks and rng.random() < 0.15:
                        before, task = self.memory, rng.choice(tasks)
                        operation = (task["outcome"] or {}).get("operation_id") if rng.random() < 0.5 else None
                        self.outcome(task["id"], rng.choice(("completed", "unknown", "rejected")), operation or f"op{step}")
                        self.assertLessEqual(sum(t["status"] == "pending" for t in all_tasks(self.memory)), 1)
                        self.assertEqual(mm.active_task(self.memory)[0], self.memory["subjects"][self.memory["active"]])


@unittest.skipUnless(psycopg, "needs PostgreSQL")
class StorageTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.call = uuid4()

    def load(self):
        with psycopg.connect() as db:
            return mm.load(db, self.call)

    def save(self, memory):
        with psycopg.connect() as db:
            mm.save(db, self.call, memory)

    def test_a_call_without_memory_starts_empty_and_stores_nothing(self):
        self.assertEqual(self.load(), mm.initial())
        self.assertEqual(self.db.execute("SELECT count(*) FROM call_memory WHERE call_id=%s", (self.call,)).fetchone(), (0,))

    def test_what_is_saved_is_loaded(self):
        memory = mm.initial()
        turns = ([start(), prefer("department", "eye"), prefer("doctor", "h-two")], [], [subject("mother"), start("move")],
                 [subject("father")], [HER], [subject("mother"), prefer("day", DAYS[0])])
        for turn, proposals in enumerate(turns, 1):
            memory, _ = mm.merge(memory, turn, proposals)
            self.save(memory)
            self.assertEqual(self.load(), memory)
        memory, _ = mm.record(memory, {"kind": "offer_made", "offer_id": "offer:move", "offer_revision": 1,
                                       "memory_revision": memory["revision"], "preferences": {"day": DAYS[0]}})
        self.save(memory)
        self.save(memory)
        self.assertEqual(self.load(), memory)

    def test_an_older_or_conflicting_memory_is_refused(self):
        old, _ = mm.merge(mm.initial(), 1, [start()])
        new, _ = mm.merge(old, 2, [prefer("day", DAYS[0])])
        other, _ = mm.merge(old, 2, [prefer("day", DAYS[1])])
        self.save(new)
        for stale in (old, other):
            with self.assertRaises(mm.Conflict):
                self.save(stale)
        self.assertEqual(self.load(), new)

    def test_two_turns_at_once_both_count(self):
        """Also for the first two turns, when there is no row to lock yet."""
        for turn in (1, 3):
            with self.subTest(turn=turn):
                with ThreadPoolExecutor(1) as pool, psycopg.connect() as db:
                    memory, _ = mm.merge(mm.load(db, self.call), turn, [start("check" if turn == 1 else "book")])
                    mm.save(db, self.call, memory)
                    second = pool.submit(self.next_turn, turn + 1)
                    with self.assertRaises(TimeoutError):
                        second.result(0.5)
                    db.commit()
                    second.result(10)
                self.assertEqual(self.load()["turn"], turn + 1)
                self.assertEqual(self.load()["active"], "s2" if turn == 1 else "s1")

    def next_turn(self, turn):
        with psycopg.connect() as db:
            memory, _ = mm.merge(mm.load(db, self.call), turn, [subject("mother" if turn == 2 else "self")])
            mm.save(db, self.call, memory)

    def test_a_rollback_keeps_the_memory_as_it_was(self):
        memory, _ = mm.merge(mm.initial(), 1, [start()])
        with psycopg.connect() as db:
            mm.load(db, self.call)  # as every caller does; it opens the transaction that save() joins
            mm.save(db, self.call, memory)
            db.rollback()
        self.assertEqual(self.load(), mm.initial())


if __name__ == "__main__":
    unittest.main()
