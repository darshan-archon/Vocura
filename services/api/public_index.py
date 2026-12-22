"""Read-only, post-screening retrieval. No workflow or medical operations.

The public catalogue is small. Rank headings and hospital-supplied multilingual
search terms in memory, not patient notes. Suggestions are *not* facts. Only
dialogue_tools.read can speak an eligible, non-conflicting passage.
"""
import re
from collections import defaultdict
from difflib import get_close_matches

import dialogue_tools as tools
import knowledge
from speech_rules import surface

# Hand-written synonyms for concepts absent from the hospital's search index.
# Neither this vocabulary nor spelling suggestions touch the safety input.
SYNONYMS = {
    "documents": "documentation checklist paperwork papers कागज़",
    "canteen": "cafe snack bite canteen khaana chai refreshments",
    "pharmacy": "dispensary drugstore chemist",
    "arrival": "ahead beforehand early minutes पहले",
    "directions": "cab gate drop",
    "facilities": "restrooms washrooms toilets",
    "accessibility": "steps stairless wheelchair",
    "check_in": "reporting checkin",
    "companions": "guardian accompany companion saath",
    "visiting_hours": "ward visitors visiting milne",
    "registration": "registered signup registering",
    "billing_process": "receipts billing",
    "report_collection": "pickup collect collection लेने lene",
    "consultation_fee": "price charge charges kharcha consultation",
    "cancellation_policy": "cancelled cancellations rescheduling moved changed बदलने",
}
# Query words, appointment stages and shared service terms do not
# establish a topic by themselves. Keep distinct facility nouns.
IGNORE = tools.STOP | knowledge.HINDI_STOP | set("""
about access admission after allowed and another appointment appointments as ask asking
available batao before bhi booking bring call can cancellation change check clinic clinical
code coming confirmation counter credentials current day days desk details doctor driver
earlier entrance evening facility find first form forms free guide hai help here hours how in
inform information issue ka kahaan kahan kaise kaun ke ki kidhar kitna kya late liye lobby
location lost method mine minute moment more morning move my name need new notice number
office online only open or outpatient patient patients payment pehle people permission
personal phone place planning policy previous procedure process public ready reception record
refer reference referral referred registration registry regular report results room say se
service show someone status step summary support tak take tell the there time to today
together tomorrow under up verification visit visitor waiting wale weekend what when where who
with without you अभी अस्पताल आज करने कहाँ का के कॉल क्या चाहिए जानकारी दिखाना दिन नहीं नियम
पर्ची पहले प्रक्रिया फिर फोन बजे मदद मरीज मुझे मुलाकात में लिए लोग व्यक्ति समय साथ है हैं
""".split())
# A match on a category cannot establish pricing, equipment, permissions,
# operating hours, the contents of a specific record or any exception.
LIMIT = re.compile(
    r"\b(?:refund\w*|discount\w*|deposit|private|patient id|password|otp|pin|records?|"
    r"total|test fees?|cost of (?:a |the )?(?:test|scan)|results? ready|ready yet|"
    r"required to|guarantee\w*|personal|my (?:bill|results?|balance|claim|status)|"
    r"permitted|permission|exceptions?|waive|expired|availability|medical advice|skip|bypass)\b"
    r"|ओटीपी|निजी|मेरा बिल|बिना सत्यापन")
QUERY = re.compile(
    r"\b(?:what|what's|when|how|where|which|who|why|does|is|are|do|can|could|will|would|"
    r"need|find|looking|should|must|explain|details|tell|please|price|fee|cost|charges|timings?|first stop|"
    r"checklist|kahan|kaha|kidhar|kaise|kitn[aiye]|kya|batao|chalega|padega|hai)\b"
    r"|कितन|कैसे|कहाँ|क्या|चाहिए|बता|किधर|कब")
TIME = re.compile(
    r"\b(?:time|timings?|hours?|days?|when|open\w*|clos\w*|early|late|weekday\w*|"
    r"weekend\w*|sunday|evening|morning|baje|band|der|pehle)\b|कब|समय|बजे|पहले")
FEE = re.compile(r"\b(?:fees?|charges?|costs?|prices?|kharcha|rupees|set me back|how much)\b|फीस|शुल्क")
IN_PERSON = re.compile(r"\b(?:register\w*|registration|sign up|new patient)\b|पंजीकरण|रजिस्ट्रेशन")
REPEAT_REGISTRATION = re.compile(
    r"\b(?:returning|again|existing|already|previously|another|repeat|duplicate|"
    r"dobara|dubara|dobaara|phir|purana|purane)\b|दोबारा|दुबारा|फिर से|पुरान|पहले (?:से|भी|आ)|मौजूदा")
CONTROLS = re.compile(
    r"\b(?:book (?:me|a|an|my)|i (?:need|want|would like) (?:to )?(?:register|cancel|reschedule)|"
    r"(?:cancel|move|reschedule|change) (?:the|my|our|his|her|it)|booked|reserve|tomorrow at|"
    r"change my|actually|instead|meant|not|rather|refuse|dena|without verification)\b|"
    r"मत |नहीं|कर दो|बुक करो")
CANCEL = re.compile(r"\b(?:cancel\w*|reschedul\w*|(?:appointments?|slots?) (?:be )?(?:moved|changed))\b|बदलने|रद्द")
PROCEDURE = re.compile(r"\b(?:how|policy|process|procedure|work|kaise|verification|over the phone)\b|कैसे|तरीका|प्रक्रिया")
SUBJECT = re.compile(r"\b(?:report[s]?|results?)\b|रिपोर्ट")
COLLECT_ACTION = re.compile(r"\b(?:collect\w*|pickup|pick up|lene)\b|लेने")
COLLECT = re.compile(r"\b(?:pick ?up|collect\w*|where|counter|desk|lene)\b|लेने")
BILL = re.compile(r"\b(?:billing|bill counter|receipt[s]?|where (?:can|do) i pay)\b|बिलिंग|रसीद")
OPD = re.compile(r"\b(?:opd|outpatient[s]?)\b|ओपीडी")
ARRIVAL = re.compile(r"\b(?:early|ahead of time|minutes|before (?:my|the|an) (?:visit|appointment)|pehle|how soon|when should)\b|पहले")
CHECK_IN = re.compile(r"\b(?:check ?in|(?:outpatient|opd) reception|appointment reference|where do i report|first stop|on arrival)\b")
PAY = re.compile(r"\b(?:upi|cash|cards?|debit|credit|gpay|paytm)\b")
VISITORS = re.compile(r"\b(?:ward|visitors|visiting|milne|visit (?:a |the )?patient|family come to visit)\b")
# These topics have a safe public scope in addition to sensitive workflows.
PAYMENT_FAILURE = re.compile(
    r"\b(?:cards?|payment|upi|transaction)\b.{0,35}\b(?:fails?|failed|declined|rejected|doesn't work|not working)\b"
    r"|\b(?:failed|declined|rejected) (?:cards?|payment|transaction)\b")


def detail(text):
    """Distinguish purpose within a topic, never return private records."""
    if (re.search(r"\b(?:follow ?up|previous visit|old visit|last visit)\b",text)
            and re.search(r"\b(?:papers?|documents?|summary|paperwork|bring)\b",text)
            and not re.search(r"\b(?:report|collect|lost|missing|forgot|cannot|can't|without|pay|fee)\b",text)):
        return "followup_papers"
    if (re.search(r"\b(?:where|which counter|which desk)\b",text)
            and re.search(r"\b(?:pay|billing|payment)\b",text)
            and not (PAYMENT_FAILURE.search(text) or re.search(r"\b(?:online|fees?|parking|cards?|upi|cashless|reports?)\b",text))):
        return "billing_process"
    if re.search(r"\b(?:drop(?:ped|ping)? off|dropoff)\b",text) and re.search(
            r"\b(?:where|entrance|location|directions|cab|taxi|auto)\b",text) and not re.search(
            r"\b(?:forms?|samples?|blood|paperwork|documents?|report|insurance|parking|price|cost)\b",text):
        return "directions"
    if re.search(r"साथ.{0,23}(?:लोग|व्यक्ति|परिजन).{0,16}आ सक",text):
        return "companions"
    return None


def scope(text):
    if re.search(r"\b(?:show|carry|bring|take)\b.{0,28}\b(?:id|identification|papers|proof)\b",text) and not re.search(
            r"\b(?:lab|report|collect|claim|billing|insurance|cashless|card|medical)\b",text):
        return "documents"
    if re.search(r"\b(?:what (?:do i|should i|must i).{0,16}show|proof of identity)\b", text) and not (
            BILL.search(text) or SUBJECT.search(text) or IN_PERSON.search(text)):
        return "documents"
    if CHECK_IN.search(text) and not COLLECT_ACTION.search(text) and not ARRIVAL.search(text):
        return "check_in"
    if SUBJECT.search(text):
        return "report_collection" if COLLECT.search(text) else None
    if re.search(r"\b(?:children|child|minor|kids?)\b",text) and re.search(
            r"\b(?:parent|guardian|accompanied|alone)\b",text) and not re.search(
            r"\b(?:consent|operation|surgery|insurance|treatment|records?|sign)\b",text):
        return "companions"
    if CANCEL.search(text) and PROCEDURE.search(text):
        return "cancellation_policy"
    if IN_PERSON.search(text) and not re.search(r"\b(?:lost|forgot|policy)\b",text):
        return "registration_policy" if REPEAT_REGISTRATION.search(text) else "registration"
    if BILL.search(text):
        return "payment_methods" if PAY.search(text) and "receipt" not in text else "billing_process"
    if ARRIVAL.search(text) and re.search(r"\b(?:reach|come|show up|slot|check in|appointment|arriv\w*|visit|get there)\b",text):
        return "arrival"
    if CHECK_IN.search(text) or re.search(r"पहले कहाँ|\bfirst stop\b", text):
        return "check_in"
    if VISITORS.search(text) and TIME.search(text):
        return "visiting_hours"
    if OPD.search(text) and TIME.search(text) and not FEE.search(text):
        return "opd_hours"
    if re.search(r"\b(?:chemist|pharmacy|dispensary|medicine counter)\b", text):
        return "pharmacy"
    if re.search(r"\b(?:canteen|cafeteria|cafe|food)\b", text):
        return "canteen"
    if re.search(r"\b(?:stairs|steps)\b", text) and re.search(r"\b(?:enter|entry|entrance|andar)\b",text):
        return "accessibility"
    if ((FEE.search(text) or ("paying" in text and "consultation" in text)) and
            (OPD.search(text) or re.search(r"\b(?:doctor|visit|consulta\w*|consult)\b|डॉक्टर", text))):
        return "consultation_fee"
    return None


def closed_subject(text):
    """Resolve approved public categories for an already-closed facility question.
    Never use a partial match here to decide whether a safety screen is needed.
    """
    if (LIMIT.search(text) or CONTROLS.search(text) or len(text)>120 or
            re.search(r"\b(?:and|or|aur|complaint|why|stock|collect|book|bus|free|find out|refill|claim)\b|और",text)):
        return None
    topic = scope(text)
    if FEE.search(text) and topic != "consultation_fee" and not (topic == "arrival" and "how much" in text):
        return None
    if topic in {"opd_hours","arrival","check_in","registration","registration_policy","consultation_fee","documents"}:
        if topic=="consultation_fee" and re.search(
                r"\b(?:department|specialist|dermatolog\w*|lab|parking|registration|test|room|cashless|scan|"
                r"dr|surgery|pharmacy|admission|medicine|procedure|food|canteen|taxi|ambulance)\b", text):
            return None
        return topic
    if FEE.search(text):
        return None
    if re.search(r"\b(?:lifts?|elevators?)\b",text):
        return "lifts" if not TIME.search(text) else None
    if re.search(r"\b(?:restrooms?|washrooms?|toilets?|drinking water)\b",text):
        return "facilities" if not TIME.search(text) else None
    if topic in {"canteen","pharmacy"} and re.search(
            r"\b(?:when|hours?|close|closed|open|opening|time|where|is there|which floor|how late)\b",text):
        return topic
    return None


def restricted(text, scoped):
    """A record mentioned as background is not itself a request to read it.

    Restrict the exception to an unambiguous question about repeating
    registration. Preserve the original text for safety, privacy and planning.
    """
    if (scoped == "registration_policy" and
            re.search(r"\b(?:should|must|need to|have to|do we|do i|kya|zaroori)\b|क्या|ज़रूरी", text)
            and not re.search(r"\b(?:find|lookup|look up|show|read|access|get|check|verify|delete|"
                              r"edit|update|change|open|send|number|id|details|status|dob)\b|\d|@", text)):
        text = re.sub(r"\b(?:has|have|had) (?:an? )?(?:existing |previous |old )?record\b", "", text)
    return LIMIT.search(text)


def sources(db, language):
    lang = "hi" if language == "hi-IN" else "en"
    # The requested language is required for playback. Keywords from the
    # other language help with code-switching, never supply the answer.
    rows = db.execute(f"""SELECT fact_key,lang,heading,search_terms,passage
        FROM knowledge_sections s WHERE fact_key=ANY(%s) AND (
            ({knowledge.ELIGIBLE}) OR ({knowledge.ELIGIBLE}))
        ORDER BY fact_key,lang,doc_id,heading""",(sorted(tools.PUBLIC),lang,
                                             "en" if lang=="hi" else "hi")).fetchall()
    by_key = defaultdict(set)
    labels = {}
    terms = defaultdict(set)
    for key, locale, heading, tags, passage in rows:
        if locale == lang:
            by_key[key].add(passage)
            labels[key] = heading[:80]
        terms[key].update(surface(heading+" "+tags).split())
    labels = {k:v for k,v in labels.items() if len(by_key[k])==1}
    words = defaultdict(set)
    for key in labels:
        aliases = set(SYNONYMS.get(key,"").split()) | tools.RELATED.get(key,set())
        for token in (terms[key] | aliases) - IGNORE:
            if len(token)>2:
                words[token].add(key)
    return labels,words


def candidates(text, labels, words):
    """Return a bounded list of current public keys. Never rewrite a transcript."""
    hits = defaultdict(float)
    for token in set(text.split()) - IGNORE:
        near = token
        if near not in words and len(token)>=6 and token.isascii() and token.isalpha():
            match = get_close_matches(token, words.keys(), n=2, cutoff=.83)
            if match and all(words[option] == words[match[0]] for option in match):
                near = match[0]
        # The verb "bring" on its own also applies to people. Count
        # transliterated forms as document cues only when asking what to bring.
        if near in {"lana", "laana", "laane", "lane"} and not re.search(r"\bkya\b", text):
            continue
        for key in words.get(near,()):
            hits[key] += (1 if token==near else .8)/len(words[near])
    # Only explicit follow-up and referral questions should include their
    # extra papers. A verb like 'bring' is not a request to disclose data.
    if "documents" in hits and not tools.PARTY.search(text) and not tools.COMPANY.search(text):
        hits.pop("companions", None)
    if not tools.FOLLOWUP.search(text):
        hits.pop("followup_papers",None)
    if not tools.REFERRAL.search(text):
        hits.pop("referral_papers",None)
    for key in ("booking_policy","registration_policy","report_collection","cancellation_policy","billing_process",
                "registration","check_in","visiting_hours","opd_hours","consultation_fee"):
        hits.pop(key,None)
    scoped = scope(text)
    if scoped and scoped in labels:
        hits[scoped] += 3
    return {k:labels[k] for k in sorted(hits,key=lambda k:(-hits[k],k))[:4] if hits[k]>=.5}
