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
NEGATION = re.compile(r"\b(no|without|denies|do not have|don't have|not an?|not)\s+$")


def handoff_reason(text):
    text = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())
    matches = list(URGENT.finditer(text))
    if any(not NEGATION.search(text[:m.start()]) for m in matches):
        return "Urgency or distress"
    if STAFF.search(text):
        return "Caller requested staff"
    if matches or CLINICAL.search(text):
        return "Clinical question for staff"
    return None
