"""Bounded diagnostics. Never serialize prompts, model output, credentials or patient values."""
import hashlib
import os
from pathlib import Path
import re
import time
from contextvars import ContextVar
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal


def fingerprint():
    here = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for path in sorted([*here.glob("*.py"), *here.glob("*.sql"), *here.glob("*.txt"),
                        *here.glob("knowledge/*.json")]):
        if not path.name.startswith(("test_", "check_")):
            digest.update(path.relative_to(here).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


SOURCE = fingerprint()
RELEASE = os.getenv("VOCURA_RELEASE_ID", "")
if not re.fullmatch("[a-f0-9]{64}", RELEASE):
    RELEASE = SOURCE
digests = {}
_current = ContextVar("turn_spans", default=None)
_spent = ContextVar("turn_waits", default=None)


class Media(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    origin: Literal["local", "hybrid_cloud", "unknown"] = "unknown"
    language: Literal["en", "hi", "unknown"] = "unknown"
    stt_ms: int | None = Field(default=None, ge=0, le=120000)
    segment_ms: int | None = Field(default=None, ge=0, le=120000)
    vad_ms: int | None = Field(default=None, ge=0, le=120000)
    endpoint_ms: int | None = Field(default=None, ge=0, le=120000)
    send_ms: int | None = Field(default=None, ge=0, le=120000)
    first_pcm_ms: int | None = Field(default=None, ge=0, le=120000)
    playout_ms: int | None = Field(default=None, ge=0, le=120000)
    # From the moment the caller stopped speaking: until their last words were text, and until their turn was over.
    heard_ms: int | None = Field(default=None, ge=0, le=120000)
    turn_ms: int | None = Field(default=None, ge=0, le=120000)
    worker: str | None = Field(default=None, pattern="^[a-f0-9]{16}$")


@contextmanager
def delivery():
    token = _current.set((time.monotonic(), []))
    waits = _spent.set({"model": 0, "hospital": 0})
    try:
        yield
    finally:
        _current.reset(token)
        _spent.reset(waits)


@contextmanager
def waiting(on):
    """Time this turn spent waiting for the model or the hospital, added up over the turn (step_times.py)."""
    start = time.monotonic()
    try:
        yield
    finally:
        totals = _spent.get()
        if totals is not None:
            totals[on] += time.monotonic() - start


def span(name, started, status="ok", **numbers):
    active = _current.get()
    if active is not None and len(active[1]) < 32:
        active[1].append(dict(name=name, offset_ms=round((started-active[0])*1000),
                              ms=round((time.monotonic()-started)*1000), status=status, **numbers))


@contextmanager
def measure(name):
    start = time.monotonic()
    try:
        yield
    except Exception:
        span(name, start, "failed")
        raise
    else:
        span(name, start)


def identity(model):
    return dict(release=RELEASE, api_source=SOURCE, model=model, digest=digests.get(model))


def snapshot(turn, model):
    active, waits = _current.get(), _spent.get()
    return dict(v=1, trace=hashlib.sha256(turn.call_id.bytes+turn.turn_id.bytes).hexdigest()[:24],
                **identity(model), spans=active[1] if active else [],
                spent={on: round(1000*seconds) for on, seconds in waits.items()} if waits is not None else None,
                ready_ms=round(1000*(time.monotonic()-active[0])) if active else None)
