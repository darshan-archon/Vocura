"""How caller turns behave when many arrive at once: run `python check_concurrency.py` inside the API container.

Starts a separate `uvicorn main:app` on a disposable schema, with OLLAMA_URL pointing at a stand-in model that takes
exactly MODEL_DELAY seconds (default 1.0) to answer. For each crowd size it opens that many calls, then sends one turn
on every call at the same moment, with words that need the model. It prints, per crowd size, the slowest and median
turn and the total time. If turns ran side by side, the total stays near MODEL_DELAY; if they wait for each other,
it grows with the crowd. The model's own limit (MODEL_CONCURRENCY) is set high so that only Vocura's own waiting is
measured; pass --gate to keep the real limit instead. Use --real for the actual configured model.
The historical screening workload repeats 25 names. Use --unique for distinct synthetic inputs.
--lines exercises the waiting line and ends each ordinary call after one turn. Rate and queue-size limits
are relaxed in this disposable schema. An optional urgent probe uses an extra line.
--reserve-probe also tests the urgent control from the back of a full waiting line.

This measures this machine and this database only. It is not a capacity figure for any deployment."""
import argparse
import json
import os
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import psycopg

from check_restart import Api

DELAY = float(os.environ.get("MODEL_DELAY", "1.0"))
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
NAMES = "Asha Ravi Meena Arjun Kavya Rohan Isha Varun Neha Amit Sneha Rahul Pooja Vikram Anil Divya Kiran Suresh Lata Gopal Usha Ramesh Sunita Manoj Rekha".split()


class SlowModel(BaseHTTPRequestHandler):
    started = threading.Event()

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if request.get("messages"):
            self.started.set()
            time.sleep(DELAY)
        content = '{"intent":"other"}' if request.get("format") == "json" else "0"
        body = json.dumps({"message": {"content": content}}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The API stopped waiting when the turn expired. Its busy and
            # screening_unavailable counts below still include this outcome.
            return

    def log_message(self, *args):
        pass


def crowd(api, size, round_no, probe=False):
    def admit():
        return api_post(api, "/api/calls", {"language": "en-IN"})

    urgent = admit()["call"] if probe else None
    admissions = [admit() for _ in range(size)]
    calls = [item["call"] for item in admissions]
    reserve = admit() if api.reserve else None
    if reserve and not reserve.get("queued"):
        raise AssertionError("The reserve probe must start in the waiting line")
    waits = [0.0] * size
    SlowModel.started.clear()
    start = threading.Barrier(size)

    def phrase(index):
        name = NAMES[(index + round_no * 7) % len(NAMES)]
        if api.unique:
            name += chr(97 + index // len(NAMES))
        if api.kind == "guide":
            return f"where can {name} leave the car on visit {NAMES[round_no]}"
        if api.kind == "admin":
            return f"could {name} arrange a return visit for a relative later in {NAMES[round_no]}"
        if api.kind == "routine":
            return ("hello", "book an appointment", "where is the parking", "thank you",
                    "how do i book an appointment", "is there parking", "नमस्ते",
                    "mujhe appointment chahiye", "can i book a checkup", "hi")[index % 10]
        return f"my relative {name} has felt unwell since round {NAMES[round_no]}"

    def metrics():
        r = httpx.get(api.url + "/internal/metrics", headers=TOKEN, timeout=10)
        r.raise_for_status()
        return r.json()["model"]

    before = metrics()

    def turn(index):
        start.wait()
        admission = admissions[index]
        path = f"/api/calls/{calls[index]}"
        auth = {"secret": admission["close_secret"]}
        queued_at = time.perf_counter()
        if not admission.get("token"):
            if not api.lines or not admission.get("queued"):
                raise RuntimeError("Expected admission")
            while True:
                time.sleep(.6)
                answer = api_post(api, path + "/wait", auth)
                if answer.get("ended") or time.perf_counter() - queued_at > 180:
                    raise RuntimeError("Caller left the queue before admission")
                if answer.get("admitted") and answer.get("token"):
                    break
            waits[index] = time.perf_counter() - queued_at
        began = time.perf_counter()
        text = phrase(index)
        response = httpx.post(api.url + "/internal/turn", headers=TOKEN, timeout=120,
                              json={"call_id": calls[index], "turn_id": str(uuid4()), "text": text})
        latency = time.perf_counter() - began
        if api.lines:
            end = httpx.post(api.url + path + "/end", json=auth, timeout=30)
            end.raise_for_status()
        return latency, response.status_code

    began = time.perf_counter()
    with ThreadPoolExecutor(size) as pool:
        futures = [pool.submit(turn, index) for index in range(size)]
        extra = {}
        if urgent:
            if api.kind == "routine":
                time.sleep(.1)
            elif api.real:
                until = time.monotonic() + 10
                while not metrics()["in_use"]:
                    if time.monotonic() >= until:
                        raise RuntimeError("Real model overlap was not observed")
                    time.sleep(.02)
            elif not SlowModel.started.wait(10):
                raise RuntimeError("No overlapping model request observed")
            sent = time.perf_counter()
            reply = api_post(api, "/internal/turn", {"call_id":urgent, "turn_id":str(uuid4()),
                                                     "text":"yes confirm but I am not able to breathe"})
            extra["urgent_seconds"] = round(time.perf_counter() - sent, 3)
            if not reply.get("triage"):
                raise AssertionError("Urgent probe did not reach triage")
        if reserve:
            path = "/api/calls/" + reserve["call"]
            auth = {"secret": reserve["close_secret"]}
            sent = time.perf_counter()
            reply = api_post(api, path + "/urgent", auth)
            extra["reserve_seconds"] = round(time.perf_counter() - sent, 3)
            if not reply.get("admitted") or not reply.get("token") or "112" not in reply.get("message", ""):
                raise AssertionError("Urgent caller was not admitted through the waiting line")
            with psycopg.connect(options="-c search_path=" + api.schema) as db:
                row = db.execute("""SELECT count(*) FROM handoffs WHERE call_id=%s
                                  AND triage_at IS NOT NULL AND resolved_at IS NULL""",
                                 (reserve["call"],)).fetchone()
                if row != (1,):
                    raise AssertionError("Expected exactly one immediate queued triage request")
            httpx.post(api.url + path + "/end", json=auth, timeout=30).raise_for_status()
        results = [f.result() for f in futures]
    total = time.perf_counter() - began
    if api.lines:
        extra["queued_calls"] = sum(wait > 0 for wait in waits)
        extra["max_line_wait_s"] = round(max(waits), 2)
    after = metrics()
    extra["distinct_inputs"] = len(set(map(phrase, range(size))))
    for key in ("requests", "answered", "busy", "failed", "fast_failed", "shared"):
        extra[key] = after.get(key, 0) - before.get(key, 0)
    with psycopg.connect(options="-c search_path=" + api.schema) as db:
        extra["staff_total"], extra["urgent_total"] = db.execute("""SELECT count(*),
            count(*) FILTER (WHERE triage_at IS NOT NULL) FROM handoffs WHERE call_id=ANY(%s::uuid[])""",
            (calls,)).fetchone()
        extra["recorded"] = db.execute("SELECT count(*) FROM turns WHERE call_id=ANY(%s::uuid[])",
                                        (calls,)).fetchone()[0]
        if db.execute("SELECT 1 FROM bookings WHERE call_id=ANY(%s::uuid[])", (calls,)).fetchone():
            raise AssertionError("Unexpected booking without confirmation")
        extra["screening_unavailable"] = db.execute("""SELECT count(*) FROM handoffs
            WHERE call_id=ANY(%s::uuid[]) AND reason='Safety screening unavailable'""", (calls,)).fetchone()[0]
        if urgent:
            assert db.execute("""SELECT count(*) FROM handoffs WHERE call_id=%s
                               AND triage_at IS NOT NULL AND resolved_at IS NULL""", (urgent,)).fetchone()[0] == 1
            assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (urgent,)).fetchone()
        db.execute("UPDATE calls SET closed_at=now() WHERE id=ANY(%s::uuid[])", (calls + ([urgent] if urgent else []),))
    times = [t for t, _ in results]
    return {**extra, "callers": size, "ok": sum(1 for _, s in results if s == 200), "median_s": round(statistics.median(times), 2),
            "slowest_s": round(max(times), 2), "total_s": round(total, 2)}


def api_post(api, path, body):
    response = httpx.post(api.url + path, json=body, headers=TOKEN if path == "/internal/turn" else {}, timeout=30)
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--urgent-probe", action="store_true", help="Send one extra urgent turn after model work starts")
    parser.add_argument("--sizes", default="1,5,10,20")
    parser.add_argument("--gate", action="store_true", help="keep the real MODEL_CONCURRENCY limit")
    parser.add_argument("--lines", type=int, help="Use the real admission queue for this many ordinary lines")
    parser.add_argument("--reserve-probe", action="store_true",
                        help="Check a second urgent request from the back of the full waiting line")
    parser.add_argument("--expect-screened", action="store_true",
                        help="Fail if any turn went to staff because screening was unavailable")
    parser.add_argument("--unique", action="store_true", help="Avoid duplicate input in screening, admin or guide")
    parser.add_argument("--real", action="store_true", help="Use configured Ollama for synthetic caller turns")
    parser.add_argument("--kind", choices=["screening", "guide", "admin", "routine"], default="screening",
                        help="screening: words the safety screen sends to the model; guide: a hospital guide question")
    args = parser.parse_args()
    if any(not 1 <= int(n) <= 90 for n in args.sizes.split(",")):
        raise ValueError("Choose between 1 and 90 admitted synthetic callers")
    if args.lines is not None and not 1 <= args.lines <= 90:
        parser.error("Invalid line count")
    if args.reserve_probe and (not args.lines or not args.urgent_probe
                               or min(map(int, args.sizes.split(","))) <= args.lines):
        parser.error("--reserve-probe needs --urgent-probe and more callers than --lines")
    if len(args.sizes.split(",")) > len(NAMES):
        parser.error("Too many rounds")
    schema = "concurrency_" + uuid4().hex[:12]
    with psycopg.connect() as db:
        db.execute("CREATE SCHEMA " + schema)
    model = None
    if args.real:
        api = Api(schema, os.environ["OLLAMA_URL"])
    else:
        model = ThreadingHTTPServer(("127.0.0.1", 0), SlowModel)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        api = Api(schema, f"http://127.0.0.1:{model.server_address[1]}")
    api.lines, api.reserve = args.lines, args.reserve_probe
    if api.lines:
        # An extra already-admitted caller supplies the overlapping urgency probe.
        api.env.update(MAX_ACTIVE_CALLS=str(api.lines + int(args.urgent_probe)), QUEUE_MAX="100")
    api.real, api.unique = args.real, args.unique
    api.schema, api.kind = schema, args.kind
    if not args.gate and not args.real:
        api.env["MODEL_CONCURRENCY"] = "100"
    if not args.real:
        api.env["MODEL_TIMEOUT_SECONDS"] = "60"
    # All joins come from one synthetic test address. The aggregate across
    # rounds must not hit the separate rate-limit or admission tests.
    api.env.update(MAX_CALLS_PER_MINUTE="1000", CALLS_PER_ADDRESS_PER_MINUTE="0",
                   CALLS_PER_DEVICE_PER_MINUTE="0")
    try:
        api.start()
        print(json.dumps({"kind": args.kind, "lines": args.lines, "model_delay_s": "actual Ollama" if args.real else DELAY, "model_limit": api.env.get("MODEL_CONCURRENCY", "default")}))
        for number, size in enumerate(int(s) for s in args.sizes.split(",")):
            result = crowd(api, size, number, args.urgent_probe)
            print(json.dumps(result))
            if args.expect_screened and result["screening_unavailable"]:
                raise RuntimeError("Some callers could not be screened")
            if result["recorded"] != size or result["ok"] != size:
                raise RuntimeError("Missing turn or non-200 response")
    finally:
        api.stop()
        if model:
            model.shutdown()
        with psycopg.connect() as db:
            db.execute("DROP SCHEMA " + schema + " CASCADE")


if __name__ == "__main__":
    main()
