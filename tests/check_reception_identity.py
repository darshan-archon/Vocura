"""Offline cross-service regression. Run from the repo with both Python dependency sets and local test Postgres.
Use the API test environment (PGHOST=127.0.0.1, PGPORT, PGUSER, PGPASSWORD). No real external providers.
"""
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
from fastapi.testclient import TestClient


def exercise(client, db, hospital):
    def start(**kwargs):
        admission = client.post("/api/calls", **kwargs)
        admission.raise_for_status()
        call = admission.json()["call"]

        def say(text):
            reply = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                json={"call_id": call, "turn_id": str(uuid4()), "text": text})
            reply.raise_for_status()
            return reply.json()["reply"]
        return call, say

    def code():
        body = hospital.execute("""SELECT body FROM messages WHERE patient_id=%s AND kind='verification'
            ORDER BY id DESC LIMIT 1""", (patient,)).fetchone()[0]
        return re.search(r"\d{6}", body)[0]

    _, say = start()
    assert "Priya" in say("New patient, I'm Priya Patel, my mobile is 9876528031, born 14 May 1998. Book Dr Anil Rao")
    assert "registered" in say("yes")
    assert "confirmed" in say("yes confirm")
    patient, mrn = hospital.execute("SELECT id,mrn FROM patients WHERE phone='9876528031'").fetchone()
    login = client.post("/api/account/phone", json={"phone": "9876528031", "date_of_birth": "1998-05-14"})
    login.raise_for_status()
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    answer = client.post("/api/account/record/code", json={"code": code()}, headers=headers)
    assert answer.json()["state"] == "linked"
    _, say = start(headers=headers)
    assert "Dr Neha Shah" in say("Book a visit with Dr Neha Shah")
    assert "confirmed" in say("yes")
    actual = hospital.execute("""SELECT a.id,s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE a.patient_id=%s ORDER BY a.id""", (patient,)).fetchall()
    local = db.execute("""SELECT his_appointment,starts FROM bookings WHERE his_patient=%s
        ORDER BY his_appointment""", (patient,)).fetchall()
    assert actual == local and len(actual) == 2 and actual[0][1] != actual[1][1]
    call, say = start()
    assert "code" in say("My patient ID is " + mrn + ", book Dr Anil Rao")
    assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] is None
    say(code())
    assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] == patient
    assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (call,)).fetchone()
    print("PASS registration, phone login, linked booking, two hospital receipts and patient ID verification")


def main():
    if os.getenv("PGHOST") != "127.0.0.1" or not __debug__:
        raise SystemExit("Use a disposable local PostgreSQL server with PGHOST=127.0.0.1 and assertions enabled.")
    root = Path(__file__).resolve().parents[1]
    os.chdir(root / "services" / "api")
    sys.path[:0] = [os.getcwd(), str(root / "services" / "hospital"), str(root / "contracts" / "v2")]
    from run_tests import SETTINGS
    # Keep only OS and local database connection settings. Never inherit live integrations.
    keep = {"PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    ident, key = uuid4().hex, uuid4().hex
    hdb, adb = "test_hospital_" + ident, "test_reception_" + ident
    env.update(SETTINGS)
    env.update(HOSPITAL_DB=hdb, PGDATABASE=adb, HOSPITAL_API_URL="http://hospital.test", INTEGRATION_KEY=key,
               SIMULATE_DAY="0", HOSPITAL_API_KEY=key, VOCURA_CONVERSATION_ENGINE="unified",
               SERVICE_TOKEN=uuid4().hex, LIVEKIT_API_KEY="test", LIVEKIT_API_SECRET=uuid4().hex,
               RECEPTION_LOGIN="reception", SUPERVISOR_LOGIN="supervisor",
               RECEPTION_PASSWORD=uuid4().hex, SUPERVISOR_PASSWORD=uuid4().hex)
    with patch.dict(os.environ, env, clear=True):
        import app as hospital
        import hospital_link
        from main import app
        from synthetic_media import SpokenClient
        with psycopg.connect(dbname="postgres", autocommit=True) as admin:
            created = []
            try:
                for name in (hdb, adb):
                    admin.execute("CREATE DATABASE " + name)
                    created.append(name)
                with TestClient(hospital.app) as his:
                    def dispatch(request):
                        url = request.url.raw_path.decode("ascii")
                        response = his.request(request.method, url, headers=request.headers, content=request.content)
                        return httpx.Response(response.status_code, content=response.content)

                    with (patch.object(hospital_link, "transport", httpx.MockTransport(dispatch)),
                          SpokenClient(app) as client, patch("main.booking_intent", return_value="book"),
                          psycopg.connect(autocommit=True) as db, hospital.connect(autocommit=True) as records):
                        hospital_link.step(full=True)
                        exercise(client, db, records)
            finally:
                for name in created:
                    admin.execute("DROP DATABASE " + name + " WITH (FORCE)")


if __name__ == "__main__":
    main()
