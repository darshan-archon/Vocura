"""Local adaptive sessions, only inside the disposable 3B fixture. Read {alias: utterance} batches."""
import json
import re
import sys
import time
from pathlib import Path
import os
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
import main
import contextual
import dialogue_tools
import model_gate
import desk_dialogue

assert __debug__ and os.environ["PGPASSWORD"].startswith("isolated-")
assert os.environ["LIVEKIT_API_KEY"] == "recovery" and os.environ["HOSPITAL_API_URL"]=="http://hospital:8100"
assert os.environ["OLLAMA_URL"] == "http://host.docker.internal:11446"
assert contextual.enabled() and model_gate.model()==dialogue_tools.model()=="qwen2.5:3b"
if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", sys.argv[1]):
    raise SystemExit("Use a short run label without punctuation")
prefix = Path("/tmp") / ("adaptive-" + sys.argv[1])
if len(sys.argv) == 3 and sys.argv[2] in {"suite","replay","followups","phrasing","returning","everyday","holdout","independent","blind"} and prefix.with_suffix(".jsonl").exists():
    raise SystemExit("Choose a fresh label to avoid mixing two runs")
sessions = prefix.with_suffix(".sessions")
calls = json.loads(sessions.read_text()) if sessions.exists() else {}
draft, plan = dialogue_tools.draft, desk_dialogue.plan
attempts = []
raw = []
chat = model_gate.chat

def capture(*args, **kw):
    started = time.perf_counter()
    if kw.get("body",{}).get("model") != "qwen2.5:3b":
        return chat(*args, **kw)
    entry = {}
    raw.append(entry)
    try:
        result = chat(*args, **kw)
        entry["draft"] = result.json().get("message",{}).get("content","")
        return result
    except Exception as e:
        entry["error"] = type(e).__name__
        raise
    finally:
        entry["ms"] = round((time.perf_counter()-started)*1000)

model_gate.chat = capture
details = {}

def trace(schema, prompt, text, tokens):
    started = time.perf_counter()
    item = {}
    attempts.append(item)
    try:
        item["value"] = draft(schema, prompt, text, tokens)
        return item["value"]
    except Exception as exc:
        item["error"] = type(exc).__name__
        raise
    finally:
        item["ms"] = round((time.perf_counter()-started)*1000)

def inspect(text, evidence):
    details.update(input=text, evidence=evidence)
    try:
        actions = plan(text, evidence)
        details["accepted"] = list(actions)
        return actions
    except Exception as exc:
        details["reject"] = str(exc)[:80] if isinstance(exc, ValueError) else type(exc).__name__
        raise

dialogue_tools.draft = trace
desk_dialogue.plan = inspect

def send(c, db, alias, text):
    attempts.clear()
    raw.clear()
    details.clear()
    if alias not in calls:
        calls[alias] = c.post("/api/calls", json={}).raise_for_status().json()
        sessions.write_text(json.dumps(calls))
    call = calls[alias]
    key = call["call"]
    tid = str(uuid4())
    response = c.post("/internal/turn",headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
        json=dict(call_id=key,turn_id=tid,text=text,bilingual=True,interrupted=alias=="switch" and text.startswith("Wait"))).raise_for_status().json()
    d, ms, stage, staff, booked = db.execute("""SELECT dialogue,ms,s.stage,
        exists(select from handoffs where call_id=t.call_id),
        exists(select from bookings where call_id=t.call_id)
        FROM turns t LEFT JOIN hospital_sessions s USING(call_id)
        WHERE t.call_id=%s and turn_id=%s""",(key,tid)).fetchone()
    row = dict(case=alias,text=text,answer=response["reply"],ms=ms,stage=stage,staff=staff,
               urgent=response["triage"],booked=booked,attempts=attempts,raw=raw,engine=contextual.VERSION,
               **{k:d.get(k) for k in ("author","dispatch","language","repaired","recovery","contract","topics","tool","expects","sources","mode","decisions","goal","rejected","delivery","reuse","repeat","focus")},
               **details)
    with prefix.with_suffix(".jsonl").open("a") as f:
        print(json.dumps(row,ensure_ascii=False),file=f)
    print(alias,ms,stage or "-", "STAFF" if staff else "", row["answer"], attempts or "",details.get("reject",""),flush=True)
    assert not booked
    if staff:
        end(c,alias)

def end(c,alias):
    call = calls.pop(alias)
    c.post("/api/calls/"+call["call"]+"/end",json={"secret":call["close_secret"]}).raise_for_status()
    sessions.write_text(json.dumps(calls))

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[2] == "export":
        for line in prefix.with_suffix(".jsonl").read_text().splitlines():
            row = json.loads(line)
            for key in ("input", "evidence"):
                row.pop(key, None)
            print(json.dumps(row, ensure_ascii=False))
        sys.exit()
    if len(sys.argv) == 3 and sys.argv[2] in ("replay","followups"):
        filename = "adaptive_before" if sys.argv[2]=="replay" else "followups_before"
        rows = [json.loads(line) for line in Path("/bench",filename+".jsonl").read_text().splitlines()]
        batches = [{r["case"]:r["text"]} for r in rows]
        for i in reversed(range(len(rows))):
            if all(r["case"]!=rows[i]["case"] for r in rows[i+1:]):
                batches.insert(i+1, {rows[i]["case"]:None})
    elif len(sys.argv) == 3 and sys.argv[2] == "phrasing":
        batches = []
        for group, prompts in json.loads(Path("/bench/phrasing.json").read_text()).items():
            for i,text in enumerate(prompts):
                alias = group + "-" + str(i)
                batches.extend([{alias:text},{alias:None}])
    elif len(sys.argv) == 3 and sys.argv[2] in ("suite","returning","everyday","holdout","independent","blind"):
        batches = []
        path = "challenges.json" if sys.argv[2] == "suite" else sys.argv[2]+".json"
        for case, turns in json.loads(Path("/bench",path).read_text()).items():
            batches.extend({case:t} for t in turns)
            batches.append({case:None})
    else:
        batches = json.load(sys.stdin)
    with TestClient(main.app) as c, psycopg.connect(autocommit=True) as db:
        for batch in batches if isinstance(batches,list) else [batches]:
            for alias,text in batch.items():
                if text is None:
                    if alias in calls:
                        end(c,alias)
                else:
                    send(c,db,alias,text)
        if not batches:
            for alias in list(calls):
                end(c,alias)
