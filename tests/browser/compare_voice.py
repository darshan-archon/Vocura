"""Three independent, synthetic calls. Run on the isolated voice worker only."""
import asyncio
import json
import os
import time

import httpx

from direct_calls import Caller, audio, emit, load_voice, model_directory


async def main():
    if (not __debug__ or os.getenv("LIVEKIT_API_KEY") != "recovery"
            or os.getenv("TEST_STAFF_LOGIN") != "trial1" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or any(os.getenv(k) for k in ("SARVAM_API_KEY", "VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2"))):
        raise SystemExit("Isolated offline stack required")
    voice = load_voice(model_directory() / "en_US-lessac-medium.onnx")
    turns = [(audio(voice, "I need an appointment."), "mobile"),
             (audio(voice, "I'm not sure where to start."), "help|part|identity|appointment|explain")]
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=10) as client:
        for trial in range(3):
            caller = Caller(client, "en-IN")
            try:
                await caller.connect()
                await caller.hear("help you today", timeout=75)
                for index, (sample, expected) in enumerate(turns):
                    await asyncio.sleep(1)
                    words = await emit(caller, sample, expected, timeout=30)
                    end = time.time() - asyncio.get_running_loop().time() + caller.input_end
                    print(json.dumps(dict(trial=trial, turn=index, call=caller.call, end=end,
                                          first=round(1000*(caller.reply_start-caller.input_end)),
                                          hold="one moment" in words.lower())), flush=True)
            except (TimeoutError, AssertionError) as exc:
                print("miss", trial, type(exc).__name__, flush=True)
            finally:
                await caller.close()


if __name__ == "__main__":
    asyncio.run(main())
