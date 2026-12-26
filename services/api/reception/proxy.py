"""Booking for a relative: did the caller say that the patient agreed? Closed words only, never a model.

A yes opens a new booking and nothing else. Existing visits, bills and reports keep their own code from the patient's phone.
SYNTHETIC DEMO POLICY: a hospital has to approve it before real use."""
import re

END = r"(?![\w\u0900-\u097f])"
START = r"(?<![\w\u0900-\u097f])"


def _any(pattern):
    return re.compile(f"{START}(?:{pattern}){END}")


GIVEN = r"permission|consent|अनुमति|इजाज़त|इजाजत|परमिशन|सहमति|ijazat|ijaazat|anumati"
NOT = r"no|not|nope|never|without|cannot|\w+n't|dont|doesnt|didnt|hasnt|havent|nahi|nahin|nai|mat|bina|नहीं|नही|ना|मत|बिना"
NEGATED = _any(NOT)
HEDGED = _any(r"maybe|perhaps|probably|think|guess|suppose|unsure|sure (?:if|whether)|shayad|lagta|शायद|लगता|will|would|might|later|baad|बाद")
YES = re.compile(r"(?:yes|yeah|yep|yup|sure|of course|certainly|absolutely|correct|haa?n|ji|bilkul|हाँ|हां|हा|जी|बिल्कुल|बिलकुल)" + END)
# "She has", "he knows about it", "unki permission hai".
SAYS_SO = _any(rf"i (?:do|have)(?: (?:her|his|their|the))?(?: (?:{GIVEN}))?|(?:she|he|they)(?: has| have)?(?: already)? (?:has|have|knows?|agreed|said yes|"
               rf"told me to|asked me(?: to)?|gave|given)|(?:{GIVEN}) (?:hai|di hai|है|दी है|दे दी)|(?:unko|unhe|unhein|उनको|उन्हें) (?:pata|maloom|पता|मालूम) (?:hai|है)|"
               r"(?:unhone|unhonne|उन्होंने) (?:bola|kaha|बोला|कहा)(?: hai| है)?")
# "No, my mother HAS given me permission": the no is to what the desk said. Only a complete statement counts.
CORRECTS = re.compile(rf"(?:(?:no|nahi|nahin|नहीं|नही) )*(?:"
                      rf"(?:she|he|they|my \w+)(?:'s| has| have)?(?: already)? (?:given|gave)(?: me)?(?: (?:her|his|their|the|full))?(?: {GIVEN})(?: (?:for|to|already) ?.*)?|"
                      rf"(?:i|we)(?:'ve| do)? (?:have|got)(?: (?:her|his|their|the|my \w+'s))?(?: {GIVEN})|"
                      rf"(?:(?:मेर[ीे]|meri|mere) )?\S+ (?:ने|ne) (?:मुझे |mujhe )?(?:{GIVEN}) (?:दी है|दे दी है|दे दी|di hai|de di hai|de di))")
_BUT = _any(r"but|if|unless|had|took|refused|no one|nobody|none|neither|except|लेकिन|पर|अगर|किसी|lekin|agar|kisi")
ASKING = re.compile(rf"\?\s*$|^(?:do|does|will|can|should|what|why|who|how|kyun|kyon|kya|क्यों|क्या)" + END)
# Said without being asked. "She doesn't know which doctor" is about something else.
DENIED = _any(rf"(?:{NOT}) (?:\S+ ){{0,3}}?(?:{GIVEN})|(?:{GIVEN}) (?:\S+ )?(?:{NOT})|"
              r"(?:doesn't|does not|don't|do not|doesnt) know (?:about (?:it|this)|i am|i'm|that i)")


def _clean(text):
    return " ".join(re.sub(r"[.,;!।]", " ", text.lower().replace("’", "'")).split())


WHY = re.compile(rf"^(?:but |and |लेकिन )?(?:why|kyun|kyon|क्यों|क्यूँ){END}|{START}why (?:do|are) you{END}")


def _corrects(said):
    rest = re.sub(r"^(?:(?:no|nahi|nahin|नहीं|नही) )+", "", said)
    return bool(CORRECTS.fullmatch(said)) and not (NEGATED.search(rest) or HEDGED.search(rest) or _BUT.search(said))


def says_so(text):
    """The caller says in so many words that the patient agreed. A bare yes is not enough."""
    said = _clean(text)
    return answer(text) == "yes" and bool(re.search(f"{GIVEN}|agreed|said yes|told me to", said))


def denied(text):
    """The caller says by themselves that the patient has not agreed."""
    said = _clean(text)
    if _corrects(said):
        return False
    return bool(DENIED.search(said)) and not ASKING.search(said)


def answer(text):
    """"yes", "no" or None (unclear) to the question whether the patient agreed. A doubt or a no anywhere is never a yes."""
    said = _clean(text)
    if not said or ASKING.search(said):
        return None
    if re.search(rf"{START}not (?:really )?sure{END}", said):
        return None
    if _corrects(said):
        return "yes"
    if NEGATED.search(said):
        return "no"
    if HEDGED.search(said):
        return None
    return "yes" if YES.match(said) or SAYS_SO.search(said) else None
