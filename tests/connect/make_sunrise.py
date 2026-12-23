"""Fill the fictional Sunrise hospital (sunrise.sql) with patients and a lived-in appointment book.

    HOSPITAL_SOURCE_URL=mysql://... python make_sunrise.py [patients]"""
import os
import random
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.environ.get("HOSPITAL_CODE") or str(Path(__file__).resolve().parents[2] / "services" / "hospital"))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from seed import FEMALE, INDIA, MALE, SURNAMES
from source import DRIVERS

rng = random.Random(77)
people = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
address = make_url(os.environ["HOSPITAL_SOURCE_URL"])
engine = create_engine(address.set(drivername=DRIVERS.get(address.drivername, address.drivername)))
now = datetime.now(INDIA).replace(tzinfo=None, second=0, microsecond=0)
with engine.begin() as db:
    script = re.sub(r"--.*", "", (Path(__file__).parent / "sunrise.sql").read_text(encoding="utf-8"))
    for statement in filter(str.strip, script.split(";\n")):
        db.exec_driver_sql(statement.strip().rstrip(";").replace("%", "%%"))
    hours = [(f"D{d:03}", day, a, b, m) for d in range(1, 10) for day in range(2, 8) if (d + day) % 4
             for a, b, m in ([("10:00", "13:00", 20)] + ([("17:00", "19:00", 20)] if (d + day) % 3 == 0 else []))]
    db.execute(text("INSERT INTO opd_session VALUES (:a,:b,:c,:d,:e)"), [dict(zip("abcde", h)) for h in hours])
    db.execute(text("INSERT INTO doctor_leave VALUES ('D004', :a, :b)"), {"a": (now + timedelta(days=3)).date(), "b": (now + timedelta(days=5)).date()})
    known = []
    for n in range(1, people + 1):
        sex = rng.choice("FM")
        number = rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))
        shown = rng.choice([number, "+91" + number, "+91-" + number[:5] + " " + number[5:], "0" + number])
        known.append({"u": f"SMH-{n:06}", "n": f"{rng.choice(SURNAMES).upper()}, {rng.choice(FEMALE if sex == 'F' else MALE)}", "m": shown,
                      "b": (now - timedelta(days=rng.randint(200, 31000))).date(), "g": "Female" if sex == "F" else "Male",
                      "l": rng.choice(["English", "Hindi"])})
    db.execute(text("INSERT INTO patient_master(uhid,pat_name,mobile_no,birth_dt,gender,lang_pref) VALUES (:u,:n,:m,:b,:g,:l)"), known)
    book = []
    for offset in range(-14, 15):
        day = (now + timedelta(days=offset)).date()
        for doctor, weekday, start, end, minutes in hours:
            if weekday != day.isoweekday() % 7 + 1:
                continue
            at, last = datetime.fromisoformat(f"{day} {start}"), datetime.fromisoformat(f"{day} {end}")
            while at < last:
                if rng.random() < (.6 if at < now else .35 if offset < 7 else .1):
                    book.append({"d": doctor, "y": day, "t": at.strftime("%H:%M:%S"), "u": rng.choice(known)["u"],
                                 "s": rng.choices("DN", [9, 1])[0] if at < now else "S", "v": rng.choice(["NW", "FU", "RF"])})
                at += timedelta(minutes=minutes)
    db.execute(text("INSERT INTO opd_appointment(doc_no,appt_dt,appt_tm,uhid,stat,vtype) VALUES (:d,:y,:t,:u,:s,:v)"), book)
    db.execute(text("INSERT INTO opd_bill(appt_no,net_amt,paid_yn) SELECT appt_no, 600, IF(appt_no % 4 = 0, 'N', 'Y') FROM opd_appointment WHERE stat='D'"))
    db.execute(text("INSERT INTO lab_request(appt_no,test_nm,ready_yn) SELECT appt_no, 'Lipid profile', IF(appt_no % 2 = 0, 'Y', 'N') FROM opd_appointment WHERE stat='D' AND appt_no % 3 = 0"))
print(f"Sunrise: {people} patients, {len(book)} visits, {len(hours)} weekly sessions")
