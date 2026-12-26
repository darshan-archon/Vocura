"""Quiet, assembled calls in a disposable hospital. Audio is never exported.
See docs/QUIET_MIXED_CALLS.md for sources, setup, and evidence limits.
"""
import asyncio
from datetime import datetime
from uuid import uuid4
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import httpx

from check_quiet_dialogue import segments, stereo
from direct_calls import Caller, audio, emit, load_voice, model_directory
import prepare_indian_english as bank
from score_speech import read_pcm


bank.CACHE = Path("/fixtures")


def human(speaker, clip):
    with ZipFile(bank.verified(speaker)) as archive:
        return read_pcm(BytesIO(archive.read(f"{speaker}/wav/arctic_{clip}.wav")))


async def greeting():
    # Pin extraction independent of future production VAD tuning.
    side = stereo(Path("/fixtures/datahive/hi_000004.mp3"))[0]
    return bytes((await segments(side, pause=.43))[1].data)


async def run(which, reader):
    if (not __debug__ or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2", "SARVAM_API_KEY"))):
        raise SystemExit("Only the offline, isolated demo stack is supported")
    hello = await greeting()
    voice = load_voice(model_directory() / "hi_IN-pratham-medium.onnx") if which != "review" else None
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=10) as client:
        c = Caller(client, "hi-IN")

        async def say(label, sample, expected):
            await asyncio.sleep(1)
            print("Testing", label, flush=True)
            pcm = audio(voice, sample) if isinstance(sample, str) else sample
            heard = await emit(c, pcm, expected, timeout=28)
            resp = await client.post(f"/api/calls/{c.call}/transfer", json={"secret": c.close_secret})
            resp.raise_for_status()
            state = resp.json()
            print("first audio", label, round(c.reply_start - c.input_end, 2), "hold", "एक पल" in heard, flush=True)
            assert "हिंदी भाषा में पुष्टि नहीं" not in heard
            if label != "concern":
                assert not state["phase"]
            progress = state.get("progress") or {}
            if label not in ("confirm", "thanks"):
                assert not progress.get("booking")
            return heard, progress, state

        try:
            await c.connect()
            await c.hear("(?:कैसे|क्या) मदद", timeout=70)
            await say("greeting", hello, "क्या मदद|कैसे मदद")
            if which == "review":
                _, _, state = await say("concern", human(reader, "b0396"), "स्टाफ|कर्मचारी|staff")
                assert state["phase"] and state["attempt"]
                print("PASS staff review requested", flush=True)
                return
            if which in ("skin", "followup"):
                await say("skin", "मुझे स्किन एलर्जी है।", "त्वचा रोग विभाग")
                if which == "followup":
                    heard, _, _ = await say("time with yes", "हाँ कल सुबह।", "मोबाइल")
                    assert "सुबह" in heard and "त्वचा रोग विभाग" in heard
                else:
                    await say("book", "जी हाँ।", "मोबाइल")
                _, _, state = await say("concern", "मुझे सांस नहीं आ रही है।", "112")
                assert state.get("urgentRecorded") and state["phase"]
                print("PASS urgent interruption before verification", flush=True)
                return
            opening = ("मुझे सिर में दर्द है कल अपॉइंटमेंट बुक करनी है।" if which == "headache" else
                       "नमस्ते मुझे कल जनरल मेडिसिन में अपॉइंटमेंट बुक करनी है।")
            await say("booking", opening, "मोबाइल")
            answer, _, _ = await say("preference", human(reader, "a0390"), "उपलब्धता|मोबाइल")
            missed = "उपलब्धता" not in answer or "दोपहर" not in answer
            print("preference acknowledged", not missed, flush=True)
            await say("pause", "एक सेकंड प्लीज़।", "आराम से")
            changed, _, _ = await say("correction", "एक्चुअली मुझे फ्राइडे मॉर्निंग में चाहिए।", "उपलब्धता")
            assert "शुक्रवार" in changed and "सुबह" in changed
            await say("repeat", "प्लीज़ एक बार रिपीट कर दीजिए।", "मोबाइल")
            if which == "readback":
                assert not missed, "time preference was not acknowledged"
                print("PASS preferences without identity submission", flush=True)
                return
            heard, _, _ = await say("phone", "नौ नौ आठ आठ सात सात छह छह पांच पांच।",
                                    "क्या यह सही|पहले पाँच अंक")
            if "पहले पाँच अंक" in heard:
                await say("first group", "नौ नौ आठ आठ सात।", "आखिरी 5 अंक")
                heard, _, _ = await say("second group", "सात छह छह पांच पांच।", "क्या यह सही")
            assert "".join(w for w in heard if w.isdigit())=="9988776655"
            # Phone confirmation asks everyone for DOB to protect account existence.
            await say("readback", "जी हाँ सही है।", "जन्म")
            await say("new patient", "मैं नया मरीज हूँ।", "पूरा नाम")
            name, _, _ = await say("name", "मेरा नाम प्रिया गुप्ता है।", "क्या यह सही")
            if "प्रिया गुप्ता" not in name:
                # Never confirm a near match. A real caller can supply the
                # corrected name and must hear another complete readback.
                name, _, _ = await say("name correction", "प्रिया गुप्ता।", "क्या यह सही")
            if "प्रिया गुप्ता" not in name:
                print("Testing typed spelling recovery",flush=True)
                key=str(uuid4())
                response=await client.post(f"/api/calls/{c.call}/text",json={
                    "secret":c.close_secret,"turn_id":key,"text":"प्रिया गुप्ता"})
                response.raise_for_status()
                assert "प्रिया गुप्ता" in response.json()["reply"] and "सही" in response.json()["reply"]
                confirm=await client.post(f"/api/calls/{c.call}/text",json={
                    "secret":c.close_secret,"turn_id":str(uuid4()),"text":"जी हाँ सही है।","displayed_turn":key})
                confirm.raise_for_status()
                assert "जन्म" in confirm.json()["reply"]
            else:
                await say("name check", "जी हाँ सही है।", "जन्म")
            _, menu, _ = await say("verification", "चौदह अप्रैल उन्नीस सौ पचासी।", "पहला डॉक्टर|अनिल राव|Anil Rao|डॉक्टर चुन|किस डॉक्टर|किसी खास डॉक्टर")
            selection = menu.get("selection") or {}
            assert selection.get("kind") == "doctor" and "Anil Rao" in selection["names"][0], "missing doctor selection"
            _, offer, _ = await say("doctor", "फर्स्ट वाले डॉक्टर प्लीज़।", "पुष्टि करें|बुक कर दूँ|बुक कर दूं|अनिल राव|किसी खास डॉक्टर")
            if not offer.get("offer"):
                assert (offer.get("selection") or {}).get("kind")=="doctor"
                _, offer, _ = await say("doctor clarification", "पहला डॉक्टर।", "पुष्टि करें|बुक कर दूँ|बुक कर दूं")
            assert offer["offer"] in offer["times"]["slots"]
            slot = datetime.fromisoformat(offer["offer"])
            assert slot.weekday() == 4 and slot.hour < 13 and any(n in offer["clinic"] for n in ("Dr Anil Rao","अनिल राव"))
            _, receipt, _ = await say("confirm", "हाँ पुष्टि करें।", "पुष्टि हो गई|अपॉइंटमेंट पक्का हो गया")
            booked = receipt["booking"]
            assert booked["slot"] == offer["offer"] and booked["reference"] and not booked["cancelled"]
            await asyncio.sleep(1)
            await emit(c,audio(voice,"थैंक यू सो मच।"),"स्वागत",timeout=28)
            async with asyncio.timeout(18):
                while c.room.isconnected():
                    await asyncio.sleep(.2)
            slip=await client.post(f"/api/calls/{c.call}/end",json={"secret":c.close_secret})
            slip.raise_for_status()
            assert slip.json()["progress"]["booking"] == booked
            assert not missed, "time preference was not acknowledged"
            print("PASS appointment", flush=True)
        finally:
            await c.close()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("review", "booking", "readback", "headache", "skin", "followup") or sys.argv[2] not in bank.SPEAKERS:
        raise SystemExit("Usage: recorded_turns.py review|booking|readback|headache|skin|followup ASI|TNI|SVBI|RRBI")
    asyncio.run(run(*sys.argv[1:]))
