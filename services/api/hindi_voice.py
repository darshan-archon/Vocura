"""Hindi as it is spoken at a hospital desk. Not connected yet: see docs/v2s/PORT-WIRING.md.

The reviewed sentences (hindi_replies.txt) are exact but read like a form: "पूर्वाह्न 10:00 बजे भारतीय समय". Here the same
facts are put the way a receptionist says them, with fixed rules and no model. Sentences about emergencies, staff,
cancelling or saying yes are never reworded.
"""
from collections import Counter
import re

FIXED = re.compile(r"112|आपात|तुरंत|स्टाफ|कर्मचारी|नर्स|कहें|क्या मैं|क्या आप|रद्द|अनुमति|सहमति")
CLOCK = re.compile(r"(पूर्वाह्न|अपराह्न) (\d\d?):(\d\d) बजे")
WHEN = r"[^\s,]+वार \d+ [^\s,]+ को (?:सुबह|दोपहर|शाम|रात) [\d:]+ बजे"
RULES = [(re.compile(rough), everyday) for rough, everyday in (
    (r"([^\s,]+वार), (\d+ [^\s,]+), (?=(?:सुबह|दोपहर|शाम|रात) \d)", r"\1 \2 को "),
    (r"(?<=बजे) भारतीय समय\b", ""),
    (r"(?<=बजे) पर (?=है|ही |मिलेंगे|स्लॉट|उपलब्ध|अपॉइंटमेंट|देख|डॉ )", " "),
    (rf"^(.+?), (डॉ .+?) के पास ({WHEN}) स्लॉट है।$", r"\1 में \2 के पास \3 का समय खाली है।"),
    (r"मरीज(?=[\s।?,]|$)", "मरीज़"), (r"पंजीकरण", "रजिस्ट्रेशन"), (r"अनुस्मारक", "याद दिलाने का संदेश"),
    (r"^मरीज़ का पूरा नाम क्या है\?$", "मरीज़ का पूरा नाम बताइए।"),
    (r"^मरीज़ की जन्म तिथि क्या है\?$", "मरीज़ की जन्म तिथि बताइए।"))]


def _clock(match):
    hour, minute = int(match[2]), match[3]
    of_day = hour % 12 + (12 if match[1] == "अपराह्न" else 0)
    part = "सुबह" if 4 <= of_day < 12 else "दोपहर" if 12 <= of_day < 16 else "शाम" if 16 <= of_day < 20 else "रात"
    return f"{part} {hour}" + ("" if minute == "00" else ":" + minute) + " बजे"


def _sentence(formal, facts):
    if FIXED.search(formal):
        return formal
    said = timed = CLOCK.sub(_clock, formal)
    for rough, everyday in RULES:
        said = rough.sub(everyday, said)
    # A rule that loses a number or a name was wrong for this sentence. Say the reviewed one.
    kept = Counter(re.findall(r"\d+", said)) == Counter(re.findall(r"\d+", timed))
    return said if kept and all(fact in said for fact in facts if fact in formal) else formal


def spoken(text, facts=()):
    """`text` is reviewed Hindi from hindi.localize. `facts` are the names in it that must come out letter for letter."""
    return " ".join(_sentence(part, facts) for part in re.split(r"(?<=[।?!])\s+", text))
