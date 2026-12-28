"""How long a caller waits for the language model, how many replies use it at once, and who goes first.

The model runs on one machine (Ollama, CPU-only on the development laptop: about 3 s a request, one at a time). Without
a limit, a burst of callers queues inside Ollama and every reply waits on all the others. Here:

  * Places. Each request first takes one of MODEL_CONCURRENCY places (default 1: tune to measured throughput on the model
    host). Guide requests wait at most MODEL_WAIT_SECONDS (default 6). Screens can wait longer only
    while successful completions keep freeing places. A stalled model gets no extra queue time.
    Each inference has MODEL_TIMEOUT_SECONDS (default 8) or the remaining turn budget, whichever is shorter.
  * Priority. When requests wait, the safety screen (SCREEN: is this urgent or clinical?) is served before a hospital
    guide lookup or the reading of what the caller wants (GUIDE), then the caller who spoke first. A sentence can need two
    or three questions: each keeps the place of the sentence, so a caller who is half way is finished before a newer one
    starts, instead of running out of time behind them. Under load the screen keeps its place;
    a guide question that cannot get one in time is answered "I could not verify that" instead.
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
import json
import os
import threading
import time
from collections import deque

import httpx
import re
import runtime_trace

TIMEOUT = float(os.environ.get("MODEL_TIMEOUT_SECONDS", "8"))
WAIT = float(os.environ.get("MODEL_WAIT_SECONDS", "6"))
TURN_SECONDS = float(os.environ.get("MODEL_TURN_SECONDS", "14"))
BREAKER_FAILURES = int(os.environ.get("MODEL_BREAKER_FAILURES", "3"))
BREAKER_SECONDS = float(os.environ.get("MODEL_BREAKER_SECONDS", "15"))
KEEP_ALIVE = os.environ.get("MODEL_KEEP_ALIVE", "24h")  # Ollama unloads an idle model after 5 minutes by default
SCREEN, GUIDE, DRAFT, AHEAD = 0, 1, 2, 3  # lower is served first; DRAFT is wording only, refused when anyone else is here; AHEAD is ahead.py working before anyone waits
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


class Dropped(httpx.TransportError):
    """A request made ahead of time that gave its place to a caller who is waiting, or whose words changed."""


class TurnAllowance:
    """Shared between rehearsal threads, deferred reads and the final rendering.
    Failed dispatches consume a place too. Keep a place for a second safety look."""
    def __init__(self):
        self.lock = threading.Lock()
        self.sent = self.ordinary = 0
        self.terminal = False

    def reserve_general(self, *, hosted_public=False):
        with self.lock:
            # A screened public answer runs on a separate provider. Permit
            # one terminal dispatch after three local screens, never after a
            # draft or a residual fourth screen. No retries or extra local jobs.
            separate = hosted_public and not self.ordinary and self.sent == 3
            if self.terminal or (self.sent >= 3 and not separate):
                raise Busy("No public answer budget")
            self.terminal = True
            self.sent += 1

    def reserve(self, screen, *, residual=False):
        with self.lock:
            # One final local-only safety read of an isolated clause. This
            # cannot finance a draft, public request or speculative call.
            if residual and screen and not self.terminal and not self.ordinary and self.sent==3:
                self.sent+=1
                self.terminal=True
                return
            if self.terminal or self.sent >= 3 or (not screen and self.ordinary >= 2):
                raise Busy("Turn inference limit reached")
            self.sent += 1
            self.ordinary += int(not screen)


residual_check = contextvars.ContextVar("residual_check",default=False)
allowance = contextvars.ContextVar("turn_allowance", default=None)


class Job:
    """One request made ahead of time (ahead.py). It may be told to stop at any moment."""

    def __init__(self):
        self.stop = self.running = self.kept = False


job = contextvars.ContextVar("model_job", default=None)


class Places:
    """At most `size` requests at once. Waiting requests are served by priority, then in arrival order.

    `acquire(blocking=False)` and `release()` behave like a semaphore's, so a test can hold every place."""

    def __init__(self, size):
        self.size, self.used = size, 0
        self.limit = max(1, int(os.getenv("MODEL_QUEUE_LIMIT", "16")))
        self.waiting = []  # heap of (priority, when this caller's turn began, ticket)
        self.tickets = itertools.count()
        self.cond = threading.Condition()
        self.last_success = 0.0
        self.jobs = []  # running requests made ahead of time that a waiting caller may push aside

    def drop(self, work):
        """Stop a request made ahead of time, running or still queued."""
        with self.cond:
            work.stop = True
            self.cond.notify_all()

    def keep(self, work):
        """A caller is now waiting for this request: it is ordinary work from here on."""
        with self.cond:
            if work is not None:
                work.kept = True
                if work in self.jobs:
                    self.jobs.remove(work)

    def acquire(self, blocking=True, timeout=None, priority=SCREEN, *, idle_limit=None, work=None):
        with self.cond:
            # Optional phrasing may use idle capacity, never queue behind other callers or take the last place a
            # safety screen could need. Work done ahead of time does not count: it gives way.
            busy = self.used - len(self.jobs)
            if priority == DRAFT and (busy >= max(1, self.size - 1) or any(w[0] < AHEAD for w in self.waiting)):
                return False
            if work is None and self.used >= self.size and self.jobs:
                self.jobs.pop(0).stop = True
            # Bound pending work even if callers arrive faster than the model.
            # Reserve one queue position for screens. Existing tickets keep FIFO order.
            limit = self.limit if priority == SCREEN else max(1, self.limit - 1)
            if len(self.waiting) >= limit:
                return False
            began = time.monotonic()
            mine = (priority, spoke_at.get() or began, next(self.tickets))
            heapq.heappush(self.waiting, mine)
            deadline = None if timeout is None else began + timeout
            try:
                while not (self.used < self.size and self.waiting[0] == mine):
                    if work is not None and work.stop:
                        return False
                    left = None if deadline is None else deadline - time.monotonic()
                    if idle_limit is not None:
                        idle = max(began, self.last_success) + idle_limit - time.monotonic()
                        left = idle if left is None else min(left, idle)
                    if not blocking or (left is not None and left <= 0):
                        return False
                    self.cond.wait(left)
                if work is not None and work.stop:
                    return False
                heapq.heappop(self.waiting)
                self.used += 1
                if work is not None:
                    work.running = True
                    if not work.kept:
                        self.jobs.append(work)
                return True
            finally:
                if mine in self.waiting:  # gave up: let the next in line look again
                    self.waiting.remove(mine)
                    heapq.heapify(self.waiting)
                self.cond.notify_all()

    def release(self, *, success=False, work=None):
        with self.cond:
            if work in self.jobs:
                self.jobs.remove(work)
            if success:
                self.last_success = time.monotonic()
            self.used -= 1
            self.cond.notify_all()

    def queued(self):
        with self.cond:
            return len(self.waiting)


class Breaker:
    """Counts failures in a row; open means fail fast until the cool-down ends, then one trial request."""

    def __init__(self, seconds=None):
        self.seconds = seconds      # None: the model's own setting
        self.lock = threading.Lock()
        self.failures, self.opened_at, self.trial = 0, None, False
        self.opens = 0

    def cool_down(self):
        return BREAKER_SECONDS if self.seconds is None else self.seconds

    def allow(self):
        with self.lock:
            if self.opened_at is None:
                return True
            if time.monotonic() - self.opened_at < self.cool_down() or self.trial:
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
            return "trial" if self.trial or time.monotonic() - self.opened_at >= self.cool_down() else "open"


PLACES = Places(max(1, int(os.environ.get("MODEL_CONCURRENCY", "1"))))
BREAKER = Breaker()
deadline = contextvars.ContextVar("model_deadline", default=None)
spoke_at = contextvars.ContextVar("model_turn_began", default=None)  # the place in the queue of everything one turn asks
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
    place = spoke_at.set(spoke_at.get() or time.monotonic())
    try:
        yield
    finally:
        spoke_at.reset(place)
        deadline.reset(token)


def remaining():
    end = deadline.get()
    return None if end is None else end - time.monotonic()


_remote_retry_at=0.0


def remote_config():
    host=os.getenv("VOCURA_GPU_URL","").rstrip("/")
    token=os.getenv("VOCURA_GPU_TOKEN","")
    if (os.getenv("VOCURA_ENV")=="development" and os.getenv("VOCURA_SYNTHETIC_GPU")=="1"
            and re.fullmatch(r"https://[a-z0-9.-]+",host) and len(token)>=32):
        return host,{"Authorization":"Bearer "+token}
    return None


def remote_status():
    config=remote_config()
    if not config:
        return "disabled"
    url,headers=config
    try:
        r=httpx.get(url+"/health",headers=headers,timeout=3,follow_redirects=False)
        if r.status_code==200 and r.json().get("model")==model() and r.json().get("loaded") is True:
            return "ready"
    except (ValueError,AttributeError,httpx.HTTPError):
        pass
    return "unavailable"


def post(body, timeout, verify, work):
    # The experimental endpoint is opt-in for synthetic traffic only.
    # Never forward speculative streaming jobs or replay a hospital tool.
    global _remote_retry_at
    config=remote_config()
    if (config and work is None and body.get("model")==model() and timeout>=1.5
            and time.monotonic()>=_remote_retry_at):
        start=time.monotonic()
        url,headers=config
        try:
            r=httpx.post(url+"/api/chat",json={**body,"stream":False},headers=headers,
                         timeout=min(timeout*.55,5),follow_redirects=False)
            r.raise_for_status()
            value=r.json()
            if (value["model"]==model() and value["done"] is True and
                    isinstance(value["message"]["content"],str) and value["message"]["content"].strip()):
                return r
        except (httpx.HTTPError,ValueError,KeyError,TypeError):
            pass
        _remote_retry_at=time.monotonic()+30
        timeout-=time.monotonic()-start
        if timeout<MIN_USEFUL:
            raise httpx.ReadTimeout("Remote inference budget exhausted")
    url = os.environ["OLLAMA_URL"] + "/api/chat"
    if work is None:
        return httpx.post(url, json=body, timeout=timeout, verify=verify)
    # Ahead of time: read word by word, so the model host stops writing as soon as the answer is not wanted any more.
    said, until = [], time.monotonic() + timeout
    with httpx.stream("POST", url, json={**body, "stream": True}, timeout=timeout, verify=verify) as response:
        if response.status_code != 200:
            response.read()
            return response
        for line in response.iter_lines():
            if work.stop:
                raise Dropped("Not needed any more")
            if time.monotonic() > until:
                raise httpx.ReadTimeout("Too slow", request=response.request)
            part = json.loads(line) if line.strip() else {}
            if part.get("error"):
                raise httpx.RemoteProtocolError("The language model stopped", request=response.request)
            said.append((part.get("message") or {}).get("content") or "")
            if part.get("done"):
                break
        return httpx.Response(200, json={"message": {"content": "".join(said)}}, request=response.request)


def chat(body, verify=True, priority=SCREEN):
    """POST /api/chat on the model host within the time budget; returns the httpx response."""
    screen_request = priority == SCREEN
    body.setdefault("keep_alive", KEEP_ALIVE)
    # The same context size on every request, or Ollama reloads the model between two of them.
    body["options"] = {**OPTIONS, **body.get("options", {})}
    if not fits(body.get("messages", ()), body["options"].get("num_predict", 0)):
        # Words the model would never see must not be screened as if it had: the caller goes to staff, as when it is down.
        raise ValueError("These words may not fit in the model's context")
    work = job.get()
    if work is not None:
        priority = AHEAD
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
    if not PLACES.acquire(timeout=queue_budget, priority=priority, idle_limit=WAIT if screen else None, work=work):
        BREAKER.cancel_trial()
        if work is not None:
            raise Dropped("Someone who is waiting goes first")
        _count("busy", wait=time.monotonic() - began)
        runtime_trace.span("model_queue", began, "busy")
        raise Busy("The language model is busy")
    waited = time.monotonic() - began
    runtime_trace.span("model_queue", began)
    started = None
    failure = "error"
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
        if (budget := allowance.get()) is not None:
            if residual_check.get() and work is None:       # whoever else is waiting: this caller's words must be read too
                budget.reserve(screen_request,residual=True)
            else:
                budget.reserve(screen_request)
        response = post(body, timeout, verify, work)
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
        BREAKER.cancel_trial()
        raise
    except Dropped:
        BREAKER.cancel_trial()
        failure = "dropped"
        raise
    except httpx.TimeoutException:
        failure = "timeout"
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
        PLACES.release(success=success, work=work)
        if started is not None:
            runtime_trace.span("inference", started, "ok" if success else failure, priority=priority)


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
            "queue_limit": PLACES.limit, "in_use": PLACES.used, "queued": PLACES.queued(),
            "wait_p50_s": percentile(waits, .5), "wait_p95_s": percentile(waits, .95),
            "model_p50_s": percentile(took, .5), "model_p95_s": percentile(took, .95)}


DEFAULT_MODEL = "qwen3.5:4b"
SUPPORTED = {DEFAULT_MODEL, "qwen3.5:9b", "qwen2.5:3b", "qwen2.5:7b"}


def model():
    name = os.getenv("VOCURA_MODEL") or DEFAULT_MODEL
    if name not in SUPPORTED:
        raise ValueError("Unsupported VOCURA_MODEL")
    return name


def loaded():
    """Is the model in Ollama's memory? True when Ollama does not answer: there is nothing to warm until it does."""
    try:
        with httpx.Client(timeout=5) as client:
            return any(item.get("name") == model() for item in client.get(os.environ["OLLAMA_URL"] + "/api/ps").json()["models"])
    except (httpx.HTTPError, KeyError, AttributeError, TypeError, ValueError):
        return True


def warm(name=None):
    """Load the model when the API starts, so the first caller is not the one who waits for it to load."""
    try:
        with httpx.Client(timeout=120) as client:
            client.post(os.environ["OLLAMA_URL"] + "/api/chat", json={"model": name or model(), "messages": [], "options": OPTIONS,
                                                                     "keep_alive": KEEP_ALIVE})
            # Discovery happens off the request path. Unknown is preferable to an
            # invented digest if a compatible inference proxy lacks /api/tags.
            models = client.get(os.environ["OLLAMA_URL"] + "/api/tags", timeout=3).json()["models"]
            for item in models:
                if item.get("name") == (name or model()) and re.fullmatch("[a-f0-9]{64}", item.get("digest") or ""):
                    runtime_trace.digests[item["name"]] = item["digest"]
    except (httpx.HTTPError, KeyError, AttributeError, TypeError, ValueError):
        pass  # the first real request reports the model as unavailable, as before
