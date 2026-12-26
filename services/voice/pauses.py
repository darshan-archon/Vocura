"""How long to stay quiet after the caller stops, before taking it as the end of what they are saying.

One fixed pause is wrong for everybody: long enough for "my number is 98765 ... 43210" it makes "yes" feel like a bad
line, and short enough for "yes" it cuts people off in the middle of their number. The words themselves say which it is.
Pure: no LiveKit, no network. Nothing here is a decision about meaning, only about waiting.
"""
import re

QUICK, NORMAL, SHORT, LONG, DIGITS = 0.6, 0.8, 1.0, 1.7, 2.2

# Spoken alone these are whole answers.
WHOLE = re.compile(
    r"(?:(?:yes|yeah|yep|yup|ok|okay|sure|right|correct|please|thanks|thank you|that's right|that is right|that's correct|"
    r"yes please|yes that's right|go ahead|book it|sounds good|perfect|bye|goodbye|hello|hi|"
    r"haa?n|ha|haa?n ji|ji|ji haa?n|theek hai|thik hai|sahi hai|bilkul|dhanyavaad|shukriya|namaste|"
    r"हाँ|हां|जी|जी हाँ|जी हां|हाँ जी|हां जी|ठीक है|सही है|बिल्कुल|धन्यवाद|शुक्रिया|नमस्ते)\s*)+", re.I)
# Nobody ends a sentence on these; more is coming.
UNFINISHED = re.compile(
    r"(?:^|\s)(?:and|or|but|so|because|to|the|a|an|my|his|her|is|for|with|of|in|on|at|from|um+|uh+|hmm+|er+|like|if|that|"
    r"which|can|could|i|i'm|we|it's|actually|the number is|name is|"
    r"aur|ya|ki|ke|ka|ko|se|mein|lekin|matlab|kyunki|mera|meri|mere|agar|to|toh|"
    r"और|या|कि|की|के|का|को|से|में|लेकिन|मतलब|क्योंकि|मेरा|मेरी|मेरे|अगर|तो|मैं)$", re.I)
MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|"
         r"nov(?:ember)?|dec(?:ember)?|जनवरी|फ़रवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|सितम्बर|अक्टूबर|अक्तूबर|नवंबर|नवम्बर|दिसंबर|दिसम्बर)")
FULL_DATE = re.compile(rf"(?=.*{MONTH})(?=.*(?:^|\D)[0-3]?\d(?:st|nd|rd|th)?(?:\D|$))(?=.*(?:19|20)\d\d)|"
                       r"\b[0-3]?\d[-/. ][01]?\d[-/. ](?:19|20)\d\d\b", re.I | re.S)


# A clock time is a finished thought, not the start of a phone number.
CLOCK = re.compile(r"\b[0-2]?\d[:.][0-5]\d\b|\b[01]?\d\s*(?:a\.?m\.?|p\.?m\.?|o'?clock|baje|बजे)(?!\w)", re.I)


SPOKEN_DIGIT = re.compile(
    r"zero|oh|one|two|three|four|five|six|seven|eight|nine|शून्य|एक|दो|तीन|चार|पांच|पाँच|छह|छः|सात|आठ|नौ|[0-9०-९]",
    re.I)


def digits(text):
    text = CLOCK.sub(" ", text)
    return re.sub(r"\D", "", text.translate(str.maketrans("०१२३४५६७८९", "0123456789")))


def quiet_after(text, field=None):
    """Seconds of silence that end this turn. `field` is the number being asked for: phone, dob, new_dob, code or None."""
    text = " ".join(text.split())
    said = re.sub(r"[.,!?;:।…]+", " ", text).strip()
    said = " ".join(said.split())
    count = digits(text)
    parts = said.split()
    if field in (None, "phone", "code") and len(parts)>=3 and all(SPOKEN_DIGIT.fullmatch(w) for w in parts):
        # Only adjust endpointing. Keep every word for server verification.
        return QUICK if len(parts) in ((6,) if field=="code" else (10,12)) else DIGITS
    if field in ("dob", "new_dob") and FULL_DATE.search(text):
        return QUICK
    if field == "code" and len(count) == 6 or field in (None, "phone") and len(count) in (10, 12):
        return QUICK
    if field and count or 3 <= len(count) < 10 and not FULL_DATE.search(text) and len(said.split()) <= len(count) + 3:
        return DIGITS                      # in the middle of a number
    if WHOLE.fullmatch(said):
        return QUICK
    # ASR can punctuate a partial possessive as a finished question.
    if re.search(r"(?:^|\s)(?:my|your|our|mera|meri|mere|मेरा|मेरी|मेरे)$",said,re.I):
        return LONG
    if text.endswith("?") and len(said.split()) >= 3:
        return QUICK                       # a finished question; the recogniser only writes "?" once the sentence is complete
    if UNFINISHED.search(said):
        return LONG
    if text.endswith("?"):
        return QUICK
    if len(said.split()) <= 2:
        return SHORT                       # "No," is often followed by the rest of it
    return NORMAL
