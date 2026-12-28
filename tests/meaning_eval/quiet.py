"""Quiet additional PCM journeys. Only on the offline recovery fixture."""
import os
import asyncio
import hashlib
import json

from direct_calls import Caller, audio, emit, model_directory, load_voice, httpx

if not (os.getenv("LIVEKIT_API_KEY")=="recovery" and os.getenv("TEST_STAFF_LOGIN")=="trial1"
        and os.getenv("VOCURA_FREE_STT_SECONDS")=="0" and
        not any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
    raise SystemExit("Use the isolated speech fixture")

# English and Devanagari prompts for the existing installed Piper voices.
ROOMS={
    "en": ["Where is the pharmacy?", "Can I pay by card there?", "What about the billing counter?"],
    "hi": ["मुझे डॉक्टर से मिलना है।", "क्या लाना है और फीस कितनी है?", "मेरी पुरानी रिपोर्ट घर पर है।"],
    "mixed": ["ओपीडी संडे को खुला है क्या?", "फार्मेसी रात नौ बजे खुली रहेगी?", "इंग्लिश प्लीज।", "Where can I park?"],
}


async def main():
    voices={True:load_voice(model_directory()/"en_US-lessac-medium.onnx"),
            False:load_voice(model_directory()/"hi_IN-pratham-medium.onnx")}
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=25) as client:
        for group,turns in ROOMS.items():
            caller=Caller(client,"en-IN" if group=="en" else "hi-IN")
            caller.synthetic_captions=[]
            row={"case":group}
            try:
                await caller.connect()
                row["room_hash"]=hashlib.sha256(caller.call.encode()).hexdigest()[:16]
                await caller.hear("कैसे मदद|help you today",timeout=95)
                for index,phrase in enumerate(turns):
                    pcm=audio(voices[phrase.isascii()],phrase)
                    await asyncio.sleep(1.6)
                    caller.synthetic_captions.clear()
                    row.update(index=index,ref=phrase,pcm=hashlib.sha256(pcm).hexdigest())
                    reply=await emit(caller,pcm,r"^\s*\S",timeout=40)
                    print(json.dumps(dict(row,heard=reply,asr=caller.synthetic_captions,
                                     first_ms=round(1000*(caller.reply_start-caller.input_end)))),flush=True)
                await asyncio.sleep(2)
            except Exception as exc:
                print(json.dumps(dict(row,error=type(exc).__name__)),flush=True)
            finally:
                if hasattr(caller,"call"):
                    await caller.close()
asyncio.run(main())
