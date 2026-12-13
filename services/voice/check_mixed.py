"""Synthetic Hinglish report-collection inquiry using real Sarvam and LiveKit."""
import asyncio
import httpx
from check_journey import Caller


async def main():
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=60) as client:
        caller = Caller(client, "hi-IN")
        try:
            await caller.connect()
            await caller.hear("बात कराएँ")
            await caller.say("Report लेने का तरीका क्या है?", "संग्रह काउंटर")
            print("PASS mixed-language report collection with Hindi reply audio")
        finally:
            await caller.close()


if __name__ == "__main__":
    asyncio.run(main())
