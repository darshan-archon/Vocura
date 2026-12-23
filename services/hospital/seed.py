"""Fictional records for the hospital system: departments, doctors, weekly OPD sessions, about 400 patients and
a lived-in appointment book. A fixed random seed gives the same hospital on every fresh database."""
import random
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")

DEPARTMENTS = [
    # code, name, Hindi name, location, Hindi location, preparation, Hindi preparation
    ("general", "General Medicine", "जनरल मेडिसिन", "Ground floor, Block A", "ग्राउंड फ्लोर, ब्लॉक ए",
     "Bring a list of the medicines you take and any recent test reports.",
     "आप जो दवाइयाँ लेते हैं उनकी सूची और हाल की जाँच रिपोर्ट साथ लाएँ।"),
    ("eye", "Ophthalmology", "नेत्र रोग विभाग", "First floor, Block B", "पहली मंजिल, ब्लॉक बी",
     "Bring your current glasses. Eye drops may blur your vision for a few hours, so please do not drive yourself.",
     "अपना मौजूदा चश्मा साथ लाएँ। आँखों की दवा से कुछ घंटे धुंधला दिख सकता है, इसलिए खुद गाड़ी न चलाएँ।"),
    ("child", "Paediatrics", "बाल रोग विभाग", "Ground floor, Block C", "ग्राउंड फ्लोर, ब्लॉक सी",
     "Bring the child's vaccination card and any earlier prescriptions.",
     "बच्चे का टीकाकरण कार्ड और पुराने पर्चे साथ लाएँ।"),
    ("bone", "Orthopaedics", "हड्डी रोग विभाग", "Second floor, Block A", "दूसरी मंजिल, ब्लॉक ए",
     "Bring any X-rays or scans you have, and wear loose clothing.",
     "आपके पास जो भी एक्स-रे या स्कैन हैं वे साथ लाएँ, और ढीले कपड़े पहनें।"),
    ("ent", "ENT", "नाक, कान, गला विभाग", "First floor, Block C", "पहली मंजिल, ब्लॉक सी",
     "Bring any earlier hearing test reports.",
     "अगर पहले सुनने की जाँच हुई है तो उसकी रिपोर्ट साथ लाएँ।"),
    ("skin", "Dermatology", "त्वचा रोग विभाग", "Second floor, Block B", "दूसरी मंजिल, ब्लॉक बी",
     "Please do not put cream or make-up on the affected skin on the day of your visit.",
     "मुलाकात के दिन प्रभावित त्वचा पर क्रीम या मेकअप न लगाएँ।"),
]

DOCTORS = [
    # code, name, Hindi name, department, qualification, room, OPD weekdays, evening weekdays
    ("rao", "Dr Anil Rao", "डॉ अनिल राव", "general", "MBBS, MD (Medicine)", "A-04", (1, 2, 3, 4, 5, 6), (1, 3, 5)),
    ("iyer", "Dr Kavita Iyer", "डॉ कविता अय्यर", "general", "MBBS, MD (Medicine)", "A-06", (1, 2, 3, 4, 5), (2, 4)),
    ("shah", "Dr Neha Shah", "डॉ नेहा शाह", "eye", "MBBS, MS (Ophthalmology)", "B-11", (1, 2, 3, 4, 5, 6), (2,)),
    ("mehta", "Dr Arjun Mehta", "डॉ अर्जुन मेहता", "eye", "MBBS, DNB (Ophthalmology)", "B-12", (1, 3, 5), (1, 3)),
    ("qureshi", "Dr Farah Qureshi", "डॉ फ़राह क़ुरैशी", "child", "MBBS, MD (Paediatrics)", "C-02", (1, 2, 3, 4, 5, 6), (1, 4)),
    ("menon", "Dr Sunil Menon", "डॉ सुनील मेनन", "child", "MBBS, DCH", "C-03", (2, 4, 6), ()),
    ("singh", "Dr Vikram Singh", "डॉ विक्रम सिंह", "bone", "MBBS, MS (Orthopaedics)", "A-21", (1, 2, 4, 5), (2, 5)),
    ("nair", "Dr Priya Nair", "डॉ प्रिया नायर", "bone", "MBBS, DNB (Orthopaedics)", "A-22", (3, 6), ()),
    ("bose", "Dr Rahul Bose", "डॉ राहुल बोस", "ent", "MBBS, MS (ENT)", "C-14", (1, 2, 3, 4, 5), (3,)),
    ("kapoor", "Dr Meera Kapoor", "डॉ मीरा कपूर", "skin", "MBBS, MD (Dermatology)", "B-24", (1, 2, 4, 5, 6), (4,)),
]

FEMALE = "Aarti Ananya Anjali Asha Deepa Divya Farah Fatima Gauri Geeta Ishita Jaya Kavya Lakshmi Meena Neha Nisha " \
         "Pooja Priya Radha Rekha Rima Ritu Sana Shalini Simran Sneha Sunita Swati Tanvi Usha Vidya Zoya".split()
MALE = "Aakash Abdul Aditya Ajay Amit Anil Arjun Arun Deepak Farhan Gaurav Harish Imran Karan Manoj Mohit Nikhil " \
       "Pankaj Rahul Rajesh Ravi Rohan Sameer Sanjay Suresh Tarun Varun Vijay Vikas Yusuf".split()
SURNAMES = "Agarwal Banerjee Bhat Chauhan Das Desai Fernandes Ghosh Gupta Iyer Jain Joshi Kapoor Khan Kulkarni " \
           "Kumar Malhotra Mehta Mishra Nair Patel Pillai Rao Reddy Saxena Sharma Shaikh Singh Sinha Tiwari Verma Yadav".split()
TESTS = ["Complete blood count", "Blood sugar (fasting)", "Thyroid profile", "Lipid profile", "Urine routine"]


def today():
    return datetime.now(INDIA).date()


def extend_slots(db, start=None, days=21):
    """Open the coming weeks' slots from each doctor's weekly sessions; existing slots are left as they are."""
    start = start or today()
    db.execute("""INSERT INTO slots(doctor_id, starts)
        SELECT s.doctor_id, d + s.starts + n * s.slot_minutes * interval '1 minute'
        FROM schedules s CROSS JOIN generate_series(%s::date, %s::date, interval '1 day') d
        CROSS JOIN LATERAL generate_series(0, (extract(epoch FROM s.ends - s.starts) / 60 / s.slot_minutes)::int - 1) n
        WHERE extract(isodow FROM d) = s.weekday
        ON CONFLICT DO NOTHING""", (start, start + timedelta(days=days)))


# Published doctor gender (synthetic), for callers who ask for a lady or gents doctor.
GENDER = {"rao": "male", "iyer": "female", "shah": "female", "mehta": "male", "qureshi": "female", "menon": "male",
          "singh": "male", "nair": "female", "bose": "male", "kapoor": "female"}


def publish_gender(db):
    for code, gender in GENDER.items():
        db.execute("UPDATE doctors SET gender=%s WHERE code=%s AND gender IS NULL", (gender, code))


def seed(db):
    if db.execute("SELECT 1 FROM departments").fetchone():
        publish_gender(db)  # an existing hospital database gains the published field; nothing else changes
        return False
    rng = random.Random(4121)
    for row in DEPARTMENTS:
        db.execute("""INSERT INTO departments(code,name,name_hi,location,location_hi,preparation,preparation_hi)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""", row)
    for code, name, name_hi, department, qualification, room, days, evenings in DOCTORS:
        doctor = db.execute("""INSERT INTO doctors(code,name,name_hi,department_id,qualification,room)
            SELECT %s,%s,%s,id,%s,%s FROM departments WHERE code=%s RETURNING id""",
                            (code, name, name_hi, qualification, room, department)).fetchone()[0]
        for day in days:
            db.execute("INSERT INTO schedules VALUES (%s,%s,'09:30','13:00',15)", (doctor, day))
        for day in evenings:
            db.execute("INSERT INTO schedules VALUES (%s,%s,'16:00','18:00',15)", (doctor, day))
    publish_gender(db)

    # Patients: households share a phone number, as families do.
    first_day = today()
    phones, patients, children = [], [], []
    for n in range(400):
        if phones and rng.random() < 0.18:
            phone = rng.choice(phones)
        else:
            phone = rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))
            phones.append(phone)
        sex = rng.choice("FM")
        first = rng.choice(FEMALE if sex == "F" else MALE)
        born = first_day - timedelta(days=rng.randint(365, 365 * 85))
        language = "hi" if rng.random() < 0.45 else "en"
        patients.append(db.execute("""INSERT INTO patients(mrn,full_name,date_of_birth,sex,phone,language,created_at)
            VALUES (nextval('mrn_numbers')::text,%s,%s,%s,%s,%s,now() - %s * interval '1 day') RETURNING id""",
            (f"{first} {rng.choice(SURNAMES)}", born, sex, phone, language, rng.randint(20, 900))).fetchone()[0])
        if first_day - born < timedelta(days=365 * 16):
            children.append(patients[-1])

    # The book: busy last fortnight, a third of next week taken, lighter after that.
    extend_slots(db, first_day - timedelta(days=14), 35)
    now = datetime.now(INDIA).replace(tzinfo=None)
    slots = db.execute("""SELECT s.id, s.starts, p.code='child' FROM slots s JOIN doctors d ON d.id=s.doctor_id
        JOIN departments p ON p.id=d.department_id ORDER BY s.starts, s.doctor_id""").fetchall()
    tokens = {}
    for slot, starts, for_children in slots:
        ahead = (starts.date() - first_day).days
        chance = 0.62 if starts < now else 0.33 if ahead <= 7 else 0.1
        if rng.random() >= chance:
            continue
        past = starts < now
        status = rng.choices(["completed", "no-show"], [0.9, 0.1])[0] if past else "booked"
        visit = rng.choices(["new", "follow-up", "referral"], [0.45, 0.4, 0.15])[0]
        token = None
        if status == "completed":
            tokens[starts.date()] = token = tokens.get(starts.date(), 0) + 1
        patient = rng.choice(patients)
        if for_children and patient not in children:
            patient = children[slot % len(children)]    # nobody of 54 sees the children's doctor
        appointment = db.execute("""INSERT INTO appointments(slot_id,patient_id,visit_type,status,source,token,created_at)
            VALUES (%s,%s,%s,%s,'front desk',%s,%s) RETURNING id""",
            (slot, patient, visit, status, token,
             (starts - timedelta(days=rng.randint(1, 10))).replace(tzinfo=INDIA))).fetchone()[0]
        db.execute("UPDATE slots SET status='booked' WHERE id=%s", (slot,))
        if status == "completed":
            db.execute("INSERT INTO bills VALUES (%s,%s,%s)", (appointment, rng.choice([400, 500, 650, 800, 1200]),
                       rng.choices(["settled", "payment due", "processing"], [0.7, 0.2, 0.1])[0]))
            if rng.random() < 0.35:
                db.execute("INSERT INTO lab_orders(appointment_id,test,status) VALUES (%s,%s,%s)",
                           (appointment, rng.choice(TESTS), rng.choice(["processing", "ready for collection"])))
    # A doctor's leave day, as front desks block them.
    db.execute("""UPDATE slots SET status='blocked' WHERE status='open' AND doctor_id=(SELECT id FROM doctors WHERE code='menon')
        AND starts::date=(SELECT min(starts::date) FROM slots WHERE starts::date > %s + 7
                          AND doctor_id=(SELECT id FROM doctors WHERE code='menon'))""", (first_day,))
    return True
