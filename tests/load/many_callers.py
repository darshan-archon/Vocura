"""Many callers at the same moment, all wanting the same doctor on the same day. Isolated stack only.

    docker cp tests/load/many_callers.py vqeval-api-1:/tmp/many_callers.py
    docker exec -w /app -e PYTHONPATH=/app vqeval-api-1 python /tmp/many_callers.py --callers 50

It starts its own copy of the server with enough lines (the running one keeps its limits), then every caller books by
typed turns, with a pause before each answer as long as saying it would take. One in three asks a question on the way.
Afterwards the hospital's own records are checked: one visit per caller, for the right patient, and no time given twice.
Speech is not part of this: it measures the conversation, the language model and the database.
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import uuid

import httpx
import psycopg

ask = argparse.ArgumentParser()
ask.add_argument("--callers", type=int, default=50)
ask.add_argument("--pause", type=float, default=4.0, help="seconds a caller takes to answer")
ask.add_argument("--port", type=int, default=8055)
ask.add_argument("--out", default="/tmp/many_callers.json")
args = ask.parse_args()
if os.getenv("RECEPTION_LOGIN") != "evalrecep":
    sys.exit("Only in the isolated evaluation stack (tests/remediation/eval.compose.yaml).")
BASE = f"http://127.0.0.1:{args.port}"
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
QUESTIONS = "What should I bring?", "Is there parking?", "How much is the consultation fee?"

with psycopg.connect(dbname=os.getenv("HOSPITAL_DB", "hospital")) as hospital:
    patients = hospital.execute("""SELECT min(id), min(phone), min(date_of_birth), min(split_part(full_name,' ',1)) FROM patients
        GROUP BY phone HAVING count(*)=1
        ORDER BY min(id) IN (SELECT patient_id FROM appointments WHERE status='booked'), min(id) LIMIT %s""",
        (args.callers,)).fetchall()
if len(patients) < args.callers:
    sys.exit(f"Only {len(patients)} patients with a phone of their own in this hospital.")

start_line, results = threading.Barrier(args.callers), []


def caller(number, patient):
    his_id, phone, born, first = patient
    seen = dict(caller=number, patient=his_id, turns=[], problems=[], ref=None)
    results.append(seen)
    try:
        with httpx.Client(timeout=90) as web:
            start_line.wait()
            opened = web.post(BASE + "/api/calls", json={"language": "en-IN", "device": uuid.uuid4().hex})
            opened.raise_for_status()
            call = seen["call"] = opened.json()["call"]

            def say(text):
                time.sleep(args.pause)
                began = time.monotonic()
                answer = web.post(BASE + "/internal/turn", headers=TOKEN, json={
                    "call_id": call, "turn_id": str(uuid.uuid4()), "text": text, "bilingual": True})
                took = time.monotonic() - began
                reply = answer.json()["reply"] if answer.status_code == 200 else ""
                seen["turns"].append([text if text != phone else "(phone)", round(took, 2), answer.status_code, reply[:160]])
                if answer.status_code != 200:
                    seen["problems"].append(f"{answer.status_code} for {text[:20]!r}")
                named = re.search(r"Thank you, (\w+)", reply)
                if named and named[1] != first:
                    seen["problems"].append("greeted by another patient's name")
                return reply

            # Like a person, each caller answers what was asked, and one in three has a question of their own first.
            reply, wondered = say("I'd like to see Dr Anil Rao tomorrow"), number % 3 != 0
            for _ in range(14):
                if "confirmed" in reply:
                    break
                if "Is that right?" in reply and not wondered:
                    wondered, answer = True, QUESTIONS[number // 3 % 3]
                elif "date of birth" in reply:
                    answer = f"{born.day} {born:%B %Y}"
                elif re.search("right mobile number|mobile number should|Which mobile number|ten.digit", reply):
                    answer = phone
                else:
                    answer = "yes"
                reply = say(answer)
            seen["finished"] = "confirmed" in reply
            web.post(f"{BASE}/api/calls/{call}/end", json={"secret": opened.json()["close_secret"]})
    except Exception as exc:            # a caller who fell off the line is a result, not a crash of the test
        seen["problems"].append(f"{type(exc).__name__}: {exc}"[:160])


server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", str(args.port), "--log-level", "warning"],
                          env={**os.environ, "MAX_ACTIVE_CALLS": "200", "MAX_CALLS_PER_MINUTE": "10000",
                               "CALLS_PER_ADDRESS_PER_MINUTE": "10000"}, stderr=open(args.out.replace(".json", ".log"), "w"))
try:
    for _ in range(60):
        try:
            if httpx.get(BASE + "/api/clinics", timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.5)
    began = time.monotonic()
    line = [threading.Thread(target=caller, args=(n, p)) for n, p in enumerate(patients)]
    [t.start() for t in line]
    [t.join() for t in line]
    lasted = time.monotonic() - began
finally:
    server.terminate()

calls = [r["call"] for r in results if r.get("call")]
with psycopg.connect() as ours, psycopg.connect(dbname=os.getenv("HOSPITAL_DB", "hospital")) as hospital:
    made = ours.execute("""SELECT b.call_id::text, c.his_patient, b.his_appointment FROM bookings b JOIN calls c ON c.id=b.call_id
        WHERE b.call_id=ANY(%s::uuid[]) AND b.cancelled_at IS NULL""", (calls,)).fetchall()
    theirs = dict(hospital.execute("SELECT id, patient_id FROM appointments WHERE id=ANY(%s)", ([m[2] for m in made],)).fetchall())
    twice = hospital.execute("""SELECT count(*) FROM (SELECT slot_id FROM appointments WHERE status IN ('booked','arrived')
        GROUP BY slot_id HAVING count(*)>1) t""").fetchone()[0]
    paged = ours.execute("SELECT count(*) FROM handoffs WHERE call_id=ANY(%s::uuid[])", (calls,)).fetchone()[0]
wanted = {r.get("call"): r["patient"] for r in results}
times = sorted(t[1] for r in results for t in r["turns"])
report = dict(
    callers=args.callers, pause=args.pause, lasted=round(lasted, 1), booked=len(made),
    finished=sum(bool(r.get("finished")) for r in results),
    told_booked_but_not=sum(bool(r.get("finished")) for r in results) - len({m[0] for m in made}),
    wrong_patient=sum(m[1] != wanted[m[0]] or theirs.get(m[2]) != wanted[m[0]] for m in made),
    more_than_one=len(made) - len({m[0] for m in made}), times_given_twice=twice, sent_to_staff=paged,
    callers_with_problems=sum(bool(r["problems"]) for r in results), turns=len(times),
    reply_seconds=dict(half=round(statistics.median(times), 2), p95=round(times[int(len(times) * .95)], 2), worst=times[-1]))
print(json.dumps(report, indent=1))
for r in results:
    if r["problems"] or not r.get("finished"):
        print("caller", r["caller"], r["problems"], r["turns"][-1:] )
with open(args.out, "w", encoding="utf-8") as out:
    json.dump(dict(report=report, callers=results), out, ensure_ascii=False, indent=1)
sys.exit(bool(report["wrong_patient"] or report["more_than_one"] or report["times_given_twice"] or report["told_booked_but_not"]))
