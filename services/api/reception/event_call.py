"""Work that belongs to calls of the event engine only, whatever V2S_ENGINE says now: a call outlives a restart.

Imports nothing of the desk, so that the desk's own modules can import this one."""
from contextvars import ContextVar

import psycopg

_turn = ContextVar("event_turn", default=None)


def current():
    """The event turn being answered, or None in a legacy or shadow call."""
    return _turn.get()


def begin(turn):
    return _turn.set(turn)


def end(token):
    _turn.reset(token)


def pinned(db, call):
    """(engine, natural replies) of a call, from its row. Without a row, or without the table, it is a legacy call.

    Any other failure is raised: an event call must never be answered by the other engine."""
    try:
        with db.transaction():  # a savepoint, so that a missing table does not end the caller's transaction
            row = db.execute("SELECT engine,natural_replies FROM call_runtime WHERE call_id=%s", (call,)).fetchone()
    except psycopg.errors.UndefinedTable:
        row = None
    return row or ("legacy", False)


def run(call, work):
    """Run `work(db)` in a transaction of its own if this is an event call. Returns whether it is one."""
    with psycopg.connect() as db:
        event = pinned(db, call)[0] == "event"
        if event:
            work(db)
        return event
