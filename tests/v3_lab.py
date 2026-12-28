"""Offline V3 verification. Run from the repository root on a Docker host."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LAB = "voc3-" + uuid4().hex[:16]
IMAGES = {name:"vocura-"+name+":latest" for name in ("api", "hospital", "voice")}
DB = "postgres:16"
FIXTURE = dict(PGHOST="db",
               PGUSER="postgres",
               SERVICE_TOKEN="synthetic-test-only",
               LIVEKIT_API_KEY="evaluation",
               LIVEKIT_API_SECRET="synthetic-local-example-unit-test-key123",
               PUBLIC_LIVEKIT_URL="ws://127.0.0.1:1",
               RECEPTION_LOGIN="evalrecep",
               SUPERVISOR_LOGIN="evalsuper",
               RECEPTION_PASSWORD="synthetic-staff-only",
               SUPERVISOR_PASSWORD="synthetic-super-only",
               VOCURA_CONTROL="on")
OFFLINE = dict(VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="off", VOCURA_SPEAK="off",
               VOCURA_WARM="0", VOCURA_SECOND_LOOK="off", VOCURA_THINK_AHEAD="off",
               OLLAMA_URL="http://127.0.0.1:9")


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, **kwargs)


def stop(name):
    subprocess.run(["docker","stop",name],check=False)


def service(name, env, *command, extra=(), stdin=None):
    base = ROOT/"services"/name
    settings = dict(PGHOST="db", PGUSER="postgres") | env
    config = [word for k,v in settings.items() for word in ("-e",f"{k}={v}")]
    docker("run","--pull=never","--rm","--network","none" if name=="voice" else LAB,*extra,
           "-v",str(base)+":/app:ro","-w","/app",*config,IMAGES[name],"python","-B",*command,input=stdin)


def database():
    db = "synthetic_v3_"+uuid4().hex
    docker("exec", LAB+"-db","createdb","-U","postgres",db)
    return db


def probe(name, **extra):
    script = (ROOT/"tests"/("v3_"+name+".py")).read_bytes()
    name_db = database()
    service("api", FIXTURE | OFFLINE | extra | {"PGDATABASE":name_db}, "-", extra=["-i"], stdin=script)
    return name_db


def ready(container, *check):
    for _ in range(60):
        r = subprocess.run(["docker","exec",container,*check],capture_output=True)
        if r.returncode == 0:
            return
        time.sleep(.5)
    raise SystemExit("Isolated dependency never became ready")


def query(database_name, sql):
    return docker("exec", LAB+"-db","psql","-U","postgres","-XAt","-v","ON_ERROR_STOP=1",
                  "-d", database_name, "-c", sql, capture_output=True).stdout.strip()


def restore_pair(api_db, his_db):
    # Only synthetic, idle sources with automatic progression and delivery off.
    # Keep exports in memory. Never point this harness at an existing service.
    restored = []
    for original in (api_db, his_db):
        copy = database()
        archive = docker("exec", LAB+"-db","pg_dump","-U","postgres","-Fc", original, capture_output=True)
        docker("exec","-i",LAB+"-db","pg_restore","-U","postgres","--exit-on-error","-d",copy,input=archive.stdout)
        restored.append(copy)
    apisql = """SELECT his_appointment,his_patient,starts FROM bookings WHERE cancelled_at IS NULL"""
    hissql = """SELECT a.id,a.patient_id,s.starts FROM appointments a JOIN slots s ON a.slot_id=s.id
                WHERE a.status='booked'"""
    api_copy, his_copy = restored
    record = query(api_db, apisql)
    if (not record or b"\n" in record or record != query(api_copy,apisql)
            or record not in query(his_db,hissql).splitlines()
            or record not in query(his_copy,hissql).splitlines()):
        raise RuntimeError("Synthetic pair has different appointment, patient or time")
    for table in ("bookings","control_events","booking_attempts","open_writes","call_events","turns"):
        count = "SELECT count(*) FROM " + table
        if query(api_db,count) != query(api_copy,count):
            raise RuntimeError("Restored event or booking count differs")
    if query(api_copy,"SELECT count(*) FROM open_writes") != b"0":
        raise RuntimeError("Unexpected outstanding write")
    # Rerun startup schema on the restored, already populated copy.
    ddl = (ROOT/"services"/"api"/"schema.sql").read_bytes()
    docker("exec","-i","-e","PGOPTIONS=-c client_min_messages=warning",LAB+"-db","psql","-Xq","-1","-f","-","-U","postgres","-d",api_copy,
           "-v","ON_ERROR_STOP=1",input=ddl,stdout=subprocess.DEVNULL)
    if query(api_copy,apisql) != record:
        raise RuntimeError("Migration changed the active synthetic commitment")
    print("Synthetic pair restored, appointment tuple and event counts match, startup DDL replayed")


def run(group):
    with ExitStack() as lab:
        docker("network","create","--internal",LAB)
        lab.callback(docker,"network","rm",LAB)
        docker("run","--pull=never","--rm","-d","--name",LAB+"-db","--network",LAB,"--network-alias","db",
               "--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",DB,
               "-c","fsync=off","-c","max_connections=160")
        lab.callback(stop, LAB+"-db")
        ready(LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
        if group=="history":
            service("api",FIXTURE,"run_tests.py","--jobs","6","test_call_history","test_ahead","test_turn_reference","test_reception_memory",
                    "test_model_router","test_general_answers","test_restricted_groq","test_enquiries","test_danger",
                    "test_urgent_screen","test_control","test_navigation","test_visit_focus","test_reception_dialogue")
        if group=="moves":
            service("api",FIXTURE,"run_tests.py","--jobs","6","test_navigation","test_hospital_desk","test_control",
                    "test_danger","test_spoken_time","test_start_booking","test_visit_focus","test_conversation",
                    "test_natural","test_escalation","test_reception_memory","test_reception_dialogue")
        if group=="navigation":
            probe("navigation",MAX_ACTIVE_CALLS=100,MAX_CALLS_PER_MINUTE=500,CALLS_PER_ADDRESS_PER_MINUTE=500)
        if group=="restart":
            for check in ("check_restart.py","check_two_apis.py"):
                service("api",FIXTURE|OFFLINE|{"PGDATABASE":database(),"CALLS_WITHOUT_DEVICE_PER_MINUTE":"1000"},check)
        if group=="contract":
            service("api",FIXTURE,"run_tests.py","--jobs","5","test_decision","test_listening_journey","test_audit_recovery","test_carry_on","test_visit_focus")
        if group=="dialogue":
            service("api",FIXTURE,"run_tests.py","--jobs","6","test_number_said_early","test_reception_dialogue","test_turn_reference","test_office_dialogue","test_danger","test_booking_check",
                    "test_spoken_time","test_escalation","test_control","test_reception_memory","test_visit_focus")
        if group=="repairs":
            service("api",FIXTURE,"run_tests.py","--jobs","6","test_booking_check","test_visit_focus","test_day_wait","test_callbacks","test_control","test_desk","test_provider_budget","test_hardening")
        if group=="provider":
            service("api", FIXTURE, "run_tests.py", "--jobs", "4", "test_model_router", "test_general_answers", "test_restricted_groq", "test_visit_focus", "test_provider_budget", "test_caller_control")
        if group=="conversation":
            service("api",FIXTURE,"run_tests.py","--jobs","8",
                    "test_control","test_ahead","test_dialogue_v2","test_hindi_voice","test_listening",
                    "test_listening_journey","test_model_memory","test_on_behalf","test_reception_dialogue",
                    "test_reception_memory","test_spoken_findings","test_spoken_reply","test_general_answers","test_visit_focus",
                    "test_restricted_groq","test_caller_control","test_urgent_screen","test_enquiries","test_takeover",
                    "test_early_turn","test_clause_coverage","test_turn_plan","test_sources","test_unchecked_speech")
        if group in ("all","smoke"):
            parts = [] if group=="all" else ["test_control","test_general_answers","test_notifications"]
            service("api",FIXTURE,"run_tests.py","--jobs","8",*parts)
            service("voice",{},"-m","unittest","discover")
            service("hospital",dict(HOSPITAL_DB=database()),"-m","unittest","discover")
        if group in ("all","linked","smoke","restore"):
            his_db = database()
            service("hospital",dict(HOSPITAL_DB=his_db,INTEGRATION_KEY="test-integration-key",SIMULATE_DAY="0"),
                    "-m","uvicorn","app:app","--no-access-log","--host","0.0.0.0","--port","8001",
                    extra=["-d","--name",LAB+"-his","--network-alias","synthetic-hospital"])
            lab.callback(stop, LAB+"-his")
            ready(LAB+"-his","python","-c","import socket; socket.create_connection(('127.0.0.1',8001),2).close()")
            api_db = probe("linked",HOSPITAL_API_URL="http://synthetic-hospital:8001",HOSPITAL_API_KEY="test-integration-key")
            if group in ("all","restore"):
                restore_pair(api_db,his_db)
        if group in ("all","race"):
            probe("race",MAX_ACTIVE_CALLS=500,MAX_CALLS_PER_MINUTE=10000,CALLS_PER_ADDRESS_PER_MINUTE=10000)
        if group in ("local-qwen","natural","detours","public-pair","blind","qwen-load","route-compare","route-load"):
            subprocess.run([sys.executable,"-B","-X","utf8",str(ROOT/"tests"/"v3_local_conversations.py")],
                           env={**os.environ,"VOCURA_TEST_LAB":LAB,"V3_DIALOGUE_SET":group},check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group",choices=["all","history","moves","navigation","contract","smoke","linked","restart","dialogue","repairs","race","restore","local-qwen","conversation","provider","natural","detours","public-pair","blind","qwen-load","route-compare","route-load"],default="smoke",nargs="?")
    run(parser.parse_args().group)
