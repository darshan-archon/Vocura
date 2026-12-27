"""Public DataHive greeting, Piper turns, private typed synthetic credentials only."""
import asyncio,os,sys,re,httpx
from uuid import uuid4
from datetime import datetime
from direct_calls import Caller, audio, emit, load_voice, model_directory
from recorded_turns import greeting


async def run(lang,wave):
    if (not __debug__ or os.getenv("LIVEKIT_API_KEY")!="recovery" or os.getenv("TEST_STAFF_LOGIN")!="trial1"
            or os.getenv("STT_PROVIDER") not in ("sarvam","local") or lang not in ("en","hi","mix") or wave not in (1,2)):
        raise RuntimeError("Wrong lab")
    if os.getenv("STT_PROVIDER")=="local" and any(v for k,v in os.environ.items() if k.startswith(("SARVAM_API_KEY","VOCURA_FREE_STT_KEY"))):
        raise RuntimeError("Unexpected credential in offline speech lab")
    hi=lang!="en"
    ix=["en","hi","mix"].index(lang)
    phone=f"987620{wave:02d}0{ix}"
    def tr(*values):
        return values[ix if len(values)==3 else int(hi)]
    voice=load_voice(model_directory()/tr("en_US-lessac-medium.onnx","hi_IN-pratham-medium.onnx"))
    hello=await greeting()
    assert 6400<=len(hello)<=96000
    async with httpx.AsyncClient(base_url="http://api:8000",timeout=35) as client:
        for moving in (False,True):
            c=Caller(client,tr("en-IN","hi-IN"))
            op="move" if moving else "book"
            shown=None
            async def post(path,**body):
                r=await client.post(f"/api/calls/{c.call}/{path}",json=dict(secret=c.close_secret,**body))
                r.raise_for_status()
                return r.json()
            async def progress():
                state=await post("transfer")
                assert not state.get("phase"),"transfer"
                return state["progress"]
            async def typed(label,value):
                nonlocal shown
                print(op,"step",label,flush=True)
                key=str(uuid4())
                data=await post("text",text=value,displayed_turn=shown,turn_id=key)
                shown=key
                assert not data.get("triage"),label
                return data["reply"].lower()
            async def speak(label,value,pattern):
                nonlocal shown
                shown=None
                print(op,"step",label,flush=True)
                await asyncio.sleep(.8)
                pcm=audio(voice,value) if isinstance(value,str) else value
                try:
                    answer=await emit(c,pcm,"(?i)"+pattern,timeout=32)
                except AssertionError as exc:
                    # Classify failures without exporting the transcript.
                    print(op,"check",label,"room",c.room.isconnected(),"audio",c.reply_start is not None,flush=True)
                    if c.reply_start is not None and c.input_end is not None:
                        print(op,"unmatched",label,round(c.reply_start-c.input_end,3),flush=True)
                    raise AssertionError("audio or transcript") from exc
                print(op,"audio",label,round(c.reply_start-c.input_end,3),flush=True)
                return answer
            try:
                await c.connect()
                await c.hear("help|मदद|सहायता",timeout=75)
                await speak("recorded",hello,"help|मदद|सहायता")
                if moving:
                    response=await speak("change",tr("I need to reschedule my appointment.","मुझे अपनी अपॉइंटमेंट का समय बदलना है।","मेरा अपॉइंटमेंट रीशेड्यूल करना है।"),"phone|mobile|नंबर|मोबाइल|book, reschedule or cancel|समय बदलना चाहते")
                    if re.search("book, reschedule or cancel|समय बदलना चाहते",response,re.I):
                        await speak("clarify_move",tr("Reschedule my appointment.","मुझे अपनी अपॉइंटमेंट का समय बदलना है।"),"phone|mobile|नंबर|मोबाइल")
                else:
                    response=await speak("book",tr("Please book a general medicine appointment.","मुझे जनरल मेडिसिन में अपॉइंटमेंट चाहिए।","जनरल मेडिसिन में अपॉइंटमेंट बुक करना है।"),"phone|mobile|मोबाइल|नंबर|book, reschedule or cancel|समय बदलना चाहते")
                    if re.search("book, reschedule or cancel|समय बदलना चाहते",response,re.I):
                        await speak("clarify_book",tr("Book an appointment.","मुझे अपॉइंटमेंट चाहिए।"),"phone|mobile|नंबर|मोबाइल")
                    await speak("purpose",tr("Why do you need my number?","मोबाइल नंबर क्यों चाहिए?","फोन नंबर क्यों चाहिए?"),"record|patient|रिकॉर्ड|मरीज|मरीज़|पहचान|बुकिंग")
                line=await typed("phone",phone)
                assert "".join(i for i in line if i.isdigit())==phone,"readback"
                line=await typed("identity",tr("yes that's correct","जी हाँ सही है"))
                assert "birth" in line or "जन्म" in line,"dob"
                await typed("dob","2 April 1985")
                p=await progress()
                if moving:
                    c.synthetic_captions=[]
                    change=p.get("change") or {}
                    assert change.get("proposed") and not change.get("changedTo"),"no proposal"
                    assert change["proposed"]!=slot and change["reference"]==ref,"wrong visit"
                    # Typed verification delivered the proposal on screen.
                    # Hear the proposal before giving voice consent.
                    try:
                        await speak("readback",tr("Please repeat.","दोबारा बताइए।","रिपीट प्लीज़।"),"instead|move|बदल|बजे|समय")
                    except AssertionError as exc:
                        # Separate first-pass failures from caller-led recovery.
                        # No blind consent after missing or ambiguous speech.
                        if (os.getenv("STT_PROVIDER")!="local" or str(exc)!="audio or transcript"
                                or not c.room.isconnected() or c.reply_start is None):
                            raise
                        assert (await progress()).get("change")==change,"proposal changed"
                        print(op,"rephrase",lang,flush=True)
                        await speak("recovery",tr("Please repeat the time.","दोबारा बताइए।"),
                                    r"\d{1,2}:\d{2}.*\d{1,2}:\d{2}")
                    # Diagnostic labels only. No transcript or appointment data.
                    if os.getenv("STT_PROVIDER")=="local":
                        words=" ".join(c.synthetic_captions).casefold()
                        cue=bool(re.search("repeat|रिपीट|दोबारा|फिर से",words))
                        print(op,"repeat_cue",cue,flush=True)
                    del c.synthetic_captions
                    after=(await progress()).get("change")
                    assert after,"proposal withdrawn"
                    assert after["reference"]==change["reference"],"proposal reference changed"
                    assert after==change,"proposal time changed"
                else:
                    if p.get("selection"):
                        assert p["selection"]["kind"]=="doctor","department"
                        roster=p["selection"]
                        await speak("doctor",tr("The first doctor please.","पहला डॉक्टर।","फर्स्ट वाले डॉक्टर प्लीज़।"),
                                    "book|confirm|पुष्टि|बुक|समय|बजे|did not catch|"+re.escape(roster.get("labels",roster["names"])[0]))
                        p=await progress()
                        if (os.getenv("STT_PROVIDER")=="local" and p.get("selection")==roster
                                and not p.get("offer") and not p.get("booking")):
                            print(op,"rephrase","doctor",flush=True)
                            await speak("doctor_again",tr("First doctor.","पहला डॉक्टर।"),"book|confirm|पुष्टि|बुक|समय|बजे")
                            p=await progress()
                    assert p.get("offer") and p["offer"] in p["times"]["slots"] and not p.get("booking"),"offer"
                consent=tr("Yes, move it.","जी हाँ।") if moving else tr("Yes confirm.","हाँ पुष्टि करें।","हाँ पक्का।")
                print(op,"expected",change["proposed"] if moving else p["offer"],flush=True)
                answer=await speak("consent",consent,"moved|confirmed|पक्का|पुष्टि|बदल|अब|बुक|बजे")
                saved=await progress()
                # The synthetic caller can clarify only a still-open identical
                # offer after a readback. Never replay an uncertain write.
                if (os.getenv("STT_PROVIDER")=="local" and not moving and not saved.get("booking")
                        and saved.get("offer")==p["offer"] and saved.get("clinic")==p.get("clinic")
                        and re.search(r"say yes confirm|क्या मैं [^।?]*बुक कर दूँ[?]",answer,re.I)
                        and re.search(r"(?<![0-9])0?"+datetime.fromisoformat(p["offer"]).strftime("%I:%M").lstrip("0")+r"(?![0-9])",answer)):
                    print(op,"rephrase","consent",flush=True)
                    await speak("explicit",tr("Yes, confirm.","हाँ पुष्टि करें।"),"confirmed|पक्का|पुष्टि|बुक|बजे")
                    saved=await progress()
                if moving:
                    moved=saved.get("booking") or {}
                    assert moved,"move not confirmed"
                    assert moved.get("reference")==ref and not moved.get("cancelled"),"reference"
                    assert moved.get("slot")==change["proposed"],"wrong move"
                    endslot=moved["slot"]
                else:
                    visit=saved["booking"]
                    assert visit,"booking not confirmed"
                    assert visit["reference"] and not visit["cancelled"],"booking reference"
                    assert visit["slot"]==p["offer"],"wrong booking time"
                    ref,slot=visit["reference"],visit["slot"]
                    endslot=slot
                print(op,"committed",endslot,flush=True)
                closing=await speak("end",tr("Thank you, goodbye.","धन्यवाद। अलविदा।"),
                                    "goodbye|welcome|take care|स्वागत|अलविदा|धन्यवाद|ख़याल")
                if os.getenv("STT_PROVIDER")=="local" and re.search("say goodbye to end|कॉल समाप्त करने",closing,re.I):
                    print(op,"rephrase","end",flush=True)
                    await speak("end_again",tr("Goodbye.","अलविदा।"),"goodbye|welcome|take care|स्वागत|अलविदा|धन्यवाद|ख़याल")
                async with asyncio.timeout(18):
                    while c.room.isconnected():
                        await asyncio.sleep(.2)
                slip=(await post("end"))["progress"]
                assert slip["booking"]["slot"]==endslot
                print(op,"closed",flush=True)
            finally:
                await c.close()


if __name__=="__main__":
    try:
        asyncio.run(run(sys.argv[1],int(sys.argv[2])))
    except Exception as e:
        print("failure",type(e).__name__,str(e)[:30] if isinstance(e,AssertionError) and re.fullmatch("[a-z ]+",str(e)) else "",flush=True)
        raise
