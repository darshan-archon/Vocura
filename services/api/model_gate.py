"""How long a caller waits for the language model, how many replies use it at once, and who goes first.

The model runs on one machine (Ollama, CPU-only on the development laptop: about 3 s a request, one at a time). Without
a limit, a burst of callers queues inside Ollama and every reply waits on all the others. Here:

  * Places. Each request first takes one of MODEL_CONCURRENCY places (default 2: match OLLAMA_NUM_PARALLEL on the model
    host). Guide requests wait at most MODEL_WAIT_SECONDS (default 4). Screens can wait longer only
    while successful completions keep freeing places. A stalled model gets no extra queue time.
    Each inference has MODEL_TIMEOUT_SECONDS (default 8) or the remaining turn budget, whichever is shorter.
  * Priority. When requests wait, the safety screen (SCREEN: is this urgent or clinical?) is served before a hospital
    guide lookup (GUIDE: which approved passage answers this?), then first come, first served. Under load the screen
    keeps its place; a guide question that cannot get one in time is answered "I could not verify that" instead.
  * Turn budget. One caller turn may ask the model more than once (screen, then guide). `turn_budget()` caps the total
    (MODEL_TURN_SECONDS, default 14 including dispatch), so a caller is never left in silence for two full timeouts.
  * Breaker. After MODEL_BREAKER_FAILURES (default 3) failures in a row (refused, timed out, 429, 5xx), the model is treated as
    down for MODEL_BREAKER_SECONDS (default 15): requests fail at once instead of each waiting out the timeout. Then one
    trial request goes through; if it answers, the model is back.

Every refusal raises an httpx error (`Busy` or `Unavailable`), so callers already treat it like the model being down:
a screening question goes to staff, a guide question is answered "I could not verify that". Nothing here ever blocks the
deterministic urgent screen (safety.py, routing.py), which runs before any model call.

The limits are per API process. With several API processes, divide the model host's parallelism between them.
"""
import contextlib
import contextvars
import heapq
import itertools
import os
import threading
import time
from collections import deque

import httpx

TIMEOUT = float(os.environ.get("MODEL_TIMEOUT_SECONDS", "8"))
WAIT = float(os.environ.get("MODEL_WAIT_SECONDS", "4"))
TURN_SECONDS = float(os.environ.get("MODEL_TURN_SECONDS", "14"))
BREAKER_FAILURES = int(os.environ.get("MODEL_BREAKER_FAILURES", "3"))
BREAKER_SECONDS = float(os.environ.get("MODEL_BREAKER_SECONDS", "15"))
KEEP_ALIVE = os.environ.get("MODEL_KEEP_ALIVE", "24h")  # Ollama unloads an idle model after 5 minutes by default
SCREEN, GUIDE = 0, 1  # lower is served first
# Empty: Ollama decides. A smaller context (MODEL_NUM_CTX) lets the whole model fit on a 4 GB graphics card (MODEL_NUM_GPU=99).
# Every request must send the same values: Ollama reloads the model, for 10 to 25 seconds, whenever they change.
OPTIONS = {name: int(os.environ[key]) for name, key in (("num_ctx", "MODEL_NUM_CTX"), ("num_gpu", "MODEL_NUM_GPU")) if os.environ.get(key)}


def fits(messages, answer):
    """False if these messages might not fit in the context. Ollama would then drop part of them without a word."""
    text = "".join(message["content"] for message in messages)
    wide = sum(ord(letter) > 127 for letter in text)
    return "num_ctx" not in OPTIONS or (len(text) - wide) / 3 + wide + answer <= OPTIONS["num_ctx"]
MIN_USEFUL = 0.3  # seconds: less budget than this is not worth a request


class Busy(httpx.TimeoutException):
    """No place at the model within the wait, or the caller's turn budget is spent."""


class Unavailable(httpx.TransportError):
    """The breaker is open: the model failed several times in a row and is being given time to recover."""


class Places:
    """At most `size` requests at once. Waiting requests are served by priority, then in arrival order.

    `acquire(blocking=False)` and `release()` behave like a semaphore's, so a test can hold every place."""

    def __init__(self, size):
        self.size, self.used = size, 0
        self.waiting = []  # heap of (priority, ticket)
        self.tickets = itertools.count()
        self.cond = threading.Condition()
        self.last_success = 0.0

    def acquire(self, blocking=True, timeout=None, priority=SCREEN, *, idle_limit=None):
        with self.cond:
            mine = (priority, next(self.tickets))
            heapq.heappush(self.waiting, mine)
            began = time.monotonic()
            deadline = None if timeout is None else began + timeout
            try:
                while not (self.used < self.size and self.waiting[0] == mine):
                    left = None if deadline is None else deadline - time.monotonic()
                    if idle_limit is not None:
                        idle = max(began, self.last_success) + idle_limit - time.monotonic()
                        left = idle if left is None else min(left, idle)
                    if not blocking or (left is not None and left <= 0):
                        return False
                    self.cond.wait(left)
                heapq.heappop(self.waiting)
                self.used += 1
                return True
            finally:
                if mine in self.waiting:  # gave up: let the next in line look again
                    self.waiting.remove(mine)
                    heapq.heapify(self.waiting)
                self.cond.notify_all()

    def release(self, *, success=False):
        with self.cond:
            if success:
                self.last_success = time.monotonic()
            self.used -= 1
            self.cond.notify_all()

    def queued(self):
        with self.cond:
            return len(self.waiting)


class Breaker:
    """Counts failures in a row; open means fail fast until the cool-down ends, then one trial request."""

    def __init__(self):
        self.lock = threading.Lock()
        self.failures, self.opened_at, self.trial = 0, None, False
        self.opens = 0

    def allow(self):
        with self.lock:
            if self.opened_at is None:
                return True
            if time.monotonic() - self.opened_at < BREAKER_SECONDS or self.trial:
                return False
            self.trial = True  # half open: exactly one request tries
            return True

    def succeeded(self):
        with self.lock:
            self.failures, self.opened_at, self.trial = 0, None, False

    def failed(self):
        with self.lock:
            self.failures += 1
            if self.trial or self.failures >= BREAKER_FAILURES:
                if self.opened_at is None or self.trial:
                    self.opens += 1
                self.opened_at, self.trial = time.monotonic(), False

    def cancel_trial(self):
        """A trial request that never reached the model leaves the breaker as it was, so another may try."""
        with self.lock:
            self.trial = False

    def state(self):
        with self.lock:
            if self.opened_at is None:
                return "closed"
            return "trial" if self.trial or time.monotonic() - self.opened_at >= BREAKER_SECONDS else "open"


PLACES = Places(max(1, int(os.environ.get("MODEL_CONCURRENCY", "2"))))
BREAKER = Breaker()
deadline = contextvars.ContextVar("model_deadline", default=None)
_stats_lock = threading.Lock()
STATS = {"shared": 0, "requests": 0, "answered": 0, "busy": 0, "failed": 0, "fast_failed": 0}
WAITS = deque(maxlen=500)  # seconds each recent request waited for a place
LATENCY = deque(maxlen=500)  # seconds each recent answered request took at the model


def _count(name, wait=None, took=None):
    with _stats_lock:
        STATS[name] += 1
        if wait is not None:
            WAITS.append(wait)
        if took is not None:
            LATENCY.append(took)


def count_shared():
    _count("shared")


@contextlib.contextmanager
def turn_budget(seconds=None):
    """All model requests inside share one time budget (one caller turn)."""
    token = deadline.set(time.monotonic() + (TURN_SECONDS if seconds is None else seconds))
    try:
        yield
    finally:
        deadline.reset(token)


def remaining():
    end = deadline.get()
    return None if end is None else end - time.monotonic()


def chat(body, verify=True, priority=SCREEN):
    """POST /api/chat on the model host within the time budget; returns the httpx response."""
    body.setdefault("keep_alive", KEEP_ALIVE)
    _count("requests")
    left = remaining()
    if left is not None and left < MIN_USEFUL:
        _count("busy")
        raise Busy("This turn has used its time with the model")
    if not BREAKER.allow():
        _count("fast_failed")
        raise Unavailable("The language model is not answering; trying again shortly")
    began = time.monotonic()
    # A healthy queue can use the remainder of the turn. Spurious wakeups,
    # failures and other waiters timing out must never renew this grace.
    screen = priority == SCREEN and left is not None
    queue_budget = WAIT if left is None else min(WAIT, left)
    if screen:
        queue_budget = max(0, left - MIN_USEFUL)
    if not PLACES.acquire(timeout=queue_budget, priority=priority, idle_limit=WAIT if screen else None):
        BREAKER.cancel_trial()
        _count("busy", wait=time.monotonic() - began)
        raise Busy("The language model is busy")
    waited = time.monotonic() - began
    timeout = TIMEOUT
    success = False
    try:
        left = remaining()
        if left is not None and left < MIN_USEFUL:
            BREAKER.cancel_trial()
            _count("busy", wait=waited)
            raise Busy("Insufficient time to screen this turn")
        timeout = TIMEOUT if left is None else min(TIMEOUT, left)
        started = time.monotonic()
        response = httpx.post(os.environ["OLLAMA_URL"] + "/api/chat", json=body, timeout=timeout, verify=verify)
        success = response.status_code == 200
        if not success:
            if response.status_code >= 500 or response.status_code == 429:
                BREAKER.failed()
            else:
                BREAKER.cancel_trial()
            _count("failed", wait=waited)
        else:
            BREAKER.succeeded()
            _count("answered", wait=waited, took=time.monotonic() - started)
        return response
    except Busy:
        raise
    except httpx.TimeoutException:
        if timeout < TIMEOUT:  # cut short by the caller's turn budget: says nothing about the model's health
            BREAKER.cancel_trial()
            _count("busy", wait=waited)
        else:
            BREAKER.failed()
            _count("failed", wait=waited)
        raise
    except httpx.HTTPError:
        BREAKER.failed()
        _count("failed", wait=waited)
        raise
    finally:
        PLACES.release(success=success)


def percentile(values, share):
    values = sorted(values)
    if not values:
        return None
    return round(values[min(len(values) - 1, int(share * len(values)))], 3)


def snapshot():
    """For /internal/metrics and the staff system page: counts since start, recent waits, and the breaker."""
    with _stats_lock:
        waits, took, counts = list(WAITS), list(LATENCY), dict(STATS)
    return {**counts, "breaker": BREAKER.state(), "breaker_opens": BREAKER.opens, "places": PLACES.size,
            "in_use": PLACES.used, "queued": PLACES.queued(),
            "wait_p50_s": percentile(waits, .5), "wait_p95_s": percentile(waits, .95),
            "model_p50_s": percentile(took, .5), "model_p95_s": percentile(took, .95)}


def warm(model="qwen3.5:4b"):
    """Load the model when the API starts, so the first caller is not the one who waits for it to load."""
    try:
        with httpx.Client(timeout=120) as client:
            client.post(os.environ["OLLAMA_URL"] + "/api/chat", json={"model": model, "messages": [], "options": OPTIONS,
                                                                     "keep_alive": KEEP_ALIVE})
    except (httpx.HTTPError, KeyError):
        pass  # the first real request reports the model as unavailable, as before
