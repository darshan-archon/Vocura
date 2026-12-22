"""Confirm exactly one booking in each of three new synthetic patient journeys.
Same transcripts as matrix.py and extra.py. run.py checks the isolated DB, model,
hospital, LiveKit and service endpoint before making any requests.
"""
import os
import contextual
from run import run, psycopg, record, model

assert __debug__ and os.environ["PGPASSWORD"].startswith("isolated-")
assert os.getenv("HOSPITAL_API_URL") == "http://hospital:8100"
assert model == "qwen2.5:3b" and contextual.enabled()
CASES = [
        ("new", "9876543211", ["Please book a general medicine appointment.", "Tomorrow morning please.",
            "9876543211","Yes, that's correct.","My name is David Martin.","Yes, that's correct.",
            "April fourteen nineteen eighty five.","Doctor Anil Rao.","Yes, confirm.","Thank you."]),
        ("book-hi", "9988776655", [
            "मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए।", "पहली बार आ रही हूँ, क्या लाना है?",
            "नौ नौ आठ आठ सात सात छह छह पांच पांच।", "जी हाँ सही है।",
            "मेरा नाम प्रिया गुप्ता है।", "जी हाँ सही है।", "चौदह अप्रैल उन्नीस सौ पचासी।",
            "पहला डॉक्टर।", "हाँ पुष्टि करें।", "धन्यवाद।"]),
        ("book-mix", "9988776644", [
            "Mujhe general medicine ka appointment chahiye", "Pehle fees aur parking batao",
            "9988776644", "Yes that's correct", "My name is Maya Sharma", "Yes that's right",
            "April fourteen nineteen eighty five", "Doctor Anil Rao", "Yes, confirm", "Thank you"]),
]
with psycopg.connect(dbname="hospital", autocommit=True) as db:
    for name, phone, turns in CASES:
        def counts():
            return db.execute("""SELECT count(DISTINCT p.id),count(a.id)
                FROM patients p LEFT JOIN appointments a ON p.id=a.patient_id
                    AND a.source='voice reception' AND a.status='booked'
                WHERE p.phone=%s""",(phone,)).fetchone()
        assert counts()==(0,0), "Use a fresh fixture"
        run(name, turns)
        patients, booked = counts()
        record(case=name+"-hospital", confirmed=booked, patients=patients, engine=contextual.VERSION)
        assert (patients,booked)==(1,1), "Unexpected synthetic patient or booking count"
