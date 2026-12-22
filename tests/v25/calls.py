"""Whole calls, start to finish, through the real API: python -uB /v25/calls.py <name> [name...]. Isolated stack only."""
import json, os, random, sys, time, uuid
import httpx, psycopg

BASE = os.getenv("V25_BASE", "http://127.0.0.1:8000")
TOKEN = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
with psycopg.connect(dbname=os.getenv("HOSPITAL_DB", "hospital")) as h:
    phone, born, first = random.choice(h.execute("""SELECT min(phone), min(date_of_birth), min(split_part(full_name,' ',1)) FROM patients
        GROUP BY phone HAVING count(*)=1 ORDER BY 1 LIMIT 60""").fetchall())
new = "9" + "".join(random.choice("0123456789") for _ in range(8)) + "3"
other = "9" + "".join(random.choice("0123456789") for _ in range(8)) + "3"   # `new` becomes a registered patient
dob = f"{born.day} {born:%B %Y}"
CALLS = {
    "failed_call": ["Can you book appointment for me?", "I have not registered before.", "I have not registered before.", "I told you.",
                    f"Okay, {new}", "Yeah, that's correct.", "Just Rohan.", "Sharma.", "Yes.", "12 March 1985", "I need an eye doctor.",
                    "I don't mind, anyone.", "That's too early for me.", "Okay, that works. Please book it."],
    "existing": ["Hi, I need to see a doctor for my mother.", "Can I give my number?", f"{phone}", "Yes that's right.", "Why do you need that?",
                 dob, "Skin.", "whoever is free first", "How much will it cost?", "What about Friday?", "Yes please."],
    "changes_mind": ["I'd like an appointment in cardiology.", "Yes, okay.", "Where can I park?", f"it's {new}", "No, the last digit is 7.", "yes",
                     "What do you mean?", "Meera Nair", "It's Mira, not Meera.", "yes", "fifth of June 1990", "earliest",
                     "Let me check with my husband.", "Actually no.", "Tomorrow afternoon?", "sure, go ahead"],
    "problem": ["Hello, my eyes have been blurry for a week, can I see someone?", "Yes, book it please.", f"{phone}", "yes", dob, "Which one is better?", "Either is fine.",
                "I can't make it then.", "Friday morning.", "The second one.", "Yes."],
    "disputed": ["Book an appointment", phone, "change the fourth digit", "Where can I park?", "yes", phone, "yes"],
    "switches": ["I want to book an appointment.", phone, "Actually, I want to move my appointment to Friday.", "yes", dob],
    "backs_out": ["I want to see a doctor.", phone, "yes", dob, "ENT", "anyone", "Actually no, leave it.", "What are the visiting hours?", "Thanks, bye."],
    "switches2": ["I want to book a visit.", phone, "Oh wait, I need to cancel the one I have.", "yes", dob],
    "names": ["I need an appointment.", other, "yes", "Doctor Anil Rao", "my name is meera joshi", "yes", "3 May 1991"],
    "stops": ["I want to book a visit.", "I'd rather not give my number.", "Forget it, I don't want to book.", "What are the visiting hours?", "Thank you, bye."],
    "hindi": ["मुझे अपॉइंटमेंट बुक करनी है।", "मैं पहली बार आ रहा हूँ।", new, "हाँ यही नंबर है।", "मेरा नाम रोहन शर्मा है।", "हाँ", "12 मार्च 1985",
              "आँखों के डॉक्टर", "कोई भी चलेगा", "थोड़ा देर से मिलेगा?", "हाँ बुक कर दीजिए"],
}
with httpx.Client(timeout=90) as c, psycopg.connect(autocommit=True) as db:
    for name in sys.argv[1:]:
        made = c.post(BASE + "/api/calls", json={"language": "hi-IN" if name == "hindi" else "en-IN", "device": uuid.uuid4().hex}).json()
        call = made["call"]
        print(f"\n=== {name}")
        for text in CALLS[name]:
            t = time.monotonic()
            r = c.post(BASE + "/internal/turn", headers=TOKEN, json={"call_id": call, "turn_id": str(uuid.uuid4()), "text": text, "bilingual": True})
            took = time.monotonic() - t
            d = (db.execute("SELECT dialogue FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (call,)).fetchone() or [{}])[0] or {}
            print(f"  C: {text}\n  V: {r.json().get('reply') if r.status_code == 200 else r.text}   [{took:.1f}s {d.get('step','-')}/{d.get('heard_as','-')}/{d.get('voiced','-')}]", flush=True)
        print("  booked:", db.execute("SELECT starts::text FROM bookings WHERE call_id=%s AND cancelled_at IS NULL", (call,)).fetchall(),
              "staff:", db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (call,)).fetchall())
        c.post(f"{BASE}/api/calls/{call}/end", json={"secret": made["close_secret"]})
