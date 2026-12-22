"""Validates contracts/v2 events. Canonical copy: contracts/v2/events.py. The API and the voice worker each carry an
identical copy next to events.json, because their images have separate build contexts (`python contracts/v2/sync.py`).

No payload field is meant for free text: spaces and non-ASCII text are refused. A pattern cannot tell a short name or a
number from an id, so producers must only ever pass ids they generated, digests and reason codes.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

CONTRACT = json.loads(Path(__file__).with_name("events.json").read_text(encoding="utf-8"))
KINDS = CONTRACT["kinds"]
ENVELOPE = {"schema", "event_id", "call_id", "turn_id", "kind", "source", "ownership_epoch", "generation", "source_seq",
            "occurred_at", "payload"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
CODE = re.compile(r"[a-z][a-z_]{0,39}")
DIGEST = re.compile(r"[0-9a-f]{64}")
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z")  # fixed width, so text order is time order


class Invalid(ValueError):
    """The event does not match the contract. The message names the field, never its value."""


def stamp(moment=None):
    """A UTC time in the one accepted format."""
    return (moment or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def _time(value):
    try:
        return isinstance(value, str) and bool(TIME.fullmatch(value)) and bool(datetime.fromisoformat(value))
    except ValueError:
        return False


def _int(value):
    return type(value) is int and 0 <= value < 2**53


def _text(pattern):
    return lambda value: isinstance(value, str) and bool(pattern.fullmatch(value))


CHECKS = {"id": _text(ID), "code": _text(CODE), "digest": _text(DIGEST), "int": _int, "time": _time,
          "bool": lambda value: type(value) is bool, "tool": lambda value: value in CONTRACT["tools"],
          "outcome": lambda value: value in CONTRACT["outcomes"]}


def validate(event):
    """Return the event, or raise Invalid. Unknown fields, kinds and versions are refused, never ignored."""
    if not isinstance(event, dict) or set(event) != ENVELOPE:
        raise Invalid("envelope")
    if type(event["schema"]) is not int or event["schema"] != CONTRACT["schema"]:
        raise Invalid("schema")
    rule = KINDS.get(event["kind"]) if isinstance(event["kind"], str) else None
    if rule is None:
        raise Invalid("kind")
    if event["source"] not in rule["sources"]:
        raise Invalid("source")
    if not _uuid(event["event_id"]) or not _uuid(event["call_id"]):
        raise Invalid("event_id or call_id")
    if not (_uuid(event["turn_id"]) or (event["turn_id"] is None and not rule.get("turn"))):
        raise Invalid("turn_id")
    for field in ("ownership_epoch", "generation", "source_seq"):
        if not _int(event[field]):
            raise Invalid(field)
    if not _time(event["occurred_at"]):
        raise Invalid("occurred_at")
    payload = event["payload"]
    if not isinstance(payload, dict) or set(payload) != set(rule["payload"]):
        raise Invalid("payload")
    for field, kind in rule["payload"].items():
        if payload[field] is None and kind.endswith("?"):
            continue
        if not CHECKS[kind.rstrip("?")](payload[field]):
            raise Invalid("payload." + field)
    return event


def make(kind, call_id, source, *, turn_id=None, owner_epoch=0, generation=0, seq=0, at=None, event_id=None, **payload):
    """Build and validate an event. Optional payload fields left out become null.
    `owner_epoch` is the envelope field, because owner.changed has a payload field called epoch."""
    fields = {**{name: None for name, rule in KINDS.get(kind, {"payload": {}})["payload"].items() if rule.endswith("?")},
              **payload}
    return validate({"schema": CONTRACT["schema"], "event_id": str(event_id or uuid4()), "call_id": str(call_id),
                     "turn_id": None if turn_id is None else str(turn_id), "kind": kind, "source": source,
                     "ownership_epoch": owner_epoch, "generation": generation, "source_seq": seq,
                     "occurred_at": at or stamp(), "payload": fields})
