"""Speak each caller line and hear it back through the same speech recogniser the voice worker uses.

Runs inside the voice container, which holds the speech provider's key (never printed or written anywhere):

    python speech.py lines plan.json heard.json [--audio DIR]     synthesise + transcribe every caller line
    python speech.py tts results.json tts.json [--sample 40]       time speech synthesis of the receptionist's replies

lines: each caller line is synthesised with Sarvam bulbul:v3 (alternating a female and a male voice per call;
a | in a line is a 0.9 s pause, as a caller hesitating), then transcribed with Sarvam saaras:v3 in transcribe mode,
as services/voice/worker.py configures it. heard.json maps each line key to {"heard", "stt_ms", "seconds"}; it is
written after every line, so an interrupted run resumes where it stopped. The run_eval.py "run --transcripts" step
then sends what was heard, not what was written.
tts: times the synthesis of the first sentence of each reply (what a caller waits for before hearing anything).
"""
import argparse
import base64
import io
import json
import os
import random
import re
import time
import wave

import httpx

TTS = "https://api.sarvam.ai/text-to-speech"
STT = "https://api.sarvam.ai/speech-to-text"
VOICES = {"f": ("ritu", "priya", "neha", "pooja", "simran", "kavya", "ishita"), "m": ("shubh", "aditya", "rahul", "rohan")}


def speakers():
    try:
        from livekit.plugins.sarvam.models import MODEL_SPEAKER_COMPATIBILITY
        allowed = set(MODEL_SPEAKER_COMPATIBILITY["bulbul:v3"]["all"])
    except Exception:
        allowed = set()
    pick = {}
    for kind, names in VOICES.items():
        pick[kind] = next((n for n in names if not allowed or n in allowed), sorted(allowed)[0] if allowed else names[0])
    return pick


def headers():
    return {"api-subscription-key": os.environ["SARVAM_API_KEY"]}


def synthesise(client, text, language, speaker):
    started = time.perf_counter()
    response = client.post(TTS, headers=headers() | {"Content-Type": "application/json"}, json={
        "text": text, "target_language_code": language, "speaker": speaker, "model": "bulbul:v3", "speech_sample_rate": 16000})
    response.raise_for_status()
    elapsed = (time.perf_counter() - started) * 1000
    raw = base64.b64decode(response.json()["audios"][0])
    with wave.open(io.BytesIO(raw)) as w:
        return (w.getframerate(), w.getsampwidth(), w.getnchannels(), w.readframes(w.getnframes())), elapsed


def utterance(client, text, language, speaker):
    frames, params = b"", None
    for index, piece in enumerate(p.strip() for p in text.split("|")):
        (rate, width, channels, data), _ = synthesise(client, piece, language, speaker)
        if index:
            frames += b"\0" * int(rate * 0.9) * width * channels
        frames += data
        params = (rate, width, channels)
    rate, width, channels = params
    lead = b"\0" * int(rate * 0.3) * width * channels
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels), w.setsampwidth(width), w.setframerate(rate)
        w.writeframes(lead + frames + lead)
    return out.getvalue(), len(frames) / (rate * width * channels)


def transcribe(client, audio, language):
    started = time.perf_counter()
    response = client.post(STT, headers=headers(), files={"file": ("audio.wav", audio, "audio/wav")},
                           data={"language_code": language, "model": "saaras:v3", "mode": "transcribe"})
    response.raise_for_status()
    return response.json().get("transcript", ""), (time.perf_counter() - started) * 1000


def lines(args):
    with open(args.plan, encoding="utf-8") as f:
        todo = json.load(f)["lines"]
    heard = {}
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as f:
            heard = json.load(f)
    voices = speakers()
    if args.audio:
        os.makedirs(args.audio, exist_ok=True)
    with httpx.Client(timeout=90) as client:
        for number, line in enumerate(todo, 1):
            if heard.get(line["key"], {}).get("said") == line["text"]:
                continue  # already heard; a line whose wording changed is synthesised again
            audio, seconds = utterance(client, line["text"], line["language"], voices[line["voice"]])
            if args.audio:
                with open(os.path.join(args.audio, line["key"] + ".wav"), "wb") as f:
                    f.write(audio)
            text, ms = transcribe(client, audio, line["language"])
            heard[line["key"]] = {"said": line["text"], "heard": text, "stt_ms": round(ms, 1), "seconds": round(seconds, 2),
                                  "language": line["language"]}
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(heard, f, ensure_ascii=False, indent=1)
            print(f"{number}/{len(todo)} {line['key']}: {line['text']!r} -> {text!r} ({ms:.0f} ms)", flush=True)


def tts(args):
    with open(args.results, encoding="utf-8") as f:
        results = json.load(f)["results"]
    replies = [(r["lang"], t["reply"]) for r in results for t in r["turns"] if t["reply"]]
    random.Random(7).shuffle(replies)
    voices, timings = speakers(), []
    with httpx.Client(timeout=90) as client:
        for lang, reply in replies[:args.sample]:
            first = re.split(r"(?<=[.!?।])\s+", reply.strip())[0]
            _, ms = synthesise(client, first, "hi-IN" if lang == "hi" else "en-IN", voices["f"])
            timings.append({"text": first, "ms": round(ms, 1)})
            print(f"{ms:.0f} ms  {first[:80]}", flush=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(timings, f, ensure_ascii=False, indent=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("lines")
    a.add_argument("plan")
    a.add_argument("out")
    a.add_argument("--audio")
    b = sub.add_parser("tts")
    b.add_argument("results")
    b.add_argument("out")
    b.add_argument("--sample", type=int, default=40)
    args = parser.parse_args()
    {"lines": lines, "tts": tts}[args.command](args)


if __name__ == "__main__":
    main()
