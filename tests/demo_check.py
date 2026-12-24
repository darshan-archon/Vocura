"""Is everything ready for a demo? One command, about half a minute, from the project folder:

    python tests/demo_check.py

"Healthy" containers can still have a model that is not loaded, a speech key without credit, or no free times to book.
So this uses each part the way a call does: the model screens a sentence, every speech key says a sentence and listens
to it, and the hospital is asked for free times. It changes nothing and prints no keys, names or numbers."""
import datetime
import hashlib
import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOOD, LOOK, BAD = "  ok  ", " look ", " STOP "
rows = []


def add(state, what, detail=""):
    rows.append(state)
    print(f"[{state}] {what}{': ' + detail if detail else ''}", flush=True)


def compose(*args, timeout=60):
    done = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", timeout=timeout)
    if done.returncode:
        raise RuntimeError((done.stderr or "failed").strip().splitlines()[-1][:160])
    return done.stdout


def guarded(what, check):
    try:
        check()
    except Exception as exc:
        add(BAD, what, f"{type(exc).__name__}: {str(exc)[:160]}")


def programs():
    states = [json.loads(line) for line in compose("ps", "-a", "--format", "json").splitlines() if line.strip()]
    known = {row["Service"]: row for row in states}
    for name in ("db", "hospital", "livekit", "api", "voice", "web"):
        row = known.get(name)
        fine = row and row["State"] == "running" and row.get("Health") in ("healthy", "", None)
        add(GOOD if fine else BAD, f"Program {name}", "" if fine else (row or {}).get("Status") or "not started")


def pages():
    for name, url in (("Patient page", "http://localhost:5173/"), ("Staff page", "http://localhost:5173/staff")):
        with urllib.request.urlopen(url, timeout=5) as reply:
            add(GOOD if reply.status == 200 else BAD, name, url)


INSIDE_API = r"""
import json, os, time
import httpx, psycopg
import danger, main, model_gate
out = {}
def timed(work):
    began = time.monotonic(); answer = work(); return answer, round(time.monotonic() - began, 1)
def attempt(name, work):
    try: out[name] = work()
    except Exception as exc: out[name] = {"error": type(exc).__name__ + ": " + str(exc)[:120]}
attempt("parts", lambda: json.loads(main.system_status().body))
def model():
    url = os.environ.get("OLLAMA_URL", "http://ollama:11434").rstrip("/")
    names = [m["name"] for m in httpx.get(url + "/api/tags", timeout=5, verify=main.ollama_tls()).json()["models"]]
    wanted = model_gate.model()
    if wanted not in names: return {"error": wanted + " is not downloaded in Ollama"}
    first = timed(lambda: main.booking_intent("Is there parking near the entrance?"))
    again = timed(lambda: main.booking_intent("What time does the pharmacy close?"))
    alarm = timed(lambda: danger.look("what is the fee, my father cannot breathe properly"))
    return {"name": wanted, "first": first, "again": again, "alarm": alarm}
attempt("model", model)
def times():
    with psycopg.connect() as db:
        return dict(db.execute('''SELECT c.clinician, count(s.starts) FILTER (WHERE s.his_status='open') FROM clinics c
            LEFT JOIN slots s ON s.clinic=c.id AND s.starts BETWEEN (now() AT TIME ZONE 'Asia/Kolkata') + interval '1 hour'
                AND (now() AT TIME ZONE 'Asia/Kolkata') + interval '3 days'
            WHERE c.active AND c.source='hospital' GROUP BY 1''').fetchall())
attempt("times", times)
attempt("open_calls", lambda: psycopg.connect().execute(
    "SELECT count(*), count(*) FILTER (WHERE EXISTS (SELECT 1 FROM handoffs h WHERE h.call_id=calls.id AND h.resolved_at IS NULL)) "
    "FROM calls WHERE closed_at IS NULL").fetchone())
def waits():
    import step_times
    return step_times.recent()["turns"]
attempt("waits", waits)
print(json.dumps(out, default=str))
"""


def inside():
    found = json.loads(compose("exec", "-T", "api", "python", "-B", "-c", INSIDE_API, timeout=60).splitlines()[-1])
    parts = found["parts"]
    for key, name in (("database", "Vocura's records"), ("hospital", "Hospital system"), ("livekit", "Call sound"),
                      ("voiceWorker", "Automated receptionist")):
        add(GOOD if parts.get(key) else BAD, name, "" if parts.get(key) else "does not answer")
    model = found["model"]
    if "error" in model:
        add(BAD, "Language model", model["error"])
    else:
        seconds = model["again"][1]
        add(GOOD if seconds < 3 else LOOK, "Language model", f"{model['name']} answers in {seconds} s (first time {model['first'][1]} s)"
            + ("" if seconds < 3 else "; close other heavy programs"))
        add(GOOD if model["alarm"][0] == "now" else BAD, "Emergency check", f"hears an emergency beside a fee question in {model['alarm'][1]} s"
            if model["alarm"][0] == "now" else "did not hear a clear emergency")
    times = found["times"]
    if "error" in times:
        add(BAD, "Free times to book", times["error"])
    else:
        full = [doctor for doctor, free in times.items() if not free]
        add(BAD if len(full) == len(times) else LOOK if full else GOOD, "Free times to book",
            f"{sum(times.values())} with {len(times)} doctors in the next 3 days" + (f"; none with {', '.join(full)}" if full else ""))
    waits = found["waits"]
    if "error" in waits:
        add(LOOK, "How long callers wait", waits["error"])
    elif "total" in waits:
        steps = sorted(((name, spread["average"]) for name, spread in waits.items() if name != "total"), key=lambda s: -s[1])[:2]
        add(GOOD if waits["total"]["average"] < 4000 else LOOK, "How long callers wait", f"{waits['total']['average'] / 1000:.1f} s on average over "
            f"{waits['total']['n']} answers this week; most of it: " + ", ".join(f"{name} {ms / 1000:.1f} s" for name, ms in steps))
    calls = found["open_calls"]
    if isinstance(calls, dict):
        add(LOOK, "Calls still open", calls["error"])
    else:
        add(GOOD if not calls[0] else LOOK, "Calls still open", "none" if not calls[0] else
            f"{calls[0]}, {calls[1]} waiting for staff. Clear them on the staff page so the demo starts clean")


def speech():
    keys = json.loads(compose("exec", "-T", "voice", "python", "-B", "check_keys.py", timeout=90).splitlines()[-1])
    working = 0
    for number, key in enumerate(keys, 1):
        fine = str(key["speaks"]).startswith("ok") and key["listens"] == "ok"
        working += fine
        add(GOOD if fine else LOOK, f"Speech key {number}", f"speaks {key['speaks']}; listens {key['listens']}")
    add(GOOD if working > 1 else LOOK if working else BAD, "Speech", f"{working} of {len(keys)} keys work"
        + ("" if working > 1 else ". There is no spare" if working else ". Callers would only see text"))


def version():
    changed = []
    for service in ("api", "voice", "hospital"):
        folder = ROOT / "services" / service
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob("*.py")
                 if not p.name.startswith(("test_", "check_"))}
        running = json.loads(compose("exec", "-T", service, "python", "-B", "-c",
            "import hashlib,json,pathlib,sys; print(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() "
            "for p in map(pathlib.Path,sys.argv[1:]) if p.is_file()}))", *files))
        changed += [f"{service}/{name}" for name, digest in files.items() if running.get(name) != digest]
    add(GOOD if not changed else LOOK, "Running code matches this folder", "" if not changed else
        f"{len(changed)} files differ. Run: docker compose up -d --build api voice web")


def machine():
    free = shutil.disk_usage(ROOT).free / 2**30
    add(GOOD if free > 5 else LOOK, "Disk", f"{free:.0f} GB free")


def main():
    began = time.monotonic()
    print(datetime.datetime.now().strftime("Checked %d %B %Y, %H:%M"))
    try:
        compose("version")
    except Exception:
        add(BAD, "Docker Desktop", "is not running. Start it and wait until it says Running")
        return 1
    for what, check in (("Programs", programs), ("Pages", pages), ("Inside the receptionist", inside), ("Speech", speech),
                        ("Version", version), ("This computer", machine)):
        guarded(what, check)
    stop, look = rows.count(BAD), rows.count(LOOK)
    print(f"\n{'NOT READY' if stop else 'READY, with something to look at' if look else 'READY'}: {rows.count(GOOD)} fine, {look} to look at, "
          f"{stop} broken ({time.monotonic() - began:.0f} s). Then make one real call: only that proves you can hear and be heard.")
    return int(bool(stop))


if __name__ == "__main__":
    raise SystemExit(main())
