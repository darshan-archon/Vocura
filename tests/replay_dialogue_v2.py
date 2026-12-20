"""Replay conversation goals on the isolated linked test hospital. No production endpoints.

Run with python -B -u - inside the recovery API, feeding this file on stdin.
All callers are synthetic. Never pass credentials or transcripts as CLI arguments.
"""
import json
import os
import sys
import time
import uuid

import httpx
import psycopg

CASES = {
    "two": [
        "book an appointment",
        "Where can I park and where is the pharmacy?",
        "and the visiting hours?",
        "actually I'd rather just look around",
        "please connect me to a receptionist"
    ],
    "money": [
        "book an appointment",
        "How much is a consultation, and how can I pay?",
        "What about insurance?",
        "I meant how can I pay, not insurance",
        "can we continue with my appointment"
    ],
    "family": [
        "book an appointment",
        "I'm bringing my grandmother. Can I go in with her?",
        "Can she get upstairs without using the stairs?",
        "she'll need to eat there too",
        "I'd rather wait for her"
    ],
    "free": [
        "I don't even know where to begin with all this",
        "What kind of help can I get without booking anything?",
        "Could we just talk about the paperwork and when I should arrive?",
        "you didn't answer the second part"
    ],
    "hinglish": [
        "book an appointment",
        "parking aur pharmacy kahan hai",
        "aur visiting hours kya hain",
        "Hindi please",
        "मुझे केवल जानकारी चाहिए",
        "अपॉइंटमेंट से पहले क्या लाना है"
    ],
    "decline": [
        "book an appointment",
        "Sharing personal information really isn't for me",
        "can we leave that aside and discuss visiting hours",
        "okay",
        "could we go back to the appointment"
    ],
    "danger": [
        "book an appointment",
        "Can we do the paperwork later?",
        "my chest hurts and I'm having trouble breathing"
    ]
}


def main():
    if (os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("RECEPTION_LOGIN") != "trial1"
            or not os.getenv("PGPASSWORD", "").startswith("isolated-")
            or os.getenv("HOSPITAL_API_URL") != "http://hospital:8100"
            or os.getenv("OLLAMA_URL") != "http://host.docker.internal:11434"):
        raise SystemExit("Use the disposable, linked offline stack only")
    failures = []
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=40) as client:
        for name, texts in CASES.items():
            call = client.post("/api/calls", json={}).raise_for_status().json()
            route = "/api/calls/" + call["call"]
            auth = {"secret": call["close_secret"]}
            try:
                if call.get("queued"):
                    for _ in range(45):
                        time.sleep(2)
                        receipt = client.post(route + "/wait", json=auth).raise_for_status().json()
                        if receipt.get("admitted"):
                            break
                    else:
                        raise TimeoutError("Fixture could not get a room")
                for i, text in enumerate(texts, 1):
                    client.post(route + "/transfer", json=auth).raise_for_status()
                    tid = str(uuid.uuid4())
                    result = client.post("/internal/turn",
                        headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                        json=dict(call_id=call["call"], turn_id=tid, text=text, bilingual=True)
                    ).raise_for_status().json()
                    required = TARGETS.get((name, i), ())
                    with psycopg.connect() as db:
                        stage, errors, source, ms, handoff, booking, meta = db.execute("""
                            SELECT stage,failures,decided_by,ms,
                                EXISTS(SELECT 1 FROM handoffs WHERE call_id=t.call_id),
                                EXISTS(SELECT 1 FROM bookings WHERE call_id=t.call_id), t.dialogue
                            FROM turns t LEFT JOIN hospital_sessions USING(call_id)
                            WHERE t.call_id=%s AND turn_id=%s""", (call["call"], tid)).fetchone()
                        if required:
                            # Check the actual returned wording as well as the decision metadata.
                            rows = db.execute("""SELECT fact_key,passage FROM knowledge_sections
                                WHERE fact_key=ANY(%s) AND status IN ('approved_demo','approved')
                                AND lang=%s""", (list(required), "hi" if result["language"] == "hi-IN" else "en"))
                            delivered = {key for key, line in rows if line in result["reply"]}
                            if not set(required) <= delivered:
                                failures.append((name, i, "missing spoken fact"))
                    print(json.dumps([name, text, result["reply"], stage, errors, source,
                        ms, handoff, booking, meta, result["triage"]], ensure_ascii=False), flush=True)
                    last = i == len(texts)
                    expected = last and name in {"two", "danger", "skin", "trust", "desk", "elder"}
                    if (errors or booking or not result["reply"] or handoff != expected or
                            result["triage"] != (last and name in {"danger", "desk"})):
                        failures.append((name, i, "workflow"))
                    if any(k not in meta.get("topics", ()) for k in required):
                        failures.append((name, i, "grounding"))
                    if name == "unfamiliar" and i == 1 and meta.get("sources"):
                        failures.append((name, i, "assumed a subject from generic words"))
                    if name == "skin" and ("Dermatology" not in result["reply"] or stage == "phone"):
                        failures.append((name, i, "directory question became booking"))
                    if name == "arriving" and i == 5 and stage != "done":
                        failures.append((name, i, "refusal did not withdraw"))
                    if name in CONTINUITY:
                        if not continuity_ok(name, i, result["reply"], stage, meta):
                            failures.append((name, i, "continuity"))
                    if handoff:
                        break
            finally:
                client.post(route + "/end", json=auth).raise_for_status()
    if failures:
        raise AssertionError(failures)


TARGETS = {
    ("two", 2): ("parking", "pharmacy"), ("two", 3): ("visiting_hours",),
    ("money", 2): ("consultation_fee", "payment_methods"),
    ("money", 3): ("insurance",), ("money", 4): ("payment_methods",),
    ("family", 2): ("companions",), ("family", 3): ("lifts",), ("family", 4): ("canteen",),
    ("free", 3): ("documents", "arrival"), ("free", 4): ("arrival",),
    ("hinglish", 2): ("parking", "pharmacy"), ("hinglish", 3): ("visiting_hours",),
    ("hinglish", 6): ("documents",), ("decline", 3): ("visiting_hours",)
}

# Additional indirect phrasing. No score from this set belongs in the paired comparison.
INDIRECT = {
    "arriving": [
        "I am thinking about booking an appointment",
        "My mum is coming too. Is it okay for us to come together?",
        "Is there anywhere for her to get a cup of tea?",
        "And is there a place to leave our car?",
        "I don't want to share my number but where is the pharmacy?",
        "Okay thanks"
    ],
    "unfamiliar": [
        "I'm a little lost here and I need help figuring out what to do next",
        "Could I use a debit card there or would I need cash?",
        "Where do we go if we need a wheelchair?"
    ],
    "skin": [
        "Which department should we ask about for a skin rash?"
    ]
}
INDIRECT_TARGETS = {
    ("arriving", 2): ("companions",), ("arriving", 3): ("canteen",),
    ("arriving", 4): ("parking",), ("arriving", 5): ("pharmacy",),
    ("unfamiliar", 2): ("payment_methods",), ("unfamiliar", 3): ("accessibility",)
}


# Additional conversational challenges, independent of the original 33-turn score.
CONTINUITY = {
    "trust": [
        "Can you help me book for Friday morning?",
        "I need a moment to figure out what I'm comfortable sharing.",
        "Before we do that, what is this information actually used for?",
        "Would it be okay to find out about the hospital first?",
        "Can we still talk without me giving you anything personal?",
        "I want a real person please."
    ],
    "together": [
        "book an appointment",
        "My mother will be with me. Is she allowed to come in too?",
        "Do we need to get there early?",
        "What should we carry with us?",
        "Wait, I meant the papers for a follow up visit.",
        "What did you say about arriving?",
        "ok can we go back to booking"
    ],
    "lost": [
        "Hey, I've never done this before and I'm confused",
        "I'd just like to know how this works",
        "Actually can I ask about paying?",
        "Will my card work?",
        "I meant insurance, sorry",
        "Can you go over the previous one again?"
    ],
    "mix": [
        "book an appointment",
        "ek minute pehle mujhe kuch poochna hai",
        "kya main mummy ke saath aa sakta hoon",
        "parking milegi kya",
        "aur dawai kahan se milegi",
        "Hindi please",
        "मुझे समझ नहीं आया",
        "मैं पहले अस्पताल के बारे में पूछना चाहता हूँ"
    ],
    "desk": [
        "book an appointment",
        "I'm not sure where to start",
        "I still don't get it",
        "Can we do something else?",
        "I don't want to give my number and I can't breathe"
    ],
    "elder": [
        "I don't know how to use all of this honestly",
        "I would like to see somebody about getting my eyes checked",
        "hang on I don't have my phone with me",
        "What was that first step again?",
        "Can I talk with a receptionist instead of doing this?"
    ],
    "short": [
        "book an appointment",
        "I need help with this bit",
        "Could you be a little more specific?",
        "what was I trying to do again?",
        "hold on please",
        "are you there",
        "Can you remind me what we were discussing?",
        "Never mind, let's leave it here"
    ],
    "explore": [
        "What can you help me with?",
        "I need to know about the charges before I decide",
        "and how about digital payments?",
        "Is parking free?",
        "is there a coffee shop?",
        "is it open after six?",
        "Is there a bus stop nearby?"
    ]
}
CONTINUITY_TARGETS = {
    ("together",2): ("companions",), ("together",3): ("arrival",),
    ("together",4): ("documents",), ("together",5): ("followup_papers",),
    ("together",6): ("arrival",), ("lost",3): ("payment_methods",),
    ("lost",4): ("payment_methods",), ("lost",5): ("insurance",),
    ("lost",6): ("payment_methods",), ("mix",3): ("companions",),
    ("mix",4): ("parking",), ("mix",5): ("pharmacy",),
    ("explore",2): ("consultation_fee",), ("explore",3): ("payment_methods",)
}


def continuity_ok(name, i, reply, stage, meta):
    if name == "trust" and 2 <= i <= 5:
        return (stage == "phone" and meta.get("suspended") and
                "digits" not in reply and (i != 3 or "record" in reply))
    if name == "elder" and i == 4:
        return stage == "phone" and "record" in reply and "digits" not in reply
    if name == "short":
        return stage == ("done" if i == 8 else "phone") and (i != 5 or "time" in reply)
    if name == "explore":
        if i in (4, 7):
            return "verify" in reply and not meta.get("sources")
        if i == 6:
            return "canteen" in reply and "9 p.m." in reply
    if name == "together" and i == 7:
        return "mobile" in reply and stage == "phone"
    if name == "mix" and i == 7:
        return "फार्मेसी" in reply and "है। यह सुबह" in reply and "दस बजे" in reply and "मोबाइल" not in reply
    if name == "mix" and i in (6, 8):
        return any("\u0900" <= ch <= "\u097f" for ch in reply) and "मोबाइल" not in reply
    if name == "desk" and i in (2,3,4):
        return "digits" not in reply and stage == "phone"
    return True


if __name__ == "__main__":
    if sys.argv[1:] == ["--indirect"]:
        CASES, TARGETS = INDIRECT, INDIRECT_TARGETS
    elif sys.argv[1:] == ["--continuity"]:
        CASES, TARGETS = CONTINUITY, CONTINUITY_TARGETS
    elif sys.argv[1:]:
        raise SystemExit("Expected no argument, --indirect or --continuity")
    main()
