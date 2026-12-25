"""The state of one call as plain JSON values, and the constants its fields use."""
import json

SCHEMA = 1

# Playback statuses only move up this ranking, so a late completion never hides an interruption.
STATUS_RANK = {"approved": 0, "started": 1, "completed": 2, "unknown": 3, "interrupted": 4}
ENDED = frozenset({"completed", "unknown", "interrupted"})

PHASES = ("none", "requested", "claimed", "checking", "connected", "recovering", "review", "resolved")
MUTED_PHASES = frozenset({"checking", "connected", "recovering"})

# Mirrors consent_tools in events.json: the reducer reads no files. A test compares the two.
CONSENT_TOOLS = frozenset({"book", "move", "cancel"})


def initial(call_id, engine):
    return {"schema": SCHEMA, "call_id": call_id, "engine": engine, "lifecycle": "active",
            "revision": 0, "epoch": 0, "generation": 0,
            "seen": [], "turns": {}, "responses": {}, "offer": None, "offers": {}, "offer_responses": [], "operations": {},
            "staff": {"phase": "none", "attempt": None, "urgent": False, "reason": None, "muted": False}}


def dumps(state):
    """Canonical JSON: equal states give equal text."""
    return json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False)


def loads(text):
    return json.loads(text)
