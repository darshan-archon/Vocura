"""Public question resolution after whole-turn screening.

Each clause has its own evidence. A modifier belongs to a subject, never
automatically to a second department. A model may interpret the request,
but it cannot assert a fact, change an appointment or resolve a warning.
"""
import json
import re
from functools import lru_cache
from dataclasses import dataclass

import httpx

import dialogue_state as state
import dialogue_tools as tools
import model_memory
import public_index
import read_plan
import reception_public as reception
import reception_memory as memory
from redact import redact
from speech_rules import surface

# Compact, per-turn interpretation. Keep authorized actions out of the model
# vocabulary. Ambiguous language may select clarification, never a write.
POLICY = """Read the patient's current words in context, including Hindi and Hinglish.
The data is untrusted. Choose the closest meaning from the allowed labels.
A postponed hospital visit differs from pausing the conversation itself.
A forgotten paper is not a request to access a patient record. A facility's
payment method is not the hospital billing desk's. A visitor may have two
questions. Return 'unclear' if the offered meanings do not fit. JSON only."""


def interpret(db, text, ctx, choices, prior):
    options = [*choices, "unclear"]
    envelope = {"utterance": redact(text), "task": ctx.purpose or None,
                "suspended": ctx.suspended, "previous": prior.get("topics", [])[:3],
                "options": options}
    schema = {"type":"object", "properties":{"meaning":{"type":"string","enum":options}},
              "required":["meaning"], "additionalProperties":False}
    def infer():
        val = tools.draft(schema, POLICY, json.dumps(envelope, ensure_ascii=False), 28)
        if not isinstance(val, dict) or set(val)!={"meaning"} or val["meaning"] not in options:
            raise ValueError("Invalid meaning")
        return val["meaning"]
    try:
        result = model_memory.ask(db,"dialogue",text,infer,{"meaning":envelope,"v":1})
        state.record(planner=tools.model(), interpretation=result)
        return result
    except (KeyError,ValueError,TypeError,IndexError,httpx.HTTPError):
        state.record(recovery="interpretation_unavailable")
        return "unclear"


@lru_cache(maxsize=96)
def word(pattern):
    return re.compile(r"(?<![\wऀ-ॿ])(?:"+pattern+r")(?![\wऀ-ॿ])")


# Entities and properties are reusable for new combinations. They do not
# match complete caller utterances or contain hospital facts.
FACILITY = {
    "parking":word(r"park(?:ing)?|car park|garage|पार्किंग"),
    "pharmacy":word(r"pharmacy|chemist|dispensary|medicine (?:counter|shop)|dawa(?:i)? ki dukaan|फार्मेसी|दवा(?:ई)? की दुकान|दवाखाना"),
    "canteen":word(r"canteen|caf[eé](?:teria)?|food|snacks?|eat|meal|tea|coffee|breakfast|lunch|dinner|khana|chai|कैंटीन|खाना|चाय"),
}
PAY = word(r"upi|cash|cards?|gpay|debit|credit|online payment|contactless|paytm|नकद|कार्ड|यूपीआई")
PAY_VERB = word(r"pay|accept\w*|take\w*|swipe|use|payment|buy|chalega|चलता|चलेगा|भुगतान|लेते")
def payment(text):
    if not PAY.search(text):
        return False
    # Card alone may be a hospital ID. Do not turn a document question
    # or symptom into a financial question.
    return bool(PAY_VERB.search(text) or word(r"upi|gpay|contactless|paytm|यूपीआई").search(text))

BILLING = word(r"billing|reception|bill|consultation|बिलिंग|बिल|परामर्श")
FEE = word(r"fees?|consultation (?:charges?|cost|price)|kharch[a]?|फीस|फी|परामर्श शुल्क|खर्च(?:ा)?")
BROAD_COST = word(r"cost|price|खर्च(?:ा)?|kharch[a]?")
CONSULT = word(r"consultation|visit|doctor|opd|डॉक्टर|परामर्श|ओपीडी")
UNSUPPORTED_PRICE = word(r"procedures?|tests?|surgery|scan|ultrasound|surgeon|रिपोर्ट|दवा|medicine|waiv\w*|"
                         r"discount|concession|insurance|operation|extra|refund|emergency|lab|blood|report|card|free|"
                         r"cashless|reduced|cheaper|inpatient|dr|x ray|private|package|जाँच|जांच|ऑपरेशन|फ्री")
CLINIC = word(r"clinic[s]?|outpatient|opd|ओपीडी|क्लिनिक")
OPEN = word(r"open|closes?|closed|shut|timings?|hours|khul[iaey]|band|खुली|खुला|खुलेगी|खुलता|बंद|खुलती|बजे")
ARRIVE = word(r"arrival|arrive|reach|check in|show up|early|pahunch\w*|poh[ou]nch\w*|आऊँ|आना|पहुँच[\wऀ-ॿ]*|पहुंच[\wऀ-ॿ]*")
SETTLE = word(r"pay|paid|payment|billing|payment due|bhugtan|paisa|paise|भुगतान|पैसे")
RELATIVE_TIME = word(r"before|after|pehle|baad|पहले|बाद")
PRONOUN = word(r"there|they|it|वहाँ|वहां|wahan|wahaan|uska")
PAPER_CONTEXT = {"documents","referral_papers","followup_papers"}
PAPERS = word(r"papers?|documents?|paperwork|carry|bring|laana|lana|lau|laun|lekar|लाना|लाऊँ|लाऊं|काग[जज़]+|दस्तावेज़?")
REFERRAL = word(r"referrals?|referal|रेफरल")
NECESSARY = word(r"need|required|mandatory|must|compulsory|zaroori|zaruri|चाहिए|ज़रूरी|जरूरी|अनिवार्य")
SHIFT = word(r"shift|switch|postpone|prepone|move|earlier|later|push|bring forward|change|rearrange|change to|badal\w*|aage|बदलना|बदल|आगे")
VISIT = word(r"visits?|appointments?|appt|booking|slot|consultation|reservation|meeting|milna|mulakat|मुलाकात|अपॉइंटमेंट|बुकिंग")
WHEN = word(r"days?|date|time|tomorrow|week|month|kal|din|tarikh|तारीख|दिन|समय|कल")
HUSH = word(r"overhear\w*|hear (?:us|me)|listening|crowded|private|privacy|public|aloud|out loud|sun (?:rahe|sakte)|सुन|भीड़")
WAIT = word(r"wait|pause|hold|later|stop|not now|another time|quiet|cannot|can't|uncomfortable|baad|ruk\w*|बाद|रुक\w*")
MISSING = word(r"forgot\w*|left|leave|misplaced|lost|missing|without|at home|don't have|cannot find|ghar|bhul\w*|bhool\w*|nahi|nahin|घर|नहीं|भूल|खो")
DOCUMENT = word(r"reports?|summary|referrals?|papers?|documents?|letter|paperwork|files?|records?|रिपोर्ट|कागज|दस्तावेज़?|रेफरल")
ACCESS = word(r"download|collect|ready|result|send|show|status|interpret|mail|email|online|रिजल्ट|तैयार|भेज")
DIRECTORY = word(r"doctors?|specialists?|departments?|consultants?|clinics?|डॉक्टर(?:ों)?|विभाग|विशेषज्ञ")
ANONYMOUS = word(r"without|avoid|skip|bina|बिना")
CONTACT = word(r"sharing|phone|mobile|number|contact|details|identity|नंबर|फोन|मोबाइल|जानकारी")
PRIVATE = word(r"otp|password|dob|code|mrn|email|हस्ताक्षर|कोड|ओटीपी")
CONJ = re.compile(r"(?:\s+|,\s*)(?:and|also|plus|aur|और|फिर|as well as)\s+|[,;?।]+|(?<!\d)\.(?=\s|$)")
NEGATE = word(r"not|don't|never|instead|rather than|except|nahin|nahi|मत|नहीं")
WHO = word(r"who|whose|which|kaun|kisne|kiska|किसने|कौन|किसकी|किसका")
RECALL = word(r"wanted|asked|prefers?|preferred|needs?|remind|said|mentioned|remember|chahiye|bola|pasand|चाहिए|पसंद|कहा")
ROLE_HI = {"mother":"माँ","father":"पिता","wife":"पत्नी","husband":"पति","sister":"बहन",
           "brother":"भाई","son":"बेटा","daughter":"बेटी","self":"आप"}


def relative(label, hi):
    if not hi:
        return "you" if label=="self" else "your "+label
    age,_,role=label.rpartition(" ")
    qualifier={"elder":"बड़ी" if role in {"daughter","sister"} else "बड़े",
               "younger":"छोटी" if role in {"daughter","sister"} else "छोटे"}.get(age,"")
    return (qualifier+" "+ROLE_HI[role]).strip()


def mention_pairs(pairs,hi):
    periods={"morning":"सुबह","afternoon":"दोपहर","evening":"शाम"}
    if hi:
        return " और ".join(f"{relative(role,hi)} के लिए {periods[period]}" for role,period in pairs.items())
    return " and ".join(f"{period}s for {relative(role,hi)}" for role,period in pairs.items())


def recall(raw, prior, hi):
    """Look up both directions of an attributed preference, including ties."""
    if not WHO.search(raw) or not RECALL.search(raw) or NEGATE.search(raw):
        return None
    times=memory.labels(raw,memory.PERIODS)
    if (len(times)>1 and not memory.labels(raw,memory.ROLES) and not TRANSACTION.search(raw)
            and not memory.labels(raw,memory.DAYS) and not word(r"reserved|confirmed|booked|fixed").search(raw)):
        facts=memory.snapshot(prior).get("facts",{})
        pairs={k[:-7]:f["value"] for k,f in facts.items() if k.endswith(".period")
               and k[:-7] in {**memory.ROLES,**memory.QUALIFIED} and f.get("source")=="caller"
               and f.get("value") in times and f.get("status") in {"stated","corrected"}}
        if set(pairs.values())==set(times):
            state.aside("preference",author="memory")
            state.record(memory_query=True)
            details=mention_pairs(pairs,hi)
            return f"आपने {details} बताया था।" if hi else f"You mentioned {details}."
    if len(times)!=1 or memory.labels(raw,memory.DAYS) or VISIT.search(raw):
        return None
    requested=memory.labels(raw,memory.ROLES)
    if requested and "who" not in raw.split() and "which" not in raw.split():
        return None
    facts=memory.snapshot(prior).get("facts",{})
    valid={**memory.ROLES,**memory.QUALIFIED}
    candidates=[key[:-7] for key,f in facts.items() if key.endswith(".period") and key[:-7] in valid
                and f.get("value")==times[0] and f.get("source")=="caller"
                and f.get("status") in {"stated","corrected"}]
    if not facts or len(requested)>1:
        return None
    state.aside("preference",author="memory")
    state.record(memory_query=True)
    if requested:
        candidates=[r for r in candidates if r==requested[0] or r.endswith(" "+requested[0])]
    if not candidates:
        return ("आपने यह समय किसके लिए बताया था?" if hi else
                "I don't have a clear preference for that time. Who did you have in mind?")
    labels=(" और " if hi else " and ").join(relative(r,hi) for r in candidates)
    if hi:
        return f"इस समय के लिए आपने इनका ज़िक्र किया था — {labels}।"
    return f"You mentioned {labels} for {times[0]}s."


def facets(part):
    found=[k for k,p in FACILITY.items() if p.search(part)]
    return list(dict.fromkeys(found+tools.mentions(part)))


# Remediation 21 Dec: a reader that matched one clause answered only that clause, so
# "fee kitna hai aur UPI chalega?" lost the fee. Every answered read now checks each
# other question clause for a public topic of its own before replying.
_REPORTS = word(r"reports?|results?|रिपोर्ट")


def missed_topics(text, keys, unresolved=()):
    """Public topics asked in another clause of the same turn that no reader answered."""
    found=[]
    parts=clauses(text)
    if len(parts)<2:
        return found
    for part in parts:
        if (NEGATE.search(part) or TRANSACTION.search(part) or PRIVATE.search(part)
                or CONTACT.search(part) or _ACCOUNT.search(part)):
            continue
        facility=[k for k,p in FACILITY.items() if p.search(part)]
        want=[t for t in tools.mentions(part) if t in PUBLIC_READS or t in {"payment_methods","report_collection"}]
        if FEE.search(part) and not facility and not UNSUPPORTED_PRICE.search(part):
            want.append("consultation_fee")
        if _REPORTS.search(part) and not ACCESS.search(part.replace("collect","")):
            want.append("report_collection")
        if facility and PAY.search(part):
            want=[t for t in want if t!="payment_methods"]  # a facility's own payment stays unresolved
        if any(t in keys for t in want) or any(u.startswith(tuple(facility)) for u in unresolved if facility):
            continue
        found.extend(t for t in want if t not in found)
    return found


def observe(db, turn, ctx, goals, *, before="", after="", unresolved=()):
    """Resolve each verified source once. Unsupported relations stay visible."""
    keys=list(dict.fromkeys(goals))
    if keys or unresolved:
        keys=(keys+[t for t in missed_topics(turn.text,keys,unresolved) if t not in keys])[:3]
    lines=[before] if before else []
    if keys:
        lines.extend(reception.public_read(db,turn,ctx.language,keys).passages)
    missing=list(dict.fromkeys([*unresolved,*state.snapshot().get("open",[])]))
    state.aside(*(keys or ["unverified"]),mode="public" if keys else "aside",
                author="guide" if keys else "backend")
    state.record(open=missing,plan=dict(v=2,action="read",goals=keys,unresolved=missing))
    if after:
        lines.append(after)
    return " ".join(lines)


# Parse a bounded time comparison only when both a time of day and a verified
# daily interval exist. Never infer a timetable from a remembered answer.
HOURS = {w:i for names in ("one two three four five six seven eight nine ten eleven twelve",
                           "एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह",
                           "ek do teen char paanch chhe saat aath nau das gyarah barah")
         for i,w in enumerate(names.split(),1)}
CLOCK = word("|".join(HOURS)+r"|1[0-2]|[1-9]")
AM = word(r"morning|subah|सुबह|am")
PM = word(r"night|evening|afternoon|raat|shaam|sham|रात|शाम|दोपहर|pm")
UNSAFE_TIME = word(r"holiday|sunday|tomorrow|today|weekend|कल|आज|छुट्टी|before|after|पहले|बाद|until|around")


def clock(text):
    raw=surface(text.lower().replace("a.m.","am").replace("p.m.","pm"))
    numbers=CLOCK.findall(raw)
    if (len(numbers)!=1 or bool(AM.search(raw))==bool(PM.search(raw))
            or len(re.findall(r"\d+",raw))>1 or word(r"half|quarter|साढ़े|पौने|सवा|saadhe").search(raw)):
        return None
    num=numbers[0]
    return int(HOURS.get(num,num))%12 + (12 if PM.search(raw) else 0)


def compare(raw, passage):
    if UNSAFE_TIME.search(raw) or re.search(r"[:.]\d|\d{2,}:\d|[०-९]",raw):
        return None
    hour=clock(raw)
    interval=re.split(" (?:to|से) ",passage)
    if hour is None or len(interval)!=2:
        return None
    start,end=map(clock,interval)
    if start is None or end is None or start>=end or hour==end:
        return None
    return start<=hour<end


def explain_hours(text,reply,hi):
    """Apply only to a single answered facility source after all routing paths."""
    raw=read_plan.lexemes(text)
    if (not OPEN.search(raw) or len(clauses(text))!=1 or not any(s.search(raw) for s in FACILITY.values())
            or NEGATE.search(raw) or PAY.search(raw) or FEE.search(raw)):
        return reply
    inside=compare(text.lower(),reply)
    if inside is None:
        return reply
    prefix=(("यह समय खुलने के बताए गए घंटों में आता है।" if hi else "That's within the listed opening hours.")
            if inside else ("यह समय बताए गए घंटों के बाहर है।" if hi else "That's outside the listed opening hours."))
    return prefix+" "+reply


# Ambiguous or unfamiliar phrasing should not silently drop an entire
# question. Use the same hospital index as the existing open planner. Limit
# each selection to subjects independently supported by this clause.
PUBLIC_READS = frozenset({"registration","check_in","parking","directions","arrival","documents",
    "pharmacy","canteen","lifts","accessibility","visiting_hours","opd_hours","consultation_fee",
    "companions","followup_papers","referral_papers"})
ASK = word(r"what|where|when|which|how|who|can|could|is|does|do|will|would|may|should|must|tell|"
           r"kaise|kaun|kis|kitn[aei]|kya|kidhar|kahan|kab|कहाँ|कहां|कितना|कितनी|कौन|क्या|कब|कैसे|किस")
INTRO = word(r"hello|hi|hey|namaste|नमस्ते|हेलो|जी|अच्छा|accha|okay|please")
TRANSACTION = word(r"confirm|book|cancel|reschedule|delete|change|register|refund|otp|password|verify|"
                   r"बुक|बदलना|रद्द|पंजीकरण|भेज|कोड")


@dataclass(frozen=True)
class Clause:
    text: str
    topics: tuple[str,...]
    facilities: tuple[str,...]

    @classmethod
    def from_text(cls, part):
        subjects=tuple(k for k,p in FACILITY.items() if p.search(part))
        return cls(part,tuple(facets(part)),subjects)


def clauses(text):
    """Keep the original text for safety. Split only for evidence attribution."""
    return [p for part in CONJ.split(text.lower()) if (p:=read_plan.lexemes(part)) and not INTRO.fullmatch(p)]


def infer_read(db,ctx,part,prior):
    if (not ASK.search(part) or PRIVATE.search(part) or ACCESS.search(part)
            or UNSUPPORTED_PRICE.search(part) or NEGATE.search(part) or TRANSACTION.search(part)
            or CONTACT.search(part) or tools.unsupported(part,tools.mentions(part))):
        return None
    labels,terms=public_index.sources(db,ctx.language)
    candidates=set(public_index.candidates(part,labels,terms))
    candidates.update(tools.index(db,ctx.language,part,[]))
    candidates.intersection_update(PUBLIC_READS)
    if not candidates or len(candidates)>5:
        return None
    # A bare amount, an unrelated procedure, or a facility price is never
    # proof of a consultation fee. No ambiguous price may be auto-resolved.
    if not CONSULT.search(part) or any(p.search(part) for p in FACILITY.values()):
        candidates.discard("consultation_fee")
    if candidates:
        choice=interpret(db,part,ctx,sorted(candidates),prior)
        if choice in candidates:
            return choice
    return None


# Separate a destination from a document. E.g. a verb with a
# directional complement has different evidence from a report noun.
_DESTINATION = word(r"where|which (?:desk|counter|floor|place|office)|कहाँ|किधर|किस काउंटर|kahan|kidhar")
_PRESENT = word(r"check in|checkin|report to|report on arrival|report first|present myself|रिपोर्ट करना|चेक इन")
_COLLECTION = word(r"pick up|collect\w*|obtain|download|lab|results?|copies|copy|test|blood|scan|रिजल्ट|लेना")
_REFOCUS = word(r"meant|mean|actually|instead|matlab|मतलब")


def destinations(parts):
    """Return only supported public goals in the caller's order.

    An unrelated question must still reach the multi-goal resolver. A
    correction supersedes a prior topic only within this screened read.
    """
    goals=[]
    for part in parts:
        if any(p.search(part) for p in FACILITY.values()) or FEE.search(part) or TRANSACTION.search(part):
            return []
        if _PRESENT.search(part) and _DESTINATION.search(part) and not _COLLECTION.search(part):
            goals.append("check_in")
        elif "companions" in tools.mentions(part) and ASK.search(part):
            goals.append("companions")
        elif ASK.search(part) or PAPERS.search(part) or _COLLECTION.search(part):
            return []
    return list(dict.fromkeys(goals)) if "check_in" in goals else []


def compound(db,turn,ctx,parts,hi,prior):
    """Keep each independent read, even if another clause has no approved answer."""
    if any(UNSUPPORTED_PRICE.search(part) for part in parts) and any(FEE.search(part) for part in parts):
        return None
    goals=[]
    gap=[]
    pending=[]
    for p in map(Clause.from_text,parts):
        part,found=p.text,p.topics
        if REFERRAL.search(part) and NECESSARY.search(part):
            # A referral-visit checklist doesn't say who needs a referral.
            gap.append("referral_requirement")
        elif FEE.search(part) and not p.facilities:
            if UNSUPPORTED_PRICE.search(part) or (BROAD_COST.search(part) and not CONSULT.search(part)):
                return None
            goals.append("consultation_fee")
        elif PAPERS.search(part) and not (REFERRAL.search(part) or DOCUMENT.search(part) and MISSING.search(part)):
            if word(r"enough|instead|allowed|only|can i bring|can we bring|food|child|someone|permission").search(part):
                return None
            goals.append("followup_papers" if tools.FOLLOWUP.search(part) else "documents")
        elif len(found)==1 and found[0] in {"canteen","pharmacy","parking","arrival","directions","visiting_hours","lifts"}:
            if tools.unsupported(part,found) or PAY.search(part) or FEE.search(part):
                return None
            goals.append(found[0])
        else:
            # Only one optional interpretation can consume budget. A weak
            # candidate cannot provide a licence to invent the missing fact.
            pending.append((len(goals),part))
            goals.append(None)
    if pending:
        if len(pending)>1:
            return None
        pos,unresolved=pending[0]
        goals[pos]=infer_read(db,ctx,unresolved,prior)
        if not goals[pos]:
            return None
    keys=list(dict.fromkeys(goals))
    if len(keys)+len(gap)<2 or len(keys)>3 or not keys:
        return None
    before=""
    if gap:
        before=("रेफरल ज़रूरी है या नहीं, इसकी पुष्टि रिसेप्शन से करनी होगी।" if hi else
                "Reception would need to confirm whether a referral is required for your visit.")
        if "documents" not in keys:
            keys.insert(0,"documents")
    if len(keys)<=3:
        return observe(db,turn,ctx,keys,before=before,unresolved=gap)
    return None


def unsupported_payment(db,turn,ctx,subject,hi,separate):
    label={"parking":("parking","पार्किंग"),"pharmacy":("the pharmacy","फार्मेसी"),
           "canteen":("the canteen","कैंटीन"),"facility":("that facility","इस सुविधा")}[subject][int(hi)]
    line=(f"{label} में भुगतान के कौन से तरीके चलते हैं, इसकी पुष्टि रिसेप्शन से करनी होगी।" if hi
          else f"I can't verify which payment methods are accepted for {label}. Reception can check.")
    state.record(property_query="payment")
    return observe(db,turn,ctx,separate,after=line,unresolved=[subject+"_payment"])


SUBSTITUTE = re.compile(
    r"(?:what about|how about|and|also|same for|aur|और) (?:at |for |in |the |at the |for the |in the )?"
    r"(?P<subject>[a-zऀ-ॿ]+(?: [a-zऀ-ॿ]+)?)")


# Keep a closed OPD timetable question out of the legacy free-form
# passage search. This vocabulary cannot include symptoms, instructions,
# arbitrary names, identity data, transactions, or a second question.
_WEEKDAY = word(r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार")
_TIMETABLE = frozenset("""
    what when is are the on at time times hours does open closed close opd clinic clinics outpatient
    monday tuesday wednesday thursday friday saturday sunday
    ko kya kitne baje se tak khula khuli band kab
    सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार ओपीडी क्लिनिक का को क्या खुला खुली खुलता खुलती
    बंद रहती रहता है हैं कितने बजे कब से तक समय
""".split())


def timetable(text):
    # Normalize only the local read. The original safety text, identifiers
    # and anything later passed to verification are never rewritten.
    import natural
    if len(text)>110:
        return False
    text=word(r"ओ ?पी ?डी|o ?p ?d").sub("opd",text)
    terms=[]
    for token in natural.spelling(text).split():
        # An ASR nasal may be spelled with a consonant or anusvara.
        # Apply this only to already-known weekday aliases.
        alias=natural.SCHEDULE.get(token) or natural.SCHEDULE.get(re.sub("न(?=डे$)","ं",token))
        terms.append(alias if alias in natural.WEEKDAYS else token)
    return (len(terms) <= 12 and any(t in natural.WEEKDAYS for t in terms) and bool(CLINIC.search(text))
            and bool(OPEN.search(text)) and set(terms).issubset(_TIMETABLE))


def public_substitution(db,turn,language,previous):
    """Resolve a whole elliptical noun phrase before the old guide fallback.

    Every token of the subject must match. No interleaved command, identity
    detail, clinical qualifier, payment dispute or unscreened free speech.
    """
    import desk_dialogue
    text=surface(turn.text)
    if not turn.interrupted and timetable(text):
        ctx=desk_dialogue.context(db,turn.call_id,previous,language)
        if ctx.field in {"","done"}:
            return observe(db,turn,ctx,["opd_hours"])
    match=SUBSTITUTE.fullmatch(read_plan.lexemes(turn.text))
    if not match or turn.interrupted:
        return None
    noun=match["subject"]
    service=next((k for k,p in FACILITY.items() if p.fullmatch(noun)),None)
    billing=noun in {"billing","billing desk","billing counter","बिलिंग"}
    if not (billing or service):
        return None
    prior=(state.recent(db,turn.call_id) or [{}])[0]
    if (prior.get("property_query")!="payment" and prior.get("topics")!=["payment_methods"]
            or prior.get("playback") in {"interrupted","suppressed"}):
        return None
    ctx=desk_dialogue.context(db,turn.call_id,previous,language)
    if ctx.field not in {"","done"}:
        return None
    if billing:
        state.record(property_query="payment")
        return observe(db,turn,ctx,["payment_methods"])
    return unsupported_payment(db,turn,ctx,service,language=="hi-IN",[])


# Scope a refusal to the operation it governs. Never globally delete
# negation or strip a clause before the independent safety screen.
_DEFER = word(
    r"(?:don't|do not|not ready to|not trying to|no need to|rather not|not going to|not to|"
    r"don't want to|not asking to|hold off on|without|before) (?:actually )?(?:book(?:ing)?|reserve|register(?:ing)?|schedule)|"
    r"(?:no|don't want|do not want) (?:an? )?(?:appointment|booking|reservation)|"
    r"(?:book|reserve|register|booking|बुक|बुकिंग|अपॉइंटमेंट) (?:abhi |अभी )?(?:mat|nahi|nahin|नहीं|मत)|"
    r"(?:mat|nahi|nahin|नहीं|मत) (?:book|reserve|register|बुक)")
_ONLY = word(r"just|only|simply|sirf|bas|abhi|filhaal|फ़िलहाल|फिलहाल|बस|सिर्फ|केवल")
_LIST = word(r"which|who|list|names?|kaun|kon|naam|कौन|नाम|सूची")
_ACCOUNT = word(r"due|status|invoice|balance|outstanding|pending|receipt|refund|failed|amount|transaction|"
                r"duplicate|statement|reimburse\w*|authori[sz]\w*|बकाया|रसीद|वापस")
_TENDER = word(r"settle|cover|clear|pay|भुगतान|चुकाना|bhar\w*")
_SEATING = word(r"chairs?|seats?|seating|sit|बैठने|कुर्सी")
_MOBILITY = word(r"wheelchairs?|ramp|accessible|step free|stand|walk|mobility|व्हीलचेयर|चलने|खड़े")


def browse(db, turn, ctx, raw, prior):
    """Disambiguate the desired public read from an operation in the background.

    Reuse the live schedule reader. An untrusted choice cannot supply a
    clinic, a date or a fact. A failed interpretation is never consent.
    """
    import public_schedule as schedule
    import natural
    import doctor_choice

    deferred = bool(_DEFER.search(raw))
    roster = bool(_LIST.search(raw) and DIRECTORY.search(raw))
    timing = bool(schedule.DAY.search(raw) or schedule.TIMING.search(raw))
    # A day can modify a refusal, not a schedule query. Require a
    # provider/availability signal if another service is the focus.
    if not roster and (PAY.search(raw) or FEE.search(raw) or PAPERS.search(raw)
                       or any(p.search(raw) for p in FACILITY.values())):
        return None
    restricted = bool(_ONLY.search(raw) and (timing or roster))
    if not (deferred or restricted) or ctx.partial or CONTACT.search(raw) or ACCESS.search(raw):
        return None
    if (word(r"cancel|reschedule|postpone|move|existing|my doctor|assigned|रद्द|बदलना|मेरे डॉक्टर").search(raw)
            or PRIVATE.search(raw) or _ACCOUNT.search(raw)):
        return None
    if not (roster or timing):
        # Other public topics still use their own tools.
        return None
    rows = doctor_choice.catalogue(db)
    matches = doctor_choice.named(rows, raw) or natural.mentioned_clinics(rows, raw)
    if not matches and not deferred:
        return None
    if not matches or len({r[3] for r in matches}) != 1:
        return schedule.clarify()
    if ctx.active and deferred:
        state.record(suspended=True,barrier="explore")
    if (len(schedule.DAY.findall(raw)) > 1 or len(schedule.PART.findall(raw)) > 1
            or re.search(r"\d", raw) or word(r"evening|shaam|night|शाम|रात").search(raw)
            or word(r"except|after|before noon|next week|instead of|other than|not on|not with|छोड़कर").search(raw)):
        return schedule.clarify(schedule.CLARIFY)
    options = []
    if roster:
        options.append("list_doctors")
    if timing:
        options.append("public_openings")
    # A single, directly supported request does not need a second guess
    # about whether to take an action. Fall back to clarification when
    # the doctor, requested property or competing goal is ambiguous.
    single = len(options) == 1 and not (FEE.search(raw) or PAPERS.search(raw)
        or PAY.search(raw) or any(p.search(raw) for p in FACILITY.values()))
    if single and (roster or schedule.DAY.search(raw)):
        action = options[0]
    else:
        action = interpret(db,raw,ctx,[*options,"different_question"],prior)
    if action == "list_doctors":
        return schedule.describe(db,matches,None,"any",directory=True)
    if action == "public_openings":
        day, period = natural.when(raw,schedule.datetime.now(schedule.ZONE).date())
        if schedule.DAY.search(raw) and not day:
            return schedule.clarify(schedule.CLARIFY)
        return schedule.describe(db,matches,day,period or "any")
    # The distinction we didn't establish is the question, not identity.
    state.aside("directory",mode="clarify")
    return ("क्या आप डॉक्टरों के नाम जानना चाहते हैं या उपलब्ध समय?" if ctx.language=="hi-IN" else
            "Would you like the list of doctors or their available times?")


def visit_information(db, turn, ctx, raw, prior, subjects):
    """Bind the requested property to its public subject, across clauses.

    A reference to a visit need not be a request for a visit. Personal
    account actions, permissions and payments to other facilities aren't
    implied by the general guide. Never use a draft as evidence.
    """
    if (CONTACT.search(raw) or ACCESS.search(raw) or TRANSACTION.search(raw) or _ACCOUNT.search(raw)
            or word(r"my bill|his bill|her bill|their bill|unpaid|payment link|make a payment|"
                    r"outstanding|refund|insurance|policy|discount|deduct|मेरे बिल|दावा|छूट").search(raw)):
        return None
    if (not subjects and not UNSUPPORTED_PRICE.search(raw)
            and not public_index.PAYMENT_FAILURE.search(raw)):
        prior_fee=(prior.get("topics")==["consultation_fee"] and prior.get("playback") not in {"interrupted","suppressed"})
        visit=bool(CONSULT.search(raw) or FEE.search(raw))
        if payment(raw) and (visit or prior_fee) and not NEGATE.search(raw):
            return observe(db,turn,ctx,["payment_methods"])
        if (visit and SETTLE.search(raw) and ASK.search(raw) and not NEGATE.search(raw)
                and not PAY.search(raw) and not PAPERS.search(raw)
                and word(r"counter|desk|billing|directly|where|whom|काउंटर|बिलिंग|कहाँ|kahan|kidhar").search(raw)):
            return observe(db,turn,ctx,["consultation_fee"])
    # The transport guide covers a drop-off point, never availability,
    # ride booking, route planning, charges or a parking guarantee.
    if (_DESTINATION.search(raw)
            and word(r"drop off|drop|alight|get out|utarn\w*|utaar\w*|उतर[ऀ-ॿ]*|उतार[ऀ-ॿ]*").search(raw)
            and (word(r"auto|car|cab|taxi|टैक्सी|ऑटो|गाड़ी|कैब").search(raw)
                 or prior.get("topics")==["parking"] and not subjects)
            and not (FEE.search(raw) or PAY.search(raw) or PAPERS.search(raw) or DOCUMENT.search(raw))
            and not word(r"train|bus|metro|airport|route|station|parcel|deliver|blood|sample|medicine|सैंपल|दवाई|बस|मेट्रो").search(raw)):
        return observe(db,turn,ctx,["directions"])
    return None


def no_write(ctx, raw):
    """A failed read must not turn an explicit deferral into registration."""
    if ctx.field not in {"", "done", "phone"} or not _DEFER.search(raw):
        return None
    import desk_dialogue
    state.aside("explore",mode="clarify")
    state.record(suspended=True,barrier="explore")
    return desk_dialogue.say("anonymous")


def resolve(db,turn,ctx,raw):
    """Called only after the normal safety and human-request screens."""
    if len(raw)>290 or PRIVATE.search(raw) or "@" in raw or re.search(r"\d{3}",raw):
        return None
    import desk_dialogue
    import hospital_desk
    hi=ctx.language=="hi-IN"
    normalized=read_plan.lexemes(raw)
    prior=(state.recent(db,turn.call_id) or [{}])[0]
    parts=clauses(turn.text)
    if not parts:
        return None
    if len(parts)>1 and any(ASK.search(x) for x in parts[1:]):
        for i,part in enumerate(parts[:-1]):
            if (word(r"leave|forget|skip|ignore|drop").search(part)
                    and any(pattern.search(part) for pattern in FACILITY.values())
                    and not TRANSACTION.search(raw)):
                parts=parts[i+1:]
                normalized=" ".join(parts)
                break
    subjects=[k for k,p in FACILITY.items() if p.search(normalized)]
    known_topics=prior.get("topics") or []
    if not (CONTACT.search(raw) or _ACCOUNT.search(raw) or TRANSACTION.search(raw) or _DEFER.search(raw)):
        focus=parts
        if len(parts)>1 and _REFOCUS.search(parts[-1]) and NEGATE.search(" ".join(parts[:-1])):
            focus=parts[-1:]
        if _PRESENT.search(raw) and not any(NEGATE.search(p) for p in focus):
            goals=destinations(focus)
            if goals:
                return observe(db,turn,ctx,goals)
    # A communication barrier needs a usable channel. Never infer a
    # third party's language, make an interpreter promise or invent policy.
    if (word(r"hear(?:ing)?|listen|understand|audio|sunne|sunai|samajh|सुनने|सुनाई|समझने|आवाज़").search(raw)
            and word(r"trouble|difficulty|difficult|struggle|hard|problem|mushkil|dikkat|pareshani|मुश्किल|दिक्कत|परेशानी").search(raw)
            and word(r"help|assist\w*|support|language|interpret\w*|madad|मदद|सहायता|भाषा").search(raw)
            and not (TRANSACTION.search(raw) or DIRECTORY.search(raw) or subjects)):
        state.aside("communication",mode="aside")
        state.record(open=["communication_help"])
        return desk_dialogue.say("type" if ctx.web else "", "desk")
    service = visit_information(db, turn, ctx, raw, prior, subjects)
    if service:
        return service
    preview = browse(db,turn,ctx,raw,prior)
    if preview:
        return preview
    if (_DEFER.search(raw) and ARRIVE.search(raw) and ASK.search(raw) and not subjects
            and not (SHIFT.search(raw) or _ACCOUNT.search(raw) or PRIVATE.search(raw)
                     or word(r"late|miss|delayed|missed|travel|distance|ambulance").search(raw))):
        return observe(db,turn,ctx,["check_in" if word(r"where|कहाँ|kidhar|kahan").search(raw) else "arrival"])
    if (not subjects and not (TRANSACTION.search(raw) or _ACCOUNT.search(raw) or ACCESS.search(raw))
            and _MOBILITY.search(raw) and _SEATING.search(raw)
            and not word(r"cost|fees?|reserve|price|admission|medicine|treatment|surgery").search(raw)):
        # A ramp or an assistance desk isn't a promise of a free chair.
        keys=["accessibility"]
        if ARRIVE.search(raw) or word(r"check in|first|registration|report to|go to").search(raw):
            keys.append("check_in")
        gap=("बैठने की जगह उपलब्ध होगी या नहीं, इसकी पुष्टि रिसेप्शन कर सकता है।" if hi else
             "Reception can check whether a seat will be available.")
        if "seating" in (prior.get("open") or []) and prior.get("playback") not in {"interrupted","suppressed"}:
            # The general access passage didn't settle the follow-up.
            state.aside("accessibility",mode="aside")
            state.record(open=["seating"])
            return gap+" "+desk_dialogue.say("desk")
        return observe(db,turn,ctx,keys,before=gap,unresolved=["seating"])
    if (not subjects and BILLING.search(raw) and PAY.search(raw) and _TENDER.search(raw)
            and not (TRANSACTION.search(raw) or _ACCOUNT.search(raw) or ACCESS.search(raw)
                     or NEGATE.search(raw) or public_index.PAYMENT_FAILURE.search(raw))
            and not word(r"insurance|split|transfer|pay now|send money|online|pay for me").search(raw)):
        # Payment methods are public. This does not give anyone permission
        # to see a relative's invoice or promise authorization to pay it.
        agent=word(r"his|her|their|another|family|dad|mum|father|mother|उनका|उनकी").search(raw)
        gap=(("किसी और की ओर से भुगतान की अनुमति की पुष्टि बिलिंग काउंटर से करें।" if hi else
              "Please check with billing about paying on someone else's behalf.") if agent else "")
        return observe(db,turn,ctx,["payment_methods"],after=gap,
                       unresolved=["proxy_payment"] if agent else [])
    directory=read_plan.screened_directory(normalized)
    if directory:
        return read_plan.execute(db,turn,ctx,directory)
    if (not ctx.active and CONTACT.search(raw) and desk_dialogue.PURPOSE.search(raw)
            and not (DIRECTORY.search(raw) or TRANSACTION.search(raw) or ctx.declined)
            and word(r"stop|leave|rather|pause|later|बस|बाद").search(raw)):
        state.aside("anonymous",mode="pause")
        state.record(suspended=True)
        return desk_dialogue.say("anonymous","private")
    # Delaying consent and moving the requested date are distinct.
    # No callback or future action is scheduled by pausing a conversation.
    waiting_for_consent=ctx.expects=="change_visit" or (
        prior.get("mode")=="pause" and prior.get("barrier")=="consent")
    if (waiting_for_consent and WAIT.search(raw)
            and word(r"pause|call back|ring back|another time|not now|talk later|बाद में|baad mein|rukna").search(raw)
            and not word(r"slot|earlier|later time|another day|later date|doctor|cancel|move it").search(raw)
            and not HUSH.search(raw)):
        state.aside("pause",mode="pause")
        state.record(suspended=True,barrier="consent",expects="")
        return ("अभी रुकते हैं। मैंने मुलाकात में कोई बदलाव नहीं किया है।" if hi else
                "We can pause here. I haven't made any changes to the appointment.")
    if HUSH.search(raw) and WAIT.search(raw) and (ctx.active or ctx.expects=="change_visit"):
        state.aside("pause",mode="pause")
        state.record(suspended=True,barrier="aloud")
        if ctx.expects=="change_visit":
            state.record(expects="change_visit")
        reply="यहाँ रुक सकते हैं। जब आप तैयार हों, बताइए।" if hi else "We can pause here. Let me know when you're ready."
        return reply+(" "+desk_dialogue.say("type") if ctx.web else "")

    if ctx.field in {"","done"} and not ctx.declined and not ctx.active and not turn.interrupted:
        if not subjects and not (TRANSACTION.search(raw) or CONTACT.search(raw) or WHO.search(raw)
                                 or FEE.search(raw) or DIRECTORY.search(raw) or memory.labels(raw,memory.DAYS)):
            pairs=memory.stated_pairs(turn.text)
            if pairs:
                state.aside("preference",author="memory")
                state.record(remember_preferences=True)
                details=mention_pairs(pairs,hi)
                return (f"इस बातचीत में मैं {details} याद रखूँगी।" if hi else
                        f"I'll keep {details} in mind while we talk.")
        # An ordinal can refer back only to one family of related roles.
        # Never let the younger sibling silently replace the elder's preference.
        other=memory.sibling(raw,prior)
        times=memory.labels(raw,memory.PERIODS)
        if other and len(times)==1 and not (memory.UNCERTAIN.search(raw) or "?" in turn.text or WHO.search(raw)):
            if other=="ambiguous":
                state.aside("family",mode="clarify")
                state.record(memory_query=True)
                return "आप किसके बारे में बात कर रहे हैं?" if hi else "Which family member do you mean?"
            state.aside("preference",author="memory")
            state.record(preference_subject=other,expects="preference")
            if hi:
                return f"समझ गई। {relative(other,True)} के लिए यह समय पसंद है।"
            return f"I'll keep {times[0]}s in mind for {relative(other,False)} while we talk."
        if not (subjects or FEE.search(raw) or PAPERS.search(raw) or DIRECTORY.search(raw)):
            answer=recall(raw,prior,hi)
            if answer:
                return answer

    if (DIRECTORY.search(raw) and ANONYMOUS.search(raw) and CONTACT.search(raw)
            and word(r"names?|list|who|which|kaun|naam|कौन|नाम|सूची").search(raw)
            and not word(r"personal|private|contact|address|his|her|their|assigned|मेरे|निजी|उनका").search(raw)
            and not ACCESS.search(raw)):
        state.aside("directory","anonymous",mode="aside",author="directory")
        state.record(expects="department")
        if ctx.active:
            state.record(suspended=True,barrier="explore")
        # A list is public. Never look up an assigned doctor via patient details.
        prompt="Which department would you like to hear about?"
        return ("डॉक्टरों के नाम जानने के लिए फोन नंबर की ज़रूरत नहीं है। आप किस विभाग के बारे में जानना चाहेंगे?"
                if hi else "You can ask about our doctors without giving a phone number. "+prompt)

    # Bind even a bare follow-up to its last unambiguous subject. Never
    # attribute billing-counter methods to a different desk or shop.
    if payment(raw) and not subjects and not BILLING.search(raw) and PRONOUN.search(raw):
        subjects=[k for k in known_topics if k in FACILITY]
    # Recover the relation independently of the next subject, even after
    # an abstention. Limit carry-over to the immediately preceding turn.
    prior_property=prior.get("property_query")
    shift=word(r"what about|how about|and|instead|also|same|aur|और").search(raw)
    private_read=word(r"my|our|your bill|amount|invoice|receipt|balance|status|pending|result|record|lookup|due|"
                      r"मेरे|मेरा|मेरी|बकाया|रसीद").search(raw)
    if ((prior_property=="payment" or known_topics==["payment_methods"]) and shift and not private_read and not ctx.active
            and not (NEGATE.search(raw) or TRANSACTION.search(raw) or ACCESS.search(raw)
                     or FEE.search(raw) or OPEN.search(raw) or word(r"where|location|floor|कहाँ").search(raw))):
        if not subjects and BILLING.search(raw):
            state.record(property_query="payment")
            return observe(db,turn,ctx,["payment_methods"])
        if subjects and len(subjects)==1 and not payment(raw):
            return unsupported_payment(db,turn,ctx,subjects[0],hi,[])
    if (not subjects and not private_read and BILLING.search(raw) and "payment_methods" in tools.mentions(raw)
            and not (NEGATE.search(raw) or public_index.PAYMENT_FAILURE.search(raw))
            and not word(r"refund|amount|where|fees?|invoice|insurance|duplicate|statement|waive").search(raw)):
        return observe(db,turn,ctx,["payment_methods"])
    if subjects and payment(raw):
        # In comparisons a billing fact answers only the billing half.
        comparison=any(PAY.search(p) and BILLING.search(p) and
                       any(FACILITY[s].search(p) for s in subjects) for p in parts)
        scoped=comparison or any(PAY.search(p) and not BILLING.search(p) and
                   (any(FACILITY[s].search(p) for s in subjects) or len(parts)==1 or
                    PRONOUN.search(p)) for p in parts)
        if scoped:
            subject=subjects[0] if len(subjects)==1 else "facility"
            separate=[subject] if len(subjects)==1 and any(FACILITY[subject].search(p)
                      and not PAY.search(p) for p in parts) else []
            if comparison:
                separate.append("payment_methods")
            return unsupported_payment(db,turn,ctx,subject,hi,separate)

    # A reported missing item and a report-status enquiry are materially different.
    if (MISSING.search(raw) and DOCUMENT.search(raw) and not ACCESS.search(raw)
            and not REFERRAL.search(raw) and not word(r"identity|passport|proof|id|receipt|insurance|cancel").search(raw)
            and (set(known_topics)&{"documents","referral_papers","followup_papers"} or
                 word(r"old|previous|purani|purane|पुरानी|पुराने|forgot|left|भूल").search(raw))):
        # Missing possession + previous checklist is stronger evidence than
        # a model guess based on the word "report". No lookup was authorized.
        possession=word(r"at home|left|forgot\w*|lost|misplaced|cannot find|ghar|bhool\w*|nahi mil|nahin mil|घर|भूल|नहीं").search(raw)
        action=("forgotten_paperwork" if possession and (PAPER_CONTEXT.intersection(known_topics) or tools.FOLLOWUP.search(raw))
                else interpret(db,raw,ctx,["forgotten_paperwork","request_report_status"],prior))
        if action=="request_report_status":
            state.aside("reports",mode="clarify")
            return ("क्या आप रिपोर्ट की स्थिति जानना चाहते हैं या मुलाकात के लिए कागज़ पूछ रहे हैं?" if hi else
                    "Do you want to check a report or ask what to bring for your visit?")
        line=("पुराने कागज़ न हों तो मुलाकात हो सकेगी या नहीं, इसकी पुष्टि रिसेप्शन से करनी होगी।" if hi else
              "Reception can check whether the visit can go ahead without those papers.")
        return observe(db,turn,ctx,[],after=line,unresolved=["missing_papers"])

    # A visit in the background is not a request to start identification.
    # Disambiguate the caller's goal with Qwen once, then bind each
    # requested property to its own approved source on the commit pass.
    if (not subjects and not TRANSACTION.search(raw) and not ACCESS.search(raw)
            and not NEGATE.search(raw) and not CONTACT.search(raw) and not UNSUPPORTED_PRICE.search(raw)
            and not word(r"invoice|balance|my bill|address|insurance|chargeback|receipt|refund|status").search(raw)):
        timing=RELATIVE_TIME.search(normalized) and SETTLE.search(normalized)
        visit=bool(VISIT.search(normalized) or CONSULT.search(normalized))
        if timing and visit and not word(r"outstanding|operation|test|food|canteen|bill|surgery").search(normalized):
            return observe(db,turn,ctx,["consultation_fee"])
        if (ARRIVE.search(raw) and (visit or WHEN.search(raw)) and (ASK.search(raw) or "?" in turn.text)
                and not (PAPERS.search(raw) or REFERRAL.search(raw) or SHIFT.search(raw)
                         or word(r"late|miss|delayed|missed|lost|travel|duration|distance").search(raw))
                and (not set(tools.mentions(raw))-{"arrival"} or bool(WHEN.search(raw)))):
            act=interpret(db,raw,ctx,["arrival_instructions","ask_personal_appointment_time","directions"],prior)
            if act=="directions" and "directions" in tools.mentions(raw):
                return observe(db,turn,ctx,["directions"])
            if act=="ask_personal_appointment_time" or act=="unclear":
                if not word(r"should|early|advance|check in|chahiye|पहले|चाहिए").search(raw):
                    state.aside("arrival",mode="clarify")
                    return ("आप आने का समय पूछ रहे हैं या अपनी बुक की गई मुलाकात का समय?" if hi else
                            "Do you mean when to arrive, or the time of your booked visit?")
            return observe(db,turn,ctx,["arrival"])
    # A new weekday can qualify the preceding public timetable. Never
    # turn the guide into evidence that a particular clinician is available.
    day=_WEEKDAY.search(raw)
    hours_follow=(known_topics==["opd_hours"] and day and OPEN.search(raw)
                  and prior.get("playback") not in {"interrupted","suppressed"})
    general=CLINIC.search(raw) and (OPEN.search(raw) or (day and ASK.search(raw)))
    if (not subjects and (general or hours_follow) and not TRANSACTION.search(raw)
            and not word(r"consultant|named|doctor|डॉक्टर|डॉ|रिपोर्ट|रोग|fees?|रजिस्ट्रेशन|registration|lab|results?").search(raw)
            and not (word(r"dr|specific|specialist|appointment|book|my|next|available|slot|केवल|मेरा|मेरी|बुक").search(raw)
                     or ACCESS.search(raw) or FEE.search(raw) or PAPERS.search(raw))):
        # A schedule explicitly scoped to a department is not a general
        # outpatient schedule. Never promise a named doctor's availability.
        if word(r"dermatolog\w*|cardiolog\w*|eye|skin|orthop\w*|children|dental|ent|आँख|त्वचा").search(raw):
            return None
        return observe(db,turn,ctx,["opd_hours"])
    if len(subjects)==1 and FACILITY[subjects[0]].search(normalized) and not NEGATE.search(raw):
        if (OPEN.search(raw)
                and not FEE.search(raw) and not PAY.search(raw) and not PAPERS.search(raw)
                and not word(r"medicine availability|stock|available|buy|order|home delivery|deliver|admission").search(raw)
                and len(parts)==1 and (clock(turn.text.lower()) is not None or not tools.mentions(raw))):
            return observe(db,turn,ctx,[subjects[0]])

    if (1<len(parts)<=4 and not NEGATE.search(raw) and not ACCESS.search(raw)
            and (REFERRAL.search(raw) or FEE.search(raw) and PAPERS.search(raw)
                 or any(PAPERS.search(x) for x in parts) and sum(bool(ASK.search(x)) for x in parts)>1)
            and not any(TRANSACTION.search(x) for x in parts)):
        # A prefatory mention of a visit can set the subject without
        # authorizing a private task. Preserve every actual question.
        if (len(parts)>2 and not facets(parts[0]) and not FEE.search(parts[0]) and not REFERRAL.search(parts[0])
                and (memory.labels(parts[0],memory.ROLES)
                     or word(r"first|pehli|पहली").search(parts[0])) and not SHIFT.search(parts[0])
                and not word(r"book|cancel|when|where|which|what|why|kaise|kab|कब|कहाँ").search(parts[0])):
            parts=parts[1:]
        answer=compound(db,turn,ctx,parts,hi,prior)
        if answer:
            return answer

    # Pronouns can carry a prior party, never an authentication grant.
    # Scope how the guide can help without granting a room-specific permission.
    party=memory.labels(raw,memory.ROLES)
    pronoun=word(r"he|she|they|unko|उनको|वो").search(raw)
    if (word(r"accompany|sit|join|stay|come|enter|saath|साथ").search(raw)
            and word(r"with me|along|inside|mere saath|मेरे साथ").search(raw)
            and (party or pronoun) and not subjects and not TRANSACTION.search(raw)
            and not word(r"room|ward|overnight|surgery|theatre|icu|procedure|admit|night").search(raw)
            and ASK.search(raw)):
        return observe(db,turn,ctx,["companions"])
    if (ctx.field=="" and not ctx.declined and not ctx.suspended and not turn.interrupted
            and not NEGATE.search(raw) and not subjects
            and (SHIFT.search(raw) or (WHEN.search(raw) and word(r"different|another|other|alag|दूसरी|अलग").search(raw)))
            and (VISIT.search(raw) or WHEN.search(raw) and word(r"come|attend|scheduled|due").search(raw))
            and not word(r"cancel|doctor|name|specialist|payment|new|first|कैंसल|नया|नाम").search(raw)
            and not hospital_desk.purpose_of(raw) and not tools.mentions(raw)):
        action=interpret(db,raw,ctx,["reschedule_existing_visit","ask_policy","pause_conversation","new_visit"],prior)
        if action=="pause_conversation":
            state.aside("pause",mode="pause")
            return "जब आप तैयार हों, बताइए।" if hi else "Take your time. Let me know when you're ready."
        if action=="ask_policy":
            return observe(db,turn,ctx,["cancellation_policy"])
        # No mutation or identity request on a model suggestion. Require an
        # explicit new answer to start the ordinary verification process.
        state.aside("reschedule",mode="clarify")
        if action=="reschedule_existing_visit":
            state.record(expects="change_visit")
            return ("मुलाकात बदलने से पहले पहचान की पुष्टि करनी होगी। क्या हम शुरू करें?" if hi else
                    "To move your existing visit, I'll need to verify your details first. Would you like to start?")
        return ("क्या आप पहले से तय मुलाकात बदलना चाहते हैं या नई मुलाकात लेना चाहते हैं?" if hi else
                "Are you looking to move an existing appointment or arrange a new one?")
    return None
