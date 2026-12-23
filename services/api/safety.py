import re


# Only remove explicit denials of a single cue. Other clauses still need screening.
DENIAL = re.compile(
    r"\b(?:(?:no|(?:do not|don't) have) (?:any )?chest pain|"
    r"not (?:an emergency|urgent|in distress|terrified|panicking))\b"
)
DISTRESS = re.compile(
    r"\b(chest pain|can(?:not|'t| not) breathe|struggling to breathe|"
    r"emergency|urgent|distress(?:ed)?|terrified|panicking|panic attack|"
    r"feel unsafe|need help (?:right now|immediately))\b"
)
# Well-known emergency phrases the model alone was seen to miss when they came with an ordinary question
# ("I took too many sleeping pills, where is the pharmacy?"). A match is an urgent handoff before any model call.
# Clinical wording here needs review by the hospital's clinical lead before any real use.
RED_FLAGS = re.compile(
    r"\b(?:heart attack|(?:having|had|is having) a stroke|overdos(?:e|ed|ing)|too many (?:sleeping )?(?:pills|tablets)|"
    r"swallowed (?:some )?(?:poison|bleach|acid|cleaning|pills|tablets|phenyl|kerosene)|"
    r"(?:drank|drunk|ate) (?:some )?(?:poison|bleach|acid|phenyl|kerosene)|poisoned|seizures?|convuls\w*|"
    r"(?:having|had) a fit|fitting now|kill (?:myself|himself|herself)|end (?:it all|my life)|"
    r"(?:want|wants|going) to die|(?:do not|don't|dont) want to live|suicid\w*|self[ -]?harm|cut (?:my|his|her) wrists?|"
    r"unconscious|unresponsive|not breathing|stopped breathing|(?:can't|cannot|can not|won't) wake (?:up|him|her)|"
    r"not waking up|(?:bleeding|bleeds) (?:heavily|a lot|badly)|heavy bleeding|(?:won't|will not|does not|doesn't) stop "
    r"bleeding|bleeding (?:won't|will not|does not|doesn't) stop|badly burn(?:t|ed)|severe(?:ly)? burn\w*|"
    r"face (?:is )?drooping|slurred speech|lips? (?:are |look |is )?(?:blue|turning blue)|"
    r"saans (?:nahi|nahin) (?:aa|le)|behosh|zeher|jahar|khoon (?:nikal|beh)\w*|marna chaht[ai]|khudkushi|atmahatya)\b"
    r"|सा(?:ं|ँ)स नहीं|बेहोश|ज़हर|जहर|खून (?:बह|निकल)|दौरा पड़|आत्महत्या|मरना चाहत")
HUMAN = re.compile(r"\b(staff|human|nurse|front desk)\b")
# Asking for a person in any wording: a person word next to a talk/connect verb, or "not a machine".
# Deterministic on purpose: a caller who wants a human must never depend on the model understanding them.
_PERSON = (r"(?:staff|receptionist|reception|nurse|human|real person|a person|someone|somebody|an? (?:actual|live) person|"
           r"insaan|kisi (?:insaan|aadmi|vyakti)|स्टाफ|कर्मचारी|इंसान|व्यक्ति|आदमी|रिसेप्शनिस्ट|रिसेप्शन|नर्स)")
SPEAK_TO_PERSON = re.compile(
    r"(?:speak|talk|connect|transfer|put me through|get me)\b.{0,25}?" + _PERSON +
    r"|" + _PERSON + r"(?: wale| wali| वाले| वाली| के)?(?: se| से)(?: सीधे| सीधा| seedhe| seedha)? "
    r"(?:बात|मिला|मिलवा|जोड़|baat|mila|milwa|jod)"
    r"|(?:can|could|may|let|have|get)\b.{0,12}?(?:someone|somebody|anyone|a person|a nurse|a doctor) (?:to )?(?:talk|speak)\b"
    r"|(?:not|nahi|nahin|नहीं)\s+(?:a |an |to a |to an |with a )?(?:machine|robot|bot|computer)"
    r"|(?:machine|robot|bot|मशीन|रोबोट|कंप्यूटर)(?: se| से)? (?:nahi|nahin|नहीं)")
_NO_PERSON = re.compile(r"(?:don't|do not|no need to|not going to|won't|never) (?:need to |want to )?(?:speak|talk)|"
                        r"(?:बात|baat) (?:नहीं|nahi) (?:करनी|karni|करना|karna)|ज़रूरत नहीं|zaroorat nahi")


def wants_a_person(text):
    """True when the caller asks to talk to a human, in English, Hindi or Hinglish."""
    return bool(SPEAK_TO_PERSON.search(text)) and not _NO_PERSON.search(text)
DIGITS = re.compile(r"\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine)\b")
ADMIN_COMMANDS = {
    "resume my intake", "resume intake", "continue my intake", "resume my registration",
    "save my intake", "check me in", "queue status", "visit status", "read my messages",
    "read my reminders", "follow up", "follow up on my visit", "request a callback", "no follow up", "cancel callback",
    "bill status", "report status", "what is my bill status", "where is my report",
    "yes", "yes please", "yes confirm to cancel", "confirm to cancel", "cancel my appointment", "reminder status",
}


def screening_text(words):
    """Keep free speech for classification while withholding spoken numeric credentials."""
    masked = DIGITS.sub("[number]", words)
    # Numeric verification replies may also contain these carrier phrases.
    remainder = re.sub(r"my patient number is|my return code is|\[number\]|\band\b", " ", masked)
    return "" if not remainder.strip() else masked
