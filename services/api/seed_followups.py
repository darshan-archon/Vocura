"""Demo follow-ups for the Messages page: what fictional patients answered when WhatsApp asked how they feel after a visit.

Each one belongs to a visit the hospital system really has as completed, by one of its fictional seed patients, so the
name, MRN, doctor and time all agree with the record. "Coming back" is shown only when that visit is in the book.
Nothing is sent: every one is already asked, and the numbers begin with 5, which no Indian mobile does. That is also how
they are told apart and taken out again.

    docker compose run --rm tools seed_followups.py            add them (replaces the earlier demo ones)
    docker compose run --rm tools seed_followups.py --remove   take them out
"""
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from seed_calls import hospital_db

INDIA = ZoneInfo("Asia/Kolkata")
SEED_PATIENTS = 400                     # services/hospital/seed.py makes these; later ones were registered on calls
DEMO = "915550100"
DESK = "arun.demo"
ADULT, CHILD, ANY = (18, 120), (0, 12), (0, 120)

# department, language, age, coming back, state, needs, handled by staff, when they answered, their words.
# When: minutes after they were asked, or the hour and minute yesterday for those still waiting for somebody.
STORIES = (
    ("Orthopaedics", "hi", (45, 120), False, "worse", "worse", False, (20, 40), "घुटने का दर्द कल से और बढ़ गया है, सीढ़ी चढ़ना मुश्किल हो रहा है"),
    ("Dermatology", "en", ADULT, False, "same", "concern", False, (18, 15), "The itching is still there. Should I keep using the same cream?"),
    ("Orthopaedics", "en", ADULT, False, "wrote", "staff", False, (17, 5), "Can someone call me? I want to ask about my physiotherapy timings"),
    ("General Medicine", "hi", ADULT, True, "same", None, False, 95, None),
    ("Paediatrics", "en", CHILD, True, "better", None, False, 22, "Her fever is gone and she is eating well now, thank you doctor"),
    ("ENT", "hi", ADULT, False, "better", None, False, 48, "कान का दर्द अब बिल्कुल ठीक है, धन्यवाद"),
    ("Ophthalmology", "en", ADULT, False, "same", "concern", True, 130, "Eyes still get dry in the evening, is that normal?"),
    ("General Medicine", "en", ADULT, False, "better", None, False, 35, "Much better now, thank you"),
    ("Dermatology", "hi", ADULT, False, "better", None, False, 210, "Pehle se kaafi aaram hai"),
    ("ENT", "en", ADULT, False, "asked", None, False, None, None),
    ("Orthopaedics", "en", ADULT, False, "asked", None, False, None, None),
    ("Paediatrics", "en", CHILD, False, "better", None, False, 64, None),
)


def visits(taken):
    """Completed visits of the last six days whose patient would have been asked by now, newest first."""
    with hospital_db() as db:
        rows = db.execute("""SELECT a.id,p.id,p.full_name,p.mrn,p.language,extract(year FROM age(p.date_of_birth))::int,
                d.id,d.name,d.name_hi,dep.name,s.starts,n.id,n.starts
            FROM appointments a JOIN slots s ON s.id=a.slot_id JOIN patients p ON p.id=a.patient_id
            JOIN doctors d ON d.id=s.doctor_id JOIN departments dep ON dep.id=d.department_id
            LEFT JOIN LATERAL (SELECT x.id,y.starts FROM appointments x JOIN slots y ON y.id=x.slot_id
                WHERE x.patient_id=p.id AND y.doctor_id=d.id AND x.status='booked' AND y.starts>s.starts ORDER BY y.starts LIMIT 1) n ON true
            WHERE a.status='completed' AND p.id<=%s AND s.starts>(now() AT TIME ZONE 'Asia/Kolkata')-interval '6 days'
            ORDER BY s.starts DESC""", (SEED_PATIENTS,)).fetchall()
    keys = ("id", "patient", "name", "mrn", "language", "age", "doctor_id", "doctor", "doctor_hi", "department", "at", "next", "next_at")
    return [v for v in (dict(zip(keys, row)) for row in rows) if v["patient"] not in taken]


def remove(db):
    return db.execute("DELETE FROM checkins WHERE phone LIKE %s", (DEMO + "%",)).rowcount


def seed(db):
    # Never someone who is linked to a real WhatsApp chat, or who already has a check-in of their own.
    taken = {row[0] for row in db.execute("""SELECT his_patient FROM whatsapp_people WHERE his_patient IS NOT NULL
        UNION SELECT his_patient FROM whatsapp_follows WHERE his_patient IS NOT NULL UNION SELECT patient FROM checkins""")}
    now, book, names, added = datetime.now(INDIA), visits(taken), set(), 0
    for number, (department, language, (young, old), back, state, needs, handled, when, words) in enumerate(STORIES):
        for visit in book:
            asked = datetime.combine(visit["at"].date() + timedelta(days=1), time(10), INDIA)
            if when is None:
                answered = None
            elif isinstance(when, tuple):
                answered = datetime.combine(now.date() - timedelta(days=1), time(*when), INDIA)
            else:
                answered = asked + timedelta(minutes=when)
            if (visit["department"], visit["language"], bool(visit["next"])) == (department, language, back) and young <= visit["age"] <= old \
                    and visit["name"] not in names and asked < (answered or now - timedelta(minutes=30)) <= now - timedelta(minutes=30):
                break
        else:
            print(f"No visit fits: {department}, {language}, {state}")
            continue
        names.add(visit["name"])
        closed = answered + timedelta(minutes=12) if handled else None
        db.execute("""INSERT INTO checkins(appointment,patient,patient_name,mrn,phone,language,doctor_id,doctor,doctor_hi,visit_at,state,needs,said,
                due_at,asked_at,asked_by,answered_at,booked,booked_for,owner,closed_at,closed_by,created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'Vocura',%s,%s,%s,%s,%s,%s,%s)""",
                   (visit["id"], visit["patient"], visit["name"], visit["mrn"], f"{DEMO}{100 + number}", language, visit["doctor_id"], visit["doctor"],
                    visit["doctor_hi"], visit["at"], state, needs, Jsonb([{"at": answered.isoformat(), "words": words}] if words else []),
                    asked, asked, answered, visit["next"], visit["next_at"], DESK if handled else None, closed, DESK if handled else None,
                    visit["at"].replace(tzinfo=INDIA)))
        added += 1
    return added


if __name__ == "__main__":
    with psycopg.connect() as connection:
        gone = remove(connection)
        print(f"Removed {gone} demo follow-ups." if "--remove" in sys.argv else f"Added {seed(connection)} demo follow-ups.")
