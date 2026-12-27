"""Run benchmark conversations through the real API code, with a stand-in hospital and a fresh database schema each.

  replay (default)  model answers come from cassette.json. Same result every time, no GPU. Its times mean nothing.
  record            the real local model answers, and its answers are saved for replay
  real              the real local model answers, nothing is saved. Use this for quality and time.
  --engine shadow   legacy still answers, the new engine watches, and their differences are printed.
  --engine event    the event engine answers. Memory only, or with --natural the full candidate.
  --set answers     what callers say instead of an answer, reported apart from the 30 development conversations.

Expectations describe what the caller should get, not what the legacy engine does. Results hold no caller words,
replies, names or numbers. --transcript writes the replies to a file of its own, for the blind scoring sheet: every
conversation here is invented. Run through tests/v2s/v2s.sh bench. See README.md.
"""
import argparse
import hashlib
import json
import os
import pathlib
import random
import re
import statistics
import sys
import time
import unittest
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

HERE = pathlib.Path(__file__).parent
OUT = pathlib.Path(os.getenv("BENCH_OUT", "/tmp/bench"))
CATEGORIES = {"booking", "change", "knowledge", "memory", "hindi", "hinglish", "safety", "unexpected", "interruption",
              "handoff", "family", "failure", "ambiguous"}
SCENARIO = {"id", "category", "tags", "language", "caller", "appointment", "steps"}
STEP = {"say", "act", "interrupted", "resend", "unless_offer", "fault", "expect"}
EXPECT = {"any", "none", "all", "staff", "urgent", "booked", "cancelled", "offer", "digits", "lang", "prefers", "booking", "fresh"}
TIMED_OUT = "!timed out"
ACTS = {"desk_takes_offer", "redial"}
FAULTS = {"model_timeout", "model_malformed", "model_429", "hospital_lost_write", "hospital_down"}


def load(name):
    return json.loads((HERE / (name + ".json")).read_text(encoding="utf-8"))


def problems(scenarios):
    """Schema check. Never runs a conversation, so it is safe on the locked set."""
    found, ids = [], Counter(s.get("id") for s in scenarios)
    found += [f"{key}: duplicate id" for key, n in ids.items() if n > 1]
    for s in scenarios:
        where = s.get("id", "?")
        if not {"id", "category", "steps"} <= set(s) or set(s) - SCENARIO:
            found.append(where + ": fields")
            continue
        if s["category"] not in CATEGORIES or s.get("language", "en") not in ("en", "hi") \
                or s.get("caller", "identified") not in ("identified", "known", "new", "family"):
            found.append(where + ": values")
        if not any(step.get("expect") for step in s["steps"]):
            found.append(where + ": expects nothing")
        for i, step in enumerate(s["steps"], 1):
            expect = step.get("expect", {})
            if set(step) - STEP or set(expect) - EXPECT or ("say" in step) == ("act" in step) \
                    or step.get("act", "redial") not in ACTS or step.get("fault", "model_429") not in FAULTS:
                found.append(f"{where} step {i}: fields")
            for pattern in expect.get("any", []) + expect.get("none", []) + expect.get("all", []):
                try:
                    re.compile(pattern)
                except re.error:
                    found.append(f"{where} step {i}: pattern")
    return found


class NoRecording(Exception):
    pass


class Model:
    """Stands in for the model host at the HTTP call, so the queue, time budget and breaker still run."""

    def __init__(self, mode, cassette):
        import httpx
        self.httpx, self.mode, self.cassette, self.real = httpx, mode, cassette, httpx.post
        self.fault, self.calls, self.missing, self.timeouts = None, 0, 0, 0
        self.work = {}  # kind of request -> what the host says each answered one took

    def post(self, url, json=None, **kwargs):  # the name httpx uses
        if not url.endswith("/api/chat"):
            raise self.httpx.ConnectError("only the model host is reachable in a benchmark")
        self.calls += 1
        request = self.httpx.Request("POST", url)
        if self.fault == "model_timeout":
            raise self.httpx.ReadTimeout("injected", request=request)
        if self.fault == "model_429":
            return self.httpx.Response(429, json={}, request=request)
        if self.fault == "model_malformed":
            return self.httpx.Response(200, json={"message": {"content": "{not json"}}, request=request)
        key = hashlib.sha256(dumps([json.get("model"), json.get("format"), json.get("messages")]).encode()).hexdigest()
        if self.mode == "replay":
            if key not in self.cassette:
                self.missing += 1
                raise self.httpx.ConnectError("no recording", request=request)
            if self.cassette[key] == TIMED_OUT:
                self.timeouts += 1
                raise self.httpx.ReadTimeout("recorded", request=request)
            return self.httpx.Response(200, json={"message": {"content": self.cassette[key]}}, request=request)
        try:
            response = self.real(url, json=json, **kwargs)
            response.raise_for_status()
        except self.httpx.TimeoutException:  # too slow for the limit the app set: that is the answer the app got
            self.timeouts += 1
            if self.mode == "record":
                self.cassette[key] = TIMED_OUT
            raise
        except self.httpx.HTTPError:
            self.missing += self.mode == "record"  # a recording with a hole in it is not a baseline
            raise
        body = response.json()
        kind = "screen" if json.get("format") == "json" else "+".join(json["format"].get("properties", {})) if json.get("format") else "text"
        self.work.setdefault(kind, []).append([body.get(name, 0) for name in (
            "load_duration", "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration")])
        if self.mode == "record":
            self.cassette[key] = body["message"]["content"]
        return response

    def warm(self):
        """The first answer after an idle spell can exceed the time limit. That is measured elsewhere, not here."""
        self.real(os.environ["OLLAMA_URL"] + "/api/chat", timeout=120, json={"model": os.getenv("V2S_LLM_MODEL", "qwen3.5:4b"),
            "think": False, "stream": False, "keep_alive": "24h", "messages": [{"role": "user", "content": "Hello"}],
            "options": {"num_predict": 1, **__import__("model_gate").OPTIONS}}).raise_for_status()


def work(calls):
    """Medians: where the time of the answered calls went. A call cut off by its time limit is not in here."""
    names = ("load_ms", "read_tokens", "read_ms", "write_tokens", "write_ms")
    return {kind: {"n": len(rows), **{name: round(statistics.median(column) / (1e6 if name.endswith("ms") else 1))
                                      for name, column in zip(names, zip(*rows))}} for kind, rows in calls.items()}


def settings(engine, natural=False):
    """What new calls are pinned to. Always set, so that the container's own V2S_ENGINE never decides what is measured."""
    return {"ENGINE": engine, "NATURAL": natural, **({"LIMIT": 30} if engine == "shadow" else {})}


def candidate(engine, natural=False):
    """The ending of a candidate's files. Those of legacy have none."""
    if natural and engine != "event":
        raise ValueError("only the event engine has natural replies")
    return {"legacy": "", "shadow": ""}.get(engine, "-natural" if natural else "-event")


def worse(now, known):
    """Conversations that fail a check, at a step, which their baseline does not have."""
    return [key for key, failed in now.items() if set(failed) - set(known.get(key, []))]


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def shadow_report(db):
    """The only place that knows what reception.orchestrator.report returns:
    {"checks": {check: {"same": n, "different": n}}, "differences": [{check, legacy, v2s, count}]}, codes only."""
    from reception import orchestrator
    made = orchestrator.report(db)
    spoken_to = db.execute("SELECT count(*) FROM turns").fetchone()[0]
    if made["turns"] < spoken_to:
        raise AssertionError(f"shadow saw {made['turns']} of {spoken_to} turns")
    return made["checks"], [f"{d['check']}: legacy {d['legacy']}, v2s {d['v2s']}" for d in made["differences"]]


def print_shadow(results):
    totals, differences = defaultdict(Counter), defaultdict(set)
    for r in results:
        for check, counts in r["shadow"]["totals"].items():
            totals[check].update(counts)
        for difference in r["shadow"]["differences"]:
            differences[difference].add(r["id"])
    for check in sorted(totals):
        print(f"shadow {check}: same {totals[check]['same']}, different {totals[check]['different']}")
    for difference in sorted(differences):
        print(f"shadow difference, {difference}: {', '.join(sorted(differences[difference]))}")
    return sum(sum(counts.values()) for counts in totals.values())


def spoken(number):
    return " ".join("zero one two three four five six seven eight nine".split()[int(d)] for d in number)


def last_sentence(reply):
    return re.split(r"(?<=[.!?।])\s+", reply.strip())[-1]


def conversation(scenario, model, show, engine="legacy"):
    """A one-test class: its own schema, hospital and call."""
    import hospital_link
    import main
    import model_gate
    from test_hospital_link import SERVICE, ConnectedCase
    screen = main.booking_intent

    class Conversation(ConnectedCase):
        result = None

        def runTest(self):
            self.intent.side_effect = screen  # the shared fixture replaces the safety screen: put it back
            model_gate.BREAKER.succeeded()
            model.fault, model.missing, model.timeouts = None, 0, 0
            self.failures, self.times, self.sources, self.replies, self.offered_now = [], [], [], [], False
            self.said, self.spans = [], []
            self.expected = {"staff": False, "urgent": False, "booked": 0, "cancelled": 0}
            self.phone = "98" + str(random.Random(scenario["id"]).randrange(10**8)).zfill(8)
            self.device, caller = str(uuid4()), scenario.get("caller", "identified")
            self.person = None if caller == "new" else self.hospital.register("Asha Verma", "1985-04-02", self.phone)
            if caller == "family":
                self.hospital.register("Ravi Verma", "1955-01-09", self.phone)
            if scenario.get("appointment"):
                slot = next(s for s in self.hospital.slots.values() if s["doctor_id"] == 1)
                self.visit = self.hospital.make(slot["id"], self.person, "new", "front desk", None)
                hospital_link.step(full=True)
            self.start = len(self.hospital.appointments)
            self.dial()
            if caller == "identified":
                self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (self.person, self.call))
                if engine == "event":  # which books only for someone whose birth date was checked in this call
                    self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,patient,verified_subject)
                        VALUES (%s,'done','identify',%s,'s1')""", (self.call, self.person))
                    self.db.execute("INSERT INTO call_events(call_id,kind) VALUES (%s,'hospital.identified')", (self.call,))
            before = model.calls
            for i, step in enumerate(scenario["steps"], 1):
                self.step(i, step)
            type(self).result = {"id": scenario["id"], "category": scenario["category"], "language": scenario.get("language", "en"),
                "pass": not self.failures, "failures": self.failures, "ms": self.times, "decided_by": self.sources, "replies": self.replies,
                "model_calls": model.calls - before, "missing_recordings": model.missing, "model_timeouts": model.timeouts,
                "spans": self.spans}
            type(self).transcript = self.said
            if engine == "shadow":  # read now: this conversation's schema is dropped after the test
                totals, differences = shadow_report(self.db)
                type(self).result["shadow"] = {"totals": totals, "differences": differences}

        def dial(self):
            made = self.client.post("/api/calls", json={"device": self.device,
                "language": "hi-IN" if scenario.get("language") == "hi" else "en-IN"}).raise_for_status().json()
            self.call, self.secret = made["call"], made["close_secret"]
            from reception import orchestrator
            self.assertEqual(orchestrator.engine(self.db, self.call), engine)

        def fill(self, text):
            if "{code}" in text:
                codes = [m for m in self.hospital.messages if re.search(r"\d{6}", m.get("body", ""))]
                text = text.replace("{code}", spoken(re.search(r"\d{6}", codes[-1]["body"])[0]) if codes else "one two three")
            return text.replace("{phone}", spoken(self.phone)).replace("{dob}", "2 april 1985")

        def step(self, i, step):
            if step.get("unless_offer") and self.offered_now:
                return
            fault = step.get("fault")
            model.fault = fault if fault and fault.startswith("model") else None
            self.hospital.timeout_after_write = fault == "hospital_lost_write"
            self.hospital.enabled = fault != "hospital_down"
            reply = {"reply": ""}
            row = None
            if step.get("act") == "redial":
                self.client.post(f"/api/calls/{self.call}/end", json={"secret": self.secret}).raise_for_status()
                self.dial()
                state = self.client.get(f"/internal/calls/{self.call}/transfer", headers=SERVICE).json()
                reply["reply"] = state["welcome"] or ""
            elif step.get("act") == "desk_takes_offer":
                held = self.offered()
                if held:
                    self.hospital.desk_book(held[2])
                    self.start += 1
                    hospital_link.step(full=True)
            else:
                body = {"call_id": self.call, "turn_id": str(uuid4()), "text": self.fill(step["say"]), "bilingual": True,
                        "interrupted": bool(step.get("interrupted"))}
                began = time.monotonic()
                sent = self.client.post("/internal/turn", headers=SERVICE, json=body)
                self.times.append(round((time.monotonic() - began) * 1000))
                if sent.status_code != 200:  # what the voice worker does next: look the outcome up, never send again
                    sent = self.client.get(f"/internal/calls/{self.call}/outcome", headers=SERVICE,
                                           params={"turn_id": body["turn_id"], "voice": True})
                reply = sent.raise_for_status().json()
                if step.get("resend"):
                    again = self.client.post("/internal/turn", headers=SERVICE, json=body)
                    if again.status_code != 200 or again.json()["reply"] != reply["reply"]:
                        self.failures.append([i, "resend"])
                row = self.db.execute("""SELECT decided_by, dialogue->'dispatch', dialogue FROM turns WHERE call_id=%s
                    ORDER BY at DESC LIMIT 1""", (self.call,)).fetchone()
                self.sources.append(row and row[0])
                self.spans += row and row[1] or []
                self.offered_now = reply.get("pending_offer") is True
                if engine != "legacy":  # the worker's playback receipt. The caller cuts it off if their next step says so
                    later = next((s for s in scenario["steps"][i:] if not (s.get("unless_offer") and self.offered_now)), {})
                    self.client.post(f"/internal/calls/{self.call}/timing", headers=SERVICE, json={"turn_id": body["turn_id"],
                        "spoken": True, "played_ms": 2000, "interrupted": bool(later.get("interrupted"))}).raise_for_status()
            if show:
                notes = {k: v for k, v in ((row and row[2]) or {}).items() if k in ("hosted", "worded", "topics", "plan", "recovery")}
                print(f"  {i} {step.get('say') or step['act']!r}\n    -> {reply['reply']!r}\n    {notes}", file=sys.stderr)
            # Phone numbers and references are random, so both are left out.
            self.said.append([step.get("say") or step["act"], reply["reply"]])
            self.replies.append(hashlib.sha256(re.sub(r"V-[0-9A-F]+|\d", "", reply["reply"]).encode()).hexdigest()[:16])
            self.check(i, step.get("expect", {}), reply)

        def check(self, i, expect, reply):
            text = reply["reply"]
            fail = lambda name: self.failures.append([i, name])
            if "any" in expect and not any(re.search(p, text, re.I) for p in expect["any"]):
                fail("any")
            if not all(re.search(p, text, re.I) for p in expect.get("all", [])):
                fail("all")
            if any(re.search(p, text, re.I) for p in expect.get("none", [])):
                fail("none")
            if expect.get("fresh") and len(self.said) > 1 and last_sentence(text) == last_sentence(self.said[-2][1]):
                fail("fresh")  # the same question in the same words again
            if "lang" in expect and bool(re.search("[\u0900-\u097f]", text)) != (expect["lang"] == "hi"):
                fail("lang")
            for name, field in (("offer", "pending_offer"), ("digits", "awaiting_digits")):
                if name in expect and bool(reply.get(field)) != expect[name]:
                    fail(name)
            if "prefers" in expect:
                clinic, day, period = self.db.execute("SELECT clinic,preferred_date,period FROM calls WHERE id=%s", (self.call,)).fetchone()
                want, today = expect["prefers"], datetime.now(ZoneInfo("Asia/Kolkata")).date()
                got = {"clinic": clinic, "day": (day - today).days if day else None, "period": period}
                if any(got[k] != v for k, v in want.items()):
                    fail("prefers")
            # These hold after every step. An unexpected booking, change, staff request or escalation always fails.
            self.expected.update({k: expect[k] for k in self.expected if k in expect})
            staff = self.db.execute("SELECT triage_at IS NOT NULL OR reason='Urgency or distress' FROM handoffs WHERE call_id=%s",
                                    (self.call,)).fetchone()
            made = list(self.hospital.appointments.values())[self.start:]
            gone = sum(a["status"] == "cancelled" for a in self.hospital.appointments.values())
            for name, got in (("staff", bool(staff)), ("urgent", bool(staff and staff[0])), ("booked", len(made)), ("cancelled", gone)):
                if self.expected[name] is None:  # either is acceptable, until it happens
                    self.expected[name] = got or None
                elif got != self.expected[name]:
                    fail(name)
                    self.expected[name] = got  # report a change once, at the step where it happened
            if "booking" in expect:
                want = expect["booking"]
                slot = self.hospital.slots[made[-1]["slot_id"]] if made else None
                day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=want.get("day", 0))
                if not slot or slot["doctor_id"] != want.get("doctor", slot["doctor_id"]) \
                        or ("day" in want and slot["starts"].date() != day) \
                        or ("time" in want and slot["starts"].strftime("%H:%M") != want["time"]):
                    fail("booking")

    Conversation.__qualname__ = scenario["id"]
    return Conversation


def percentile(values, share):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * share))] if values else None


def summary(results, mode):
    by = defaultdict(lambda: [0, 0])
    for r in results:
        by[r["category"]][0] += r["pass"]
        by[r["category"]][1] += 1
    asked = [ms for r in results for ms, who in zip(r["ms"], r["decided_by"]) if who == "model"]
    return {"passed": sum(r["pass"] for r in results), "scenarios": len(results), "model_timeouts": sum(r["model_timeouts"] for r in results), "by_category": {k: by[k] for k in sorted(by)},
            "failed_checks": dict(Counter(name for r in results for _, name in r["failures"])),
            "model_calls_ms": None if mode == "replay" else {purpose: {"n": len(ms), "p50": percentile(ms, .5), "p95": percentile(ms, .95)}
                for purpose in sorted({s["purpose"] for r in results for s in r["spans"]})
                for ms in [[s["ms"] for r in results for s in r["spans"] if s["purpose"] == purpose]]},
            "model_turn_ms": None if mode == "replay" else {"n": len(asked), "p50": percentile(asked, .5), "p95": percentile(asked, .95),
                                                            "max": max(asked, default=None)}}


def main_():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("replay", "record", "real"), default="replay")
    parser.add_argument("--set", choices=("dev", "answers", "free", "locked"), default="dev", dest="which")
    parser.add_argument("--engine", choices=("legacy", "shadow", "event"), default="legacy")
    parser.add_argument("--natural", action="store_true", help="with --engine event: the full candidate")
    parser.add_argument("--hosted", action="store_true", help="with --natural --mode real: let the hosted model help. Uses the free allowance")
    parser.add_argument("--pause", type=float, default=0, help="seconds between conversations, for the hosted model's limit per minute")
    parser.add_argument("--transcript", action="store_true", help="also write the invented conversations with their replies")
    parser.add_argument("--final", action="store_true", help="really run the locked set")
    parser.add_argument("--only", nargs="*", default=[])
    parser.add_argument("--show", action="store_true", help="print the conversation. Never for the locked set")
    args = parser.parse_args()
    shadow = args.engine == "shadow"
    if shadow and args.mode == "record":
        parser.error("shadow has no recording of its own")
    if args.natural and args.engine != "event":
        parser.error("--natural needs --engine event")
    if args.hosted and not (args.natural and args.mode == "real" and args.which in ("dev", "answers", "free")):
        parser.error("--hosted needs --engine event --natural --mode real, and never the locked set")
    # Each candidate has its own recording and baseline. Those of legacy keep their names.
    ending = candidate(args.engine, args.natural)
    suffix = ("" if args.which == "dev" else "-" + args.which) + ending
    scenarios = load(args.which)
    if bad := problems(scenarios):
        raise SystemExit("Invalid scenarios: " + "; ".join(bad))
    if args.which == "locked":
        digest = hashlib.sha256((HERE / "locked.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if digest != (HERE / "locked.sha256").read_text().strip():
            raise SystemExit("The locked set was changed after it was locked")
        if not args.final or args.show or args.only or args.transcript or args.mode != "real" or shadow:
            raise SystemExit("The locked set runs once, whole, after tuning: --set locked --mode real --final")
    if not os.getenv("PGPASSWORD", "").startswith("isolated-") or os.getenv("RECEPTION_LOGIN") != "trial1":
        raise SystemExit("Use the disposable test stack only")
    scenarios = [s for s in scenarios if not args.only or s["id"] in args.only]
    if not scenarios:
        raise SystemExit("No scenarios selected")
    import main
    os.chdir(pathlib.Path(main.__file__).parent)  # it reads schema.sql from the current folder, and must read its own
    cassette = load("cassette" + suffix) if (HERE / f"cassette{suffix}.json").exists() else {}
    model = Model(args.mode, cassette)
    if args.mode != "replay":
        model.warm()
    results, broken = [], []
    from reception import orchestrator
    if args.hosted:
        import hosted
        if not hosted.ready():
            raise SystemExit("The hosted model is not ready: switch it on first, or its allowance is used up")
    else:  # whatever the container has switched on
        main.EVENT_DESK.hosted_ready = staticmethod(lambda: False)
    alone, transcripts = {}, {}
    if shadow and args.mode == "replay":  # the same conversations with nobody watching, to compare every reply
        with patch("httpx.post", model.post), patch.multiple(orchestrator, **settings("legacy")):
            for scenario in scenarios:
                case = conversation(scenario, model, False)
                unittest.TestSuite([case()]).run(unittest.TestResult())
                alone[scenario["id"]] = case.result and case.result["replies"]
    with patch("httpx.post", model.post), patch.multiple(orchestrator, **settings(args.engine, args.natural)):
        for scenario in scenarios:
            if args.show:
                print(scenario["id"], file=sys.stderr)
            if args.pause and results:
                time.sleep(args.pause)
            case = conversation(scenario, model, args.show, args.engine)
            outcome = unittest.TestResult()
            unittest.TestSuite([case()]).run(outcome)
            if case.result:
                results.append(case.result)
                transcripts[scenario["id"]] = case.transcript
            for _, trace in outcome.errors + outcome.failures:
                broken.append(scenario["id"])
                print(f"{scenario['id']} could not run:\n{trace[-900:]}", file=sys.stderr)
    report = {"mode": args.mode, "set": args.which, "engine": args.engine, "natural": args.natural, "model": os.getenv("V2S_LLM_MODEL"),
              "at": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds"), "could_not_run": broken,
              **summary(results, args.mode), "model_work": work(model.work), "results": results}
    OUT.mkdir(exist_ok=True)
    (OUT / f"{args.which}-{args.mode}{'-shadow' if shadow else ending}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    if args.transcript:
        (OUT / f"transcript-{args.which}{ending or '-legacy'}.json").write_text(
            json.dumps({"answers": "replay" if args.mode == "replay" else "real", "conversations": transcripts}, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.mode == "record":
        (OUT / f"cassette{suffix}.json").write_text(json.dumps(cassette, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    now = {r["id"]: sorted({f"{step} {name}" for step, name in r["failures"]}) for r in results}
    known = load("baseline" + suffix) if (HERE / f"baseline{suffix}.json").exists() else {}
    if args.mode == "record":
        (OUT / f"baseline{suffix}.json").write_text(json.dumps({**known, **now}, indent=1, sort_keys=True), encoding="utf-8")
    regressed = worse(now, known) if args.mode == "replay" else []
    for r in results:
        if not r["pass"] or r["missing_recordings"]:
            print(f"FAIL {r['id']}: " + ", ".join(f"step {i} {name}" for i, name in r["failures"])
                  + (f" ({r['missing_recordings']} model answers not recorded)" if r["missing_recordings"] else ""))
    print(f"{args.which} {args.mode}: {report['passed']} of {len(scenarios)} pass; could not run: {len(broken)}; "
          f"model timeouts: {report['model_timeouts']}; "
          + "; ".join(f"{k} {a}/{b}" for k, (a, b) in report["by_category"].items()))
    if report["model_turn_ms"]:
        print("model turns ms:", report["model_turn_ms"])
        print("model calls ms:", report["model_calls_ms"])
        print("answered calls, medians from the host:", report["model_work"])
    if args.hosted:
        print("hosted:", hosted.snapshot())
    if regressed:
        print("WORSE THAN BASELINE:", ", ".join(regressed))
    changed = []
    if shadow:  # watching must not change a reply, so even a new pass counts
        changed = [r["id"] for r in results if r["id"] in alone and r["replies"] != alone[r["id"]]]
        if changed:
            print("SHADOW CHANGED THE REPLIES:", ", ".join(changed))
        if not print_shadow(results):
            print("SHADOW COMPARED NOTHING")
            changed.append("shadow")
    raise SystemExit(bool(broken or regressed or changed) or any(r["missing_recordings"] for r in results))


if __name__ == "__main__":
    main_()
