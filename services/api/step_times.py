"""How long each step of a call took, from the moment the caller stopped speaking to the first sound of the answer, and
how long staff took to pick up. Numbers only: nothing anybody said, and no patient.

One turn, in the order it happens. Each step is measured where it happens and the steps add up to the total:

    hearing   the speech service turns the last words into text                        (voice service, LiveKit)
    pause     waiting to be sure they have finished speaking                           (voice service, LiveKit)
    model     waiting for the language model: is it urgent, what do they mean          (main.run_turn)
    hospital  waiting for the hospital's own system                                    (hospital_link.send)
    wording   waiting for the language model to put the answer in a natural sentence   (main.say_it)
    backend   everything else: our rules, our database, the way to the voice service
    voice     the voice service makes the first sound of the answer

A step that was not measured is left out, never shown as 0, and then there is no total for that turn."""
from statistics import mean, median

import psycopg

STEPS = ("hearing", "pause", "model", "hospital", "wording", "backend", "voice")
STAFF = ("pickup", "connect")


def turn(dialogue, ms):
    """{step: milliseconds, "total": ...} for one answered turn, from what is stored with it."""
    detail = dialogue or {}
    media, spent = detail.get("media") or {}, (detail.get("runtime") or {}).get("spent")
    out = {}
    if (whole := media.get("turn_ms")) is not None:
        heard = media.get("heard_ms")
        out["pause"] = whole - min(heard or 0, whole)
        if heard is not None:
            out["hearing"] = min(heard, whole)
    if spent is not None and ms is not None:
        out["model"], out["hospital"] = spent.get("model", 0), spent.get("hospital", 0)
        out["wording"] = detail.get("wording_ms") or 0
        answered = max(ms, media.get("send_ms") or 0)       # as the voice service saw it, with the way there and back
        out["backend"] = max(0, answered - out["model"] - out["hospital"] - out["wording"])
    if media.get("playout_ms") is not None and media.get("send_ms") is not None:
        out["voice"] = max(0, media["playout_ms"] - media["send_ms"])
        if whole is not None:
            out["total"] = whole + media["playout_ms"]
    return {k: out[k] for k in (*STEPS, "total") if k in out}


def staff(events):
    """{"pickup": seconds from asking for a person to somebody accepting, "connect": seconds from there to being on the line}
    for the first time staff were asked on a call. `events` is [(kind, time)] in order."""
    asked = next((at for kind, at in events if kind == "handoff.requested"), None)
    taken = next((at for kind, at in events if kind == "handoff.accepted" and asked and at >= asked), None)
    out = {}
    if taken:
        out["pickup"] = round((taken - asked).total_seconds(), 1)
        after = next(((kind, at) for kind, at in events if at >= taken and kind in ("handoff.joined", "handoff.fallback", "handoff.failed")), None)
        if after and after[0] == "handoff.joined":          # and not a later attempt, after the first one came to nothing
            out["connect"] = round((after[1] - taken).total_seconds(), 1)
    return out


def of_call(db, call):
    """The trace of one call: each answered turn in order, and the staff times."""
    turns = []
    for number, (at, ms, dialogue) in enumerate(db.execute("""SELECT at, ms, dialogue FROM turns WHERE call_id=%s
            AND reply<>'' ORDER BY at""", (call,)), 1):
        if times := turn(dialogue, ms):
            turns.append({"n": number, "at": at.isoformat(), **times})
    events = db.execute("SELECT kind, at FROM call_events WHERE call_id=%s AND kind LIKE 'handoff.%%' ORDER BY seq", (call,)).fetchall()
    return {"turns": turns, "steps": spread([t for t in turns if "total" in t], (*STEPS, "total")), "staff": staff(events)}


def spread(rows, names):
    """{name: {"average", "usual": the middle value, "slow": nine in ten are no slower than this, "n": how many}}. For the
    steps of an answer the average is shown: averages add up to the average wait, middle values do not."""
    out = {}
    for name in names:
        values = sorted(row[name] for row in rows if name in row)
        if values:
            out[name] = {"average": round(mean(values), 1), "usual": round(median(values), 1), "slow": values[max(0, -(-9 * len(values) // 10) - 1)], "n": len(values)}
    return out


def recent(days=7):
    """The same over every call of the last days, for the Settings page."""
    with psycopg.connect() as db:
        rows = [turn(dialogue, ms) for ms, dialogue in db.execute("""SELECT t.ms, t.dialogue FROM turns t JOIN calls c ON c.id=t.call_id
            WHERE t.at>now()-make_interval(days => %s) AND NOT c.seeded AND t.reply<>'' AND t.dialogue->>'channel'='voice'
            ORDER BY t.at DESC LIMIT 5000""", (days,))]
        calls = {}
        for call, kind, at in db.execute("""SELECT e.call_id, e.kind, e.at FROM call_events e JOIN calls c ON c.id=e.call_id
                WHERE e.at>now()-make_interval(days => %s) AND NOT c.seeded AND e.kind LIKE 'handoff.%%' ORDER BY e.seq""", (days,)):
            calls.setdefault(call, []).append((kind, at))
    return {"days": days, "turns": spread([r for r in rows if "total" in r], (*STEPS, "total")),
            "staff": spread([staff(events) for events in calls.values()], STAFF)}
