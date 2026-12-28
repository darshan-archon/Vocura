"""Offline three-room booking. Public human excerpts, Piper and typed synthetic identity."""
import asyncio, gc, os, sys, httpx
from uuid import uuid4
from direct_calls import Caller, audio, emit, load_voice, model_directory
from recorded_turns import greeting, human

async def run(lang, wave):
    assert os.getenv("TEST_STAFF_LOGIN")=="trial1" and os.getenv("LIVEKIT_API_KEY")=="recovery"
    assert os.getenv("VOCURA_FREE_STT_SECONDS")=="0"
    assert not any(os.getenv(k) for k in ("SARVAM_API_KEY","VOCURA_FREE_STT_KEY","VOCURA_FREE_STT_KEY_2"))
    hi=lang!="en"
    voice=load_voice(model_directory()/("hi_IN-pratham-medium.onnx" if hi else "en_US-lessac-medium.onnx"))
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=25) as client:
        c=Caller(client,"hi-IN" if hi else "en-IN")
        displayed=None
        async def post(path, **fields):
            r=await client.post(f"/api/calls/{c.call}/{path}",json=dict(secret=c.close_secret,**fields))
            r.raise_for_status()
            return r.json()
        async def typed(label,text,expected):
            nonlocal displayed
            print("Testing",wave,label,flush=True)
            key=str(uuid4())
            result=await post("text",text=text,turn_id=key,displayed_turn=displayed)
            assert not result.get("triage") and any(k in result["reply"].lower() for k in expected),label
            displayed=key
            return result["reply"]
        async def speak(label,phrase,expected):
            nonlocal displayed
            displayed=None
            print("Testing",wave,label,flush=True)
            await asyncio.sleep(.8)
            pcm=audio(voice,phrase) if isinstance(phrase,str) else phrase
            heard=await emit(c,pcm,expected,timeout=42)
            print("first audio",wave,label,round(c.reply_start-c.input_end,2),flush=True)
            return heard
        try:
            await c.connect()
            await c.hear("मदद|[Hh]ow can I help|help you today",timeout=100)
            if hi:
                await speak("human greeting",await greeting(),"मदद")
            await speak("book","मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए।" if hi else
                        "Please book a general medicine appointment.","मोबाइल|mobile")
            if lang!="hi":
                await speak("human preference",human("ASI" if lang=="en" else "RRBI","a0390"),
                            "उपलब्धता|मोबाइल|afternoon|mobile|verification")
            else:
                await speak("preference","कल सुबह का समय चाहिए।","उपलब्धता|मोबाइल")
            phone=f"987600{wave:02d}0{['en','hi','mix'].index(lang)}"
            line=await typed("phone",phone,["right","सही"])
            assert "".join(ch for ch in line if ch.isdigit())==phone,"phone mismatch"
            yes="जी हाँ सही है" if hi else "yes that's correct"
            await typed("verify phone",yes,["birth","जन्म"])
            await typed("new","मैं नया मरीज हूँ" if hi else "new patient",["name","नाम"])
            name="प्रिया गुप्ता" if hi else "David Martin"
            await typed("name",name,[name.lower()])
            await typed("verify name",yes,["birth","जन्म"])
            await typed("dob","14 April 1985",["doctor","डॉ","समय","appointment","time"])
            progress=(await post("transfer"))["progress"]
            if progress.get("selection"):
                menu=progress["selection"]
                assert menu["kind"]=="doctor"
                await typed("doctor",menu["names"][0],["book","बुक","पुष्टि","confirm"])
                progress=(await post("transfer"))["progress"]
            assert progress["offer"] and progress["offer"] in progress["times"]["slots"]
            assert not progress.get("booking")
            await typed("confirm","हाँ पुष्टि करें" if hi else "yes confirm",["confirmed","पक्का","पुष्टि हो गई"])
            visit=(await post("transfer"))["progress"]["booking"]
            assert visit["slot"]==progress["offer"] and visit["reference"] and not visit["cancelled"]
            await speak("thanks","धन्यवाद।" if hi else "Thank you.","स्वागत|welcome|goodbye")
            async with asyncio.timeout(22):
                while c.room.isconnected():
                    await asyncio.sleep(.25)
            assert (await post("end"))["progress"]["booking"]==visit
        finally:
            await c.close()
    # Server hangup can make disconnect() return before pending native
    # callbacks drain. Release the test client's handles on a live loop.
    del c
    gc.collect()
    await asyncio.sleep(.5)
    print("PASS booking",lang,wave,flush=True)

if __name__=="__main__":
    asyncio.run(run(sys.argv[1],int(sys.argv[2])))
