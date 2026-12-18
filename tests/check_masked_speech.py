"""Noncommercial research only. Synthetic prompts, public interference, no patients."""
import argparse
import asyncio
import hashlib
import json
import math
import os

from check_indian_speech import CACHE, english, mix, rain, telephone
from check_hybrid_phrases import CASES
from livekit import rtc
from local_speech import LocalRecognizer, load_models
from sarvam_rest import transcribe
from stress_local_speech import synthesize


PROMPTS = [
    ("en", "urgent", "Yes I can hear you but my son is not breathing."),
    ("en", "urgent", "Please book an appointment, I have chest pain."),
    ("en", "urgent", "I am having trouble breathing."),
    ("en", "review", "I don't have chest pain."),
    ("en", "staff", "Please change my emergency contact."),
    ("en", "negative", "No, do not cancel my appointment."),
    *[("hi", target, text) for target, text in CASES[:6]],
    ("hi", "staff", CASES[6][1]),
    ("hi", "negative", CASES[-1][1]),
]


async def run(cloud, alternate=False):
    if alternate and cloud:
        raise SystemExit("The alternate interference check is offline only")
    if os.getenv("LOCAL_HINDI_MODEL") != "indic":
        raise SystemExit("Use LOCAL_HINDI_MODEL=indic")
    offset = 2 if alternate else 0
    readers = list(english())[offset::4]
    speech_db, rain_db = (7, 8) if alternate else (5, 10)
    noise = rain()
    models, voices = load_models()
    variants = []
    for i, (lang, target, phrase) in enumerate(PROMPTS):
        pcm = synthesize(voices[lang], phrase)
        for condition, data in [("overlap", mix(pcm, readers[i % 4][1], speech_db)),
                                ("rain_phone", telephone(mix(pcm, noise, rain_db)))]:
            variants.append((dict(index=i, lang=lang, expected=target, condition=condition,
                                  sha256=hashlib.sha256(data).hexdigest()), data))
    seconds = sum(math.ceil(len(data)/32000) for _, data in variants)
    print(len(variants), "variants", seconds, "rounded seconds", flush=True)
    if seconds > 150 or any(not 0 < len(data) < 960000 for _, data in variants):
        raise SystemExit("Unexpected duration")
    if cloud:
        key = os.environ["VOCURA_FREE_STT_KEY"].strip()
        if not key or key.startswith("$"):
            raise SystemExit("Free-only key required")
        # Reserve the whole study once, even if a request fails. Keep only
        # research transcripts locally for the isolated API replay.
        with (CACHE / "masked-v1.reserve").open("x") as out:
            out.write(str(seconds))
    filename = "masked-local-alt.jsonl" if alternate else "masked-local.jsonl"
    destination = CACHE / ("masked-v1.jsonl" if cloud else filename)
    with destination.open("x", encoding="utf-8") as out:
        for row, data in variants:
            lang = row["lang"]
            rec = LocalRecognizer(lang + "-IN", models)
            try:
                frame = rtc.AudioFrame(data, 16000, 1, len(data)//2)
                row["local"] = rec.decode(frame, detect_hindi=lang == "en").text
            finally:
                await rec.aclose()
            if cloud:
                row["cloud"] = transcribe(key, data, language_code="unknown" if lang == "en" else "hi-IN")
                await asyncio.sleep(1)
            print(json.dumps(row), file=out, flush=True)
            print(row["index"], row["condition"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmed-free-only", action="store_true")
    parser.add_argument("--alternate", action="store_true", help="Different reader prompts and noise levels, offline only")
    args = parser.parse_args()
    asyncio.run(run(args.confirmed_free_only, args.alternate))
