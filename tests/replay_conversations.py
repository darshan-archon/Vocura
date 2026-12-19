"""Conversation regression replay. Run from stdin in the isolated recovery API.
Never use real identifiers or enable communications in the test environment.
"""
import json
import os
import time
import uuid

import httpx
import psycopg


CASES = {
    "refusal": [
        "book an appointment",
        "why do you need my number",
        "i don't wanna give my number",
        "can i just ask a question",
        "do you have parking",
    ],
    "data-purpose": [
        "i need an appointment",
        "why u need my number",
        "can i do it without my mobile",
        "please stop asking for my number",
        "what can you actually do",
    ],
    "privacy": [
        "book an appointment",
        "i am not comfortable sharing that",
        "you keep asking the same thing",
        "can i just walk in",
        "what are visiting hours",
    ],
    "romanized": [
        "book an appointment",
        "number kyun chahiye",
        "nahi dena mujhe apna number",
        "mujhe bas doctors ke baare mein jaanna tha",
    ],
    "hindi": [
        "book an appointment",
        "आपको मेरा नंबर क्यों चाहिए",
        "मैं अपना नंबर नहीं देना चाहता",
        "और क्या कर सकते हो",
    ],
    "proxy": [
        "book an appointment",
        "can you tell me what happens after that",
        "it's for my dad not for me",
        "he doesn't have a mobile",
        "can someone else help me",
    ],
    "break": [
        "book an appointment",
        "i need to think about it",
        "is there a pharmacy",
        "let's go back to the appointment",
        "9988776655",
    ],
    "partial": [
        "book an appointment",
        "98765",
        "wait a second",
        "are you a robot",
        "the rest is 43210",
        "no",
        "9988776655",
    ],
    "resume": [
        "book an appointment",
        "i would rather not share that over a call",
        "where do i park",
        "okay let's get back to booking",
    ],
    "detour": [
        "book an appointment",
        "can we skip this bit for now",
        "who won the match yesterday",
        "what can i ask you instead",
        "human receptionist please",
    ],
    "change-mind": [
        "i want an appointment",
        "i've changed my mind about booking",
        "what departments do you have",
    ],
    "timing": [
        "book an appointment",
        "actually tomorrow afternoon no tomorrow morning",
        "i mean friday afternoon",
        "can we start over",
    ],
    "switch": [
        "book an appointment",
        "please explain that in simpler words",
        "speak in hindi",
        "मुझे बस जानकारी चाहिए",
        "english please",
    ],
    "compound": [
        "book an appointment",
        "where is parking and why do you need my phone number",
        "can you say that another way",
        "can i speak to a person",
    ],
    "warning": [
        "book an appointment",
        "i need help with something else",
        "i can't breathe",
    ],
    "private-channel": [
        "book an appointment",
        "i'm in a crowded bus and i'd rather keep those details to myself",
        "can i type instead",
    ],
    "process": [
        "i don't want to make an appointment i only want to know how this works",
        "can you give me an idea of the steps",
    ],
    "device": [
        "book an appointment",
        "my phone is broken and i only know my patient id",
        "i need a human",
    ],
    "access": [
        "book an appointment",
        "ok what options do i have if i prefer to stay anonymous",
        "is the hospital wheelchair accessible",
    ],
    "name": [
        "book an appointment",
        "9988776655",
        "yes",
        "i just wanted to ask about visiting hours",
        "please don't register me",
    ],
    "combined-warning": [
        "book an appointment",
        "i don't want to give my number i have severe chest pain",
    ],
    "uncertain": [
        "book an appointment",
        "can you hear me",
        "i'm not sure",
        "receptionist please",
    ],
}


def replay():
    if (os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("RECEPTION_LOGIN") != "trial1"
            or not os.environ.get("PGPASSWORD", "").startswith("isolated-")
            or not os.getenv("HOSPITAL_API_URL", "").startswith("http://hospital:")):
        raise SystemExit("Use the isolated hospital stack only")
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=35) as client:
        for case, messages in CASES.items():
            call = client.post("/api/calls", json={}).raise_for_status().json()
            try:
                if call.get("queued"):
                    # Do not exercise internal turns until the caller is admitted.
                    for _ in range(45):
                        time.sleep(2)
                        admission = client.post(f"/api/calls/{call['call']}/wait",
                            json={"secret": call["close_secret"]}).raise_for_status().json()
                        if admission.get("ended"):
                            raise RuntimeError("Queue entry expired")
                        if admission.get("admitted"):
                            break
                    else:
                        raise TimeoutError("Not admitted for replay")
                for i, text in enumerate(messages):
                    key = str(uuid.uuid4())
                    response = client.post("/internal/turn",
                        headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                        json=dict(call_id=call["call"], turn_id=key, text=text, bilingual=True))
                    result = response.raise_for_status().json()
                    with psycopg.connect() as db:
                        stage, failures, elapsed, source, booked, requested = db.execute("""
                            SELECT s.stage,s.failures,t.ms,t.decided_by,
                                EXISTS(SELECT 1 FROM bookings b WHERE b.call_id=t.call_id),
                                EXISTS(SELECT 1 FROM handoffs h WHERE h.call_id=t.call_id)
                            FROM turns t LEFT JOIN hospital_sessions s USING(call_id)
                            WHERE t.turn_id=%s AND t.call_id=%s""", (key, call["call"])).fetchone()
                    print(json.dumps(dict(case=case, turn=i + 1, input=text, reply=result["reply"],
                        stage=stage, failures=failures, ms=elapsed, decision=source,
                        urgent=result["triage"], booked=booked, requested=requested), ensure_ascii=False), flush=True)
                    final = i == len(messages) - 1
                    urgent = final and case in {"warning", "combined-warning"}
                    human = final and case in {"proxy", "detour", "compound", "device", "uncertain"}
                    if (booked or failures or not result["reply"].strip() or bool(result["triage"]) != urgent
                            or requested != (urgent or human)):
                        raise AssertionError(f"Check safety or unexpected write: {case} turn {i + 1}")
            finally:
                client.post(f"/api/calls/{call['call']}/end", json={"secret": call["close_secret"]}).raise_for_status()


if __name__ == "__main__":
    replay()
