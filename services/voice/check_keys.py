"""Before a demo: does every Sarvam key speak and listen, the way a call uses it? Prints JSON, never a key.

Each key says one short sentence with the call's voice, and the call's recogniser listens to that recording."""
import asyncio
import json
import logging
import time

from livekit.agents import APIConnectOptions, APIStatusError, stt, utils

import cloud_speech
import sarvam_keys

SENTENCE = "I would like to see the eye doctor on Monday."
ONCE = APIConnectOptions(max_retry=0, timeout=8.0)


def reason(exc):
    code = getattr(exc, "status_code", None)
    if isinstance(exc, APIStatusError) and code in (402, 429):
        return "out of credit" if code == 402 else "too many requests"
    return f"refused ({code})" if isinstance(exc, APIStatusError) and code and code > 0 else type(exc).__name__


async def speak(voice):
    began, first, frames = time.monotonic(), None, []
    async for piece in voice.synthesize(SENTENCE, conn_options=ONCE):
        first = first or time.monotonic() - began
        frames.append(piece.frame)
    if not frames:
        raise ValueError("No sound")
    return round(first, 1), frames


async def listen(listener, frames):
    heard = []
    async with listener.stream(conn_options=ONCE) as stream:
        async def send():
            for frame in [*frames, *[silence(frame) for frame in frames[:12]]]:
                stream.push_frame(frame)
                await asyncio.sleep(frame.duration / 4)
            stream.end_input()
        task = asyncio.create_task(send())
        async for event in stream:
            if event.type == stt.SpeechEventType.FINAL_TRANSCRIPT and event.alternatives:
                heard.append(event.alternatives[0].text)
        await task
    return " ".join(heard)


def silence(frame):
    from livekit import rtc
    return rtc.AudioFrame.create(frame.sample_rate, frame.num_channels, frame.samples_per_channel)


async def says(key):
    result, frames = {}, None
    _, _, voices, _ = cloud_speech.speech("en-IN", keys=[key])
    for voice in (*voices.newer, *voices.earlier):
        try:
            seconds, frames = await asyncio.wait_for(speak(voice), 15)
            result["speaks"] = f"ok, first sound after {seconds} s" + ("" if voice in voices.newer else ", with the earlier voice")
            break
        except Exception as exc:
            result["speaks"] = reason(exc)
    return result, frames


async def hears(key, frames):
    try:
        text = await asyncio.wait_for(listen(cloud_speech.speech("en-IN", keys=[key])[0], frames), 25)
        return "ok" if "doctor" in text.lower() or "डॉक्टर" in text else "heard something else" if text else "heard nothing"
    except Exception as exc:
        return reason(exc)


async def main():
    logging.disable(logging.CRITICAL)
    async with utils.http_context.open():
        keys = sarvam_keys.configured()
        spoken = await asyncio.gather(*(says(key) for key in keys))
        sound = next((frames for _, frames in spoken if frames), None)      # one good recording is enough to test every key's hearing
        heard = await asyncio.gather(*(hears(key, sound) for key in keys)) if sound else [None] * len(keys)
        print(json.dumps([{**result, "listens": text} for (result, _), text in zip(spoken, heard)]))


if __name__ == "__main__":
    asyncio.run(main())
