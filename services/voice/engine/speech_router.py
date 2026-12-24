"""Speech settings, the local recognition and synthesis adapter, and the route that may send an utterance out.

This covers the V2S_* settings only. In this route local is the default and the answer to every doubt, and the worker
registers no remote provider for it; docs/v2s/M8-1-WIRING.md says what an approved trial would add. The older
STT_PROVIDER=sarvam path in worker.py is separate, sends audio out, and has none of the checks here. The adapter wraps the
existing LiveKit factories and loads them only when first used. Nothing here imports LiveKit or a model at module level.
"""
import asyncio
import logging
import math
import os
import threading
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import sarvam_keys

LANGUAGES = {"en": "en-IN", "hi": "hi-IN", "en-IN": "en-IN", "hi-IN": "hi-IN"}
PRIVATE_STAGES = frozenset({"identity", "digits", "codes"})
SECOND = 32000  # bytes of 16 kHz mono PCM
MAX_AUDIO = 30 * SECOND
MAX_SECONDS = 4.0  # whatever an approval says; also keeps the authorization made before each send fresh
NOT_CHARGED = frozenset({"quota_exhausted", "rate_limited", "auth"})
# After one of these the rest of the call stays local, so a caller waits for a bad service once.
STOPS = NOT_CHARGED | {"timeout", "unavailable", "bad_reply", "already_sent"}


class Failed(Exception):
    """A typed outcome code, never provider text."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Transcript:
    text: str = field(repr=False)
    final: bool
    confidence: float = None
    language: str = None  # what the recognizer heard, if it says


def micro(env, name):
    try:
        value = Decimal(env.get(name) or "0") * 1_000_000
        if value.is_finite() and value > 0 and value == int(value):
            return int(value)
    except InvalidOperation:
        pass
    raise SystemExit(f"{name} must be a positive amount with at most six decimals for a remote recognizer.")


@dataclass(frozen=True)
class Settings:
    stt: str
    tts: str
    remote: frozenset = frozenset()
    per_call: int = 0  # micro-units of the approved currency
    per_day: int = 0

    @classmethod
    def read(cls, env=os.environ, registered=()):
        names = env.get("V2S_REMOTE_SERVICES") or "none"
        remote = frozenset() if names == "none" else frozenset(name.strip() for name in names.split(","))
        if not remote <= set(registered):
            raise SystemExit("V2S_REMOTE_SERVICES must be none or name only registered remote speech providers.")
        stt, tts = [env.get(key) or "local" for key in ("V2S_STT", "V2S_TTS")]
        if stt not in {"local", *remote} or tts != "local":
            raise SystemExit("V2S_TTS must be local, and V2S_STT local or a service that V2S_REMOTE_SERVICES enables.")
        if stt == "local":
            return cls(stt, tts, remote)
        return cls(stt, tts, remote, micro(env, "V2S_MAX_REMOTE_COST_PER_CALL"), micro(env, "V2S_MAX_REMOTE_COST_PER_DAY"))


def installed():
    """Raises providers.ProviderError naming the missing files."""
    from providers import check_startup
    check_startup({**os.environ, "STT_PROVIDER": "local"})


def local_factory():
    from local_speech import LocalRecognizer, LocalSpeech, load_models
    decoder, voices = load_models()
    return lambda language: (LocalRecognizer(language, decoder), LocalSpeech(language, voices))


class LocalSpeechAdapter:
    def __init__(self, factory=local_factory, installed=installed):
        self.factory, self.installed = factory, installed
        self.loading = None

    def ready(self):
        try:
            self.installed()
            return True
        except Exception:
            return False

    async def _build(self, language):
        task = self.loading
        if task is None:
            task = self.loading = asyncio.ensure_future(asyncio.to_thread(self.factory))
        try:
            # A caller's deadline must not abandon the load and start a second one.
            return (await asyncio.shield(task))(language)
        except Exception:
            if task.done() and task.exception() and self.loading is task:
                self.loading = None  # the next caller tries again
            raise Failed("not_ready") from None

    async def recognize(self, audio, language):
        recognizer, _ = await self._build(language)
        try:
            heard = (await recognizer.recognize(audio)).alternatives[0]
            # LiveKit leaves confidence at zero when the decoder reports none.
            return Transcript(heard.text, True, heard.confidence or None, getattr(heard, "language", None))
        except Exception:
            raise Failed("unavailable") from None

    async def synthesize(self, text, language):
        _, speech = await self._build(language)
        try:
            return await speech.synthesize(text).collect()
        except Exception:
            raise Failed("unavailable") from None


@dataclass(frozen=True)
class Policy:
    """Current facts about the call. The defaults deny."""
    stage: str = None
    consent: bool = False  # this session's own permission for outside recognition
    fixture: str = None  # the approved synthetic material being played


@dataclass(frozen=True)
class Heard:
    utterance_id: str
    text: str = field(repr=False)
    final: bool
    language: str
    provider: str
    confidence: float = None
    reason: str = None  # why the approved service did not answer
    repeat: bool = False  # nothing was recognized: ask the caller to say it again


class _Sending:
    """What the provider's thread and the call share about one utterance."""

    def __init__(self):
        self.lock = threading.Lock()
        self.closed = self.reserved = self.sent = self.billable = False
        self.cost = None


class Route:
    """Recognition for one call: the approved service if every condition holds at the moment of sending, else local.

    A provider has `name`, `region` and `send(utterance_id, language, timeout, release)`. It gets the key and the audio
    only from `release()`, once, which checks everything again; it must connect first. It returns remote_speech.Reply
    items or raises Failed. `local` is LocalSpeechAdapter.recognize, or None if the owner runs its own local pass.
    """

    def __init__(self, call_id, settings, local, provider=None, *, approval=None, ledger=None, policy=None,
                 authorize=None, env=os.environ, clock=time.monotonic):
        self.call_id, self.settings, self.local, self.provider = call_id, settings, local, provider
        self.approval, self.ledger, self.policy, self.authorize = approval, ledger, policy, authorize
        self.env, self.clock = env, clock
        self.taken = set()
        self.stopped = False

    async def hear(self, utterance_id, audio, language, spoken=None):
        """The one final for this utterance, or None if it was already given out. `spoken` is the Policy read when the
        caller began to speak: audio captured in a private stage stays here even after that stage ends."""
        if utterance_id in self.taken:
            return None
        self.taken.add(utterance_id)
        try:
            found = await self._remote(utterance_id, audio, language, spoken)
            if isinstance(found, Heard):
                return found
            if found != "remote_disabled":
                logging.info("Recognition stays local: %s", found)
            return await self._here(utterance_id, audio, language, found)
        except BaseException:
            self.taken.discard(utterance_id)  # nothing was given out
            raise

    async def _here(self, utterance_id, audio, language, reason):
        try:
            words = await self.local(audio, language)
            return Heard(utterance_id, words.text, True, LANGUAGES.get(words.language, language), "local",
                         words.confidence, reason)
        except Exception:  # or there is no local recognizer
            return Heard(utterance_id, "", True, language, "local", None, reason, True)

    def _allowed(self, language, spoken):
        """The current approval, or Failed with the reason this audio may not leave now."""
        service = self.provider
        if service is None or self.settings.stt != service.name or service.name not in self.settings.remote:
            raise Failed("remote_disabled")
        if self.stopped:
            raise Failed("stopped")
        try:
            approval, policy = self.approval(), self.policy()
            if (approval.service, approval.region) != (service.name, service.region):
                raise Failed("not_approved")
            if policy.stage != "public":
                raise Failed("private_stage" if policy.stage in PRIVATE_STAGES else "unknown_stage")
            if policy.consent is not True:
                raise Failed("no_consent")
            if policy.fixture not in approval.fixtures:
                raise Failed("not_synthetic")
            if policy != spoken:
                raise Failed("state_changed")
            if language not in LANGUAGES:
                raise Failed("unsupported_language")
            if min(self._caps(approval)) <= 0:
                raise Failed("no_budget")
            return approval
        except Failed:
            raise
        except Exception:
            raise Failed("unknown_state") from None

    def _caps(self, approval):
        return min(approval.per_call, self.settings.per_call), min(approval.per_day, self.settings.per_day)

    async def _remote(self, utterance_id, audio, language, spoken):
        """Heard, or the code that says why the local recognizer is needed."""
        sending, request, code = _Sending(), f"{self.call_id}:{utterance_id}", None
        try:
            approval = self._allowed(language, spoken)
            if not 0 < len(audio) < MAX_AUDIO or len(audio) % 2:
                raise Failed("bad_audio")
            async with asyncio.timeout(min(approval.seconds, MAX_SECONDS)):
                heard = await self._send(request, utterance_id, audio, language, spoken, approval, sending)
        except Failed as error:
            code = error.code
        except TimeoutError:
            code = "timeout"
        except Exception:
            code = "unavailable"
        finally:
            sending.closed = True  # a thread that is still connecting may no longer send
            if sending.reserved:
                try:
                    await asyncio.to_thread(self._book, request, sending)
                except Exception:  # it stays reserved and counts as spent; the record stops other calls (UNSETTLED_SECONDS)
                    self.stopped = True
                    logging.warning("Remote recognition stopped: the spend record could not be written")
        if code is None:
            try:
                self._allowed(language, spoken)  # permission withdrawn meanwhile: the answer is not used
                return heard
            except Failed as error:
                code = error.code
        self.stopped = self.stopped or code in STOPS
        return code

    async def _send(self, request, utterance_id, audio, language, spoken, approval, sending):
        deadline = self.clock() + min(approval.seconds, MAX_SECONDS)
        keys = [sarvam_keys.Key(key) for key in
                sarvam_keys.in_order(sarvam_keys.configured(self.env, approval.credentials))]
        if not keys:
            raise Failed("no_key")
        # One reservation covers every key: a refused key is not charged, and the audio is the same.
        cost = math.ceil(len(audio) / SECOND) * approval.price
        state = await asyncio.to_thread(self.ledger.reserve, request, self.call_id, cost, *self._caps(approval))
        if state != "reserved":
            raise Failed("duplicate" if state == "duplicate" else "no_budget")
        sending.reserved = True
        for key in keys:
            self._allowed(language, spoken)
            if await self.authorize() is not True:
                raise Failed("not_authorized")
            released = []

            def release():
                with sending.lock:
                    if released:
                        raise Failed("already_sent")
                    now = self._allowed(language, spoken)
                    if key not in sarvam_keys.configured(self.env, now.credentials):
                        raise Failed("no_key")
                    if not self.ledger.holds(request, *self._caps(now)):
                        raise Failed("no_budget")
                    self._allowed(language, spoken)  # again: the record above can wait for other calls
                    if sending.closed or self.clock() >= deadline:
                        raise Failed("timeout")
                    released.append(True)
                    sending.sent = sending.billable = True
                    return key, audio

            def post():
                return self.provider.send(utterance_id, language, deadline - self.clock(), release)
            try:
                replies = await asyncio.to_thread(post)
            except Failed as error:
                if released and error.code in NOT_CHARGED:
                    sending.billable = False
                if not released or error.code != "quota_exhausted":
                    raise
                sarvam_keys.note(key, False)
                continue
            sending.cost = usage(replies, approval.price)
            if self.clock() >= deadline:
                raise Failed("timeout")
            if not released:
                raise Failed("bad_reply")
            text, heard = final(replies, utterance_id, language)
            if sarvam_keys.tag(key) in sarvam_keys.failures():
                sarvam_keys.note(key, True)
            return Heard(utterance_id, text, True, heard, self.provider.name)
        raise Failed("quota_exhausted")

    def _book(self, request, sending):
        with sending.lock:
            if sending.billable:
                self.ledger.settle(request, sending.cost)
            elif sending.sent:
                self.ledger.settle(request, 0)
            else:
                self.ledger.release(request)


def usage(replies, price):
    """The charge in micro-units, or None if the provider did not say."""
    try:
        seconds = max(reply.seconds for reply in replies)
        return math.ceil(seconds * price) if seconds >= 0 else None
    except (TypeError, ValueError, OverflowError, AttributeError):
        return None


def final(replies, utterance_id, language):
    """(text, language) of the one final for this utterance. Two that disagree are as bad as none."""
    try:
        (text, heard), = {(reply.text.strip(), LANGUAGES[reply.language or language]) for reply in replies
                          if reply.final is True and reply.utterance_id == utterance_id}
    except (TypeError, ValueError, KeyError, AttributeError):
        raise Failed("bad_reply") from None
    if not text:
        raise Failed("no_words")  # noise, usually; the local recognizer decides
    if len(text) > 3000 or not any(c.isalnum() for c in text) or any(ord(c) < 32 and not c.isspace() for c in text):
        raise Failed("bad_reply")
    return text, heard
