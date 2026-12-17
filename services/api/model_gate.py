"""How long a caller waits for the language model, and how many replies use it at once.

The model runs on one machine (Ollama). Without a limit, a burst of callers queues inside Ollama and every reply waits
on all the others; with a 45-second timeout a caller could sit in silence that long. Here each request first takes one
of MODEL_CONCURRENCY places (default 2: match OLLAMA_NUM_PARALLEL on the model host), waiting at most
MODEL_WAIT_SECONDS (default 4), then gets MODEL_TIMEOUT_SECONDS (default 8) to answer. A request that cannot get a
place in time raises `Busy`, an httpx error, so callers already treat it like the model being down: a screening
question goes to staff, a guide question is answered with "I'm not sure".

The limit is per API process. With several API processes, divide the model host's parallelism between them.
"""
import os
import threading

import httpx

TIMEOUT = float(os.environ.get("MODEL_TIMEOUT_SECONDS", "8"))
WAIT = float(os.environ.get("MODEL_WAIT_SECONDS", "4"))
KEEP_ALIVE = os.environ.get("MODEL_KEEP_ALIVE", "24h")  # Ollama unloads an idle model after 5 minutes by default
PLACES = threading.BoundedSemaphore(max(1, int(os.environ.get("MODEL_CONCURRENCY", "2"))))


class Busy(httpx.TimeoutException):
    """Every place at the model was taken for longer than MODEL_WAIT_SECONDS."""


def chat(body, verify=True):
    """POST /api/chat on the model host within the time budget; returns the httpx response."""
    body.setdefault("keep_alive", KEEP_ALIVE)
    if not PLACES.acquire(timeout=WAIT):
        raise Busy("The language model is busy")
    try:
        return httpx.post(os.environ["OLLAMA_URL"] + "/api/chat", json=body, timeout=TIMEOUT, verify=verify)
    finally:
        PLACES.release()


def warm(model="qwen3.5:4b"):
    """Load the model when the API starts, so the first caller is not the one who waits for it to load."""
    try:
        with httpx.Client(timeout=120) as client:
            client.post(os.environ["OLLAMA_URL"] + "/api/chat", json={"model": model, "messages": [],
                                                                     "keep_alive": KEEP_ALIVE})
    except (httpx.HTTPError, KeyError):
        pass  # the first real request reports the model as unavailable, as before
