"""The Departments page: how busy each department is, what staff should act on, and each doctor's day.

Everything clinical stays out. The notes on a doctor's patients are front-office facts the hospital already holds
(first visit or returning, earlier missed visits, lab work ordered at the last visit and whether it is ready, money owed,
language) plus what Vocura itself did (booked on a call, moved from the waiting list, reminder sent). Suggestions are
about running the day (capacity, reminders, the hospital guide), never about care."""
from datetime import datetime
from zoneinfo import ZoneInfo

import calls
import day_wait
import hospital_link

INDIA = ZoneInfo("Asia/Kolkata")


def overview(db, day=None):
    data = hospital_link.read("/departments/overview", day=day.isoformat() if day else None)
    waiting = {code: count for code, count in db.execute("""SELECT c.department_code, count(*) FROM day_requests r
        JOIN clinics c ON c.id=r.clinic WHERE r.status='waiting' GROUP BY 1""")}
    clinics = {his: clinic for clinic, his in db.execute("SELECT id, his_doctor FROM clinics WHERE source='hospital'")}
    departments = {}
    for doctor in data["doctors"]:
        group = departments.setdefault(doctor["department_code"], {
            "code": doctor["department_code"], "name": doctor["department"], "location": doctor["location"],
            "doctors": [], "waiting": waiting.get(doctor["department_code"], 0)})
        group["doctors"].append({**doctor, "clinic": clinics.get(doctor["id"]),
                                 "weekFill": round(100 * doctor["week_booked"] / doctor["week_slots"]) if doctor["week_slots"] else None})
    for group in departments.values():
        slots = sum(d["week_slots"] for d in group["doctors"])
        group["weekFill"] = round(100 * sum(d["week_booked"] for d in group["doctors"]) / slots) if slots else None
        for key in ("booked", "seen", "waiting_room", "missed", "free_left", "by_voice", "slots"):
            source = "waiting" if key == "waiting_room" else key
            group[key] = sum(d[source] for d in group["doctors"])
        frees = [d["next_free"] for d in group["doctors"] if d["next_free"]]
        group["nextFree"] = min(frees) if frees else None
    groups = list(departments.values())
    is_today = data["day"] == datetime.now(INDIA).date().isoformat()
    summary = calls.today(db) if is_today else None
    return {"day": data["day"], "now": data["now"], "departments": groups, "summary": summary,
            "suggestions": suggestions(db, groups, summary), "waitingList": day_wait.waiting(db)}


def suggestions(db, groups, summary):
    """What to act on, most useful first. Each has words, a reason, and where on the desk to go."""
    found = []
    for group in groups:
        fill, waiting = group["weekFill"], group["waiting"]
        if fill is not None and fill >= 85:
            found.append({"tone": "act", "text": f"{group['name']} is {fill}% booked for the next 7 days.",
                          "why": (f"{waiting} caller{'s are' if waiting != 1 else ' is'} waiting for a fuller day. " if waiting else "")
                                 + "An extra session would take the pressure off.", "go": "appointments"})
        elif waiting:
            found.append({"tone": "info", "text": f"{waiting} caller{'s' if waiting != 1 else ''} waiting for a day in {group['name']}.",
                          "why": "Vocura moves them on its own as soon as a time opens on their day, and texts them.",
                          "go": "departments"})
        idle = [d for d in group["doctors"] if d["slots"] and d["booked"] * 2 < d["slots"] and d["free_left"] >= 4]
        for doctor in idle:
            found.append({"tone": "info", "text": f"{doctor['name']} has {doctor['free_left']} free times left today.",
                          "why": "Walk-in patients for " + group["name"] + " can be booked into them.", "go": "appointments"})
    if summary:
        if summary["unanswered"]:
            found.append({"tone": "act", "text": f"Vocura could not answer {summary['unanswered']} question{'s' if summary['unanswered'] != 1 else ''} today.",
                          "why": "Adding the answer to the hospital guide lets Vocura answer it next time.", "go": "calls"})
        missed = [i for i in calls.history(db, limit=400) if "call back" in i["flags"]]
        if missed:
            found.append({"tone": "act", "text": f"{len(missed)} caller{'s' if len(missed) != 1 else ''} hung up waiting for staff.",
                          "why": "Call them back from the Calls page.", "go": "calls"})
    order = {"act": 0, "info": 1}
    return sorted(found, key=lambda item: order[item["tone"]])[:8]


def brief(db, doctor, day=None):
    """One doctor's day with notes for each patient."""
    data = hospital_link.read(f"/doctors/{doctor}/day", day=day.isoformat() if day else None)
    appointments = [p["appointment"] for p in data["patients"]]
    patients = list({p["patient"]["id"] for p in data["patients"]})
    reminders = {appointment: (status, decided) for appointment, status, decided in db.execute(
        """SELECT appointment, status, decided_at FROM outreach WHERE kind='reminder' AND appointment=ANY(%s)""",
        (appointments,))} if appointments else {}
    moved = {row[0] for row in db.execute("""SELECT his_appointment FROM day_requests WHERE status='moved'
        AND his_appointment=ANY(%s)""", (appointments,))} if appointments else set()
    recent = {}
    if patients:
        for call, patient, opened in db.execute("""SELECT id::text, his_patient, opened_at FROM calls
                WHERE his_patient=ANY(%s) AND opened_at>now()-interval '30 days' ORDER BY opened_at DESC""", (patients,)):
            recent.setdefault(patient, []).append({"call": call, "at": opened.isoformat()})
    counts = {"total": len(data["patients"]), "new": 0, "followUp": 0, "hindi": 0, "labs": 0, "missedBefore": 0, "owed": 0}
    for visit in data["patients"]:
        notes = []
        last = visit["last_visit"]
        if visit["new_to_hospital"]:
            notes.append({"tone": "new", "text": "First visit to the hospital"})
            counts["new"] += 1
        elif last:
            seen = datetime.fromisoformat(last["starts"]).strftime("%-d %b")
            notes.append({"tone": "plain", "text": f"Last seen {seen} by {last['doctor']}"
                          + ("" if last["department"] == data["doctor"]["department"] else f" ({last['department']})")})
        if visit["visit_type"] == "follow-up":
            counts["followUp"] += 1
        if visit["visit_type"] == "referral":
            notes.append({"tone": "plain", "text": "Referral: should bring the referral letter"})
        for lab in (last or {}).get("labs", []):
            notes.append({"tone": "lab", "text": f"{lab['test']} from the last visit: "
                          + ("ready for collection" if lab["status"] == "ready for collection" else "still processing")})
        if last and last.get("labs"):
            counts["labs"] += 1
        if visit["missed_before"]:
            notes.append({"tone": "watch", "text": f"Missed {visit['missed_before']} earlier visit{'s' if visit['missed_before'] != 1 else ''}"})
            counts["missedBefore"] += 1
        if visit["owed"]:
            notes.append({"tone": "watch", "text": f"₹{visit['owed']} due from an earlier visit"})
            counts["owed"] += 1
        if visit["patient"].get("language") == "hi":
            notes.append({"tone": "plain", "text": "Prefers Hindi"})
            counts["hindi"] += 1
        if visit["appointment"] in moved:
            notes.append({"tone": "vocura", "text": "Moved here from the waiting list by Vocura"})
        elif visit["source"] == "voice reception":
            notes.append({"tone": "vocura", "text": "Booked by phone with Vocura"})
        reminder = reminders.get(visit["appointment"])
        if reminder and reminder[0] == "sent":
            notes.append({"tone": "plain", "text": "Reminder sent " + reminder[1].astimezone(INDIA).strftime("%-d %b, %-I:%M %p")})
        visit["notes"] = notes
        visit["calls"] = recent.get(visit["patient"]["id"], [])[:3]
    return {**data, "counts": counts}
