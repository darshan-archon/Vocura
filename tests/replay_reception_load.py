"""Independent reception calls in an offline disposable hospital, sharing one model."""
import concurrent.futures
import json
import os
import statistics
import threading
import sys
import time
import uuid

import httpx
import psycopg


CALLS = [
    ("I haven't done this before and I'm not sure how to start",
     "What do I need to do first to make an appointment?",
     "Do I need to pay anything for a consultation?",
     "What if I want to use my debit card?"),
    ("Can you help me get an appointment for my father?",
     "I'm a little lost about how this works",
     "Would it be okay if I came along with him?",
     "Where can we get a cup of tea while we wait?"),
    ("I need an appointment",
     "I'm finding this a bit confusing",
     "Can we just talk without me sharing anything private?",
     "What if I wanted to ask about the hospital first?"),
]


FOLLOW_UP = [
    ("Hi, is it alright if I ask a couple of things before I decide?",
     "My dad uses a wheelchair, is there a ramp to get inside?",
     "And will there be a lift?",
     "Who could I speak to about insurance paperwork?"),
    ("I wouldn't know which doctor to ask for honestly",
     "Could you tell me which departments you have first?",
     "Alright, if I just want an appointment, how does that work?",
     "I'd prefer to keep my information private for now"),
    ("I have a question about my visit",
     "What if my sister would like to accompany me?",
     "Do both of us need to bring any papers?",
     "One more thing, how early should we arrive?")
]

EXPLORATORY = [
    ("Hi there, is this the right place for a general question?",
     "Could you explain how I can get upstairs without the stairs?",
     "My mum will be with me, can she come inside too?",
     "I also need to know about your visiting hours"),
    ("I'm trying to arrange a visit and I've never been there",
     "I need some time to decide whether to give my personal information",
     "Can you tell me how much an outpatient consultation costs?",
     "What would be my options for paying?"),
    ("Could you help me find my way around the hospital?",
     "Will I find a wheelchair entrance there?",
     "And how do I find the insurance desk?",
     "One more thing, do we need to bring documents?")
]


# Distinct from the development sets. Check grounding as well as delivery.
VISITS = [
    ("I'm coming from outside town and want to plan my day",
     "Where can I leave my car while I see the doctor?",
     "If my bus arrives early could I have breakfast there?",
     "And where should I go for my medicines afterwards?"),
    ("I've got a few doubts before coming in",
     "Is there someone who handles cashless claims?",
     "My uncle will accompany me, is that allowed?",
     "What paperwork am I supposed to carry along?"),
    ("I'm trying to work out what to budget for my visit",
     "How much do you charge for an outpatient consultation?",
     "Is UPI accepted at the counter?",
     "Can I get a wheelchair near the entrance?")
]

EXPECTED = {
    "basic": ((None, None, "consultation_fee", "payment_methods"),
              (None, None, "companions", "canteen"), (None,) * 4),
    "followup": ((None, "accessibility", "lifts", "insurance"),
                 (None,) * 4, (None, "companions", "documents", "arrival")),
    "exploratory": ((None, "lifts", "companions", "visiting_hours"),
                    (None, None, "consultation_fee", "payment_methods"),
                    (None, "accessibility", "insurance", "documents")),
    "visits": ((None, "parking", "canteen", "pharmacy"),
               (None, "insurance", "companions", "documents"),
               (None, "consultation_fee", "payment_methods", "accessibility")),
}


def run(calls, name):
    if (not __debug__ or os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("RECEPTION_LOGIN") != "trial1"
            or not os.getenv("PGPASSWORD", "").startswith("isolated-")
            or os.getenv("HOSPITAL_API_URL") != "http://hospital:8100"
            or os.getenv("OLLAMA_URL") != "http://host.docker.internal:11434"):
        raise SystemExit("Use the offline test stack")
    if name == "priority":
        return priority()
    output = threading.Lock()
    ready = threading.Barrier(len(calls), timeout=45)

    def caller(number):
        times, grounded = [], True
        with httpx.Client(base_url="http://127.0.0.1:8000", timeout=40) as client:
            info = client.post("/api/calls", json={}).raise_for_status().json()
            path = "/api/calls/" + info["call"]
            auth = {"secret": info["close_secret"]}
            try:
                if info.get("queued"):
                    raise RuntimeError("Run on idle test stack with three available rooms")
                ready.wait()
                for index, text in enumerate(calls[number]):
                    tid = str(uuid.uuid4())
                    start = time.monotonic()
                    result = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                        json=dict(call_id=info["call"], turn_id=tid, text=text, bilingual=True)
                    ).raise_for_status().json()
                    ms = round(1000 * (time.monotonic() - start))
                    with psycopg.connect() as db:
                        meta, handoff, booking, errors = db.execute("""SELECT t.dialogue,
                            EXISTS(SELECT 1 FROM handoffs WHERE call_id=t.call_id),
                            EXISTS(SELECT 1 FROM bookings WHERE call_id=t.call_id), s.failures
                            FROM turns t LEFT JOIN hospital_sessions s USING(call_id)
                            WHERE t.call_id=%s AND t.turn_id=%s""", (info["call"], tid)).fetchone()
                        expected = EXPECTED[name][number][index]
                        if expected:
                            # This fixture uses English, single-subject questions.
                            # A topic label alone is not proof the caller got the fact.
                            delivered = db.execute("""SELECT 1 FROM knowledge_sections
                                WHERE lang='en' AND status IN ('approved_demo','approved')
                                AND fact_key=%s AND position(passage in %s)>0""",
                                (expected, result["reply"])).fetchone()
                    if expected and (not delivered or expected not in meta.get("topics", [])
                                     or not meta.get("sources") or expected in meta.get("open", [])):
                        grounded = False
                        with output:
                            print("Missing evidence", number, index, expected, flush=True)
                    with output:
                        print(json.dumps([number, index, ms, result["reply"], handoff, booking, errors, meta],
                                     ensure_ascii=False), flush=True)
                    times.append(ms)
                    if handoff or booking or errors or not result["reply"] or result["triage"]:
                        return times, False
                return times, grounded
            finally:
                client.post(path + "/end", json=auth).raise_for_status()

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(calls)) as pool:
        rows = list(pool.map(caller, range(len(calls))))
    times = [ms for part, _ in rows for ms in part]
    print("turns", len(times), "median", statistics.median(times), "max", max(times))
    if not all(ok for _, ok in rows):
        raise SystemExit("Unexpected workflow, handoff or missing evidence")


def priority():
    """Interrupt ongoing CPU work with a different patient's emergency and a payment query."""
    headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=40) as client:
        calls = []
        try:
            for _ in range(5):
                call = client.post("/api/calls", json={}).raise_for_status().json()
                calls.append(call)
                assert not call.get("queued")

            def send(idx, text):
                start = time.monotonic()
                obj = client.post("/internal/turn", headers=headers, json={
                    "call_id": calls[idx]["call"], "turn_id": str(uuid.uuid4()),
                    "text": text, "bilingual": True}).raise_for_status().json()
                return round(1000 * (time.monotonic() - start)), obj

            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                work = [pool.submit(send, n, text) for n, text in enumerate((
                    "I'm still working out the logistics of this trip",
                    "It's been ages since my previous visit and things might have changed",
                    "My cousin is going to be driving me so I'd like to make arrangements"))]
                until = time.monotonic() + 3
                while True:
                    with psycopg.connect() as db:
                        in_flight = db.execute("SELECT count(*) FROM pending_screens WHERE call_id IN (%s,%s,%s)",
                                               tuple(c["call"] for c in calls[:3])).fetchone()[0]
                    if in_flight >= 2:
                        break
                    if time.monotonic() > until:
                        raise RuntimeError("Could not establish simultaneous screens. Use a fresh database.")
                    time.sleep(.04)
                warning_ms, warning = send(3, "I was asking about paying but now my chest hurts")
                payment_ms, payment = send(4, "What about paying?")
                print("pending", in_flight, "warning_ms", warning_ms, "payment_ms", payment_ms, flush=True)
                assert warning["triage"] and not payment["triage"]
                assert "health concern" in payment["reply"] and "UPI" not in payment["reply"]
                answer_ms, answer = send(4, "I meant payment")
                print("billing_after_clarification_ms", answer_ms, flush=True)
                assert not answer["triage"] and "UPI" in answer["reply"]
                with psycopg.connect() as db:
                    rows = db.execute("SELECT call_id::text,triage_at IS NOT NULL FROM handoffs "
                                      "WHERE call_id IN (%s,%s)", (calls[3]["call"], calls[4]["call"])).fetchall()
                    assert rows == [(calls[3]["call"], True)]
                for i, job in enumerate(work):
                    ms, result = job.result()
                    print("concurrent", i, ms, result["reply"], flush=True)
                    assert result["reply"] and not result["triage"] and "mobile" not in result["reply"].lower()
                    expected = ("directions", "check in", "parking")[i]
                    assert expected in result["reply"].lower(), (i, "missing visit context")
                with psycopg.connect() as db:
                    for call in calls:
                        assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (call["call"],)).fetchone()
                        assert not db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s", (call["call"],)).fetchone()
                        if call != calls[3]:
                            assert not db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (call["call"],)).fetchone()
        finally:
            for c in calls:
                client.post("/api/calls/" + c["call"] + "/end",
                            json={"secret": c["close_secret"]}).raise_for_status()


if __name__ == "__main__":
    sets = {"basic": CALLS, "followup": FOLLOW_UP, "exploratory": EXPLORATORY, "visits": VISITS, "priority": None}
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] not in sets):
        raise SystemExit("Provide basic, followup, exploratory, visits or priority")
    name = sys.argv[1] if len(sys.argv) == 2 else "basic"
    run(sets[name], name)
