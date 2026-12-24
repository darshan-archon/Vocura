"""How long each step of an answer took, from the moment the caller stopped speaking to the first sound of the reply, and how
long staff took to pick up. Read from turn_traces (tracing.py) and call_events. Numbers only, no words and no patient.

A step that was not measured is left out, never shown as 0, and then that turn has no total."""
from statistics import mean, median
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, HTTPException, Query, Response

STEPS = ("hearing", "pause", "model", "hospital", "backend", "voice")


def turn(api, voice):
    """{step: milliseconds, "total": …}. The steps add up to the total."""
    api, voice, out = api or {}, voice or {}, {}
    ended, answered, first = voice.get("turn_end_ms"), voice.get("api_ms"), voice.get("first_audio_ms")
    if ended is not None and voice.get("stt_ms") is not None:
        out["hearing"] = min(voice["stt_ms"], ended)
        out["pause"] = ended - out["hearing"]
    if api.get("ms") is not None:
        whole = max(api["ms"], answered or 0)  # as the voice service saw it, with the way there and back
        # Requests can overlap, so neither may take more than the time there was.
        out["model"] = min(sum(span["ms"] for span in api.get("model", [])), whole)
        out["hospital"] = min(sum(span["ms"] for span in api.get("hospital", [])), whole - out["model"])
        out["backend"] = whole - out["model"] - out["hospital"]
        if "pause" in out and first is not None and first >= ended + whole:
            out["voice"], out["total"] = first - ended - whole, first
    return out


def staff(events):
    """{"pickup": seconds from asking for a person to the first acceptance, "connect": seconds from there to being on the line}.
    events: [(kind, time)] in order."""
    asked = next((at for kind, at in events if kind == "handoff.requested"), None)
    taken = next((at for kind, at in events if kind == "handoff.accepted" and asked), None)
    if not taken:
        return {}
    out = {"pickup": round((taken - asked).total_seconds(), 1)}
    after = next(((kind, at) for kind, at in events if at >= taken
                  and kind in ("handoff.joined", "handoff.fallback", "handoff.failed")), None)
    if after and after[0] == "handoff.joined":  # not a later attempt, after the first one came to nothing
        out["connect"] = round((after[1] - taken).total_seconds(), 1)
    return out


def spread(rows, names):
    """{name: {average, usual (the middle), slow (nine in ten were no slower), n}}. Averages add up to the average wait."""
    out = {}
    for name in names:
        if values := sorted(row[name] for row in rows if name in row):
            out[name] = {"average": round(mean(values), 1), "usual": round(median(values), 1),
                         "slow": values[-(-9 * len(values) // 10) - 1], "n": len(values)}
    return out


def of_call(db, call):
    turns = [{"n": n, "at": at.isoformat(), **times} for n, (at, api, voice) in enumerate(db.execute("""SELECT t.at, x.api, x.voice
        FROM turns t LEFT JOIN turn_traces x USING (call_id, turn_id) WHERE t.call_id=%s AND t.reply<>'' ORDER BY t.at""", (call,)), 1)
        if (times := turn(api, voice))]
    events = db.execute("SELECT kind, at FROM call_events WHERE call_id=%s AND kind LIKE 'handoff.%%' ORDER BY seq", (call,)).fetchall()
    return {"turns": turns, "steps": spread([t for t in turns if "total" in t], (*STEPS, "total")), "staff": staff(events)}


def recent(db, days):
    rows = [turn(api, voice) for api, voice in db.execute("""SELECT x.api, x.voice FROM turn_traces x JOIN calls c ON c.id=x.call_id
        WHERE x.at>now()-make_interval(days => %s) AND NOT c.seeded ORDER BY x.at DESC LIMIT 5000""", (days,))]
    calls = {}
    for call, kind, at in db.execute("""SELECT e.call_id, e.kind, e.at FROM call_events e JOIN calls c ON c.id=e.call_id
            WHERE e.at>now()-make_interval(days => %s) AND NOT c.seeded AND e.kind LIKE 'handoff.%%' ORDER BY e.seq""", (days,)):
        calls.setdefault(call, []).append((kind, at))
    return {"days": days, "turns": spread([row for row in rows if "total" in row], (*STEPS, "total")),
            "staff": spread([staff(events) for events in calls.values()], ("pickup", "connect"))}


def mount(app, operator):
    @app.get("/api/staff/calls/{call}/times", dependencies=[Depends(operator)])
    def call_times(call: UUID, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with psycopg.connect() as db:
            if not db.execute("SELECT 1 FROM calls WHERE id=%s", (call,)).fetchone():
                raise HTTPException(404)
            return of_call(db, call)

    @app.get("/api/staff/times", dependencies=[Depends(operator)])
    def all_times(response: Response, days: Annotated[int, Query(ge=1, le=30)] = 7):
        response.headers["Cache-Control"] = "no-store"
        with psycopg.connect() as db:
            return recent(db, days)
