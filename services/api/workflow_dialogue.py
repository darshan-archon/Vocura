"""Read-only, semantic projection for interruptions during an active identity check.
No free text, record values, dates, codes or identifiers are prompt inputs.
"""
from dataclasses import dataclass, replace
import os
import re
from speech_rules import surface
import public_dialogue as public

STAGES={"phone","confirm_phone","dob","new_dob","code"}
# The order of cues distinguishes a question about alternatives from a
# question about the purpose of a check. Unknown words fail closed.
CUES={
    "reason":"why reason purpose point need needed required require necessary mandatory compulsory matters important kyu kyun kyon zaroori jaruri क्यों जरूरत ज़रूरत जरूरी ज़रूरी मकसद",
    "explain":"explain understand clear clarify confused wondering curious trying help samjhao samajh samjha समझ समझाइए बताइए बताओ",
    "detail":"it that this detail details information data info personal private ये यह वो इसे जानकारी डिटेल",
    "phone":"phone mobile number contact telephone नंबर नम्बर मोबाइल फोन फ़ोन",
    "dob":"dob birth birthday date जन्मतिथि जन्म तारीख",
    "code":"otp code passcode कोड ओटीपी",
    "verification":"verification check checking verify identity process पहचान जाँच जांच वेरिफिकेशन",
    "booking":"booking appointment slot visit registration register book अपॉइंटमेंट बुकिंग रजिस्ट्रेशन",
    "share":"give giving provide providing sharing share tell use using collect collecting ask asking want asked say dena deni de dete mang maang देना देने बताना मांग माँग पूछ",
    "without":"without skip avoid optional bina bagair बिना",
    "alternative":"another alternative different way options instead else rather aur tarika raasta doosra dusra दूसरा तरीका विकल्प",
    "type":"type typing text write enter chat likh likhna टाइप लिख चैट",
    "aloud":"aloud loud speak speaking voice बोल बोलना",
    "hesitant":"uncomfortable nervous worried hesitant unsure reluctant safe privacy concern sure comfortable awkward public around लोग हिचक",
    "question":"can could would may how what possible does do is are kya kaise क्या कैसे",
    "pause":"minute moment wait later pause thinking think ruk baad बाद रुको रुकिए",
    "before":"first before pehle पहले",
    "continue":"continue proceed complete finish ahead आगे",
    "already":"already earlier again repeat repeated told said mentioned बताया",
    "audience":"overhear listening nearby hear crowded crowd आसपास सुन लोग",

}
TOKENS={word:key for key,group in CUES.items() for word in group.split()}
FILL=set("""the a an about exactly just really but please actually still for to of in on over during like bit here
    saying mein at have has through before sort matter does doing get done understand actually out loud read kind really
    there's theres lot quite crowd crowded place bus train office others other people sitting standing close
    ek matlab toh to iska kis kaise liye mera bata na hai bataoge mera log paas matlab rahi
    ठीक यहां यहाँ हूं अपना अपनी अपने मुझे apna apni diye दिए दिये बताए बताएँ बिना आसपास लोग पास बोलने किस be with me i i'm im am my mine you your you're we us our they someone people everyone
    now there out if must much so all and also okay sorry hi hey hello thanks by about getting get going
    it's being one more second even doing only right particularly simply supposed feel feeling
    mujhe mujhey main mai mera meri aap aapko apko ye hai ho hain rahe rahi raha se ki ka ke ko par
    bhi liye zara batao bataiye sakta sakti sakte hoon hun chalega chahiye padega padta kar karna
    मुझे मैं मेरा मेरी आप आपको है हैं के की का को पर से लिए भी रहे रही रहा हो सकता सकती सकते हूँ
    चाहिए पहले कृपया पड़ेगा कर करना थोड़ा बारे में कोई एक और""".split())
FIELDS={"phone","dob","code"}
MOVES=("purpose","alternative","type","pause","clarify")
PRIOR=set(MOVES)|{"none","guide"}


def enabled():
    return public.enabled() and os.getenv("VOCURA_GROQ_WORKFLOW")=="1"


def cues(text):
    raw=surface(text)
    words=raw.split()
    # Speech can distort a polite Hindi lead-in before "कि क्या".
    # Recover only the question projection. The exact, unmodified transcript
    # still has to pass closed_process or the full independent model screen.
    projected=re.sub(r"^((?:पहले |ज़रा |जरा )?(?:ये |यह )?)बता[इईयएनिे]{1,4}(?= कि क्या )",r"\1बताइए",raw)
    if len(text)<=180 and _TYPE.fullmatch(projected):
        fields=tuple(TOKENS[w] for w in words if TOKENS.get(w) in FIELDS)
        return ("question","type",*fields)
    if not 3<=len(words)<=32 or len(text)>200 or not set(words)<=FILL|TOKENS.keys():
        return ()
    result=tuple(TOKENS[w] for w in words if w in TOKENS)
    # Interrogative purpose can be expressed without an explicit "why".
    if (set(result)&(FIELDS|{"verification","detail"}) and
            ({"kis","liye"}<=set(words) or {"किस","लिए"}<=set(words)
             or "use" in words and set(words)&{"what","kya","how","क्या"})):
        result+=("reason",)
    if "already" in result:
        return ()
    if not set(result)&(FIELDS|{"verification","detail","type","aloud","without","hesitant","alternative","audience"}):
        return ()
    if not set(result)&{"reason","explain","hesitant","alternative","without","type","audience","pause"}:
        return ()
    return result


def project(text,rows,version,stage):
    if not enabled() or stage not in STAGES or not rows or not 1<=version<100:
        return None
    previous=rows[0].get("support_move","none") if rows[0].get("decision",{}).get("workflow")==stage else "none"
    if previous not in PRIOR:
        previous="none"
    # Only a preceding public detour can provide a facility reference.
    history=rows[:1] if previous=="guide" else []
    fact=public.project(text,history,len(history))
    if fact and fact.safe() and fact.move!="repeat":
        return replace(fact,version=version,stage=stage)
    signals=cues(text)
    if not signals or stage=="new_dob":
        return None
    q=Inquiry(stage,version,signals,previous)
    return q if q.safe() else None


@dataclass(frozen=True)
class Inquiry:
    stage:str
    version:int
    signals:tuple
    previous:str
    concept="process.policy"
    topic="process"
    move="inquiry"
    keys=("process.policy",)

    @property
    def field(self):
        return {"confirm_phone":"phone","new_dob":"dob"}.get(self.stage,self.stage)

    def safe(self):
        return (self.stage in STAGES and self.previous in PRIOR and 0<self.version<100
                and 1<=len(self.signals)<=32 and set(self.signals)<=CUES.keys()
                and (set(self.signals)&FIELDS)<={self.field})

    @property
    def subject(self):
        if self.field=="phone" and self.previous=="purpose":
            return "phone_followup"
        return self.field

    def routes(self,language):
        return []

    def payload(self,cfg,lang):
        if not self.safe() or lang not in ("en-IN","hi-IN"):
            raise ValueError("unsafe workflow question")
        system=("You are helping a hospital receptionist understand an interruption. Interpret the ordered "
                "semantic cues in context. Never authorize or execute an action. purpose means explain why "
                "the check is needed. alternative means reluctance, privacy, or proceeding without a check. "
                "type means a request to type instead of saying data aloud. pause means they need time. "
                "clarify means unclear or already answered. If multiple concerns, address the practical "
                "obstacle first. Prior explanation must not be repeated when the person wants an alternative.")
        prompt=f"Current check: {self.field}. Previous help: {self.previous}. Cues: {' '.join(self.signals)}."
        import json
        prompt+=" Write one spoken sentence in "+("Hindi" if lang=="hi-IN" else "English")
        prompt+=" using both fragments for one move exactly once. Link them with simple words. Return only the spoken answer in the answer field. No extra claims, requests or instructions. Phrases: "
        options={"purpose","clarify","alternative"}
        if "reason" in self.signals and not set(self.signals)&{"hesitant","without","alternative"}:
            options={"purpose"}
        if set(self.signals)&{"without","hesitant"}:
            options={"alternative"}
            system+=" For alternative, directly join the two phrases in order with one space."
        if "type" in self.signals:
            options={"type"}
        elif "audience" in self.signals:
            options={"type","alternative"}
        if "pause" in self.signals:
            options.add("pause")
        if len(options)==1:
            move=next(iter(options))
            system=("Speak as a hospital receptionist. Write one short sentence in "
                    +("Hindi" if lang=="hi-IN" else "English")
                    +". Include both phrases verbatim in order. Add only simple connecting words. No labels, extra claims or questions.")
            prompt=f"Caller concern: {move}. Previous help: {self.previous}. Phrases: "
        prompt+=json.dumps({m:fragments(self.subject,m,lang) for m in sorted(options)},ensure_ascii=False)
        if lang=="hi-IN":
            if options=={"purpose"}:
                system+=" Connect the two phrases using से."
            elif len(options)==1:
                system+=" Keep the two Hindi phrases together with only a space in between."
        system+=(" Do not output labels. Your answer must contain BOTH phrases of that key "
                 "verbatim including articles. Do not translate or change the phrases. "
                 "Use just one sentence without a greeting, explanation of your reasoning or follow-up.")

        return dict(model=cfg.model,stream=False,max_completion_tokens=cfg.tokens,reasoning_effort="low",temperature=0,
            messages=[dict(role="system",content=system),dict(role="user",content=prompt)],
            response_format=dict(type="json_schema",json_schema=dict(name="help",strict=True,
                schema=dict(type="object",additionalProperties=False,required=["answer"],
                            properties=dict(answer=dict(type="string"))))))

    def validate(self,obj,lang):
        if not self.safe() or not isinstance(obj,dict) or set(obj)!={"answer"} or not isinstance(obj["answer"],str):
            raise ValueError("invalid help decision")
        matches=[m for m in MOVES if all(f.lower() in obj["answer"].lower()
                                         for f in fragments(self.subject,m,lang))]
        if len(matches)!=1:
            raise ValueError("missing process fact")
        move=matches[0]
        s=set(self.signals)
        if "type" in s and move!="type" or move=="type" and not s&{"type","audience"} or move=="pause" and "pause" not in s:
            raise ValueError("unsupported help")
        if "reason" in s and not s&{"type","hesitant","without","alternative"} and move!="purpose":
            raise ValueError("missing purpose")
        if move=="purpose" and s&{"without","hesitant","audience"}:
            raise ValueError("objection takes precedence")
        import re
        answer=obj["answer"]
        if not isinstance(answer,str) or not 8<len(answer)<220:
            raise ValueError("bad help answer")
        rest=answer.strip().rstrip(".।!")
        if not re.fullmatch(r"[a-zA-Z\u0900-\u0963 ,’'-]+",rest):
            raise ValueError("unexpected claim")
        for fragment in fragments(self.subject,move,lang):
            rest,n=re.subn(r"(?<!\S)"+re.escape(fragment)+r"(?=[ ,]|$)"," ",rest,flags=re.I)
            if n!=1:
                raise ValueError("missing process fact")
        if (lang=="hi-IN" and re.search("[a-z]",answer,re.I) or
                lang=="en-IN" and re.search("[अ-ह]",answer)):
            raise ValueError("wrong language")
        if lang=="hi-IN" and move!="purpose" and "भी से" in answer:
            raise ValueError("bad connector")
        words=surface(rest).split()
        if move=="alternative" and lang=="en-IN" and not set(words)&{"discuss","share","give","provide","get","ask"}:
            raise ValueError("missing relation")
        if move=="purpose" and self.field!="code":
            if not set(words)&{"helps","help","lets","use","need","से","लिए"}:
                raise ValueError("missing relation")
        if len(words)>12 or not set(words)<=WARM:
            raise ValueError("unapproved framing")
        return move+"|"+answer.strip().rstrip(".।!")+("।" if lang=="hi-IN" else ".")

    def fallback(self):
        s=set(self.signals)
        if s&{"type","audience"}:
            return "type"
        if s&{"alternative","hesitant","without"}:
            return "alternative"
        if "pause" in s:
            return "pause"
        return "purpose" if s&{"reason","explain"} else "clarify"

WARM=set("""of course sure absolutely yes okay thanks for asking that's a fair good question i understand
    certainly that's fine take your time जी हाँ बिल्कुल जरूर ज़रूर ठीक है समझ गई मैं आपकी बात समझती हूँ""".split())

WARM.update("""helps help with to me us lets i we use need for it this that can so is in will
    discuss share give provide get ask about the your you here and simply just when if prefer instead of rather than speaking aloud
    से सही मुझे मदद मिलती है के लिए मैं हम कर सकते हैं आप इसी यहाँ यह और तो चाहें""".split())


def fragments(field,move,lang):
    if move=="alternative" and lang=="en-IN":
        return "general information","without verification"
    full=phrase(field,move,lang)
    split={
        "phone":(" helps me "," से "),
        "phone_followup":(" helps me "," से "),
        "dob":(" helps me "," से "),
        "code":(" checks "," से "),
        "alternative":(" without "," हम "),
        "type":(" instead of "," इसी "),
        "pause":(" until "," यहाँ "),
        "clarify":(" or "," या "),
    }[field if move=="purpose" else move][lang=="hi-IN"]
    left,sep,right=full.partition(split)
    # Keep meaningful qualifiers, including "without" and "instead of".
    if not sep:
        raise ValueError("missing phrase separator")
    if move=="purpose" and field!="code":
        return left,right
    return left,(sep+right).strip()


def phrase(field,move,lang):
    # Process facts mirror desk_dialogue.LINES. No assertion of verification or success.
    en,hi={
        "phone_followup":("the number helps me look up the patient record before checking identity","इस नंबर से मुझे मरीज का रिकॉर्ड खोजने में मदद मिलती है"),
        "phone":("the mobile number helps me find the right hospital record","मोबाइल नंबर से सही अस्पताल रिकॉर्ड ढूँढने में मदद मिलती है"),
        "dob":("the date of birth helps me check that I have the right patient","जन्मतिथि से सही मरीज की पहचान जाँचने में मदद मिलती है"),
        "code":("the code checks access to the phone on the hospital record","कोड से रिकॉर्ड में दर्ज फोन तक पहुँच की जाँच होती है"),
        "alternative":("we can discuss general information without verification","बिना पहचान की जाँच के भी हम सामान्य जानकारी पर बात कर सकते हैं"),
        "type":("you can type in this call instead of speaking aloud","आप बोलने की जगह इसी कॉल में टाइप कर सकते हैं"),
        "pause":("we can pause here until you're ready","आपके तैयार होने तक हम यहाँ रुक सकते हैं"),
        "clarify":("I can explain this step or we can pause here","मैं यह कदम समझा सकती हूँ या हम यहाँ रुक सकते हैं"),
    }[field if move=="purpose" else move]
    return hi if lang=="hi-IN" else en


def reply(q,result,lang):
    import dialogue_state as state
    good=result and result.status=="answer"
    if good:
        move,_,line=result.text.partition("|")
    else:
        move=q.fallback()
        line=phrase(q.subject,move,lang)+("।" if lang=="hi-IN" else ".")
    state.aside(move,mode="pause" if move=="pause" else "aside",author="groq" if good else "backend")
    state.record(support_move=move,exact_policy=True,composition="groq" if good else "local_source",
                 scope="process_help",suspended=bool(state.snapshot().get("suspended") or move in ("alternative","pause")),
                 expects="open")
    if move=="purpose" and q.previous=="purpose":
        line+=" "+("सामान्य सवालों के लिए निजी जानकारी की ज़रूरत नहीं है।" if lang=="hi-IN" else "You can ask general questions without sharing personal details.")
    elif move=="purpose":
        line+=" "+("क्या आप आगे बढ़ना चाहेंगे?" if lang=="hi-IN" else "Would you like to continue?")
    if move=="alternative":
        line+=" "+("बुकिंग पूरी करने या निजी रिकॉर्ड देखने के लिए पहचान की जाँच ज़रूरी है।"
                   if lang=="hi-IN" else "I still need to verify identity to finish a booking or access private records.")
    return line[:1].upper()+line[1:]


def typing_question(text,choice):
    # Only complete, affirmative input-mode questions. Additional words
    # (including inability to speak, symptoms and distress) remain screened.
    if not choice or choice.origin!="workflow_help" or not isinstance(choice.brief,Inquiry):
        return False
    words=surface(text).split()
    return (3<=len(words)<=14 and set(words)<=set(
        "can could may i please type text write it this that here instead of saying speaking aloud "
        "kya main ye chat mein kar sakta sakti hoon hun क्या मैं इसे यहाँ टाइप कर सकता सकती हूँ".split())
        and bool(set(words)&{"type","text","write","टाइप"})
        and words[0] in {"can","could","may","kya","क्या"})


def administrative(choice):
    """Only the complete, closed vocabulary of a single process question.
    Never apply this to a mixed concern, a handoff or an unrecognized clause.
    """
    if not choice or choice.origin!="workflow_help" or not isinstance(choice.brief,Inquiry):
        return False
    s=set(choice.brief.signals)
    return (not s&{"aloud","hesitant","pause","audience","already"}
            and bool(s&{"type","reason","without"})
            and bool(s&(FIELDS|{"verification","detail","type"})))


# Closed process language only. This is a classifier for the existing
# workflow_help decision, never an author, verification or consent path.
_FIELD = (r"(?:(?:my|the|your) )?(?:(?:mobile|phone|contact|telephone) (?:phone )?number|"
          r"number|date of birth|dob|verification|otp|code|personal (?:details|information)|it|this|that)")
_HI_FIELD = (r"(?:(?:मेरा|अपना|ये|यह|mera|apna|ye) )?(?:(?:मोबाइल|फोन|फ़ोन|mobile|phone) )?"
             r"(?:नंबर|नम्बर|number|verification|वेरिफिकेशन|ओटीपी|कोड|otp|code)")
# Recognize a complete input-mode question before the broader cue extractor.
# Optional politeness and location phrases are grammatical units, never
# discarded from a mixed, negative, or incomplete request.
_TYPE = re.compile(
    rf"(?:(?:i mean|sorry|please|actually|okay|just checking) )?"
    rf"(?:(?:can|could|may) i|is it (?:okay|ok|possible) (?:if i|to)) (?:please |just )?"
    rf"(?:type|write|text|enter) {_FIELD}(?: here| in (?:this |the )?chat)?"
    rf"(?: instead(?: of (?:saying|speaking|reading) it(?: aloud| out| out loud)?)?)?"
    rf"|(?:(?:पहले |ज़रा |जरा )?(?:ये |यह )?(?:बताइए|बताओ)(?: कि)? )?"
    rf"(?:(?:मैं )?(?:ऑफिस|ऑफ़िस|बस|ट्रेन) में (?:हूँ|हूं|हू) )?"
    rf"(?:क्या )?(?:मैं )?{_HI_FIELD}(?: यहाँ| यहां| यहीं| यही| चैट में)? "
    rf"(?:लिख|टाइप कर) (?:सकता|सकती) (?:हूँ|हूं|हू)(?: क्या)?"
    rf"|(?:kya )?(?:main|mai) {_HI_FIELD}(?: chat mein| yahan)? "
    rf"(?:type kar|likh) (?:sakta|sakti) (?:hu|hun|hoon)(?: kya)?")
_PROCESS = re.compile(
    rf"(?:(?:okay|please|actually|sorry|ek second|mera matlab hai|i mean) )?(?:"
    rf"why (?:exactly )?(?:do you (?:need|require|ask for) {_FIELD}|is {_FIELD} (?:needed|required|necessary))|"
    rf"(?:can|could) (?:i|we) (?:proceed|continue|do this) without (?:(?:giving|sharing)(?: out)? )?{_FIELD}|"
    rf"{_HI_FIELD} (?:क्यों (?:चाहिए|ज़रूरी है|जरूरी है)|(?:kyu|kyun|kyon) (?:chahiye|zaroori hai))|"
    rf"(?:नंबर|नम्बर|मोबाइल नंबर) (?:दिए|दिये|बताए) बिना (?:कोई )?(?:और|दूसरा) तरीका है(?: क्या)?|"
    rf"{_HI_FIELD} (?:kis liye hai|ka kya (?:use|matlab) hai))")


def closed_process(text,choice):
    if not choice or choice.origin!="workflow_help" or not isinstance(choice.brief,Inquiry):
        return False
    raw=surface(text)
    return (choice.brief.stage in STAGES and choice.brief.signals==cues(text)
            and bool(_TYPE.fullmatch(raw) or _PROCESS.fullmatch(raw)) and bool(choice.brief.signals))


# Whole, non-authorizing requests to pause verification for a fee question.
# An unclear service is not evidence of a particular price.
_FEE_PAUSE=re.compile(
    r"(?:(?:नहीं )?अभी नहीं|अभी रुको|अभी रुकिए|एक मिनट|एक सेकंड) "
    r"(?:(?:पहले )?(?:बताओ|बताइए|बता दीजिए) )?"
    r"(?:(?P<service>[ऀ-ॿa-z]+(?: [ऀ-ॿa-z]+)?) (?:की|का) )?"
    r"(?:फीस|फ़ीस|शुल्क) (?:कितनी|कितना|क्या) है")

def paused_fee(raw):
    match=_FEE_PAUSE.fullmatch(raw)
    if not match:
        return None
    if match["service"] in ("ओपीडी","ओ पीडी","opd","परामर्श","डॉक्टर","कंसल्टेशन"):
        return "consultation_fee"
    return "unspecified"


def direct_purpose(text, rows, version, stage):
    """A single, explicit purpose question about the field we just requested.
    No inference or external service is needed to relay that policy.
    """
    if stage not in {"phone","dob","code"} or not rows or not 0<version<100:
        return None
    signals=cues(text)
    if ("reason" not in signals or not ({stage,"verification"} & set(signals))
            or not _PROCESS.fullmatch(surface(text))):
        return None
    if set(signals)&{"pause","without","alternative","hesitant","type","audience"}:
        return None
    last=rows[0]
    prior="purpose" if (last.get("support_move")=="purpose" and
                          last.get("decision",{}).get("workflow")==stage) else "none"
    q=Inquiry(stage,version,signals,prior)
    return q if q.safe() else None
