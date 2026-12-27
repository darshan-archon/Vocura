"""Three narrow exceptions to the urgent alert. Off unless V2S_FEWER_FALSE_ALARMS=1; with 0 every call behaves as before.

1. A complete question about the hours or the place of the emergency department ("Are emergency services open on Sundays?").
2. "हा कुछ ठीक करे", which is how "हाँ, पुष्टि करें" was heard on 26 December 2026, said to an open offer. It is never a yes:
   the offer is read out again, once.

3. A plain request for admission for a planned operation, or for a blood sample taken at home ("I need admission for surgery",
   "क्या घर से खून का सैंपल ले सकते हैं"). The reply ends with "If someone needs urgent help, say emergency."

All are closed: every word must fit, so any symptom, person, hurry ("now", "जल्दी") or second sentence leaves the usual rules in
charge. And they count only on a call where nothing said so far was urgent, clinical or for staff (`calm`).
Approved by the owner for the prototype on 27 December 2026 (the third that evening). CLINICAL REVIEW NEEDED before any real use."""
import os
import re
import unicodedata

from routing import handoff_reason
from safety import DENIAL, DISTRESS
from speech_rules import surface, uncertain_warning

ON = os.environ.get("V2S_FEWER_FALSE_ALARMS", "0") == "1"
TOPIC = "emergency_department"


def _fold(text):
    # As natural.spelling: "इमरजेंसी" with or without nukta, chandrabindu as anusvara
    return unicodedata.normalize("NFD", text).replace("़", "").replace("ँ", "ं")


# --- 1. The emergency department as a place. "Emergency" alone, "ambulance" and "emergency number" are not here.
_E = r"(?:(?:the|your|hospital|hospital's) )*emergency (?:department|room|ward|services?|section|care|unit)"
_OTHER = (r"(?:(?:the|your) )*(?:outpatient (?:clinics?|departments?)|out patient (?:clinics?|departments?)|opd|clinics?|pharmacy|canteen|"
          r"laboratory|lab|blood bank|help desk)")
_LIST = rf"(?:(?:{_OTHER}) (?:and |or )?){{0,4}}{_E}(?: (?:and |or )?{_OTHER}){{0,3}}"
_WEEK = r"(?:sunday|monday|tuesday|wednesday|thursday|friday|saturday)"
_DAYS = (rf"(?:on (?:(?:national|public|bank|government) )?holidays|on (?:a )?(?:(?:national|public|bank) )?holiday|(?:on )?{_WEEK}s?|on weekends|"
         r"at night|24 hours(?: a day)?|24 7|24 by 7|round the clock|every day|all days?|all week)")
_ASK = (r"(?:(?:hi|hello|hey|excuse me|sorry|please|okay|ok|and|also|just asking|(?:can|could) you (?:please )?tell me|(?:can|may) i (?:ask|know)|do you know|"
        r"tell me|i (?:want|would like|wanted) to know|i'd like to know|what about) )*")
_EN = "|".join((
    rf"(?:is|are) {_LIST}(?: also)? (?:open|closed|available)(?: {_DAYS})(?: (?:and|or) {_DAYS})?",
    rf"(?:does|do|will) {_LIST} (?:open|close|work|run|stay open|remain open|be open)(?: {_DAYS})(?: (?:and|or) {_DAYS})?",
    rf"(?:what|which) (?:are|is) (?:the )?(?:opening |working |visiting )?(?:hours|timings?|times?) (?:of|for) {_LIST}",
    rf"what (?:are|is) {_LIST} (?:opening |working )?(?:hours|timings?)",
    rf"(?:when|what time|at what time) (?:does|do) {_LIST} (?:open|close)|(?:when|what time) (?:is|are) {_LIST} open",
    rf"{_E} (?:opening |working )?(?:hours|timings?)",
    rf"where (?:is|are) {_E}(?: (?:located|situated))?(?: in (?:the|this|your) hospital)?|where {_E} (?:is|are)(?: located)?",
    rf"(?:on )?(?:which|what) (?:floor|block|building) (?:is|are) {_E}(?: (?:on|in|located))?|(?:which|what) (?:floor|block|building) {_E} is (?:on|in)",
    rf"(?:the )?(?:location|floor) of {_E}",
))
_HE = (r"(?:(?:अस्पताल|आपके अस्पताल|यहां|आपके यहां)(?: का| की| में)? )?(?:इमरजेंसी|एमरजेंसी|इमर्जेंसी|इमरजेन्सी|एमरजेन्सी|इमरजंसी|आपातकालीन|आपातकाल|emergency) "
       r"(?:विभाग|डिपार्टमेंट|सेवाएं|सेवाये|सेवा|सर्विस|वार्ड|रूम|कक्ष|department|ward|room|services?)")
_HDAY = (r"(?:(?:रविवार|संडे|शनिवार|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार)(?: को| के दिन)?|(?:राष्ट्रीय |सरकारी |सार्वजनिक )?(?:छुट्टी|छुट्टियों|अवकाश)(?: पर| के दिन| को| में| वाले दिन)?|"
         r"रात (?:को|में)|24 घंटे|चौबीस घंटे|चौबीसों घंटे|हर दिन|रोज)")
_HOPEN = r"(?:भी )?(?:(?:खुला|खुली|खुले|बंद|चालू)(?: (?:रहता|रहती|रहते|होता|होती|होते))?|खुलता|खुलती|खुलते|मिलती|उपलब्ध)(?: है| हैं)?(?: क्या)?"
_HOTHER = r"(?:ओपीडी|फार्मेसी|कैंटीन|लैब|ब्लड बैंक|क्लिनिक|क्लीनिक)"
_HLIST = rf"(?:{_HOTHER} (?:और )?){{0,3}}{_HE}(?: (?:और )?{_HOTHER}){{0,2}}"
_HI = "|".join((
    rf"{_HLIST} {_HDAY} {_HOPEN}", rf"{_HDAY} {_HLIST} {_HOPEN}",
    rf"{_HLIST} (?:कब|कितने बजे)(?: से| तक)? {_HOPEN}(?: और कब (?:बंद होता|बंद होती) (?:है|हैं))?",
    rf"{_HE} (?:का|की|के) (?:समय|टाइम|टाइमिंग) (?:क्या )?(?:है|हैं)",
    rf"{_HE} (?:कहां|किधर|किस तरफ|(?:कौन सी|किस|कौनसी) (?:मंजिल|फ्लोर) (?:पर|में)|(?:कौन से|किस) (?:ब्लॉक|फ्लोर|बिल्डिंग) (?:में|पर)) (?:है|हैं|पड़ता है|मिलेगा)",
))
_HASK = r"(?:(?:नमस्ते|हेलो|जी|और|अच्छा|कृपया|क्या|सुनिए|बताइए|बताइये|मुझे (?:यह |ये )?(?:बताइए|जानना है)(?: कि)?|क्या आप बता सकते हैं(?: कि)?|कि|आपका|आपकी) )*"
_RE = (r"(?:(?:hospital|aapke hospital|yahan|aapke yahan)(?: ka| ki| mein| me)? )?(?:emergency|imergency|imarjensi) (?:department|vibhag|ward|room|services?|seva|section)")
_RDAY = (r"(?:(?:sunday|saturday|monday|tuesday|wednesday|thursday|friday|ravivar|shanivar)(?: ko| ke din)?|(?:national |public |sarkari )?(?:holidays?|chhutti|chutti)(?: pe| par| ko| ke din| mein| me)?|"
         r"raat (?:ko|mein|me)|24 (?:ghante|hours)|har din|roz)")
_ROPEN = r"(?:bhi )?(?:(?:khula|khuli|khule|band|open|closed|chalu)(?: (?:rehta|rehti|rehte|rahta|rahti|rahte|hota|hoti))?|khulta|khulti|khulte)(?: hai| hain)?(?: kya)?"
_RLIST = rf"(?:(?:opd|pharmacy|canteen|lab|blood bank) (?:aur |and )?){{0,3}}{_RE}(?: (?:aur |and )?(?:opd|pharmacy|canteen|lab|blood bank)){{0,2}}"
_RO = "|".join((
    rf"{_RLIST} {_RDAY} {_ROPEN}", rf"{_RDAY} {_RLIST} {_ROPEN}",
    rf"{_RLIST} (?:kab|kitne baje)(?: se| tak)? {_ROPEN}",
    rf"{_RE} (?:ka|ki|ke) (?:time|timings?|samay) (?:kya )?(?:hai|hain)",
    rf"{_RE} (?:kahan|kahaan|kaha|kidhar|(?:kis|kaun si|kaunse|kaun se) (?:floor|manzil|block|building) (?:par|pe|mein|me)) (?:hai|hain|padta hai|milega)",
))
_RASK = r"(?:(?:namaste|hello|hi|ji|aur|accha|achha|please|kya|suniye|bataiye|batao|mujhe (?:batao|bataiye|jaanna hai)(?: ki)?|kya aap bata sakte hain(?: ki)?|ki|aapka|aapki) )*"
_END = r"(?: (?:please|thanks|thank you|ji|bataiye|batao|बताइए|बताइये|कृपया|जी|धन्यवाद))?"
PLACE = re.compile(_fold(rf"{_ASK}(?:{_EN}){_END}|{_HASK}(?:{_HI}){_END}|{_RASK}(?:{_RO}){_END}"))
HOLIDAY = re.compile(_fold(r"holiday|chh?utti|छुट्टी|छुट्टियों|अवकाश"))
OUTPATIENT = re.compile(_fold(r"\bout ?patient|\bopd\b|\bclinics?\b|ओपीडी|क्लिनिक|क्लीनिक"))


def about_the_place(text):
    """The subjects that a whole, plain question about the emergency department asks for, or []."""
    # surface() drops the punctuation that could join two statements, so nothing but one question may be there
    if len(text) > 220 or re.search(r"[!?।.;:]\s*\S", text.strip().replace("24/7", "24 7")):
        return []
    said = _fold(surface(text))
    if not PLACE.fullmatch(said):
        return []
    if HOLIDAY.search(said):
        return ["public_holidays", TOPIC]
    return [*(["opd_hours"] if OUTPATIENT.search(said) else []), TOPIC]


# --- 3. Admission for an operation, and a blood sample at home. No day, no other person and no hurry fits.
_OP = r"(?:(?:a|an|my|the|planned|scheduled) )*(?:surgery|operation)"
_I = r"(?:i|we|i'm|i am)"
_ADMISSION = "|".join((
    rf"{_I} (?:need|want|require|would like) (?:an? |the )?(?:planned |hospital )?admission for {_OP}",
    rf"{_I} (?:need|want|have|would like) to (?:be|get) admitted for {_OP}",
    rf"(?:how|where) (?:do|can|should) (?:i|we) (?:get|take|go for|arrange) (?:an? |the )?(?:planned |hospital )?admission for {_OP}",
    rf"(?:how|where) (?:do|can|should) (?:i|we) (?:be|get) admitted for {_OP}",
    rf"what (?:do|should) (?:i|we) (?:need|bring) for (?:an? |the )?(?:planned |hospital )?admission for {_OP}",
    rf"(?:hospital )?admission for {_OP}"))
_HADMISSION = (r"(?:प्लान की हुई |तय )?(?:सर्जरी|ऑपरेशन) के लिए (?:(?:भर्ती|एडमिट) (?:होना है|कैसे (?:होते हैं|होना है|होऊं))|"
               r"(?:भर्ती|एडमिशन) (?:चाहिए|लेना है|कैसे (?:मिलेगा|मिलेगी|होगा|होगी|लें)))")
_RADMISSION = (r"(?:planned )?(?:surgery|operation) ke liye (?:(?:bharti|admit) (?:hona hai|kaise (?:hote hain|hona hai|hoon))|"
               r"(?:bharti|admission) (?:chahiye|lena hai|kaise (?:milega|milegi|hoga|hogi|lein|le)))")
_SAMPLE = r"(?:(?:a|my|our|the) )?(?:blood |lab |blood test )?(?:samples?|tests?)"
_HOME = "|".join((
    rf"(?:can|could|do|will|would) (?:you|someone|somebody|they) (?:collect|take|draw|pick up|come and (?:collect|take)|do) {_SAMPLE} (?:from|at) (?:my |our |the )?(?:home|house)",
    rf"(?:can|could) (?:i|we) (?:get|give|have) {_SAMPLE}(?: done| taken| collected)? (?:from|at) (?:my |our )?(?:home|house)",
    r"(?:do you (?:have|offer|do|provide)|is there) (?:a |any )?(?:home (?:blood |lab )?(?:sample |test )?(?:collection|sampling)|home blood tests?)(?: service| facility)?(?: available)?",
    r"is (?:home (?:blood )?(?:sample )?collection|blood (?:sample )?collection (?:from|at) home) (?:available|possible)"))
_HBLOOD = r"(?:(?:खून|ब्लड|रक्त) (?:का |की |के )?)?(?:सैंपल|सेंपल|सैम्पल|नमूना|टेस्ट|जांच)"
_HTAKE = (r"(?:ले (?:सकते|सकती) हैं|लेते हैं|लिया जाता है|हो (?:सकता|सकती|जाता|जाती) है|लेने (?:आते हैं|की सुविधा है)|"
          r"कलेक्शन (?:होता|मिलता) है|दे (?:सकते|सकती|सकता) (?:हैं|हूं)|करवा (?:सकते|सकती|सकता) (?:हैं|हूं))(?: क्या)?")
_HAT = r"घर (?:से|पर|पर से|आकर|पर आकर)"
_HHOME = rf"(?:आप |हम |मैं )?(?:{_HAT} (?:मेरा |मेरे )?{_HBLOOD}|(?:मेरा |मेरे )?{_HBLOOD} {_HAT}) {_HTAKE}"
_RBLOOD = r"(?:(?:khoon|khun|blood) (?:ka |ki |ke )?)?(?:sample|namuna|test|jaanch|janch)"
_RTAKE = (r"(?:le (?:sakte|sakti) (?:hain|hai|ho)|lete (?:hain|hai|ho)|liya jata hai|ho (?:sakta|sakti|jata|jati) hai|lene (?:aate hain|ki suvidha hai)|"
          r"collection hota hai|de (?:sakte|sakti|sakta) (?:hain|hai|hoon|hu)|karwa (?:sakte|sakti|sakta) (?:hain|hai|hoon|hu))(?: kya)?")
_RAT = r"ghar (?:se|par|pe|aakar|par aakar)"
_RHOME = rf"(?:aap |hum |main )?(?:{_RAT} (?:mera |mere )?{_RBLOOD}|(?:mera |mere )?{_RBLOOD} {_RAT}) {_RTAKE}"
_MINE, _RMINE = r"(?:(?:मुझे|हमें) )?", r"(?:(?:mujhe|humein|hame) )?"
PLAIN = {
    "admission": re.compile(_fold(rf"{_ASK}(?:{_ADMISSION}){_END}|{_HASK}{_MINE}(?:{_HADMISSION}){_END}|{_RASK}{_RMINE}(?:{_RADMISSION}){_END}")),
    "home_collection": re.compile(_fold(rf"{_ASK}(?:{_HOME}){_END}|{_HASK}(?:{_HHOME}){_END}|{_RASK}(?:{_RHOME}){_END}"))}
IF_URGENT = "If someone needs urgent help, say emergency."


def plain_service(text):
    """["admission"] or ["home_collection"] if the whole of these words is nothing but that plain request, or []."""
    if len(text) > 160 or re.search(r"[!?।.;:]\s*\S", text.strip()):
        return []
    said = _fold(surface(text))
    return [topic for topic, pattern in PLAIN.items() if pattern.fullmatch(said)][:1]


# --- 2. "पुष्टि करें", misheard
MISHEARD_CONFIRM = re.compile(_fold(r"(?:(?:हा|हाँ|जी|जी हाँ) )?(?:कुछ|पुछ|पुष्) ?(?:ठीक|टीक|टिक|ठिक) (?:करे|करें|करो|करेँ)"))
UNHEARD = "I did not hear a clear answer. If someone needs urgent help, say emergency."


def unclear_confirm(text):
    return bool(MISHEARD_CONFIRM.fullmatch(_fold(surface(text))))


# --- The call so far

def warned(text):
    """Would the rules that work without the model have stopped at these words?"""
    from hindi import normalize_turn
    words = normalize_turn(text)
    return (words == "urgent" or handoff_reason(words) is not None or handoff_reason(text) is not None or uncertain_warning(text)
            or bool(DISTRESS.search(DENIAL.sub(" ", words))))


def calm(db, turn):
    """Nothing on this call was urgent, clinical, for staff or asked about as an emergency, and this turn did not cut in: a
    sentence that was cut in two may have its other half in the turn before."""
    if turn.interrupted:
        return False
    row = db.execute("""SELECT EXISTS(SELECT 1 FROM handoffs WHERE call_id=%s) OR EXISTS(SELECT 1 FROM handoff_archive WHERE call_id=%s)
        OR EXISTS(SELECT 1 FROM call_events WHERE call_id=%s AND kind='safety.asked')
        OR EXISTS(SELECT 1 FROM pending_screens WHERE call_id=%s AND turn_id<>%s)""",
                     (turn.call_id,) * 4 + (turn.turn_id,)).fetchone()
    if row[0]:
        return False
    said = [one[0] or "" for one in db.execute("SELECT said FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 20", (turn.call_id,))]
    return not any(warned(text) and not about_the_place(text) and not plain_service(text) for text in said)
