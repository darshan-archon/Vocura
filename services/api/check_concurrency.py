"""How caller turns behave when many arrive at once: run `python check_concurrency.py` inside the API container.

Starts a separate `uvicorn main:app` on a disposable schema, with OLLAMA_URL pointing at a stand-in model that takes
exactly MODEL_DELAY seconds (default 1.0) to answer. For each crowd size it opens that many calls, then sends one turn
on every call at the same moment, with words that need the model. It prints, per crowd size, the slowest and median
turn and the total time. If turns ran side by side, the total stays near MODEL_DELAY; if they wait for each other,
it grows with the crowd. The model's own limit (MODEL_CONCURRENCY) is set high so that only Vocura's own waiting is
measured; pass --gate to keep the real limit instead.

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
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def crowd(api, size, round_no, probe=False):
    def admit():
        admission = api_post(api, "/api/calls", {"language":"en-IN"})
        if not admission.get("token"):
            raise RuntimeError("Load probe must only submit turns on admitted calls")
        return admission["call"]

    calls = [admit() for _ in range(size)]
    urgent = admit() if probe else None
    SlowModel.started.clear()
    start = threading.Barrier(size)

    def turn(index):
        start.wait()
        began = time.perf_counter()
        name = NAMES[(index + round_no * 7) % len(NAMES)]
        text = (f"where can {name} leave the car on visit {NAMES[round_no]}" if api.kind == "guide"
                else f"my relative {name} has felt unwell since round {NAMES[round_no]}")
        response = httpx.post(api.url + "/internal/turn", headers=TOKEN, timeout=120,
                              json={"call_id": calls[index], "turn_id": str(uuid4()), "text": text})
        return time.perf_counter() - began, response.status_code

    began = time.perf_counter()
    with ThreadPoolExecutor(size) as pool:
        futures = [pool.submit(turn, index) for index in range(size)]
        extra = {}
        if urgent:
            if not SlowModel.started.wait(10):
                raise RuntimeError("No overlapping model request observed")
            sent = time.perf_counter()
            reply = api_post(api, "/internal/turn", {"call_id":urgent, "turn_id":str(uuid4()),
                                                     "text":"yes confirm but I am not able to breathe"})
            extra["urgent_seconds"] = round(time.perf_counter() - sent, 3)
            if not reply.get("triage"):
                raise AssertionError("Urgent probe did not reach triage")
        results = [f.result() for f in futures]
    total = time.perf_counter() - began
    with psycopg.connect(options="-c search_path=" + api.schema) as db:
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
    parser.add_argument("--kind", choices=["screening", "guide"], default="screening",
                        help="screening: words the safety screen sends to the model; guide: a hospital guide question")
    args = parser.parse_args()
    if any(not 1 <= int(n) <= 90 for n in args.sizes.split(",")):
        raise ValueError("Choose between 1 and 90 admitted synthetic callers")
    schema = "concurrency_" + uuid4().hex[:12]
    with psycopg.connect() as db:
        db.execute("CREATE SCHEMA " + schema)
    model = ThreadingHTTPServer(("127.0.0.1", 0), SlowModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    api = Api(schema, f"http://127.0.0.1:{model.server_address[1]}")
    api.schema, api.kind = schema, args.kind
    if not args.gate:
        api.env["MODEL_CONCURRENCY"] = "100"
    api.env["MODEL_TIMEOUT_SECONDS"] = "60"
    # All joins come from one synthetic test address. The aggregate across
    # rounds must not hit the separate rate-limit or admission tests.
    api.env.update(MAX_CALLS_PER_MINUTE="1000", CALLS_PER_ADDRESS_PER_MINUTE="0",
                   CALLS_PER_DEVICE_PER_MINUTE="0")
    try:
        api.start()
        print(json.dumps({"kind": args.kind, "model_delay_s": DELAY, "model_limit": api.env.get("MODEL_CONCURRENCY", "default")}))
        for number, size in enumerate(int(s) for s in args.sizes.split(",")):
            print(json.dumps(crowd(api, size, number, args.urgent_probe)))
    finally:
        api.stop()
        model.shutdown()
        with psycopg.connect() as db:
            db.execute("DROP SCHEMA " + schema + " CASCADE")


if __name__ == "__main__":
    main()
