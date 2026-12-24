"""What the approved recognition trial needs besides the route: the approval, the spend record and the Sarvam adapter.

Nothing here runs by default. The worker registers no remote provider, so nothing builds these.
"""
import http.client
import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from engine.speech_router import Failed
from sarvam_keys import KEY_NAMES
from sarvam_rest import HOST, Rejected, transcribe

TEXTS = ("service", "region", "reference", "currency", "rate_card_date")
AMOUNTS = ("price_micro_per_second", "per_call_micro", "per_day_micro")
UNSETTLED_SECONDS = 60  # far longer than any request; an older open row means a cost was never recorded


class Reply(NamedTuple):
    utterance_id: str
    text: str
    final: bool
    language: str = None  # what the service heard, if it says
    seconds: float = None  # billed, if it says

    def __repr__(self):
        return f"Reply({self.utterance_id!r}, final={self.final})"  # never the words


@dataclass(frozen=True)
class Approval:
    service: str
    region: str
    fixtures: tuple
    credentials: tuple  # names of keys, never keys
    price: int  # micro-units per second of audio
    per_call: int
    per_day: int
    seconds: float


def read_approval(path, now=time.time):
    """Read before every send, so changing the file takes effect at once. A `<path>.stop` file is the kill switch."""
    try:
        os.lstat(f"{path}.stop")
        raise Failed("killed")
    except FileNotFoundError:
        pass
    except OSError:
        raise Failed("killed") from None  # cannot tell, so stop
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        names, fixtures = data["credentials"], data["fixtures"]
        expires = datetime.fromisoformat(data["expires"])
        sound = (all(type(data[name]) is str and data[name] for name in TEXTS)
                 and all(type(data[name]) is int for name in AMOUNTS) and data["price_micro_per_second"] > 0
                 and type(names) is type(fixtures) is list and names and set(names) <= set(KEY_NAMES)
                 and fixtures and all(type(name) is str and name for name in fixtures)
                 and type(data["seconds"]) in (int, float) and data["seconds"] > 0
                 and expires.tzinfo and now() < expires.timestamp())
        if sound:
            return Approval(data["service"], data["region"], tuple(fixtures), tuple(names),
                            *(data[name] for name in AMOUNTS), data["seconds"])
    except (OSError, ValueError, TypeError, KeyError):
        pass
    raise Failed("not_approved")


class Ledger:
    """Spend shared by every worker process, in micro-units: reserve, then settle or release. It holds no words, audio
    or keys. A row counts in full from the moment it is reserved, so a crash or an unknown charge counts as spent.

    `create()` is run once in setup. After that a missing file is an error, never an empty record with fresh caps."""

    def __init__(self, path, now=time.time):
        self.path, self.now = path, now

    def _connect(self, mode):
        return closing(sqlite3.connect(f"{Path(self.path).absolute().as_uri()}?mode={mode}", uri=True, timeout=0.2,
                                       isolation_level=None))

    def create(self):
        """Fails if the record exists already."""
        with self._connect("rwc") as db:
            db.execute("""CREATE TABLE remote_speech (
                request_id TEXT PRIMARY KEY, call_id TEXT NOT NULL, day TEXT NOT NULL, amount INTEGER NOT NULL,
                reserved_at REAL NOT NULL, overrun INTEGER NOT NULL DEFAULT 0, settled INTEGER NOT NULL DEFAULT 0)""")

    @contextmanager
    def _open(self):
        with self._connect("rw") as db:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")

    def _fits(self, db, request_id, per_call, per_day):
        row = db.execute("""SELECT (SELECT sum(amount) FROM remote_speech WHERE call_id = r.call_id) <= ?
                                   AND (SELECT sum(amount) FROM remote_speech WHERE day = r.day) <= ?
                                   AND NOT EXISTS (SELECT 1 FROM remote_speech
                                                   WHERE overrun > 0 OR (NOT settled AND reserved_at < ?))
                            FROM remote_speech r WHERE request_id = ? AND NOT settled""",
                         (per_call, per_day, self.now() - UNSETTLED_SECONDS, request_id)).fetchone()
        return bool(row and row[0])

    def reserve(self, request_id, call_id, amount, per_call, per_day):
        """reserved, duplicate (this audio was already sent or is being sent) or over_budget."""
        with self._open() as db:
            now = self.now()
            day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
            added = db.execute("""INSERT OR IGNORE INTO remote_speech (request_id, call_id, day, amount, reserved_at)
                                  VALUES (?, ?, ?, ?, ?)""", (request_id, call_id, day, amount, now)).rowcount
            if not added:
                return "duplicate"
            if self._fits(db, request_id, per_call, per_day):
                return "reserved"
            db.execute("DELETE FROM remote_speech WHERE request_id = ?", (request_id,))
            return "over_budget"

    def holds(self, request_id, per_call, per_day):
        """Is the reservation still there and still inside limits that may have been lowered since?"""
        with self._open() as db:
            return self._fits(db, request_id, per_call, per_day)

    def settle(self, request_id, amount=None):
        """Record the actual charge. None means unknown: the whole reservation counts as spent."""
        with self._open() as db:
            db.execute("""UPDATE remote_speech SET overrun = max(0, coalesce(?, amount) - amount),
                          amount = coalesce(?, amount), settled = 1 WHERE request_id = ? AND NOT settled""",
                       (amount, amount, request_id))

    def release(self, request_id):
        with self._open() as db:
            db.execute("DELETE FROM remote_speech WHERE request_id = ? AND NOT settled", (request_id,))

    def spent(self, call_id=None):
        with self._open() as db:
            return db.execute("SELECT coalesce(sum(amount), 0) FROM remote_speech WHERE ? IN (call_id, '')",
                              (call_id or "",)).fetchone()[0]


class Sarvam:
    """The existing one-shot transport behind the route's interface. It reports neither usage nor the language heard."""
    name = "sarvam"

    def __init__(self, region):
        self.region = region

    def send(self, utterance_id, language, timeout, release):
        # Connect before asking for the audio: finding the host and the TLS handshake can outlast the permission.
        conn = http.client.HTTPSConnection(HOST, timeout=timeout)
        conn.auto_open = 0  # never reconnect by itself later
        try:
            conn.connect()
            key, audio = release()
            text = transcribe(key, audio, language_code="hi-IN" if language == "hi-IN" else "unknown", conn=conn)
        except Rejected as error:
            raise Failed({402: "quota_exhausted", 429: "rate_limited", 401: "auth", 403: "auth"}.get(
                error.status, "unavailable")) from None
        finally:
            conn.close()
        return [Reply(utterance_id, text, True)]


class Trial:
    """A Route in the shape LocalRecognizer expects of its `cloud`. The recognizer itself does the one local pass, so the
    route is built with local=None. `current` returns (utterance id, the Policy it was spoken under)."""
    language_code = "unknown"  # makes the recognizer keep this object in both languages; the route decides

    def __init__(self, route, current):
        self.route, self.current = route, current
        self.allowed = lambda: False
        self.last, self.part = None, 0

    async def recognize(self, pcm):
        utterance_id, spoken = self.current()
        if pcm != self.last:  # one utterance can arrive in parts, but the same audio again is a retry
            self.last, self.part = pcm, self.part + 1
        language = "hi-IN" if self.language_code == "hi-IN" else "en-IN"
        heard = await self.route.hear(f"{utterance_id}:{self.part}", pcm, language, spoken)
        return heard.text if heard and heard.provider != "local" else None
