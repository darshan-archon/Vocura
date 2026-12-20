"""Offline receptionist detours using isolated LiveKit, synthetic voices and a recorded greeting."""
import asyncio
import os
import sys

import httpx

from direct_calls import Caller, audio, emit, load_voice, model_directory
from recorded_turns import greeting


async def run(hindi, continuity=False, *, short_payment=False):
    if (not __debug__ or os.getenv("LIVEKIT_API_KEY") != "recovery" or
            os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2", "SARVAM_API_KEY"))):
        raise SystemExit("Use only the isolated offline test stack")
    voice = load_voice(model_directory() / ("hi_IN-pratham-medium.onnx" if hindi else "en_US-lessac-medium.onnx"))
    turns = [
        (await greeting(), "कैसे मदद|क्या मदद"),
        ("मुझे अपॉइंटमेंट चाहिए।", "मोबाइल"),
        ("आपको मेरा नंबर क्यों चाहिए?", "रिकॉर्ड"),
        ("मैं अपना नंबर नहीं देना चाहता।", "दोबारा|निजी"),
        ("आप क्या कर सकते हो?", "जानकारी"),
    ] if hindi else [
        ("I want to book an appointment.", "mobile"),
        ("Why do you need my number?", "record"),
        ("I don't want to share my number.", "stop asking|personal details"),
        ("Can I just ask you a question?", "mind"),
        ("What departments do you have?", "Ophthalmology|General Medicine"),
        ("Let's go back to the booking.", "comfortable"),
    ]
    if continuity:
        turns = [
            ("I need an appointment.", "mobile"),
            ("I'm not sure where to start.", "help|part|identity|appointment|explain"),
            ("Can we do something else?", "instead|mind"),
            ("What should I bring?", "photo|confirmation"),
            # Keep the difficult minimal pair separately reproducible.
            # Never treat an ambiguous handoff as a successful billing answer.
            ("What about paying?" if short_payment else "What about my payment options?", "cash|UPI|cards"),
            ("Can we go back to the booking?", "mobile|number"),
        ]
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=10) as client:
        caller = Caller(client, "hi-IN" if hindi else "en-IN")
        try:
            await caller.connect()
            await caller.hear("कैसे मदद" if hindi else "help you today", timeout=85)
            for index, (text, expected) in enumerate(turns):
                await asyncio.sleep(1)
                print("Sending", index + 1, flush=True)
                sample = audio(voice, text) if isinstance(text, str) else text
                heard = await emit(caller, sample, expected, timeout=32)
                hold = "one moment" in heard.lower() or "एक पल" in heard
                print("matched", index + 1, "first audio", None if hold else round(
                    caller.reply_start - caller.input_end, 2), "hold", hold, flush=True)
                status = await client.post(f"/api/calls/{caller.call}/transfer", json={"secret": caller.close_secret})
                status.raise_for_status()
                state = status.json()
                assert not state.get("phase") and not (state.get("progress") or {}).get("booking")
        finally:
            await caller.close()
        print("PASS", len(turns))


if __name__ == "__main__":
    if sys.argv[1:] not in (["hi"], ["en"], ["continuity"], ["short-payment"]):
        raise SystemExit("Use hi, en, continuity or short-payment")
    asyncio.run(run(sys.argv[1] == "hi", sys.argv[1] in {"continuity", "short-payment"},
                    short_payment=sys.argv[1] == "short-payment"))
