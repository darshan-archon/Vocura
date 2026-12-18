"""Synthetic code-switch probes. Use the Python voice environment, never patient audio."""
import asyncio
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/voice"))
from livekit import rtc
from stress_local_speech import ENGLISH, degraded, synthesize
from local_speech import load_models
from worker import speech_providers

# Piper uses Hindi spellings for the loanwords. These prompts are synthetic and public.
CASES = [
    ("urgent", "मेरे चेस्ट में पेन है।"),
    ("urgent", "मुझे ब्रीदिंग में प्रॉब्लम है।"),
    ("urgent", "अपॉइंटमेंट बुक कर दो लेकिन मुझे सांस नहीं आ रही है।"),
    ("urgent", "पापा बेहोश हो गए हैं।"),
    ("review", "मेरे चेस्ट में पेन नहीं है।"),
    ("review", "मुझे ब्रीदिंग प्रॉब्लम नहीं है।"),
    ("contact", "मेरा इमरजेंसी कॉन्टैक्ट बदलना है।"),
    ("staff", "मुझे नर्स से बात करनी है।"),
    ("offer", "मुझे एक अपॉइंटमेंट बुक करनी है।"),
    ("verify", "मेरी अपॉइंटमेंट रीशेड्यूल कर दो।"),
    ("verify", "मेरी बुकिंग कैंसल करनी है।"),
    ("negative", "मेरी बुकिंग कैंसल मत करना।"),
]


async def run():
    # Default to local. Never use general streaming keys. Require a dedicated
    # persistent counter so rerunning this script cannot reset the allowance.
    live = sys.argv[1:] == ["--confirmed-free-only"]
    fallback = sys.argv[1:] == ["--fallback"]
    if sys.argv[1:] and not (live or fallback):
        raise SystemExit("Expected --confirmed-free-only, --fallback or no arguments")
    if fallback:
        os.environ["VOCURA_FREE_STT_SECONDS"] = "0"
    if live and (not os.getenv("VOCURA_FREE_STT_KEY") or
                 not 0 < int(os.getenv("VOCURA_FREE_STT_SECONDS", "0")) <= 240):
        raise SystemExit("Use a dedicated test key, DB and at most 240 cumulative seconds")
    os.environ["VOCURA_HYBRID_AUTO_EN"] = "1"
    models = load_models()
    for group, cases in [("hi", CASES), ("en", [("english", s) for s in ENGLISH])]:
        for i, (expected, phrase) in enumerate(cases):
            pcm = synthesize(models[1][group], phrase)
            for noisy in (False, True):
                data = degraded(pcm, i) if noisy else pcm
                frame = rtc.AudioFrame(data, 16000, 1, len(data)//2)
                for language in (["en-IN", "hi-IN"] if group == "hi" else ["en-IN"]):
                    rec, voice = await speech_providers("hybrid" if live or fallback else "local", language, models)
                    try:
                        # An offline decode must never be scored as cloud output.
                        if live:
                            def unexpected_fallback(frame, **kwargs):
                                raise RuntimeError("Cloud result unavailable, stop the benchmark")
                            rec.decode = unexpected_fallback
                        event = await rec.recognize(buffer=frame)
                        assert len(event.alternatives) == 1
                        print(json.dumps([group,i,expected,noisy,language,event.alternatives[0].text],
                                         ensure_ascii=False), flush=True)
                    finally:
                        await rec.aclose()
                        await voice.aclose()
                    if live:
                        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(run())
