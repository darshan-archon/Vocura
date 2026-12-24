"""One call's state in PostgreSQL: every event with the effects it asked for, and the state after the last one.

Effects are only recorded. Nothing in this package performs them.
"""
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from reception import events, reducer, state


def load(db, call):
    """The state of a call, locked until the transaction ends. None for a legacy call."""
    row = db.execute("SELECT state::text FROM call_runtime WHERE call_id=%s FOR UPDATE", (call,)).fetchone()
    return state.loads(row[0]) if row else None


def after(last, at):
    """`at` as an event time, but always later than `last`, the time of the event before it.

    The clock can be set back during a call. The rules compare event times, so these must follow the order in
    which things arrived. That order is known, because every writer holds the row from `load`."""
    now = events.stamp(at)
    return max(now, events.stamp(datetime.fromisoformat(last) + timedelta(microseconds=1))) if last else now


def last(db, call):
    row = db.execute("""SELECT event->>'occurred_at' FROM reception_events WHERE call_id=%s
                        ORDER BY revision DESC LIMIT 1""", (call,)).fetchone()
    return row and row[0]


def apply(db, call, batch):
    """Reduce validated events in order and store them with the new state, all or nothing. Returns the effects."""
    effects = []
    with db.transaction():
        current = before = load(db, call)
        if current is None:
            return effects
        for event in batch:
            after, wanted = reducer.reduce(current, event)
            if after["revision"] == current["revision"]:
                continue  # already applied
            db.execute("INSERT INTO reception_events(call_id,revision,event_id,event,effects) VALUES (%s,%s,%s,%s,%s)",
                       (call, after["revision"], event["event_id"], Jsonb(event), Jsonb(wanted)))
            current = after
            effects += wanted
        if current["revision"] != before["revision"]:
            db.execute("""UPDATE call_runtime SET revision=%s,owner_epoch=%s,lifecycle=%s,state=%s::jsonb,updated_at=now()
                WHERE call_id=%s""", (current["revision"], current["epoch"], current["lifecycle"], state.dumps(current), call))
    return effects


def rebuild(db, call):
    """The state again from its events alone. It must equal the stored one. None for a legacy call."""
    row = db.execute("SELECT engine FROM call_runtime WHERE call_id=%s", (call,)).fetchone()
    if not row:
        return None
    stored = db.execute("SELECT event FROM reception_events WHERE call_id=%s ORDER BY revision", (call,)).fetchall()
    return reducer.replay(state.initial(str(call), row[0]), [event for (event,) in stored])[0]
