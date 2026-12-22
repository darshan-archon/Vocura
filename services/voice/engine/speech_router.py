"""Speech settings, readiness and the local recognition and synthesis adapter.

Only local providers exist: managed speech adapters, and the router they would need, wait for Phase 2. The adapter wraps
the existing LiveKit factories and loads them only when first used. Nothing here imports LiveKit or a model at module level.
"""
import asyncio
import os
from dataclasses import dataclass


class Failed(Exception):
    """A typed outcome code, never provider text."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Transcript:
    text: str
    final: bool
    confidence: float = None


@dataclass(frozen=True)
class Settings:
    stt: str
    tts: str

    @classmethod
    def read(cls, env=os.environ):
        if (env.get("V2S_REMOTE_SERVICES") or "none") != "none":
            raise SystemExit("V2S_REMOTE_SERVICES must be none here: no remote speech provider is registered.")
        chosen = [env.get(key) or "local" for key in ("V2S_STT", "V2S_TTS")]
        if chosen != ["local", "local"]:
            raise SystemExit("V2S_STT and V2S_TTS must be local.")
        return cls(*chosen)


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
            return Transcript(heard.text, True, heard.confidence or None)
        except Exception:
            raise Failed("unavailable") from None

    async def synthesize(self, text, language):
        _, speech = await self._build(language)
        try:
            return await speech.synthesize(text).collect()
        except Exception:
            raise Failed("unavailable") from None
