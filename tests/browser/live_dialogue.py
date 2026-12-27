"""Public-only test room. Optional pinned, nonclinical DataHive greeting."""
import asyncio, os, sys, re
import httpx
from direct_calls import Caller, audio, emit, load_voice, model_directory

async def improvise(lang,history):
    """Local caller only. No patient fixtures or arbitrary operator text."""
    style={"en":"English", "hi":"natural Hindi in Devanagari","mix":"casual Hinglish with English nouns written in Devanagari"}[lang]
    topic={"en":"hospital cafeteria","hi":"visitor parking","mix":"hospital pharmacy"}[lang]
    goal=("Ask about "+topic,"Ask one new practical follow-up inspired by the answer",
          "Change to a different facility in the hospital", "Ask to return to your first topic")[len(history)]
    system=f"""Play a visitor calling a hospital. Output ONLY your brief spoken question in {style}, no labels, at most ten words. No numbers, names, private details, medical advice or symptoms. Do not answer. Topics allowed: directions, parking, pharmacy, canteen, opening hours."""
    if lang!="en":
        system="आप एक आगंतुक हैं। अस्पताल के रिसेप्शन से एक छोटा सवाल पूछें। सिर्फ सवाल लिखें। देवनागरी लिपि में लिखें। कोई नाम, नंबर या बीमारी नहीं।"
        if lang=="mix":
            system+=" हिंग्लिश बोलें। इंग्लिश शब्द भी हिंदी अक्षरों में लिखें।"
        goal=({"hi":["गाड़ी की पार्किंग कहाँ है","पार्किंग का शुल्क","दवा की दुकान कब बंद होती है","पार्किंग की बात पर वापस जाएँ"],
               "mix":["फार्मेसी की लोकेशन","फार्मेसी के ओपनिंग आवर्स","विज़िटर पार्किंग","फार्मेसी की बात पर वापस जाएँ"]}[lang])[len(history)]
    messages=[{"role":"system","content":system}]
    for q,r in history:
        messages.extend([{"role":"assistant","content":q},{"role":"user","content":r[:240]}])
    async with httpx.AsyncClient(timeout=18,trust_env=False) as client:
        task=(f"Write the visitor’s next question in {style}. Task: {goal}. No invented abbreviations. Never play the receptionist."
              if lang=="en" else f"अब इस विषय पर अपने शब्दों में एक सरल सवाल पूछें: {goal}।")
        messages.append({"role":"user","content":task})
        resp=await client.post("http://host.docker.internal:11434/api/chat",json={
            "model":"qwen2.5:3b","stream":False,"messages":messages,"options":{"num_predict":64,"temperature":0.35}})
        resp.raise_for_status()
        q=resp.json()["message"]["content"].strip().strip('"')
        if lang!="en" and not re.search("[ऀ-ॿ]",q):
            raise ValueError("Caller script unsuitable for voice")
        if not re.fullmatch(r"[A-Za-zऀ-ॿ ’',.?!।-]{4,115}",q) or any(c.isdigit() for c in q):
            raise ValueError("Caller outside public probe constraints")
        return q


async def run(lang):
    if os.getenv("LIVEKIT_API_KEY")!="recovery" or os.getenv("STT_PROVIDER")!="sarvam" or os.getenv("TEST_STAFF_LOGIN")!="trial1":
        raise RuntimeError("Wrong stack")
    hi=lang!="en"
    voice=load_voice(model_directory()/("hi_IN-pratham-medium.onnx" if hi else "en_US-lessac-medium.onnx"))
    first,follow,redirect,repair={
        "en":("I'm coming by car. Where can I park?", "And how much does that cost?", "What time does the pharmacy close?", "I meant parking, can we go back to that?"),
        "hi":("मुझे दवा लेनी है। फ़ार्मेसी कहाँ है?", "वो कब तक खुली रहती है?", "गाड़ी कहाँ खड़ी कर सकते हैं?", "पहले वाले सवाल पर वापस चलें।"),
        "mix":("हॉस्पिटल में पार्किंग अवेलेबल है क्या?", "उसका चार्ज कितना है?", "फार्मेसी की टाइमिंग क्या है?", "पहले पार्किंग वाली बात पर वापस चलो।")
    }[lang]
    live=os.getenv("VOCURA_IMPROVISE")=="1"
    hybrid=os.getenv("VOCURA_ASSEMBLED")=="1"
    if hybrid:
        from recorded_turns import greeting
        hello=await greeting()
        if not 6400<=len(hello)<=96000:
            raise ValueError("Unexpected greeting duration")
    history=[]
    clips={} if live or hybrid else {k:audio(voice,k) for k in (first,follow,redirect,repair)}
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=20) as client:
        c=Caller(client,"hi-IN" if hi else "en-IN")
        c.synthetic_captions=[]
        try:
            await c.connect()
            await c.hear("help|मदद|सहायता",timeout=40)
            if hybrid:
                heard=await emit(c,hello,r"(?i)help|मदद|सहायता",timeout=28)
                print("greeting",round(c.reply_start-c.input_end,3),flush=True)
            question=first
            turns=2 if os.getenv("VOCURA_SHORT_PROBE")=="1" else 4
            for n in range(turns):
                if hybrid and not live:
                    # Only facility tags leave the disposable room for the caller generator.
                    previous=history[-1][1].lower() if history else ""
                    tags=[key for key,rx in [("parking","park|पार्क"),("pharmacy","pharm|फार्म|दवा"),("canteen","canteen|cafeteria|कैंटीन"),("location","floor|lobby|भूतल|लॉबी"),("hours","a.m|p.m|बजे"),("unknown","verified|पक्की|confirm|पुष्टि")] if re.search(rx,previous)]
                    print("ask",",".join(tags),flush=True)
                    question=await asyncio.to_thread(input)
                    print("caller",n,question,flush=True)
                    clips[question]=audio(voice,question)
                elif live:
                    question=await improvise(lang,history)
                    print("caller",n,question,flush=True)
                    clips[question]=audio(voice,question)
                await asyncio.sleep(.8)
                c.synthetic_captions.clear()
                reply=await emit(c,clips[question],r"(?i)(?:[a-zऀ-ॿ].{19,})",timeout=22)
                print("sample",n,round(c.reply_start-c.input_end,3),str(c.synthetic_captions)[-110:],reply.strip()[:195],flush=True)
                state=await client.post(f"/api/calls/{c.call}/transfer",json={"secret":c.close_secret})
                state.raise_for_status()
                if state.json().get("phase"): raise AssertionError("unexpected transfer")
                if live or hybrid:
                    history.append((question,reply))
                    continue
                if n==0:
                    question=follow if re.search("park|pharm|पार्क|दवा|फार्म|फ़ार्म",reply,re.I) else first
                elif n==1: question=redirect
                else: question=repair
            if hybrid:
                await asyncio.sleep(.8)
                await emit(c,audio(voice,"धन्यवाद। अलविदा।" if hi else "Thank you, goodbye."),r"(?i)स्वागत|ख़याल|धन्यवाद|goodbye|take care|अलविदा",timeout=20)
                async with asyncio.timeout(18):
                    while c.room.isconnected():
                        await asyncio.sleep(.2)
                print("closed",round(c.reply_start-c.input_end,3),flush=True)
        finally:
            await c.close()

if __name__=="__main__":
    asyncio.run(run(sys.argv[1]))
