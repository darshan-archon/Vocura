"""Fault-injection checks on a newly created disposable test project only.

Use the same Docker images and reachable test media IP as tests/free_checks.py.
No real carrier or cloud credentials. Never target an existing Compose project.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "vocura-fault-" + secrets.token_hex(6)
ENV = {**os.environ, "VOCURA_TEST_SECRET":secrets.token_hex(32)}
OVERRIDE = b"""
services:
  api:
    image: vocura-free18-api
    ports: ["127.0.0.1::8000"]
    environment:
      MAX_ACTIVE_CALLS: "1"
      URGENT_RESERVE_LINES: "1"
      OLLAMA_URL: http://127.0.0.1:1
  voice:
    image: vocura-voice
  hospital:
    image: vocura-free18-hospital
"""


def compose(*args, capture=False):
    return subprocess.run(["docker", "compose", "--env-file", ".env", "-p", PROJECT,
                           "-f", "tests/browser/recovery.compose.yaml",
                           "-f", "tests/browser/offline.compose.yaml", "-f", "-", *args],
                          check=True, timeout=200, input=OVERRIDE, cwd=ROOT, env=ENV,
                          stdout=subprocess.PIPE if capture else None).stdout


def run():
    compose("up", "-d", "--no-build", "--pull", "never", "--wait", "api")
    host = compose("port", "api", "8000", capture=True).decode().strip()
    assert host.startswith("127.0.0.1:")

    def request(path, data=None):
        req = Request("http://" + host + "/api/" + path,
                      data=json.dumps(data).encode() if data is not None else None,
                      headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=8) as result:
            return json.load(result)

    def ready():
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                if request("health").get("ok"):
                    return
            except (URLError, OSError):
                pass
            time.sleep(.5)
        raise TimeoutError("API readiness did not recover")

    ready()
    admission = request("calls", {"language":"hi-IN"})
    call = "calls/" + admission["call"] + "/"
    auth = {"secret":admission["close_secret"]}
    warning = {**auth,"turn_id":str(uuid4()),"text":"मेरे chest में pain है"}
    assert request(call+"text",warning)["triage"]
    before = request(call+"transfer", auth)
    assert before["phase"] == "fallback" and before["attempt"]
    compose("restart", "api")
    # Docker Desktop may allocate a different published port on restart.
    new_host = compose("port", "api", "8000", capture=True).decode().strip()
    assert new_host.startswith("127.0.0.1:")
    print("Published port changed:", host != new_host, flush=True)
    host = new_host
    ready()
    assert request(call+"text",warning)["triage"]
    assert request(call+"transfer", auth)["attempt"] == before["attempt"]
    print("PASS API restart retained the open urgent episode and duplicate turn", flush=True)

    # Reject new connections only in this test's tmpfs Postgres instance.
    def database(enabled):
        compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", "postgres", "-v", "ON_ERROR_STOP=1",
                "-c", "ALTER DATABASE vocura ALLOW_CONNECTIONS " + ("true" if enabled else "false"))
    database(False)
    try:
        for path, data in [("health",None),(call+"assist",auth | {"action":"urgent"})]:
            try:
                request(path, data)
            except HTTPError as exc:
                assert exc.code == 503, (path.split("/")[-1], exc.code)
            else:
                raise AssertionError("Success during database outage")
    finally:
        database(True)
    ready()
    assert request(call+"assist",auth | {"action":"urgent"})["attempt"] == before["attempt"]
    print("PASS database loss returned unavailable and recovery preserved the attempt", flush=True)
    compose("restart", "livekit")
    compose("up", "-d", "--no-deps", "--no-build", "--wait", "livekit")
    assert request(call+"transfer",auth)["attempt"] == before["attempt"]
    print("PASS waiting request survived LiveKit restart", flush=True)
    compose("run", "--rm", "--no-deps", "voice", "python", "-B", "-u", "check_phone.py", "--held-urgent")
    request(call+"end",auth)


if __name__ == "__main__":
    if compose("ps","-aq",capture=True).strip():
        raise SystemExit("Refusing to reuse a test project")
    try:
        run()
    finally:
        compose("down")
