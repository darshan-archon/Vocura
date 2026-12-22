"""Pure reducer for one call: reduce(state, event) -> (state, effects). The rules are in contracts/v2/README.md.

Handlers get a private copy of the state, change it, and return (kind, fields) pairs in order. A handler that rejects
does so before changing anything. Times are fixed-width UTC text, so they are compared as text.
"""
from copy import deepcopy

from reception.actions import effect
from reception.state import CONSENT_TOOLS, ENDED, MUTED_PHASES, STATUS_RANK

AFTER_CLOSE = frozenset({"operation.reconciled", "staff.resolved", "safety.urgent", "playback.started",
                         "playback.completed", "playback.interrupted", "playback.unknown"})


def reduce(state, event):
    if event["event_id"] in state["seen"]:
        return state, []
    state = deepcopy(state)
    state["seen"].append(event["event_id"])
    state["revision"] += 1
    wanted = _refuse(state, event) or HANDLERS[event["kind"]](state, event)
    return state, [effect(f"{event['event_id']}:{n}", kind, **fields) for n, (kind, fields) in enumerate(wanted)]


def replay(state, events):
    effects = []
    for event in events:
        state, more = reduce(state, event)
        effects += more
    return state, effects


def _refuse(state, event):
    """The checks every event passes before its own rule."""
    if event["call_id"] != state["call_id"]:
        return _reject("wrong_call")
    if event["source"] == "voice" and event["ownership_epoch"] < state["epoch"]:
        return _reject("stale_owner")
    if event["source"] == "voice" and event["ownership_epoch"] > state["epoch"]:
        return _reject("unknown_owner") + [("snapshot.refresh", {})]
    if state["lifecycle"] == "closed" and event["kind"] not in AFTER_CLOSE:
        return _reject("call_closed")
    return []


def _reject(reason):
    return [("event.rejected", {"reason": reason})]


def _stop(state):
    return ("playback.stop", {"generation": state["generation"]})


def _review(reason):
    return ("review.open", {"reason": reason})


# Turns and responses

def _turn_submitted(state, event):
    payload, known = event["payload"], state["turns"].get(event["turn_id"])
    if known:
        same = (known["digest"], known["interrupted"]) == (payload["digest"], payload["interrupted"])
        return [] if same else _reject("turn_conflict")
    state["turns"][event["turn_id"]] = {"digest": payload["digest"], "interrupted": payload["interrupted"],
                                        "source": event["source"], "at": event["occurred_at"],
                                        "order": len(state["turns"]) + 1}
    state["generation"] += 1
    wanted = []
    if any(not r["protected"] and r["status"] in ("approved", "started") for r in state["responses"].values()):
        wanted.append(_stop(state))
    if not state["staff"]["muted"]:
        wanted.append(("turn.process", {"turn_id": event["turn_id"], "generation": state["generation"]}))
    return wanted


def _response_approved(state, event):
    payload, response_id = event["payload"], event["payload"]["response_id"]
    receipt = state["responses"].get(response_id)
    if receipt and receipt["turn_id"] is not None:
        return []
    if event["generation"] < state["generation"] and not payload["protected"]:
        return _reject("stale_generation")
    # A receipt that arrived first keeps its status, muted or not: a status never moves down.
    response = {**(receipt or {"status": "approved", "ended_at": None}),
                "turn_id": event["turn_id"], "protected": payload["protected"]}
    state["responses"][response_id] = response
    if state["staff"]["muted"] or response["status"] != "approved":
        return []
    return [("playback.play", {"response_id": response_id, "generation": state["generation"]})]


def _playback(state, event):
    status = event["kind"].removeprefix("playback.")
    response = state["responses"].setdefault(
        event["payload"]["response_id"],
        {"turn_id": None, "protected": False, "status": "approved", "ended_at": None})
    if STATUS_RANK[status] <= STATUS_RANK[response["status"]]:
        return []
    response["status"] = status
    response["ended_at"] = event["occurred_at"] if status in ENDED else None
    if status == "interrupted" and state["lifecycle"] == "active":
        state["generation"] += 1
    return []


# Offers and operations

def _offer_made(state, event):
    payload = event["payload"]
    if state["staff"]["muted"]:
        return _reject("staff_in_control")
    if state["staff"]["urgent"]:
        return _reject("urgent_open")
    if state["offers"].get(payload["offer_id"], -1) >= payload["offer_revision"]:
        return _reject("stale_offer")
    if not _newest(state, event["turn_id"]):
        return _reject("stale_turn")
    if payload["response_id"] in state["offer_responses"]:
        return _reject("response_reused")
    state["offer_responses"].append(payload["response_id"])
    state["offers"][payload["offer_id"]] = payload["offer_revision"]
    state["offer"] = {**payload, "turn_id": event["turn_id"], "made_at": event["occurred_at"]}
    return []


def _offer_cleared(state, event):
    offer_id, revision = event["payload"]["offer_id"], event["payload"]["offer_revision"]
    if state["offers"].get(offer_id, -1) > revision:
        return _reject("stale_offer")
    state["offers"][offer_id] = revision  # also when its offer.made is still on the way
    if state["offer"] and state["offer"]["offer_id"] == offer_id:
        state["offer"] = None
    return []


def _tool_proposed(state, event):
    payload = event["payload"]
    operation_id, tool, digest, write = (payload[key] for key in ("operation_id", "tool", "digest", "write"))
    known = state["operations"].get(operation_id)
    if known:
        same = (known["tool"], known["digest"], known["write"]) == (tool, digest, write)
        return [] if same else _reject("operation_conflict")
    if write == (tool == "read"):
        return _reject("invalid_tool")
    reason = _write_refusal(state, event) if write else None
    if reason:
        wanted = _reject(reason)
        if reason in ("offer_expired", "offer_unheard"):
            offer = state["offer"]
            wanted.append(("offer.readback", {key: offer[key] for key in ("offer_id", "offer_revision")}))
        return wanted
    state["operations"][operation_id] = {"tool": tool, "digest": digest, "write": write, "turn_id": event["turn_id"],
                                         "status": "pending", "unknowns": 0}
    if tool in CONSENT_TOOLS:
        state["offer"] = None
    return [("operation.send", {"operation_id": operation_id, "tool": tool, "digest": digest})]


def _write_refusal(state, event):
    if state["staff"]["muted"]:
        return "staff_in_control"
    if state["staff"]["urgent"]:
        return "urgent_open"
    if _open_writes(state):
        return "operation_outstanding"
    if not _newest(state, event["turn_id"]):
        return "stale_turn"
    turn = state["turns"][event["turn_id"]]
    return _consent_refusal(state, event, turn) if event["payload"]["tool"] in CONSENT_TOOLS else None


def _newest(state, turn_id):
    turn = state["turns"].get(turn_id)
    return turn is not None and turn["order"] == len(state["turns"])


def _consent_refusal(state, event, turn):
    """Why this turn is not the caller's agreement to the current offer, or None if it is."""
    offer, payload = state["offer"], event["payload"]
    if not offer or any(offer[key] != payload[key] for key in ("offer_id", "offer_revision", "tool", "digest")):
        return "offer_mismatch"
    if event["occurred_at"] >= offer["expires_at"]:
        return "offer_expired"
    if turn["order"] <= state["turns"][offer["turn_id"]]["order"] or turn["at"] <= offer["made_at"]:
        return "no_fresh_consent"
    if turn["interrupted"]:
        return "offer_unheard"
    response = state["responses"].get(offer["response_id"])
    if response is None or response["turn_id"] != offer["turn_id"]:
        return "offer_unheard"  # never released, so it was neither spoken nor shown
    if turn["source"] != "typed" and not (
            response["status"] == "completed" and offer["made_at"] < response["ended_at"] <= turn["at"]):
        return "offer_unheard"
    return None


def _open_writes(state):
    return sorted(operation_id for operation_id, operation in state["operations"].items()
                  if operation["write"] and operation["status"] in ("pending", "unknown"))


def _operation_reconciled(state, event):
    operation_id, outcome = event["payload"]["operation_id"], event["payload"]["outcome"]
    operation = state["operations"].get(operation_id)
    if operation is None:
        return _reject("unknown_operation")
    if operation["status"] in ("confirmed", "rejected"):
        return [] if operation["status"] == outcome else _reject("operation_settled")
    operation["status"] = outcome
    if outcome != "unknown":
        return []
    operation["unknowns"] += 1
    if operation["unknowns"] == 1:
        return [("operation.reconcile", {"operation_id": operation_id})]
    return [_review("operation_unknown")]


# Ownership and the end of the call

def _owner_changed(state, event):
    if event["payload"]["epoch"] <= state["epoch"]:
        return _reject("stale_owner")
    state["epoch"] = event["payload"]["epoch"]
    state["generation"] += 1
    return [_stop(state), ("snapshot.refresh", {})]


def _call_closed(state, event):
    state["lifecycle"] = "closed"
    state["generation"] += 1
    state["offer"] = None
    wanted = [("media.close", {})]
    wanted += [("operation.reconcile", {"operation_id": operation_id}) for operation_id in _open_writes(state)]
    if state["staff"]["phase"] not in ("none", "review", "resolved"):
        _move(state, "review", attempt=None)
        wanted.append(_review(state["staff"]["reason"]))
    return wanted


# Staff

def _move(state, phase, **fields):
    """Change the staff phase. Returns the unmute effect when that gives the call back to the assistant."""
    staff = state["staff"]
    was_muted = staff["muted"]
    staff.update(fields, phase=phase, muted=phase in MUTED_PHASES)
    unmuted = was_muted and not staff["muted"] and state["lifecycle"] == "active"
    return [("assistant.unmute", {})] if unmuted else []


def _request(staff):
    return ("staff.request", {"reason": staff["reason"], "urgent": staff["urgent"]})


def _staff_requested(state, event):
    staff = state["staff"]
    if staff["phase"] not in ("none", "resolved"):
        return []
    _move(state, "requested", attempt=None, urgent=False, reason=event["payload"]["reason"])
    state["offer"] = None
    return [_request(staff)]


def _safety_urgent(state, event):
    staff, closed = state["staff"], state["lifecycle"] == "closed"
    idle = staff["phase"] in ("none", "resolved")
    if staff["urgent"] and not idle:
        return []
    if idle:
        _move(state, "review" if closed else "requested", attempt=None)
    staff.update(urgent=True, reason=event["payload"]["reason"])
    state["offer"] = None
    if closed:
        return [_review(staff["reason"])]
    state["generation"] += 1
    return [_stop(state), _request(staff)]


def _staff_accepted(state, event):
    staff, attempt = state["staff"], event["payload"]["attempt"]
    if staff["phase"] in ("none", "resolved", "requested"):
        state["offer"] = None
        return _move(state, "claimed", attempt=attempt)
    return [] if staff["attempt"] == attempt else _reject("stale_attempt")


def _attempt_step(sources, target, change):
    """A handler for an event that only the current attempt may send, and only from the listed phases."""
    def handle(state, event):
        staff = state["staff"]
        if staff["attempt"] != event["payload"]["attempt"]:
            return _reject("stale_attempt")
        if staff["phase"] not in sources:
            return [] if staff["phase"] == target else _reject("invalid_transition")
        return change(state, target)
    return handle


def _start_checking(state, target):
    _move(state, target)
    state["generation"] += 1
    state["offer"] = None  # the caller's next words are to a person
    return [_stop(state), ("assistant.mute", {})]


def _ask_again(state, target):
    staff = state["staff"]
    unmute = _move(state, target, attempt=None, reason=staff["reason"] or "connection_failed")
    return [_request(staff)] + unmute


def _hand_back(state, target):
    return _move(state, target, attempt=None, urgent=False, reason=None)


def _staff_resolved(state, event):
    if state["staff"]["phase"] in ("none", "resolved"):
        return []
    return _move(state, "resolved", attempt=None, urgent=False, reason=None)


HANDLERS = {
    "turn.submitted": _turn_submitted,
    "response.approved": _response_approved,
    "playback.started": _playback,
    "playback.completed": _playback,
    "playback.interrupted": _playback,
    "playback.unknown": _playback,
    "offer.made": _offer_made,
    "offer.cleared": _offer_cleared,
    "tool.proposed": _tool_proposed,
    "operation.reconciled": _operation_reconciled,
    "owner.changed": _owner_changed,
    "call.closed": _call_closed,
    "staff.requested": _staff_requested,
    "safety.urgent": _safety_urgent,
    "staff.accepted": _staff_accepted,
    "media.checking": _attempt_step({"claimed"}, "checking", _start_checking),
    "staff.connected": _attempt_step({"checking", "recovering"}, "connected", _move),
    "media.lost": _attempt_step({"connected"}, "recovering", _move),
    "staff.failed": _attempt_step({"claimed", "checking", "recovering"}, "requested", _ask_again),
    "staff.handback": _attempt_step({"claimed", "checking", "connected", "recovering"}, "none", _hand_back),
    "staff.resolved": _staff_resolved,
}
