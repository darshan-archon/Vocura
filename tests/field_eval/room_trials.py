"""Quiet synthetic recordings repeated over real RTC. Execute inside disposable voice only."""
import asyncio, base64, hashlib, json, os, re, sys, time
from pathlib import Path
import httpx
stage=(os.getenv("LIVEKIT_API_KEY","").startswith("stage") and os.getenv("STT_PROVIDER")=="local"
       and os.getenv("LIVEKIT_URL")=="ws://127.0.0.1:7880")
recovery=os.getenv("TEST_STAFF_LOGIN")=="trial1" and os.getenv("LIVEKIT_API_KEY")=="recovery"
if not ((stage or recovery) and os.getenv("VOCURA_FREE_STT_SECONDS")=="0" and not any(os.getenv(k) for k in
        ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))):
    raise SystemExit("Requires isolated local-only speech stack")
if stage:
    from stage_media import Caller, audio, emit, model_directory, load_voice
else:
    from direct_calls import Caller, audio, emit, model_directory, load_voice
GROUPS = {
  "en": ["I need an appointment.", "I'm not sure where to start.", "What should I bring?", "Where can I park?"],
  "hi": ["मुझे डॉक्टर से मिलना है।","फीस और पार्किंग बताओ।","English please.","Where is the pharmacy?"],
  "directory":["Which doctor handles knee pain?", "What is the consultation fee?", "Where is the canteen?", "What are your visiting hours?"],
  "hindi":["मुझे अपॉइंटमेंट चाहिए।","आपको मेरा नंबर क्यों चाहिए?", "क्या लाना है?", "पार्किंग कहाँ है?"],
  "mixed":["डॉक्टर की फीस कितनी है?", "फार्मेसी कहाँ है?", "पार्किंग फ्री है?", "धन्यवाद।"]
}
samplefile=Path("/tmp/field-pcm.json")
def prepare():
    old=json.loads(Path("/tmp/quiet.pcm.json" if stage else "/bench/quiet.pcm.json").read_text(encoding="utf-8-sig"))
    voices={True:load_voice(model_directory()/"en_US-lessac-medium.onnx"),
            False:load_voice(model_directory()/"hi_IN-pratham-medium.onnx")}
    for turns in GROUPS.values():
        for phrase in turns:
            if phrase not in old:
                old[phrase]=base64.b64encode(audio(voices[phrase.isascii()],phrase)).decode()
    samplefile.write_text(json.dumps(old))

async def run(group,trial,client):
    phrases=GROUPS[group]
    samples=json.loads(samplefile.read_text())
    c=Caller(client,"en-IN" if phrases[0].isascii() else "hi-IN")
    c.synthetic_captions=[]
    row=dict(group=group,trial=trial)
    try:
        await c.connect()
        row["room_hash"]=hashlib.sha256(c.call.encode()).hexdigest()[:16]
        await c.hear("कैसे मदद|help you today",timeout=90)
        for index,phrase in enumerate(phrases):
            await asyncio.sleep(1.35)
            c.synthetic_captions.clear()
            pcm=base64.b64decode(samples[phrase])
            row.update(index=index,ref=phrase,pcm=hashlib.sha256(pcm).hexdigest(),start=time.time())
            text=await emit(c,pcm,r"^\s*(?:(?:One moment\.|Just a second, please\.|Bear with me\.|एक पल।|बस एक सेकंड।|ज़रा रुकिए।)\s+)?(?!One moment|Just a sec|Bear with|एक पल|बस एक|ज़रा)\S",timeout=32)
            hold=text.strip().startswith(("One moment","एक पल"))
            print(json.dumps(dict(row,asr=c.synthetic_captions,caption=text,hold=hold,first_ms=None if hold else
                round(1000*(c.reply_start-c.input_end))),ensure_ascii=False),flush=True)
        await asyncio.sleep(2)
    except Exception as exc:
        print(json.dumps(dict(row,error=type(exc).__name__)),flush=True)
    finally:
        if hasattr(c,"call"):
            await c.close()

async def main():
    if sys.argv[1]=="prepare":
        return prepare()
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=15) as client:
        for trial in sys.argv[1:]:
            mode,names=trial.split(":")
            await asyncio.gather(*(run(group,mode,client) for group in names.split(",")))
asyncio.run(main())
