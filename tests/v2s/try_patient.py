# Registers the next invented patient nobody used yet, and shows the free eye times after 4:30 PM.
import datetime, os, app
PEOPLE = ["Meera Joshi", "Sunita Nair", "Lata Menon", "Radha Iyengar", "Usha Pillai", "Geeta Desai", "Nirmala Shetty", "Vimala Reddy",
          "Savita Kulkarni", "Padma Bhat", "Rekha Mishra", "Indira Ghosh", "Leela Thomas", "Hema Chandran", "Shanta Naik"]
BORN = datetime.date(1955, 4, 14)
WORD = "zero one two three four five six seven eight nine".split()
with app.connect() as db:
    phones = [str(9000012346 + n) for n in range(len(PEOPLE))]
    rows = db.execute("""SELECT a.id, a.status='booked' AND s.starts>%s FROM appointments a JOIN slots s ON s.id=a.slot_id
        JOIN patients p ON p.id=a.patient_id WHERE p.phone=ANY(%s)""", (app.now(), phones)).fetchall()
    for one, booked in rows:
        if booked:
            app.cancel(db, one, "front desk")
    print("IDS:" + ",".join(str(r[0]) for r in rows))
    for n, name in enumerate(PEOPLE):
        phone = str(9000012346 + n)
        known = db.execute("SELECT id FROM patients WHERE phone=%s", (phone,)).fetchall()
        used = known and db.execute("SELECT 1 FROM appointments WHERE patient_id=ANY(%s)", ([r[0] for r in known],)).fetchone()
        if len(known) > 1 or used:
            continue
        if not known:
            app.register(db, name, BORN, phone, "F", "en", "front desk")
        print(f"\n  TEST PATIENT (the mother): {name}\n  Phone: {phone[:5]} {phone[5:]}   say: "
              + " ".join(WORD[int(d)] for d in phone[:5]) + ", " + " ".join(WORD[int(d)] for d in phone[5:])
              + "\n  Born:  14 April 1955\n")
        break
    else:
        print("All invented patients are used. Tell Claude, or say 'new patient' in the call.")
    print("  Free eye times from 4:30 PM:")
    for day, doctor, times in db.execute("""SELECT to_char(s.starts,'Dy DD Mon'), d.name, string_agg(to_char(s.starts,'HH24:MI'), ' ' ORDER BY s.starts)
        FROM slots s JOIN doctors d ON d.id=s.doctor_id JOIN departments p ON p.id=d.department_id
        WHERE p.code='eye' AND s.status='open' AND s.starts>now() AT TIME ZONE 'Asia/Kolkata' AND s.starts::date<=current_date+10
        AND s.starts::time>='16:30' GROUP BY s.starts::date, 1, 2 ORDER BY s.starts::date""").fetchall():
        print(f"    {day}  {doctor}  {times}")
    if os.environ.get("DRY"):
        db.rollback()
        print("  (dry run: nothing was kept)")
