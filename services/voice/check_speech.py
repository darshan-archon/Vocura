"""Send one synthetic booking phrase through Bulbul and Saaras streaming."""
import asyncio
import re
from time import perf_counter
import aiohttp
from livekit import rtc
from livekit.agents import stt
from livekit.plugins import sarvam


async def main():
    async with aiohttp.ClientSession() as http:
        voice = sarvam.TTS(model="bulbul:v3", target_language_code="en-IN", http_session=http)
        ears = sarvam.STT(model="saaras:v3", language="en-IN", http_session=http)
        try:
            frames = []
            start = perf_counter()
            async with voice.stream() as stream:
                stream.push_text("Please book the next available appointment.")
                stream.end_input()
                async for event in stream:
                    if not frames:
                        first = perf_counter()
                    frames.append(event.frame)
            if not frames:
                raise RuntimeError("Bulbul returned no audio.")
            total = perf_counter() - start
            print(f"PASS Bulbul first frame {(first-start)*1000:.0f} ms, complete {total*1000:.0f} ms", flush=True)
            start = perf_counter()
            async with ears.stream() as stream:
                converter = rtc.AudioResampler(frames[0].sample_rate, 16000)
                for frame in frames:
                    for chunk in converter.push(frame):
                        stream.push_frame(chunk)
                for chunk in converter.flush():
                    stream.push_frame(chunk)
                stream.push_frame(rtc.AudioFrame(b'\x00' * 32000, 16000, 1, 16000))
                stream.end_input()
                transcripts = []
                async for event in stream:
                    if event.type == stt.SpeechEventType.FINAL_TRANSCRIPT:
                        transcripts.append(event.alternatives[0].text.lower())
            if not re.search("book|appointment", " ".join(transcripts)):
                raise RuntimeError("No matching final transcript from Saaras.")
            print(f"PASS Saaras buffered transcription {(perf_counter()-start)*1000:.0f} ms")
        finally:
            await ears.aclose()
            await voice.aclose()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=60))
