"""Per-turn conversation state. Persist meanings and provenance, never raw model I/O."""
from contextvars import ContextVar

_inferences = ContextVar("turn_inferences", default=None)
_active = ContextVar("dialogue", default=None)


_lookups = ContextVar("turn_lookups", default=None)


def start_delivery():
    return _inferences.set([]), _lookups.set({})


def lookups():
    # Preserve first-read metrics through speculative SQL retries.
    return _lookups.get()


def finish_delivery(token):
    _inferences.reset(token[0])
    _lookups.reset(token[1])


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


def screened(intent, text):
    """A mild symptom with a clear wish to see a doctor is a booking; staff are shown that a symptom was mentioned."""
    import routing
    if intent == "clinical" and routing.wants_to_be_seen(text):
        record(symptom=True)
        return "book"
    return intent


def aside(*topics, mode="aside", author="backend"):
    # Listening mode is separate from both the protected stage and the
    # patient's permission to send audio to a cloud provider.
    record(mode=mode, topics=list(dict.fromkeys(topics))[:4], author=author)


def recent(db, call):
    # Stay on this call. Deliberately exclude said, reply, credential values,
    # dates, patient rows and arbitrary free text from the prompt.
    rows = db.execute("""SELECT dialogue FROM turns WHERE call_id=%s
                         AND NOT coalesce((dialogue->>'late')::boolean,false)
                         AND coalesce(dialogue->>'playback','') NOT IN ('suppressed','interrupted','substituted')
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
            "open": latest.get("open", []),
            "party": snapshot().get("party"), "barrier": snapshot().get("barrier"),
            "exploring": bool(snapshot().get("exploring")), "expects": latest.get("expects")}


def last_delivery(db, call):
    row = db.execute("""SELECT dialogue->>'mode',dialogue->>'provider' FROM turns WHERE call_id=%s
                        ORDER BY at DESC LIMIT 1""", (call,)).fetchone()
    return row or (None, None)


def last_mode(db, call):
    return last_delivery(db, call)[0]


def ordinary(mode):
    return mode in {"aside", "clarify", "objection", "pause", "public"}


def inherit(previous, text, active):
    """Carry semantic state across turns, without replaying a transcript.

    The relationship describes conversation only. It never supplies an
    authorized patient, a grant or a booking preference.
    """
    from speech_rules import surface
    raw = surface(text)
    if previous.get("mode") == "reset":
        previous = {}
    if active and previous.get("suspended") is True:
        record(suspended=True)
        if previous.get("barrier") in {"aloud", "existing", "explore"}:
            record(barrier=previous["barrier"])
    if previous.get("exploring"):
        record(exploring=True)
    party = previous.get("party")
    if any(term in raw for term in ("for myself", "actually for me", "mere liye", "मेरे लिए")):
        party = "self"
    elif "for my " in raw:
        role = raw.split("for my ")[-1].split()
        if role and role[0] in {"mother", "father", "mum", "dad", "wife", "husband", "sister",
                                "brother", "parent", "son", "daughter", "child", "friend"}:
            party = role[0]
    if party:
        record(party=party)


def finish(paused):
    meta = snapshot()
    if not meta.get("suspended"):
        meta.pop("barrier", None)
    if paused or meta.get("mode") == "reset":
        for key in ("party", "barrier", "exploring"):
            meta.pop(key, None)
    if meta.get("mode") in {"permission", "workflow"}:
        meta.pop("exploring", None)
    if meta.get("suspended") and not meta.get("mode"):
        record(mode="objection")
    if "expects" not in meta and meta.get("mode"):
        record(expects={"permission": "resume_consent", "public": "followup",
                        "clarify": "clarification", "objection": "new_goal",
                        "pause": "continue"}.get(meta["mode"], "open"))
