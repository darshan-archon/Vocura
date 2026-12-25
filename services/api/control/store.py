"""One call's control state in PostgreSQL: every event with the effects it asked for, and the state after the last one.

Always used inside a transaction that already holds the call's own row, and always after it: that is the only lock order,
so two writers can never wait for each other. Rebuilding the state from its events must give the stored one (rebuild)."""
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from control import events, reducer, state


class Ledger:
    """The control state of one call while a transaction works on it."""

    def __init__(self, db, call, mode):
        self.db, self.call, self.mode = db, call, mode
        row = db.execute("SELECT state::text, refusals FROM call_control WHERE call_id=%s FOR UPDATE", (call,)).fetchone()
        self.state, self.refusals = state.loads(row[0]), row[1]
        last = db.execute("SELECT event->>'occurred_at' FROM control_events WHERE call_id=%s ORDER BY revision DESC LIMIT 1", (call,)).fetchone()
        self.last = last and last[0]

    def now(self):
        """The time of the next event, always later than the one before: the clock can be set back during a call, and the
        rules compare event times."""
        now = events.stamp()
        return max(now, events.stamp(datetime.fromisoformat(self.last) + timedelta(microseconds=1))) if self.last else now

    def do(self, kind, source="api", *, turn_id=None, **payload):
        """Apply one event and store it with what it asked for. Returns the effects."""
        event = events.make(kind, self.call, source, turn_id=turn_id, owner_epoch=self.state["epoch"], generation=self.state["generation"],
                            seq=self.state["revision"], at=self.now(), **payload)
        after, wanted = reducer.reduce(self.state, event)
        self.db.execute("INSERT INTO control_events(call_id,revision,event_id,event,effects) VALUES (%s,%s,%s,%s,%s)",
                        (self.call, after["revision"], event["event_id"], Jsonb(event), Jsonb(wanted)))
        self.state, self.last = after, event["occurred_at"]
        return wanted

    def save(self):
        self.db.execute("""UPDATE call_control SET revision=%s,owner_epoch=%s,state=%s::jsonb,refusals=%s,updated_at=now() WHERE call_id=%s""",
                        (self.state["revision"], self.state["epoch"], state.dumps(self.state), self.refusals, self.call))


def rebuild(db, call):
    """The state again from its events alone, or None for a call without any. It must equal the stored one."""
    if not db.execute("SELECT 1 FROM call_control WHERE call_id=%s", (call,)).fetchone():
        return None
    rows = db.execute("SELECT event FROM control_events WHERE call_id=%s ORDER BY revision", (call,)).fetchall()
    return reducer.replay(state.initial(str(call), "control"), [event for (event,) in rows])[0]


def stored(db, call):
    row = db.execute("SELECT state::text FROM call_control WHERE call_id=%s", (call,)).fetchone()
    return row and state.loads(row[0])
