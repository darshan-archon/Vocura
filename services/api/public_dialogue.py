"""Small public dialogue projection. No caller strings or arbitrary database values leave the API."""
from dataclasses import dataclass, replace
import os
import re

import model_router as router
from speech_rules import surface


def enabled():
    return os.getenv("VOCURA_GROQ_DIALOGUE") == "1"


# Immutable noun phrases and qualifiers. Their source passage must match the
# exact reviewed edition on both planning and commit passes.
FACTS = {
    "facilities.location": (("toilets and drinking water","on the ground floor beside the main lobby waiting area"),
                            ("शौचालय और पीने का पानी","भूतल पर मुख्य लॉबी के प्रतीक्षा क्षेत्र के पास")),
    "department_eye.hours": (("the eye clinic desk","Monday to Friday from 9 a.m. to 5 p.m."),
                             ("नेत्र क्लिनिक का डेस्क","सोमवार से शुक्रवार सुबह नौ से शाम पाँच बजे तक")),
    "department_general.hours": (("the general medicine desk","Monday to Friday from 9 a.m. to 5 p.m."),
                                 ("जनरल मेडिसिन का डेस्क","सोमवार से शुक्रवार सुबह नौ से शाम पाँच बजे तक")),
    "canteen.location": (("the canteen","on the ground floor of Block C"),("कैंटीन","ब्लॉक सी के भूतल पर")),
    "pharmacy.location": (("the pharmacy","on the ground floor beside the billing counter"),
                          ("फार्मेसी","भूतल पर बिलिंग काउंटर के पास")),
    "canteen.hours": (("the canteen","from 7 a.m. to 9 p.m."),("कैंटीन","सुबह सात से रात नौ बजे तक")),
    "pharmacy.hours": (("the pharmacy","from 8 a.m. to 10 p.m."),("फार्मेसी","सुबह आठ से रात दस बजे तक")),
    "parking.location": (("visitor parking","outside the main lobby"),("विज़िटर पार्किंग","मुख्य लॉबी के बाहर")),
    "lifts.location": (("the lifts","beside the main lobby in every block"),("लिफ्ट","हर ब्लॉक में मुख्य लॉबी के पास")),
    "payment_methods.policy": (("the billing counter","cash, debit and credit cards, and UPI"),
                               ("बिलिंग काउंटर","नकद, डेबिट और क्रेडिट कार्ड और यूपीआई")),
    "consultation_fee.policy": (("the outpatient consultation","500 rupees, payable at billing after the visit"),
                                ("ओपीडी परामर्श शुल्क","500 रुपये है, जो मुलाकात के बाद बिलिंग काउंटर पर देना होता है")),
}
NOUN = {
    "facilities":"toilet toilets restroom restrooms washroom washrooms water पानी शौचालय paani pani",
    "department_eye":"eye ophthalmology नेत्र",
    "department_general":"general जनरल",
    "pharmacy":"pharmacy chemist फार्मेसी",
    "canteen":"cafeteria canteen कैंटीन",
    "lifts":"lift lifts elevator elevators लिफ्ट",
    "parking":"parking पार्किंग",
    "payment_methods":"upi cards card cash payment भुगतान यूपीआई नकद कार्ड",
    "consultation_fee":"fee fees charge शुल्क फीस",
}
WHERE=set("where find reach location floor block kahan kahaan kidhar कहाँ कहां किधर मंज़िल मंजिल".split())
WHEN=set("when hours timings timing open close closes opens until late kab baje khulta khulti band कब समय बजे खुलता खुलती बंद".split())
REPAIR=set("actually sorry meant instead matlab nahi मेरा मतलब नहीं बल्कि माफ़ कीजिए".split())
REPEAT=set("again repeat simpler phir dobara फिर दोबारा दोहराइए".split())
LINK=set("""a an the is it at in of to for and on that this about by there i me you we please can could do does
    would tell remind get how what which way what’s what's its hospital your visitor visitors go from ground
    take pay with accept accepted methods consultation outpatient cost much rupees just looking for
    oh thanks thank okay ok fine so well alright right now same place also then one more question time stay till
    still mind give directions are those they them their exactly say did may use explain
    theek achha accha acha ji hai hain kya kitne kitni ka ke ki ye yeh woh wo uska uski wahan par pe se aur tak
    mujhe batao bataiye zara hai hoti hota khuli khula wala wali toh jana milegi milega
    ठीक अच्छा जी है हैं क्या कितने कितनी का के की ये यह वह उसका उसकी वहाँ पर से और तक मुझे बताओ बताइए ज़रा
    होती होता खुली खुला वाला वाली तो जाना मिलेगी मिलेगा कृपया किस कहाँ अस्पताल में भी कैसे रास्ता""".split())
# Conversational framing has no authority to alter the facts. Keep the
# complete-turn boundary. Unknown symptoms, identifiers and negations fail it.
LINK |= set("""hi hey hello hiya excuse please actually grab bite there after or earlier later than
    sorry minute ek mera tha thi mujhe wo वो मुझे दवा लेने के लिए वही पूछ रहा हूँ
    entrance hall lobby मंज़िल तल बताना फिर floor जाना होगा""".split())
WHERE.update("point towards direct where's directions locate located ढूँढूँ kidhar कहां रास्ता".split())
WHEN.update("समय opening closing shut shuts till timings hours schedule कितना कितने बंद खुलने खुलता khulegi khule khulne khul band".split())
LINK.update("""i'm we're trying looking point direct show lead way head towards nearest need want some
    drinking refill bottle wash room park car coming able grab something eat snack hungry food buy pick up medicines
    get getting there does around here inside building counter desk clinic department medicine
    days weekday weekdays during afternoon morning evening night early last first stays closes opened
    both along plus as well another also about instead other back previous earlier then
    chahiye chahie peene pine kaunsa kaun kis tak khulti hota hoga mil milega milegi rakh sakta sakti hoon hun
    time timing bata dena bataoge please aur bhi iska uski iska uske saath jaana chahta chahti
    चाहिए पीने पानी मिल सकता सकती मिलेगी पड़ता जाना बताएँ बताएं बताइये बताना बताओ बता दीजिए
    कर सकते सकती क्लिनिक मेडिसिन डेस्क विभाग किस दिन खुला बंद खुलने होने कितनी तक उसका इसकी और भी साथ
    पहले वाला वापस बारे लोकेशन टाइम समय एक बार""".split())
WORDS=LINK|WHERE|WHEN|REPAIR|REPEAT|set(" ".join(NOUN.values()).split())


def staff_question(text):
    # A question about the need for a transfer is not consent to connect.
    # Positive requests, unresolved handoffs and unknown clauses stay local.
    raw=surface(text)
    match=re.fullmatch(r"(.+) why (?:would|do) i need (?:a )?(?:staff|human|receptionist)(?: for (?:this|that))?",raw)
    return match[1] if match else None


PICKUP = re.compile(r"(?:(?:मुझे|हमें) (?:दवा|दवाई|दवाइयाँ) (?:लेनी|लेने|खरीदनी) (?:है|हैं) |(?:i need to |i want to )?pick up (?:my )?medicines? )(?:pharmacy|फार्मेसी|फ़ार्मेसी|केमिस्ट) (?:कहाँ|कहां|kidhar|kahan) (?:है|hai)")
PARK = re.compile(r"(?:(?:hospital|हॉस्पिटल|अस्पताल) (?:में|mein) )?(?:parking|पार्किंग) (?:available|अवेलेबल|उपलब्ध) (?:है|hai)(?: क्या| kya)?")


# A closed grammar for a *single* public directory lookup. Match on the
# original surface, never on a leftover fragment from a longer sentence.
AMENITIES = {
    "pharmacy": "pharmacy|फार्मेसी|फ़ार्मेसी|फ़ॉार्मेसी|फॉार्मेसी|फ़ॉर्मेसी|फॉर्मेसी|दवा की दुकान|दवाई की दुकान|दवाइयों की दुकान|medical store|मेडिकल स्टोर|dawa ki dukan",
    "canteen": "canteen|cafeteria|कैंटीन|कैटीन|कैं्टीन|कैफेटेरिया|कैन्टीन",
    "parking": "parking|parking lot|car park|पार्किंग|गाड़ी की पार्किंग|visitor parking|विज़िटर पार्किंग|विजिटर पार्किंग",
    "facilities": "toilet|toilets|restroom|restrooms|bathroom|bathrooms|washroom|washrooms|drinking water|टॉयलेट|बाथरूम|शौचालय|पीने का पानी",
    "lifts": "lift|lifts|elevator|elevators|लिफ्ट|लिफ़्ट",
    "accessibility": "wheelchair ramp|wheelchair accessible entrance|step free entrance",

}
_PLACES={alias:key for key,values in AMENITIES.items() for alias in values.split("|")}
_FIND=re.compile(r"(?:(?:अस्पताल|हॉस्पिटल|hospital) (?:में|mein|me) )?(.+?) "
                 r"(?:(?:कहाँ|कहां|kahan|kahaan|kidhar|किधर)(?: पर)? (?:होता |होती |स्थित |आती |आता )?(?:है|हैं|hai|hain|मिलेगी|मिलेगा|होगी)|"
                 r"(?:(?:का रास्ता|की लोकेशन) (?:कहाँ|कहां|किधर) है|(?:तक )?(?:कैसे|किधर) (?:जाऊँ|जाएं|जाएँ|जाऊं|पहुंचें|पहुँचें))|"
                 r"(?:कहाँ|कहां|किधर|कैसे)(?: से)? (?:पहुँच|पहुंच) (?:सकती|सकता|सकते) (?:है|हैं|हूँ|हूं)|"
                 r"(?:की|का) (?:location|लोकेशन|स्थिति)(?: की)? जानकारी (?:लेने|पाने) के लिए किसकी मदद मिलेगी|"
                 r"(?:की|ka|ki) (?:location|लोकेशन) (?:क्या है|कहाँ है|kya hai|batao|बताइए|बताओ))")
_HOURS=re.compile(r"(.+?) (?:(?:का समय )?(?:कब|कितने बजे|कितने समय में|कितनी देर में|कब तक|कितने बजे तक|kab|kitne baje|kab tak) "
                  r"(?:(?:बंद|खुली|खुला|open|close|band|khuli|ओपन|क्लोज) )?"
                  r"(?:होती|होता|खुलती|खुलता|रहती|रहता|hoti|hota|rehti|khulti|khulta) (?:है|hai)|"
                  r"(?:के|की) (?:खुलने|खुले रहने|खुले करने|खुलने और बंद होने) (?:की अवधि|का समय) (?:क्या|कितनी|कितना) है|"
                  r"(?:की|के|ka|ki|ke) (?:timings?|टाइमिंग|टाइमिंग्स|opening hours|ओपनिंग आवर्स) (?:क्या|kya|बताइए|बताओ|batao)(?: है| हैं| hai| hain)?)")
_PRICE=re.compile(r"(.+?) (?:का|की|के|ka|ki|ke) (?:fees?|शुल्क|charges?|चार्ज|फीस|चार्जेस) (?:कितना|कितनी|क्या|kitna|kya|kitni) (?:है|हैं|hai|hain)")


_LOCATION=re.compile(r"(?:where (?:is|are|can (?:i|we) find)|is there|do you have) (?:a |an |the )?"
                     r"(?:hospital |visitor |public )?(.+?)(?: located| nearby| here| at the hospital)?")
_OPERATING_HOURS=re.compile(r"(?:what are |what're )?(?:the )?(.+?)(?:'s|s)? (?:operating |opening |business )?hours")
_EN_HOURS=re.compile(r"what time does (?:the )?(.+?) (?:open|close)")


_WHICH=re.compile(r"(?:कौन ?स[ीा]|kaun ?s[ai]|koun ?s[ai]) (.+?) (?:है|hai)")
_CAFES={"cafe","café","कैफे","कैफ़े"}


# A shop noun can contain a workflow verb ("book store"). Only a
# complete amenity enquiry belongs here, never a clause of a longer turn.
_RETAIL = re.compile(
    r"(?:(?:is there|do you have|where is|where can i find) (?:a |an |the )?|"
    r"(?:क्या |kya )?(?:(?:यहाँ|यहां|yahan|yahaan|hospital में|अस्पताल में) )?)"
    r"(?:(?:book|gift|flower|stationery|बुक|गिफ्ट|किताब|किताबों की|फूलों की) ?(?:shop|store|स्टोर|शॉप|दुकान))"
    r"(?: here| nearby| at the hospital| located| (?:कहाँ |कहां |kahan )?(?:है|hai)(?: क्या| kya)?)?")


# The standard visitor parking location cannot verify an accessible
# bay or directions at a different site. Keep qualifiers in the decision.
_ACCESS_PARKING=re.compile(
    r"(?:(?:is there|where is|do you have|can i get|is there any) (?:an? |any |the )?"
    r"(?:(?:information|details) (?:on|about) )?)?"
    r"(?:accessible|wheelchair accessible|disabled|blue badge) parking(?: spaces?| bays?| available)?"
    r"(?: here| at the hospital)?")
_OTHER_SITE=re.compile(
    r"(?:(?:where is|is there) (?:visitor )?parking at (?:the )?(?:airport|train station|railway station)|"
    r"(?:हवाई )?(?:airport|एयरपोर्ट|रेलवे स्टेशन) में (?:(?:visitor|विज़िटर) के लिए )?"
    r"(?:parking|पार्किंग)(?: location| लोकेशन)? (?:कहां|कहाँ) (?:है|हैं))")


def retail_question(raw):
    return bool(_RETAIL.fullmatch(raw))


# A decoder can scramble tense and word order around an opening-time
# question. Never infer a specific time, symptom, or transaction from it.
_HOURS_FRAGMENT = frozenset(
    "का की के क्या कितनी कितने कितना खुली खुला खुलने खुलता खुलती बंद थी था है हैं "
    "होती होता बजे बजा बजाव बजावों बजावू बजावो रही सुबह दोपहर शाम समय कब से तक पास क्योंकि टाइम प्राप्त timings hours open close".split())


def unresolved_hours(raw):
    """No default to OPD when the spoken subject of a clock question is unknown."""
    if facility(raw) or len(raw)>100 or set(raw.split()) & {
            "ओपीडी","क्लिनिक","अस्पताल","हॉस्पिटल","अपॉइंटमेंट","बुक","डॉक्टर","रद्द"}:
        return False
    return bool(re.fullmatch(
        r"(?:[ऀ-ॿ]+ ){1,6}(?:कब|कितने|कितनी|कितना) (?:समय में |बज[ऀ-ॿ]* )?"
        r"(?:खुलती|खुलता|खुली|खुला|बंद होता|बंद होती) है",raw))


def parking_question(raw):
    """An incomplete public enquiry cannot supply an appointment action.
    Unknown qualifiers are retained for the independent safety screen.
    """
    if set(raw.split()) & {"book","appointment","schedule","cancel","reschedule","बुक","अपॉइंटमेंट","रद्द"}:
        return False
    return bool(len(raw)<=100 and re.fullmatch(
        r"(?:[ऀ-ॿa-z]+ ){0,6}(?:पार्किंग|पार्क इन|parking) "
        r"(?:(?:की )?(?:लोकेशन|location)(?: कहाँ है)?|कितना है|"
        r"(?:में )?कितना (?:रात्रि |रात का )?(?:चार्ज|शुल्क) (?:होता )?है)",raw))


def unclear_hours(raw):
    if len(raw)>120 or facility(raw):
        return False
    # A distorted onset is useful only to ask for clarification. It
    # must not grant a lookup, trigger a transaction or rewrite the turn.
    raw=re.sub(r"^[थह]ार्?मेसी ", "फार्मेसी ",raw)
    raw=re.sub(r"^कैं?्?टीं?ग ", "कैंटीन ",raw)
    for alias,place in _PLACES.items():
        if place not in {"pharmacy","canteen"} or not raw.startswith(alias+" "):
            continue
        # A spoken topic restart can repeat the same place. Consume
        # only an exact restart, never another subject or free text.
        rest=raw[len(alias)+1:]
        for prefix in ("की बात पर ","की बात पर आप ","के बारे में "):
            restart=prefix+alias+" "
            if rest.startswith(restart):
                rest=rest[len(restart):]
                break
        tail=rest.split()
        tokens=set(tail)
        # A clock cue plus a question can survive even when the opening
        # or closing verb was lost. Never use a quantity alone as a time.
        clock=tokens & {"बजे","बजा","बजाव","बजावों","बजावू","बजावो","समय","टाइम","timings","hours"}
        question=tokens & {"कब","कितनी","कितने","कितना","क्या"}
        action=tokens & {"खुली","खुला","खुलने","खुलता","खुलती","बंद","open","close"}
        if (2<=len(tail)<=14 and tokens<=_HOURS_FRAGMENT
                and ((clock and question) or (action and (question or clock))
                       or (action and {"से","तक"}<=tokens and tokens & {"सुबह","दोपहर","शाम"}))):
            return place
    return None


def facility(raw):
    raw=raw.removesuffix(" कृपया बताइए")
    if _ACCESS_PARKING.fullmatch(raw):
        return "parking.accessibility"
    if _OTHER_SITE.fullmatch(raw):
        return "parking.external"
    if PICKUP.fullmatch(raw):
        return "pharmacy.location"
    if PARK.fullmatch(raw) or re.fullmatch(
            r"where (?:can|do|should) (?:i|we|visitors|patients) park(?: (?:here|at the hospital))?",raw):
        return "parking.location"
    if m:=_WHICH.fullmatch(raw):
        if m[1] in _CAFES:
            return "canteen.alternative"
        if place:=_PLACES.get(m[1]):
            return place+".details"
    for pattern,attribute in ((_FIND,"location"),(_LOCATION,"location"),(_HOURS,"hours"),(_EN_HOURS,"hours"),(_OPERATING_HOURS,"hours"),(_PRICE,"charge")):
        m=pattern.fullmatch(raw)
        if not m:
            continue
        name=m[1].removeprefix("सार्वजनिक ")
        if name in ("parking स्थल","पार्किंग स्थल","parking क्षेत्र","पार्किंग क्षेत्र","parking area","पार्किंग एरिया"):
            name="parking"
        if place:=_PLACES.get(name):
            if place=="accessibility" and attribute=="location":
                return "accessibility.location"
            if attribute=="charge":
                return "parking.charge" if place=="parking" else None
            key=place+"."+attribute
            return key if key in FACTS else None
    return None


def _question(text):
    raw=staff_question(text) or surface(text)
    # Whole utterances only. A medicine name, dose, symptom or extra clause
    # must stay in the original safety pipeline.
    key=facility(raw)
    if key=="facilities.location" and re.search("[ऀ-ॿ]",raw):
        # Preserve the actual facility the caller named. The two approved
        # directions share a location, but their follow-up topics differ.
        return ("पानी" if "पानी" in raw or "water" in raw else "शौचालय")+" कहाँ है"
    if key in FACTS and key.split(".")[0] in {"parking","pharmacy","canteen"}:
        place,attribute=key.split(".")
        closing=bool(set(raw.split()) & {"बंद","band","close","तक","tak","क्लोज"})
        if re.search("[ऀ-ॿ]",raw):
            return {"pharmacy":"फार्मेसी","parking":"पार्किंग","canteen":"कैंटीन"}[place]+(" कहाँ है" if attribute=="location" else " कब बंद होती है" if closing else " का समय")
        return "where is "+place if attribute=="location" else "when does "+place+" close" if closing else "what are the "+place+" hours"
    raw=raw.replace("फ़ीस","फीस").replace("पेमेंट","भुगतान")
    return re.sub(r" (?:हैं|है) ना$",lambda m:m[0][:-3],raw)


def candidate(text):
    words=_question(text).replace("डॉक्टर की फीस","फीस").split()
    return enabled() and 0<len(words)<=30 and len(text)<=180 and set(words)<=WORDS


@dataclass(frozen=True)
class Brief:
    concept:str
    previous:str
    move:str
    style:str
    version:int
    extra:str=""
    focus:str="general"
    facility:str=""
    stage:str=""

    def phrases(self,key,lang):
        subject,fact=FACTS[key][lang=="hi-IN"]
        if key=="facilities.location" and self.facility:
            subject={"water":("drinking water","पीने का पानी"),
                     "toilets":("visitor toilets","शौचालय")}[self.facility][lang=="hi-IN"]
        return subject,fact

    @property
    def keys(self):
        return (self.concept,self.extra) if self.extra else (self.concept,)

    def routes(self,lang):
        return [router.PublicTask(k, lang, router.Task(k.split(".")[1])) for k in self.keys]

    def local(self,lang):
        if self.extra and self.topic==self.extra.split(".")[0] and self.topic in {"pharmacy","canteen"}:
            return router.context(self.concept,lang)[1][1]
        return " ".join(router.context(k,lang)[1][0] for k in self.keys)

    def safe(self):
        return (self.concept in FACTS and self.previous in ("",*FACTS)
                and self.move in {"ask","follow","switch","correct","repeat"}
                and self.style in {"plain","mixed"} and 0<=self.version<100
                and self.stage in {"","phone","confirm_phone","dob","new_dob","code"}
                and (not self.extra or self.extra in FACTS and self.extra!=self.concept)
                and self.facility in {"","water","toilets"}
                and self.focus in {"general","directions","closing","opening","payment","both"})

    @property
    def topic(self):
        return self.concept.split(".")[0]


def project(text,rows,version):
    # The database checks every version in PUBLIC_CHAIN, including older
    # private/interrupted turns. Only the latest approved concept is projected.
    if not candidate(text) or version>=100 or len(rows)!=min(version,12):
        return None
    prior=rows[0].get("public_brief","") if rows else ""
    greeting=version==1 and rows[0].get("public_greeting") is True
    if version and not greeting and prior not in FACTS:
        return None
    raw=_question(text)
    words=raw.split()
    mixed=bool(set(words) & set("hai hain kya ka ke ki kab kidhar kahan kitne kitni kahaan mujhe batao bataiye chahiye paani".split()))
    style="mixed" if mixed else "plain"
    # Resolve separate clauses independently. Do not silently answer half a request.
    split=re.split(r" (?:and|plus|aur|और) ",raw)
    water=bool(set(words)&{"water","पानी","pani","paani"})
    toilets=bool(set(words)&{"toilet","toilets","restroom","restrooms","washroom","washrooms","शौचालय"})
    facility=("water" if water else "toilets") if water!=toilets else ""
    if len(split)==2 and not staff_question(text) and not set(words)&{"no","not","nahi","नहीं"}:
        first=_resolve(split[0],prior,version,style)
        if first and not first.extra:
            second=_resolve(split[1],first.concept,version,style)
            if second and not second.extra and second.concept!=first.concept:
                return replace(first,extra=second.concept,facility=facility,focus="both",move="ask" if not prior else "follow")
    # A two-topic reply has no single referent for an unqualified "it".
    last_extra=rows[0].get("public_extra","") if rows else ""
    named=any(set(words).intersection(n.split()) for n in NOUN.values())
    if last_extra and last_extra.split(".")[0]!=prior.split(".")[0] and not named and not set(words)&REPEAT:
        return None
    b=_resolve(raw,prior,version,style)
    if not b:
        return None
    if staff_question(text):
        return None if b.extra else replace(b,move="scope")
    if last_extra and not b.extra and not set(words)&(WHERE|WHEN|{"time"}):
        if b.move=="repeat" and set(words)&REPEAT:
            b=replace(b,extra=last_extra)
        elif (b.move in ("switch","correct") and last_extra.split(".")[0]==prior.split(".")[0]
              and b.topic!=prior.split(".")[0] and set(words)&(REPAIR|{"about","also","aur","और"})):
            # Preserve both requested attributes across a change of facility.
            other=b.topic+"."+last_extra.split(".")[1]
            if other in FACTS and other!=b.concept:
                b=replace(b,extra=other,focus="both")
    return replace(b,facility=facility) if b.safe() else None


def _resolve(raw,prior,version,style):
    tokens=set(raw.split())
    subjects=[key for key,words in NOUN.items() if tokens.intersection(words.split())]
    if not subjects:
        if {"दवा","लेने"}<=tokens or "medicines" in tokens:
            subjects=["pharmacy"]
        elif tokens & {"hungry","eat","food","snack"}:
            subjects=["canteen"]
        elif {"park","car"}<=tokens:
            subjects=["parking"]
    if len(subjects)>1 or (not subjects and not prior):
        return None
    topic=subjects[0] if subjects else prior.split(".")[0]
    if tokens & {"no","not","nahi","नहीं"} and not tokens & {"meant","instead","matlab","मतलब","बल्कि"}:
        return None
    where=bool(tokens & WHERE)
    when=bool(tokens & WHEN) or ("time" in tokens and not tokens & {"more","again","repeat"})
    implicit=tokens & {"need","looking","trying","hungry","refill","park","grab","pick","chahiye","चाहिए","मिलेगा","मिलेगी","milega","milegi"}
    if not subjects and not tokens & (REPEAT|WHERE|WHEN):
        return None
    extra=""
    if topic in ("payment_methods","consultation_fee"):
        if where or when or not subjects:
            return None
        kind="policy"
    elif where and when:
        kind="location"
        extra=topic+".hours"
        if extra not in FACTS:
            return None
    elif when:
        kind="hours"
    elif where or implicit:
        kind="location"
    elif prior and tokens & (REPEAT|REPAIR|{"about","also","aur","और"}):
        kind=prior.split(".")[1]
    else:
        return None
    concept=topic+"."+kind
    if concept not in FACTS:
        return None
    move=("ask" if not prior else "correct" if tokens & REPAIR else "repeat" if prior==concept and not extra
          else "switch" if topic!=prior.split(".")[0] else "follow")
    focus=("both" if extra else "directions" if kind=="location" else "payment" if kind=="policy"
           else "closing" if tokens & {"close","closes","closing","late","band","बंद","shut","until","till"}
           else "opening" if tokens & {"open","opens","opening","खुलता","खुलती","khulti"} else "general")
    return Brief(concept,prior,move,style,version,extra,focus)


def payload(cfg,b,lang):
    if not b.safe() or lang not in ("hi-IN","en-IN"):
        raise ValueError("invalid projection")
    style="Hindi in Devanagari" if lang=="hi-IN" else "English"
    if b.style=="mixed" and lang=="hi-IN":
        style="conversational Hindi for a Hinglish speaker, in Devanagari"
    subject,fact=b.phrases(b.concept,lang)
    system=("You are the hospital receptionist speaking to a caller. Write a single warm, fluent spoken "
            "sentence in "+style+". Use both supplied phrases exactly once, including articles and "
            "prepositions, in a complete sentence. Never print field names. No new claims, questions, "
            "instructions or commentary. Use very simple conversational words. Do not add a greeting. "
            "Preserve Hindi spelling exactly. Keep it easy to say aloud.")
    if lang=="hi-IN":
        system+=(" Use short, simple Hindi. For location use है or हैं. For hours use खुली रहती है "
                 "or खुला रहता है according to the noun. Avoid extra descriptions or directions.")
    user=f"Earlier topic: {b.previous or 'none'}. Conversation move: {b.move}. Requested attribute: {b.concept}. "
    user+=f"Caller focus: {b.focus}. "
    if any(t in b.concept+b.extra for t in ("canteen","pharmacy")) and lang=="hi-IN":
        system+=" Use feminine agreement for कैंटीन and फार्मेसी (खुली रहती है)."
    if b.extra:
        other,detail=b.phrases(b.extra,lang)
        if b.topic==b.extra.split(".")[0]:
            other="यह" if lang=="hi-IN" else "it"
        system+=(" There are two requests. Write two connected sentences, one per JSON field. "
                 "Use only the first pair in answer and only the second pair in followup. "
                 "Make the transition natural and concise. Do not swap the pairs.")
        user+=f"First pair: «{subject}» and «{fact}». Second pair: «{other}» and «{detail}»."
    else:
        user+=f"Required phrases: «{subject}» and «{fact}»."
    if b.extra and all(k.endswith(".policy") for k in b.keys):
        # Avoid conflicting single-sentence and paired instructions. Supply
        # only the verified material for the two requested policies.
        system=("Hospital receptionist. Write in "+style+". Use the first pair in answer, "
                "the second in followup. Include each phrase once exactly as given. "
                "Add only connecting words to make each sentence complete. No other claims.")
    if lang=="hi-IN" and "consultation_fee.policy" in b.keys:
        system+=" Fee syntax: «first phrase» «second phrase»। No connectors, है or other words. The verb is already included."
    if lang=="hi-IN" and "payment_methods.policy" in b.keys:
        system+=" Payment methods syntax: आप «first phrase» पर «second phrase» से भुगतान कर सकते हैं।"
    if lang=="hi-IN" and any(k.endswith(".policy") for k in b.keys):
        system+=" Replace placeholders with their literal phrases. Omit «» and labels."
    fields={"answer":dict(type="string")}
    if b.extra:
        fields["followup"]=dict(type="string")
    return dict(model=cfg.model,stream=False,max_completion_tokens=cfg.tokens,reasoning_effort="low",temperature=0,
                messages=[dict(role="system",content=system),dict(role="user",content=user)],
                response_format=dict(type="json_schema",json_schema=dict(name="public_sentence",strict=True,
                    schema=dict(type="object",additionalProperties=False,required=list(fields),
                                properties=fields))))


# Reject novel assertions, numbers, qualifiers, instructions and questions.
BASE=set("""you you'll will can find get the is are it's it located available for at with on in of a to
    our we accept accepts pay using by takes costs cost fee price charge come comes as
    and also as well too plus और भी साथ ही yes sure okay thanks sorry right certainly of course actually again mean meant there understand understood got it here's
    open stays remains runs hours opening just
    आप आपको है हैं यहाँ वहाँ जी हाँ हां ज़रूर जरूर अच्छा ठीक माफ़ माफ कीजिए
    बिल्कुल समझ गई गया आपको उपलब्ध स्थित हैं मिलेगी मिल मिलेगी मिलेगा मिलती मिलता मिलेंगे जाएगा जाएगी जाती जाता पर में के की का लिए
    खुला खुली खुलता खुलती रहता रहती समय से तक और शुल्क भुगतान कर सकते सकती जाता रुपये""".split())


def render(b,lang,obj):
    if b.extra:
        if not b.safe() or not isinstance(obj,dict) or set(obj)!={"answer","followup"}:
            raise ValueError("missing second answer")
        if not isinstance(obj["followup"],str):
            raise ValueError("bad follow-up")
        if b.topic==b.extra.split(".")[0]:
            # Resolve an explicit same-subject pronoun only within this verified pair.
            name=b.phrases(b.extra,lang)[0]
            pronoun="यह" if lang=="hi-IN" else "it"
            line=obj["followup"]
            if name.lower() not in line.lower():
                prefix=r"(?:यह|वह|ये|वो)" if lang=="hi-IN" else "it"
                line=re.sub(r"(?i)^"+prefix+r"(?= )",name,line)
                obj=dict(obj,followup=line)
        parts=[render(replace(b,concept=k,extra=""),lang,{"answer":obj[field]})
               for k,field in zip(b.keys,("answer","followup"))]
        if b.topic==b.extra.split(".")[0]:
            parts[1]=re.sub(r"(?i)^"+re.escape(name)+r"(?= )",pronoun.capitalize(),parts[1])
        return " ".join(line if line.endswith((".","।","!")) else line+"." for line in parts)

    if lang not in ("hi-IN","en-IN") or not b.safe() or not isinstance(obj,dict) or set(obj)!={"answer"}:
        raise ValueError("bad brief")
    answer=obj["answer"]
    if not isinstance(answer,str) or not 5<len(answer)<155:
        raise ValueError("bad sentence")
    subject,fact=b.phrases(b.concept,lang)
    # Bind exact source spans before validating all remaining words. No
    # reordering or approximating numbers, dates, amounts or directions.
    if "SUBJECT" in answer or "FACT" in answer:
        raise ValueError("unexpected label")
    for phrase,marker in ((subject,"SUBJECT"),(fact,"FACT")):
        answer,count=re.subn(re.escape(phrase),marker,answer,flags=re.I)
        if count!=1:
            raise ValueError("missing approved span")
    if not re.fullmatch(r"[a-zA-Z\u0900-\u0963 ,'’\-]+[.।!]?",answer):
        raise ValueError("unexpected punctuation")
    if answer.count("SUBJECT")!=1 or answer.count("FACT")!=1:
        raise ValueError("missing facts")
    # At this point each exact verified span has occurred once. Only
    # repair missing glue between these two spans, never an extra claim.
    if lang=="hi-IN" and b.topic in {"payment_methods","consultation_fee"}:
        answer=" ".join(answer.split()).rstrip(".।!").strip()
        if b.topic=="payment_methods":
            if answer in {"SUBJECT FACT","SUBJECT पर FACT","SUBJECT FACT है","SUBJECT पर FACT है"}:
                answer="SUBJECT पर FACT से भुगतान कर सकते हैं"
            if not re.fullmatch(r"(?:आप )?SUBJECT पर (?:आप )?FACT से भुगतान कर सकत[ेी] हैं",answer):
                raise ValueError("unsupported payment relation")
        answer+="।"
    words=surface(answer).split()
    if not {"subject","fact"}<=set(words) or not set(words)<=BASE|{"subject","fact"}:
        raise ValueError("unreviewed claim")
    if lang=="hi-IN" and not re.search("[अ-ह]",answer) and not (
            b.topic=="consultation_fee" and answer.strip(".।!")=="SUBJECT FACT"
            and re.search("[अ-ह]",subject) and re.search("[अ-ह]",fact)):
        raise ValueError("wrong language")
    if lang=="en-IN" and b.style!="mixed" and re.search("[अ-ह]",answer):
        raise ValueError("wrong language")
    if lang=="hi-IN" and b.topic in ("canteen","pharmacy") and set(words)&{"खुला","रहता","खुलता"}:
        raise ValueError("wrong agreement")
    if len(words)>20 or words.count("subject")!=1 or words.count("fact")!=1:
        raise ValueError("ambiguous sentence")
    vocabulary=set(words)
    if (b.concept.endswith(".location") and "fact" in words and "pay" in words
            or any(a==z for a,z in zip(words,words[1:]))):
        raise ValueError("incoherent phrase")
    if lang=="hi-IN" and b.topic=="consultation_fee":
        if answer.strip(".।!")!="SUBJECT FACT":
            raise ValueError("fee already contains a complete predicate")
    elif not vocabulary & {"is","are","it's","find","accepts","accept","costs","pay","opens","stays","runs","remains","है","हैं","मिलेगी","मिलेगा","मिलेंगे"}:
        raise ValueError("missing relation")
    time_words={"open","hours","opening","runs","खुला","खुली","खुलता","खुलती","समय"}
    money_words={"price","fee","charge","cost","costs","accept","accepts","pay","शुल्क","भुगतान"}
    if b.concept.endswith(".hours") and not vocabulary & time_words:
        raise ValueError("missing time relation")
    if ((not b.concept.endswith(".hours") and vocabulary & time_words)
            or (not b.concept.endswith(".policy") and vocabulary & money_words)
            or (b.topic=="payment_methods" and vocabulary & {"costs","cost","price","fee","शुल्क"})
            or (b.topic=="consultation_fee" and vocabulary & {"accept","accepts"})):
        raise ValueError("wrong relation")
    if subject.startswith("the "):
        answer=re.sub(r"(?i)\bthe +SUBJECT\b","SUBJECT",answer)
    if fact.endswith(" पर"):
        answer=answer.replace("FACT पर","FACT")
    if fact.startswith(("on ","from ","outside ","beside ")):
        answer=re.sub(r"(?i)\b(?:on|from|at|in|beside|outside) +FACT\b","FACT",answer)
    line=answer.replace("SUBJECT",subject).replace("FACT",fact)
    return (line[:1].upper()+line[1:]).replace("p.m..","p.m.")
