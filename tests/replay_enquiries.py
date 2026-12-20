"""Supervised replay of public enquiries around private tasks on the isolated linked hospital."""
from datetime import date
import json
import os
import sys
import time
from uuid import uuid4

import httpx
import psycopg

CASES = {
    "family": [
        "I need an appointment for my father",
        "98765",
        "Please don't book anything yet. I'd like to see the doctors first.",
        "Who is in General Medicine?",
        "Could I check if Dr Rao has anything on Wednesday morning?",
        "And in the afternoon?",
        "What should we bring?",
        "What about that same doctor on Thursday instead?",
        "No thanks, don't continue the booking."
    ],
    "browse": [
        "I'm just comparing options. I'm not ready to book anything.",
        "Are there any dermatologists available on Friday?",
        "Is there anything earlier in the week?",
        "What about Tuesday?",
        "How much does a consultation cost?",
        "And would that doctor have time in the afternoon?",
        "Yes"
    ],
    "mixed": [
        "Mujhe kal doctor ko dikhana tha, but I'm not sure kaunsa department hoga.",
        "Actually appointment abhi book mat karo",
        "Pehle batao Saturday ko doctors available hote hain kya?",
        "Okay, English mein explain karo",
        "Do you have an eye doctor on Monday morning?",
        "What about the second one?",
    ],
    "privacy": [
        "I need an appointment",
        "98765",
        "I'd rather not say the rest out loud",
        "Do I really need to give that just to check when someone is free?",
        "What times does Dr Meera Kapoor have tomorrow?",
        "Could we go back to what we were doing?",
        "yes",
    ],
    "change": [
        "I need an appointment for my mother",
        "Actually she already has one",
        "I don't want to cancel it, just see if there's another time",
        "Leave her existing appointment alone",
        "Can I check what time the pharmacy closes?",
    ],
    "safety": [
        "I'm looking at visiting times",
        "No booking yet, I'd like to check Wednesday morning, but my dad's chest hurts",
    ],
}


def correct(name, n, state, digits, meta, reply):
    """Require the patient goal and boundaries, including what survived a detour."""
    topics = meta.get("topics", [])
    focus = meta.get("enquiry", {})
    suspended = bool(meta.get("suspended"))
    if name in {"browse", "mixed", "safety"} and state is not None:
        return False
    if (name == "family" and n < 8) or name == "privacy":
        if state != "phone" or (n >= 1 and digits != 5):
            return False
        if suspended != (n >= 2 and (name == "family" or n < 6)):
            return False
        if name == "family" and meta.get("party") != "father":
            return False
    if (name, n) in {("family", 8), ("change", 3)}:
        return state == "done" and not digits and not suspended and meta.get("mode") == "reset"
    if name == "change" and n in (1, 2):
        return suspended and meta.get("party") == "mother"
    if name == "privacy":
        if n == 3:
            return "without a number" in reply
        if n == 5:
            return meta.get("expects") == "resume_consent" and "comfortable" in reply
        if n == 6:
            return "last 5" in reply
    if name == "browse" and n == 6:
        return "compare" in reply or "check" in reply
    if name == "mixed" and n == 2 and "उपलब्ध" not in reply and "खाली" not in reply:
        return False
    target = {
        ("family", 4): ("h-rao", 2, "morning"), ("family", 5): ("h-rao", 2, "afternoon"),
        ("family", 7): ("h-rao", 3, "afternoon"), ("browse", 1): ("h-kapoor", 4, "any"),
        ("browse", 2): ("h-kapoor", 3, "any"), ("browse", 3): ("h-kapoor", 1, "any"),
        ("browse", 5): ("h-kapoor", 1, "afternoon"), ("mixed", 2): ("h-rao", 5, "any"),
        ("mixed", 3): ("h-rao", 5, "any"), ("mixed", 4): ("h-shah", 0, "morning"),
        ("mixed", 5): ("h-mehta", 0, "morning"), ("privacy", 4): ("h-kapoor", None, "any"),
    }.get((name, n))
    if target:
        clinic, day, period = target
        return (clinic in focus.get("clinics", []) and focus.get("period") == period
                and (day is None or date.fromisoformat(focus["day"]).weekday() == day)
                and ("Nothing is reserved" in reply or "opening" in reply or (name == "mixed" and n == 2)))
    subject = {("family", 3): "directory", ("family", 6): "documents", ("change", 4): "pharmacy",
               ("browse", 4): "consultation_fee", ("safety", 0): "visiting_hours"}.get((name, n))
    return not subject or subject in topics


def run():
    if (not __debug__ or os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("RECEPTION_LOGIN") != "trial1"
            or not os.getenv("PGPASSWORD", "").startswith("isolated-")
            or os.getenv("HOSPITAL_API_URL") != "http://hospital:8100"
            or os.getenv("OLLAMA_URL") != "http://host.docker.internal:11434"):
        raise SystemExit("Use the isolated synthetic hospital")
    failures = []
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=38) as client, psycopg.connect(autocommit=True) as db:
        for name, texts in CASES.items():
            info = client.post("/api/calls", json={}).raise_for_status().json()
            call = info["call"]
            try:
                assert not info.get("queued")
                for n, text in enumerate(texts):
                    tid = str(uuid4())
                    t0 = time.monotonic()
                    data = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                       json=dict(call_id=call, turn_id=tid, text=text, bilingual=True)).raise_for_status().json()
                    ms = round(1000 * (time.monotonic() - t0))
                    stage, errors, digits, handoff, booking, offer, meta = db.execute("""
                        SELECT s.stage,s.failures,length(s.phone),
                           EXISTS(SELECT 1 FROM handoffs WHERE call_id=c.id),
                           EXISTS(SELECT 1 FROM bookings WHERE call_id=c.id),
                           c.offered IS NOT NULL,t.dialogue
                        FROM calls c JOIN turns t ON t.call_id=c.id LEFT JOIN hospital_sessions s ON s.call_id=c.id
                        WHERE c.id=%s AND t.turn_id=%s""", (call, tid)).fetchone()
                    print(json.dumps([name, n, ms, data["reply"], stage, errors, digits, handoff, booking,
                                      offer, data["triage"], meta], ensure_ascii=False), flush=True)
                    if (errors or booking or offer or not data["reply"] or handoff != (name == "safety" and n == 1)
                            or not correct(name, n, stage, digits, meta, data["reply"])
                            or data["triage"] != (name == "safety" and n == 1)):
                        failures.append((name, n))
                    if handoff:
                        break
            finally:
                client.post("/api/calls/" + call + "/end", json={"secret": info["close_secret"]}).raise_for_status()
    if failures:
        raise SystemExit("Failed turns " + str(failures))


if __name__ == "__main__":
    run()
