"""Quiet synthetic calls through the offline worker, real RTC and linked demo hospital."""
import asyncio
import os
import re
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
    hi = name in ("hindi", "register-hi", "return-mixed", "check-mixed", "repair-mixed")
    mobile = "9988776655" if name in ("register-hi", "check-mixed", "repair-mixed") else "9876543211" if name in ("split", "check", "switch") else "9876543210"
    holds = 0
    last_reply = ""
    voice = load_voice(model_directory() / ("hi_IN-pratham-medium.onnx" if hi else "en_US-lessac-medium.onnx"))
    hindi_voice = load_voice(model_directory() / "hi_IN-pratham-medium.onnx") if name == "switch" else None
    caller = Caller(client, "hi-IN" if hi else "en-IN")

    async def state():
        response = await client.post(f"/api/calls/{caller.call}/transfer", json={"secret":caller.close_secret})
        response.raise_for_status()
        return response.json()

    async def say(label, phrase, expected, *, use_hindi=False, language=None):
        nonlocal holds, last_reply
        await asyncio.sleep(.9)
        print("Testing", name, label, flush=True)
        heard = await emit(caller, audio(hindi_voice if use_hindi else voice, phrase), expected, timeout=58)
        last_reply = heard
        holds += len(re.findall(r"One moment\.|Just a second, please\.|Bear with me\.|एक पल।|बस एक सेकंड।|ज़रा रुकिए।", heard))
        assert holds <= 1, "repeated waiting message"
        assert "हिंदी भाषा में पुष्टि नहीं" not in heard, "untranslated reply"
        if label == "number":
            assert mobile == "".join(ch for ch in heard if ch.isdigit()), "wrong number read back"
        if label == "name":
            assert ("प्रिया गुप्ता" if hi else "david martin") in heard.lower(), "wrong name read back"
        result = await state()
        if language:
            assert result.get("language") == language and not result.get("phase")
        print("PASS", label, "first audio", round(caller.reply_start - caller.input_end, 2),
              "seconds (including any wait prompt), holds so far", holds, flush=True)
        return result

    try:
        await caller.connect()
        await caller.hear("(?:कैसे|क्या) मदद" if hi else "help you today|How can I help", timeout=80)
        if name in ("check-mixed", "repair-mixed"):
            # Run after register-hi on the same disposable hospital. No new
            # offer or commitment should be made while looking up that visit.
            if name == "repair-mixed":
                # The same audio can lose the vowel in "re". In that case
                # disambiguate. Both paths must reach the change-code gate.
                await say("move", "प्लीज़ मेरा अपॉइंटमेंट रीशेड्यूल कर दीजिए।", "जानना चाहते हैं या बदलना|पुराने का समय बदलना|मोबाइल")
                if "मोबाइल" not in last_reply:
                    await say("clarify", "मेरा अपॉइंटमेंट बदलना है।", "मोबाइल")
            else:
                await say("check", "हेलो, मेरी अपॉइंटमेंट कब है?", "मोबाइल")
            await say("number", "नौ नौ आठ आठ सात सात छह छह पांच पांच।", "क्या यह सही")
            await say("number check", "जी हाँ सही है।", "जन्म")
            expected = "छह अंकों का कोड" if name == "repair-mixed" else "आपका अगला अपॉइंटमेंट"
            result = await say("verified visit", "चौदह अप्रैल उन्नीस सौ पचासी।", expected)
            assert not result.get("phase") and not (result.get("progress") or {}).get("offer")
            assert not holds, "unexpected hold during lookup"
        elif name in ("check", "check-new"):
            # "check" follows "split" or "switch". "check-new" follows
            # "new", which uses a different mobile number on this fixture.
            await say("check", "Hello, I would like to check my appointment.", "mobile number")
            await say("first group", "My number is nine eight seven six five.", "last 5 digits")
            tail = "Four three two one zero." if name == "check-new" else "Four three two one one."
            await say("number", tail, "Is that right")
            # Both valid replies acknowledge the earlier number and still
            # require explicit confirmation. Do not accept a generic re-ask.
            await say("frustration", "I already told you that.",
                      "need your confirmation|number waiting for confirmation")
            await say("number check", "Yes, that's correct.", "date of birth")
            await say("verification", "April fourteenth nineteen eighty five.", "next appointment is with Dr Anil Rao")
            await say("destination", "Where do I go?", "Ground floor, Block A")
            result = await say("thanks", "Thank you.", "welcome")
            assert not result.get("phase") and not (result.get("progress") or {}).get("offer")
        elif name in ("register-hi", "return-mixed"):
            new = name == "register-hi"
            await say("appointment", "मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए।" if new else
                      "हेलो मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए।", "मोबाइल")
            await say("number", "नौ नौ आठ आठ सात सात छह छह पांच पांच।" if new else
                      "नाइन एट सेवन सिक्स फाइव फोर थ्री टू वन जीरो।", "क्या यह सही")
            await say("number check", "जी हाँ सही है।", "जन्म")
            if new:
                await say("new patient", "मैं नया मरीज हूँ।", "पूरा नाम")
            if new:
                await say("name", "मेरा नाम प्रिया गुप्ता है।", "क्या यह सही")
                await say("name check", "जी हाँ सही है।", "जन्म")
            result = await say("birth date", "चौदह अप्रैल उन्नीस सौ पचासी।", "पहला डॉक्टर")
            assert not (result.get("progress") or {}).get("booking")
            result = await say("doctor", "पहला डॉक्टर।", "पुष्टि करें")
            offer = result["progress"]
            assert offer.get("offer") and not offer.get("booking") and "Dr Anil Rao" in offer["clinic"]
            result = await say("confirmation", "हाँ पुष्टि करें।", "पुष्टि हो गई")
            booked = result["progress"]["booking"]
            assert booked["slot"] == offer["offer"] and "Dr Anil Rao" in booked["clinic"]
            assert booked["reference"] and not booked["cancelled"]
            result = await say("thanks", "धन्यवाद।", "स्वागत")
            assert result["progress"]["booking"] == booked
        elif hi:
            await say("appointment", "मुझे कल डॉक्टर का अपॉइंटमेंट चाहिए।", "मोबाइल")
            await say("repeat", "फिर से बोलो।", "मोबाइल")
            result = await say("urgent", "मेरे सीने में दर्द है।", "112")
            assert result.get("urgentRecorded") and not (result.get("progress") or {}).get("booking")
        elif name == "staff":
            await say("contact", "Can you hear me?", "I am here")
            result = await say("staff", "I want to speak to a staff member.", "staff")
            assert result.get("phase") and not result.get("urgentRecorded")
        else:
            if name == "switch":
                await say("Hindi", "Can we speak in Hindi please?", "मदद", language="hi-IN")
                await say("appointment", "मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए।", "मोबाइल",
                          use_hindi=True, language="hi-IN")
                await say("English", "इंग्लिश में बात करो।", "ten digit mobile", use_hindi=True, language="en-IN")
            else:
                await say("appointment", "Please book a general medicine appointment.", "mobile number")
            await say("preference", "Tomorrow morning please.", "verification")
            await say("repeat", "Could you please repeat that?", "ten digit mobile")
            # Check the readback before agreeing to any private data or booking.
            if name in ("split", "switch"):
                await say("first group", "My phone number is nine eight seven six five.", "last 5 digits")
                if name == "switch":
                    await say("pause", "Give me a second please.", "Take your time")
                    await say("Hindi again", "Could you say that in Hindi?", "आखिरी 5 अंक", language="hi-IN")
                    await say("English again", "अंग्रेजी में बोलिए।", "last 5 digits", use_hindi=True, language="en-IN")
                await say("number", "Four three two one one.", "Is that right")
            else:
                await say("number", "Nine eight seven six five four three two one zero.", "Is that right")
            await say("number check", "Yes, that's correct.", "date of birth|full name")
            if name in ("new", "split", "switch"):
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
            if name not in ("new", "booking", "staff", "hindi", "split", "switch", "check", "check-new", "register-hi", "return-mixed", "check-mixed", "repair-mixed"):
                raise SystemExit("Unknown synthetic scenario")
            try:
                await test(client, name)
            except Exception as exc:
                print("FAIL", name, type(exc).__name__, exc if isinstance(exc, AssertionError) else "", flush=True)
                failed.append(name)
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    asyncio.run(main())
