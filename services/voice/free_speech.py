"""Optional Sarvam for synthetic hi-IN turns. Keep local models warm for every call."""
import asyncio
from contextlib import closing
import logging
import math
import os
import sqlite3

from sarvam_rest import Rejected, transcribe

TURN_TIMEOUT = 4.0


def reserve(path, limit, seconds):
    """Atomic across voice jobs. Charge attempted audio even on an ambiguous failure."""
    if not path or not 0 < seconds <= limit:
        return False
    with closing(sqlite3.connect(path, timeout=0.2)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS usage (id INTEGER PRIMARY KEY, seconds INTEGER NOT NULL)")
        db.execute("INSERT OR IGNORE INTO usage VALUES (1, 0)")
        changed = db.execute("UPDATE usage SET seconds = seconds + ? WHERE id = 1 AND seconds <= ?",
                             (seconds, limit - seconds))
        return changed.rowcount == 1


class FreeSpeech:
    """One instance per call. Never read the streaming provider's general billing keys."""
    def __init__(self, env=os.environ):
        self.keys = list(dict.fromkeys(k for name in ("VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2")
                                       if (k := env.get(name, "").strip())))
        self.path = env.get("VOCURA_FREE_STT_DB", "")
        try:
            self.limit = int(env.get("VOCURA_FREE_STT_SECONDS", "0"))
        except ValueError:
            self.limit = 0

    async def recognize(self, pcm):
        if not self.keys or not 0 < len(pcm) < 30 * 32000:
            return None
        try:
            # One deadline for the entire utterance including a possible 402 failover.
            async with asyncio.timeout(TURN_TIMEOUT):
                while self.keys:
                    if not await asyncio.to_thread(reserve, self.path, self.limit, math.ceil(len(pcm) / 32000)):
                        return None
                    key = self.keys[0]
                    try:
                        text = await asyncio.to_thread(transcribe, key, pcm, timeout=TURN_TIMEOUT)
                    except Rejected as exc:
                        if exc.status != 402:
                            raise
                        self.keys.remove(key)
                        continue
                    return text.strip() or None
        except Exception as exc:
            # No response body, audio, transcript, credentials or exception details in logs.
            logging.warning("Using local speech for the rest of this call (%s)", type(exc).__name__)
            self.keys.clear()
        return None
