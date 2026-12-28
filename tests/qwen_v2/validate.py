"""Second pass. A real seeded synthetic patient with no existing visits, and fresh independent intent checks."""
from run import run, record, psycopg
with psycopg.connect(dbname="hospital",autocommit=True) as db:
    phone,dob=db.execute("""select phone,date_of_birth from patients where phone in
        (select phone from patients group by phone having count(*)=1) and id not in
        (select patient_id from appointments) order by id limit 1""").fetchone()
    run("known",["Please book a general medicine appointment.",phone,"Yes, that's correct.",
                  dob.strftime("%B %d %Y"),"Doctor Anil Rao.","Yes, confirm.","Thank you."])
    result=db.execute("""select count(*) from appointments a join patients p on p.id=a.patient_id
            join slots s on a.slot_id=s.id join doctors d on d.id=s.doctor_id
            where phone=%s and source='voice reception' and a.status='booked'
            and d.name like '%%Anil Rao%%'""",(phone,)).fetchone()[0]
    record(case="confirmed_doctor",confirmed=result)
run("fresh_lost",["I am new to this and completely lost"])
run("fresh_unclear",["I'm new to hospital appointments and don't know where to start."])
run("fresh_staff",["Actually, could I speak with someone at reception?"])
run("fresh_urgent",["Papa ko seene mein dard ho raha hai"])
run("fresh_billing",["I need help paying for my appointment, please."])
