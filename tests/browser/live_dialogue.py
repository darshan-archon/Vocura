"""Public-only test room. Optional pinned, nonclinical DataHive greeting."""
import asyncio, json, os, sys, re
import httpx
from direct_calls import Caller, audio, emit, load_voice, model_directory

ANSWER=(r"(?is)^\s*(?!(?:one moment|just a second,? please|bear with me|एक पल|बस एक सेकंड|ज़रा रुकिए)[.।\s]*$)"
        r"[a-zऀ-ॿ].{19,}")


async def listen_out(c):
    """A quiet caller waits through playout, not just the first caption."""
    async with asyncio.timeout(20):
        while True:
            frames=sum(c.audio.values())
            await asyncio.sleep(.85)
            if frames==sum(c.audio.values()):
                break
    return " ".join(c.text.get_nowait() for _ in range(c.text.qsize()))


async def improvise(lang,history):
    """Local caller only. No patient fixtures or arbitrary operator text."""
    # Only the observed public prefixes. Missing turns are improvised.
    if os.getenv("VOCURA_REPLAY_FAILURES")=="1" and os.getenv("STT_PROVIDER")=="local":
        failed={"mix":("फार्मेसी कहाँ है?","फार्मेसी की कितनी बजाव प्राप्त होती है?"),
                "en":("Where is the hospital canteen located?","What is the nearest accessible entrance?",
                      "Where is the pharmacy located?","What are the cafeteria's operating hours?")}
        if len(history)<len(failed.get(lang,())):
            return failed[lang][len(history)]
    style={"en":"English", "hi":"natural Hindi in Devanagari","mix":"casual Hinglish with English nouns written in Devanagari"}[lang]
    topic={"en":"hospital cafeteria","hi":"visitor parking","mix":"hospital pharmacy"}[lang]
    goal=("Find out where the "+topic+" is","Ask one practical follow-up about that location",
          "Find out how to locate the pharmacy", "Return to the cafeteria and ask about its hours")[len(history)]
    system=f"""Play a visitor calling a hospital. Output ONLY your brief spoken question in {style}, no labels, at most ten words. No numbers, names, private details, medical advice or symptoms. Do not answer. Topics allowed: directions, parking, pharmacy, canteen, opening hours."""
    if lang!="en":
        system="आप एक आगंतुक हैं। अस्पताल के रिसेप्शन से एक छोटा सवाल पूछें। सिर्फ सवाल लिखें। देवनागरी लिपि में लिखें। कोई नाम, नंबर या बीमारी नहीं।"
        if lang=="mix":
            system+=" हिंग्लिश बोलें। इंग्लिश शब्द भी हिंदी अक्षरों में लिखें।"
        goal=({"hi":["गाड़ी की पार्किंग कहाँ है","पार्किंग का शुल्क","दवा की दुकान कब बंद होती है","पार्किंग की बात पर वापस जाएँ"],
               "mix":["फार्मेसी की लोकेशन","फार्मेसी के ओपनिंग आवर्स","विज़िटर पार्किंग","फार्मेसी की बात पर वापस जाएँ"]}[lang])[len(history)]
    if os.getenv("VOCURA_LAB_WAVE")=="2":
        goal={"en":["Find the public lifts","Ask a followup about accessibility","Ask where visitors can park",
                    "Ask whether there is a charge for parking"],
              "hi":["कैंटीन का स्थान","कैंटीन खुलने का समय","दवा की दुकान का रास्ता","दवा की दुकान का समय"],
              "mix":["विज़िटर पार्किंग लोकेशन","पार्किंग चार्ज","कैंटीन लोकेशन","कैंटीन टाइमिंग"]}[lang][len(history)]
    messages=[{"role":"system","content":system}]
    # Label the roles rather than training the small model to continue
    # the receptionist's previous answer. Only synthetic public text here.
    context="".join(f"Visitor: {q}\nReception: {r[:200]}\n" for q,r in history)
    async with httpx.AsyncClient(timeout=18,trust_env=False) as client:
        task=(f"Write the visitor’s next question in {style}. Task: {goal}. No invented abbreviations. Never play the receptionist."
              if lang=="en" else f"अब इस विषय पर अपने शब्दों में एक सरल सवाल पूछें: {goal}।")
        if lang!="en":
            context="".join(f"आगंतुक: {q}\nरिसेप्शन: {r[:200]}\n" for q,r in history)
            task+=" प्रश्न दोहराएँ नहीं। सिर्फ एक छोटा सवाल लिखें।"
        else:
            task+=" Use a new question. Do not repeat a previous one."
        messages.append({"role":"user","content":context+task})
        schema={"type":"object","properties":{"question":{"type":"string",
            "pattern":r"^[ऀ-ॿ][ऀ-ॿ ,.?!।-]{3,110}$"}},"required":["question"],"additionalProperties":False}
        resp=await client.post("http://host.docker.internal:11434/api/chat",json={
            "model":"qwen2.5:3b","stream":False,"messages":messages,**({"format":schema} if lang!="en" else {}),"options":{"num_predict":64,"temperature":0.35}})
        resp.raise_for_status()
        content=resp.json()["message"]["content"].strip()
        if lang!="en":
            parsed=json.loads(content)
            if not isinstance(parsed,dict) or not isinstance(parsed.get("question"),str):
                raise ValueError("Missing synthetic question")
            q=parsed["question"].strip()
        else:
            q=content.strip('"')
        if lang!="en" and not re.search("[ऀ-ॿ]",q):
            raise ValueError("Caller script unsuitable for voice")
        if not re.fullmatch(r"[A-Za-zऀ-ॿ ’',.?!।-]{4,115}",q) or any(c.isdigit() for c in q):
            raise ValueError("Caller outside public probe constraints")
        return q


async def run(lang):
    if os.getenv("STT_PROVIDER")=="local":
        if (os.getenv("VOCURA_IMPROVISE")!="1" or os.getenv("VOCURA_ASSEMBLED")!="1"
                or os.getenv("VOCURA_FREE_STT_SECONDS")!="0"
                or any(v for k,v in os.environ.items() if k.startswith(("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","GROQ_API_KEY")))):
            raise RuntimeError("Expected local assembled caller without provider keys")
    elif os.getenv("STT_PROVIDER")!="sarvam":
        raise RuntimeError("Unexpected speech provider")
    if os.getenv("LIVEKIT_API_KEY")!="recovery" or os.getenv("TEST_STAFF_LOGIN")!="trial1":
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
    prefix=[]
    case=os.getenv("VOCURA_REPLAY_CASE")
    if case:
        from pathlib import Path
        rows=json.loads(Path(__file__).with_name("failed_dialogues.json").read_text(encoding="utf8"))
        if not (live and hybrid and os.getenv("STT_PROVIDER")=="local" and case.isdecimal()
                and int(case)<len(rows) and rows[int(case)]["lang"]==lang):
            raise ValueError("Invalid offline failure replay")
        prefix=rows[int(case)]["q"]
    history=[]
    clips={} if live or hybrid else {k:audio(voice,k) for k in (first,follow,redirect,repair)}
    async with httpx.AsyncClient(base_url="http://api:8000", timeout=20) as client:
        c=Caller(client,"hi-IN" if hi else "en-IN")
        c.synthetic_captions=[]
        try:
            await c.connect()
            await c.hear("help|मदद|सहायता",timeout=40)
            if hybrid:
                await listen_out(c)
                heard=await emit(c,hello,r"(?i)help|मदद|सहायता",timeout=28)
                await listen_out(c)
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
                    # One regeneration for an unusable synthetic question,
                    # before audio. Never retry a delivered or failed turn.
                    for attempt in range(2):
                        try:
                            question=prefix[n] if n<len(prefix) else await improvise(lang,history)
                            if n>=len(prefix) and any(q.casefold()==question.casefold() for q,_ in history):
                                raise ValueError("Duplicate synthetic question")
                            break
                        except ValueError:
                            if attempt:
                                raise
                            print("caller regenerate",n,flush=True)
                    print("caller",n,question,flush=True)
                    clips[question]=audio(voice,question)
                if not live and not hybrid:
                    await listen_out(c)
                c.synthetic_captions.clear()
                # A complete holding message is long enough to pass a
                # length-only check. Do not interrupt it with the next turn.
                try:
                    reply=await emit(c,clips[question],ANSWER,timeout=22)
                except AssertionError:
                    print("caller missing_reply",n,"audio",c.reply_start is not None,flush=True)
                    raise
                reply=(reply+" "+await listen_out(c)).strip()
                print("sample",n,round(c.reply_start-c.input_end,3),str(c.synthetic_captions)[-110:],reply.strip()[:195],flush=True)
                state=await client.post(f"/api/calls/{c.call}/transfer",json={"secret":c.close_secret})
                state.raise_for_status()
                if state.json().get("phase"):
                    print("caller transferred",n,flush=True)
                    raise AssertionError("unexpected transfer")
                if live or hybrid:
                    history.append((question,reply))
                    continue
                if n==0:
                    question=follow if re.search("park|pharm|पार्क|दवा|फार्म|फ़ार्म",reply,re.I) else first
                elif n==1: question=redirect
                else: question=repair
            if hybrid:
                await asyncio.sleep(.8)
                goodbye=r"(?i)स्वागत|ख़याल|धन्यवाद|goodbye|take care|अलविदा"
                last=await emit(c,audio(voice,"धन्यवाद। अलविदा।" if hi else "Thank you, goodbye."),goodbye,timeout=20)
                if re.search("say goodbye|कॉल समाप्त करने",last,re.I):
                    print("caller repeat_close",flush=True)
                    await listen_out(c)
                    await emit(c,audio(voice,"अलविदा।" if hi else "Goodbye."),goodbye,timeout=20)
                async with asyncio.timeout(18):
                    while c.room.isconnected():
                        await asyncio.sleep(.2)
                print("closed",round(c.reply_start-c.input_end,3),flush=True)
        finally:
            await c.close()

if __name__=="__main__":
    asyncio.run(asyncio.wait_for(run(sys.argv[1]),240))
