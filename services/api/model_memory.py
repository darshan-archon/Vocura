"""Fast answers: the model's past decisions, reused when a caller says exactly the same thing again.

Callers ask the same few things all day ("what are your timings", "is there parking"). Each of those used to wait for
the local model twice: once to screen the words for distress, once to pick the approved passage that answers them.
Here each decision is remembered under a hash of the normalised words (and, for passages, of the evidence shown), so
the next caller who says the same words gets the answer without waiting.

The rules keep the safety screen in charge:
  * nothing a caller said is stored, only a SHA-256 hash of it with the prompt and model version;
  * "staff" (urgent or a clinical concern) is reused at once: sending a person sooner is never the unsafe mistake;
  * any other decision is reused only after the model has given it twice, and never again once the model has
    disagreed with itself on those words;
  * a new prompt or model version starts a fresh memory, because the version is part of every key.

When identical stateless intent prompts arrive during the same inference, they can share that
one evaluation. This is independent of durable memory: a group is never treated as a quorum.
Each turn records how it was decided (rules, memory or model), so the desk can show which answers were instant.
"""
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
import models
import dialogue_state

ROLES = {"intent": "classify", "passage": "select_evidence", "dialogue": "plan", "plan": "plan",
         "interpret": "plan", "answer": "plan"}  # which model each answer came from
VERSIONS = {"dialogue": "dialogue-v3", "plan": "plan-v4", "interpret": "interpret-v1", "answer": "answer-v1", "intent": "intent-v1", "passage": "passage-v2"}  # bump when a prompt changes, so old answers are worked out again
SAFE_AT_ONCE = {"intent": {"staff"}}
AGREE = 2

decided = contextvars.ContextVar("decided_by", default="rules")
# Set by main.run_turn: model answers already fetched for this turn, keyed by (purpose, key). While it is set, a question
# the memory cannot answer raises NeedModel instead of asking the model inside the caller's database transaction.
ready = contextvars.ContextVar("model_ready", default=None)


@dataclass(frozen=True)
class SharedIntent:
    """One concurrent inference only counts as one observation for durable memory."""
    label: str


class _Flight:
    def __init__(self):
        self.done = threading.Event()
        self.label = None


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
            raise model_gate.Unavailable("The concurrent screen failed")
        model_gate.count_shared()
        return SharedIntent(flight.label)
    try:
        label = model()
        if label not in ("staff", "book", "other"):
            raise ValueError("Invalid screening result")
        flight.label = label
        return label
    finally:
        with _flights_lock:
            del _flights[key]
            flight.done.set()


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
    material = [VERSIONS[purpose], models.version(ROLES[purpose]), normalise(text)]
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
    if conflict or (agreed < AGREE and answer not in SAFE_AT_ONCE.get(purpose, ())):
        return None, conflict
    db.execute("UPDATE model_memory SET hits=hits+1, used_at=now() WHERE purpose=%s AND key=%s", (purpose, digest))
    return answer, False


def learn(db, purpose, digest, answer):
    """Count one more model answer for these words; a different answer marks them as never to be reused."""
    db.execute("""INSERT INTO model_memory(purpose, key, answer) VALUES (%s, %s, %s)
        ON CONFLICT (purpose, key) DO UPDATE SET
            agreed = model_memory.agreed + (model_memory.answer = excluded.answer)::int,
            conflicted = model_memory.conflicted OR model_memory.answer <> excluded.answer,
            learned_at = now()""", (purpose, digest, Jsonb(answer)))


def ask(db, purpose, text, model, evidence=None):
    """The answer for `text`: from memory when safe, otherwise from `model()` (and remembered). Sets `decided`."""
    digest = key(purpose, text, evidence)
    if purpose in ("dialogue", "plan", "interpret", "answer"):
        # A conversational answer belongs to this single turn. No retention,
        # replay across calls, or shared inference based on another caller.
        fetched = ready.get()
        if fetched is None or deferral_unsafe():
            return model()
        if (purpose, digest) not in fetched:
            raise NeedModel(purpose, digest, model)
        answer = fetched[purpose, digest]
        dialogue_state.step(purpose, "model")
        decided.set("model")
        if isinstance(answer, Exception):
            raise answer
        return answer
    with db.transaction():
        known, conflict = recall(db, purpose, digest)
    fetched = ready.get()
    if fetched is not None and (purpose, digest) in fetched:
        answer = fetched[(purpose, digest)]
        # A concurrently learned administrative answer must not replace a
        # fresh warning or hide a failed screen. A remembered warning wins too.
        if purpose == "intent" and known == "staff":
            dialogue_state.step(purpose, "memory")
            decided.set("memory")
            return known
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, SharedIntent) and conflict and answer.label != "staff":
            raise model_gate.Unavailable("Conflicting safety screen")
    elif known is not None:
        dialogue_state.step(purpose, "memory")
        decided.set("memory")
        return known
    elif fetched is None or deferral_unsafe():
        answer = model()
    else:
        # Stricter than the persistent key: even punctuation differences must not
        # join. Only the stateless intent label can be shared, never a passage,
        # hospital result, tool call, or reply. Each caller still runs its own rules.
        flight_key = None
        if purpose == "intent" and not conflict:
            flight_key = (digest, hashlib.sha256(text.encode()).digest())
        raise NeedModel(purpose, digest, model, flight_key)
    dialogue_state.step(purpose, "model")
    decided.set("model")
    if isinstance(answer, SharedIntent):
        return answer.label
    with db.transaction():
        learn(db, purpose, digest, answer)
    return answer


def deferral_unsafe():
    """A turn that already asked the hospital to change something must not be rolled back and run again."""
    import hospital_link
    return hospital_link.wrote.get()


def summary(db):
    row = db.execute("""SELECT count(*) FILTER (WHERE NOT conflicted AND (agreed>=%s OR answer='"staff"')),
            coalesce(sum(hits), 0), count(*) FILTER (WHERE conflicted) FROM model_memory""", (AGREE,)).fetchone()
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
