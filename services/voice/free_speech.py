"""Optional Sarvam for synthetic bilingual turns. Keep local models warm for every call."""
import asyncio
from contextlib import closing
import logging
import math
import os
import sqlite3
import time

from sarvam_keys import tag

from sarvam_rest import Rejected, transcribe

TURN_TIMEOUT = 4.0


class ExhaustedKey(Exception):
    """A previous worker received an explicit 402 for this key."""


def pause_key(path, key, seconds, *, exhausted=False):
    """Suppress repeated provider failures across worker processes without saving credentials."""
    with closing(sqlite3.connect(path, timeout=0.2)) as db, db:
        db.execute("""INSERT INTO pauses VALUES (?, ?, ?) ON CONFLICT(key_id)
                   DO UPDATE SET until = excluded.until, exhausted=excluded.exhausted WHERE excluded.until >= until""",
                   (tag(key), time.time() + seconds, exhausted))


def reserve(path, limit, seconds, key):
    """Atomic across voice jobs. Charge attempted audio even on an ambiguous failure."""
    if not path or path.strip() in ("", ":memory:") or not 0 < seconds <= limit:
        return False
    with closing(sqlite3.connect(path, timeout=0.2)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS pauses (
            key_id TEXT PRIMARY KEY, until REAL NOT NULL, exhausted INTEGER NOT NULL)""")
        paused = db.execute("SELECT exhausted FROM pauses WHERE key_id=? AND until>?",
                            (tag(key), time.time())).fetchone()
        if paused:
            if paused[0]:
                raise ExhaustedKey
            return False
        db.execute("CREATE TABLE IF NOT EXISTS usage (id INTEGER PRIMARY KEY, seconds INTEGER NOT NULL)")
        db.execute("INSERT OR IGNORE INTO usage VALUES (1, 0)")
        changed = db.execute("UPDATE usage SET seconds = seconds + ? WHERE id = 1 AND seconds <= ?",
                             (seconds, limit - seconds))
        return changed.rowcount == 1


class FreeSpeech:
    """One instance per call. Never read the streaming provider's general billing keys."""
    def __init__(self, env=os.environ, *, language_code="hi-IN"):
        self.language_code = language_code
        self.expansion = language_code == "hi-IN" and env.get("VOCURA_HI_EXPANSION") == "1"
        self.allowed = lambda: True
        self.authorize = None
        self.keys = list(dict.fromkeys(k for name in ("VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2")
                                       if (k := env.get(name, "").strip())))
        self.path = env.get("VOCURA_FREE_STT_DB", "")
        try:
            self.limit = int(env.get("VOCURA_FREE_STT_SECONDS", "0"))
        except ValueError:
            self.limit = 0

    async def recognize(self, pcm):
        if not self.keys or len(pcm) % 2 or not 0 < len(pcm) < 30 * 32000 or not self.allowed():
            return None
        try:
            # One deadline for the entire utterance including a possible 402 failover.
            async with asyncio.timeout(TURN_TIMEOUT):
                upload = None
                while self.keys:
                    key = self.keys[0]
                    try:
                        reserved = await asyncio.to_thread(reserve, self.path, self.limit,
                                                           math.ceil(len(pcm) / 32000), key)
                    except ExhaustedKey:
                        self.keys.remove(key)
                        continue
                    if not reserved:
                        return None
                    if not self.allowed():
                        return None
                    if upload is None:
                        # Keep raw audio for local recovery, short turns, and automatic language detection.
                        upload = pcm
                        if self.expansion and len(pcm) >= 8 * 32000:
                            from overlap_audio import expand
                            upload = await asyncio.to_thread(expand, pcm)
                            if not self.allowed():
                                return None
                    if self.authorize and (not await self.authorize() or not self.allowed()):
                        return None
                    try:
                        text = await asyncio.to_thread(transcribe, key, upload, timeout=TURN_TIMEOUT,
                                                       language_code=self.language_code)
                    except Rejected as exc:
                        if exc.status in (401, 403, 429) or exc.status >= 500:
                            delay = 300 if exc.status in (401, 403) else 30
                            await asyncio.to_thread(pause_key, self.path, key, delay)
                        if exc.status != 402:
                            raise
                        await asyncio.to_thread(pause_key, self.path, key, 300, exhausted=True)
                        self.keys.remove(key)
                        continue
                    text = text.strip()
                    # Reject invalid text before it can block the API or bypass local recovery.
                    if (len(text) > 3000 or not any(ch.isalnum() for ch in text)
                            or any(ord(ch) < 32 and not ch.isspace() for ch in text)):
                        return None
                    logging.info("Hybrid speech recognized via Saaras (%s)", self.language_code)
                    return text
        except Exception as exc:
            # Network failures affect other calls too. Do not let each new
            # caller pay the full provider timeout during a shared outage.
            if isinstance(exc, (TimeoutError, ConnectionError, OSError)) and self.keys:
                try:
                    await asyncio.wait_for(asyncio.to_thread(pause_key, self.path, self.keys[0], 30), 0.3)
                except (TimeoutError, sqlite3.Error):
                    logging.warning("Speech cooldown could not be persisted")
            # No response body, audio, transcript, credentials or exception details in logs.
            logging.warning("Using local speech for the rest of this call (%s)", type(exc).__name__)
            self.keys.clear()
        return None
