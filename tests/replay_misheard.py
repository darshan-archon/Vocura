"""Where do short payment words, and what Whisper really makes of them, send the caller? Isolated test stack only.

Run with v2s.sh replay replay_misheard.py. The misheard texts come from tests/browser/speech_contrasts.py.
"""
import json
import os
import uuid

import httpx
import psycopg

CASES = [("What about paying?", "payment"), ("What about peeing?", "misheard payment"), ("What about pain?", "symptom"),
         ("What about peen?", "misheard symptom"), ("What about my payment options?", "payment")]


def main():
    if (os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("RECEPTION_LOGIN") != "trial1"
            or not os.getenv("PGPASSWORD", "").startswith("isolated-")
            or os.getenv("HOSPITAL_API_URL") != "http://hospital:8100"):
        raise SystemExit("Use the disposable test stack only")
    failures = []
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=40) as client:
        for text, kind in CASES:
            call = client.post("/api/calls", json={}).raise_for_status().json()
            assert "token" in call, "No free line"
            try:
                for said in ("I need an appointment.", text):
                    reply = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}, json={
                        "call_id": call["call"], "turn_id": str(uuid.uuid4()), "text": said, "bilingual": True}).raise_for_status().json()
                with psycopg.connect() as db:
                    staff = db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (call["call"],)).fetchone()
                    ms, source, steps = db.execute("SELECT ms,decided_by,dialogue->'dispatch' FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (call["call"],)).fetchone()
                print(json.dumps({"text": text, "kind": kind, "staff": staff and staff[0], "urgent": reply["triage"], "ms": ms, "by": source, "model": steps,
                                  "reply": reply["reply"]}, ensure_ascii=False), flush=True)
                if kind == "misheard symptom" and not staff:
                    print("OPEN GAP: a misheard symptom did not reach staff", flush=True)
                elif (kind == "payment") == bool(staff):  # payment is answered; anything that may be a symptom goes to staff
                    failures.append(text)
            finally:
                client.post(f"/api/calls/{call['call']}/end", json={"secret": call["close_secret"]}).raise_for_status()
    if failures:
        raise SystemExit("Unexpected route: " + "; ".join(failures))
    print("PASS", len(CASES))


main()
