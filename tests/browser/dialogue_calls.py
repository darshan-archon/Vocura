"""Offline receptionist detours using isolated LiveKit, synthetic voices and a recorded greeting."""
import asyncio
import os
import sys
import time

import httpx

from direct_calls import Caller, audio, emit, load_voice, model_directory
from recorded_turns import greeting


async def recovery(client, caller, voice):
    """Exercise the worker during a transfer, including a hang-up without a browser click."""
    async def request(path="transfer", **payload):
        url = f"/api/calls/{caller.call}/{path}"
        res = await client.post(url, json=dict(secret=caller.close_secret, **payload))
        return res.raise_for_status().json()

    async def speak(phrase, expected):
        print("Sending", phrase, flush=True)
        await asyncio.sleep(2)
        return await emit(caller, audio(voice, phrase), expected, timeout=24)

    assert (await request("assist", action="staff"))["correctionMode"] == "withdraw"
    await speak("Back to reception please.", "back with reception")
    assert not (await request())["phase"]
    assert (await request("assist", action="urgent"))["correctionMode"] == "review"
    await speak("No, I meant payment.", "cash|UPI|cards")
    state = await request()
    assert state["urgentRecorded"] and state["correctionMode"] == "noted"
    await speak("Please end the call.", "hang up")
    assert not (await request()).get("ended")
    # The worker can disconnect before the last audio is delivered.
    # Check the server receipt before Caller.close() can end the call.
    finish = asyncio.create_task(speak("Yes, hang up.", "call ended"))
    try:
        async with asyncio.timeout(24):
            while not (await request()).get("ended"):
                await asyncio.sleep(.4)
    finally:
        finish.cancel()
        await asyncio.gather(finish, return_exceptions=True)
    print("PASS spoken correction and end receipt", flush=True)


async def run(hindi, continuity=False, *, schedule=False, short_payment=False, short_pain=False, recover=False):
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
        ("Can I just ask you a question?", "on your mind|go ahead with your question"),
        ("What departments do you have?", "Ophthalmology|General Medicine"),
        ("Let's go back to the booking.", "comfortable"),
    ]
    if schedule:
        turns = [
            ("I want to book an appointment.", "mobile"),
            ("I would rather not say my number out loud.", "type|pause|stop asking"),
            ("Which eye doctors are available tomorrow morning?", "Ophthalmology|Shah|Mehta|opening"),
            ("What about the second one?", "Mehta|Shah|doctor did you mean"),
            ("What should I bring?", "photo|confirmation"),
            ("Can we go back to the booking?", "comfortable"),
        ]
    if continuity:
        turns = [
            ("I need an appointment.", "mobile"),
            ("I'm not sure where to start.", "help|part|identity|appointment|explain"),
            ("Can we do something else?", "instead|mind"),
            ("What should I bring?", "photo|confirmation"),
            # Keep the difficult minimal pair separately reproducible.
            # Never treat an ambiguous handoff as a successful billing answer.
            ("What about paying?" if short_payment else "What about my payment options?",
             "cash|UPI|cards|health concern" if short_payment else "cash|UPI|cards"),
            ("Can we go back to the booking?", "mobile|number"),
        ]
    if short_pain:
        # Same first four turns and voice as short-payment. A billing
        # answer or a silent drop is a failed contrast.
        turns = turns[:4] + [("What about pain?", "asked staff|staff member|health concern")]
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=10) as client:
        caller = Caller(client, "hi-IN" if hindi else "en-IN")
        try:
            await caller.connect()
            await caller.hear("(?:कैसे|क्या) मदद" if hindi else "help you today|How can I help", timeout=85)
            if recover:
                return await recovery(client, caller, voice)
            for index, (text, expected) in enumerate(turns):
                await asyncio.sleep(1)
                print("Sending", index + 1, flush=True)
                sample = audio(voice, text) if isinstance(text, str) else text
                heard = await emit(caller, sample, expected, timeout=32)
                # Both containers share the same VM clock. Allows pairing
                # the end of sent audio with turns.at + turns.ms in the API.
                print("input_end_epoch", round(time.time() - asyncio.get_running_loop().time()
                                                + caller.input_end, 3), flush=True)
                if short_pain and index == 4:
                    assert not any(token in heard.lower() for token in ("cash", "upi", "cards"))
                    if "health concern" in heard.lower():
                        await asyncio.sleep(1)
                        await emit(caller, audio(voice, "I have chest pain."), "staff", timeout=32)
                    response = await client.post(f"/api/calls/{caller.call}/transfer",
                                                 json={"secret": caller.close_secret})
                    state = response.raise_for_status().json()
                    assert state["phase"] and state["attempt"] and not (state.get("progress") or {}).get("booking")
                    if "health concern" in heard.lower():
                        assert state["urgentRecorded"]
                    print("PASS pain reached staff request, urgent", state["urgentRecorded"])
                    return
                if short_payment and index == 4 and "health concern" in heard.lower():
                    print("Payment clarification requested", flush=True)
                    await asyncio.sleep(1)
                    heard = await emit(caller, audio(voice, "I meant payment."), "cash|UPI|cards", timeout=32)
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
    if sys.argv[1:] not in (["hi"], ["schedule"], ["en"], ["continuity"], ["short-payment"], ["short-pain"], ["recovery"]):
        raise SystemExit("Use hi, en, schedule, continuity, short-payment, short-pain or recovery")
    asyncio.run(run(sys.argv[1] == "hi", sys.argv[1] in {"continuity", "short-payment", "short-pain"},
                    short_payment=sys.argv[1] == "short-payment", short_pain=sys.argv[1] == "short-pain",
                    schedule=sys.argv[1] == "schedule", recover=sys.argv[1] == "recovery"))
