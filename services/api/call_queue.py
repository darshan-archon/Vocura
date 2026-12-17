"""A line for browser callers when every reception line is busy, instead of turning them away.

A call takes a line when it is admitted; MAX_ACTIVE_CALLS lines (default 12) and MAX_CALLS_PER_MINUTE new
conversations a minute (default 20) are the limits, as before. Over either limit, or while anyone is already
waiting, a new browser caller is put in line: the call is created but gets no room yet. The caller's page asks every
few seconds (POST /api/calls/{id}/wait); each ask shows the caller is still there, returns the place in line and a
rough wait, and admits the caller when the first place is theirs and a line is free. Admission runs under the same
lock as call creation (advisory 870041), so two callers never take the last line.

Waiting ends when the caller is admitted, hangs up, stops asking for HEARTBEAT seconds (the page closed), or has
waited QUEUE_MAX_WAIT_MINUTES (default 5): then the page says to try again later. At most QUEUE_MAX callers (default
20) wait; past that a caller is turned away as before. Phone callers are not held: the phone bridge has no hold audio
yet, so they still hear that reception is busy.

The waiting page always says to call 112 in an emergency: a place in this line is not a medical service.
"""
import math
import os

HEARTBEAT = 20  # seconds without an ask before a waiting caller is taken out of line


def limits():
    return (int(os.getenv("MAX_ACTIVE_CALLS", "12")), int(os.getenv("MAX_CALLS_PER_MINUTE", "20")),
            int(os.getenv("QUEUE_MAX", "20")), int(os.getenv("QUEUE_MAX_WAIT_MINUTES", "5")))


def tidy(db):
    """Take callers who stopped asking, or waited too long, out of line, and close their calls."""
    gone = db.execute("""UPDATE call_queue SET state=CASE WHEN heartbeat_at < now() - make_interval(secs => %s)
                THEN 'left' ELSE 'expired' END
            WHERE state='waiting' AND (heartbeat_at < now() - make_interval(secs => %s)
                OR enqueued_at < now() - make_interval(mins => %s))
            RETURNING call_id""", (HEARTBEAT, HEARTBEAT, limits()[3])).fetchall()
    if gone:
        db.execute("UPDATE calls SET closed_at=coalesce(closed_at, now()) WHERE id = ANY(%s)", ([g[0] for g in gone],))


def busy(db):
    """(lines in use, conversations started in the last minute). Callers still in line hold no line."""
    return db.execute("""SELECT count(*) FILTER (WHERE c.closed_at IS NULL),
            count(*) FILTER (WHERE c.opened_at > now() - interval '1 minute') FROM calls c
        WHERE c.opened_at > now() - interval '15 minutes'
          AND NOT EXISTS (SELECT 1 FROM call_queue q WHERE q.call_id = c.id AND q.state = 'waiting')""").fetchone()


def waiting(db):
    return db.execute("SELECT count(*) FROM call_queue WHERE state='waiting'").fetchone()[0]


def must_wait(db):
    """Whether a new caller has to wait: no free line, too many new calls this minute, or others already waiting."""
    tidy(db)
    lines, per_minute = limits()[:2]
    active, recent = busy(db)
    return active >= lines or recent >= per_minute or waiting(db) > 0


def full(db):
    return waiting(db) >= limits()[2]


def place(db, call):
    """Place in line (1 = next) and a rough wait in minutes, from how long recent calls lasted."""
    position = db.execute("""SELECT count(*) FROM call_queue w, call_queue me
        WHERE me.call_id=%s AND w.state='waiting' AND w.enqueued_at <= me.enqueued_at""", (call,)).fetchone()[0]
    typical = db.execute("""SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM closed_at - opened_at))
        FROM calls WHERE closed_at > now() - interval '2 hours' AND closed_at > opened_at
          AND NOT EXISTS (SELECT 1 FROM call_queue q WHERE q.call_id = calls.id AND q.admitted_at IS NULL)""").fetchone()[0]
    seconds = typical or 180  # no recent calls to go by: assume three minutes
    minutes = max(1, min(30, math.ceil(position * seconds / 60 / max(1, limits()[0]))))
    return {"position": position, "minutes": minutes}


def join(db, call):
    db.execute("INSERT INTO call_queue(call_id) VALUES (%s)", (call,))
    return place(db, call)


def check(db, call):
    """One ask from a waiting caller: admitted, still waiting (with place), or out of line."""
    state = db.execute("SELECT state FROM call_queue WHERE call_id=%s", (call,)).fetchone()[0]
    if state == "admitted":
        return {"admitted": True}
    if state == "waiting":
        db.execute("UPDATE call_queue SET heartbeat_at=now() WHERE call_id=%s", (call,))
        tidy(db)
        state = db.execute("SELECT state FROM call_queue WHERE call_id=%s", (call,)).fetchone()[0]
    if state != "waiting":
        return {"ended": True, "reason": state}
    first = db.execute("""SELECT call_id FROM call_queue WHERE state='waiting'
        ORDER BY enqueued_at, call_id LIMIT 1""").fetchone()[0]
    lines, per_minute = limits()[:2]
    active, recent = busy(db)
    if str(first) == str(call) and active < lines and recent < per_minute:
        db.execute("UPDATE call_queue SET state='admitted', admitted_at=now() WHERE call_id=%s", (call,))
        # The conversation starts now: the 15-minute call limit counts from here, not from joining the line.
        db.execute("UPDATE calls SET opened_at=now() WHERE id=%s", (call,))
        return {"admitted": True}
    return {"waiting": True, **place(db, call)}
