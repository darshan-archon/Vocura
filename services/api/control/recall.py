"""Single-call navigation over committed turns. No raw transcript replay or write authority."""
import re
import dialogue_state
import dialogue_tools
from speech_rules import surface
from turn_reference import Request

_PUBLIC = dialogue_tools.PUBLIC | {"department_eye","department_general","proxy_access"}
_LABELS = {
    "parking": "parking|car park|पार्किंग|गाड़ी",
    "pharmacy": "pharmacy|chemist|दवा|फार्मेसी|फ़ार्मेसी",
    "canteen": "canteen|cafe|कैंटीन",
    "consultation_fee": "consultation fee|doctor fee|doctor fees|डॉक्टर की फीस",
    "directions": "directions|address|पता",
    "payment_methods": "payment methods|payment|भुगतान",
    "documents": "papers|documents|कागज़",
    "accessibility":"wheelchairs|wheelchair|व्हीलचेयर",
    "visiting_hours":"visiting hours|मिलने का समय",
    "opd_hours":"opd hours|opd timings",
}
_NAMES = {v:k for k,names in _LABELS.items() for v in names.split("|")}
_NAMES.update({t.replace("_"," "):t for t in _PUBLIC})
_ORD = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_NUM = r"(?:[1-9][0-9]{0,3}(?:st|nd|rd|th)?|"+"|".join(_ORD)+r"|पहले|पहला|दूसरे|दूसरा|pehle|dusre)"
_GOTO = re.compile(r"(?:(?:please|actually|can we|could we|i want to|let's) )*(?:go back to|return to|take me back to|revisit|resume|repeat|remind me of|what was|what about) (?:my |the |our |that )?(.+?)(?: again| please)?")
_COST = re.compile(r"(?:(?:and|so|then|aur|और) )?(?:how much (?:does|will|would|is) (?:that|it|this)(?: cost)?|what(?:'s| is) (?:the |its )?(?:charge|price|cost)(?: for (?:that|it))?|(?:uska|iska|उसका|इसका) (?:charge|चार्ज|दाम|cost|खर्चा) (?:kitna hai|kya hai|कितना है|क्या है))")
_NUMBER = re.compile(rf"(?:(?:question|turn|step|point) (?:number )?({_NUM})|({_NUM}) (?:question|turn|step|point|thing|topic|सवाल|sawal)(?: i asked)?)")


# Resolve elliptical public follow-ups against the last delivered topic only.
# A location answer may mention another facility, so never pick between them.
_FOLLOW = re.compile(
    r"(?:(?:and|also|okay|so|और|अच्छा|aur|accha) )?(?:"
    r"where (?:is|was) (?:that|it)(?: exactly| again)?|"
    r"(?:how (?:can|do) (?:i|we)|what(?:'s| is) the (?:best|easiest|quickest) way to) get there(?: from here)?|"
    r"(?:what time|when) does (?:it|that) (?:open|close)|how late (?:is it|does it stay) open|"
    r"(?:वो|वह|ये|वहाँ|वहां|वो जगह) (?:कहाँ|कहां|किधर) (?:है|था|थी)|"
    r"(?:वो |वह |ये )?(?:कब|कब तक|कितने बजे) (?:खुली रहती|खुला रहता|खुलती|खुलता|बंद होता|बंद होती) है|"
    r"(?:uski|उसकी|वहाँ की|वहां की) (?:timing|timings|टाइमिंग|टाइमिंग्स) (?:क्या है|क्या हैं|kya hai)|"
    r"(?:woh|wo|वो) (?:kab|कब) (?:open|close|ओपन|क्लोज|band) (?:hota|hoti|होता|होती) (?:hai|है))")
_PLACES={"canteen","pharmacy","parking","facilities","lifts","accessibility"}


def resolve(raw, recent):
    """Only entire navigation commands qualify. A mixed request stays with normal screening."""
    if raw in {"what have we discussed","what have we talked about","what did we talk about",
               "what were my questions","where were we","हम कहाँ थे","हमने क्या बात की थी","hum kahan the"}:
        return Request("recap")
    match=re.fullmatch(r"(?:what|which) (day|time|weekday|period) did i (?:(originally|first|last|previously) )?(?:mention|say|ask for|want|prefer)(?: for (?:my )?(mother|father|son|daughter|myself))?",raw)
    if match:
        return Request("preference",("weekday" if match[1] in ("day","weekday") else "period")+
                       "."+(match[2] or "last"),match[3] or "")
    ref = re.fullmatch(r"(?:actually |no )?i meant (.+?) (?:can|could) we go back to that",raw)
    if ref and ref[1] in _NAMES:
        return Request("subject",_NAMES[ref[1]])
    if raw in {"start over","start again","restart","शुरू से","shuru se","go back to the beginning","go back to the start","back to the start"}:
        return Request("forget")
    # Revisit an explicitly named subject, even after an intervening topic.
    # Restrict the entire clause to public information, never strip a suffix.
    if recent:
        more=re.fullmatch(r"(?:(?:can you |could you |please )?tell me more about (?:the )?(.+?)|"
                          r"(.+?) (?:के बारे में|ke baare mein|ke bare me) (?:कुछ |kuch )?(?:अन्य |और |aur )?"
                          r"(?:जानकारी|बताओ|बताइए|batao|bataiye|information|details|jankari)"
                          r"(?: (?:चाहिए|दीजिए|दो|चाहती हो|चाहता हूँ|चाहती हूँ|chahiye|do))?)",raw)
        if more and (topic:=_NAMES.get(more[1] or more[2])) in dialogue_tools.PUBLIC:
            return Request("guide",topic)
    if recent and re.fullmatch(r"(?:(?:खुलने|बंद होने) का(?: समय)?|opening(?: time)?|closing(?: time)?)",raw):
        # Use only the immediately preceding, unambiguous public subject.
        last=recent[0]
        subjects=set(last.get("topics") or [])
        for field in ("public_brief","public_extra"):
            if key:=last.get(field):
                subjects.add(key.split(".")[0])
        if (last.get("mode")!="reset" and last.get("playback") not in {"interrupted","suppressed","substituted"}
                and subjects in ({"pharmacy"},{"canteen"})):
            return Request("guide",subjects.pop())
    if dialogue_tools.EQUIPMENT.fullmatch(raw):
        return Request("equipment","accessibility")
    if re.fullmatch(r"(?:(?:is there|do you have|is|are|where is|where are) )?(?:an? |the |any )?"
                    r"(?:wheel ?chair accessible (?:lifts?|elevators?)|(?:lifts?|elevators?) wheel ?chair accessible)"
                    r"(?: available| here)?",raw):
        return Request("lift_access","lifts")
    if re.fullmatch(r"(?:विज़िटर |विजिटर )?पार्किंग (?:कब|कितने बजे|कितने समय में) (?:खुलता|खुलती|बंद होता|बंद होती) है",raw):
        return Request("unknown_hours","parking")
    # A lift schedule is not an entrance location or clinic hours.
    if re.fullmatch(r"(?:is there |do you have |what is |what are )?(?:a |an |the )?"
                    r"(?:(?:wheel ?chair )?accessible )?(?:lift|elevator)s? (?:schedule|hours|timings)",raw):
        return Request("unknown_hours","lifts")
    if recent and _FOLLOW.fullmatch(raw):
        last=recent[0]
        topics=set(last.get("topics") or [])
        for field in ("public_brief","public_extra"):
            if key:=last.get(field):
                topics.add(key.split(".")[0])
        if topics and topics <= _PLACES:
            if len(topics)>1:
                return Request("which_place")
            place=topics.pop()
            location=re.search(r"where|get there|कहाँ|कहां|किधर",raw)
            if location or place in {"pharmacy","canteen"}:
                return Request("place_followup",place)
            return Request("unknown_hours",place)
    if recent and re.fullmatch(r"(?:गाड़ी|कार|car) (?:कहाँ|कहां) (?:खड़ी कर|park कर) सकते हैं",raw):
        return Request("guide","parking")
    # A clipped fee question after directions is not an outpatient fee
    # lookup. Preserve the default for an unrelated first-turn enquiry.
    if (_COST.fullmatch(raw) or (recent and re.fullmatch(
            r"(?:(?:और|तो) )?(?:(?:उसका|इसका|उसकी|इसकी) )?(?:शुल्क|चार्ज|फीस) (?:कितना|कितनी|क्या) है",raw)
            and (recent[0].get("public_brief") or set(recent[0].get("topics") or []) & _PLACES))):
        last = recent[0] if recent else {}
        topics = set(last.get("topics") or [])
        for field in ("public_brief","public_extra"):
            if last.get(field):
                topics.add(last[field].split(".")[0])
        if topics != {"consultation_fee"} and not last.get("visit_focus"):
            return Request("price_scope","parking" if topics=={"parking"} else "")
    relative=re.fullmatch(r"(?:(?:please |can we )?(?:go|take me|move) back ([1-9][0-9]{0,3}) (?:questions|turns|steps)|([1-9][0-9]{0,3}) (?:सवाल|कदम) पीछे (?:जाओ|चलो|चलें))",raw)
    if relative:
        return Request("distance",relative[1] or relative[2])
    m = _GOTO.fullmatch(raw)
    if m:
        cue = m[1]
    else:
        m = re.fullmatch(r"(.+?) (?:पर वापस (?:चलें|चलो|चल|चले|जाओ|जाएँ|चलिये|चलिए)|pe wapas (?:chalo|jao))",raw)
        if not m:
            return None
        cue = m[1].removesuffix(" wali baat").removesuffix(" वाली बात").removesuffix(" की बात").removesuffix(" wale").replace("वाले सवाल","सवाल")
        if not _NUMBER.fullmatch(cue):
            cue=cue.removeprefix("पहले ").removeprefix("pehle ")
    if hit := _NUMBER.fullmatch(cue):
        num=hit[1] or hit[2]
        pos=(_ORD.index(num)+1 if num in _ORD else 1 if num in ("पहले","पहला","pehle")
             else 2 if not num[0].isdigit() else int(re.match(r"\d+",num)[0]))
        return Request("position",str(pos))
    if cue in ("previous topic","earlier topic","previous question","last topic","पिछले सवाल"):
        return Request("previous")
    cue=re.sub(r"^(?:earlier |original )?(?:(?:question|part|bit|topic) about )?(?:the )?", "",cue)
    key=_NAMES.get(cue.removesuffix(" question"))
    if key:
        return Request("subject",key)


def unclear_revisit(raw):
    # Known topics were resolved first. A new, ungrounded name in a
    # request to revisit something is not a directory instruction.
    return bool(re.fullmatch(
        r".{1,80} (?:(?:की बात|वाली बात) पर वापस(?: .{1,32})?|wali baat pe wapas(?: .{1,32})?)",raw))


def options(db,call):
    """Ordered positions include interruptions. A barrier ends access to earlier details."""
    return db.execute("""SELECT dialogue->'memory'->>'through',dialogue->'memory'->>'boundary',
        dialogue->>'playback',dialogue->'topics',dialogue->>'public_brief',
        dialogue->>'public_extra',dialogue->'decision'->>'workflow',
        dialogue->'decision'->>'workflow_after',dialogue->'checkpoint'
        FROM turns WHERE call_id=%s ORDER BY at DESC,turn_id DESC""",(call,))


def point(db,call,request):
    latest=None
    distance=int(request.topic) if request.action=="distance" else None
    for seq,boundary,play,topics,brief,extra,before,after,checkpoint in options(db,call):
        if boundary=="true":
            break
        if not seq or play in ("interrupted","suppressed","substituted"):
            continue
        keys=list(dict.fromkeys(t for t in [*(topics or []),*(s.split(".")[0] for s in (brief,extra) if s)] if t in _PUBLIC))
        if distance is not None:
            distance-=1
        if distance==0 or (request.action=="position" and seq==request.topic):
            return seq,keys,before or after,checkpoint
        if request.action=="subject" and request.topic in keys:
            return seq,[request.topic],None,None
        if request.action=="previous" and keys:
            if latest is None:
                latest=keys
            elif keys!=latest:
                return seq,keys,None,None
    return None


def preference(db,call,req,hi):
    """Only caller-stated hints, never a receipt or authorization."""
    import reception_memory as memory
    field,order=req.topic.split(".")
    subject={"myself":"self"}.get(req.replaces,req.replaces)
    seen=set()
    values=[]
    for (memo,) in db.execute("""SELECT dialogue->'memory' FROM turns WHERE call_id=%s
                    ORDER BY at DESC,turn_id DESC""",(call,)):
        if not memo or memo.get("boundary"):
            break
        subject=subject or memo.get("subject","unspecified")
        if subject=="ambiguous":
            break
        fact=memo.get("facts",{}).get(subject+"."+field)
        if not fact or fact.get("source")!="caller" or fact.get("turn") in seen:
            continue
        seen.add(fact["turn"])
        values.append(fact["value"] if fact["status"] in ("stated","corrected") else None)
    idx=-1 if order in ("originally","first") else 1 if order=="previously" else 0
    value=values[idx] if values and idx<len(values) else None
    dialogue_state.aside("preference",author="memory")
    dialogue_state.record(memory_query=True)
    if value not in memory.PERIODS and value not in memory.DAYS:
        return "किसके लिए और कौन सा समय?" if hi else "I don't have a clear preference for that. Which person and time did you mean?"
    if hi:
        labels=dict(zip([*memory.DAYS,*memory.PERIODS],"सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार सुबह दोपहर शाम".split()))
        return f"आपने {labels[value]} बताया था। यह आपकी पसंद थी, बुकिंग की पुष्टि नहीं।"
    if field=="period":
        dialogue_state.record(preference_subject=subject,expects="preference")
    label=value+"s" if value in memory.PERIODS else value.capitalize()
    return f"You mentioned {label} as a preference. That doesn't confirm an appointment."


def answer(db,turn,choice,language):
    req=choice.reference
    hi=language=="hi-IN"
    def say(en,hindi):
        return hindi if hi else en
    dialogue_state.record(exact_policy=True,reference=req.action)
    if req.action=="greet":
        dialogue_state.aside(mode="public",author="backend")
        dialogue_state.record(public_greeting=True,scope="public_only")
        return say("Hello! How can I help you?", "नमस्ते! मैं आपकी कैसे मदद करूँ?")
    if req.action=="preference":
        return preference(db,turn.call_id,req,hi)
    if req.action=="recap":
        found={}
        for seq,boundary,play,topics,brief,extra,_,_,_ in options(db,turn.call_id):
            if boundary=="true":
                break
            if not seq or play in ("interrupted","suppressed","substituted"):
                continue
            for topic in [*(topics or []),*(s.split(".")[0] for s in (brief,extra) if s)]:
                if topic in _PUBLIC:
                    found.setdefault(topic,seq)
        dialogue_state.aside("history",mode="clarify")
        if found:
            pairs=[(k.replace("_"," "),v) for k,v in list(found.items())[:4]]
            return say("We discussed "+", ".join(f"{k} on turn {v}" for k,v in pairs)+". Which part should we revisit?",
                       "हमने "+", ".join(f"{k} (सवाल {v})" for k,v in pairs)+" पर बात की थी। किस पर वापस चलें?")
        return say("We can go back to a question or an appointment detail. Which one?", "किस सवाल या जानकारी पर वापस चलें?")
    if req.action=="which_place":
        dialogue_state.record(mode="clarify")
        return say("Which of those places do you mean?", "आप इनमें से किस जगह की बात कर रहे हैं?")
    if req.action=="lift_access":
        dialogue_state.aside("lifts",mode="public",author="backend")
        return say("I can’t confirm wheelchair access to the lifts. Reception can check before you travel.",
                   "मैं लिफ्ट में व्हीलचेयर की सुविधा की पुष्टि नहीं कर सकती। आने से पहले रिसेप्शन से पूछ सकते हैं।")
    if req.action=="equipment":
        dialogue_state.aside("accessibility",mode="public",author="backend")
        return say(dialogue_tools.NO_INVENTORY+" Please ask at outpatient reception.",
                   "मेरे पास व्हीलचेयर की उपलब्धता की पक्की जानकारी नहीं है। रिसेप्शन से पूछ सकते हैं।")
    if req.action=="unknown_hours":
        dialogue_state.aside(req.topic,mode="public",author="backend")
        return say("I don’t have confirmed hours for that location. Staff can check for you.",
                   "मेरे पास उस जगह के खुलने और बंद होने का पक्का समय नहीं है। स्टाफ से पूछ सकते हैं।")
    if req.action=="parking_scope":
        if req.topic=="parking.external":
            dialogue_state.record(mode="clarify")
            return say("I only have parking information for this hospital. Is that where you’re heading?",
                       "मेरे पास सिर्फ इस अस्पताल की पार्किंग की जानकारी है। क्या आप यहाँ आ रहे हैं?")
        dialogue_state.aside("parking",mode="public",author="backend")
        return say("I can’t confirm accessible parking spaces. Staff can check that before your visit.",
                   "मेरे पास सुलभ पार्किंग की पक्की जानकारी नहीं है। आप आने से पहले स्टाफ से पूछ सकते हैं।")
    if req.action=="unverified_amenity":
        dialogue_state.aside(mode="public",author="backend")
        return say("I don’t have confirmed information about that shop. You can ask staff to check.",
                   "मेरे पास उस दुकान की पक्की जानकारी नहीं है। आप स्टाफ से पूछ सकते हैं।")
    if req.action=="alternative":
        dialogue_state.aside("canteen",mode="public",author="guide")
        facts=dialogue_tools.read(db,turn,language,["canteen"])
        return say("I can’t confirm a separate café. ", "अलग कैफ़े की पुष्टि नहीं कर सकती। ")+" ".join(facts)
    if req.action=="guide":
        dialogue_state.aside(req.topic,mode="public",author="guide")
        return " ".join(dialogue_tools.read(db,turn,language,[req.topic]))
    if req.action=="forget":
        dialogue_state.record(mode="reset",draft_ended=True)
        return say("Let's start again. How can I help?", "फिर से शुरू करते हैं। कैसे मदद करूँ?")
    if req.action=="price_scope":
        dialogue_state.aside(req.topic or "fees",mode="clarify")
        if req.topic=="parking":
            return say("I don't have a verified parking rate. You can ask me to connect you to reception.",
                       "मेरे पास पार्किंग शुल्क की पक्की जानकारी नहीं है। चाहें तो स्टाफ से बात करने के लिए कहें।")
        return say("Which service do you mean? Charges can differ.","किस सेवा का शुल्क जानना चाहते हैं?")
    selected=point(db,turn.call_id,req)
    if selected and turn.interrupted and int(selected[0])==choice.version:
        selected=None
    if selected:
        seq,keys,field,draft=selected
        dialogue_state.record(revisited=int(seq))
        if keys:
            dialogue_state.aside(*keys[:3],mode="public",author="guide")
            return " ".join(dialogue_tools.read(db,turn,language,keys[:3],scoped=True))
        if draft:
            return reopen(db,turn,choice,draft,hi)
        if field in ("phone","confirm_phone","dob","new_dob","name","confirm_name","code","who"):
            dialogue_state.aside("verification",mode="clarify")
            return say("That was patient verification. Which detail would you like to correct?",
                       "वह मरीज़ की पहचान की पुष्टि थी। कौन सी जानकारी बदलनी है?")
        if field in ("move","cancel"):
            dialogue_state.aside("appointment",mode="clarify")
            return say("We were discussing a change to your visit. What would you like to change?",
                       "हम अपॉइंटमेंट में बदलाव की बात कर रहे थे। क्या बदलना है?")
    dialogue_state.aside("history",mode="clarify")
    return say("Which part should we revisit? You can name the topic or the appointment detail.",
               "किस बात पर वापस चलें? विषय या अपॉइंटमेंट की जानकारी बता सकते हैं।")


def checkpoint(db,call):
    """Bind only an open synthetic/HIS slot to this call's current patient. No proof or patient ID is stored."""
    from control import gate
    row=db.execute("""SELECT s.his_id,c.his_patient FROM calls c JOIN slots s
        ON s.clinic=c.clinic AND s.starts=c.offered WHERE c.id=%s AND c.his_patient IS NOT NULL
        AND s.his_id IS NOT NULL AND c.next_visit IS NULL AND NOT c.identity_disputed""",(call,)).fetchone()
    if row:
        dialogue_state.record(checkpoint={"slot":row[0],"bound":gate.digest(call,"revisit",row[1],row[0])})


def reopen(db,turn,choice,draft,hi):
    from control import gate
    import steps,waitlist,main
    call=turn.call_id
    dialogue_state.aside("appointment",mode="clarify")
    unavailable=("पुराना समय फिर से जाँचना होगा। कौन सी तारीख चाहिए?" if hi else
                 "I can't restore that option. Which date should I check again?")
    if (choice.stage not in (None,"done") or not choice.offered or main.stale_session(db,call)
            or waitlist.unsettled(db,call) or db.execute("SELECT 1 FROM open_writes WHERE call_id=%s",(call,)).fetchone()):
        return unavailable
    row=db.execute("""SELECT c.his_patient,s.clinic,s.starts FROM calls c CROSS JOIN slots s
        WHERE c.id=%s AND c.his_patient IS NOT NULL AND NOT c.identity_disputed AND c.next_visit IS NULL
        AND s.his_id=%s AND c.offered=%s AND c.offer_expires_at>clock_timestamp()""",
        (call,draft["slot"],choice.offered)).fetchone()
    if not row or gate.digest(call,"revisit",row[0],draft["slot"])!=draft["bound"]:
        return unavailable
    _,clinic,at=row
    db.execute("""UPDATE calls SET offered=NULL,slot_choices=NULL,wants_day=NULL,offer_expires_at=NULL
               WHERE id=%s""",(call,))
    if at not in waitlist.to_offer(db,call,clinic,at.date(),"any",400):
        return unavailable
    if not waitlist.claim(call,clinic,at):
        return unavailable
    db.execute("""UPDATE calls SET doctor_choice='named',preferred_date=%s,period='any',wanted_time=NULL
                   WHERE id=%s""",(at.date(),call))
    dialogue_state.record(mode="workflow",orchestrator="recheck_proposal")
    return steps.describe_offer(db,call,clinic,[at],want=(at.time(),"at"))
