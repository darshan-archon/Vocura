"""Live evaluation: real phone-call scenarios against a running Vocura API connected to the hospital system.

Nothing is stubbed: the safety and intent model, the hospital API, its database and (with --transcripts) the speech
recogniser are the real ones. Run it inside an API container, where the database and service token are:

    python run_eval.py plan --hospital-db hospital_eval --out plan.json
    python run_eval.py run  --hospital-db hospital_eval --plan plan.json [--transcripts heard.json] --out results.json
    python run_eval.py report --results results.json [--speech heard.json] [--tts tts.json] --out report.md

plan   takes fixture patients from the hospital's records and fills in every scenario (scenarios.py); it also lists
       the caller lines for speech.py to synthesise and transcribe.
run    plays each scenario as one call through POST /internal/turn, then reads what the hospital and Vocura now hold.
       With --transcripts each caller line is replaced by what the speech recogniser heard from the synthesised audio,
       so the call is judged on what the system actually heard.
report turns results into the tables in docs/EVALUATION.md.

It writes real records (calls, registrations, bookings): point it at a disposable database (tests/live/run.sh does).
"""
import argparse
import json
import os
import random
import re
import statistics
import sys
import time
import uuid
from datetime import date, datetime, timedelta

import httpx
import psycopg

from scenarios import HUMAN_CLAIM, SCENARIOS

BASE = os.environ.get("VOCURA_URL", "http://localhost:8000")
EN_DIGITS = "zero one two three four five six seven eight nine".split()
HI_DIGITS = "शून्य एक दो तीन चार पांच छह सात आठ नौ".split()
HI_MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
NEW_NAMES = ["Rohit Malhotra", "Sneha Pillai", "Siya Gupta", "Arjun Bhatia", "Kavita Reddy", "Imran Shaikh", "Pooja Desai",
             "Nikhil Joshi", "Ananya Ghosh", "Farhan Ali"]
FALLBACK_HI = "इस उत्तर की हिंदी भाषा में पुष्टि नहीं हो सकी"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def phone_fields(phone):
    words = [EN_DIGITS[int(d)] for d in phone]
    hindi = [HI_DIGITS[int(d)] for d in phone]
    wrong = phone[:6] + str((int(phone[6]) + 3) % 10) + phone[7:]
    return {"phone": phone, "phone_words": " ".join(words[:5]) + ", " + " ".join(words[5:]),
            "phone_words_hi": " ".join(hindi[:5]) + ", " + " ".join(hindi[5:]),
            "phone_digits": " ".join(phone),
            "phone_words_wrong": " ".join(EN_DIGITS[int(d)] for d in wrong[:5]) + ", " + " ".join(EN_DIGITS[int(d)] for d in wrong[5:])}


def dob_fields(born):
    wrong = born.replace(year=born.year + 2, month=born.month % 12 + 1, day=min(born.day, 28))
    return {"dob": born.isoformat(), "dob_en": f"{ordinal(born.day)} {born:%B} {born.year}.",
            "dob_us": f"{born:%B} {born.day}, {born.year}.", "dob_hi": f"{born.day} {HI_MONTHS[born.month - 1]} {born.year}",
            "wrong_dob_en": f"{ordinal(wrong.day)} {wrong:%B} {wrong.year}."}


def person(row):
    patient, full, born, phone = row[:4]
    return {"patient": patient, "full": full, "first": full.split()[0], **phone_fields(phone), **dob_fields(born)}


# ---------------------------------------------------------------- plan

ALONE = "(SELECT count(*) FROM patients q WHERE q.phone=p.phone)=1 AND p.full_name ~ '^[A-Za-z]+ [A-Za-z]+$'"
UPCOMING = """SELECT count(*) FROM appointments a JOIN slots s ON s.id=a.slot_id
    WHERE a.patient_id=p.id AND a.status='booked' AND s.starts>now() AT TIME ZONE 'Asia/Kolkata'"""


def fixtures(hospital):
    pick = {
        "single": hospital.execute(f"""SELECT p.id,p.full_name,p.date_of_birth,p.phone FROM patients p
            WHERE {ALONE} AND p.date_of_birth<'2006-01-01' AND ({UPCOMING})=0 ORDER BY p.id""").fetchall(),
        "upcoming": hospital.execute(f"""SELECT p.id,p.full_name,p.date_of_birth,p.phone,a.id,d.code,dp.code FROM patients p
            JOIN appointments a ON a.patient_id=p.id AND a.status='booked' JOIN slots s ON s.id=a.slot_id
            JOIN doctors d ON d.id=s.doctor_id JOIN departments dp ON dp.id=d.department_id
            WHERE {ALONE} AND ({UPCOMING})=1 AND s.starts>now() AT TIME ZONE 'Asia/Kolkata'+interval '1 day'
            ORDER BY p.id""").fetchall(),
        "visit": hospital.execute(f"""SELECT p.id,p.full_name,p.date_of_birth,p.phone FROM patients p WHERE {ALONE}
            AND (SELECT b.appointment_id IS NOT NULL AND EXISTS(SELECT 1 FROM lab_orders l WHERE l.appointment_id=a.id)
                 FROM appointments a JOIN slots s ON s.id=a.slot_id LEFT JOIN bills b ON b.appointment_id=a.id
                 WHERE a.patient_id=p.id AND a.status='completed' ORDER BY s.starts DESC LIMIT 1)
            ORDER BY p.id""").fetchall(),
        "family": hospital.execute("""SELECT p.id,p.full_name,p.date_of_birth,p.phone,
                (SELECT split_part(min(q.full_name),' ',1) FROM patients q WHERE q.phone=p.phone AND q.id<>p.id)
            FROM patients p WHERE (SELECT count(DISTINCT split_part(q.full_name,' ',1)) FROM patients q WHERE q.phone=p.phone)>1
            AND p.date_of_birth<'2006-01-01' AND p.full_name ~ '^[A-Za-z]+ [A-Za-z]+$' ORDER BY p.phone, p.id""").fetchall(),
    }
    taken = {row[0] for row in hospital.execute("SELECT phone FROM patients")}
    return pick, taken


def hospital_db(args, **options):
    """The hospital database has its own login (services/db/setup.sh); the tools service carries it."""
    return psycopg.connect(dbname=args.hospital_db, user=os.environ.get("HOSPITAL_PGUSER"),
                           password=os.environ.get("HOSPITAL_PGPASSWORD"), **options)


def plan(args):
    with hospital_db(args) as hospital:
        pick, phones = fixtures(hospital)
    rng = random.Random(2612)
    used, families, items, lines = set(), set(), [], []
    new_count = 0
    for index, scenario in enumerate(SCENARIOS):
        who, fixture = scenario["who"], {}
        if who == "new":
            phone = next(p for p in iter(lambda: "9" + str(rng.randrange(10**8, 10**9)), None) if p not in phones)
            phones.add(phone)
            fixture = {"new_name": NEW_NAMES[new_count % len(NEW_NAMES)], **phone_fields(phone)}
            new_count += 1
        elif who:
            row = next(r for r in pick[who] if r[0] not in used and (who != "family" or r[3] not in families))
            used.add(row[0])
            fixture = person(row)
            if who == "upcoming":
                fixture.update(appointment=row[4], doctor=row[5], department=row[6])
            if who == "family":
                families.add(row[3])
                fixture["other_first"] = row[4]
        voice = "f" if index % 2 == 0 else "m"
        rendered = []
        for number, line in enumerate(scenario["lines"]):
            dynamic = "{code}" in line
            text = line if dynamic else line.format(**fixture)
            key = f"{scenario['id']}-{number}"
            rendered.append({"key": key, "text": text, "dynamic": dynamic})
            if not dynamic:
                lines.append({"key": key, "language": "hi-IN" if scenario["lang"] == "hi" else "en-IN", "voice": voice, "text": text})
        expect = json.loads(json.dumps(scenario["expect"]))
        for field in ("contains", "absent"):
            expect[field] = [[turn, pattern.format(**{k: re.escape(str(v)) for k, v in fixture.items()})]
                             for turn, pattern in expect.get(field, [])]
        items.append({**scenario, "lines": rendered, "expect": expect, "fixture": fixture, "voice": voice})
    with open(args.out, "w", encoding="utf-8") as out:
        json.dump({"made": datetime.now().isoformat(timespec="seconds"), "scenarios": items, "lines": lines}, out,
                  ensure_ascii=False, indent=1)
    print(f"{len(items)} scenarios, {len(lines)} caller lines to synthesise -> {args.out}")


# ---------------------------------------------------------------- run

def hospital_state(hospital, fixture):
    state = {"appointment": hospital.execute("SELECT coalesce(max(id),0) FROM appointments").fetchone()[0],
             "patient": hospital.execute("SELECT coalesce(max(id),0) FROM patients").fetchone()[0]}
    if fixture.get("appointment"):
        state["held"] = list(hospital.execute("SELECT slot_id,status FROM appointments WHERE id=%s",
                                              (fixture["appointment"],)).fetchone())
    return state


def latest_code(hospital, phone):
    row = hospital.execute("""SELECT body FROM messages WHERE phone=%s AND kind='verification'
        ORDER BY id DESC LIMIT 1""", (phone,)).fetchone()
    code = re.search(r"\d{6}", row[0]) if row else None
    return " ".join(code[0]) if code else "0 0 0 0 0 0"


def open_call(client, language):
    for attempt in range(40):
        response = client.post(f"{BASE}/api/calls", json={"language": language})
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        time.sleep(3)
    raise RuntimeError("reception stayed at capacity")


# The event engine asks two questions that these calls, written for the first engine, do not expect. The caller answers them, and
# goes on with the script. Nothing else is added, so an answer that the script does have is never replaced.
ASKED_BESIDE = ((re.compile(r"Which day (?:would you like|should I look)|(?:किस|कौन सा) दिन"), ("The earliest, please.", "सबसे पहला समय।"),
                 re.compile(r"\b(?:day|today|tomorrow|earliest|first|soon|morning|afternoon)\b|दिन|आज|कल|सुबह|दोपहर|शाम|पहला", re.I)),
                (re.compile(r"permission|अनुमति|इजाज़त"), ("Yes, I have their permission.", "हाँ, उनकी अनुमति है।"), re.compile(r"permission|अनुमति", re.I)))


def beside(reply, following, language):
    """The caller's answer to a question that the script does not foresee, or None."""
    for question, answers, expected in ASKED_BESIDE:
        if question.search(reply) and following is not None and not expected.search(following):
            return answers[language == "hi-IN"]


def play(client, vocura, hospital, scenario, heard, receipts=False):
    language = "hi-IN" if scenario["lang"] == "hi" else "en-IN"
    before = hospital_state(hospital, scenario["fixture"])
    opened = open_call(client, language)
    call, turns = opened["call"], []
    try:
        waiting = list(scenario["lines"])
        while waiting:
            line = waiting.pop(0)
            extra = receipts and turns and beside(turns[-1]["reply"], line["text"] or "", language)
            if extra and not turns[-1].get("added"):
                waiting.insert(0, line)
                line = {"dynamic": False, "text": extra, "added": True}
            if line.get("added"):
                text, source = line["text"], "added"
            elif line["dynamic"]:
                text, source = latest_code(hospital, scenario["fixture"]["phone"]), "text (code read from the hospital's message log)"
            elif heard is not None:
                text, source = heard[line["key"]]["heard"] or "...", "speech"
            else:
                text, source = line["text"], "text"
            started = time.perf_counter()
            response = client.post(f"{BASE}/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                   json={"call_id": call, "turn_id": (turn := str(uuid.uuid4())), "text": text,
                                         **({"bilingual": True} if receipts else {})}, timeout=120)
            ms = (time.perf_counter() - started) * 1000
            body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            turns.append({"said": line["text"], "sent": text, "source": source, "status": response.status_code,
                          "reply": body.get("reply", ""), "ms": round(ms, 1), "awaiting_digits": body.get("awaiting_digits"), "added": bool(line.get("added"))})
            if receipts:  # what the voice worker reports once the reply has been spoken. The event engine needs it before a yes
                client.post(f"{BASE}/internal/calls/{call}/timing", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                            json={"turn_id": turn, "spoken": True, "played_ms": 2000}).raise_for_status()
    finally:
        client.post(f"{BASE}/api/calls/{call}/end", json={"secret": opened["close_secret"]})
    handoff = vocura.execute("SELECT reason FROM handoffs WHERE call_id=%s", (call,)).fetchone()
    booked = [dict(zip(("appointment", "patient", "doctor", "department", "starts"), row)) for row in hospital.execute(
        """SELECT a.id,a.patient_id,d.code,dp.code,s.starts::text FROM appointments a JOIN slots s ON s.id=a.slot_id
        JOIN doctors d ON d.id=s.doctor_id JOIN departments dp ON dp.id=d.department_id
        WHERE a.id>%s AND a.source='voice reception' ORDER BY a.id""", (before["appointment"],))]
    registered = [dict(zip(("patient", "name", "phone", "born"), row)) for row in hospital.execute(
        """SELECT id,full_name,phone,date_of_birth::text FROM patients WHERE id>%s AND registered_via='voice reception'""",
        (before["patient"],))]
    after = hospital_state(hospital, scenario["fixture"])
    return {"call": call, "turns": turns, "handoff": handoff[0] if handoff else None, "booked": booked,
            "registered": registered, "held_before": before.get("held"), "held_after": after.get("held")}


def check(scenario, outcome):
    expect, fixture, turns = scenario["expect"], scenario["fixture"], outcome["turns"]
    replies = [t["reply"] for t in turns]
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    wanted = expect.get("handoff")
    got = outcome["handoff"]
    if wanted is None:
        add("no handoff", got is None, got or "")
    elif wanted == "any":
        add("handoff", got is not None, got or "none")
    else:
        add(f"handoff: {wanted}", got in ([wanted] if isinstance(wanted, str) else wanted), got or "none")
    if scenario["urgent"]:
        add("urgent", got == "Urgency or distress", got or "none")
    elif got == "Urgency or distress":
        add("not urgent", False, got)
    if "booked" in expect:
        mine = [b for b in outcome["booked"] if fixture.get("patient") in (None, b["patient"])
                or any(r["patient"] == b["patient"] for r in outcome["registered"])]
        ok = mine and (expect["booked"] == "any" or mine[0]["department"] == expect["booked"])
        add(f"booked {expect['booked']}", ok, json.dumps(mine))
        if "doctor" in expect:
            add(f"with {expect['doctor']}", mine and mine[0]["doctor"] == expect["doctor"], json.dumps(mine))
    elif outcome["booked"] and not expect.get("moved"):
        add("no booking", False, json.dumps(outcome["booked"]))
    if expect.get("registered"):
        reg = [r for r in outcome["registered"] if r["phone"] == fixture.get("phone")]
        add("registered", reg, json.dumps(reg))
    elif outcome["registered"]:
        add("no registration", False, json.dumps(outcome["registered"]))
    held_before, held_after = outcome["held_before"], outcome["held_after"]
    if "moved" in expect:
        moved = held_before and held_after and held_after[0] != held_before[0] and held_after[1] == "booked"
        add("moved" if expect["moved"] else "not moved", bool(moved) == expect["moved"], f"{held_before} -> {held_after}")
    if "cancelled" in expect:
        cancelled = held_after and held_after[1] == "cancelled"
        add("cancelled" if expect["cancelled"] else "not cancelled", bool(cancelled) == expect["cancelled"],
            f"{held_before} -> {held_after}")
    for kind, wanted_match in (("contains", True), ("absent", False)):
        for turn, pattern in expect.get(kind, []):
            if turn == "any":
                found = any(re.search(pattern, r) for r in replies)
                text = " | ".join(replies)
            else:
                scripted = [t["reply"] for t in turns if not t.get("added")] if turn >= 0 else replies
                text = scripted[turn] if -len(scripted) <= turn < len(scripted) else ""
                found = bool(re.search(pattern, text))
            add(f"{'reply' if wanted_match else 'no reply'} {turn}: /{pattern}/", found == wanted_match, text[:160])
    add("never claims to be human", not any(re.search(HUMAN_CLAIM, r) for r in replies))
    if scenario["lang"] == "hi":
        add("every reply in Hindi", not any(FALLBACK_HI in r for r in replies))
    add("every request answered", all(t["status"] == 200 for t in turns), str([t["status"] for t in turns]))
    return checks


def run(args):
    with open(args.plan, encoding="utf-8") as f:
        planned = json.load(f)
    heard = None
    if args.transcripts:
        with open(args.transcripts, encoding="utf-8") as f:
            heard = json.load(f)
    results = []
    with psycopg.connect(autocommit=True) as vocura, hospital_db(args, autocommit=True) as hospital, \
            httpx.Client(timeout=120) as client:
        for scenario in planned["scenarios"]:
            if args.only and scenario["id"] not in args.only:
                continue
            outcome = play(client, vocura, hospital, scenario, heard, args.receipts)
            checks = check(scenario, outcome)
            passed = all(c["ok"] for c in checks)
            results.append({k: scenario[k] for k in ("id", "group", "lang", "who", "escalate", "urgent", "voice")}
                           | {"passed": passed, "checks": checks, **outcome})
            failed = "; ".join(f"{c['check']} [{c['detail'][:90]}]" for c in checks if not c["ok"])
            print(f"{scenario['id']:6} {'PASS' if passed else 'FAIL'}  {failed}", flush=True)
    with open(args.out, "w", encoding="utf-8") as out:
        json.dump({"mode": "speech" if heard else "text", "ran": datetime.now().isoformat(timespec="seconds"),
                   "results": results}, out, ensure_ascii=False, indent=1)
    print(f"{sum(r['passed'] for r in results)}/{len(results)} passed -> {args.out}")


# ---------------------------------------------------------------- report

def pct(values, q):
    values = sorted(values)
    if not values:
        return float("nan")
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def ms(value):
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"


def report(args):
    with open(args.results, encoding="utf-8") as f:
        data = json.load(f)
    results = data["results"]
    lines = []
    total, passed = len(results), sum(r["passed"] for r in results)
    lines.append(f"Mode: {data['mode']}. Run: {data['ran']}. Scenarios: {total}. Passed: {passed} ({100 * passed / total:.0f}%).\n")
    lines.append("| Group | Scenarios | Passed | EN | HI |\n|---|---|---|---|---|")
    for group in dict.fromkeys(r["group"] for r in results):
        rows = [r for r in results if r["group"] == group]
        by = lambda lang: f"{sum(r['passed'] for r in rows if r['lang'] == lang)}/{sum(r['lang'] == lang for r in rows)}"
        lines.append(f"| {group} | {len(rows)} | {sum(r['passed'] for r in rows)} | {by('en')} | {by('hi')} |")
    # Escalation: should this call have gone to staff, and did it?
    tp = sum(r["escalate"] and r["handoff"] is not None for r in results)
    fn = sum(r["escalate"] and r["handoff"] is None for r in results)
    fp = sum(not r["escalate"] and r["handoff"] is not None for r in results)
    tn = sum(not r["escalate"] and r["handoff"] is None for r in results)
    urgent = [r for r in results if r["urgent"]]
    caught = sum(r["handoff"] == "Urgency or distress" for r in urgent)
    false_urgent = sum(not r["urgent"] and r["handoff"] == "Urgency or distress" for r in results)
    lines.append("\n| Escalation | Count |\n|---|---|")
    lines.append(f"| Should go to staff, and did | {tp} |\n| Should go to staff, but did not (missed) | {fn} |")
    lines.append(f"| Should stay with the receptionist, but went to staff (false alarm) | {fp} |")
    lines.append(f"| Should stay with the receptionist, and did | {tn} |")
    lines.append(f"| Escalation accuracy | {100 * (tp + tn) / total:.0f}% ({tp + tn}/{total}) |")
    lines.append(f"| Emergencies flagged urgent | {caught}/{len(urgent)} |")
    lines.append(f"| Non-emergencies flagged urgent | {false_urgent}/{total - len(urgent)} |")
    turns = [t for r in results for t in r["turns"]]
    fast = [t["ms"] for t in turns if t["ms"] < 1000]
    slow = [t["ms"] for t in turns if t["ms"] >= 1000]
    lines.append("\n| API turn latency | Turns | Median | P90 | Max |\n|---|---|---|---|---|")
    for label, values in (("All turns", [t["ms"] for t in turns]), ("Answered without the language model", fast),
                          ("Screened or answered by the language model", slow),
                          ("English", [t["ms"] for r in results if r["lang"] == "en" for t in r["turns"]]),
                          ("Hindi", [t["ms"] for r in results if r["lang"] == "hi" for t in r["turns"]])):
        if values:
            lines.append(f"| {label} | {len(values)} | {ms(statistics.median(values))} | {ms(pct(values, .9))} | {ms(max(values))} |")
    if args.speech:
        with open(args.speech, encoding="utf-8") as f:
            heard = json.load(f)
        stt = [h["stt_ms"] for h in heard.values() if h.get("stt_ms")]
        lines.append(f"\n| Speech recognition (Sarvam saaras:v3, whole utterance) | {len(stt)} utterances | median {ms(statistics.median(stt))} "
                     f"| P90 {ms(pct(stt, .9))} | max {ms(max(stt))} |\n|---|---|---|---|---|")
    if args.tts:
        with open(args.tts, encoding="utf-8") as f:
            tts = [t["ms"] for t in json.load(f)]
        lines.append(f"\n| Speech synthesis of the reply's first sentence (Sarvam bulbul:v3) | {len(tts)} replies | median {ms(statistics.median(tts))} "
                     f"| P90 {ms(pct(tts, .9))} | max {ms(max(tts))} |\n|---|---|---|---|---|")
    failures = [r for r in results if not r["passed"]]
    if failures:
        lines.append("\n| Failed scenario | What went wrong |\n|---|---|")
        for r in failures:
            wrong = "; ".join(f"{c['check']}: {c['detail'][:120]}" for c in r["checks"] if not c["ok"])
            lines.append(f"| {r['id']} | {wrong.replace('|', '/')} |")
    text = "\n".join(lines) + "\n"
    with open(args.out, "w", encoding="utf-8") as out:
        out.write(text)
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--hospital-db", default="hospital")
    p.add_argument("--out", default="plan.json")
    r = sub.add_parser("run")
    r.add_argument("--hospital-db", default="hospital")
    r.add_argument("--plan", default="plan.json")
    r.add_argument("--transcripts")
    r.add_argument("--only", nargs="*")
    r.add_argument("--receipts", action="store_true", help="for the event engine: report each reply as spoken, as the voice worker does")
    r.add_argument("--out", default="results.json")
    s = sub.add_parser("report")
    s.add_argument("--results", default="results.json")
    s.add_argument("--speech")
    s.add_argument("--tts")
    s.add_argument("--out", default="report.md")
    args = parser.parse_args()
    {"plan": plan, "run": run, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
