"""Synthetic redial exercise against the isolated linked hospital. Never use a live hospital."""
import argparse
import asyncio
import os
from uuid import UUID

import httpx

from direct_calls import Caller, audio, emit, load_voice, model_directory


async def run(mode, device):
    if (os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Use a disposable offline recovery stack")
    voice = load_voice(model_directory() / "en_US-lessac-medium.onnx")
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=12) as client:
        caller = Caller(client, "en-IN")
        async def state():
            res = await client.post(f"/api/calls/{caller.call}/transfer", json={"secret":caller.close_secret})
            res.raise_for_status()
            return res.json().get("progress") or {}

        async def say(label, phrase, expected):
            await asyncio.sleep(1)
            print("Testing",label,flush=True)
            heard = await emit(caller,audio(voice,phrase),expected,timeout=42)
            print("PASS",label,round(caller.reply_start-caller.input_end,2),flush=True)
            return heard

        try:
            await caller.connect(device=str(device))
            if mode == "return":
                greeting = await caller.hear("start fresh",timeout=80)
                assert all(x not in greeting for x in ("David","Rao","Martin","Medicine"))
                await say("continue","Continue please.","mobile number")
                progress = await state()
                assert not any(progress.get(k) for k in ("booking","offer","selection"))
            else:
                await caller.hear("help you today",timeout=80)
                await say("book","Please book a general medicine appointment.","mobile number")
            answer = await say("mobile","Nine eight seven six five four three two one zero.","Is that right")
            assert "".join(x for x in answer if x.isdigit()) == "9876543210"
            await say("verify","Yes, that's correct.","full name" if mode == "start" else "date of birth")
            if mode == "start":
                await say("name","My name is David Martin.","David Martin")
                await say("name check","Yes, that's correct.","date of birth")
            await say("birthday","April fourteen nineteen eighty five.",
                      "which doctor|first doctor" if mode == "start" else "confirm to book")
            if mode == "start":
                await say("doctor","Doctor Anil Rao.","confirm to book")
            offer = await state()
            assert offer.get("offer") and not offer.get("booking") and "Dr Anil Rao" in offer["clinic"]
            if mode == "return":
                await say("confirmation","Yes, confirm.","appointment is confirmed")
                visit = (await state())["booking"]
                assert visit["slot"] == offer["offer"] and "Dr Anil Rao" in visit["clinic"]
            print("PASS",mode,"outcome")
        finally:
            await caller.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("start","return"))
    parser.add_argument("device", type=UUID)
    args = parser.parse_args()
    asyncio.run(run(args.mode,args.device))
