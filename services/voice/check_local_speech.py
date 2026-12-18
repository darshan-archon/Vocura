"""Offline provider loop: Piper speaks two phrases for the configured English and Hindi recognizers.

Needs the models from prepare_models.py (SPEECH_MODELS). Run: SPEECH_MODELS=<dir> python check_local_speech.py
Prints transcripts, timings and the recognizer capabilities. No network, no API key.
"""
import asyncio
import os
import re
import sys
import time

from providers import ProviderError, check_startup, hindi_model

PHRASES = [
    ("en-IN", "Please book the next available appointment.", r"book|appointment"),
    ("hi-IN", "मेरे सीने में दर्द है।", r"सीने\s+में\s+दर्द"),
]


async def main():
    from livekit import rtc
    from local_speech import LocalRecognizer, LocalSpeech, load_models
    started = time.perf_counter()
    decoder, voices = await asyncio.to_thread(load_models)
    recognizer, speech = LocalRecognizer("en-IN", decoder), LocalSpeech("en-IN", voices)
    print(f"models loaded in {time.perf_counter() - started:.1f}s")
    print(f"recognizer capabilities: streaming={recognizer.capabilities.streaming} interim_results={recognizer.capabilities.interim_results} (final transcripts only)")
    print(f"synthesizer capabilities: streaming={speech.capabilities.streaming} sample_rate={speech.sample_rate}")
    failures = []
    for language, phrase, expected in PHRASES:
        speech.update_options(target_language_code=language)
        recognizer.language = language[:2]
        started = time.perf_counter()
        frames = []
        async with speech.synthesize(phrase) as stream:
            async for event in stream:
                frames.append(event.frame)
        synthesized = time.perf_counter() - started
        audio = rtc.combine_audio_frames(frames)
        seconds = audio.samples_per_channel / audio.sample_rate
        started = time.perf_counter()
        event = await recognizer.recognize(frames)
        decoded = time.perf_counter() - started
        text = event.alternatives[0].text
        ok = bool(re.search(expected, text.lower()))
        indic = language == "hi-IN" and hindi_model() == "indic"
        engine = "IndicConformer" if indic else "Whisper"
        confidence = "unavailable" if indic else f"{event.alternatives[0].confidence:.2f}"
        print(f"{'PASS' if ok else 'FAIL'} {language}: said {phrase!r} -> heard {text!r} "
              f"(piper {synthesized:.2f}s for {seconds:.1f}s audio, {engine} {decoded:.2f}s, "
              f"language {event.alternatives[0].language}, confidence {confidence})")
        if not ok:
            failures.append(language)
    await recognizer.aclose()
    await speech.aclose()
    if failures:
        raise SystemExit("Local speech loop failed for " + ", ".join(failures))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        check_startup({**os.environ, "STT_PROVIDER": "local"})
    except ProviderError as error:
        sys.exit(str(error))
    asyncio.run(main())
