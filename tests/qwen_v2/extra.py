"""Exercise the actual new patient flow and verify the hospital-side write."""
from run import run, record, psycopg
with psycopg.connect(dbname="hospital",autocommit=True) as db:
    def count():
        return db.execute("""select count(*) from appointments a join patients p on p.id=a.patient_id
            where phone='9876543211' and source='voice reception' and status='booked'""").fetchone()[0]
    assert count()==0
    run("new",["Please book a general medicine appointment.", "Tomorrow morning please.",
            "9876543211","Yes, that's correct.","My name is David Martin.","Yes, that's correct.",
            "April fourteen nineteen eighty five.","Doctor Anil Rao.","Yes, confirm.","Thank you."])
    record(case="hospital",confirmed=count())
run("refuse",["Book an appointment","I don't want to share my number","Where can I park?"])
run("planning",["Book an appointment","I'm trying to figure out the logistics for my mother",
    "We are both struggling to figure it out","Could we bring a companion?","I don't feel comfortable reading that out"])
run("repeat_bad",["Book an appointment","9876543210","Yes, that's correct.","April fourteen nineteen eighty five.","Doctor Anil Rao."])
