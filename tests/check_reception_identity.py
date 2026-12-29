"""Offline cross-service regression. Run from the repo with both Python dependency sets and local test Postgres.
Use the API test environment (PGHOST=127.0.0.1, PGPORT, PGUSER, PGPASSWORD). No real external providers.
Optional REPLAY_MOBILE and REPLAY_BIRTHDAY override the synthetic transcript data locally.
"""
import os
import re
import sys
from datetime import datetime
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

    def code(patient):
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
    answer = client.post("/api/account/record/code", json={"code": code(patient)}, headers=headers)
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
    say(code(patient))
    assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] == patient
    assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (call,)).fetchone()
    print("PASS registration, phone login, linked booking, two hospital receipts and patient ID verification")

    request = "Book appointment for skin allergy."

    def dermatology_time(reply):
        assert "Dr Meera Kapoor" in reply and "Dermatology" in reply
        clock = re.search(r"\b(\d{1,2}:\d\d [AP]M)\b", reply)
        assert clock, "Expected an available appointment time"
        return datetime.strptime(clock[1], "%I:%M %p").time()

    def replay(phone, birthday, *, old_yes=False, by_id=False, demo=False):
        born = datetime.strptime(re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", birthday), "%d %B, %Y").date()
        who, number = hospital.execute("""INSERT INTO patients(mrn,full_name,date_of_birth,phone)
            VALUES (nextval('mrn_numbers')::text,'Demo Patient',%s,%s) RETURNING id,mrn""", (born, phone)).fetchone()
        call, say = start()
        if old_yes:
            greeting = say("Hello.")
            assert "help" in greeting.lower() and "hello" not in greeting.lower()
        if demo:
            department = say("appointment.").lower()
            assert "department" in department and "mobile" not in department and "patient id" not in department
        preview = say("Dermatologist." if demo else request)
        available = dermatology_time(preview)
        assert "patient id" in preview.lower() and "mobile" in preview.lower()
        assert "Demo" not in preview
        if demo:
            offer = say(f"Patient ID is {number}.")
            assert "mobile" not in offer.lower() and "birth" not in offer.lower()
            assert len(re.findall(r"\b\d{1,2}:\d\d [AP]M\b", offer)) == 1
            assert not hospital.execute("SELECT 1 FROM messages WHERE patient_id=%s AND kind='verification'", (who,)).fetchone()
        elif by_id:
            challenge = say(number)
            assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] is None
            assert "code" in challenge.lower()
            otp = code(who)
            offer = say(otp)
        else:
            lookup = say(phone + ".")
            assert "birth" in lookup.lower() and "is that right" not in lookup.lower()
            assert "Demo" not in lookup
            assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] is None
            # Replay the obsolete number-confirmation turn. It cannot verify identity or book a visit.
            if old_yes:
                say("Yes.")
                assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] is None
            offer = say(birthday + ".")
        assert dermatology_time(offer) == available
        assert db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0] == who
        transcript = " ".join(row[0] for row in db.execute("SELECT said FROM turns WHERE call_id=%s", (call,)))
        assert phone not in transcript and birthday not in transcript
        if by_id:
            assert number not in transcript and (demo or otp not in transcript)
        assert not hospital.execute("SELECT 1 FROM appointments WHERE patient_id=%s", (who,)).fetchone()
        assert not db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (call,)).fetchone()
        assert "confirmed" in say("जी।" if demo else "Yes.").lower()
        receipts = hospital.execute("""SELECT a.id,s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id
            JOIN doctors d ON d.id=s.doctor_id WHERE a.patient_id=%s AND d.code='kapoor'""", (who,)).fetchall()
        assert len(receipts) == 1 and receipts[0][1].time() == available
        assert receipts == db.execute("SELECT his_appointment,starts FROM bookings WHERE call_id=%s AND his_patient=%s",
                                      (call, who)).fetchall()

    replay(os.getenv("REPLAY_MOBILE", "9444433333"), os.getenv("REPLAY_BIRTHDAY", "18th April, 1999"), old_yes=True)
    replay("9444433334", "3rd May, 1990")
    replay("9444433335", "9th June, 1987", by_id=True)
    with patch.dict(os.environ, VOCURA_ENV="development", DEV_NO_PASSWORD="1", VOCURA_DEMO_NO_SMS="1",
                    HOSPITAL_API_URL="http://hospital:8100"):
        replay("9444433336", "20th May, 1986", by_id=True, demo=True)
    print("PASS skin-allergy transcript, shorter mobile fallback, patient ID with code and department-first demo ID alone")


def main():
    if os.getenv("PGHOST") != "127.0.0.1" or not __debug__:
        raise SystemExit("Use a disposable local PostgreSQL server with PGHOST=127.0.0.1 and assertions enabled.")
    root = Path(__file__).resolve().parents[1]
    os.chdir(root / "services" / "api")
    sys.path[:0] = [os.getcwd(), str(root / "services" / "hospital"), str(root / "contracts" / "v2")]
    from run_tests import SETTINGS
    # Keep only OS and local database connection settings. Never inherit live integrations.
    keep = {"PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE",
            "REPLAY_MOBILE", "REPLAY_BIRTHDAY"}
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
