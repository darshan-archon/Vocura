"""Quiet synthetic calls through the offline worker, real RTC and linked demo hospital."""
import asyncio
import os
import sys

import httpx
from livekit import rtc

from check_local_room import Caller, emit, model_directory
from local_speech import load_voice


def audio(voice, phrase):
    data = b"".join(chunk.audio_int16_bytes for chunk in voice.synthesize(phrase))
    rate = voice.config.sample_rate
    resampler = rtc.AudioResampler(rate, 16000, num_channels=1)
    frame = rtc.AudioFrame(data, rate, 1, len(data) // 2)
    return bytes(rtc.combine_audio_frames(resampler.push(frame) + resampler.flush()).data)


async def test(client, name):
    hi = name == "hindi"
    voice = load_voice(model_directory() / ("hi_IN-pratham-medium.onnx" if hi else "en_US-lessac-medium.onnx"))
    caller = Caller(client, "hi-IN" if hi else "en-IN")

    async def state():
        response = await client.post(f"/api/calls/{caller.call}/transfer", json={"secret":caller.close_secret})
        response.raise_for_status()
        return response.json()

    async def say(label, phrase, expected):
        await asyncio.sleep(.9)
        print("Testing", name, label, flush=True)
        heard = await emit(caller, audio(voice, phrase), expected, timeout=58)
        if label == "number":
            assert "9876543210" == "".join(ch for ch in heard if ch.isdigit()), "wrong number read back"
        if label == "name":
            assert "david martin" in heard.lower(), "wrong name read back"
        result = await state()
        print("PASS", label, "heard reply and received caption", flush=True)
        return result

    try:
        await caller.connect()
        await caller.hear("कैसे मदद" if hi else "help you today", timeout=80)
        if hi:
            await say("appointment", "मुझे कल डॉक्टर का अपॉइंटमेंट चाहिए।", "मोबाइल")
            await say("repeat", "फिर से बोलो।", "मोबाइल")
            result = await say("urgent", "मेरे सीने में दर्द है।", "112")
            assert result.get("urgentRecorded") and not (result.get("progress") or {}).get("booking")
        elif name == "staff":
            await say("contact", "Can you hear me?", "I am here")
            result = await say("staff", "I want to speak to a staff member.", "staff")
            assert result.get("phase") and not result.get("urgentRecorded")
        else:
            await say("appointment", "Please book a general medicine appointment.", "mobile number")
            await say("preference", "Tomorrow morning please.", "verification")
            await say("repeat", "Could you please repeat that?", "ten digit mobile")
            # Check the readback before agreeing to any private data or booking.
            await say("number", "Nine eight seven six five four three two one zero.", "Is that right")
            await say("number check", "Yes, that's correct.", "date of birth|full name")
            if name == "new":
                await say("name", "My name is David Martin.", "Is that right")
                await say("name check", "Yes, that's correct.", "date of birth")
            result = await say("verification", "April fourteen nineteen eighty five.", "confirm to book|which doctor|which department")
            progress = result.get("progress") or {}
            if progress.get("selection") and progress["selection"]["kind"] == "department":
                result = await say("department", "General Medicine.", "which doctor")
                progress = result["progress"]
            if progress.get("selection"):
                result = await say("doctor", "Doctor Anil Rao.", "confirm to book|first doctor")
                if (result.get("progress") or {}).get("selection"):
                    result = await say("doctor by position", "The first doctor please.", "confirm to book")
                progress = result.get("progress") or {}
            assert progress.get("offer") and not progress.get("booking"), "expected an uncommitted offer"
            assert "Dr Anil Rao" in progress["clinic"], "wrong doctor offered"
            result = await say("confirmation", "Yes, confirm.", "appointment is confirmed")
            booked = result["progress"]["booking"]
            assert booked["reference"] and not booked["cancelled"]
            assert booked["slot"] == progress["offer"] and "General Medicine" in booked["clinic"]
            assert "Dr Anil Rao" in booked["clinic"]
            result = await say("thanks", "Thank you.", "welcome")
            assert result["progress"]["booking"] == booked
        print("PASS", name, "server outcome", flush=True)
    finally:
        await caller.close()


async def main():
    if (os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Use only the offline disposable hospital stack")
    failed = []
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=10) as client:
        for name in sys.argv[1:] or ("new","staff","hindi"):
            if name not in ("new", "booking", "staff", "hindi"):
                raise SystemExit("Expected new, booking, staff or hindi")
            try:
                await test(client, name)
            except Exception as exc:
                print("FAIL", name, type(exc).__name__, exc if isinstance(exc, AssertionError) else "", flush=True)
                failed.append(name)
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    asyncio.run(main())
