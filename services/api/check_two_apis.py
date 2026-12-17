"""Two API processes on one database: run `python check_two_apis.py` inside the API container.

Checks, against real processes and the real database (a disposable schema), with a stand-in model:
1. Only one process runs the background jobs, and the other takes over within seconds when it is stopped.
2. Callers split across both processes never get more lines than MAX_ACTIVE_CALLS between them.
3. A model that stops answering: screening turns go to staff at once, urgent words still escalate, and the breaker
   lets the model back in when it answers again.
Prints one JSON line per check and exits non-zero if any fails.
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import psycopg

from check_restart import Api

TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
failures = []


def report(name, ok, **facts):
    print(json.dumps({"check": name, "ok": ok, **facts}), flush=True)
    if not ok:
        failures.append(name)


def model_server():
    state = {"up": True}

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            if not state["up"]:
                self.send_response(503)
                self.end_headers()
                return
            time.sleep(0.2)
            body = json.dumps({"message": {"content": "0"}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, state


def metrics(api):
    return httpx.get(api.url + "/internal/metrics", headers=TOKEN, timeout=5).json()


def end(api, call):
    httpx.post(f"{api.url}/api/calls/{call['call']}/end", json={"secret": call["close_secret"]}, timeout=30)


def say(api, call, text):
    return httpx.post(api.url + "/internal/turn", headers=TOKEN, timeout=60,
                      json={"call_id": call, "turn_id": str(uuid4()), "text": text}).json()["reply"]


def main():
    schema = "two_" + uuid4().hex[:12]
    with psycopg.connect() as db:
        db.execute("CREATE SCHEMA " + schema)
    model, state = model_server()
    url = f"http://127.0.0.1:{model.server_address[1]}"
    apis = [Api(schema, url), Api(schema, url)]
    for api in apis:
        api.env.update(MAX_ACTIVE_CALLS="3", MAX_CALLS_PER_MINUTE="100", QUEUE_MAX="50", LEADER_RETRY_SECONDS="1",
                       LEADER_CHECK_SECONDS="1", CALLS_PER_DEVICE_PER_MINUTE="0", CALLS_PER_ADDRESS_PER_MINUTE="0",
                       MODEL_BREAKER_FAILURES="3", MODEL_BREAKER_SECONDS="3", URGENT_RESERVE_LINES="0")
    try:
        for api in apis:
            api.start()
        time.sleep(2)
        leaders = [metrics(api)["leader"] for api in apis]
        report("one process runs the background jobs", leaders.count(True) == 1, leaders=leaders)

        made = [httpx.post(apis[i % 2].url + "/api/calls", json={"language": "en-IN"}, timeout=30).json()
                for i in range(8)]
        waiting = [c for c in made if c.get("queued")]
        for call in made:
            if not call.get("queued"):
                end(apis[0], call)  # free the three lines at once: five waiting callers now race for them

        def ask(pair):
            index, call = pair
            return httpx.post(f"{apis[index % 2].url}/api/calls/{call['call']}/wait",
                              json={"secret": call["close_secret"]}, timeout=30).json()

        with ThreadPoolExecutor(16) as pool:
            for _ in range(4):
                answers = list(pool.map(ask, enumerate(waiting * 2)))
        admitted = {c["call"] for c in waiting} - {c["call"] for c, a in zip(waiting * 2, answers) if a.get("waiting")}
        with psycopg.connect(options="-c search_path=" + schema) as db:
            in_queue = db.execute("SELECT count(*) FROM call_queue WHERE state='admitted'").fetchone()[0]
        report("callers asking both processes at once get exactly the 3 free lines", len(waiting) == 5 and
               in_queue == 3 and len(admitted) == 3, queued=len(waiting), admitted=in_queue)
        for call in made:
            end(apis[0], call)

        leader = apis[leaders.index(True)]
        other = apis[1 - leaders.index(True)]
        started = time.monotonic()
        leader.stop()
        took = None
        while time.monotonic() - started < 15:
            if metrics(other)["leader"]:
                took = round(time.monotonic() - started, 2)
                break
            time.sleep(0.2)
        report("the other process takes over the jobs when the leader stops", took is not None, seconds=took)

        def fresh_turn(text):
            """A new call for each line: once a call is handed to staff, the receptionist stops answering on it."""
            call = httpx.post(other.url + "/api/calls", json={"language": "en-IN"}, timeout=30).json()
            began = time.monotonic()
            reply = say(other, call["call"], text)
            took = round(time.monotonic() - began, 2)
            end(other, call)
            return reply, took

        state["up"] = False
        outcomes = [fresh_turn(f"my relative has felt unwell since {word}") for word in ("amber", "birch", "cedar", "delta")]
        breaker = metrics(other)["model"]
        report("a model that is down: screening goes to staff, quickly, and the breaker opens",
               all("staff member" in r for r, _ in outcomes) and breaker["breaker"] == "open",
               seconds=[t for _, t in outcomes], breaker=breaker["breaker"], fast_failed=breaker["fast_failed"])
        urgent, took = fresh_turn("he has chest pain and cannot breathe")
        report("urgent words still escalate while the model is down", "staff member" in urgent or "112" in urgent,
               seconds=took, reply=urgent)
        state["up"] = True
        time.sleep(3.5)
        fresh_turn("my relative has felt unwell since ember")
        report("the breaker lets the model back in once it answers", metrics(other)["model"]["breaker"] == "closed",
               breaker=metrics(other)["model"]["breaker"])
    finally:
        for api in apis:
            if api.process and api.process.poll() is None:
                api.stop()
        model.shutdown()
        with psycopg.connect() as db:
            db.execute("DROP SCHEMA " + schema + " CASCADE")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
