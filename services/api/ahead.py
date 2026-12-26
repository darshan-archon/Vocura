"""Working out the reply before it is needed.

A caller waits for the model, not for the database. Two things can be done while they are not yet waiting:

  * The words are usually known about half a second before the pause that ends the caller's turn is over. The voice
    worker sends them here (`/internal/think`) and the turn is rehearsed.
  * Every free sentence needs a safety screen AND the answer itself. The rehearsal finds out what the answer will need
    while the screen is still running, so the two are asked together instead of one after the other.

A rehearsal is the ordinary turn, run in a transaction that is always rolled back, with the hospital link limited to
public reading (`hospital_link.rehearsing`): it cannot book, register, look up a patient, page anyone or be seen by
staff. Nothing it concludes is used. The only things kept are the model's answers to exact questions, for this call
and these exact words, in memory, for a few seconds. The real turn then runs from the beginning with its own checks and
its own safety screen, and picks up an answer only if it asks the very same question.
"""
import contextvars
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as Late

import model_gate
import model_memory

KEEP_SECONDS = 20
POOL = ThreadPoolExecutor(max_workers=12, thread_name_prefix="ahead")
REHEARSALS = threading.BoundedSemaphore(4)      # database connections a rehearsal may hold at once
_calls = {}
_lock = threading.Lock()
STATS = {"started": 0, "used": 0, "dropped": 0}


class _Answer:
    def __init__(self, job=None):
        self.job, self.future = job, Future()

    def usable(self):
        return self.job is None or self.job.running or self.future.done()


class Thoughts:
    """Model answers worked out for one call and one exact sentence."""

    def __init__(self, call, text):
        self.call, self.text = call, " ".join(text.split())
        self.allowance = model_gate.allowance.get() or model_gate.TurnAllowance()
        self.answers, self.lock, self.stopped, self.born = {}, threading.Lock(), False, time.monotonic()

    def start(self, key, work):
        """Ask in the background; one request per question, whoever asks first."""
        with self.lock:
            found = self.answers.get(key)
            if found or self.stopped:
                return found and found.future
            entry = self.answers[key] = _Answer(model_gate.Job())
        POOL.submit(self._fill, entry, work)
        return entry.future

    def _fill(self, entry, work):
        shared = model_gate.allowance.set(self.allowance)
        model_gate.job.set(entry.job)
        try:
            with model_gate.turn_budget(model_gate.TIMEOUT):
                entry.future.set_result(work())
        except BaseException as exc:       # a future must always be settled, or the real turn would wait for nothing
            entry.future.set_exception(exc)
        finally:
            model_gate.job.set(None)
            model_gate.allowance.reset(shared)

    def take(self, key, work):
        """(answer, was it already on its way) for the real turn: from the rehearsal when it asked this, else asked now."""
        with self.lock:
            entry = self.answers.get(key)
            mine = entry is None or not entry.usable()
            if mine:
                if entry:
                    model_gate.PLACES.drop(entry.job)
                entry = self.answers[key] = _Answer()
        if mine:
            try:
                value = work()
            except BaseException as exc:
                entry.future.set_exception(exc)
                raise
            entry.future.set_result(value)
            return value, False
        model_gate.PLACES.keep(entry.job)   # a real caller is waiting for it now: nobody else may push it aside
        left = model_gate.remaining()
        try:
            value = entry.future.result(timeout=max(0.05, model_gate.TIMEOUT if left is None else left))
        except (model_gate.Dropped, model_gate.Busy, Late):
            return work(), False
        STATS["used"] += 1
        return value, True

    def stop(self):
        with self.lock:
            self.stopped = True
            entries = list(self.answers.values())
        for entry in entries:
            if entry.job and not entry.future.done():
                model_gate.PLACES.drop(entry.job)


def current(turn):
    with _lock:
        found = _calls.get(turn.call_id)
    return found if found and found.text == " ".join(turn.text.split()) and not found.stopped else None


def begin(turn, rehearse, speak):
    """Start working on these words. A newer sentence replaces the older one, whose requests are dropped."""
    now = time.monotonic()
    with _lock:
        old = _calls.get(turn.call_id)
        if old and old.text == " ".join(turn.text.split()) and not old.stopped and now - old.born < KEEP_SECONDS:
            return old
        thoughts = _calls[turn.call_id] = Thoughts(turn.call_id, turn.text)
        stale = [old] if old else []
        for call in [c for c, t in _calls.items() if now - t.born > KEEP_SECONDS]:
            stale.append(_calls.pop(call))
    for one in stale:
        one.stop()
    STATS["started"] += 1
    POOL.submit(_work, thoughts, turn, rehearse, speak)
    return thoughts


def finish(thoughts):
    with _lock:
        if _calls.get(thoughts.call) is thoughts:
            del _calls[thoughts.call]
    thoughts.stop()


def _work(thoughts, turn, rehearse, speak):
    fetched = {}
    try:
        for _ in range(5):
            if thoughts.stopped:
                return
            try:
                with REHEARSALS:
                    draft = contextvars.copy_context().run(rehearse, turn, fetched)
            except model_memory.NeedModel as need:
                key = need.purpose, need.digest
                future = thoughts.start(key, need.fetch)
                if future is None:
                    return
                if need.purpose in ("intent", "danger"):
                    # Assumed only to find out what would be asked next. The real turn waits for the real screen, and a
                    # warning there makes everything found here worthless, never the other way round.
                    fetched[key] = "other" if need.purpose == "intent" else "none"
                    continue
                try:
                    fetched[key] = future.result(timeout=model_gate.TIMEOUT)
                except (model_gate.Dropped, model_gate.Busy, Late):
                    return
                except Exception as exc:
                    fetched[key] = exc
                continue
            if draft and not thoughts.stopped:
                thoughts.start(spoken_key(draft), lambda: speak(draft))
            return
    except Exception as exc:
        # A rehearsal is optional; the real turn does all of this again.
        logging.info("Rehearsal ended early (%s)", type(exc).__name__)


def spoken_key(draft):
    return "speak", (draft["talk"], draft["caller"], draft["text"])
