"""Paired synthetic PCM via LiveKit. Not a microphone or human listening test."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import httpx
from direct_calls import Caller, audio, emit, model_directory, load_voice

DIALOGUES = {
    "en": ["I need an appointment.", "I'm not sure where to start.", "What should I bring?", "Where can I park?"],
    "hi": ["मुझे डॉक्टर से मिलना है।", "आपको मेरा नंबर क्यों चाहिए?", "क्या लाना है?", "धन्यवाद।"],
    "mix": ["मुझे डॉक्टर से मिलना है।", "फीस और पार्किंग बताओ।", "English please.", "Where is the pharmacy?"]
}
assert __debug__ and os.getenv("LIVEKIT_API_KEY")=="recovery" and os.getenv("TEST_STAFF_LOGIN")=="trial1"
assert os.getenv("VOCURA_FREE_STT_SECONDS")=="0" and not any(os.getenv(k) for k in
    ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))


def synth():
    en = load_voice(model_directory()/"en_US-lessac-medium.onnx")
    hi = load_voice(model_directory()/"hi_IN-pratham-medium.onnx")
    print(json.dumps({phrase: base64.b64encode(audio(en if phrase.isascii() else hi,phrase)).decode()
                      for group in DIALOGUES.values() for phrase in group}))


async def main():
    samples = json.loads(Path("/bench/quiet.pcm.json").read_text(encoding="utf-8-sig"))
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=15) as client:
        for mode, phrases in DIALOGUES.items():
            if sys.argv[1] == "switch" and mode != "mix":
                continue
            caller = Caller(client, "hi-IN" if mode != "en" else "en-IN")
            try:
                await caller.connect()
                await caller.hear("कैसे मदद|help you today",timeout=80)
                for index, phrase in enumerate(phrases):
                    await asyncio.sleep(1.3)
                    pcm = base64.b64decode(samples[phrase])
                    data = dict(mode=mode,i=index,phrase=phrase,pcm=hashlib.sha256(pcm).hexdigest(),start=time.time())
                    try:
                        # Captions for a holding phrase must not advance the caller.
                        # An unexpected answer is evidence too. Never send the next
                        # question while the actual response is still outstanding.
                        meaningful = r"^\s*(?:(?:One moment\.|Just a second, please\.|Bear with me\.|एक पल।|बस एक सेकंड।|ज़रा रुकिए।)\s+)?(?!One moment|Just a sec|Bear with|एक पल|बस एक|ज़रा)\S"
                        data["heard"] = await emit(caller,pcm,meaningful,timeout=28)
                        data["hold"] = data["heard"].strip().startswith(("One moment", "एक पल"))
                        if caller.reply_start and caller.input_end and not data["hold"]:
                            data["first_ms"] = round((caller.reply_start-caller.input_end)*1000)
                    except (TimeoutError,AssertionError) as exc:
                        data["error"] = type(exc).__name__
                    print(json.dumps(data),flush=True)
                    if "error" in data:
                        break
                await asyncio.sleep(2)
            finally:
                await caller.close()


if sys.argv[1]=="synth":
    synth()
else:
    asyncio.run(main())
