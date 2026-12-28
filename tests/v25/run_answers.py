"""Walk a synthetic caller to a booking step through the real API, then answer the way people do.

    docker cp tests/v25/. vqeval-api-1:/v25 ; docker exec vqeval-api-1 python -B /v25/run_answers.py /v25/answers_dev.json
Optional stage names after the file run only those stages. The walk to a step uses V25_WALK (a second API process with
VOCURA_SPEAK=draft, so it is quick); the probe itself always goes to the real one at V25_BASE.
Isolated evaluation stack only. Reads fictional patients from the synthetic hospital database.
"""
import json, os, random, re, sys, time, uuid
import httpx, psycopg

BASE = os.getenv("V25_BASE", "http://127.0.0.1:8000")
WALK = os.getenv("V25_WALK", BASE)
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
CANNED = (r"continue, ask a question or pause|not sure what you meant|specify what you|identity check or choosing|"
          r"say new patient|say yes confirm|option two|I have cleared that offer|did not catch|missed part|जारी रखना चाहेंगे, कोई सवाल")
START = {"en-IN": "Can you book an appointment for me?", "hi-IN": "मुझे अपॉइंटमेंट बुक करनी है।"}
OFFER = {"en-IN": "I want to book an appointment in Ophthalmology.", "hi-IN": "मुझे आँखों के डॉक्टर से अपॉइंटमेंट चाहिए।"}
SPOKEN = {"en-IN": ("Yes.", "Rohan Sharma."), "hi-IN": ("हाँ।", "मेरा नाम रोहन शर्मा है।")}


def main(path):
    probes = [p for p in json.load(open(path, encoding="utf-8"))["probes"] if not sys.argv[2:] or p[0] in sys.argv[2:]]
    with psycopg.connect(dbname=os.getenv("HOSPITAL_DB", "hospital")) as h:
        single = h.execute("""SELECT min(phone), min(date_of_birth) FROM patients GROUP BY phone
            HAVING count(*)=1 ORDER BY phone LIMIT 60""").fetchall()
        shared = h.execute("SELECT phone FROM patients GROUP BY phone HAVING count(DISTINCT split_part(full_name,' ',1))>1 LIMIT 20").fetchall()
    passed, times = 0, []
    with httpx.Client(timeout=90) as c, psycopg.connect(autocommit=True) as db:
        for n, (stage, lang, text, want, bad) in enumerate(probes):
            made = c.post(BASE + "/api/calls", json={"language": lang, "device": uuid.uuid4().hex}).json()
            call, talk = made["call"], []

            def say(words, base=WALK):
                began = time.monotonic()
                r = c.post(base + "/internal/turn", headers=TOKEN, json={
                    "call_id": call, "turn_id": str(uuid.uuid4()), "text": words, "bilingual": True})
                reply = r.json().get("reply", "") if r.status_code == 200 else f"HTTP {r.status_code}"
                talk.append((words, reply, round((time.monotonic() - began) * 1000)))
                return reply
            yes, name = SPOKEN[lang]
            phone, born = single[n % len(single)]
            if stage == "who":
                phone = shared[n % len(shared)][0]
            if stage in ("name", "confirm_name", "new_dob"):
                phone = "9" + "".join(random.choice("0123456789") for _ in range(9))
            dob = f"{born.day:02d}/{born.month:02d}/{born.year}"
            steps = {"phone": [], "confirm_phone": [phone], "who": [phone, yes], "dob": [phone, yes],
                     "name": [phone, yes], "confirm_name": [phone, yes, name], "new_dob": [phone, yes, name, yes],
                     "doctor": [phone, yes, dob], "offer": [phone, yes, dob, "earliest"]}[stage]
            say(OFFER[lang] if stage in ("offer", "doctor") else START[lang])
            for s in steps:
                say(s)
            at = db.execute("SELECT s.stage, c.offered IS NOT NULL, c.doctor_choice FROM hospital_sessions s JOIN calls c ON c.id=s.call_id WHERE c.id=%s", (call,)).fetchone()
            reached = at and (at[1] if stage == "offer" else at[2] == "doctor" and not at[1] if stage == "doctor" else at[0] == stage)
            reply = say(text, BASE)
            row = db.execute("SELECT dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (call,)).fetchone()
            d = (row and row[0]) or {}
            staff = bool(db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (call,)).fetchone())
            ok = bool(reached and re.search(want, reply, re.I) and not re.search(CANNED, reply, re.I)
                      and not (bad and re.search(bad, reply, re.I)) and not staff)
            passed += ok
            times.append(talk[-1][2])
            print(json.dumps({"ok": ok, "stage": stage, "reached": bool(reached), "text": text, "reply": reply, "ms": talk[-1][2],
                              "staff": staff, "by": d.get("orchestrator"), "heard": d.get("heard_as"), "voiced": d.get("voiced"), "screen": d.get("screen"),
                              **({} if reached else {"talk": talk})}, ensure_ascii=False), flush=True)
            c.post(f"{BASE}/api/calls/{call}/end", json={"secret": made["close_secret"]})
    times.sort()
    print(json.dumps({"passed": passed, "of": len(probes), "p50": times[len(times)//2], "p95": times[int(len(times)*.95)]}))


main(sys.argv[1])
