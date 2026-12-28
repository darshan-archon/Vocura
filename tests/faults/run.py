"""Books visits while the connection to the hospital breaks in different ways, and checks both databases afterwards:
never two visits, never "confirmed" without a visit, never a visit nobody is told about. Run inside the test API
container (see README in this folder). Fictional patients only."""
import argparse
import json
import os
import sys
import time
from urllib.request import Request, urlopen
from uuid import uuid4

import httpx
import psycopg

API, PROXY = "http://127.0.0.1:8000", os.environ.get("PROXY", "http://vqfault-proxy:8100")
HEAD = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
client = httpx.Client(base_url=API, timeout=20, limits=httpx.Limits(max_connections=20))


def fault(mode, times=1, path="/api/v1/appointments"):
    urlopen(Request(PROXY + "/__fault", json.dumps({"mode": mode, "times": times, "path": path}).encode(), method="POST"), timeout=5).read()


class Caller:
    def __init__(self, name):
        self.name, self.lines, self.phone = name, [], "9" + str(uuid4().int)[:9]
        self.call = client.post("/api/calls", json={"language": "en-IN"}).json()["call"]

    def say(self, text, turn=None):
        """One turn the way the voice line delivers it: when the answer is lost, only the outcome is looked up."""
        turn, began, how = turn or str(uuid4()), time.monotonic(), ""
        try:
            got = client.post("/internal/turn", headers=HEAD, json={"call_id": self.call, "turn_id": turn, "text": text})
            got.raise_for_status()
            reply = got.json()["reply"]
        except httpx.HTTPError as exc:
            how = f"[{type(exc).__name__}] "
            try:
                got = client.get(f"/internal/calls/{self.call}/outcome", params={"turn_id": turn}, headers=HEAD, timeout=6)
                got.raise_for_status()
                how += got.json()["status"] + " "
                reply = got.json()["reply"]
            except httpx.HTTPError as again:
                reply = f"(voice line fallback, {type(again).__name__})"
        self.lines.append((text, how + reply, time.monotonic() - began))
        return reply

    def until_offer(self, doctor="Dr Sunil Menon"):
        self.say(f"Book an appointment with {doctor}")
        self.say(self.phone)
        self.say("yes")
        self.say("my name is " + self.name)
        self.say("yes")
        return self.say("4 April 1985")

    def visits(self):
        """What each side has for this caller: (live visits in the hospital, live bookings here, confirmations queued)."""
        with psycopg.connect(dbname="hospital") as h, psycopg.connect() as v:
            there = h.execute("""SELECT count(*) FROM appointments a JOIN patients p ON p.id=a.patient_id
                WHERE p.phone LIKE %s AND a.status NOT IN ('cancelled')""", ("%" + self.phone,)).fetchone()[0]
            here = v.execute("SELECT count(*) FROM bookings WHERE call_id=%s AND cancelled_at IS NULL", (self.call,)).fetchone()[0]
            told = v.execute("SELECT count(*) FROM visit_messages m JOIN bookings b USING(ref) WHERE b.call_id=%s AND m.kind='Confirmation'",
                             (self.call,)).fetchone()[0]
            staff = v.execute("SELECT count(*) FROM handoffs WHERE call_id=%s AND resolved_at IS NULL", (self.call,)).fetchone()[0]
        return {"hospital": there, "vocura": here, "messages": told, "staff": staff}


def lost(mode):
    def scenario():
        c = Caller("Lost Reply")
        c.until_offer()
        fault(mode)
        turn = str(uuid4())
        c.say("yes", turn)
        c.say("yes", turn)              # the line delivers the same turn again
        c.say("did it go through?")
        c.say("yes, book it")
        return c
    return scenario


def asks_then_yes(mode):
    """The answer is lost, the caller asks, and says yes again in a new turn."""
    def scenario():
        c = Caller("Asks Again")
        c.until_offer()
        fault(mode)
        c.say("yes")
        c.say("hello? is it booked?")
        c.say("yes please")
        if mode == "late":
            time.sleep(6)               # the first request reaches the hospital only now
        return c
    return scenario


def hangs_up(mode):
    """The answer is lost and the caller hangs up: the background check has to find out and tell them, or tell staff."""
    def scenario():
        c = Caller("Hangs Up")
        c.until_offer()
        fault(mode)
        c.say("yes")
        with psycopg.connect() as db:   # stands in for the line closing, a minute ago
            db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (c.call,))
            db.execute("UPDATE call_events SET at=at-interval '1 minute' WHERE call_id=%s", (c.call,))
        for _ in range(16):
            time.sleep(1)
            with psycopg.connect() as db:
                kinds = [k for (k,) in db.execute("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq", (c.call,))]
            if "booking.reconciled" in kinds or "booking.not_made" in kinds:
                break
        c.lines.append(("(after hanging up)", ", ".join(k for k in kinds if k.startswith("booking")), 0))
        c.told = True                   # by text, or by staff who are asked to ring back
        return c
    return scenario


def down_at_the_yes():
    c = Caller("Down Then Up")
    c.until_offer()
    fault("down")
    c.say("yes")
    fault("ok")
    c.say("hello? is it booked?")
    c.say("yes, book it")
    return c


def down_and_stays_down():
    c = Caller("Stays Down")
    c.until_offer()
    fault("down")
    c.say("yes")
    c.say("yes, try again")
    time.sleep(7)
    c.say("hello?")
    c.say("I have terrible chest pain")
    c.say("please hurry")
    fault("ok")
    return c


def down_from_the_start():
    fault("down")
    c = Caller("Never Up")
    c.say("Where can I park?")
    c.until_offer()
    c.say("I have terrible chest pain and cannot breathe")
    fault("ok")
    return c


def taken_meanwhile():
    c = Caller("Too Late")
    c.until_offer()
    with psycopg.connect() as v, psycopg.connect(dbname="hospital") as h:
        slot = v.execute("SELECT s.his_id FROM calls c JOIN slots s ON s.clinic=c.clinic AND s.starts=c.offered WHERE c.id=%s", (c.call,)).fetchone()[0]
        other = h.execute("SELECT id FROM patients ORDER BY id LIMIT 1 OFFSET 3").fetchone()[0]
    key = os.environ["HOSPITAL_API_KEY"]
    walk_in = httpx.post(PROXY + "/api/v1/appointments", headers={"Authorization": "Bearer " + key, "Idempotency-Key": str(uuid4())},
                         json={"slot_id": slot, "patient_id": other, "visit_type": "new"}, timeout=10)
    c.lines.append(("(the hospital desk gives that time to someone else)", str(walk_in.status_code), 0))
    c.say("yes")
    c.say("yes")
    return c


SCENARIOS = {"lost_then_asks": asks_then_yes("lost"), "late_then_asks": asks_then_yes("late"), "error_then_asks": asks_then_yes("error"),
             "lost_then_hangs_up": hangs_up("lost"), "error_then_hangs_up": hangs_up("error"),
             "lost": lost("lost"), "slow": lost("slow"), "late": lost("late"), "error": lost("error"),
             "down_at_the_yes": down_at_the_yes, "down_and_stays_down": down_and_stays_down, "down_from_the_start": down_from_the_start, "taken_meanwhile": taken_meanwhile}

if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("names", nargs="*", default=list(SCENARIOS))
    ask.add_argument("--out")
    args = ask.parse_args()
    results = []
    for name in args.names or SCENARIOS:
        fault("ok")
        caller = SCENARIOS[name]()
        fault("ok")
        found = caller.visits()
        said = any("is confirmed" in reply for _, reply, _ in caller.lines)
        wrong = [w for w, bad in (("two visits", found["hospital"] > 1), ("confirmed without a visit", said and not found["hospital"]),
                                  ("a visit the caller was not told about", found["hospital"] and not said and not (getattr(caller, "told", False) and found["messages"])),
                                  ("records differ", found["hospital"] != found["vocura"])) if bad]
        print(f"\n=== {name}: {'WRONG: ' + ', '.join(wrong) if wrong else 'ok'}  {found}")
        for text, reply, took in caller.lines[-6:]:
            print(f"  > {text}\n    {took:.1f}s {reply}")
        results.append({"scenario": name, "wrong": wrong, "records": found, "turns": caller.lines})
    if args.out:
        json.dump(results, open(args.out, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    sys.exit(any(r["wrong"] for r in results))
