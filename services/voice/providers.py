"""Speech provider choice and startup validation. Pure: no LiveKit, no models, no network."""
import os
from pathlib import Path

PROVIDERS = ("sarvam", "local", "hybrid")
DEFAULT_MODELS = "/models"
# Relative to SPEECH_MODELS; prepare_models.py writes exactly these.
MODEL_FILES = (
    "whisper-small/config.json", "whisper-small/tokenizer.json", "whisper-small/vocabulary.txt", "whisper-small/model.bin",
    "en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json",
    "hi_IN-pratham-medium.onnx", "hi_IN-pratham-medium.onnx.json",
)
INDIC_FILES = ("model.int8.onnx", "tokens.txt", "LICENSE")


# Which configuration emits interim (partial) recognition: sarvam only (sarvam.STT interim_results=True); local is final-only. Nothing consumes interim text today
CAPABILITIES = {
    "hybrid": {"streaming": False, "interim_results": False},
    "local": {"streaming": False, "interim_results": False},  # faster-whisper decodes a finished utterance once
    "sarvam": {"streaming": True, "interim_results": True},  # livekit-plugins-sarvam 1.9.1 sarvam.STT capabilities
}


class ProviderError(ValueError):
    """A startup problem whose message names the fix."""


def hindi_model(env=os.environ):
    value = (env.get("LOCAL_HINDI_MODEL") or "small").strip().lower()
    if value not in ("small", "indic"):
        raise ProviderError("Set LOCAL_HINDI_MODEL=small or indic")
    return value


def provider_capabilities(provider):
    return dict(CAPABILITIES[provider])


def model_directory(env=os.environ):
    return Path(env.get("SPEECH_MODELS") or DEFAULT_MODELS)


def check_startup(env=os.environ, exists=os.path.exists):
    """Return the validated provider name or raise ProviderError saying how to fix it."""
    provider = (env.get("STT_PROVIDER") or "sarvam").strip().lower()
    if provider not in PROVIDERS:
        raise ProviderError(f"STT_PROVIDER must be sarvam or local or hybrid (got {provider!r}). "
                            "Use sarvam with SARVAM_API_KEY, or local after running python prepare_models.py --output <dir>.")
    if provider == "sarvam":
        if not (env.get("SARVAM_API_KEY") or "").strip():
            raise ProviderError("STT_PROVIDER=sarvam needs SARVAM_API_KEY. Set SARVAM_API_KEY (Configure.ps1 prompts for it) "
                                "or set STT_PROVIDER=local to use the offline models.")
        return provider
    root = model_directory(env)
    fix = f"Run python prepare_models.py --output {root} (or mount a prepared directory at SPEECH_MODELS), or set STT_PROVIDER=sarvam."
    if not exists(root):
        raise ProviderError(f"STT_PROVIDER={provider} but the speech model directory {root} does not exist. {fix}")
    required = list(MODEL_FILES)
    if hindi_model(env) == "indic":
        required.extend("indic-hi/" + name for name in INDIC_FILES)
        fix += " Include --with-indic for LOCAL_HINDI_MODEL=indic."
    missing = [name for name in required if not exists(root / name)]
    if missing:
        raise ProviderError(f"STT_PROVIDER={provider} but {root} is missing: {', '.join(missing)}. {fix}")
    return provider
