"""The bounded, identity-free context of a call's next turn (M3-DESIGN.md section 3). Reads only.

Nothing the caller said and no reply sentence is sent, because redaction cannot recognise every name, number, date or
health fact. Recent turns are reduced to values from closed lists, and the turns' words are never read.
"""
import json
import re

import desk_dialogue
import dialogue_tools
import doctor_choice
from reception import memory_manager, recovery, reducer, state

BUDGET = 1600  # characters of compact JSON
MODES = frozenset("aside clarify objection pause public reset permission workflow".split())
QUESTIONS = frozenset(desk_dialogue.LINES) | {"doctors", "departments", "requested_field", "readback", "clarifying"}
LANGUAGES = ("en-IN", "hi-IN")


def _task(subject):
    """The subject's pending task, else the newest one still open. During a detour, the task it interrupted."""
    tasks = [t for t in subject.get("tasks", []) if t["status"] not in ("completed", "withdrawn")]
    tasks = [t for t in tasks if t["goal"] != "information"] or tasks
    return next((t for t in tasks if t["status"] == "pending"), tasks[-1] if tasks else None)


def _detour(subject):
    return any(t["goal"] == "information" and t["status"] == "pending" for t in subject.get("tasks", []))


def _mode(dialogue):
    mode = (dialogue or {}).get("mode")
    return mode if isinstance(mode, str) and mode in MODES else None


def _fragments(rows):
    """What kind of turn the last four were, oldest first. `rows` are newest first."""
    found = []
    for _, _, dialogue in rows:
        mode = _mode(dialogue)
        if mode == "reset" or len(found) == 4:
            break
        if mode:
            topics = [t for t in dialogue.get("topics") or [] if isinstance(t, str) and t in dialogue_tools.PUBLIC]
            found.append({"mode": mode, "topics": list(dict.fromkeys(topics))[:4]})
    return found[::-1]


def _preferences(db, task):
    """The task's preferences with known keys and valid values. A department and a doctor must be in the catalogue."""
    found, clinics = {}, None
    for key, one in (task["preferences"] if task else {}).items():
        check, value = memory_manager.PREFERENCES.get(key), one.get("value")
        if not check or not check(value) or key == "not_doctor":  # only for the search: the model chooses no doctor
            continue
        if key in ("department", "doctor"):
            clinics = doctor_choice.catalogue(db) if clinics is None else clinics
            known = ({row[0] for row in clinics} if key == "doctor"
                     else {name for row in clinics for name in (row[1].lower(), row[3])})
            if value not in known:
                continue
        turn = one.get("source_turn")
        found[key] = {"value": value, "source_turn": turn if type(turn) is int else None}
    return found


def _can_confirm(db, runtime):
    """Whether the reducer would accept a yes spoken now: asked of its own rule, with that turn added."""
    offer = runtime and runtime["offer"]
    if not offer or runtime["lifecycle"] != "active" or offer["tool"] not in state.CONSENT_TOOLS:
        return False
    heard = runtime["responses"].get(offer["response_id"], {}).get("ended_at")
    now = recovery.after(max(offer["made_at"], heard or ""), db.execute("SELECT clock_timestamp()").fetchone()[0])
    turn = {"interrupted": False, "source": "voice", "at": now, "order": len(runtime["turns"]) + 1}
    proposed = {"turn_id": "next", "occurred_at": now,
                "payload": {key: offer[key] for key in ("offer_id", "offer_revision", "tool", "digest")}}
    return reducer._write_refusal({**runtime, "turns": {**runtime["turns"], "next": turn}}, proposed) is None


def build(db, call, memory, runtime_state, language):
    subjects = memory.get("subjects", {})
    active = subjects.get(memory.get("active"))
    task = _task(active) if active else None
    preferences = _preferences(db, task)
    rows = db.execute("""SELECT turn_id, reply, dialogue FROM turns WHERE call_id=%s
                         ORDER BY at DESC LIMIT 12""", (call,)).fetchall()
    latest_id, reply, latest = rows[0] if rows else (None, "", None)
    latest = latest or {}

    responses = runtime_state["responses"] if runtime_state else {}
    offer = runtime_state and runtime_state["offer"]
    previous_offer = None
    if offer:
        response = responses.get(offer["response_id"])
        previous_offer = {"revision": offer["offer_revision"],
                          "playback": response["status"] if response else "not_released"}
    elif not runtime_state and task and task.get("offer"):
        previous_offer = {"revision": task["offer"].get("revision"), "playback": "unknown"}

    pending = []
    if (memory.get("question") or {}).get("about") == "subject":
        pending.append("clarify_subject")
    stage = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    if stage and stage[0] not in (None, "done"):
        pending.append("verify_identity")
    if runtime_state:
        writes = [o for o in runtime_state["operations"].values() if o["write"]]
        if any(o["status"] == "pending" for o in writes):
            pending.append("operation_outstanding")
        if any(o["status"] == "unknown" for o in writes):
            pending.append("outcome_unknown")
        staff = runtime_state["staff"]
        if staff["phase"] not in ("none", "resolved"):
            pending.append("urgent_open" if staff["urgent"] else "staff_requested")
    if task and task["status"] == "unknown" and "outcome_unknown" not in pending:
        pending.append("outcome_unknown")
    if task and task["goal"] == "book" and task["status"] == "pending":
        if "department" not in preferences and "doctor" not in preferences:
            pending.append("need_department")
        if "day" not in preferences:
            pending.append("need_day")

    found = {"active_subject": memory.get("active") if active else None,
             "relation": active["relation"] if active and active["relation"] in memory_manager.RELATIONS else None,
             "goal": task["goal"] if task else None, "status": task["status"] if task else None,
             "detour": bool(active) and _detour(active),
             "preferences": preferences, "previous_offer": previous_offer, "pending": pending,
             "can_confirm": _can_confirm(db, runtime_state), "language": language if language in LANGUAGES else None,
             "previous": _mode(latest) or "workflow", "interrupted": bool(latest.get("interrupted"))}
    others = [{"subject": key, "relation": subject["relation"], "goal": other["goal"], "status": other["status"]}
              for key, subject in subjects.items() if key != memory.get("active") and (other := _task(subject))]
    if others:
        found["other_tasks"] = others
    # The question the caller last heard, as a key: the sentence itself can name a person.
    question = desk_dialogue.topic_of(reply)
    if question in QUESTIONS and responses.get(f"r:{latest_id}", {}).get("status") not in ("interrupted", "unknown"):
        found["last_question"] = question
    found["fragments"] = _fragments(rows)

    def size():
        return len(json.dumps(found, ensure_ascii=False, separators=(",", ":")))

    while size() > BUDGET and found["fragments"]:
        found["fragments"].pop(0)
    for extra in ("last_question", "other_tasks"):
        if size() > BUDGET:
            found.pop(extra, None)
    return found
