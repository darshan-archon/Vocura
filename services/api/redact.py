"""What a caller said, made safe to keep in the call transcript staff can read.

To limit exposure of codes, birth dates and phone numbers, a turn is cleaned before it is
stored. The question the caller was answering decides most of it: the answer to "what is the date of birth" is kept
as "(date of birth)", the answer to "say the code" as "(code)". Anything else is cleaned by shape: a ten digit
number keeps its last four digits, a six digit number is a code, a date with a year is a date of birth. Seven digit
patient numbers (MRN) and booking references stay, because staff need them to find the record.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import spoken_time
from hospital_desk import ASK_CODE, ASK_DOB, ASK_DOB_AGAIN, ASK_YEAR, ASK_PHONE, ASK_PHONE_AGAIN, ASK_FIRST_HALF, MONTHS, NEW_OR_NOT, NOT_TEN, PARTIAL_PHONE
from hospital_desk import PHONE_WORDS, SPEAK_PHONE, TYPE_PHONE, WAIT_FOR_DIGITS
from returning import VERIFY

HIDDEN = "•"
DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")
DIGIT_WORDS = frozenset("""zero oh o one two three four five six seven eight nine double triple
    शून्य एक दो तीन चार पांच पाँच छह छः सात आठ नौ""".split())
HINGLISH_DIGITS = frozenset("""shunya jeero ek teen char chaar panch paanch chhe chhah che chah saat sat aath aat nau
    वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन जीरो ज़ीरो छे""".split())
# One of these says two digits: "ninety eight", "nineteen".
TENS = frozenset("""ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen
    twenty thirty forty fifty sixty seventy eighty ninety das""".split())
# "ten thirty eleven thirty or twelve": times offered or asked for, not a number. A bare hour only from ten to twelve,
# so a run of single digits can never pass as one.
CLOCK_TIMES = re.compile(
    r"(?:(?:(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) (?:ten|fifteen|(?:twenty|thirty|forty|fifty)(?: five)?)"
    r"|ten|eleven|twelve)(?: |$))+")
PHONE_PROMPTS = (ASK_PHONE, ASK_PHONE_AGAIN, ASK_FIRST_HALF, TYPE_PHONE, SPEAK_PHONE, NOT_TEN)
DOB_PROMPTS = (ASK_DOB, ASK_DOB_AGAIN, ASK_YEAR, NEW_OR_NOT)      # to the last one they may answer with another date
CODE_PROMPTS = (ASK_CODE, VERIFY)

MONTH = "|".join(sorted((re.escape(m) for m in MONTHS), key=len, reverse=True))
YEAR = r"(?:19|20)\d\d"
DATES = re.compile(
    rf"\b\d{{1,2}}\s*[/.-]\s*\d{{1,2}}\s*[/.-]\s*(?:{YEAR}|\d\d)\b"                       # 12/03/1985, 12-3-85
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MONTH})\.?,?\s+{YEAR}\b"            # 12 March 1985
    rf"|(?<![\w])(?:{MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+{YEAR}\b"                # March 12th, 1985
    rf"|\bborn\b[^.?!]*?\b{YEAR}\b",                                                     # born in 1985
    re.IGNORECASE)
# Take the whole run. Masking just the first ten digits can expose an adjacent code.
RUN = re.compile(r"(?<!\d)\+?\d(?:[\s,.\-‐‑–()]*\d){5,}(?!\d)")


EMAIL = re.compile(r"[\w.%+-]+@[\w.-]+\.\w+")


def _number(match):
    digits = re.sub(r"\D", "", match.group())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return HIDDEN * 6 + digits[-4:]
    if len(digits) == 6:
        return "(code)"
    if len(digits) == 8:  # a date of birth said as 12031985
        return "(date)"
    return match.group() if len(digits) == 7 else "(number)"


def _spoken_digits(text):
    """Count spoken and numeric fragments together, including ASR punctuation."""
    out, run = [], []
    count, repeat, spoken = 0, 1, False
    words = text.split() + [""]
    parts = [word.strip(",.!?:;।॥()[]").casefold() for word in words]
    for i, (word, part) in enumerate(zip(words, parts)):
        if part in ("double", "triple"):
            run.append(word)
            spoken = True
            repeat = 2 if part == "double" else 3
            continue
        # "do" is two in Hinglish, but only among other digit words: "what do 2410007 and ..." is English.
        two = part == "do" and any(p in HINGLISH_DIGITS or p in DIGIT_WORDS for p in parts[max(i - 1, 0):i] + parts[i + 1:i + 2])
        if two or part in DIGIT_WORDS or part in HINGLISH_DIGITS or part in TENS or part.isdecimal():
            run.append(word)
            spoken |= not part.isdecimal()
            count += repeat * (len(part) if part.isdecimal() else 2 if part in TENS else 1)
            repeat = 1
            continue
        # Purely numeric runs have already been processed by RUN. Preserve
        # seven-digit patient identifiers, including those spoken with spaces.
        short_code = count >= 4 and re.search(r"\b(?:pin|otp|code|confirmation|कोड)\b", " ".join(out[-4:]), re.I)
        said = " ".join(parts[i - len(run):i])
        if short_code or (count >= 6 and (spoken or count != 7) and not CLOCK_TIMES.fullmatch(said)):
            out.append("(number)")
        else:
            out.extend(run)
        run = []
        count, repeat, spoken = 0, 1, False
        out.append(word)
    return " ".join(out[:-1])


NUMBER_WORDS = DIGIT_WORDS | frozenset(PHONE_WORDS) | frozenset("""ten eleven twelve thirteen fourteen fifteen sixteen seventeen
    eighteen nineteen shunya ek teen char chaar panch paanch chhe che chah saat sat aath aat nau das twenty thirty forty fifty sixty seventy eighty ninety hundred thousand""".split())


def carries(text, prompt):
    """Does this reply to a private question hold any of the private answer? "I have not registered before" does not,
    and staff need to read it; anything with digits, number words or a month still does."""
    parts = [w.strip(",.!?:;।॥()[]'\"").casefold() for w in text.split()]
    numbers = sum(p in NUMBER_WORDS or any(c.isdigit() for c in p) for p in parts)
    if prompt == "phone":
        return numbers >= 2 or bool(re.search(r"\d\d", text))
    return numbers >= 1 or any(p in MONTHS for p in parts)


# Vocura reading a number back, on its own or after the name the caller gave with it ("Okay, for Asha. I heard 98450 ...")
READBACK = re.compile(r"(?:Okay, for [^.]+\. )?I heard ")


def redact(said, asked=""):
    """`said` cleaned for the transcript; `asked` is Vocura's reply the caller was answering (English)."""
    text = " ".join((said or "").translate(DEVANAGARI).split())
    if not text:
        return ""
    asked = asked or ""
    if spoken_time.names_a_visit(text, datetime.now(ZoneInfo("Asia/Kolkata")).date()):
        return text                     # "Tuesday 29 December at 11:30 AM": the time they want, whatever we had asked
    if (READBACK.match(asked) and "Is that right?" in asked
            and re.search(r"(?i)\b(?:digits|number|i meant)\b", text)):
        return "(phone number)"
    private = ("phone" if any(q in asked for q in PHONE_PROMPTS + tuple(PARTIAL_PHONE.values())) else
               "other" if any(q in asked for q in DOB_PROMPTS + CODE_PROMPTS + (WAIT_FOR_DIGITS,)) else "")
    if private and not carries(text, private):
        return text
    if asked.endswith(WAIT_FOR_DIGITS):
        # The pause may precede a short number fragment, DOB or code.
        return "(verification response)"
    if any(prompt in asked for prompt in DOB_PROMPTS):
        return "(date of birth)"
    if any(prompt in asked for prompt in CODE_PROMPTS):
        return "(code)"
    if any(prompt in asked for prompt in PARTIAL_PHONE.values()):
        return "(phone number)"
    if any(prompt in asked for prompt in PHONE_PROMPTS):
        digits = re.sub(r"\D", "", text)
        return HIDDEN * 6 + digits[-4:] if len(digits) >= 10 else "(phone number)"
    text = DATES.sub("(date)", EMAIL.sub("(email)", text))
    text = RUN.sub(_number, text)
    return _spoken_digits(text)


def spoken_back(reply):
    """Vocura's own line made safe for the transcript: it reads a phone number back to the caller ("I heard 98450
    12345"), which staff screens show only as its last four digits. Patient numbers and references stay."""
    text = DATES.sub("(date)", (reply or "").translate(DEVANAGARI))
    return _spoken_digits(RUN.sub(_number, EMAIL.sub("(email)", text)))
