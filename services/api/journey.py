"""What staff see of a call that the 2.0+S engine follows: each request to the hospital with its state, what the caller
asked for and for whom, and which replies were heard.

Read from reception_events and conversation_subjects. Closed words, dates and catalogue names only, never what the caller
said. A call without such rows has no journey, and its pages stay as they were."""
from datetime import date

import doctor_choice
from reception import memory_manager

GOALS = {"book": "Wants an appointment", "move": "Wants to change an appointment", "cancel": "Wants to cancel an appointment",
         "check": "Asked about an appointment", "register": "Wants to register"}
PERIODS = {"morning": "mornings", "afternoon": "afternoons", "any": "any time of day"}
CLEARED = {"expired": "expired"}


def rows(db, call):
    return db.execute("SELECT event,at FROM reception_events WHERE call_id=%s ORDER BY revision LIMIT 2000", (call,)).fetchall()


def actions(stored):
    """[{tool, state, at}], oldest first. States: offered (waits for the caller's yes), sent (waits for the hospital),
    confirmed, rejected, unknown, expired, dropped (the caller did not take it up)."""
    found, sent = [], {}

    def offered(tool=None):
        return next((a for a in reversed(found) if a["state"] == "offered" and tool in (None, a["tool"])), None)
    for event, at in stored:
        kind, payload, action = event["kind"], event["payload"], None
        if kind == "offer.made" or kind == "tool.proposed" and payload["write"]:
            action = offered(payload["tool"])
            if not action:
                action = {"tool": payload["tool"]}
                found.append(action)
            action["state"] = "offered" if kind == "offer.made" else "sent"
            if kind == "tool.proposed":
                sent[payload["operation_id"]] = action
        elif kind == "operation.reconciled":
            action = sent.get(payload["operation_id"])
            if action:
                action["state"] = payload["outcome"]
        elif kind in ("offer.cleared", "call.closed"):
            action = offered(payload["offer_id"].removeprefix("offer:") if kind == "offer.cleared" else None)
            if action:
                action["state"] = CLEARED.get(payload["reason"], "dropped")
        if action:
            action["at"] = at.isoformat()
    return found


def heard(stored):
    """{turn id: completed, or interrupted when the caller spoke over the reply}"""
    return {event["payload"]["response_id"].removeprefix("r:"): event["kind"].removeprefix("playback.")
            for event, _ in stored if event["kind"] in ("playback.completed", "playback.interrupted")}


def notes(db, call):
    """[{person, items: [{what, value, replaced}]}]. `replaced` marks what the caller took back."""
    subjects = db.execute("""SELECT relation,tasks FROM conversation_subjects WHERE call_id=%s
        ORDER BY length(subject),subject""", (call,)).fetchall()
    clinics = doctor_choice.catalogue(db) if subjects else []
    names = {"department": {name: row[1] for row in clinics for name in (row[1].lower(), row[3])},
             "doctor": {row[0]: row[2] for row in clinics}}
    found = []
    for relation, tasks in subjects:
        items = []
        for task in tasks[-3:]:
            if task["goal"] not in GOALS:
                continue
            values = [("goal", GOALS[task["goal"]])]
            for key, one in task["preferences"].items():
                check = memory_manager.PREFERENCES.get(key)
                if check and check(one["value"]) and (shown := _shown(key, one["value"], names)):
                    values.append((key, shown))
            items += [{"what": what, "value": value, "replaced": task["status"] == "withdrawn"} for what, value in values]
        if items and relation in memory_manager.RELATIONS:
            found.append({"person": "the caller" if relation == "self" else relation, "items": items})
    return found


def _shown(key, value, names):
    if key == "not_doctor":  # the page has no label for it
        return None
    if key in names:
        return names[key].get(value)
    if key == "day":
        day = date.fromisoformat(value)
        return f"{day:%a} {day.day} {day:%b}"
    if key == "after_local":
        return "after " + value
    return PERIODS.get(value, value)
