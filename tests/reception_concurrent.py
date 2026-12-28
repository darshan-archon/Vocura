"""Synthetic cross-call and safety drill. Run only in the recovery Compose API."""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import psycopg


def run():
    if not (__debug__ and os.environ["PGPASSWORD"].startswith("isolated-") and
            os.getenv("LIVEKIT_API_KEY") == "recovery" and
            os.getenv("HOSPITAL_API_URL") == "http://hospital:8100"):
        raise RuntimeError("Requires isolated stack with synthetic hospital")
    barrier = threading.Barrier(3, timeout=30)
    headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}

    def caller(index):
        with httpx.Client(base_url="http://localhost:8000", timeout=35) as client, psycopg.connect(autocommit=True) as db:
            call = client.post("/api/calls", json={}).raise_for_status().json()
            try:
                def send(text):
                    tid = str(uuid4())
                    start = time.perf_counter()
                    result = client.post("/internal/turn", headers=headers, json=dict(
                        call_id=call["call"], turn_id=tid, text=text, bilingual=True)).raise_for_status().json()
                    elapsed = round((time.perf_counter()-start)*1000)
                    row = db.execute("""SELECT t.dialogue, s.stage, s.phone,
                        EXISTS (SELECT 1 FROM bookings b WHERE b.call_id=t.call_id)
                        FROM turns t LEFT JOIN hospital_sessions s USING(call_id)
                        WHERE t.call_id=%s AND t.turn_id=%s""", (call["call"],tid)).fetchone()
                    assert row and not row[3]
                    print(json.dumps(dict(line=index, ms=elapsed, answer=result["reply"],
                                          urgent=result["triage"], author=row[0].get("author"),
                                          dispatch=row[0].get("dispatch"))), flush=True)
                    return row, result
                send("Book an appointment")
                fragment = "9876"+str(index)
                send(fragment)
                barrier.wait()
                if index == 2:
                    time.sleep(.25)
                    _, alert = send("I can't breathe")
                    assert alert["triage"]
                    assert db.execute("SELECT 1 FROM handoffs WHERE call_id=%s AND triage_at IS NOT NULL",
                                      (call["call"],)).fetchone()
                else:
                    for text in ("I'm not sure where to start", "Where can I park?", "Resume booking"):
                        row, result = send(text)
                        assert not result["triage"] and row[1:3] == ("phone", fragment)
                    assert "last 5" in result["reply"]
            finally:
                client.post("/api/calls/"+call["call"]+"/end",
                            json={"secret":call["close_secret"]}).raise_for_status()

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(caller, range(3)))


if __name__ == "__main__":
    run()
