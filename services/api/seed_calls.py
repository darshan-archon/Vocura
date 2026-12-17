"""A few earlier calls for the Calls page, so a fresh demo is not empty.

Each conversation runs through Vocura's real turn handler against the hospital system (the same path a phone call
takes), so the transcript, the steps, the booking and the hospital's own records all agree. The lines are then spaced
like a spoken call and the call is moved back to the time below. Callers are the hospital's fictional seed patients.
The one urgent call is written directly, so no desk or phone is alerted. Every call made here is marked `seeded`.

    docker compose run --rm tools seed_calls.py            add them
    docker compose run --rm tools seed_calls.py --remove   take them out

The `tools` service has the hospital database login as well as Vocura's; the API itself does not.
"""
import os
import re
import sys
from datetime import datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import psycopg

import hospital_link
from redact import redact, spoken_back

INDIA = ZoneInfo("Asia/Kolkata")
API = os.environ.get("VOCURA_API_URL", "http://127.0.0.1:8000")
WORDS = "zero one two three four five six seven eight nine".split()
HINDI = "शून्य एक दो तीन चार पांच छह सात आठ नौ".split()
MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]


def hospital_db():
    return psycopg.connect(dbname=os.environ.get("HOSPITAL_DB", "hospital"), user=os.environ.get("HOSPITAL_PGUSER"),
                           password=os.environ.get("HOSPITAL_PGPASSWORD"))


def caller(patient):
    """Phone and date of birth of a fictional seed patient, as the caller would say them."""
    with hospital_db() as db:
        phone, born, name = db.execute("SELECT phone, date_of_birth, full_name FROM patients WHERE id=%s", (patient,)).fetchone()
    return {"id": patient, "name": name, "phone": " ".join(WORDS[int(d)] for d in phone),
            "phone_hi": " ".join(HINDI[int(d)] for d in phone), "born": f"{born.day} {born:%B} {born.year}",
            "born_hi": f"{born.day} {MONTHS_HI[born.month - 1]} {born.year}"}


def latest_code(patient):
    with hospital_db() as db:
        body = db.execute("""SELECT body FROM messages WHERE patient_id=%s AND kind='verification'
            ORDER BY id DESC LIMIT 1""", (patient,)).fetchone()[0]
    return " ".join(WORDS[int(d)] for d in re.search(r"\d{6}", body).group())


def at(days_ago, hour, minute):
    day = datetime.now(INDIA).date() - timedelta(days=days_ago)
    return datetime.combine(day, time(hour, minute), INDIA)


class Call:
    def __init__(self, client, language="en-IN"):
        self.client = client
        made = client.post("/api/calls", json={"language": language})
        made.raise_for_status()
        self.id = made.json()["call"]
        with psycopg.connect() as db:
            db.execute("UPDATE calls SET seeded=true WHERE id=%s", (self.id,))

    def say(self, text):
        reply = self.client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                 json={"call_id": self.id, "turn_id": str(uuid4()), "text": text})
        reply.raise_for_status()
        answer = reply.json()["reply"]
        print(f"   caller: {redact(text)[:70]}\n   vocura: {spoken_back(answer)[:110]}")
        return answer

    def end(self, when):
        """Close the call, space its lines like speech, and move it back to `when`."""
        with psycopg.connect() as db:
            db.execute("UPDATE calls SET closed_at=clock_timestamp() WHERE id=%s", (self.id,))
            db.execute("UPDATE handoffs SET ended_at=coalesce(ended_at, clock_timestamp()) WHERE call_id=%s AND resolved_at IS NULL", (self.id,))
            turns = db.execute("""SELECT turn_id, at, coalesce(length(said), 0), coalesce(length(reply), 0) FROM turns
                WHERE call_id=%s ORDER BY at""", (self.id,)).fetchall()
            opened = db.execute("SELECT opened_at FROM calls WHERE id=%s", (self.id,)).fetchone()[0]
            moved, clock, previous = [], when + timedelta(seconds=6), 0
            for turn, old, said, reply in turns:
                clock += timedelta(seconds=3 + said // 12 + previous // 15)  # Vocura's last line, then the caller speaking
                moved.append((old, clock))
                db.execute("UPDATE turns SET at=%s WHERE call_id=%s AND turn_id=%s", (clock, self.id, turn))
                previous = reply
            ended = clock + timedelta(seconds=4 + previous // 15)

            def shifted(value):
                base = [(old, new) for old, new in moved if old <= value]
                old, new = base[-1] if base else (opened, when)
                return new + (value - old)
            for seq, value in db.execute("SELECT seq, at FROM call_events WHERE call_id=%s", (self.id,)).fetchall():
                db.execute("UPDATE call_events SET at=%s WHERE seq=%s", (shifted(value), seq))
            for column in ("requested_at", "accepted_at", "triage_at", "joined_at", "ended_at", "resolved_at", "fallback_at"):
                db.execute(f"UPDATE handoffs SET {column}=%s WHERE call_id=%s AND {column} IS NOT NULL",
                           (ended - timedelta(seconds=2), self.id))
            db.execute("UPDATE day_requests SET created_at=%s WHERE call_id=%s", (ended, self.id))
            db.execute("UPDATE calls SET opened_at=%s, closed_at=%s WHERE id=%s", (when, ended, self.id))


def urgent_call(when):
    """Written directly: a caller with chest pain, every desk alerted, a staff member joined in 40 seconds."""
    call = str(uuid4())
    said = [("Hello, my father has very bad chest pain and he is sweating a lot", None),
            ("Yes, we are at home. Please hurry.", None)]
    with psycopg.connect() as db:
        db.execute("""INSERT INTO calls(id, opened_at, closed_at, clinic, language, channel, seeded)
            SELECT %s, %s, %s, id, 'en-IN', 'web', true FROM clinics WHERE active ORDER BY his_doctor NULLS LAST LIMIT 1""",
                   (call, when, when + timedelta(minutes=4, seconds=12)))
        reply = "I hear that you need urgent help. I have requested a staff member. Please stay on the call. If it is an emergency, call 112."
        db.execute("""INSERT INTO turns(call_id, turn_id, reply, said, at, decided_by, ms) VALUES (%s,%s,%s,%s,%s,'rules',41)""",
                   (call, uuid4(), reply, said[0][0], when + timedelta(seconds=9)))
        db.execute("""INSERT INTO handoffs(call_id, reason, summary, requested_at, triage_at, accepted_at, accepted_by, joined_at,
                resolved_at, resolved_by, resolution) VALUES (%s, 'Urgency or distress', 'Caller reports chest pain and sweating',
                %s, %s, %s, 'arun.demo', %s, %s, 'arun.demo', 'Told the caller to call 112 now; ambulance on the way')""",
                   (call, when + timedelta(seconds=10), when + timedelta(seconds=10), when + timedelta(seconds=31),
                    when + timedelta(seconds=50), when + timedelta(minutes=4, seconds=20)))
        for offset, kind, data in ((10, "handoff.requested", '{"reason": "Urgency or distress"}'), (10, "handoff.alerted", '{"desks": "3"}'),
                                   (31, "handoff.accepted", '{"by": "arun.demo"}'), (50, "handoff.joined", '{}'),
                                   (51, "supervision.connected", '{"mode": "takeover", "by": "arun.demo"}'),
                                   (260, "handoff.resolved", '{"by": "arun.demo"}')):
            db.execute("INSERT INTO call_events(call_id, kind, at, data) VALUES (%s,%s,%s,%s)",
                       (call, kind, when + timedelta(seconds=offset), data))
    print("   urgent call written")


def seed():
    with psycopg.connect() as db:
        if db.execute("SELECT count(*) FROM calls WHERE seeded").fetchone()[0]:
            print("Earlier calls are already there. Run with --remove first to make them again.")
            return
    with httpx.Client(base_url=API, timeout=120) as client:
        print("1. A booking for the eye clinic, yesterday morning")
        gauri = caller(16)
        call = Call(client)
        call.say("Hi, I'd like to book an appointment with the eye doctor for Monday morning")
        call.say(gauri["phone"])
        call.say("yes")
        call.say(gauri["born"])
        call.say("yes please")
        call.end(at(1, 9, 12))

        print("2. Questions in Hindi, yesterday")
        call = Call(client, "hi-IN")
        call.say("पार्किंग कहाँ है")
        call.say("ओपीडी का समय क्या है")
        call.end(at(1, 10, 41))

        print("3. Moving an appointment, yesterday")
        arun = caller(50)
        call = Call(client)
        call.say("I need to move my appointment to another day please")
        call.say(arun["phone"])
        call.say("yes")
        call.say(arun["born"])
        call.say("yes that works")
        call.end(at(1, 11, 6))

        print("4. An urgent caller, yesterday")
        urgent_call(at(1, 12, 31))

        print("5. A question the guide does not answer, yesterday afternoon")
        call = Call(client)
        call.say("Is there an ATM inside the hospital?")
        call.say("Okay. Where can I park my car?")
        call.end(at(1, 15, 22))

        print("6. A booking in Hindi, this morning")
        rohan = caller(40)
        call = Call(client, "hi-IN")
        call.say("मुझे हड्डी के डॉक्टर को दिखाना है")
        call.say(rohan["phone_hi"])
        call.say("हाँ")
        call.say(rohan["born_hi"])
        call.say("हाँ")
        call.end(at(0, 8, 54))

        print("7. A cancellation with a code sent to the phone, this morning")
        ishita = caller(25)
        call = Call(client)
        call.say("I want to cancel my appointment")
        call.say(ishita["phone"])
        call.say("yes")
        call.say(ishita["born"])
        call.say(latest_code(25))
        call.say("yes, cancel it")
        call.end(at(0, 9, 38))

        print("8. Fees and the pharmacy, this morning")
        call = Call(client)
        call.say("What is the consultation fee?")
        call.say("Is the pharmacy open on Sunday?")
        call.end(at(0, 10, 16))

        print("9. A caller who asked for a person and hung up, this morning")
        call = Call(client)
        call.say("Can I talk to a real person please")
        call.end(at(0, 11, 27))
    print("Done. Open the desk's Calls page.")


def remove():
    """Delete the seeded calls and every row that points at them (bookings first, then the call's own rows)."""
    with psycopg.connect() as db:
        ids = [row[0] for row in db.execute("SELECT id FROM calls WHERE seeded")]
        if not ids:
            print("No seeded calls.")
            return
        refs, appointments = [], []
        for ref, appointment in db.execute("SELECT ref, his_appointment FROM bookings WHERE call_id=ANY(%s)", (ids,)):
            refs.append(ref)
            if appointment:
                appointments.append(appointment)
        for appointment in appointments:  # the times these calls booked go back to the hospital's book
            try:
                hospital_link.request("POST", f"/appointments/{appointment}/cancel", key=f"seed-remove-{appointment}")
            except hospital_link.Refused:
                pass  # already cancelled, moved on or seen
        links = db.execute("""SELECT kcu.table_name, kcu.column_name, ccu.table_name, ccu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu ON kcu.constraint_name=tc.constraint_name AND kcu.table_schema=tc.table_schema
            JOIN information_schema.constraint_column_usage ccu ON ccu.constraint_name=tc.constraint_name AND ccu.table_schema=tc.table_schema
            WHERE tc.constraint_type='FOREIGN KEY' AND tc.table_schema=current_schema()""").fetchall()

        def purge(table, column, values, depth=0):
            """Delete rows of `table` whose `column` is in `values`, and first every row that points at them."""
            if not values or depth > 6:
                return
            for child, child_column, parent, parent_column in links:
                if parent == table and child != table:
                    keys = [row[0] for row in db.execute(f"SELECT {parent_column} FROM {table} WHERE {column}=ANY(%s)", (values,))]
                    purge(child, child_column, keys, depth + 1)
            db.execute(f"DELETE FROM {table} WHERE {column}=ANY(%s)", (values,))
        purge("bookings", "ref", refs)
        purge("calls", "id", ids)
        db.execute("DELETE FROM call_events WHERE call_id=ANY(%s)", (ids,))
    print(f"Removed {len(ids)} seeded calls and cancelled the {len(appointments)} appointments they booked.")


if __name__ == "__main__":
    remove() if "--remove" in sys.argv else seed()
