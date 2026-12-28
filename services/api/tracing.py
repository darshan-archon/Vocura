"""Where the time of each caller turn went, across the voice worker, this API, the hospital system and playback.

A trace id is derived from the turn id with a one-way hash. The worker, a retried delivery and the hospital's own log
therefore all agree on it without another field in the turn contract, and the id cannot be turned back into a call.
Only stage names, durations and outcomes are kept: never words, names, numbers, or the error text of another system.
Nothing here may fail or slow a caller's turn, so every write is optional.
"""
import contextvars
import hashlib
import logging
import os
import re
import time
from hmac import compare_digest
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, Header, HTTPException, Query, Response
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

import model_gate
from reception import control_stream, orchestrator

MAX_SPANS = 40
_active = contextvars.ContextVar("turn_trace", default=None)


def trace_id(turn_id):
    return hashlib.sha256(f"vocura-turn:{turn_id}".encode()).hexdigest()[:16]


def start(turn_id, queued=0.0):
    return _active.set({"id": trace_id(turn_id), "queue_ms": round(queued * 1000), "hospital": []})


def finish(token):
    _active.reset(token)


def current():
    """The active trace id, or None outside a caller turn (staff screens, background sync)."""
    trace = _active.get()
    return trace and trace["id"]


def operation(method, path):
    """GET /patients/42/appointments -> GET /patients/{id}/appointments. Any segment with a digit is hidden."""
    parts = path.split("?")[0].split("/")
    return method + " " + "/".join("{id}" if re.search(r"\d", part) else part for part in parts)


def hospital(method, path, began, outcome):
    trace = _active.get()
    if trace is not None and len(trace["hospital"]) < MAX_SPANS:
        trace["hospital"].append({"op": operation(method, path), "outcome": str(outcome),
                                  "ms": round((time.monotonic() - began) * 1000)})


def save(db, call, turn_id, *, ms, decided_by, model, outcome="committed"):
    """Store the API's part. Runs in a savepoint: a tracing problem must not undo the turn around it."""
    trace = _active.get()
    if trace is None:
        return
    api = {"outcome": outcome, "ms": ms, "queue_ms": trace["queue_ms"], "decided_by": decided_by,
           "model": list(model), "hospital": list(trace["hospital"])}
    try:
        with db.transaction():
            # A later delivery that commits replaces an unknown outcome. Otherwise the first record stands.
            db.execute("""INSERT INTO turn_traces AS t (call_id,turn_id,trace,api) VALUES (%s,%s,%s,%s)
                ON CONFLICT (call_id,turn_id) DO UPDATE SET api=EXCLUDED.api
                WHERE t.api IS NULL OR t.api->>'outcome'='unknown'""", (call, turn_id, trace["id"], Jsonb(api)))
    except psycopg.Error as exc:
        logging.warning("Turn timing not stored (%s)", type(exc).__name__)


# ------------------------------------------------------------------ the worker's part

def heard(db, call, turn_id, phase, media):
    """The worker's times for one answer, as it reports them with the playback (runtime_trace.Media)."""
    ended, sent, sound = (media.get(name) for name in ("turn_ms", "send_ms", "playout_ms"))
    voice = {"stt_ms": media.get("heard_ms"), "turn_end_ms": ended, "api_ms": sent,
             "tts_ms": None if None in (sent, sound) else max(0, sound - sent),
             "first_audio_ms": None if None in (ended, sound) else ended + sound,
             "spoken": phase == "completed", "interrupted": phase == "interrupted"}
    voice = {name: value for name, value in voice.items() if value is not None}
    try:
        with db.transaction():
            db.execute("""INSERT INTO turn_traces AS t (call_id,turn_id,trace,voice) VALUES (%s,%s,%s,%s)
                ON CONFLICT (call_id,turn_id) DO UPDATE SET voice=coalesce(t.voice,'{}') || EXCLUDED.voice""",
                       (call, turn_id, trace_id(turn_id), Jsonb(voice)))
    except psycopg.Error as exc:
        logging.warning("Voice timing not stored (%s)", type(exc).__name__)


Ms = Annotated[int, Field(ge=0, le=900_000)]


class VoiceTiming(BaseModel):
    """What only the worker can measure. Absent means not measured, never zero."""
    model_config = {"extra": "forbid"}
    turn_id: UUID
    stt_ms: Ms | None = None  # end of speech to final transcript
    turn_end_ms: Ms | None = None  # end of speech to the decision that the caller finished
    api_ms: Ms | None = None  # the turn request, with retries and recovery
    tts_ms: Ms | None = None  # speech request to its first audio
    first_audio_ms: Ms | None = None  # end of speech to the first audio of the reply
    played_ms: Ms | None = None
    spoken: bool = False
    interrupted: bool = False
    hold: bool = False


STAGES = (("stt", "voice", "stt_ms"), ("turn_end", "voice", "turn_end_ms"), ("api_round_trip", "voice", "api_ms"),
          ("api_queue", "api", "queue_ms"), ("api_turn", "api", "ms"), ("tts", "voice", "tts_ms"),
          ("first_audio", "voice", "first_audio_ms"), ("played", "voice", "played_ms"))


def summary(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None}
    # Nearest rank, so every number shown is one that really happened.
    rank = lambda share: values[max(0, -(-share * len(values) // 100) - 1)]
    return {"n": len(values), "p50": rank(50), "p95": rank(95), "p99": rank(99), "max": values[-1]}


def tally(values):
    counts = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def report(rows):
    api = [row["api"] or {} for row in rows]
    voice = [row["voice"] or {} for row in rows]
    model = [span for part in api for span in part.get("model", [])]
    hospital_spans = [span for part in api for span in part.get("hospital", [])]
    stages = [{"stage": name, **summary((row[part] or {}).get(field) for row in rows)} for name, part, field in STAGES]
    stages[5:5] = [{"stage": "model", **summary(span["ms"] for span in model)},
                   {"stage": "hospital", **summary(span["ms"] for span in hospital_spans)}]
    return {
        "turns": len(rows), "stages": stages,
        "counts": {"voice_turns": sum(bool(v) for v in voice), "spoken": sum(v.get("spoken") is True for v in voice),
                   "interrupted": sum(v.get("interrupted") is True for v in voice),
                   "holds": sum(v.get("hold") is True for v in voice),
                   "unknown": sum(part.get("outcome") == "unknown" for part in api)},
        "decided_by": tally(part["decided_by"] for part in api if part.get("decided_by")),
        "model": tally(f"{span['purpose']}: {span['outcome']}" for span in model),
        "hospital": tally(f"{span['op']}: {span['outcome']}" for span in hospital_spans),
        "recent": [{"trace": row["trace"], "at": row["at"], "api": row["api"], "voice": row["voice"]}
                   for row in rows[:50]]}


def mount(app, operator):
    @app.post("/internal/calls/{call}/timing", status_code=204)
    def voice_timing(call: UUID, body: VoiceTiming, x_service_token: str = Header(),
                     x_worker_lease: UUID | None = Header(None), x_worker_started: int = Header(0)):
        if not compare_digest(x_service_token, os.environ["SERVICE_TOKEN"]):
            raise HTTPException(403)
        if control_stream.retired(call, x_worker_lease, x_worker_started):
            raise HTTPException(409)
        voice = body.model_dump(exclude={"turn_id"}, exclude_none=True)
        with psycopg.connect() as db:
            # The final reply can finish as the caller hangs up, so a recently closed call still counts.
            if not db.execute("""SELECT 1 FROM calls WHERE id=%s
                    AND (opened_at IS NULL OR opened_at>now()-interval '30 minutes')""", (call,)).fetchone():
                raise HTTPException(404)
            db.execute("""INSERT INTO turn_traces AS t (call_id,turn_id,trace,voice) VALUES (%s,%s,%s,%s)
                ON CONFLICT (call_id,turn_id) DO UPDATE SET voice=EXCLUDED.voice WHERE t.voice IS NULL""",
                       (call, body.turn_id, trace_id(body.turn_id), Jsonb(voice)))
        orchestrator.playback(call, body.turn_id, body.spoken and body.played_ms is not None, body.interrupted)
        return Response(status_code=204)

    @app.get("/api/staff/engineering/timing", dependencies=[Depends(operator)])
    def timing(response: Response, hours: Annotated[int, Query(ge=1, le=168)] = 24):
        response.headers["Cache-Control"] = "no-store"
        with psycopg.connect(row_factory=dict_row) as db:
            rows = db.execute("""SELECT trace,at,api,voice FROM turn_traces
                WHERE at>now()-make_interval(hours=>%s) ORDER BY at DESC LIMIT 5000""", (hours,)).fetchall()
        return {"hours": hours, "limited": len(rows) == 5000, **report(rows), "model_now": model_gate.snapshot()}
