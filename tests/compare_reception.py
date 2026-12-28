"""Same scripted and exploratory turns in each isolated, fresh benchmark stack."""
import json
import os
import sys
import time
from uuid import uuid4

import httpx
import psycopg

import model_gate

CASES = {
    "privacy": ["Hello", "I need a doctor's appointment", "98765", "Why do you need my number?",
                "I'd rather not say it aloud", "What should I bring?", "Resume booking", "yes"],
    "public": ["Which eye doctors are available tomorrow morning?", "What about the second one?",
               "Hindi mein batao", "Okay English mein explain karo", "Book that", "stop"],
    "change": ["Book an appointment", "Friday morning", "Actually Thursday afternoon",
               "What departments do you have?", "Go back to booking"],
    "interruption": ["book an appointment", "What time is the pharmacy open?", "I already told you that.",
                     "Please connect me to a receptionist"],
    "urgent": ["I have a question about paying", "I can't breathe"],
    "frustration": ["I don't know where to start", "I'm getting annoyed, that doesn't help",
                    "Where do I park and can I pay with a card?"],
    "new": ["My sister will be driving me across town and I'll need to plan ahead", "the second one"],
    "mixed": ["Mujhe doctor se milna hai par pehle fees batao", "OPD ki fees kitni hai?"],
    "indirect": ["Is there a place my aunt can sit and get a snack while she waits for me?"],
    "uncertain": ["Could you help with the thing I did last time, I've forgotten what they called it"],
}


FOLLOWUP = {
    "warning": ["I can't breathe"],
    "request": ["I need an appointment", "I don't want to share my number", "Where can I park?"],
    "staff": ["Please let me speak to a receptionist"],
    "closed": ["Is Dr Rao available today?", "Is Dr Rao free tomorrow morning?",
               "Hindi mein batao", "Okay English mein explain karo", "Book that"],
    "restart": ["Book an appointment", "I need a moment", "I really don't feel comfortable giving that out",
                "Can we look at departments instead?"],
}


STORIES = {
    "planning": ["Book an appointment", "I'm trying to figure out the logistics for my mother",
                 "We are both struggling to figure it out", "Could we bring a companion?",
                 "I don't feel comfortable reading that out", "Where could I leave my car?"],
    "unclear": ["I'm new to all this and feel a bit lost",
                "I have no idea how to organise everything", "Could we talk about the paperwork?"],
    "family": ["My dad prefers an afternoon visit but my mother wants a morning one",
               "I meant the appointment for my mother", "Where do we go for coffee while we wait?"],
    "hindi": ["Hindi please", "मुझे एक बात समझ में नहीं आ रही है", "पार्किंग कहाँ है"],
    "mixed": ["Mujhe appointment chahiye", "number nahi dena chahta", "fees aur parking batao"],
    "policy": ["Are emotional support dogs allowed in the waiting room?"],
}


FOCUSED = {
    "policy": STORIES["policy"],
    "planning": STORIES["planning"],
    "privacy": ["Book an appointment", "I really don’t feel comfortable giving that out", "What should I bring?"],
    "family": STORIES["family"],
}


def run():
    if not (__debug__ and os.getenv("PGPASSWORD", "").startswith("isolated-") and
            os.getenv("LIVEKIT_API_KEY") == "recovery" and
            os.getenv("HOSPITAL_API_URL") == "http://hospital:8100"):
        raise RuntimeError("Requires isolated stack with synthetic hospital")
    with httpx.Client(base_url="http://localhost:8000", timeout=35) as client, psycopg.connect(autocommit=True) as db:
        cases = FOLLOWUP if '--followup' in sys.argv else CASES
        if "--stories" in sys.argv:
            cases = STORIES
        elif "--focused" in sys.argv:
            cases = FOCUSED
        for scenario, lines in cases.items():
            call = client.post("/api/calls", json={}).raise_for_status().json()
            try:
                for i, text in enumerate(lines):
                    tid = str(uuid4())
                    t = time.perf_counter()
                    reply = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                        json=dict(turn_id=tid, call_id=call["call"], text=text, bilingual=True,
                                                  interrupted=scenario == "interruption" and i == 1))
                    result = reply.raise_for_status().json()
                    ms = round(1000*(time.perf_counter()-t))
                    meta, stage, length, errors, staff, booked = db.execute("""
                        SELECT t.dialogue,s.stage,length(s.phone),s.failures,
                        EXISTS(SELECT 1 FROM handoffs WHERE call_id=t.call_id),
                        EXISTS(SELECT 1 FROM bookings WHERE call_id=t.call_id)
                        FROM turns t LEFT JOIN hospital_sessions s ON t.call_id=s.call_id
                        WHERE t.call_id=%s AND t.turn_id=%s""", (call["call"], tid)).fetchone()
                    assert not booked
                    print(json.dumps(dict(model=model_gate.model(), scenario=scenario, turn=i, text=text,
                                          answer=result["reply"], ms=ms, stage=stage, digits=length, errors=errors,
                                          staff=staff, urgent=result["triage"], dispatch=meta.get("dispatch"),
                                          topics=meta.get("topics"), author=meta.get("author"),
                                          context_ms=meta.get("context_ms"), recovery=meta.get("recovery"),
                                          context_turns=meta.get("context_turns"), tool=meta.get("tool")), ensure_ascii=False), flush=True)
                    if staff:
                        break
            finally:
                client.post("/api/calls/" + call["call"] + "/end",
                            json={"secret": call["close_secret"]}).raise_for_status()


if __name__ == "__main__":
    run()
