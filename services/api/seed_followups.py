"""Demo follow-ups for the Messages page: fictional patients, asked on WhatsApp a few days after a visit how they feel, told
that a report is ready, or reminded that they are due back.

Each one belongs to a visit the hospital system really has as completed, by one of its fictional seed patients, so the
name, MRN, doctor and time all agree with the record. "Coming back" is shown only when that visit is in the book.
Answers are the options of the message, tapped. The numbers begin with 5, which no Indian mobile does, so nothing can
reach a phone. That is also how they are told apart and taken out again.

    docker compose run --rm tools seed_followups.py            add them (replaces the earlier demo ones)
    docker compose run --rm tools seed_followups.py --remove   take them out
"""
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg

from checkins import AFTER, EARLY, MORNING
from seed_calls import hospital_db

INDIA = ZoneInfo("Asia/Kolkata")
SEED_PATIENTS = 400                     # services/hospital/seed.py makes these; later ones were registered on calls
DEMO = "915550100"

# department, whether they already have another visit with this doctor, what they tapped, minutes after they were asked
STORIES = (
    ("General Medicine", False, "waiting", None),
    ("General Medicine", False, "waiting", None),
    ("ENT", False, "waiting", None),
    ("General Medicine", False, "better", 35),
    ("General Medicine", False, "better", 12),
    ("General Medicine", True, "same", 95),
    ("General Medicine", False, "asked", None),
    ("Orthopaedics", False, "same", 140),
    ("Dermatology", False, "better", 210),
    ("Paediatrics", False, "better", 22),
    ("Ophthalmology", False, "asked", None),
)

# kind, topic at the hospital, label, department, days from today to the date, repeats every so many months, what became of it
CARE = (
    ("report", None, "Thyroid profile", "General Medicine", 0, None, "asked"),
    ("report", None, "Lipid profile", "General Medicine", 0, None, "asked"),
    ("return", "visit", "Follow-up visit", "Orthopaedics", 9, None, "waiting"),
    ("return", "visit", "Follow-up visit", "Dermatology", 2, None, "asked"),
    ("long-term", "diabetes", "Diabetes check-up", "General Medicine", 12, 3, "waiting"),
    ("long-term", "blood-pressure", "Blood pressure check-up", "General Medicine", 5, 6, "asked"),
    ("vaccine", "mmr", "MMR vaccine", "Paediatrics", 10, None, "waiting"),
    ("vaccine", "typhoid", "Typhoid vaccine", "Paediatrics", 6, None, "asked"),
)


def visits(taken):
    """Completed visits of the last six days, newest first."""
    with hospital_db() as db:
        rows = db.execute("""SELECT a.id,p.id,p.full_name,p.mrn,p.language,
                d.id,d.name,d.name_hi,dep.name,s.starts,n.id,n.starts
            FROM appointments a JOIN slots s ON s.id=a.slot_id JOIN patients p ON p.id=a.patient_id
            JOIN doctors d ON d.id=s.doctor_id JOIN departments dep ON dep.id=d.department_id
            LEFT JOIN LATERAL (SELECT x.id,y.starts FROM appointments x JOIN slots y ON y.id=x.slot_id
                WHERE x.patient_id=p.id AND y.doctor_id=d.id AND x.status='booked' AND y.starts>s.starts ORDER BY y.starts LIMIT 1) n ON true
            WHERE a.status='completed' AND p.id<=%s AND s.starts>(now() AT TIME ZONE 'Asia/Kolkata')-interval '6 days'
            ORDER BY s.starts DESC""", (SEED_PATIENTS,)).fetchall()
    keys = ("id", "patient", "name", "mrn", "language", "doctor_id", "doctor", "doctor_hi", "department", "at", "next", "next_at")
    return [v for v in (dict(zip(keys, row)) for row in rows) if v["patient"] not in taken]


def remove(db):
    ours = [int(source.split(":")[0].split("-")[1]) for (source,) in db.execute(
        "SELECT source FROM checkins WHERE phone LIKE %s AND source LIKE 'recall-%%'", (DEMO + "%",))]
    with hospital_db() as hospital:
        hospital.execute("UPDATE recalls SET cancelled_at=now() WHERE id=ANY(%s) AND cancelled_at IS NULL", (ours,))
    return db.execute("DELETE FROM checkins WHERE phone LIKE %s", (DEMO + "%",)).rowcount


def seed(db):
    # Never someone who is linked to a real WhatsApp chat, or who already has a check-in of their own.
    taken = {row[0] for row in db.execute("""SELECT his_patient FROM whatsapp_people WHERE his_patient IS NOT NULL
        UNION SELECT his_patient FROM whatsapp_follows WHERE his_patient IS NOT NULL UNION SELECT patient FROM checkins""")}
    now, book, names, added = datetime.now(INDIA), visits(taken), set(), 0
    for number, (department, back, state, minutes) in enumerate(STORIES):
        for visit in book:
            due = datetime.combine(visit["at"].date() + timedelta(days=AFTER), time(MORNING), INDIA)
            answered = due + timedelta(minutes=minutes) if minutes else None
            fits = due > now + timedelta(days=1) if state == "waiting" else (answered or due) < now
            if (visit["department"], bool(visit["next"])) == (department, back) and visit["name"] not in names and fits:
                break
        else:
            print(f"No visit fits: {department}, {state}")
            continue
        names.add(visit["name"])
        asked = None if state == "waiting" else due
        db.execute("""INSERT INTO checkins(appointment,patient,patient_name,mrn,phone,language,doctor_id,doctor,doctor_hi,visit_at,state,
                due_at,asked_at,asked_by,answered_at,booked,booked_for)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                   (visit["id"], visit["patient"], visit["name"], visit["mrn"], f"{DEMO}{100 + number}", visit["language"], visit["doctor_id"],
                    visit["doctor"], visit["doctor_hi"], visit["at"], state, due, asked, asked and "Vocura", answered, visit["next"], visit["next_at"]))
        added += 1
    return added + care(db, book, names, now)


def care(db, book, names, now):
    """Reports and reminders. The dates to be seen again are also noted at the hospital, so that the record says the same."""
    added = 0
    for number, (kind, topic, label, department, days, every, state) in enumerate(CARE):
        visit = next((v for v in book if v["department"] == department and not v["next"] and v["name"] not in names), None)
        if not visit:
            print(f"No visit fits: {kind}, {department}")
            continue
        names.add(visit["name"])
        due = now.date() + timedelta(days=days)
        with hospital_db() as hospital:
            if kind == "report":
                known = hospital.execute("SELECT id,test FROM lab_orders WHERE appointment_id=%s ORDER BY id LIMIT 1", (visit["id"],)).fetchone()
                item, label = known or hospital.execute("""INSERT INTO lab_orders(appointment_id,test,status) VALUES (%s,%s,'ready for collection')
                    RETURNING id,test""", (visit["id"], label)).fetchone()
                hospital.execute("UPDATE lab_orders SET status='ready for collection', updated_at=now() WHERE id=%s", (item,))
            else:
                item = hospital.execute("""INSERT INTO recalls(appointment_id,kind,topic,due,every_months) VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT (appointment_id,kind,topic) WHERE cancelled_at IS NULL DO UPDATE SET due=excluded.due RETURNING id""",
                                        (visit["id"], kind, topic, due, every)).fetchone()[0]
        early = datetime.combine(due - timedelta(days=EARLY.get(kind, 1)), time(MORNING), INDIA)
        sent = None if state == "waiting" else min(early, now - timedelta(hours=2))
        db.execute("""INSERT INTO checkins(kind,source,label,label_hi,care_on,patient,patient_name,mrn,phone,language,doctor_id,doctor,doctor_hi,
                visit_at,state,due_at,asked_at,asked_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'en',%s,%s,%s,%s,%s,%s,%s,%s)""",
                   (kind, f"{'lab' if kind == 'report' else 'recall'}-{item}:{due}", label, label, due, visit["patient"], visit["name"], visit["mrn"],
                    f"{DEMO}{200 + number}", visit["doctor_id"], visit["doctor"], visit["doctor_hi"], visit["at"], state, early, sent, sent and "Vocura"))
        added += 1
    return added


if __name__ == "__main__":
    with psycopg.connect() as connection:
        gone = remove(connection)
        print(f"Removed {gone} demo follow-ups." if "--remove" in sys.argv else f"Added {seed(connection)} demo follow-ups.")
