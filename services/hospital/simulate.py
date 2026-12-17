"""The demo hospital's day: front-office staff checking patients in, doctors seeing them, and a few who never come.

Nobody works the demo hospital's front office, so without this every visit today would stay "booked" after its time.
Once a minute it moves today's visits along as a front office would: a patient arrives 5 to 25 minutes before their
time, is seen 10 to 25 minutes after it, and about 1 in 14 never comes (marked missed 30 minutes after their time).
Each patient's timing comes from their appointment number, so it is the same on every run. Only visits whose time has
passed are touched, and only forward. Each action is logged as the "demo clock" so it is never mistaken for a person.
Switch it off with SIMULATE_DAY=0.
"""
from datetime import datetime, timedelta

ACTOR = "demo clock"


def timing(appointment):
    """(misses the visit, minutes early on arrival, minutes after the slot when seen) for one appointment."""
    mix = appointment * 2654435761 % 4294967296
    return mix % 14 == 0, 5 + mix // 14 % 21, 10 + mix // 300 % 16


def step(db, now: datetime):
    """Move today's visits along to `now` (India time, naive). Returns how many changed."""
    rows = db.execute("""SELECT a.id, a.status, s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id
        WHERE s.starts::date=%s AND s.starts<=%s + interval '25 minutes' AND a.status IN ('booked', 'arrived')
        ORDER BY s.starts, a.id""", (now.date(), now)).fetchall()
    changed = 0
    for appointment, status, starts in rows:
        missed, early, seen_after = timing(appointment)
        if status == "booked" and missed:
            if now >= starts + timedelta(minutes=30) and db.execute(
                    "UPDATE appointments SET status='no-show', updated_at=now() WHERE id=%s AND status='booked' RETURNING id",
                    (appointment,)).fetchone():
                log(db, "no-show", appointment)
                changed += 1
            continue
        if status == "booked" and now >= starts - timedelta(minutes=early):
            if db.execute("""UPDATE appointments SET status='arrived', updated_at=now(), token=(SELECT coalesce(max(a.token),0)+1
                    FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE s.starts::date=%s)
                    WHERE id=%s AND status='booked' RETURNING id""", (now.date(), appointment)).fetchone():
                log(db, "arrive", appointment)
                status, changed = "arrived", changed + 1
        if status == "arrived" and now >= starts + timedelta(minutes=seen_after):
            if db.execute("UPDATE appointments SET status='completed', updated_at=now() WHERE id=%s AND status='arrived' RETURNING id",
                          (appointment,)).fetchone():
                db.execute("INSERT INTO bills VALUES (%s,500,'payment due') ON CONFLICT DO NOTHING", (appointment,))
                log(db, "complete", appointment)
                changed += 1
    return changed


def log(db, action, appointment):
    db.execute("INSERT INTO desk_activity(actor,action,detail) VALUES (%s,%s,%s)", (ACTOR, action, f"APT-{appointment}"))
