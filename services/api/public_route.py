"""Admission and lifetime of restricted, first-turn public answers.
Only the event loop calls Provider.ask, with two reviewed enums and a deadline.
"""
import asyncio
import contextvars
import time

import model_gate
from contextlib import contextmanager

import anyio
import psycopg

import model_router
import public_dialogue
import workflow_dialogue
import model_memory
from restricted_groq import Outcome

current = contextvars.ContextVar("public_request", default=None)
_pending = {}


class ProviderPaused(Exception):
    """The public route was disabled but the patient's turn is still live."""


def candidate(text):
    return (workflow_dialogue.enabled() and bool(workflow_dialogue.cues(text))) or public_dialogue.candidate(text) or any(model_router.classify(text, lang) for lang in ("en-IN", "hi-IN"))


def invalidate(call, turn_id=None):
    # Fast cancellation within the process. Other replicas see the DB fence.
    for ticket, event in tuple(_pending.get(call, {}).items()):
        if ticket[0] != turn_id:
            event.set()


@contextmanager
def scope(request, turn, provider):
    invalidate(turn.call_id, turn.turn_id)
    if not provider or not candidate(turn.text):
        yield
        return
    obsolete = asyncio.Event()
    ticket = (turn.turn_id, obsolete)
    _pending.setdefault(turn.call_id, {})[ticket] = obsolete
    token = current.set((provider, request, obsolete))
    fresh = model_memory.fresh_screens.set(True)
    try:
        yield
    finally:
        obsolete.set()
        current.reset(token)
        model_memory.fresh_screens.reset(fresh)
        entries = _pending[turn.call_id]
        entries.pop(ticket)
        if not entries:
            _pending.pop(turn.call_id)


# No transcript or identifying value is selected. Same predicate under the
# initial call lock, immediately before dispatch and on the commit pass.
CLEAN = """SELECT 1 FROM calls c JOIN call_control x ON x.call_id=c.id
    WHERE c.id=%s AND call_live(c) AND x.owner_epoch=%s AND x.mode='on'
    AND NOT c.paused AND c.his_patient IS NULL AND NOT c.identity_disputed
    AND c.registry_patient IS NULL AND c.registry_mode IS NULL
    AND c.offered IS NULL AND c.relations='{}' AND c.standing='{}' AND c.intake_alias='' AND c.intake_reason=''
    AND c.preferred_date IS NULL AND c.period='any' AND c.channel='web'
    AND NOT c.slots_asked AND c.doctor_choice IS NULL AND c.slot_choices IS NULL
    AND NOT EXISTS (SELECT 1 FROM bookings WHERE call_id=c.id)
    AND EXISTS (SELECT 1 FROM clinics k WHERE k.id=c.clinic AND k.department_code='general')
    AND NOT EXISTS (SELECT 1 FROM turns WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM return_sessions WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM hospital_sessions WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM handoffs WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM pending_screens WHERE call_id=c.id AND turn_id<>%s)
    AND NOT EXISTS (SELECT 1 FROM open_writes WHERE call_id=c.id)"""


# Only extend a history made entirely of public turns, with no concealed
# change to the version. Keep all other admission checks identical.
PUBLIC_CHAIN = CLEAN.replace("NOT EXISTS (SELECT 1 FROM turns WHERE call_id=c.id)",
    """(SELECT count(*) FROM turns WHERE call_id=c.id)=%s
    AND NOT EXISTS (SELECT 1 FROM turns WHERE call_id=c.id AND
        ((dialogue->>'public_brief' IS NULL AND NOT COALESCE(
            dialogue->>'public_greeting'='true' AND dialogue->'decision'->>'base_version'='0'
            AND dialogue->>'reference'='greet',false))
        OR dialogue->>'scope' IS DISTINCT FROM 'public_only'
        OR dialogue->>'playback' IN ('interrupted','suppressed','substituted')))""")


# During a protected step, only the reviewed semantic projection may leave.
# Require the exact stage, controller revision, turn count and playback receipt.
WORKFLOW = """SELECT 1 FROM calls c JOIN call_control x ON x.call_id=c.id
    JOIN hospital_sessions s ON s.call_id=c.id
    WHERE c.id=%s AND call_live(c) AND x.owner_epoch=%s AND x.mode='on'
    AND NOT c.paused AND NOT c.identity_disputed AND c.channel='web'
    AND c.offered IS NULL AND s.stage=%s AND x.revision=%s
    AND (SELECT count(*) FROM turns WHERE call_id=c.id)=%s
    AND (SELECT turn_id FROM turns WHERE call_id=c.id ORDER BY at DESC LIMIT 1)=%s
    AND NOT EXISTS (SELECT 1 FROM handoffs WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM return_sessions WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM open_writes WHERE call_id=c.id)
    AND NOT EXISTS (SELECT 1 FROM pending_screens WHERE call_id=c.id AND turn_id<>%s)"""


def wait_for_origin(call, turn_id):
    # Called only outside the planning transaction. A replica returning an
    # immediate abstention could win the turn lock and cancel the real answer.
    # Re-enter locked_turn to enforce digest, ownership and freshness checks.
    deadline = time.monotonic() + min(2.2, model_gate.remaining() or 0)
    try:
        with psycopg.connect(autocommit=True, connect_timeout=2) as db:
            db.execute("SET statement_timeout='180ms'")
            while time.monotonic() < deadline:
                if db.execute("SELECT 1 FROM turns WHERE call_id=%s AND turn_id=%s",
                              (call, turn_id)).fetchone():
                    break
                time.sleep(.06)
    except psycopg.Error:
        return Outcome("guard")
    return Outcome("duplicate")


def admit_once(db, turn, need):
    # Outside the rolled-back planning savepoint, still under the call lock.
    # One irrevocable attempt even after a timeout, crash or parallel replay.
    if getattr(need,"previous_public",None):
        # Advance the one-row fence only after the previous turn committed.
        # An in-flight or abandoned successor cannot authorize another send.
        claimed=db.execute("""UPDATE public_dispatches SET turn_id=%s
            WHERE call_id=%s AND turn_id=%s AND turn_id<>%s RETURNING 1""",
            (turn.turn_id,turn.call_id,need.previous_public,turn.turn_id)).fetchone()
    else:
        claimed = db.execute("""INSERT INTO public_dispatches(call_id,turn_id) VALUES (%s,%s)
                         ON CONFLICT DO NOTHING RETURNING 1""", (turn.call_id, turn.turn_id)).fetchone()
    if not claimed:
        same = db.execute("SELECT 1 FROM public_dispatches WHERE call_id=%s AND turn_id=%s",
                          (turn.call_id, turn.turn_id)).fetchone()
        need.model = (lambda: wait_for_origin(turn.call_id, turn.turn_id)) if same else lambda: Outcome("duplicate")
    # Both screens are complete. A new turn can now preempt this optional answer.
    db.execute("DELETE FROM pending_screens WHERE call_id=%s AND turn_id=%s", (turn.call_id, turn.turn_id))


async def monitored(provider, request, obsolete, identity, concept, lang, seconds):
    async def valid():
        if obsolete.is_set() or await request.is_disconnected():
            return False
        async with await psycopg.AsyncConnection.connect(autocommit=True) as db:
            if provider.budget and await (await db.execute(
                    "SELECT 1 FROM groq_control WHERE singleton AND disabled")).fetchone():
                raise ProviderPaused
            query=PUBLIC_CHAIN if isinstance(concept,public_dialogue.Brief) else CLEAN
            if getattr(concept,"stage",""):
                query=WORKFLOW
            row = await (await db.execute(query, identity)).fetchone()
            return bool(row) and not obsolete.is_set()

    task = ticket = None
    result = Outcome("cancelled")
    budget = provider.budget
    if budget is None and not provider.simulated:
        return provider.report(Outcome("guard"))
    try:
        async with asyncio.timeout(seconds):
            if not await valid():
                return Outcome("obsolete")
            if budget:
                ticket, denied = await budget.reserve(provider.config.model, simulated=provider.simulated)
                if denied:
                    return provider.report(Outcome(denied))
                if not await valid():
                    result = Outcome("obsolete")
                    return result
            task = asyncio.create_task(provider.ask(concept, lang, seconds, reservation=ticket))
            while not task.done():
                await asyncio.wait({task}, timeout=.1)
                if task.done():
                    break
                if not await valid():
                    return Outcome("obsolete")
            result = task.result()
            if not await valid():
                return Outcome("obsolete")
    except ProviderPaused:
        result = Outcome("disabled")
    except TimeoutError:
        result = Outcome("timeout")
    except psycopg.Error:
        result = Outcome("guard")
    finally:
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if ticket:
            try:
                observed = result
                if task and task.done() and not task.cancelled() and not task.exception():
                    # Even when eligibility vanished or its recheck failed,
                    # retain an observed upstream 401/429 for other replicas.
                    observed = task.result()
                if not await budget.finish(ticket, observed, provider.until - provider.clock()):
                    result = Outcome("guard")
            except (psycopg.Error, TimeoutError):
                # A reservation without a receipt still consumes its full cap.
                result = Outcome("guard")
    return result


def dispatch(route, identity, seconds, brief=None):
    provider, request, obsolete = current.get()
    return anyio.from_thread.run(monitored, provider, request, obsolete, identity,
                                 brief or route.concept, route.language, seconds)
