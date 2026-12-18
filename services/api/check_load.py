"""Repeatable load test for whole calls: run `python check_load.py` inside the API container.

Starts a disposable `uvicorn main:app` on its own schema (check_restart.Api) and drives CALLERS simulated callers at
once. Each caller joins (waiting in line if every line is busy, as the browser page does), says four things, and hangs
up. The four turns cover the main paths:
    "hello"                                            the opening line (exact greeting, rules only)
    "my relative <name> has felt unwell since <word>"  the safety screen asks the model
    "where can <name> leave the car on visit <word>"   a hospital guide question (screen, then passage pick)
    "thank you"                                        rules only, no model
Every sentence that reaches the model is new, so nothing is answered from model memory.

The model is either a stand-in (default) that takes --model-delay seconds and serves --model-parallel requests at once,
like a CPU-only Ollama, or the real model at OLLAMA_URL (--real). Results of the two are never mixed: each run prints
which it used.

Printed per run (JSON): turn latency p50/p95/p99, turns per second, errors (non-200), how many turns were sent to staff
(a screen the model could not answer in time goes to staff), guide questions answered "could not verify" (the stand-in always answers "no passage",
so this count only means something with --real), time waited in line, the API process's CPU (% of one core) and peak memory,
and peak database connections from the API (total, and idle inside an open transaction for more than half a second:
a connection held while something outside the database is awaited). These are measured on this machine with
this database; they are not a capacity figure for any deployment.

--app-dir runs another copy of the API code (for example the previous commit, exported with `git archive`), so a change
can be measured before and after on the same machine.
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import psycopg

import check_restart
from check_restart import Api

TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
NAMES = "Asha Ravi Meena Arjun Kavya Rohan Isha Varun Neha Amit Sneha Rahul Pooja Vikram Anil Divya Kiran Suresh".split()
WORDS = "amber birch cedar delta ember fable garnet harbor indigo jasper kestrel lumen marble nectar onyx pebble".split()
APP = "vocura-load"


def stand_in(delay, parallel):
    gate = threading.BoundedSemaphore(parallel)
    seen = {"requests": 0}

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
            if request.get("messages"):
                seen["requests"] += 1
                with gate:  # like Ollama on a CPU: `parallel` requests at a time, the rest wait inside the model host
                    time.sleep(delay)
            content = '{"intent":"other"}' if request.get("format") == "json" else "0"
            body = json.dumps({"message": {"content": content}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass  # the API gave up waiting (its own timeout); nothing to answer

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


class Sampler(threading.Thread):
    """Every half second: the API process's CPU time and memory (/proc), and its database connections."""

    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.stop, self.samples = pid, threading.Event(), []

    def cpu_rss(self):
        fields = open(f"/proc/{self.pid}/stat").read().rsplit(")", 1)[1].split()
        rss = int(open(f"/proc/{self.pid}/statm").read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), rss / 2**20

    def run(self):
        with psycopg.connect(autocommit=True) as db:
            while not self.stop.is_set():
                total, idle_tx = db.execute("""SELECT count(*), count(*) FILTER (WHERE state LIKE 'idle in transaction%%'
                        AND now() - state_change > interval '500 milliseconds')
                    FROM pg_stat_activity WHERE application_name = %s""", (APP,)).fetchone()
                cpu, rss = self.cpu_rss()
                self.samples.append((time.monotonic(), cpu, rss, total, idle_tx))
                self.stop.wait(0.5)


def pct(values, share):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(share * len(values)))], 3) if values else None


def caller(api, index, round_word, poll):
    name = NAMES[index % len(NAMES)] + str(index)
    turns, waited, queued = [], 0.0, False
    made = httpx.post(api.url + "/api/calls", json={"language": "en-IN"}, timeout=30)
    if made.status_code != 200:
        return {"join": made.status_code, "turns": [], "waited": 0, "queued": False}
    call = made.json()
    began = time.monotonic()
    while call.get("queued") and "token" not in call:
        queued = True
        time.sleep(poll)
        answer = httpx.post(f"{api.url}/api/calls/{call['call']}/wait", json={"secret": call["close_secret"]},
                            timeout=30).json()
        if answer.get("admitted") and answer.get("token"):
            break
        if answer.get("ended") or time.monotonic() - began > 180:
            return {"join": "left line", "turns": [], "waited": time.monotonic() - began, "queued": True}
    waited = time.monotonic() - began if queued else 0.0
    for kind, text in (("hello", "hello"), ("screen", f"my relative {name} has felt unwell since {round_word}"),
                       ("guide", f"where can {name} leave the car on visit {round_word}"), ("thanks", "thank you")):
        started = time.monotonic()
        response = httpx.post(api.url + "/internal/turn", headers=TOKEN, timeout=120,
                              json={"call_id": call["call"], "turn_id": str(uuid4()), "text": text})
        reply = response.json().get("reply", "") if response.status_code == 200 else ""
        turns.append({"kind": kind, "s": time.monotonic() - started, "status": response.status_code,
                      "unverified": "could not verify" in reply})
    httpx.post(f"{api.url}/api/calls/{call['call']}/end", json={"secret": call["close_secret"]}, timeout=30).raise_for_status()
    return {"call": call["call"], "join": 200, "turns": turns, "waited": waited, "queued": queued}


def run(api, callers, round_no, poll):
    sampler = Sampler(api.process.pid)
    sampler.start()
    began = time.monotonic()
    with ThreadPoolExecutor(callers) as pool:
        results = list(pool.map(lambda i: caller(api, i, WORDS[round_no % len(WORDS)] + str(round_no), poll),
                                range(callers)))
    wall = time.monotonic() - began
    time.sleep(0.6)
    sampler.stop.set()
    sampler.join()
    turns = [t for r in results for t in r["turns"]]
    times = [t["s"] for t in turns]
    first, last = sampler.samples[0], sampler.samples[-1]
    ids = [r["call"] for r in results if r["join"] == 200]
    with psycopg.connect(options="-c search_path=" + api.schema) as db:
        handoffs, unavailable = db.execute("""SELECT count(*),
            count(*) FILTER (WHERE reason='Safety screening unavailable')
            FROM handoffs WHERE call_id=ANY(%s::uuid[])""", (ids,)).fetchone()
    return {
        "staff_total": handoffs, "screening_unavailable": unavailable,
        "callers": callers, "turns": len(turns), "wall_s": round(wall, 2),
        "turns_per_s": round(len(turns) / wall, 2) if wall else None,
        "errors": sum(1 for t in turns if t["status"] != 200) + sum(1 for r in results if r["join"] != 200),
        "refused_or_left_line": [r["join"] for r in results if r["join"] != 200],
        "turn_p50_s": pct(times, .5), "turn_p95_s": pct(times, .95), "turn_p99_s": pct(times, .99),
        **{f"{kind}_p95_s": pct([t["s"] for t in turns if t["kind"] == kind], .95)
           for kind in ("hello", "screen", "guide", "thanks")},
        "turns_sent_to_staff": handoffs,  # these calls cannot resume once handed off
        "guide_answers_unverified": sum(1 for t in turns if t["unverified"]),
        "queued_callers": sum(1 for r in results if r["queued"]),
        "line_wait_p50_s": pct([r["waited"] for r in results if r["queued"]], .5),
        "line_wait_p95_s": pct([r["waited"] for r in results if r["queued"]], .95),
        "api_cpu_pct_of_one_core": round(100 * (last[1] - first[1]) / max(0.001, last[0] - first[0]), 1),
        "api_peak_rss_mb": round(max(s[2] for s in sampler.samples), 1),
        "db_connections_peak": max(s[3] for s in sampler.samples),
        "db_held_idle_in_transaction_peak": max(s[4] for s in sampler.samples),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--callers", default="1,5,10,20")
    parser.add_argument("--real", action="store_true", help="use the real model at OLLAMA_URL")
    parser.add_argument("--model-delay", type=float, default=1.0)
    parser.add_argument("--model-parallel", type=int, default=1)
    parser.add_argument("--lines", type=int, default=12, help="MAX_ACTIVE_CALLS for the run")
    parser.add_argument("--poll", type=float, default=1.0, help="seconds between a waiting caller's asks")
    parser.add_argument("--app-dir", default=None, help="run this copy of the API code instead")
    args = parser.parse_args()
    if args.app_dir:
        check_restart.HERE = args.app_dir
    schema = "load_" + uuid4().hex[:12]
    with psycopg.connect() as db:
        db.execute("CREATE SCHEMA " + schema)
    model, seen = (None, {"requests": "not counted"}) if args.real else stand_in(args.model_delay, args.model_parallel)
    api = Api(schema, os.environ["OLLAMA_URL"] if args.real else f"http://127.0.0.1:{model.server_address[1]}")
    api.schema = schema
    api.env.update(PGAPPNAME=APP, MAX_ACTIVE_CALLS=str(args.lines), MAX_CALLS_PER_MINUTE="1000", QUEUE_MAX="200",
                   CALLS_PER_DEVICE_PER_MINUTE="0", CALLS_PER_ADDRESS_PER_MINUTE="0", LEADER_RETRY_SECONDS="3600")
    try:
        api.start()
        print(json.dumps({"model": "real " + os.environ.get("OLLAMA_URL", "") if args.real else
                          f"stand-in, {args.model_delay}s a request, {args.model_parallel} at a time",
                          "code": args.app_dir or "this checkout", "lines": args.lines,
                          "model_concurrency": os.environ.get("MODEL_CONCURRENCY", "2 (default)")}), flush=True)
        for number, size in enumerate(int(s) for s in args.callers.split(",")):
            print(json.dumps(run(api, size, number, args.poll)), flush=True)
        try:
            metrics = httpx.get(api.url + "/internal/metrics", headers=TOKEN, timeout=5)
            if metrics.status_code == 200:
                print(json.dumps({"api_metrics_after": metrics.json()["model"], "stand_in_requests": seen["requests"]}))
        except httpx.HTTPError:
            pass
    finally:
        api.stop()
        if model:
            model.shutdown()
        with psycopg.connect() as db:
            db.execute("DROP SCHEMA " + schema + " CASCADE")


if __name__ == "__main__":
    sys.exit(main())
