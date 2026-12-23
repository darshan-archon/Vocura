"""Stands between Vocura and the hospital system and breaks the connection on request (see run.py). Synthetic data only.

POST /__fault {"mode": ..., "times": n, "path": "/api/v1/appointments"} arms the next n writes to `path`:
  lost     the hospital does the work, the answer never arrives
  slow     the hospital does the work at once, the answer comes after 8 seconds
  late     nothing happens for 8 seconds, then the hospital does the work after all
  error    the hospital answers 500 and does nothing
  down     every request is refused, reads too, until {"mode": "ok"}
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

TARGET = os.environ.get("TARGET", "http://hospital:8100")
fault = {"mode": "ok", "times": 0, "path": ""}
seen = []
lock = threading.Lock()


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def forward(self, body):
        headers = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "connection")}
        try:
            with urlopen(Request(TARGET + self.path, data=body, headers=headers, method=self.command), timeout=30) as r:
                return r.status, r.read(), r.headers.get("Content-Type", "application/json")
        except HTTPError as exc:
            return exc.code, exc.read(), exc.headers.get("Content-Type", "application/json")

    def answer(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def drop(self):
        self.close_connection = True
        self.connection.close()

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
        if self.path == "/__fault":
            with lock:
                fault.update({"times": 1, "path": "/api/v1/appointments"}, **json.loads(body))
            return self.answer(200, b"{}")
        if self.path == "/__seen":
            with lock:
                out, seen[:] = json.dumps(seen).encode(), []
            return self.answer(200, out)
        with lock:
            write = self.command != "GET" and self.path.startswith(fault["path"] or "/")
            mode = fault["mode"] if fault["mode"] == "down" or write and fault["times"] > 0 else "ok"
            if mode not in ("ok", "down"):
                fault["times"] -= 1
            if self.command != "GET":
                seen.append([self.command, self.path.split("?")[0], (self.headers.get("Idempotency-Key") or "")[:8], mode])
        if mode == "down":
            return self.drop()
        if mode == "error":
            return self.answer(500, b'{"detail":"Internal Server Error"}')
        if mode == "late":
            time.sleep(8)
        result = self.forward(body)
        if mode == "lost" or mode == "late":
            return self.drop()
        if mode == "slow":
            time.sleep(8)
        try:
            self.answer(*result)
        except OSError:
            pass            # the caller of this request has given up, as intended

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8100), Proxy).serve_forever()
