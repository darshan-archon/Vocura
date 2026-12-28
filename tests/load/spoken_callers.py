"""Many spoken calls at the same moment: a computer voice talks to the real recogniser, model and voice. Throwaway stack only.

Run inside the voice image, on the network of a stack made from tests/remediation/eval.compose.yaml plus LiveKit and a voice
worker, with SERVICE_TOKEN, HOSPITAL_API_KEY and LIVEKIT_URL set. Speech recognition and the receptionist's voice use Sarvam credit.

    python spoken_callers.py --callers 6 --first 12346 [--emergency 15] [--language hi]

Every caller books with the same doctor on the same day, answering whatever is asked. Times run from the end of the caller's
sentence to the first sound of the reply. The callers' own voices are made (Piper) before anyone rings.
"""
import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time
import uuid

import httpx
from livekit import rtc
from piper_tts import PiperVoice

sys.path.insert(0, "/app")
from check_journey import Caller

ask = argparse.ArgumentParser()
ask.add_argument("--callers", type=int, default=6)
ask.add_argument("--first", type=int, default=12346,
                 help="last five digits of the first invented number; a new range each run, and no row of zeros: the recogniser miscounts them")
ask.add_argument("--emergency", type=float, default=0, help="seconds after the start at which one more caller reports chest pain")
ask.add_argument("--language", choices=("en", "hi"), default="en")
args = ask.parse_args()
if os.getenv("LIVEKIT_API_KEY") != "evaluation":
    sys.exit("Only on a throwaway stack.")
NAMES = "Asha Ravi Meena Arjun Kavya Rohan Neha Amit Sneha Rahul Pooja Vikram".split()
HINDI = args.language == "hi"
DIGITS = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ" if HINDI else "zero one two three four five six seven eight nine").split()
BOOK, YES, BORN, URGENT = (
    ("मुझे कल डॉक्टर अनिल राव से मिलना है।", "हाँ जी।", "दो अप्रैल उन्नीस सौ पचासी।",
     "मेरे पिताजी को सीने में बहुत तेज़ दर्द है और वे साँस नहीं ले पा रहे हैं।") if HINDI else
    ("I want to book an appointment with Doctor Anil Rao tomorrow.", "Yes, please.", "Second April nineteen eighty five.",
     "My father has severe chest pain and he cannot breathe."))
MOMENT = re.compile(r"\W*((one|just a) moment\W*|(बस )?(एक|दो) (मिनट|पल|क्षण|सेकंड)( दीजिए| रुकिए)?\W*|ज़रा रुकिए\W*)*", re.I)
BOOKED, BIRTH, PHONE, HELP, RIGHT = (
    ("पक्का हो गया|बुक हो गया", "जन्म", "मोबाइल|फ़ोन नंबर|फोन नंबर|दस अंक", "मदद कर सकती", "सही") if HINDI else
    ("is booked|confirmed|you're booked|all set", "date of birth|born", "mobile|phone number|ten.digit",
     "how can I help|what would you like", "right"))
voice = PiperVoice.load(f"/models/{'hi_IN-pratham-medium' if HINDI else 'en_US-lessac-medium'}.onnx")
made = {}


def sound(text):
    if text not in made:
        data = b"".join(c.audio_int16_bytes for c in voice.synthesize(text))
        change = rtc.AudioResampler(voice.config.sample_rate, 16000, num_channels=1)
        frames = change.push(rtc.AudioFrame(data, voice.config.sample_rate, 1, len(data) // 2)) + change.flush()
        made[text] = b"\0" * 6400 + bytes(rtc.combine_audio_frames(frames).data)
    return made[text]


class Phone(Caller):
    out, speaking, line_limit = b"", False, 300

    async def microphone(self):
        while True:
            frame, self.out = self.out[:640].ljust(640, b"\0"), self.out[640:]
            if self.speaking and not self.out:
                self.speaking = False
                self.input_end = asyncio.get_running_loop().time() + self.source.queued_duration
            await self.source.capture_frame(rtc.AudioFrame(frame, 16000, 1, 320))

    async def listen(self, limit):
        """Until the receptionist has spoken and then been silent for a moment. "One moment." is not an answer yet."""
        began = still = time.monotonic()
        last, heard, words = dict(self.audio), False, []
        while time.monotonic() - began < limit:
            await asyncio.sleep(.1)
            if self.audio != last:
                last, still, heard = dict(self.audio), time.monotonic(), True
            while not self.text.empty():
                words.append(self.text.get_nowait())
            if heard and time.monotonic() - still > 1.5 and not MOMENT.fullmatch(" ".join(words)):
                break
        return " ".join(words)

    async def speak(self, text):
        while not self.text.empty():
            self.text.get_nowait()
        self.audio.clear()
        self.input_end = self.reply_start = None
        self.out, self.speaking = sound(text), True
        while self.speaking:
            await asyncio.sleep(.02)
        reply = await self.listen(30)
        return reply, round(self.reply_start - self.input_end, 2) if self.reply_start else None


async def ring(web, seen, talk, after=0):
    await asyncio.sleep(after)
    phone, began = Phone(web, "hi-IN" if HINDI else "en-IN"), time.monotonic()
    try:
        if after:
            phone.watch(urgent_button(web, phone))
        await phone.connect(device=uuid.uuid4().hex)      # as a browser of its own: calls without one share a small allowance
        seen["call"], seen["joined"] = phone.call, round(time.monotonic() - began, 1)
        phone.watch(phone.microphone())
        seen["greeting"] = await phone.listen(25)
        seen["greeted"] = round(time.monotonic() - began, 1)
        if not seen["greeting"]:
            seen["problems"].append("no greeting")

        async def say(text, private=False):
            reply, took = await phone.speak(text)
            seen["turns"].append(["(private)" if private else text, took, reply])
            if took is None:
                seen["problems"].append("silence after: " + ("(private)" if private else text))
            return reply
        await talk(say, seen)
    except Exception as exc:
        seen["problems"].append(f"{type(exc).__name__}: {exc}"[:200])
    finally:
        seen["ended"] = round(time.monotonic() - began, 1)
        await phone.close()


def booking(digits, name):
    async def talk(say, seen):
        reply = await say(BOOK)
        for _ in range(11):
            if re.search(BOOKED, reply, re.I):
                seen["booked"] = True
                return
            if re.search(BIRTH, reply, re.I):
                reply = await say(BORN, True)
            elif re.search(PHONE, reply, re.I) and RIGHT not in reply:
                reply = await say(digits, True)
            elif re.search(HELP, reply, re.I):
                reply = await say(BOOK)
            else:
                reply = await say(YES)
            other = re.search(r"\b(" + "|".join(n for n in NAMES if n != name) + r")\b", reply)
            if other:
                seen["problems"].append("heard another patient's name")
    return talk


async def urgent_button(web, phone):
    """What the page's "It's urgent" button does for someone still in line."""
    await asyncio.sleep(2)
    if not phone.room.isconnected():
        (await web.post(f"/api/calls/{phone.call}/urgent", json={"secret": phone.close_secret})).raise_for_status()


async def emergency(say, seen):
    await say(URGENT)


async def main():
    jobs, results = [], []
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=30) as web:
        for n in range(args.callers):
            phone, name = f"90000{args.first + n:05d}", NAMES[n % len(NAMES)]
            (await web.post("http://hospital:8100/api/v1/patients", headers={"Authorization": "Bearer " + os.environ["HOSPITAL_API_KEY"]},
                            json={"full_name": name + " Bose", "phone": phone, "date_of_birth": "1985-04-02", "language": args.language})).raise_for_status()
            digits = ", ".join(DIGITS[int(d)] for d in phone) + "."
            sound(digits)
            results.append(dict(who=n, turns=[], problems=[]))
            jobs.append(ring(web, results[-1], booking(digits, name)))
        for text in (BOOK, YES, BORN, URGENT):
            sound(text)
        if args.emergency:
            results.append(dict(who="emergency", turns=[], problems=[]))
            jobs.append(ring(web, results[-1], emergency, args.emergency))
        began = time.monotonic()
        await asyncio.gather(*jobs)
    times = sorted(t[1] for r in results for t in r["turns"] if t[1] is not None)
    print("REPORT", json.dumps(dict(
        callers=args.callers, lasted=round(time.monotonic() - began), booked=sum(bool(r.get("booked")) for r in results),
        turns=sum(len(r["turns"]) for r in results), silent=sum(t[1] is None for r in results for t in r["turns"]),
        reply_seconds=dict(middle=round(statistics.median(times), 2), p95=times[int(len(times) * .95)], slowest=times[-1]) if times else None,
        waited_in_line=[r.get("joined") for r in results], greeting_over=[round(r["greeted"] - r["joined"], 1) for r in results if r.get("greeted")], problems=[p for r in results for p in r["problems"]])))
    for r in results:
        if args.callers == 1 or r["problems"] or r["who"] == "emergency" or not r.get("booked"):
            print(json.dumps(r, ensure_ascii=False))


asyncio.run(main())
