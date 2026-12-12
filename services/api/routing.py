"""Conservative administrative routing. Clinical questions always go to staff."""
import re
import unicodedata

URGENT = re.compile(
    r"\b(chest pain|can(?:not|'t) breathe|struggling to breathe|difficulty breathing|"
    r"heavy bleeding|bleeding heavily|passed out|unconscious|emergency|urgent|distress|"
    r"saans nahi(?:n)?|seene mein dard)\b|सांस नहीं|साँस नहीं|सीने में दर्द|बेहोश|आपातकाल"
)
STAFF = re.compile(r"\b(staff|human|nurse|front desk|real person|speak to someone|receptionist se)\b|इंसान|कर्मचारी|नर्स")
CLINICAL = re.compile(r"\b(dosage|diagnos\w*|symptoms?|treatment|medicat\w*|prescri\w*|pain|fever|dose|bleeding|bukhar|dawai)\b|दर्द|बुखार|दवाई")
# Questions asking the hospital to interpret, diagnose or advise, however they are framed (also "does the guide say ...").
CLINICAL_QUESTION = re.compile(
    r"\b(?:what do i have|what(?:'s| is) wrong with me|what could this be)\W*$"
    r"|\b(?:what does|what do|explain|interpret)\b.{0,32}\b(?:report|reports|results?|scan|x-?ray|test)\b.{0,16}\b(?:mean|means|say|show|indicate)\b"
    r"|\b(?:explain|interpret)\b.{0,16}\b(?:my|the) (?:\w+ )?(?:reports?|results?|scan|x-?ray)\b"
    r"|\bis (?:this|it|that) (?:serious|dangerous)\b"
    r"|\bis my (?:reports?|results?|scan|x-?ray|test) (?:normal|abnormal|serious|bad|ok|okay|fine)\b"
    r"|\bwhich (?:medicines?|tablets?|drugs?|pills?|medications?)\b(?!\s+(?:(?:should|do|can|shall|must|will|would) i |to )(?:bring|carry)\b)"
    r"|\bwhat (?:should i |can i |do i |to )?take for (?!(?:my |the |an? )?(?:appointments?|visits?|check|registration|id|proof|documents?|papers?))"
    r"|\b(?:double|increase|reduce|skip|change) (?:my|the) (?:doses?|medicines?|tablets?|dosage)\b"
    r"|\bshould i (?:stop|start|continue|keep|carry on) (?:taking|my (?:medicines?|tablets?|pills?))\b"
    r"|\b(?:can|may|should) i (?:take|have|use|combine|mix)\b(?!\s+(?:my |the |all )?(?:medicines?|medications?|tablets?|pills?|drugs?) with me (?:at|to|during|for)\b).{0,30}\b(?:medicines?|medicat\w*|doses?|tablets?|pills?|drugs?|paracetamol|antibiotics?|painkillers?|aspirin|ibuprofen|syrup|insulin)\b"
    r"|\bkaun\w* (?:si |sa )?(?:dawai|dawaai|dawa|dava|goli|tablet)\b|\breport (?:ka|ke) (?:kya )?matlab\b"
    r"|कौन.{0,12}(?:दवा|गोली)|रिपोर्ट (?:का|के) (?:क्या )?मतलब|रिपोर्ट (?:में|मे) क्या (?:है|आया|लिखा)"
    r"|मुझे क्या (?:बीमारी|हुआ) है|क्या बीमारी है|(?:क्या )?यह गंभीर है|(?:दवा|गोली|खुराक) (?:बंद|दोगुनी|दुगुनी|बढ़ा)"
)
NEGATION = re.compile(r"\b(no|without|denies|do not have|don't have|not an?|not)\s+$")


def handoff_reason(text):
    text = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())
    matches = list(URGENT.finditer(text))
    if any(not NEGATION.search(text[:m.start()]) for m in matches):
        return "Urgency or distress"
    if STAFF.search(text):
        return "Caller requested staff"
    if matches or CLINICAL.search(text) or CLINICAL_QUESTION.search(text):
        return "Clinical question for staff"
    return None
