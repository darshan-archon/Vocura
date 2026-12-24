"""Times one caller turn at the worker and reports it to the API, without ever holding up or failing the turn.

Durations and flags only: no words, names or numbers. The trace id is derived from the turn id exactly as in
services/api/tracing.py, so both logs show the same one. "First audio" is when the worker starts playing the reply.
The network and the caller's own device add to that, and are not measured here.
"""
import asyncio
import hashlib
import logging
import time

LIMIT_MS = 900_000
RETRY_AFTER = (0.5, 2)  # seconds before the second and the third try


def trace_id(turn_id):
    return hashlib.sha256(f"vocura-turn:{turn_id}".encode()).hexdigest()[:16]


def milliseconds(seconds):
    """Whole ms, or None when it was not measured or makes no sense (a clock step can make it negative)."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 <= seconds * 1000 <= LIMIT_MS:
        return None
    return round(seconds * 1000)


def between(start, end):
    return None if start is None or end is None else milliseconds(end - start)


def metrics_of(item):
    found = getattr(item, "metrics", None)
    return found if isinstance(found, dict) else {}


class TurnTimer:
    def __init__(self, turn_id, message):
        heard = metrics_of(message)
        self.turn_id = turn_id
        self.stopped = heard.get("stopped_speaking_at")
        self.times = {"stt_ms": milliseconds(heard.get("transcription_delay")),
                      "turn_end_ms": milliseconds(heard.get("end_of_turn_delay"))}
        self.hold = False
        self.began = None

    def asked(self):
        self.began = time.monotonic()

    def answered(self):
        self.times["api_ms"] = between(self.began, time.monotonic())

    def result(self, handle=None):
        """The finished turn. `handle` is the reply's speech, already played out or stopped."""
        times, spoken, interrupted = dict(self.times), False, False
        if handle is not None:
            interrupted = getattr(handle, "interrupted", None) is True
            items = getattr(handle, "chat_items", None)
            played = metrics_of(items[-1]) if isinstance(items, list) and items else {}
            began, ended = played.get("started_speaking_at"), played.get("stopped_speaking_at")
            spoken = began is not None
            times.update(first_audio_ms=between(self.stopped, began), played_ms=between(began, ended),
                         tts_ms=milliseconds(played.get("tts_node_ttfb")))
        return {"turn_id": self.turn_id, **{k: v for k, v in times.items() if v is not None},
                "spoken": spoken, "interrupted": interrupted, "hold": self.hold}


class Reporter:
    """Sends finished timings in the background. `send` is an async function taking the JSON body."""

    def __init__(self, send):
        self.send = send
        self.tasks = set()

    def finish(self, timer, handle=None):
        task = asyncio.create_task(self._finish(timer, handle))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _finish(self, timer, handle):
        try:
            if handle is not None:
                await handle.wait_for_playout()
            body = timer.result(handle)
            logging.info("Turn %s %s", trace_id(timer.turn_id),
                         " ".join(f"{k}={v}" for k, v in body.items() if k != "turn_id"))
            await self._deliver(body)
        except Exception as exc:  # never the caller's problem
            logging.warning("Turn timing not reported (%s)", type(exc).__name__)

    async def _deliver(self, body):
        """An event call counts a spoken yes only after this receipt, so a lost one is sent again. The API keeps the first."""
        for wait in (*RETRY_AFTER, None):
            try:
                return await self.send(body)
            except Exception as exc:
                refused = getattr(getattr(exc, "response", None), "status_code", 500) < 500
                if wait is None or refused:
                    raise
            await asyncio.sleep(wait)

    async def close(self, seconds=1.0):
        """Give the last reply's timing a moment to leave as the call ends."""
        if self.tasks:
            _, late = await asyncio.wait(set(self.tasks), timeout=seconds)
            if late:
                logging.warning("Turn timing not reported (%d at the end of the call)", len(late))
            for task in late:
                task.cancel()
            await asyncio.gather(*late, return_exceptions=True)
