"""A line for callers when every reception line is busy, instead of turning them away.

A call takes a line when it is admitted; MAX_ACTIVE_CALLS lines (default 12) and MAX_CALLS_PER_MINUTE new
conversations a minute (default 20) are the limits. Over either limit, or while anyone is already waiting, a new caller
is put in line: the call is created but gets no room yet. Browser callers' pages ask every few seconds
(POST /api/calls/{id}/wait); the phone bridge (services/voice/phone.py) asks the same way between hold messages. Each
ask shows the caller is still there, returns the place in line and a rough wait, and admits the caller when the first
place is theirs and a line is free.

Admission is atomic: it runs under the same lock as call creation (advisory 870041), so two callers never take the last
line and no caller is admitted twice. The line lives in the database, so an API restart loses no one: a caller simply
asks again.

Order: a caller who says it is urgent (the waiting page's button, or 9 on the phone) goes to the front, may use one of
URGENT_RESERVE_LINES lines (default 2) kept beyond MAX_ACTIVE_CALLS and skips the per-minute limit, and is handed to
staff the moment the call opens (main.wait_in_line). Everyone else is first come, first served.

Leaving: a caller is taken out of line when admitted, when they hang up (end of call, or the phone network's status
callback), when they ask for a call back (callbacks.py), when they stop asking for HEARTBEAT seconds (HEARTBEAT_PHONE for
the phone hold loop), or after QUEUE_MAX_WAIT_MINUTES (default 5). At most QUEUE_MAX callers (default 20) wait; past
that a caller is turned away with a message that says to call 112 in an emergency.

Waiting for the virtual receptionist is not a medical service, and nothing here says otherwise: every waiting message
says to call 112 in an emergency.
"""
import math
import os

HEARTBEAT = 20  # seconds without an ask before a waiting browser caller is taken out of line
HEARTBEAT_PHONE = 45  # the phone hold loop asks after each hold message (about 20 s)
URGENT, ROUTINE = 0, 1


def limits():
    return (int(os.getenv("MAX_ACTIVE_CALLS", "12")), int(os.getenv("MAX_CALLS_PER_MINUTE", "20")),
            int(os.getenv("QUEUE_MAX", "20")), int(os.getenv("QUEUE_MAX_WAIT_MINUTES", "5")))


def urgent_reserve():
    return int(os.getenv("URGENT_RESERVE_LINES", "2"))


def tidy(db):
    """Take callers who stopped asking, or waited too long, out of line, and close their calls."""
    gone = db.execute("""UPDATE call_queue q SET state=CASE WHEN q.heartbeat_at < now() - make_interval(secs =>
                CASE WHEN c.channel='phone' THEN %s ELSE %s END) THEN 'left' ELSE 'expired' END, left_at=now()
            FROM calls c WHERE c.id=q.call_id AND q.state='waiting'
              AND (q.heartbeat_at < now() - make_interval(secs => CASE WHEN c.channel='phone' THEN %s ELSE %s END)
                OR q.enqueued_at < now() - make_interval(mins => %s))
            RETURNING q.call_id""", (HEARTBEAT_PHONE, HEARTBEAT, HEARTBEAT_PHONE, HEARTBEAT, limits()[3])).fetchall()
    if gone:
        db.execute("UPDATE handoffs SET ended_at=now() WHERE call_id=ANY(%s) AND resolved_at IS NULL AND ended_at IS NULL",([g[0] for g in gone],))
        db.execute("UPDATE calls SET closed_at=coalesce(closed_at, now()) WHERE id = ANY(%s)", ([g[0] for g in gone],))


def busy(db):
    """(lines in use, conversations started in the last minute). Callers still in line hold no line."""
    return db.execute("""SELECT count(*) FILTER (WHERE call_live(c)),
            count(*) FILTER (WHERE c.opened_at > now() - interval '1 minute') FROM calls c
        WHERE c.opened_at > now() - interval '2 hours'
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
        WHERE me.call_id=%s AND w.state='waiting'
          AND (w.priority, w.enqueued_at, w.call_id) <= (me.priority, me.enqueued_at, me.call_id)""",
                          (call,)).fetchone()[0]
    typical = db.execute("""SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM closed_at - opened_at))
        FROM calls WHERE closed_at > now() - interval '2 hours' AND closed_at > opened_at
          AND NOT EXISTS (SELECT 1 FROM call_queue q WHERE q.call_id = calls.id AND q.admitted_at IS NULL)""").fetchone()[0]
    seconds = typical or 180  # no recent calls to go by: assume three minutes
    minutes = max(1, min(30, math.ceil(position * seconds / 60 / max(1, limits()[0]))))
    return {"position": position, "minutes": minutes}


def join(db, call):
    db.execute("INSERT INTO call_queue(call_id) VALUES (%s)", (call,))
    return place(db, call)


def mark_urgent(db, call):
    """The caller says it is urgent: to the front of the line. True the first time."""
    return bool(db.execute("""UPDATE call_queue SET priority=%s, urgent_at=now(), heartbeat_at=now()
        WHERE call_id=%s AND state IN ('waiting','admitted') AND priority<>%s RETURNING call_id""", (URGENT, call, URGENT)).fetchone())


def leave(db, call, state="left"):
    """Out of line (hung up, or chose a call back). True when the caller was still waiting."""
    gone = db.execute("""UPDATE call_queue SET state=%s, left_at=now() WHERE call_id=%s AND state='waiting'
        RETURNING call_id""", (state, call)).fetchone()
    if gone:
        db.execute("UPDATE handoffs SET ended_at=now() WHERE call_id=%s AND resolved_at IS NULL AND ended_at IS NULL",(call,))
        db.execute("UPDATE calls SET closed_at=coalesce(closed_at, now()) WHERE id=%s", (call,))
    return bool(gone)


def check(db, call):
    """One ask from a waiting caller: admitted, still waiting (with place), or out of line.

    Must run under advisory lock 870041 (main.wait_in_line), which makes admission atomic."""
    state = db.execute("SELECT state FROM call_queue WHERE call_id=%s", (call,)).fetchone()[0]
    if state == "admitted":
        # The queue row survives hang-up. Recheck the lifetime before reissuing a grant.
        if not db.execute("""SELECT 1 FROM calls c WHERE id=%s AND call_live(c) FOR UPDATE""", (call,)).fetchone():
            return {"ended": True, "reason": "closed"}
        return {"admitted": True}
    if state == "waiting":
        db.execute("UPDATE call_queue SET heartbeat_at=now() WHERE call_id=%s", (call,))
        tidy(db)
        state = db.execute("SELECT state FROM call_queue WHERE call_id=%s", (call,)).fetchone()[0]
    if state != "waiting":
        return {"ended": True, "reason": state}
    first, priority = db.execute("""SELECT call_id, priority FROM call_queue WHERE state='waiting'
        ORDER BY priority, enqueued_at, call_id LIMIT 1""").fetchone()
    lines, per_minute = limits()[:2]
    active, recent = busy(db)
    urgent = priority == URGENT
    free = active < lines + urgent_reserve() if urgent else (active < lines and recent < per_minute)
    if str(first) == str(call) and free:
        db.execute("UPDATE call_queue SET state='admitted', admitted_at=now() WHERE call_id=%s", (call,))
        # The conversation starts now: the 15-minute call limit counts from here, not from joining the line.
        db.execute("UPDATE calls SET opened_at=now(),browser_seen=CASE WHEN browser_seen IS NOT NULL THEN now() END WHERE id=%s", (call,))
        return {"admitted": True, "urgent": urgent}
    return {"waiting": True, **place(db, call)}


def lines(db):
    """The phone lines as the desk shows them: how many are in use, who waits for one, and the most at once today.

    A call the caller never closed counts until its limit, so a lost connection does not hold a line in the picture."""
    waiting_now, urgent, longest = db.execute("""SELECT count(*), count(*) FILTER (WHERE priority=0),
            coalesce(extract(epoch FROM max(now()-enqueued_at)), 0)::int
        FROM call_queue WHERE state='waiting' AND heartbeat_at > now() - make_interval(secs => %s)""",
        (HEARTBEAT_PHONE,)).fetchone()
    most = db.execute("""WITH talk AS (
            SELECT opened_at AS began, CASE WHEN closed_at IS NOT NULL THEN least(closed_at, opened_at + interval '2 hours')
                WHEN call_live(c) THEN now() ELSE opened_at + interval '15 minutes' END AS ended
            FROM calls c WHERE opened_at >= date_trunc('day', now() AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'
              AND NOT EXISTS (SELECT 1 FROM call_queue q WHERE q.call_id=c.id AND q.admitted_at IS NULL)),
        steps AS (SELECT began AS at, 1 AS change FROM talk UNION ALL SELECT ended, -1 FROM talk WHERE ended <= now())
        SELECT coalesce(max(together), 0) FROM (SELECT sum(change) OVER (ORDER BY at, change) AS together FROM steps) s""").fetchone()[0]
    in_use = busy(db)[0]
    return {"lines": limits()[0], "reserve": urgent_reserve(), "inUse": in_use, "waiting": waiting_now,
            "urgentWaiting": urgent, "longestSeconds": longest, "mostToday": max(int(most), in_use)}


def stats(db):
    """For /internal/metrics: who is waiting now, and how long admitted callers waited in the last hour."""
    row = db.execute("""SELECT count(*) FILTER (WHERE state='waiting'),
            count(*) FILTER (WHERE state='waiting' AND priority=0),
            percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM admitted_at - enqueued_at))
                FILTER (WHERE admitted_at > now() - interval '1 hour'),
            percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM admitted_at - enqueued_at))
                FILTER (WHERE admitted_at > now() - interval '1 hour'),
            count(*) FILTER (WHERE state IN ('left','expired','callback') AND left_at > now() - interval '1 hour')
        FROM call_queue""").fetchone()
    return {"waiting": row[0], "urgent_waiting": row[1],
            "admitted_wait_p50_s": round(row[2], 2) if row[2] is not None else None,
            "admitted_wait_p95_s": round(row[3], 2) if row[3] is not None else None, "left_last_hour": row[4]}
