"""Local, process-shared quota for one Groq organization per SQLite file.

A pool is shared unless independent limits have been verified. Store no
credentials, patient data, prompts or responses. Timeouts keep their estimates.
"""
import contextlib
import math
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    rpm: int
    rpd: int
    tpm: int
    tpd: int

    def __post_init__(self):
        if any(type(x) is not int or x < 0 for x in (self.rpm, self.rpd, self.tpm, self.tpd)):
            raise ValueError("Invalid quota")


def _duration(value, default):
    """Groq reset durations like 1m2.5s, or Retry-After seconds."""
    value = str(value).strip()
    try:
        seconds = float(value)
    except ValueError:
        parts = re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)", value)
        if not parts or "".join(a+b for a, b in parts) != value:
            return default
        scale = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": .001}
        seconds = sum(float(a)*scale[b] for a, b in parts)
    return seconds if math.isfinite(seconds) and seconds > 0 else default


class Quota:
    def __init__(self, path, *, clock=time.time):
        self.path, self.clock = path, clock
        with self._write() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS usage(
                    ticket TEXT PRIMARY KEY, pool TEXT, started REAL, tokens INTEGER, done INTEGER)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_pool ON usage(pool, started)")
            db.execute("""CREATE TABLE IF NOT EXISTS guard(
                    pool TEXT, kind TEXT, remaining INTEGER, until REAL)""")

    @contextlib.contextmanager
    def _write(self):
        # Fail fast on contention so the caller can use local inference.
        with contextlib.closing(sqlite3.connect(self.path, timeout=.1)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def reserve(self, pool, limits, tokens, *, probe=False):
        if not pool or type(tokens) is not int or tokens <= 0:
            raise ValueError("Expected a pool and positive token estimate")
        with self._write() as db:
            now = self.clock()
            db.execute("DELETE FROM usage WHERE started <= ?", (now-86400,))
            db.execute("DELETE FROM guard WHERE until <= ?", (now,))
            for seconds, requests, units in ((60, limits.rpm, limits.tpm), (86400, limits.rpd, limits.tpd)):
                count, used = db.execute(
                    "SELECT COUNT(*), COALESCE(SUM(tokens),0) FROM usage WHERE pool=? AND started>?",
                    (pool, now-seconds)).fetchone()
                if count >= requests or used + tokens > units:
                    return None
            for kind, remaining in db.execute("SELECT kind, remaining FROM guard WHERE pool=?", (pool,)):
                if remaining < (tokens if kind == "tokens" else 1):
                    return None
            if probe:
                return True
            # Every outstanding observation is an upper bound. Out-of-order
            # responses must never reset a newer, tighter limit.
            db.execute("""UPDATE guard SET remaining=remaining-
                          CASE WHEN kind='tokens' THEN ? ELSE 1 END WHERE pool=?""", (tokens, pool))
            ticket = uuid.uuid4().hex
            db.execute("INSERT INTO usage VALUES (?,?,?,?,0)", (ticket, pool, now, tokens))
            return ticket

    def cancel(self, ticket):
        """Only for requests that never left. Header bounds stay conservative."""
        with self._write() as db:
            db.execute("DELETE FROM usage WHERE ticket=? AND done=0", (ticket,))

    def finish(self, ticket, actual, headers, *, limited=False):
        with self._write() as db:
            row = db.execute("SELECT pool,tokens FROM usage WHERE ticket=? AND done=0", (ticket,)).fetchone()
            if not row:
                return
            pool, reserved = row
            now = self.clock()
            billed = actual if type(actual) is int and actual >= 0 else reserved
            db.execute("UPDATE usage SET tokens=?,done=1 WHERE ticket=?", (billed, ticket))
            if billed > reserved:
                db.execute("UPDATE guard SET remaining=remaining-? WHERE pool=? AND kind='tokens'",
                           (billed-reserved, pool))
            h = {k.lower(): v for k, v in headers.items()}
            if limited:
                until = now + _duration(h.get("retry-after"), 60)
                db.execute("INSERT INTO guard VALUES (?, 'retry', 0, ?)", (pool, until))
            pending, outstanding = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(tokens),0) FROM usage WHERE pool=? AND done=0",
                (pool,)).fetchone()
            for kind, default, held in (("requests",86400,pending), ("tokens",60,outstanding)):
                try:
                    left = int(h["x-ratelimit-remaining-"+kind])
                except (KeyError, ValueError, TypeError):
                    continue
                until = now + _duration(h.get("x-ratelimit-reset-"+kind), default)
                db.execute("INSERT INTO guard VALUES (?,?,?,?)", (pool, kind, max(0,left-held), until))
