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

Each turn records how it was decided (rules, memory or model), so the desk can show which answers were instant.
"""
import contextvars
import hashlib
import json
import re
import sys
import unicodedata

from psycopg.types.json import Jsonb

MODEL = "qwen3.5:4b"
VERSIONS = {"intent": "intent-v1", "passage": "passage-v2"}  # bump when a prompt changes, so old answers are worked out again
SAFE_AT_ONCE = {"intent": {"staff"}}
AGREE = 2

decided = contextvars.ContextVar("decided_by", default="rules")


def normalise(text):
    text = unicodedata.normalize("NFC", text or "").lower()
    text = re.sub(r"[^\w\sऀ-ॿ]", " ", text)
    return " ".join(text.split())


def key(purpose, text, evidence=None):
    material = [VERSIONS[purpose], MODEL, normalise(text)]
    if evidence is not None:
        material.append(json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return hashlib.sha256("\x1f".join(material).encode()).hexdigest()


def recall(db, purpose, digest):
    """The remembered answer when it is safe to reuse, else None."""
    row = db.execute("SELECT answer, agreed, conflicted FROM model_memory WHERE purpose=%s AND key=%s",
                     (purpose, digest)).fetchone()
    if not row or row[2]:
        return None
    answer, agreed, _ = row
    if agreed < AGREE and answer not in SAFE_AT_ONCE.get(purpose, ()):
        return None
    db.execute("UPDATE model_memory SET hits=hits+1, used_at=now() WHERE purpose=%s AND key=%s", (purpose, digest))
    return answer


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
    with db.transaction():
        known = recall(db, purpose, digest)
    if known is not None:
        decided.set("memory")
        return known
    answer = model()
    decided.set("model")
    with db.transaction():
        learn(db, purpose, digest, answer)
    return answer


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
