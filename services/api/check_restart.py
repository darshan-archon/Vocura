"""Restart and cross-call continuity: run `python check_restart.py` from services/api (needs PG*, SERVICE_TOKEN,
staff logins, LIVEKIT_API_* in the environment, like the other checks).

Starts `uvicorn main:app` as a real subprocess on a disposable schema, drives HTTP, hard-kills the API process
(PostgreSQL keeps running) and restarts it, then checks callers on new calls. Prints JSON rows
{case, mode, outcome, observation}; exits 1 on any failure.

The intent model (Ollama) is not available to a subprocess we cannot patch, so OLLAMA_URL points at a tiny stub
that always answers {"intent":"other"}; booking uses the phrase the API matches without the model. The
interrupted booking is real: a lock held by this script stalls the confirm's INSERT while the API is killed."""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import psycopg

HERE = Path(__file__).parent
TABLES = ("bookings", "demo_patients", "visit_messages", "notice_outbox")
MODE = "API subprocess + PostgreSQL, API restarted"
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
RECEPTION = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
SUPERVISOR = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        body = json.dumps({"message": {"content": '{"intent":"other"}'}}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Api:
    def __init__(self, schema, model_url):
        self.port, self.process = free_port(), None
        self.url = f"http://127.0.0.1:{self.port}"
        self.env = {**os.environ, "PGOPTIONS": "-c search_path=" + schema, "OLLAMA_URL": model_url,
                    "MAX_ACTIVE_CALLS": "100", "MAX_CALLS_PER_MINUTE": "100"}
        self.log = tempfile.TemporaryFile()

    def start(self):
        self.process = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                                         "--port", str(self.port), "--no-access-log"],
                                        cwd=HERE, env=self.env, stdout=self.log, stderr=self.log)
        for _ in range(300):
            if self.process.poll() is not None:
                break
            try:
                if httpx.get(self.url + "/api/clinics", timeout=1).status_code == 200:
                    return self.process.pid
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        self.log.seek(0)
        raise RuntimeError("API did not become healthy: " + self.log.read().decode(errors="replace")[-600:])

    def stop(self):
        """Hard stop. The venv python.exe is a launcher on Windows, so end the whole process tree."""
        process = self.process
        if process is None or process.poll() is not None:
            return
        if os.name == "nt":
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=20)
            except (OSError, subprocess.SubprocessError):
                pass
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        process.wait(timeout=15)

    def reachable(self):
        try:
            httpx.get(self.url + "/api/clinics", timeout=1)
            return True
        except httpx.TransportError:
            return False


def main():
    schema = "restart_" + uuid4().hex
    with psycopg.connect() as db:
        db.execute("CREATE SCHEMA " + schema)
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    api = Api(schema, f"http://127.0.0.1:{model.server_address[1]}")
    rows = []
    try:
        run(api, schema, rows)
    except Exception as error:  # keep the rows collected so far and fail the run
        rows.append({"case": "check_restart run", "mode": MODE, "outcome": "FAIL",
                     "observation": f"{type(error).__name__}: {str(error)[:300]}"})
    finally:
        for name, step in (("stop the API", api.stop), ("stop the model stub", model.shutdown), ("drop the schema", lambda: drop(schema))):
            try:
                step()
            except Exception as error:
                print(f"cleanup failed ({name}): {type(error).__name__}; schema {schema}", file=sys.stderr)
                rows.append({"case": "cleanup", "mode": MODE, "outcome": "FAIL", "observation": f"could not {name}"})
    print(json.dumps(rows, indent=2))
    return 0 if rows and all(row["outcome"] == "PASS" for row in rows) else 1


def drop(schema):
    with psycopg.connect(options="-c lock_timeout=10000") as db:
        db.execute("DROP SCHEMA " + schema + " CASCADE")


def run(api, schema, rows):
    def connect(autocommit=True):
        return psycopg.connect(options="-c search_path=" + schema, autocommit=autocommit)

    db = connect()
    sent = []  # (call, turn_id, text, reply) in order, replayed after the restart

    def client(method, path, **kwargs):
        response = httpx.request(method, api.url + path, timeout=30, **kwargs)
        response.raise_for_status()
        return response.json()

    def new_call():
        return client("POST", "/api/calls")["call"]

    requests = {}
    def payload(call, text, key):
        # Replay the original receipt exactly. This is simulated completed
        # playout, never an assertion about a real participant hearing it.
        if (call,key) not in requests:
            data = dict(call_id=call,turn_id=str(key),text=text,owner_epoch=0)
            if text == "yes confirm":
                offer_id = next(prev for c,prev,_,_ in reversed(sent) if c==call)
                data["heard"] = dict(turn_id=str(offer_id),phase="completed",after_playout=True)
            requests[call,key] = data
        assert requests[call,key]["text"] == text
        return requests[call,key]

    def say(call, text, key=None, record=True):
        key = key or uuid4()
        reply = client("POST", "/internal/turn", headers=TOKEN,
                       json=payload(call, text, key))["reply"]
        if record:
            sent.append((call, key, text, reply))
        return reply

    def outcome(call, key):
        return client("GET", f"/internal/calls/{call}/outcome", params={"turn_id": str(key)}, headers=TOKEN)

    def grant(reference, scope):
        record = "fixture-" + reference
        client("POST", "/api/staff/identities", auth=SUPERVISOR, json={"reference": reference, "identity_record": record})
        return client("POST", "/api/staff/access", auth=RECEPTION, json={
            "reference": reference, "scope": scope, "actor": "patient", "identity_record": record})

    def redeem(call, access):
        return say(call, f"{access['patient']} {access['code']}", record=False)

    def counts():
        return tuple(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in TABLES)

    # Before the restart: a confirmed booking, an intake saved at a stage, an offer waiting for confirmation.
    first_pid = api.start()
    def guide_inventory():
        return db.execute("""SELECT lang,fact_key,doc_id,version,heading,status,passage
            FROM knowledge_sections WHERE doc_id LIKE 'HOSP-GUIDE-%' ORDER BY lang,fact_key""").fetchall()

    seeded_guide = guide_inventory()
    postmaster = db.execute("SELECT pg_postmaster_start_time()").fetchone()[0]
    booked = new_call()
    offer = say(booked, "book the next available appointment")
    slot = re.search(r"appointment on (.+? India time)", offer)[1]
    empty = counts()
    reference = re.search(r"V-[A-F0-9]{10}", say(booked, "yes confirm"))[0]
    confirmed = sent[-1][1]
    one_booking = tuple(now - was for now, was in zip(counts(), empty))  # rows one confirmed booking adds
    assert one_booking[0] == 1 and all(one_booking), one_booking
    patient = db.execute("SELECT patient_no FROM demo_patients WHERE origin_call=%s", (booked,)).fetchone()[0]
    drafted = new_call()
    draft = re.search(r"D-\d+", say(drafted, "I am a new patient"))[0]
    say(drafted, "Call me River")
    say(drafted, "referral")
    say(drafted, "save my intake")
    saved = db.execute("SELECT stage,preferred_name,visit_type,handling_call FROM intake WHERE call_id=%s", (drafted,)).fetchone()
    view, resume = grant(reference, "view"), grant(draft, "intake")  # staff review happens before the outage
    pending = new_call()
    say(pending, "book the next available appointment")
    key = uuid4()
    before = counts()

    # A confirm that is mid-write when the process dies: the INSERT is stalled on a lock this script holds.
    lock = connect(autocommit=False)
    lost = {}

    def confirm():
        try:
            lost["response"] = httpx.post(api.url + "/internal/turn", headers=TOKEN, timeout=60,
                                          json=payload(pending, "yes confirm", key))
        except httpx.HTTPError as error:
            lost["error"] = type(error).__name__

    try:
        lock.execute("LOCK TABLE bookings IN SHARE ROW EXCLUSIVE MODE")
        thread = threading.Thread(target=confirm, daemon=True)
        thread.start()
        seen = None
        for _ in range(100):
            seen = outcome(pending, key)["status"]
            if seen == "pending":
                break
            time.sleep(0.1)
        api.stop()
        old_port_dead = not api.reachable()
        thread.join(timeout=20)
    finally:
        try:
            api.stop()  # the write must never commit: the API is gone before the lock is released
        finally:
            lock.rollback()
            lock.close()
    for _ in range(100):
        if not db.execute("""SELECT 1 FROM pg_stat_activity WHERE state='active' AND pid<>pg_backend_pid()
                AND query LIKE 'INSERT INTO bookings%%'""").fetchone():
            break
        time.sleep(0.1)

    second_pid = api.start()

    def case(name, test):
        try:
            observation = test()
            rows.append({"case": name, "mode": MODE, "outcome": "PASS", "observation": observation})
        except Exception as error:
            rows.append({"case": name, "mode": MODE, "outcome": "FAIL",
                         "observation": f"{type(error).__name__}: {str(error)[:200]}"})

    def restarted():
        assert len({row[1] for row in seeded_guide}) >= 20
        assert {row[0] for row in seeded_guide} == {"en","hi"}
        assert guide_inventory() == seeded_guide, "bilingual knowledge changed on restart"
        assert first_pid != second_pid, "same pid"
        assert old_port_dead, "old API still answered after the kill"
        assert db.execute("SELECT pg_postmaster_start_time()").fetchone()[0] == postmaster, "PostgreSQL restarted"
        print("Restarted: API process only (uvicorn pid changed); PostgreSQL kept running (same postmaster).", file=sys.stderr)
        return "API process killed and started again with a new pid; the old process stopped answering; PostgreSQL stayed up; the bilingual guide inventory and passages were preserved."

    def unverified():
        call = new_call()
        assert "six digit" in say(call, "check my appointment")
        wrong = say(call, f"{patient} 000000")
        asked = say(new_call(), "What is my appointment reference?")
        wanted = say(new_call(), "resume my intake")
        for text in (wrong, asked, wanted):
            assert reference not in text and slot not in text and "River" not in text and draft not in text, "data leaked"
        assert "could not verify" in wrong
        return "A new call asking about the appointment and the intake got only a verification prompt; a wrong code and an unverified question disclosed no reference, slot or intake detail."

    def intake():
        call = new_call()
        assert "six digit" in say(call, "resume my intake")
        reply = redeem(call, resume)
        assert "Identity verified" in reply and "assistance on arrival" in reply, "wrong resume step"
        assert db.execute("SELECT stage,preferred_name,visit_type,handling_call FROM intake WHERE call_id=%s", (drafted,)).fetchone() == (*saved[:3], UUID(call))
        assert saved[0] == "support" and "River, referral" in say(call, "yes")
        return f"Verified new call resumed the saved '{saved[0]}' step ({draft}) with name and visit type intact and took over as the handling call."

    def appointment():
        call = new_call()
        assert "six digit" in say(call, "check my appointment")
        reply = redeem(call, view)
        assert slot in reply and "view only" in reply, "slot differs"
        listed = client("GET", "/api/staff/access", auth=RECEPTION)
        assert any(item["reference"] == reference and item["scope"] == "view" for item in listed), "grant lost its reference"
        stored = outcome(booked, confirmed)
        assert stored["status"] == "succeeded" and reference in stored["reply"], "restarted API does not return the reference"
        assert reference in say(booked, "yes confirm", confirmed, record=False), "replayed confirmation lost the reference"
        assert db.execute("SELECT count(*) FROM bookings WHERE ref=%s AND call_id=%s", (reference, booked)).fetchone()[0] == 1
        return "After the restart the API returns the same reference for the original confirm turn (outcome lookup and replay), the staff grant list shows it, and a verified new call hears the same slot."

    def replay():  # before the intake is resumed: a verified takeover correctly supersedes the first call's turns
        for call, key_, text, reply in sent:
            assert say(call, text, key_, record=False) == reply, f"replay differs: {text}"
        return f"{len(sent)} original turn ids (booking offer and confirmation, intake steps) replayed with identical replies and no new rows."

    def unchanged():
        after = counts()
        assert after == before, f"{before} -> {after}"
        receipts = db.execute("SELECT count(*) FROM demo_notification_receipts").fetchone()[0]
        assert receipts <= after[3], "more receipts than notices"  # written by the background delivery worker, one per notice
        return ("bookings, demo_patients, visit_messages and notice_outbox counts are identical to the pre-restart counts: "
                + ", ".join(map(str, after)) + ".")

    def interrupted():
        assert seen == "pending", f"mid-write status was {seen}"
        assert "response" not in lost, "confirm unexpectedly answered"
        result = outcome(pending, key)
        assert result["status"] == "unknown" and "will not make another booking" in result["reply"], result["status"]
        assert db.execute("SELECT count(*) FROM booking_attempts WHERE call_id=%s AND coalesce(turn_id,op_id)=%s", (pending, key)).fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (pending,)).fetchone()[0] == 0
        return f"Outcome lookup said pending while the confirm was stalled mid-write ({lost.get('error', 'no response')} when the process died); after the restart it says unknown and no attempt row or booking was committed."

    def reconciled():
        reply = say(pending, "yes confirm", key, record=False)
        ref = re.search(r"V-[A-F0-9]{10}", reply)[0]
        assert "confirmed" in reply
        assert outcome(pending, key) == {"status": "succeeded", "reply": reply}
        done = counts()
        added = tuple(now - was for now, was in zip(done, before))
        assert added == one_booking, f"retry added {added}, one booking adds {one_booking}"
        assert say(pending, "yes confirm", key, record=False) == reply, "retry changed the reply"
        assert counts() == done, "second retry wrote again"
        attempts = db.execute("SELECT status,ref FROM booking_attempts WHERE call_id=%s AND coalesce(turn_id,op_id)=%s", (pending, key)).fetchall()
        assert attempts == [("succeeded", ref)], attempts
        return ("Retrying the same turn id after the restart added exactly the rows one booking adds (bookings, demo_patients, "
                "visit_messages, notice_outbox: " + ", ".join(map(str, added)) + "); the outcome lookup reports succeeded with the same "
                "reply, and a second retry added nothing.")

    for name, test in (("F-00 process restart", restarted), ("F-01 unverified new call gets no data", unverified),
                       ("F-02 original turn ids replay the same replies", replay),
                       ("F-03 saved intake resumes at its stage", intake),
                       ("F-04 confirmed booking keeps its reference", appointment),
                       ("F-05 record counts unchanged by the restart", unchanged),
                       ("F-06 write interrupted by the kill reads pending then unknown", interrupted),
                       ("F-07 same-turn retry reconciles without a second booking", reconciled)):
        case(name, test)


if __name__ == "__main__":
    sys.exit(main())
