"""Per-turn conversation state. Persist meanings and provenance, never raw model I/O."""
from contextvars import ContextVar

_inferences = ContextVar("turn_inferences", default=None)
_active = ContextVar("dialogue", default=None)


def start_delivery():
    return _inferences.set([])


def finish_delivery(token):
    _inferences.reset(token)


def timing(purpose, elapsed, outcome):
    # Continues across speculative SQL rollbacks. Bounded by the dispatch loop.
    attempts = _inferences.get()
    if attempts is not None:
        attempts.append({"purpose": purpose, "ms": round(elapsed * 1000), "outcome": outcome})


def inferences():
    return list(_inferences.get() or [])


def begin(interrupted=False):
    return _active.set({"interrupted": bool(interrupted), "steps": {}, "author": "backend",
                        "dispatch": _inferences.get() or []})


def end(token):
    _active.reset(token)


def snapshot():
    return _active.get() or {}


def step(purpose, source):
    if _active.get() is not None:
        snapshot()["steps"][purpose] = source


def record(**fields):
    if _active.get() is not None:
        snapshot().update(fields)


def aside(*topics, mode="aside", author="backend"):
    # Listening mode is separate from both the protected stage and the
    # patient's permission to send audio to a cloud provider.
    record(mode=mode, topics=list(dict.fromkeys(topics))[:4], author=author)


def recent(db, call):
    # Stay on this call. Deliberately exclude said, reply, credential values,
    # dates, patient rows and arbitrary free text from the prompt.
    rows = db.execute("""SELECT dialogue FROM turns WHERE call_id=%s
                         ORDER BY at DESC LIMIT 12""", (call,)).fetchall()
    return [row[0] or {} for row in rows]


def project(rows):
    """Preserve the subject of a short follow-up, including after a clarification."""
    latest = rows[0] if rows else {}
    topics = []
    for row in rows:
        if row.get("mode") == "reset":
            break
        if row.get("topics"):
            topics.append(row["topics"])
        if len(topics) == 4:
            break
    return {"recent": topics[::-1], "interrupted": snapshot().get("interrupted", False),
            "previous": latest.get("mode", "workflow"),
            "open": latest.get("open", [])}


def last_mode(db, call):
    row = db.execute("""SELECT dialogue->>'mode' FROM turns WHERE call_id=%s
                        ORDER BY at DESC LIMIT 1""", (call,)).fetchone()
    return row[0] if row else None


def ordinary(mode):
    return mode in {"aside", "clarify", "objection", "pause", "public"}
