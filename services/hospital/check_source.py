"""Check a mapping file against a hospital's database, in plain words (docs/CONNECT_YOUR_HOSPITAL.md).

    python check_source.py                 reads only: safe on the hospital's real database
    python check_source.py --look          lists the database's tables and columns, to write the mapping from
    python check_source.py --write         also registers, books, moves and cancels. ONLY on a test copy: it leaves one
                                           test patient and two cancelled visits behind

Uses HOSPITAL_SOURCE and HOSPITAL_SOURCE_URL. Shows counts and column names, never a patient's details."""
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import source as his

problems = []


def good(words):
    print("  ok     " + words)


def bad(words, fatal=True):
    print(("  FIX    " if fatal else "  look   ") + words)
    if fatal:
        problems.append(words)


def look(url):
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.engine import make_url
    address = make_url(url)
    address = address.set(drivername=his.DRIVERS.get(address.drivername, address.drivername))
    found = inspect(create_engine(address))
    for table in found.get_table_names() + found.get_view_names():
        print(f"\n{table}\n  " + ", ".join(f"{c['name']} ({c['type']})" for c in found.get_columns(table)))


def reads(source):
    print("\nReading")
    departments = {his.key(d["id"]) for d in source.rows("departments")}
    good(f"departments: {len(departments)}") if departments else bad("departments: none found")
    doctors = source.rows("doctors")
    lost = [d for d in doctors if his.key(d["department_id"]) not in departments]
    good(f"doctors: {len(doctors)}") if doctors else bad("doctors: none found")
    if lost:
        bad(f"{len(lost)} doctors belong to a department that is not in the departments list; they will not be offered")
    times = source.timetable()
    visits = source.rows("appointments", "WHERE q.starts >= :window_from AND q.starts < :window_to")
    taken = Counter((his.key(v["doctor_id"]), his.moment(v["starts"])) for v in visits
                    if source.ours("appointment_status", v["status"], "booked") != "cancelled")
    from app import now
    free = [t for t, (_, status, places) in times.items() if status == "open" and t[1] > now() and taken[t] < places]
    known = {his.key(d["id"]) for d in doctors}
    good(f"timetable: {len(times)} times copied, {len(free)} of them still to come and free") if free else \
        bad("timetable: no open time in the coming days, so nothing can be booked")
    if any(doctor not in known for doctor, _ in times):
        bad("the timetable has times for doctors who are not in the doctors list", fatal=False)
    good(f"appointments: {len(visits)} in the last {source.back} and next {source.ahead} days")
    outside = len(set(taken) - set(times))
    if outside:
        bad(f"{outside} visits are at a time the timetable does not have (extra patients seen between times?)", fatal=False)
    people = source.among("patients", "id", {his.key(v["patient_id"]) for v in visits[:900]})
    wanted = {his.key(v["patient_id"]) for v in visits[:900]}
    if wanted and not people:
        bad("appointments point to patients that [read] patients does not have")
    elif len(people) < len(wanted):
        bad(f"{len(wanted) - len(people)} visits belong to patients that [read] patients leaves out", fatal=False)
    if people:
        phones = [p for p in people if his.digits(p["phone"])]
        births = [p for p in people if p["date_of_birth"]]
        [his.born(p["date_of_birth"]) for p in births]
        good(f"patients: checked {len(people)}; {len(phones)} have a 10-digit mobile number, {len(births)} a date of birth")
        if len(phones) < len(people) * .8 or len(births) < len(people) * .8:
            bad("patients without a mobile number or date of birth cannot be recognised on a call", fatal=False)
        if phones:
            number = his.digits(phones[0]["phone"])
            again = {his.key(p["id"]) for p in source.patients_by_phone(number)}
            good("a patient can be found again by their mobile number") if his.key(phones[0]["id"]) in again else \
                bad("a patient cannot be found by their own mobile number: make 'phone' plain digits in the SELECT")
    done = [v["id"] for v in visits if source.ours("appointment_status", v["status"], "booked") == "completed"][:300]
    for kind in ("bills", "labs"):
        rows = source.among(kind, "appointment_id", done)
        [source.ours(kind[:-1] + "_status", r["status"], "processing") for r in rows]
        good(f"{kind}: {len(rows)} for recent visits") if kind in source.queries else print(f"  -      {kind}: not connected")
    for (kind, word), times_seen in sorted(source.strange.items()):
        bad(f"[values.{kind}] does not explain '{word}' (seen {times_seen} times)")
    for action in his.WRITES:
        if action not in source.writes:
            print(f"  -      {action}: not connected, so callers who want this are passed to staff")
    return free, doctors


def writes(source, free):
    from app import now
    print("\nWriting (test copy)")
    phone = "90000" + str(now().microsecond % 100000).zfill(5)
    who = ("Vocura Test", date(1990, 1, 2), phone, "F", "en", now())
    patient, created = source.register(*who)
    good("registers a new patient") if created else bad("register: the test patient was already there")
    same, again = source.register(*who)
    good("does not register the same person twice") if not again and his.key(same["id"]) == his.key(patient["id"]) else \
        bad("register: the same person was registered twice")
    me = his.key(patient["id"])
    later = sorted((t for t in free if t[1] > now() + timedelta(days=1)), key=lambda t: t[1])
    if len(later) < 2:
        return bad("needs two open times after tomorrow to test booking")
    first, second = later[0], next(t for t in later if t[1] != later[0][1])
    table = source.timetable()

    def slot(at):
        return at[0], table[at][0], at[1]
    made = source.book(*slot(first), me, "new", now())
    good("books a free time and reads it back")
    others = [source.register(f"Vocura Test {word}", date(1991, 1, 2), phone, "M", "en", now())[0]
              for word in "One Two Three Four Five Six".split()]

    def grab(person):
        try:
            source.book(*slot(second), his.key(person["id"]), "new", now())
            return person
        except his.Refused:
            return None
    with ThreadPoolExecutor(6) as crowd:
        won = [w for w in crowd.map(grab, others) if w]
    places = table[second][2]
    good(f"{len(won)} of 6 callers got the same time ({places} allowed)") if 1 <= len(won) <= places else \
        bad(f"{len(won)} of 6 callers got one time that has {places} place(s): the hospital's table needs a unique rule, "
            "or 'book' must check that the time is free in the same statement")
    try:
        source.book(*slot(second), me, "new", now())
        bad("a time that was already taken could be booked again") if len(won) >= places else None
    except his.Refused:
        good("a taken time is turned down")
    for person in won:
        theirs = source.visit(second[0], second[1], his.key(person["id"]))
        source.cancel(his.key(theirs["id"]), *slot(second), his.key(person["id"]), now())
    good("cancels, and the time is free again")
    if "move" in source.writes:
        made = source.move(his.key(made["id"]), slot(first), slot(second), me, now())
        good("moves a visit") if made and not source.visit(first[0], first[1], me) else bad("move: the visit is still at its old time")
        first = second
    source.cancel(his.key(made["id"]), *slot(first), me, now())
    good("cancels the moved visit") if not source.visit(first[0], first[1], me) else bad("cancel: the visit is still there")


def main():
    if "--look" in sys.argv:
        return look(os.environ["HOSPITAL_SOURCE_URL"])
    try:
        source = his.active()
        if source is None:
            raise his.MappingError("Set HOSPITAL_SOURCE to the mapping file.")
        print(f"Checking {source.name} ({source.engine.dialect.name})")
        free, _ = reads(source)
        if "--write" in sys.argv:
            writes(source, free)
    except (his.MappingError, his.Down) as exc:
        bad(str(exc))
    except his.Refused:
        bad("a write that should have worked was turned down by the database")
    print("\nReady to connect." if not problems else f"\n{len(problems)} to fix before connecting.")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
