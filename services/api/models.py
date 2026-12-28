"""The one place that decides which provider and model answers for each role. Callers name a role, never a model.

Only the local model is registered. A synthetic fixture can scope a trial to one turn's uncached plan.
"""
import asyncio
import collections
import contextlib
import contextvars
import dataclasses
import functools
import logging
import time

import httpx

import model_gate
from reception import model_router, providers


@functools.cache
def _verify():
    # Loading the trust store is slow on Windows, even for local HTTP, so it is reused.
    return httpx.create_ssl_context()


registry = providers.Registry(providers.OllamaLocal(model_gate, verify=_verify, models=(
    model_gate.model(), *sorted(model_gate.SUPPORTED - {model_gate.model()}))))   # VOCURA_MODEL is the one setting; first is the default
router = model_router.Router(registry, model_router.Settings.read(registry=registry))
state = {"not_ready": None}  # model names; None until the first check has finished


@functools.cache
def dialogue():
    """VOCURA_DIALOGUE_MODEL may give the dialogue planner another local model. Spend is shared."""
    import dialogue_tools
    if router.settings.llm_provider != "ollama":
        return router
    settings = dataclasses.replace(router.settings, llm_model=dialogue_tools.model())
    return model_router.Router(registry, settings, ledger=router.ledger)


def _router(role):
    return dialogue() if role in ("clarify", "plan") else router


_trial = contextvars.ContextVar("plan_trial", default=None)


@contextlib.contextmanager
def plan_trial(trial, call_id, policy):
    """Synthetic harness only. Scope the entire turn, including any deferred fetch."""
    active = True
    token = _trial.set((trial, call_id, lambda: policy() if active else None))
    try:
        yield
    finally:
        active = False  # a copied context cannot authorize a later send
        _trial.reset(token)


def ask(role, system, user, schema, tokens):
    """The model's answer. Failures look as they did when callers used model_gate: an httpx error or a ValueError."""
    messages = ({"role": "system", "content": system}, {"role": "user", "content": user})
    try:
        request = providers.Request(role, messages, schema=schema, max_tokens=tokens)
        if role == "plan" and _trial.get() is not None:
            trial, call_id, policy = _trial.get()
            return trial.send(dataclasses.replace(request, call_id=call_id, policy=policy)).value
        return _router(role).send(request).value
    except providers.Failed as failed:
        if failed.code == "bad_response":
            raise ValueError("The model's reply was not in the requested form") from None
        if failed.code == "timeout":
            raise httpx.ReadTimeout("The model did not answer in time") from None
        if failed.code in ("busy", "deadline"):
            raise model_gate.Busy(failed.code) from None
        raise model_gate.Unavailable(failed.code) from None


def version(role):
    """Part of every remembered answer's key, so another model never reuses this one's answers."""
    chosen = _router(role)
    return chosen.settings.llm_provider + "/" + chosen.settings.llm_model


def check():
    """The models that are missing right now, by name."""
    chosen = {each.settings.llm_model: each for each in (router, dialogue())}
    state["not_ready"] = sorted(name for name, each in chosen.items() if each.check_ready())
    return state["not_ready"]


def warm():
    """Load the model as the API starts. A missing one is reported, never fatal: the desk must still come up."""
    dialogue()  # built once, before callers arrive
    with contextlib.suppress(providers.Failed):
        router.send(providers.Request("warm"))
    if check():
        logging.error("Missing language models: %s. Callers who need them will be passed to staff or asked again.",
                      ", ".join(state["not_ready"]))


async def keep_awake(every=180):
    """Ask the model a small question when nobody has for a while. After hours without a call, on 27 December, its first answer
    took more than the 8 seconds that a safety check may take, and the caller went to staff."""
    from main import booking_intent
    while True:
        await asyncio.sleep(every)
        if time.monotonic() - model_gate.PLACES.last_success >= every and not model_gate.PLACES.used:
            await asyncio.to_thread(model_gate.warm)  # may take longer than a caller's question may, so no failure is counted
            with contextlib.suppress(httpx.HTTPError, ValueError, KeyError, TypeError):
                await asyncio.to_thread(booking_intent, "Good morning")


def snapshot():
    """`not_ready` is from the last check: at startup, or when a desk last opened the system page."""
    counters = collections.Counter(router.counters.copy())
    if dialogue() is not router:
        counters.update(dialogue().counters.copy())
    return {"provider": router.settings.llm_provider, "not_ready": state["not_ready"], "counters": dict(counters)}
