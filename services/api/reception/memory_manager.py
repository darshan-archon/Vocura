"""What the caller wants, and for whom, as plain JSON. The rules are in docs/v2s/M3-DESIGN.md, section 1.

merge() takes proposals, which may come from a model. record() takes facts the backend verified, and is the only way an
offer or an outcome gets in. Both are pure. A preference is never a fact, consent or verification.
Values are checked for their shape only: a person's name in small letters looks like a department. Whoever proposes must
take departments and doctors from the catalogue, or a name would be stored here.

A subject's tasks are in the order they were last worked on, so the last suspended one is the one to go back to. Task
ids are unique in the call. An information detour is removed when its answer is over. Each subject keeps its KEPT newest
finished tasks, so memory stays small however long the call is.
"""
import re
from copy import deepcopy
from datetime import date

from reception import state
from reception.events import CHECKS, Invalid

SCHEMA = 1
KEPT = 5
GOALS = ("book", "move", "cancel", "check", "register", "information")
RELATIONS = ("self", "mother", "father", "wife", "husband", "daughter", "son", "sister", "brother", "grandmother",
             "grandfather", "relative")
FINISHED = ("completed", "withdrawn")
OUTCOMES = ("completed", "unknown", "rejected")


class Conflict(Exception):
    """The stored memory is newer than, or different from, the one being saved."""


class _Ambiguous(Exception):
    """A pronoun could mean several people, or nobody mentioned so far."""


def _matches(pattern):
    return lambda value: isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _one_of(*values):
    return lambda value: isinstance(value, str) and value in values


def _day(value):
    try:
        return _matches(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")(value) and bool(date.fromisoformat(value))
    except ValueError:
        return False


PREFERENCES = {
    "department": lambda value: _matches(r"[a-z]+(?:(?: & |, |[ /'-])(?:[a-z]+|\([a-z]+\))){0,5}")(value) and 2 <= len(value) <= 40,
    "doctor": _matches(r"[a-z][a-z0-9_-]{0,63}"),  # clinics.id, such as h-<code>: text, not a number
    "not_doctor": lambda value: isinstance(value, list) and 0 < len(value) <= 20 and all(
        _matches(r"[a-z][a-z0-9_-]{0,63}")(one) for one in value),  # doctors refused so far, until one is named
    "day": _day,
    "period": _one_of("morning", "afternoon", "any"),
    "after_local": _matches(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"),
    "visit_type": _one_of("New visit", "Follow-up", "referral", "General visit"),  # as main.py stores it
}
KEY = _one_of(*PREFERENCES)
PROPOSALS = {
    "subject": {"relation": _one_of(*RELATIONS)},
    "reference": {"word": _matches(r"[^\W\d_][^\s\d]{0,19}")},  # any language; the word itself is never stored
    "start": {"goal": _one_of(*GOALS)},
    "detour": {"goal": _one_of("information")},
    "resume": {},
    "withdraw": {},
    "prefer": {"key": KEY, "value": lambda value: True},  # the value is checked by its key
    "forget": {"key": KEY},
    "unsettle": {},
}
FACTS = {
    "offer_made": {"offer_id": CHECKS["id"], "offer_revision": CHECKS["int"], "memory_revision": CHECKS["int"],
                   "preferences": lambda value: isinstance(value, dict) and all(
                       KEY(key) and PREFERENCES[key](one) for key, one in value.items())},
    "offer_cleared": {"offer_id": CHECKS["id"], "offer_revision": CHECKS["int"]},
    "outcome": {"task": CHECKS["id"], "operation_id": CHECKS["id"], "outcome": _one_of(*OUTCOMES)},
}


def initial():
    return {"schema": SCHEMA, "revision": 0, "turn": 0, "active": "s1", "question": None,
            "subjects": {"s1": {"relation": "self", "revision": 0, "tasks": []}}}


def active_task(memory):
    """The active subject and its pending task, or None. No other subject can have a pending task."""
    subject = memory["subjects"][memory["active"]]
    return subject, next((task for task in subject["tasks"] if task["status"] == "pending"), None)


def wanted(task):
    """A task's preferences as {key: value}: what an offer for it depends on."""
    return {key: one["value"] for key, one in task["preferences"].items()}


def merge(memory, turn, proposals):
    """Apply one turn's proposals in order. Raises Invalid, with nothing applied, if any of them is malformed."""
    if not CHECKS["int"](turn) or not isinstance(proposals, list):
        raise Invalid("turn or proposals")
    if turn <= memory["turn"]:
        return memory, []
    for proposal in proposals:
        _validate(proposal, PROPOSALS)
        if proposal["kind"] == "prefer" and not PREFERENCES[proposal["key"]](proposal["value"]):
            raise Invalid("prefer." + proposal["key"])
    work = _Work(memory, turn)
    work.missed_turns()
    try:
        for proposal in proposals:
            fields = {key: value for key, value in proposal.items() if key != "kind"}
            getattr(work, proposal["kind"])(**fields)
    except _Ambiguous:
        question = {"about": "subject", "options": work.relatives()}
        work = _Work(memory, turn)
        work.missed_turns()
        work.memory["question"] = question
        work.effects.append({"kind": "clarify", **deepcopy(question)})
    work.memory["turn"] = turn
    return work.finish()


def record(memory, fact):
    """Apply one backend fact. A late or repeated fact changes nothing; a malformed one raises Invalid."""
    _validate(fact, FACTS)
    work = _Work(memory, memory["turn"])
    fields = {key: value for key, value in fact.items() if key != "kind"}
    getattr(work, fact["kind"])(**fields)
    return work.finish()


def _validate(item, kinds):
    kind = item.get("kind") if isinstance(item, dict) else None
    rule = kinds.get(kind) if isinstance(kind, str) else None
    if rule is None or set(item) != {"kind", *rule}:
        raise Invalid("kind or fields")
    for field, check in rule.items():
        if not check(item[field]):
            raise Invalid(f"{kind}.{field}")


def _number(name):
    return int(name[1:])


class _Work:
    """A private copy of the memory while one turn or fact is applied. Each proposal and fact kind is a method."""

    def __init__(self, memory, turn):
        self.before, self.memory, self.turn, self.effects = memory, deepcopy(memory), turn, []
        self.named = set()  # relatives this turn named
        self.doctors = set()  # tasks this turn named a doctor for

    def finish(self):
        """Count the changes, tidy up, and report which tasks this left suspended or brought back."""
        memory, before, moved = self.memory, self.before, []
        for name, subject in memory["subjects"].items():
            old = before["subjects"].get(name, {"tasks": []})
            finished = sorted((t["id"] for t in subject["tasks"] if t["status"] in FINISHED), key=_number)
            subject["tasks"] = [t for t in subject["tasks"] if t["id"] not in finished[:-KEPT]]
            subject["revision"] += subject != old
            was = {task["id"]: task["status"] for task in old["tasks"]}
            for task in subject["tasks"]:
                change = (was.get(task["id"]), task["status"])
                if change in (("pending", "suspended"), ("suspended", "pending")):
                    kind = "task.suspended" if change[1] == "suspended" else "task.resumed"
                    moved.append({"kind": kind, "subject": name, "task": task["id"]})
        memory["revision"] += {**memory, "turn": before["turn"]} != before
        return memory, self.effects + sorted(moved, key=lambda effect: effect["kind"] == "task.resumed")

    def tasks(self):
        return [task for subject in self.memory["subjects"].values() for task in subject["tasks"]]

    def relatives(self):
        subjects = self.memory["subjects"]
        return [subjects[name]["relation"] for name in sorted(subjects, key=_number) if subjects[name]["relation"] != "self"]

    def drop(self, task, reason):
        offer, task["offer"] = task["offer"], None
        if offer:
            self.effects.append({"kind": "offer.invalidate", "offer_id": offer["id"], "offer_revision": offer["revision"],
                                 "reason": reason})

    def leave(self, reason):
        """Stop the pending task, if there is one."""
        subject, task = active_task(self.memory)
        if task is None:
            return
        if task["goal"] == "information":
            subject["tasks"].remove(task)
            return
        self.drop(task, reason)
        task["status"] = "suspended"

    def activate(self, task):
        if task["status"] != "pending":
            self.leave("task_suspended")
            task["status"] = "pending"
            tasks = active_task(self.memory)[0]["tasks"]
            tasks.remove(task)
            tasks.append(task)

    def suspended(self):
        tasks = active_task(self.memory)[0]["tasks"]
        return next((task for task in reversed(tasks) if task["status"] == "suspended"), None)

    def target(self):
        """The task a correction or a withdrawal is about. During a detour that is the task it interrupted."""
        pending = active_task(self.memory)[1]
        if pending and pending["goal"] != "information":
            return pending
        return self.suspended() or pending

    # Proposals

    def subject(self, relation):
        subjects = self.memory["subjects"]
        self.memory["question"] = None
        if relation != "self":
            self.named.add(relation)
        name = next((name for name in subjects if subjects[name]["relation"] == relation), None)
        if name == self.memory["active"]:
            return
        self.leave("subject_changed")
        if name is None:
            name = f"s{len(subjects) + 1}"
            subjects[name] = {"relation": relation, "revision": 0, "tasks": []}
        self.memory["active"] = name
        self.resume()

    def reference(self, word):
        # "My mother ... she": the relative this turn named is meant, or an answered question would be asked again.
        people = list(self.named) if len(self.named) == 1 else self.relatives()
        if len(people) != 1:
            raise _Ambiguous
        self.subject(people[0])

    def start(self, goal):
        subject, pending = active_task(self.memory)
        if pending and pending["goal"] == goal:
            return
        task = next((t for t in reversed(subject["tasks"]) if t["goal"] == goal and t["status"] == "suspended"), None)
        if task is None:
            newest = max((_number(t["id"]) for t in self.tasks()), default=0)
            task = {"id": f"t{newest + 1}", "goal": goal, "status": "suspended", "preferences": {}, "offer": None,
                    "outcome": None, "refused": 0}
            subject["tasks"].append(task)
        self.activate(task)

    detour = start

    def resume(self):
        task = self.suspended()
        if task:
            self.activate(task)

    def withdraw(self):
        task = self.target()
        if task:
            self.drop(task, "task_withdrawn")
            task["status"] = "withdrawn"

    def prefer(self, key, value):
        task = self.target()
        if task is None:
            return
        self.activate(task)
        if key == "not_doctor":
            old = wanted(task).get(key, [])
            value = (old + [one for one in value if one not in old])[-20:]
        if key == "doctor":
            self.doctors.add(task["id"])
            task["preferences"].pop("not_doctor", None)
        if wanted(task).get(key) != value:
            task["preferences"][key] = {"value": value, "source_turn": self.turn}
            self.changed(task, key)

    def forget(self, key):
        task = self.target()
        if task is None:
            return
        self.activate(task)
        # Also when the key was not set: the caller has just refused something the offer may contain.
        if task["preferences"].pop(key, None):
            self.changed(task, key)
        self.refuse(task, "preference_changed")

    def unsettle(self):
        """Something about the request was not understood, so a yes that follows may not mean the offer."""
        task = self.target()
        if task:
            self.refuse(task, "unsettled")

    def refuse(self, task, reason):
        """`refused` is the last turn that turned something down. The tool gateway binds proposals to it."""
        task["refused"] = self.turn
        self.drop(task, reason)

    def missed_turns(self):
        """A turn that never got here may have been a correction, so no offer outlives the gap."""
        if self.turn > self.memory["turn"] + 1:
            for task in self.tasks():
                if task["status"] in ("pending", "suspended"):
                    self.refuse(task, "turn_missed")

    def changed(self, task, key):
        if key == "department" and task["id"] not in self.doctors:
            task["preferences"].pop("doctor", None)
        self.drop(task, "preference_changed")

    # Facts

    def offer_made(self, offer_id, offer_revision, memory_revision, preferences):
        """Attach an offer only to the memory it was computed from: same subject, task and preferences."""
        task = active_task(self.memory)[1]
        if (memory_revision != self.memory["revision"] or task is None or task["goal"] not in state.CONSENT_TOOLS
                or preferences != wanted(task) or any(t["status"] == "unknown" for t in self.tasks())):
            return
        old = task["offer"]
        if old and old["id"] == offer_id and old["revision"] >= offer_revision:
            return
        if old and old["id"] != offer_id:
            self.drop(task, "superseded")
        task["offer"] = {"id": offer_id, "revision": offer_revision, "preferences": dict(preferences)}

    def offer_cleared(self, offer_id, offer_revision):
        for task in self.tasks():
            if task["offer"] and task["offer"]["id"] == offer_id and task["offer"]["revision"] <= offer_revision:
                task["offer"] = None

    def outcome(self, task, operation_id, outcome):
        """What became of an operation, for the task it was sent for, whoever the caller talks about by now."""
        name, task = next(((name, one) for name, subject in self.memory["subjects"].items()
                           for one in subject["tasks"] if one["id"] == task), (None, None))
        if task is None or task["goal"] == "information" or task["status"] == "completed":
            return
        last = task["outcome"]
        if last and last["operation_id"] == operation_id and last["result"] != "unknown":
            return  # settled
        if task["status"] == "unknown" and last["operation_id"] != operation_id:
            return
        self.drop(task, "outcome")
        task["outcome"] = {"operation_id": operation_id, "result": outcome}
        if outcome != "rejected":
            task["status"] = outcome  # also after a withdrawal: what the hospital did outweighs what was said
        elif task["status"] == "unknown":
            task["status"] = "suspended"
            if name == self.memory["active"] and active_task(self.memory)[1] is None:
                self.activate(task)


# Storage

def load(db, call):
    """The memory of a call, locked until the caller's transaction ends. A call without a row gets initial()."""
    row = _row(db, call)
    if row is None:  # there is no row to lock yet, and two first turns must not both start from nothing
        db.execute("SELECT pg_advisory_xact_lock(870050, hashtext(%s))", (str(call),))
        row = _row(db, call)
    if row is None:
        return initial()
    revision, turn, active, question = row
    subjects = db.execute("""SELECT subject,relation,revision,tasks FROM conversation_subjects WHERE call_id=%s
        ORDER BY length(subject),subject""", (call,)).fetchall()
    return {"schema": SCHEMA, "revision": revision, "turn": turn, "active": active, "question": question,
            "subjects": {name: {"relation": relation, "revision": changed, "tasks": tasks}
                         for name, relation, changed, tasks in subjects}}


def _row(db, call):
    return db.execute("SELECT revision,turn,active,question FROM call_memory WHERE call_id=%s FOR UPDATE",
                      (call,)).fetchone()


def save(db, call, memory):
    """Store the memory in the transaction that load() opened. Raises Conflict rather than replace a newer or different one."""
    question = state.dumps(memory["question"]) if memory["question"] else None
    with db.transaction():
        stored = db.execute("""INSERT INTO call_memory AS m (call_id,revision,turn,active,question)
            VALUES (%s,%s,%s,%s,%s::jsonb) ON CONFLICT (call_id) DO UPDATE SET revision=excluded.revision,
                turn=excluded.turn,active=excluded.active,question=excluded.question,updated_at=now()
            WHERE m.revision<excluded.revision OR (m.revision=excluded.revision AND m.turn<excluded.turn)""",
                            (call, memory["revision"], memory["turn"], memory["active"], question)).rowcount
        if not stored:
            if load(db, call) != memory:
                raise Conflict
            return
        for name, subject in memory["subjects"].items():
            db.execute("""INSERT INTO conversation_subjects(call_id,subject,relation,tasks,revision)
                VALUES (%s,%s,%s,%s::jsonb,%s) ON CONFLICT (call_id,subject) DO UPDATE SET
                    relation=excluded.relation,tasks=excluded.tasks,revision=excluded.revision""",
                       (call, name, subject["relation"], state.dumps(subject["tasks"]), subject["revision"]))
