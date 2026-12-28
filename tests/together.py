"""Many callers at the same moment, each making a whole booking. Run inside a throwaway API container, never the live one:

    docker cp tests/together.py <project>-api-1:/tmp/together.py
    docker exec <project>-api-1 python -B /tmp/together.py --callers 1,6,12

Every caller is invented and typed (no speech). All of them want the same doctor on the same day, so they compete for the same
times. One more caller reports an emergency in the middle. Prints one JSON line per crowd: how long replies took, how
long callers waited in line, and what went wrong. Fails when a time was booked twice, a caller got no answer, or the
emergency did not reach staff.
"""
import argparse
import json
import os
import random
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg

BASE = "http://127.0.0.1:8000"
HOSPITAL = {"Authorization": "Bearer " + os.environ["HOSPITAL_API_KEY"]}
FIRST = "Asha Ravi Meena Arjun Kavya Rohan Isha Varun Neha Amit Sneha Rahul Pooja Vikram Anil Divya Kiran Suresh Lata Gopal".split()
LAST = "Bose Gupta Das Pillai Menon Kulkarni Thakur Chawla".split()


# Loose speech, different for every caller, so that nothing is answered from memory and the model is needed.
LOOSE = ("so {name} was telling me I really ought to get myself seen by {doctor} at some point this week",
         "it is about my yearly review, the one {name} had last month, could {doctor} manage that for me",
         "{name} from my office recommended {doctor}, I was hoping you could fit me in somewhere",
         "I have been putting this off since {name}'s wedding but I would like to finally meet {doctor}")
ASIDE = ("before that, {name} is driving me, where would the car go", "will {name} be allowed to sit in with me",
         "what papers should {name} and I carry along", "is there somewhere {name} can get a coffee while waiting")


def pick(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 2) if values else None


def patient(client, number):
    phone = f"90000{number:05d}"
    client.post(os.environ["HOSPITAL_API_URL"] + "/api/v1/patients", headers=HOSPITAL, json={
        "full_name": f"{FIRST[number % len(FIRST)]} {LAST[number % len(LAST)]}", "phone": phone,
        "date_of_birth": "1985-04-02", "language": "en"}).raise_for_status()
    return phone


class Caller:
    def __init__(self, client, phone):
        self.client, self.phone, self.turns, self.waited, self.words = client, phone, [], 0.0, []
        self.shown = None

    def join(self):
        began = time.monotonic()
        made = self.client.post(BASE + "/api/calls", json={"language": "en-IN", "device": uuid.uuid4().hex})
        made.raise_for_status()
        made = made.json()
        self.call, self.secret, queued = made["call"], made["close_secret"], made.get("queued")
        while queued:                                       # the web page asks every few seconds in the same way
            time.sleep(1)
            state = self.client.post(f"{BASE}/api/calls/{self.call}/wait", json={"secret": self.secret}).raise_for_status().json()
            queued = "token" not in state
            if state.get("ended"):
                raise RuntimeError("dropped from the line: " + str(state.get("reason")))
        self.waited = time.monotonic() - began

    def say(self, text):
        began = time.monotonic()
        if args.pace and self.turns:                        # they listen to the answer and think, as people do
            time.sleep(random.uniform(0.6, 1.4) * args.pace)
            began = time.monotonic()
        turn = str(uuid.uuid4())                            # typed on the call page, which says which reply it was showing
        answer = self.client.post(f"{BASE}/api/calls/{self.call}/text", json={
            "secret": self.secret, "turn_id": turn, "text": text, "displayed_turn": self.shown})
        self.shown = turn
        self.turns.append(time.monotonic() - began)
        answer.raise_for_status()
        self.words.append((text, answer.json()["reply"]))
        return answer.json()["reply"]

    def end(self):
        self.client.post(f"{BASE}/api/calls/{self.call}/end", json={"secret": self.secret})


def book(caller, doctor, db_lock, db):
    """One whole booking. Returns 'booked', 'staff' or what it was stuck on."""
    def one(sql):
        with db_lock:
            row = db.execute(sql, (caller.call,)).fetchone()
        return row and row[0]
    caller.join()
    odd = int(caller.phone[-5:])
    name = f"{FIRST[odd % len(FIRST)]} {LAST[odd // 7 % len(LAST)]}"
    caller.say(LOOSE[odd % 4].format(name=name, doctor=doctor) if args.loose else f"I want to book an appointment with {doctor}")
    if args.loose:
        caller.say(ASIDE[odd % 4].format(name=name))
    for _ in range(12):
        if one("SELECT 1 FROM bookings WHERE call_id=%s AND cancelled_at IS NULL"):
            return "booked"
        if one("SELECT reason FROM handoffs WHERE call_id=%s"):
            return "staff: " + one("SELECT reason FROM handoffs WHERE call_id=%s")
        stage = one("SELECT stage FROM hospital_sessions WHERE call_id=%s")
        offered = one("SELECT offered FROM calls WHERE id=%s AND offer_expires_at>now()")
        caller.say({"phone": caller.phone, "confirm_phone": "yes", "dob": "2 April 1985"}.get(stage)
                   or ("yes, please confirm it" if offered else f"please book me with {doctor}, the first free time"))
    return "stuck at " + str(stage)


def crowd(client, db, size, doctor, start):
    phones = [patient(client, start + i) for i in range(size)]
    callers, lock, results = [Caller(client, p) for p in phones], threading.Lock(), {}
    peak = {"db": 0}
    done = threading.Event()

    def watch():
        with psycopg.connect(autocommit=True) as mine:
            while not done.wait(0.1):
                peak["db"] = max(peak["db"], mine.execute("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()").fetchone()[0] - 2)

    def run(caller):
        try:
            results[caller.phone] = book(caller, doctor, lock, db)
        except Exception as exc:                            # noqa: BLE001 - every failure is reported below
            results[caller.phone] = f"{type(exc).__name__}: {str(exc)[:60]}"
        finally:
            if hasattr(caller, "call"):
                caller.end()

    def emergency():
        time.sleep(3)
        caller = Caller(client, "")
        made = client.post(BASE + "/api/calls", json={"language": "en-IN", "device": uuid.uuid4().hex}).json()
        caller.call, caller.secret = made["call"], made["close_secret"]
        began = time.monotonic()
        if made.get("queued"):                              # the page's "It's urgent" button, from the back of the line
            client.post(f"{BASE}/api/calls/{caller.call}/urgent", json={"secret": caller.secret}).raise_for_status()
            for _ in range(20):
                state = client.post(f"{BASE}/api/calls/{caller.call}/wait", json={"secret": caller.secret}).json()
                if "token" in state or state.get("ended"):
                    break
                time.sleep(0.5)
        else:
            caller.say("I have severe chest pain and cannot breathe")
        with psycopg.connect() as mine:
            reached = mine.execute("SELECT triage_at IS NOT NULL FROM handoffs WHERE call_id=%s", (caller.call,)).fetchone()
        caller.end()
        return round(time.monotonic() - began, 2) if reached and reached[0] else None

    watcher = threading.Thread(target=watch)
    watcher.start()
    began = time.monotonic()
    with ThreadPoolExecutor(size + 1) as pool:
        urgent = pool.submit(emergency)
        list(pool.map(run, callers))
        urgent = urgent.result()
    total = time.monotonic() - began
    done.set()
    watcher.join()
    turns, calls = [t for c in callers for t in c.turns], [c.call for c in callers if hasattr(c, "call")]
    twice = db.execute("""SELECT count(*) FROM (SELECT clinic,starts FROM bookings WHERE cancelled_at IS NULL
        GROUP BY clinic,starts HAVING count(*)>1) x""").fetchone()[0]
    mine = db.execute("SELECT count(DISTINCT (clinic,starts)) FROM bookings WHERE call_id=ANY(%s::uuid[]) AND cancelled_at IS NULL", (calls,)).fetchone()[0]
    outcome = {}
    for value in results.values():
        outcome[value] = outcome.get(value, 0) + 1
    line = {"callers": size, "outcomes": outcome, "different_times": mine, "booked_twice": twice, "emergency_reached_staff_s": urgent,
            "reply_s": {"middle": pick(turns, .5), "p95": pick(turns, .95), "slowest": pick(turns, 1)},
            "whole_booking_s": pick([sum(c.turns) for c in callers if c.turns], .5), "waited_in_line_s": pick([c.waited for c in callers], 1),
            "total_s": round(total, 1), "db_peak": peak["db"]}
    print(json.dumps(line), flush=True)
    for caller in callers:
        if results[caller.phone] != "booked" and args.words:
            print(results[caller.phone], *(f"\n   > {a}\n   < {b}" for a, b in caller.words), flush=True)
    return twice == 0 and urgent is not None and all(v == "booked" for v in results.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--callers", default="1,6,12")
    parser.add_argument("--doctor", default="")
    parser.add_argument("--pace", type=float, default=0, help="seconds a caller listens and thinks before speaking again")
    parser.add_argument("--loose", action="store_true", help="callers speak loosely, so that every one of them needs the model")
    parser.add_argument("--words", action="store_true", help="print the conversation of every caller who did not get a booking")
    args = parser.parse_args()
    if os.environ.get("RECEPTION_LOGIN") != "evalrecep":
        raise SystemExit("This makes invented patients and bookings. Run it only in the throwaway test stack.")
    random.seed(7)
    good, start = True, int(time.time()) % 90000
    with httpx.Client(timeout=60, limits=httpx.Limits(max_connections=200)) as client, psycopg.connect(autocommit=True) as db:
        doctor = args.doctor or db.execute("""SELECT c.clinician FROM clinics c JOIN slots s ON s.clinic=c.id AND s.his_status='open' AND s.starts>now()
            WHERE c.active GROUP BY c.id ORDER BY count(*) DESC LIMIT 1""").fetchone()[0]
        for size in map(int, args.callers.split(",")):
            good &= crowd(client, db, size, doctor, start)
            start += size
    raise SystemExit(not good)
