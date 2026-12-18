"""A synthetic caller against a disposable connected hospital. No external inference or SMS."""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from urllib.request import Request, urlopen
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
PROJECT = "vocura-book-" + secrets.token_hex(6)
OVERRIDE = b"""
services:
  api:
    image: vocura-api
    volumes: ["../../services/api:/app:ro"]
    ports: ["127.0.0.1::8000"]
    environment:
      OLLAMA_URL: http://127.0.0.1:1
  hospital:
    image: vocura-hospital
    volumes: ["../../services/hospital:/app:ro"]
"""


def main():
    env = dict(os.environ, VOCURA_TEST_SECRET=secrets.token_hex(32), VOCURA_MEDIA_IP="127.0.0.1")

    def compose(*args):
        return subprocess.run(["docker", "compose", "--env-file", ".env", "-p", PROJECT,
                               "-f", "tests/browser/recovery.compose.yaml", "-f", "-", *args],
                              input=OVERRIDE, env=env, cwd=ROOT, capture_output=True, timeout=200,
                              check=True).stdout.decode().strip()

    if compose("ps", "-aq"):
        raise RuntimeError("Expected a new project")
    try:
        compose("up", "-d", "--no-build", "--pull", "never", "--wait", "api")
        host = compose("port", "api", "8000")
        assert host.startswith("127.0.0.1:")

        def post(path, body):
            req = Request("http://" + host + "/api/" + path, data=json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=12) as response:
                return json.load(response)

        def query(database, sql):
            return compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", database, "-Atc", sql)

        call = post("calls", {"language": "en-IN"})
        phone = "97" + f"{secrets.randbelow(10**8):08d}"

        def say(words, expected, key=None):
            result = post("calls/" + call["call"] + "/text",
                          {"turn_id": key or str(uuid4()), "secret": call["close_secret"], "text": words})
            if expected not in result["reply"]:
                raise AssertionError("Missing reply fragment " + expected)
            return result["reply"]

        for request, expected in (
            ("Which doctor should I see?", "describe the problem"),
            ("Which doctor for my eyes?", "Dr Arjun Mehta in Ophthalmology"),
            ("Which doctor for my skin?", "Dr Meera Kapoor in Dermatology"),
            ("Which doctor for a hearing test?", "Dr Rahul Bose in ENT"),
            ("Which doctor for a routine child checkup?", "Dr Sunil Menon in Paediatrics"),
            ("Which doctor for a general checkup?", "Dr Kavita Iyer in General Medicine"),
            ("ghutne ke liye kaun sa doctor", "Dr Priya Nair in Orthopaedics"),
        ):
            say(request, expected)
        assert query("vocura", "SELECT count(*) FROM bookings") == "0"
        print("PASS public directory for all six departments with no registration or booking")
        post("calls/" + call["call"] + "/end", {"secret": call["close_secret"]})
        call = post("calls", {"language": "en-IN"})
        say("I am a new patient", "mobile number")
        say(phone, "Is that right")
        say("yes", "full name")
        say("Meera Joshi", "Is that right")
        say("yes", "date of birth")
        say("14 august 1992", "Which department")
        say("General Medicine", "Dr Kavita Iyer")
        say("Dr Kavita Iyer", "yes confirm")
        say("another doctor", "Dr Anil Rao")
        say("yes", "")
        assert query("vocura", "SELECT count(*) FROM bookings") == "0"
        say("Ophthalmology", "Dr Arjun Mehta")
        say("Dr Arjun Mehta", "yes confirm")
        key = str(uuid4())
        assert say("yes", "confirmed", key) == say("yes", "confirmed", key)
        print("PASS first visit, shared catalogue, switching, stale yes and idempotent confirmation")
        say("change my doctor", "six digit code")
        code = re.search(r"\d{6}", query("hospital", "SELECT body FROM messages WHERE kind='verification' ORDER BY id DESC LIMIT 1"))
        assert code
        say(code[0], "Dr Neha Shah")
        say("Dr Neha Shah", "yes to move")
        say("yes", "moved to")
        assert query("vocura", "SELECT clinic FROM bookings") == "h-shah"
        assert query("hospital", """SELECT d.name FROM appointments a JOIN slots s ON s.id=a.slot_id
                     JOIN doctors d ON s.doctor_id=d.id JOIN patients p ON p.id=a.patient_id
                     WHERE p.registered_via='voice reception' AND a.source='voice reception'""") == "Dr Neha Shah"
        print("PASS code-verified move, one booking, same doctor in both databases")
        for request, expected in (("mere ghutne mein dard hai", "Dr Priya Nair in Orthopaedics"),
                                  ("मेरे घुटने में दर्द है", "Dr Priya Nair in Orthopaedics"),
                                  ("my child has fever", "Dr Sunil Menon in Paediatrics"),
                                  ("I have a skin problem", "Dr Meera Kapoor in Dermatology")):
            call = post("calls", {"language": "en-IN"})
            assert "asked staff" in say(request, expected)
        assert query("vocura", "SELECT count(*) FROM handoffs WHERE reason='Clinical question for staff'") == "4"
        assert query("vocura", "SELECT count(*) FROM bookings") == "1"
        print("PASS concern routing in three languages with staff review and no new booking")
    finally:
        compose("down")


if __name__ == "__main__":
    main()
