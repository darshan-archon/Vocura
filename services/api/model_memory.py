"""Fast answers: the model's past decisions, reused when a caller says exactly the same thing again.

Callers ask the same few things all day ("what are your timings", "is there parking"). Each of those used to wait for
the local model twice: once to screen the words for distress, once to pick the approved passage that answers them.
Here each decision is remembered under a hash of the normalised words (and, for passages, of the evidence shown), so
the next caller who says the same words gets the answer without waiting.

The rules keep the safety screen in charge:
  * nothing a caller said is stored, only a SHA-256 hash of it with the prompt and model version;
  * a staff label belongs only to its caller. It permanently disqualifies that key from reuse,
    even if later model answers are administrative. Followers must run an independent screen.
  * any other decision is reused only after the model has given it twice, and never again once the model has
    disagreed with itself on those words;
  * a new prompt or model version starts a fresh memory, because the version is part of every key.

When identical stateless intent prompts arrive during the same inference, they can share that
one evaluation. This is independent of durable memory: a group is never treated as a quorum.
Each turn records how it was decided (rules, memory or model), so the desk can show which answers were instant.
"""
import os
import contextvars
import hashlib
import json
import re
import sys
import threading
import unicodedata
from dataclasses import dataclass

from psycopg.types.json import Jsonb

import model_gate
import dialogue_state

MODEL = model_gate.model()
ROLES = {"intent": "classify", "passage": "select_evidence", "dialogue": "plan", "plan": "plan",
         "interpret": "plan", "answer": "plan"}  # which model each answer came from
VERSIONS = {"interpret": "interpret-v1", "answer": "answer-v1", "general": "approved-public-v2", "dialogue": "dialogue-v3", "intent": "intent-v5" if os.getenv("VOCURA_CONVERSATION_ENGINE") == "unified" else "intent-v3", "passage": "passage-v2", "plan": "plan-v2", "danger": "danger-v3"}  # bump when a prompt changes, so old answers are worked out again
# Health labels from the safety screen are never replayed from memory: each one is asked again.
HEALTH = ("staff", "clinical", "now", "maybe")
AGREE = 2

closed = contextvars.ContextVar("model_closed", default=False)      # main.run_turn: no more questions in this turn
decided = contextvars.ContextVar("decided_by", default="rules")
# Answers already counted in this pass of a turn: one inference is one vote, however many readers ask for it.
counted = contextvars.ContextVar("model_counted", default=None)
# Set by main.run_turn: model answers already fetched for this turn, keyed by (purpose, key). While it is set, a question
# the memory cannot answer raises NeedModel instead of asking the model inside the caller's database transaction.
ready = contextvars.ContextVar("model_ready", default=None)
fresh_screens = contextvars.ContextVar("fresh_screens", default=False)


@dataclass(frozen=True)
class SharedIntent:
    """One concurrent inference only counts as one observation for durable memory."""
    label: str


class _Flight:
    def __init__(self):
        self.done = threading.Event()
        self.label = None
        self.dropped = False


_flights = {}
_flights_lock = threading.Lock()


def screen(key, model):
    """Join identical, in-progress classifications only. No text, call state or replies in this table."""
    with _flights_lock:
        flight = _flights.get(key)
        leader = flight is None
        if leader:
            flight = _flights[key] = _Flight()
    if not leader:
        left = model_gate.remaining()
        if not flight.done.wait(max(0, left if left is not None else model_gate.TURN_SECONDS)):
            raise model_gate.Busy("The concurrent screen exceeded this turn's budget")
        if flight.label is None:
            if flight.dropped:      # nobody needed that one any more, which says nothing about these words: ask ourselves
                return classify(model)
            raise model_gate.Unavailable("The concurrent screen failed")
        # Never fan a model-only warning out to other calls. Re-evaluate
        # outside the flight under the follower's own model deadline.
        if flight.label == "staff":
            return classify(model)
        model_gate.count_shared()
        return SharedIntent(flight.label)
    try:
        label = classify(model)
        flight.label = label
        return label
    except model_gate.Dropped:
        flight.dropped = True
        raise
    finally:
        with _flights_lock:
            del _flights[key]
            flight.done.set()


def classify(model):
    label = model()
    # "clinical" (a health question for staff, not an emergency) is a valid screen result since the V24 screen.
    # It used to be rejected here, so every clinical result was recorded as an unavailable screen.
    if label not in ("staff", "clinical", "book", "other"):
        raise ValueError("Invalid screening result")
    return label


class NeedModel(BaseException):
    """The turn needs the model. The caller rolls its transaction back, asks `model()` with no lock or connection held,
    puts the answer (or the error) in `ready`, and runs the turn again. A BaseException, so that no `except Exception`
    on the way out mistakes it for a failure."""

    def __init__(self, purpose, digest, model, flight_key=None):
        super().__init__(purpose)
        self.purpose, self.digest, self.model = purpose, digest, model
        self.flight_key = flight_key

    def fetch(self):
        if self.flight_key is not None:
            return screen(self.flight_key, self.model)
        return self.model()


def normalise(text):
    text = unicodedata.normalize("NFC", text or "").lower()
    text = re.sub(r"[^\w\sऀ-ॿ]", " ", text)
    return " ".join(text.split())


def key(purpose, text, evidence=None):
    import dialogue_tools
    import runtime_trace
    # The planner may run on a model of its own (VOCURA_DIALOGUE_MODEL): its answers are never kept for the other one.
    name = dialogue_tools.model() if ROLES.get(purpose) == "plan" else MODEL
    material = [VERSIONS[purpose], name, runtime_trace.digests.get(name,"unobserved"), normalise(text)]
    if purpose == "intent":
        import contextual
        import main
        # The exact instructions are part of the key, so an edited prompt never reuses an answer to the old one.
        material.append(hashlib.sha256("\x1f".join((main.SCREEN_POLICY, contextual.DIRECTORY_POLICY,
                                                     contextual.ORIENTATION_POLICY)).encode()).hexdigest())
        if contextual.enabled():
            material.extend([contextual.VERSION, str(contextual.navigation_candidate(text))])
    if purpose == "danger":
        import danger
        material.append(hashlib.sha256(json.dumps([danger.PROMPT, danger.EXAMPLES], ensure_ascii=False).encode()).hexdigest())
    if evidence is not None:
        material.append(json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return hashlib.sha256("\x1f".join(material).encode()).hexdigest()


def recall(db, purpose, digest):
    """Return the usable answer and whether the model has ever disagreed."""
    row = db.execute("SELECT answer, agreed, conflicted FROM model_memory WHERE purpose=%s AND key=%s",
                     (purpose, digest)).fetchone()
    if not row:
        return None, False
    answer, agreed, conflict = row
    # Old databases may contain high-confidence alerts learned before
    # this policy. Do not replay them, even while another screen is pending.
    if conflict or (purpose in ("intent", "danger") and answer in HEALTH):
        return None, True
    if agreed < AGREE:
        return None, False
    # A turn keeps its rows until it is saved, and everybody who asks for the visiting hours shares this one. The count is
    # only for the statistics, so whoever finds the row in use leaves it: no caller may wait for another call's turn.
    db.execute("""UPDATE model_memory SET hits=hits+1, used_at=now() WHERE (purpose, key) IN
        (SELECT purpose, key FROM model_memory WHERE purpose=%s AND key=%s FOR UPDATE SKIP LOCKED)""", (purpose, digest))
    return answer, False


def learn(db, purpose, digest, answer):
    """Count one more model answer for these words; a different answer marks them as never to be reused."""
    warning = purpose in ("intent", "danger") and answer in HEALTH
    db.execute("""INSERT INTO model_memory(purpose, key, answer, conflicted) VALUES (%s, %s, %s, %s)
        ON CONFLICT (purpose, key) DO UPDATE SET
            agreed = model_memory.agreed + (model_memory.answer = excluded.answer)::int,
            conflicted = model_memory.conflicted OR excluded.conflicted OR model_memory.answer <> excluded.answer,
            learned_at = now()""", (purpose, digest, Jsonb(answer), warning))


def ask(db, purpose, text, model, evidence=None):
    """The answer for `text`: from memory when safe, otherwise from `model()` (and remembered). Sets `decided`."""
    digest = key(purpose, text, evidence)
    if purpose in ("dialogue", "plan", "general", "interpret", "answer"):
        # A conversational answer belongs to this single turn. No retention,
        # replay across calls, or shared inference based on another caller.
        fetched = ready.get()
        if fetched is None:
            return model()
        if (purpose, digest) not in fetched and (closed.get() or deferral_unsafe()):
            raise model_gate.Busy("Not asked while the call is locked")
        if (purpose, digest) not in fetched:
            raise NeedModel(purpose, digest, model)
        answer = fetched[purpose, digest]
        dialogue_state.step(purpose, "model")
        decided.set("model")
        if isinstance(answer, Exception):
            raise answer
        return answer
    # Public egress requires a fresh, independent screening decision,
    # including after a warm cache or a concurrent identical question.
    # Re-entry still consumes the result fetched for this very turn.
    fresh = fresh_screens.get() and purpose in ("intent", "danger")
    if fresh:
        known, conflict = None, False
    else:
        with db.transaction():
            known, conflict = recall(db, purpose, digest)
    fetched = ready.get()
    if fetched is not None and (purpose, digest) in fetched:
        answer = fetched[(purpose, digest)]
        # A fresh warning or failure must never be hidden by a racing hit.
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, SharedIntent) and conflict and answer.label not in HEALTH:
            raise model_gate.Unavailable("Conflicting safety screen")
    elif known is not None:
        dialogue_state.step(purpose, "memory")
        decided.set("memory")
        return known
    elif fetched is None:
        answer = model()
    elif closed.get() or deferral_unsafe():
        raise model_gate.Busy("Not asked while the call is locked")
    else:
        # Stricter than the persistent key: even punctuation differences must not
        # join. Only the stateless intent label can be shared, never a passage,
        # hospital result, tool call, or reply. Each caller still runs its own rules.
        flight_key = None
        if purpose == "intent" and not conflict and not fresh:
            flight_key = (digest, hashlib.sha256(text.encode()).digest())
        raise NeedModel(purpose, digest, model, flight_key)
    dialogue_state.step(purpose, "model")
    decided.set("model")
    if isinstance(answer, SharedIntent):
        return answer.label
    seen = counted.get()
    if not fresh and (seen is None or (purpose, digest) not in seen):
        with db.transaction():
            learn(db, purpose, digest, answer)
        if seen is not None:
            seen.add((purpose, digest))
    return answer


def deferral_unsafe():
    """A turn that already asked the hospital to change something must not be rolled back and run again."""
    import hospital_link
    return hospital_link.wrote.get()


def summary(db):
    row = db.execute("""SELECT count(*) FILTER (WHERE NOT blocked AND agreed >= %s),
            coalesce(sum(hits), 0), count(*) FILTER (WHERE blocked)
            FROM (SELECT hits, agreed, conflicted OR (purpose='intent' AND answer IN ('"staff"','"clinical"')) AS blocked
                  FROM model_memory) decisions""", (AGREE,)).fetchone()
    return {"ready": row[0], "used": int(row[1]), "unsure": row[2]}


def warm(lines):
    """Ask the model about each common question twice (screening, then the passage that answers it), so the next
    caller who says it gets an instant answer. Nothing is recorded as a call."""
    from types import SimpleNamespace

    import psycopg

    import knowledge
    import main
    with psycopg.connect(autocommit=True) as db:
        for line in lines:
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            screened = main.screening_text(main.normalize_turn(text))
            for _ in range(AGREE):
                intent = ask(db, "intent", screened, lambda: main.booking_intent(screened))
            answer = ""
            if intent == "other":
                lang = "hi" if re.search(r"[\u0900-\u097f]", text) else "en"
                for _ in range(AGREE):
                    answer, _, _ = knowledge._answer(db, SimpleNamespace(text=text, call_id=None, turn_id=None), lang)
            print(f"{intent:6} {text}  ->  {answer[:60]}", flush=True)


if __name__ == "__main__" and sys.argv[1:2] == ["warm"]:
    with open(sys.argv[2] if len(sys.argv) > 2 else "common_questions.txt", encoding="utf-8") as source:
        warm(source)
