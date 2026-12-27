"""Callers identify themselves by voice against the hospital system, in connected mode (hospital_link.py).

The receptionist asks for the mobile number registered with the hospital, reads it back, and asks for the
patient's date of birth, which the hospital checks. A family sharing a number is asked who the call is about, by
first name; names on file are never read out. A caller with no record is registered by voice (full name read back,
date of birth read back), and hears the new patient number. Bill and report status and cancelling need a six-digit code sent
by SMS to the number on file. Three failed dates of birth or codes hand the call to staff.

Once identified, the same call can book (the offer flow in main.py continues), hear its next appointment, move it
to another free slot in the same department, or cancel it.
"""
import difflib
import hmac
import os
import re
import secrets
import unicodedata
from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

import audit
import day_wait
import doctor_choice
import hospital_link
import natural
import resume
import waitlist
from reception import event_call
from returning import spoken

READY = object()  # identified just now for a booking: main.py goes on to offer a time

ASK_PHONE = "What mobile number should I check for the patient? Please say it one digit at a time."
ASK_PHONE_AGAIN = "Please say the ten digit mobile number, one digit at a time."
ASK_FIRST_HALF = "Please say the first five digits, then wait for me."
TYPE_PHONE = "You can type the full mobile number here or say staff for help."
SPEAK_PHONE = "Say staff for help, or say the first five digits slowly."
NOT_TEN = "That is not a ten digit mobile number. " + ASK_FIRST_HALF
ASK_DOB = "What is the patient's date of birth?"
ASK_DOB_AGAIN = "Please say the date of birth as day, month and year, for example, 12 March 1985."
ASK_CODE = "Please say the code, one digit at a time."
CODE_HELP = ("The code comes by text message to the number on the patient's record. If it has not come, reception can help. "
             "Say staff and I will ask reception to take over. " + ASK_CODE)
PARTIAL_PHONE = {n: f"I got {n} digits. Please say the last {10-n} digits." for n in range(3, 7)}
WAIT_FOR_DIGITS = "Of course. Take your time."
DIGIT_PROMPTS = (WAIT_FOR_DIGITS, ASK_PHONE, ASK_PHONE_AGAIN, ASK_FIRST_HALF, TYPE_PHONE, SPEAK_PHONE, NOT_TEN, ASK_DOB, ASK_DOB_AGAIN, ASK_CODE, *PARTIAL_PHONE.values())
ASK_NAME = "What is the patient's full name?"
ASK_WHO = "Please say the patient's first name."
CODE_LENGTH = "It has six digits and is not the patient number. "
NEW_HINT = "If the patient is new to the hospital, say new patient. "
NEW_REQUEST = re.compile(
    r"(?:(?:i am|i'm) (?:a )?)?(?:new patient|not registered|unregistered)|register me|"
    r"(?:main |mai )?(?:naya|nayi|new) patient(?: hu| hoon)?|"
    r"(?:mera )?registration (?:nahi|nahin) (?:hai|hua)|(?:मैं )?(?:नया|नई) (?:पेशेंट|मरीज)(?: हूँ| हूं)?|"
    r"(?:मेरा )?(?:रजिस्ट्रेशन|पंजीकरण) नहीं (?:है|हुआ)"
)
NO_PHONE = re.compile(
    r"(?:(?:i )?(?:don't have|do not have|have no) (?:a )?|no )(?:mobile|phone)(?: number)?|"
    r"(?:mere paas )?(?:phone|mobile|number) nahi hai|(?:मेरे पास )?(?:फोन|मोबाइल|नंबर) नहीं है"
)

CHECK = re.compile(r"\b(?:check|when is|what time is|tell me|details of) (?:my|the) (?:appointment|booking|visit)\b|"
                   r"\bmy (?:next )?appointment (?:time|details|date)\b|\bwhen is my (?:next )?(?:appointment|visit)\b"
                   r"|अपॉइंटमेंट (?:कब|कितने बजे) (?:है|हैं)|(?:अगला|मेरा) अपॉइंटमेंट (?:कब|कितने बजे)|अपॉइंटमेंट (?:की|का) (?:जानकारी|समय)"
                   r"|\bappointment kab hai\b")
RESCHEDULE = re.compile(r"\breschedule\b|\b(?:change|move|shift|postpone|prepone) (?:my |the )?(?:appointment|booking|visit)\b"
                        r"|अपॉइंटमेंट (?:को )?(?:बदल|आगे|पीछे|शिफ्ट|किसी और दिन)|(?:समय|तारीख|दिन|टाइम) बदल"
                        r"|\bappointment (?:badal|change kar|shift kar)")
CANCEL = re.compile(r"\bcancel (?:my|the) (?:appointment|booking|visit)\b|अपॉइंटमेंट (?:को )?(?:रद्द|कैंसल|कैंसिल|केंसल)"
                    r"|\bappointment (?:cancel|radd) kar")
BILL = re.compile(r"\bbill(?:ing)?(?: status)?\b|\binvoice\b|\bhow much (?:do i|to) pay\b|(?<![\u0900-\u097f])बिल(?![\u0900-\u097f])")
REPORT = re.compile(r"\breport status\b|\b(?:my|lab|test|blood) (?:reports?|results?)\b|मेरी रिपोर्ट|(?:जांच|जाँच|टेस्ट) की रिपोर्ट"
                    r"|रिपोर्ट (?:आ गई|आई|तैयार|कब)")
REGISTER = re.compile(r"\bnew patient\b|\bregister(?: me| as a patient)?\b|\bregistration\b")
LOOKUP = re.compile(r"\b(?:am i (?:already )?registered|find my (?:patient )?record|look up my record)\b")
# Yes and no as people say them: "yes, that's right", "that is correct", "haan ji, bilkul sahi", "no, that's wrong",
# "नहीं, गलत है". Every word must come from these lists, so a correction ("no, it's 98765 43210") is neither.
YES_WORDS = frozenset("""yes yeah yep yup correct right ok okay sure exactly absolutely perfect fine confirm confirmed
    haan haa ha han ji sahi theek thik bilkul हाँ हां जी सही ठीक बिल्कुल बिलकुल हा""".split())
NO_WORDS = frozenset("no nope wrong not incorrect nahi nahin galat mat नहीं नही गलत ना मत".split())
FILLER_WORDS = frozenset("""that that's thats is it it's its this one the number name all good go ahead please
    move change cancel book do shift keep as same leave
    i think hai है हैं वो यह ये सब कर करें कीजिए दीजिए दें दो करो बदल बदलें बदलिए बदलो बुक रद्द कैंसल रहने
    kar karo kijiye dijiye de do badal rehne""".split())


def answer_words(words):
    tokens = words.replace(",", " ").split()
    if not tokens or any(t not in YES_WORDS | NO_WORDS | FILLER_WORDS for t in tokens):
        return None
    if any(t in NO_WORDS for t in tokens):
        return "no"
    return "yes" if any(t in YES_WORDS for t in tokens) else None


class _Answer:
    def __init__(self, kind):
        self.kind = kind

    def fullmatch(self, words):
        return answer_words(words) == self.kind


YES, NO = _Answer("yes"), _Answer("no")
SENSITIVE = {"reschedule", "cancel", "bill", "report"}
WORD_DIGITS = {"zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
               "six": "6", "seven": "7", "eight": "8", "nine": "9"}
MONTHS = {name: number for number, names in enumerate([
    ("january", "jan", "जनवरी"), ("february", "feb", "फरवरी", "फ़रवरी"), ("march", "mar", "मार्च"),
    ("april", "apr", "अप्रैल", "अप्रेल"), ("may", "मई"), ("june", "jun", "जून"), ("july", "jul", "जुलाई"),
    ("august", "aug", "अगस्त"), ("september", "sep", "sept", "सितंबर", "सितम्बर"), ("october", "oct", "अक्टूबर"),
    ("november", "nov", "नवंबर", "नवम्बर"), ("december", "dec", "दिसंबर", "दिसम्बर")], start=1) for name in names}


# ------------------------------------------------------------------ reading what was said

def digits(words):
    """The digits in a spoken number: '9 8 7', 'nine eight seven', 'double nine'."""
    tokens, out = re.findall(r"[a-z]+|\d+", words.lower()), []
    repeat = 1
    for token in tokens:
        if token in ("double", "triple"):
            repeat = 2 if token == "double" else 3
            continue
        value = token if token.isdigit() else WORD_DIGITS.get(token, "")
        out.append(value * repeat if len(value) == 1 else value)
        repeat = 1
    return "".join(out)


# Only for a mobile-number question. Never interpret transliterations as
# identity codes, dates, consent or a name. Full readback still precedes lookup.
PHONE_WORDS = {
    **WORD_DIGITS, **dict(zip("जीरो वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन".split(), "0123456789")),
    "एइट": "8", "एऐट": "8", "फाईव": "5", "जिरो": "0", "छ": "6", "पाच": "5",
}
PHONE_LEAD = re.compile(r"^(?:i said|i just said|मैंने कहा|maine kaha|(?:my |the )?(?:(?:phone|mobile) )?number(?: is)?|it is|it's|"
                        r"(?:मेरा )?(?:फोन |मोबाइल )?नंबर(?: है)?|(?:mera )?(?:phone |mobile )?number hai) ")


REMAINDER = re.compile(r"(?:(?:the )?rest (?:is|are)|(?:the )?remaining digits are|baaki|baki|बाकी) (.+)")


def phone_piece(words, *, continuation=False):
    """Accept only a complete sequence of literal digits and digit words."""
    text = natural.spelling(words).strip()
    if not continuation:
        text = PHONE_LEAD.sub("", text)
    text = text.removesuffix(" है").split()
    if not text or any(t not in PHONE_WORDS and not re.fullmatch("[0-9]+", t) for t in text):
        return ""
    return "".join(PHONE_WORDS.get(t, t) for t in text)


def garbled_phone(words):
    """Mostly digit words with one or two the recognizer got wrong. Ask again: the missing digit is never guessed."""
    tokens = PHONE_LEAD.sub("", natural.spelling(words).strip()).split()
    known = sum(t in PHONE_WORDS or t.isdigit() for t in tokens)
    return known >= 5 and 1 <= len(tokens) - known <= 2


def phone_number(words):
    found = phone_piece(words) or digits(words)
    if len(found) == 12 and found.startswith("91"):
        found = found[2:]
    if len(found) == 11 and found.startswith("0"):
        found = found[1:]
    return found if len(found) == 10 and found[0] in "6789" else None


_UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_ORDINALS = ("zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
             "fifteenth sixteenth seventeenth eighteenth nineteenth").split()
_HINDI = ("शून्य एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस "
          "चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस "
          "इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन "
          "सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरेसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर "
          "चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी "
          "नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()
NUMBER_WORDS = {**{w: n for n, w in enumerate(_UNITS)}, **{w: n for n, w in enumerate(_ORDINALS)},
                **{w: n for n, w in enumerate(_HINDI)}, "oh": 0, "पाँच": 5, "छः": 6, "पन्द्रह": 15, "अठाईस": 28,
                **{w: 10 * n for n, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split(), 0) if n > 1},
                "twentieth": 20, "thirtieth": 30, "hundred": 100, "सौ": 100, "thousand": 1000, "हज़ार": 1000, "हजार": 1000}
# Other spellings the speech recogniser writes ("दो हज़ार अट्ठारह", "उन्नीस सौ छ्यासठ").
NUMBER_WORDS.update({w: n for n, words in {
    18: "अट्ठारह अठ्ठारह", 22: "बाइस", 23: "तेइस", 27: "सत्ताइस", 28: "अट्ठाइस अठाइस", 31: "इकत्तीस", 42: "बियालीस",
    46: "छयालीस छियालिस", 58: "अठ्ठावन अठावन", 63: "तिरसठ", 64: "चौसठ", 65: "पैसठ", 66: "छ्यासठ छयासठ", 67: "सरसठ",
    69: "उन्हत्तर", 78: "अठत्तर", 79: "उनासी उनयासी", 91: "इक्यानबे", 92: "बानबे", 93: "तिरानबे", 94: "चौरानबे",
    95: "पचानबे", 96: "छियानबे", 97: "सत्तानबे", 98: "अट्ठानबे", 99: "निन्यानबे"}.items() for w in words.split()})
FOLDED_NUMBERS = {natural.spelling(w): n for w, n in NUMBER_WORDS.items()}


def number_word(token):
    """The value of a number said as a word, whatever the nukta or chandrabindu spelling; None for any other word."""
    return NUMBER_WORDS.get(token, FOLDED_NUMBERS.get(natural.spelling(token)))


def _compose(nums):
    if not nums:
        return 0
    if 1000 in nums:
        i = nums.index(1000)
        head, tail = _compose(nums[:i]), _compose(nums[i + 1:])
        return None if head is None or tail is None else (head or 1) * 1000 + tail
    if 100 in nums:
        i = nums.index(100)
        head, tail = _compose(nums[:i]), _compose(nums[i + 1:])
        return None if head is None or tail is None or tail >= 100 else (head or 1) * 100 + tail
    if len(nums) == 1:
        return nums[0]
    if len(nums) == 2 and nums[0] == 0:
        return nums[1]  # "oh five" in "nineteen oh five"
    if len(nums) == 2 and 20 <= nums[0] < 100 and nums[0] % 10 == 0 and nums[1] < 10:
        return nums[0] + nums[1]  # twenty one
    rest = _compose(nums[1:])
    if 10 <= nums[0] <= 99 and rest is not None and rest < 100:
        return nums[0] * 100 + rest  # nineteen fifty five
    return None


def spoken_numbers(text):
    """Numbers said in words become digits: 'third', 'twenty first', 'nineteen fifty five', 'two thousand and one',
    'उन्नीस सौ पचपन', '2 हज़ार अठारह'. A run of digits alone is left as it is ('12 3 1985')."""
    out, run = [], []

    def flush():
        if run and any(not t.isdigit() for t in run):
            nums = [int(t) if t.isdigit() else number_word(t) for t in run if t != "and"]
            value = _compose(nums)
            if value is None or value > 2100:
                for cut in (1, 2):  # "third nineteen ninety": a day, then a year
                    day, year = _compose(nums[:cut]), _compose(nums[cut:])
                    if day and year and day <= 31 and 1900 <= year <= 2100:
                        out.extend([str(day), str(year)])
                        break
                else:
                    out.extend(run)
            else:
                out.append(str(value))
        else:
            out.extend(run)
        run.clear()

    for token in text.split():
        if number_word(token) is not None or (token.isdigit() and len(token) <= 2) or (token == "and" and run):
            run.append(token)
        else:
            if run and number_word(run[-1]) in (100, 1000) and token not in MONTHS and re.search(r"[^\W\d_]", token):
                out.extend(run)  # "उन्नीस सौ <a word we do not know>": the year is unfinished, so guess none
                run.clear()
            flush()
            out.append(token)
    flush()
    return " ".join(out)


VISIT_WORDS = re.compile(r"\b(?:appointments?|visits?|bookings?|book|slots?|move|reschedule|shift|change|come|see|badal\w*)\b|"
                         r"अपॉइंटमेंट|अपाइंटमेंट|बुक|बदल|मिलना|दिखाना", re.IGNORECASE)
BIRTH_WORDS = re.compile(r"\b(?:born|birth\w*|dob|janm\w*|paida)\b|जन्म|पैदा", re.IGNORECASE)


def date_of_birth(words, today=None):
    """A date of birth said as '12 March 1985', 'March 12th, 1985', 'third of February nineteen ninety', '12 3 1985'
    or '12031985'."""
    today = today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    text = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", words.lower())
    text = spoken_numbers(re.sub(r"[,.]", " ", text))
    text = re.sub(r"\b(?:of|the|on|born|date|birth|is|my|it|was|in|year)\b|[,./-]", " ", text)
    tokens = text.split()
    numbers = [t for t in tokens if t.isdigit()]
    month = next((MONTHS[t] for t in tokens if t in MONTHS), None)
    day = year = None
    if month and len(numbers) >= 2:
        small = [int(n) for n in numbers if len(n) <= 2]
        large = [int(n) for n in numbers if len(n) == 4]
        day, year = (small[0] if small else None), (large[0] if large else None)
    elif not month:
        joined = "".join(numbers)
        if len(numbers) >= 3 and len(numbers[-1]) == 4:
            day, month, year = int(numbers[0]), int(numbers[1]), int(numbers[-1])
        elif len(joined) == 8:
            day, month, year = int(joined[:2]), int(joined[2:4]), int(joined[4:])
    try:
        born = date(year, month, day)
    except (TypeError, ValueError):
        return None
    if not date(1900, 1, 1) <= born <= today:
        return None
    # "Move my appointment to 24 December 2026", said on the 25th, is a visit. Only a recent date can be meant as one.
    if (today - born).days < 366 and VISIT_WORDS.search(words) and not BIRTH_WORDS.search(words):
        return None
    return born


NAME_LEAD = re.compile(r"^(?:no|nahi|नहीं)?,?\s*(?:call me|my name is|the name is|name is|her name is|his name is|"
                       r"the patient is|it'?s|it is|मेरा नाम|उनका नाम|मरीज का नाम|नाम)\s+", re.IGNORECASE)


def full_name(words):
    """A name said on its own or as 'my name is ...' / 'the name is ...' / 'it's ...'."""
    text = NAME_LEAD.sub("", words.strip())
    text = re.sub(r"\s+(?:है|हैं|please)$", "", text)
    parts = text.split()
    if not 1 <= len(parts) <= 4 or any(
            unicodedata.category(c)[0] not in "LM" and c not in "'-." for part in parts for c in part):
        return None
    return " ".join(p[:1].upper() + p[1:] for p in parts)


DEVANAGARI = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                      "k kh g gh n ch chh j jh n t th d dh n t th d dh n p f b bh m y r l v sh sh s h l".split()))
VOWELS = dict(zip("अआइईउऊएऐओऔािीुूेैोौंँ", "a a i i u u e ai o au a i i u u e ai o au n n".split()))


def sounds(name):
    """A rough sound key of a first name, the same for 'Asha' and 'आशा', for telling a family's names apart."""
    out = []
    for index, ch in enumerate(unicodedata.normalize("NFC", name.lower()).replace("़", "")):
        if ch in DEVANAGARI:
            nxt = name[index + 1] if index + 1 < len(name) else ""
            out.append(DEVANAGARI[ch] + ("" if nxt in VOWELS or nxt == "्" or not nxt else "a"))
        elif ch in VOWELS:
            out.append(VOWELS[ch])
        elif ch.isalpha():
            out.append(ch)
    key = "".join(out)
    for a, b in (("aa", "a"), ("ee", "i"), ("oo", "u"), ("w", "v"), ("ph", "f"), ("z", "j"), ("q", "k"), ("y", "i")):
        key = key.replace(a, b)
    key = re.sub(r"([bcdfgjklmnprstv])h", r"\1", key)
    key = re.sub(r"(.)\1+", r"\1", key)
    return key.rstrip("a") or key


def match_name(said, candidates):
    """The one candidate whose first name sounds like a word the caller said, else None."""
    words = [w for w in re.split(r"\s+", said) if w]
    scores = []
    for candidate in candidates:
        key = sounds(candidate["first_name"])
        best = max((difflib.SequenceMatcher(None, key, sounds(w)).ratio() for w in words), default=0)
        scores.append((best, candidate["id"]))
    scores.sort(reverse=True)
    if scores and scores[0][0] >= 0.75 and (len(scores) == 1 or scores[1][0] < scores[0][0] - 0.15):
        return scores[0][1]
    return None


def spaced(number):
    return " ".join(number)


def grouped(phone):
    return spaced(phone[:5]) + ", " + spaced(phone[5:])


# ------------------------------------------------------------------ the conversation

def session(db, call):
    return db.execute("""SELECT stage, purpose, phone, candidates, patient, name, born, code_digest, failures,
        target, new_slot FROM hospital_sessions WHERE call_id=%s FOR UPDATE""", (call,)).fetchone()


def save(db, call, **values):
    columns = ", ".join(f"{k}=%s" for k in values)
    db.execute(f"UPDATE hospital_sessions SET {columns}, updated_at=now() WHERE call_id=%s",
               [Jsonb(v) if k == "candidates" else v for k, v in values.items()] + [call])


def begin(db, call, purpose, request=None):
    """Start identifying the caller; the request that started it ("move my appointment to Friday") is kept for after."""
    db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,request) VALUES (%s,'phone',%s,%s)
        ON CONFLICT (call_id) DO UPDATE SET stage='phone', purpose=excluded.purpose, phone=NULL, candidates=NULL,
        patient=NULL, name=NULL, born=NULL, failures=0, code_digest=NULL,code_until=NULL, target=NULL, new_slot=NULL, request=excluded.request,
        verified_subject=NULL,
        updated_at=now()""", (call, purpose, request))
    db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (call,))
    return ASK_PHONE


def agreed(words):
    return bool(YES.fullmatch(words)) or natural.offer_reply(words) == "yes confirm"


# An acknowledgement to a readback is not blanket authority to cancel or
# move a visit. Accept only an unqualified yes or that exact operation.
CHANGE_YES = re.compile(
    r"(?:(?:yes|yeah|yep|yup|sure|ok|okay|correct|right|confirm|confirmed|absolutely|haan|han|ha|"
    r"ji haan|जी हां|हां|हा|बिल्कुल|ठीक है|सही है)"
    r"(?: please| confirm| go ahead| do it| that'?s right| that is correct| sahi hai| जी| सही है)?|"
    r"go ahead|please do|हां पुष्टि करें|जी हां सही है)")
CHANGE_LEAD = r"(?:yes|yeah|ok|okay|(?:ji )?haan(?: ji)?|(?:जी )?हां(?: जी)?) (?:please )?"
CHANGE_ACTION = {
    "cancel": re.compile(CHANGE_LEAD + r"(?:cancel (?:it|that|my appointment)|(?:रद्द|कैंसल) (?:करें|कर (?:दो|दें|दीजिए|दीजिएगा))|"
                         r"cancel (?:karo|kar (?:do|dein|dijiye)))(?: please)?"),
    "move": re.compile(CHANGE_LEAD + r"(?:(?:move|change|shift|reschedule) (?:it|that|my appointment)|"
                       r"बदल (?:दें|दो|दीजिए|दीजिएगा)|badal (?:do|dein|dijiye))(?: please)?"),
}


def change_consent(stage, words):
    text = natural.spelling(words)
    return bool(CHANGE_YES.fullmatch(text) or CHANGE_ACTION[stage].fullmatch(text))


def retire_change(db, call):
    """A previous spoken proposal cannot survive a change of call ownership."""
    db.execute("""UPDATE hospital_sessions SET stage='done',target=NULL,new_slot=NULL,
        code_digest=NULL,code_until=NULL,original_slot=NULL,updated_at=now()
        WHERE call_id=%s AND stage IN ('move','cancel','code') AND purpose IN ('cancel','reschedule')""", (call,))


# ---- What an event call's memory changes in the desk's own columns (reception/event_desk.py)

LAST_DIGITS = re.compile(r"(?:(?:no|nope|sorry|actually|it|the number) )*(?:the )?(?:last (?:(?P<count>one|two|three|four|five|[1-5]) )?"
                         r"digits? (?:is|are|should be)|(?:it )?ends? (?:in|with)|ending (?:in|with)) (?P<digits>.+)")
COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def corrected_phone(words, phone):
    """The number that was read back with its last digits replaced, or None unless the whole sentence says exactly that."""
    said = LAST_DIGITS.fullmatch(natural.spelling(words))
    new = said and phone_piece(said["digits"], continuation=True)
    if not new or len(new) > 5 or not phone:
        return None
    count = said["count"] and COUNTS.get(said["count"], int(said["count"]) if said["count"].isdigit() else 0)
    if count and count != len(new) or not count and "digit " in words and len(new) != 1:
        return None
    return phone[:-len(new)] + new


NAME_PART = r"([A-Z][a-z]+)"
SWAPPED = re.compile(rf"(?:(?:No|Nope|Sorry|Actually),? )?(?:[Ii]t'?s |[Ii]t is )?{NAME_PART},? not {NAME_PART}\.?")
SWAPPED_BACK = re.compile(rf"(?:(?:No|Nope|Sorry|Actually),? )?[Nn]ot {NAME_PART}[,.]? (?:[Ii]t'?s |[Ii]t is )?{NAME_PART}\.?")
ONE_PART = re.compile(rf"(?:\w+,? )?(?:[Tt]he |[Hh]er |[Hh]is |[Mm]y )?(first name|surname|last name|family name) is {NAME_PART}\.?")


def corrected_name(heard, name):
    """The name that was read back with one part replaced, or None. A part that was never read back replaces nothing."""
    heard, parts = heard.strip().replace("\u2019", "'"), (name or "").split()
    if found := SWAPPED.fullmatch(heard):
        new, old = found.groups()
    elif found := SWAPPED_BACK.fullmatch(heard):
        old, new = found.groups()
    elif (found := ONE_PART.fullmatch(heard)) and len(parts) > 1:
        new, old = found[2], parts[0] if found[1] == "first name" else parts[-1]
    else:
        return None
    matching = [i for i, part in enumerate(parts) if part.casefold() == old.casefold()]
    if len(matching) != 1:
        return None
    return " ".join(new if i == matching[0] else part for i, part in enumerate(parts))


def read_back(db, call, words, heard):
    """A detail that was read back and then corrected in part: read the corrected one back. It needs its own yes."""
    stage, phone, name = db.execute("SELECT stage,phone,name FROM hospital_sessions WHERE call_id=%s",
                                    (call,)).fetchone() or (None, None, None)
    if stage == "confirm_phone" and (number := corrected_phone(words, phone)):
        save(db, call, phone=number, failures=0)
        return f"I heard {grouped(number)}. Is that right?"
    if stage == "confirm_name" and (full := corrected_name(heard, name)):
        save(db, call, name=full, failures=0)
        return f"I have the name as {full}. Is that right?"
    return None


def say_again(db, call):
    """The detail that is waiting for a yes, read out once more."""
    stage, phone, name, born = db.execute("SELECT stage,phone,name,born FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    if stage == "confirm_dob":
        return born_back(born)
    return (f"I heard {grouped(phone)}." if stage == "confirm_phone" else f"I have the name as {name}.") + " Is that right?"


def born_back(born):
    """A new patient's date of birth, read back: a wrong one would lock them out of their own record at the next call."""
    return f"I have the date of birth as {born.day} {born:%B %Y}. Is that right?"


def ask_afresh(db, call):
    """What was read back is wrong: ask for it again, as after a plain no."""
    stage = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
    if stage == "confirm_phone":
        save(db, call, stage="phone", phone=None, failures=0)
        return ASK_PHONE_AGAIN
    if stage == "confirm_name":
        save(db, call, stage="name", name=None, failures=0)
        return "Please say the full name again."
    if stage == "confirm_dob":
        save(db, call, stage="new_dob", born=None, failures=0)
        return ASK_DOB_AGAIN
    return REASK.get(stage)


def drop_offer(db, call):
    db.execute("""UPDATE calls SET offered=NULL,slot_choices=NULL,offer_expires_at=NULL,wants_day=NULL
        WHERE id=%s AND offered IS NOT NULL""", (call,))


def forget_patient(db, call):
    """The call is now about another person, whose identity has not been checked."""
    drop_offer(db, call)
    db.execute("UPDATE calls SET his_patient=NULL WHERE id=%s", (call,))
    db.execute("""UPDATE hospital_sessions SET verified_subject=NULL,patient=NULL,code_digest=NULL,code_until=NULL,
        target=NULL,new_slot=NULL,stage=CASE WHEN stage IN ('move','cancel','code') THEN 'done' ELSE stage END
        WHERE call_id=%s AND verified_subject IS NOT NULL""", (call,))


def close_identity(db, call):
    """Stop asking who the patient is, and forget what was heard for it. Nothing that was verified changes."""
    db.execute("""UPDATE hospital_sessions SET stage='done',phone=NULL,candidates=NULL,name=NULL,born=NULL,failures=0,updated_at=now()
        WHERE call_id=%s AND stage IN ('phone','confirm_phone','who','dob','name','confirm_name','new_dob','confirm_dob')""", (call,))


def restart_identity(db, call, purpose=None, request=None):
    """Ask for the phone number again if a record was being chosen for someone else, or for another `purpose`. Returns for
    what, or None."""
    row = db.execute("""SELECT purpose,request,stage FROM hospital_sessions WHERE call_id=%s
        AND stage IN ('phone','confirm_phone','who','dob','name','confirm_name','new_dob','confirm_dob')""", (call,)).fetchone()
    if not row:
        return None
    changed = purpose not in (None, row[0])
    if row[2] == "phone" and not changed:
        return None
    db.execute("UPDATE calls SET his_patient=NULL WHERE id=%s", (call,))
    begin(db, call, *((purpose, request) if changed else row[:2]))
    return purpose if changed else row[0]


# Whose record is asked for. Only the words that own the record count: "cancel my appointment, my mother is ill" is the caller's.
RECORD = (r"(?:(?P<report>reports?|results?|रिपोर्ट)|(?P<bill>bills?|बिल)|"
          r"(?P<visit>appointments?|visits?|bookings?|अपॉइंटमेंट|अपाइंटमेंट|बुकिंग))(?![\w'\u0900-\u097f])")
WORD = r"[^\s\d.,;?!।']+"
OF = r"(?:(?: ji| जी)? (?:ki|ka|ke|की|का|के))"
OWN = r"(?:my|our|meri|mere|mera|hamari|hamare|apni|apne|मेरी|मेरे|मेरा|हमारी|हमारे|अपनी|अपने)"
BETWEEN = rf"(?:(?!(?:{OWN}|i|is|was|not|ill|sick|the|cancel|book|move|change|ki|ka|ke|की|का|के|baad|pehle|saath|paas|wajah|बाद|पहले|साथ|पास) ){WORD} ){{0,2}}?"
THEIRS = (r"(?:her|his|him|their|them|she|he|they|uski|uska|uske|unki|unka|unke|"
          r"उसकी|उसका|उसके|उनकी|उनका|उनके)")
NOT_PEOPLE = frozenset(natural.spelling(word) for word in rf"""it that this what who when where there here how let she he one
    i my our your meri mere mera hamari hamare apni apne aapki aapke aapka iski iska iske kis kiski is us in un
    today yesterday tomorrow day week month year morning afternoon evening night weekend last next first aaj kal parso parson
    monday tuesday wednesday thursday friday saturday sunday {" ".join(MONTHS)}
    patient doctor doctors dr sahab hospital clinic department lab pharmacy reception appointment visit booking bill report
    test tests blood sugar thyroid urine scan xray ray mri ct ecg echo ultrasound covid dengue malaria eye heart
    karne karna karni lene dene milne dikhane jane jaane aane करने लेने देने मिलने दिखाने जाने आने
    jaanch janch jaach khoon peshab dawai ilaaj
    मेरी मेरे मेरा हमारी हमारे अपनी अपने आपकी आपके आपका इसकी इसका इसके किस इस उस आज कल परसों दिन हफ्ते महीने सुबह शाम
    सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार मरीज डॉक्टर साहब अस्पताल विभाग लैब अपॉइंटमेंट बुकिंग बिल रिपोर्ट
    जांच टेस्ट खून शुगर थायराइड पेशाब दवाई एक्सरे""".split())
VISIT_VERB = tuple((purpose, re.compile(natural.spelling(pattern))) for purpose, pattern in (
    ("cancel", r"\bcancel|\bradd\b|रद्द|कैंसल|कैंसिल|केंसल"),
    ("reschedule", r"\b(?:reschedul|move|change|shift|postpone|prepone|badal)|बदल|शिफ्ट"),
    ("check", r"\b(?:check|when|what time|status|details|tell me|kab|kitne baje)\b|कब|कितने बजे")))


@lru_cache(maxsize=1)
def _owned():
    from reception import extract  # it reads through this module
    kin = "(?:" + "|".join(rx.pattern for rx in extract.KIN.values()) + ")"
    forms = (
        rf"(?<!\S)(?P<who>{WORD})(?:'s|{OF}) {BETWEEN}{RECORD}",  # my mother's lab report, Asha ki report
        rf"(?P<who>{kin}) (?:(?:lab|blood|test) )?(?!\w+s\b){RECORD}",  # my mother report
        rf"{RECORD} (?:of|for) (?:(?:the|my|our) )?(?P<who>(?:\w+ )?{kin}|{THEIRS})(?!\S*')",  # the report of my mother
        rf"{RECORD} (?:{WORD} ){{0,3}}?(?P<who>{WORD}){OF}(?: liye| naam| लिए| नाम)?"
        r"(?= (?:hai|chahiye|batao|dikhao|do|please|है|चाहिए|बताओ|दो)| *(?:$|[.,?!।]))",  # report chahiye mummy ki
        rf"(?<!\S)(?P<who>{THEIRS}) {BETWEEN}{RECORD}",  # her report
        r"\bhow much (?:do|does|did) (?P<who>.+?) (?:owe\b|have to pay\b(?! (?:for|to)\b))(?P<bill>)")
    lead = rf"(?:(?:{OWN}|the) (?:\w+ )?)?(?:{kin}(?:'s|{OF})? (?:(?:and|or|aur|ya|और|या) )?(?:{OWN} )?)*$"
    return [re.compile(natural.spelling(form)) for form in forms], re.compile(natural.spelling(lead))


def _owners(raw, match, lead):
    """The relatives in the words that own the record: "them" for a pronoun, "relative" for a name we do not know."""
    from reception import extract
    who = match["who"]
    if re.fullmatch(natural.spelling(THEIRS), who):
        return ["them"]
    if re.match(r"[ -]in[ -]law", raw[match.end("who"):]):
        return ["relative"]
    named = extract.people(lead.search(raw[:match.start("who")])[0] + who)
    return named or ([] if who.split()[-1] in NOT_PEOPLE or who == "we" else ["relative"])


def record_of(text, words):
    """(what is asked for, the relatives whose record it is) if these words ask about the report, bill or visit of someone."""
    from reception import extract
    raw = " ".join(natural.spelling(text.lower().replace("’", "'")).split())
    if re.match(r"(?:where|how do i get|which floor|which counter)\b", raw) or re.search(r"\b(?:kahan|kidhar)\b|कहां|किधर", raw):
        return None, []
    raw = re.sub(rf"\b(?:dr|doctor)\b\.? (?:(?!{OWN} ){WORD} )?(?!{OWN} ){WORD}(?='s|{OF} )", "doctor", raw)
    forms, lead = _owned()
    for form in forms:
        for match in form.finditer(raw):
            owners = _owners(raw, match, lead)
            purpose = next(name for name in ("report", "bill", "visit") if match.groupdict().get(name) is not None)
            if purpose == "visit":
                purpose = None if extract.NEGATED.search(raw) else next((p for p, verb in VISIT_VERB if verb.search(raw)), None)
            if owners and purpose:
                return purpose, owners
    of_name = re.search(r"\b(report|bill)s? of ([A-Z][a-z]+)\b", text)
    if of_name and of_name[2].lower() not in NOT_PEOPLE:
        return of_name[1], ["relative"]
    purpose = purpose_of(words)
    return purpose if purpose in ("report", "bill", "check", "reschedule", "cancel") else None, []


def prefer(db, call, preferences):
    """Copy memory's preferences to the columns the booking flow reads. A doctor or department must be in the catalogue."""
    wanted, forgotten = preferences["wanted"], preferences["forgotten"]
    rows = doctor_choice.catalogue(db)
    chosen = next((row for row in rows if row[0] == wanted.get("doctor")), None)
    group = [row[0] for row in rows if wanted.get("department") in (row[1].lower(), row[3])]
    group = [clinic for clinic in group if clinic not in wanted.get("not_doctor", [])] or group
    clinic, state = db.execute("SELECT clinic,doctor_choice FROM calls WHERE id=%s", (call,)).fetchone()
    if chosen:
        clinic, state = chosen[0], "named"
    elif group and (clinic not in group or state not in ("any", "named") or "doctor" in forgotten):
        clinic, state = clinic if clinic in group else group[0], "any"
    # An offered time belongs to its doctor. With another one it is no offer, and the database refuses the pair.
    db.execute("""UPDATE calls SET offered=NULL,slot_choices=NULL,offer_expires_at=NULL
        WHERE id=%s AND offered IS NOT NULL AND clinic IS DISTINCT FROM %s""", (call, clinic))
    db.execute("""UPDATE calls SET clinic=%s, doctor_choice=%s, slots_asked=true,
        preferred_date=CASE WHEN %s THEN NULL ELSE coalesce(%s::date,preferred_date) END,
        period=CASE WHEN %s THEN 'any' ELSE coalesce(%s,period) END WHERE id=%s""",
               (clinic, state, "day" in forgotten, wanted.get("day"), "period" in forgotten, wanted.get("period"), call))


def store_offer(db, call, clinic, starts, expires):
    db.execute("""UPDATE calls SET clinic=%s,offered=%s::timestamp,slot_choices=ARRAY[%s::timestamp],
        offer_expires_at=%s::timestamptz,wants_day=NULL WHERE id=%s""", (clinic, starts, starts, expires, call))


def pending_change(db, call):
    return bool(db.execute("""SELECT 1 FROM hospital_sessions WHERE call_id=%s
        AND stage IN ('move','cancel')""", (call,)).fetchone())


# Asked in general ("how do I collect my lab report", "can I pay my bill online"): the hospital guide answers, without an identity check.
HOW_TO = re.compile(r"\bhow (?:do|can|could|should|would|will|to)(?: i| we)? (?:get|collect|receive|pick up|download|pay|settle)\b(?!.*\bstatus\b)"
                    r"|\bcan (?:i|we) pay\b|\b(?:talk|speak) (?:to|with) (?:the |your |someone in |somebody in )*billing\b"
                    r"|\b(?:bill|reports?)\b.*\b(?:kaise|kahan?|kidhar)\b|(?:बिल|रिपोर्ट).*कैसे (?:मिल|ले|भर|जमा|दे|चुका)")


def purpose_of(words):
    if re.match(r"(?:where|how do i get|which floor|which counter)\b", words) or re.search(r"कहाँ|कहां|किधर", words):
        return None  # directions ("where do I pay my bill") are for the hospital guide
    if CANCEL.search(words):
        return "cancel"
    if RESCHEDULE.search(words):
        return "reschedule"
    if CHECK.search(words):
        return "check"
    if HOW_TO.search(words):
        return None
    if REPORT.search(words):
        return "report"
    if BILL.search(words):
        return "bill"
    if LOOKUP.search(words):
        return "identify"
    if NEW_REQUEST.fullmatch(words) or REGISTER.search(words):
        return "book"
    return None


def only_a_name(words, heard):
    """True when a reply to "what is the name?" is nothing but a name. Every word must be one no booking or question
    uses; in English the recogniser's capitals must mark each word as a name, and a single word without "my name is"
    is not enough (the first word of any sentence is capitalised); in Hindi, which has no capitals, "मेरा नाम" is
    needed. Anything else is free speech and goes through the intent model."""
    if not full_name(words):
        return False
    led = bool(NAME_LEAD.match(words.strip()))
    rest = re.sub(r"\s+(?:है|हैं|please)$", "", NAME_LEAD.sub("", words.strip())).split()
    if any(natural.fold(word) in natural.QUESTION_VOCAB for word in rest):
        return False
    said = re.sub(r"\s+(?:है|हैं|please)$", "", NAME_LEAD.sub("", re.sub(r"[^\w\s'.-]", " ", heard).strip()), flags=re.I).split()
    if any(re.search(r"[\u0900-\u097f]", word) for word in rest):
        return led
    return (led or len(rest) >= 2) and len(said) == len(rest) and all(word[:1].isupper() for word in said)


# Booking language is not an answer to "Is that your name/number?".
READBACK_ACTIONS = frozenset("""move change cancel book shift keep leave reserve take
    बदल बदलें बदलिए बदलो बुक रद्द कैंसल रहने badal rehne""".split())


def confirms_identity(stage, words):
    return readback_yes(stage, words) or (
        agreed(words) and not READBACK_ACTIONS.intersection(words.split()))


def readback_yes(stage, words):
    """Acknowledge a specific readback only. Never booking or cancellation consent."""
    subject = {"confirm_phone": r"(?:mobile |phone )?number", "confirm_name": r"(?:full )?name",
               "confirm_dob": r"(?:date of birth|birth ?da(?:te|y))"}.get(stage)
    return bool(subject and re.fullmatch(
        rf"(?:(?:yes|yeah|correct) )?(?:that's|thats|that is|this is) my {subject}(?: yes)?", words))


CODE_LEAD = re.compile(r"^(?:(?:yes|ok|okay|sorry|जी|हाँ) )?(?:(?:the |my )?(?:code|otp)(?: is|'s)?|it is|it's|(?:mera )?(?:code|otp) hai|(?:मेरा )?(?:कोड|ओटीपी)(?: है)?) ")


def plain_answer(db, call, words, heard=""):
    """True for a digits, date, yes/no or name-only answer to the question just asked: nothing in it needs screening.
    Any other free speech still goes through the intent model."""
    row = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    stage = row and row[0]
    if NEW_REQUEST.fullmatch(words) or NO_PHONE.fullmatch(words) or readback_yes(stage, words):
        return True
    if stage == "phone" and (continuation := REMAINDER.fullmatch(words)):
        return bool(phone_piece(continuation[1], continuation=True))
    if stage in ("phone", "confirm_phone"):
        return (bool(phone_number(words)) or agreed(words) or bool(NO.fullmatch(words))
                or (stage == "phone" and 3 <= len(phone_piece(words)) <= 9))
    if stage in ("dob", "new_dob"):
        return date_of_birth(words) is not None
    if stage == "code":
        words = CODE_LEAD.sub("", words)
        return bool(re.fullmatch(r"(?:\d|zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple|\s)+", words)) or bool(phone_piece(words))
    if stage == "move" and doctor_choice.plain(doctor_choice.catalogue(db), words):
        return True
    if stage == "confirm_dob":
        return agreed(words) or bool(NO.fullmatch(words)) or date_of_birth(words) is not None
    if stage in ("confirm_name", "move", "cancel"):
        return agreed(words) or bool(NO.fullmatch(words))
    if stage == "name":
        return only_a_name(words, heard)
    return False


def turn(db, call_turn, words, language, handoff):
    """The reply while identifying or acting on an existing appointment, READY to go on to an offer, or None
    when this turn is not about either."""
    call = call_turn.call_id
    row = session(db, call)
    if NO_PHONE.fullmatch(words):
        return handoff(db, call, "Registration needs staff assistance")
    patient = db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0]
    asked = purpose_of(words)
    if (not asked and patient and doctor_choice.SWITCH.search(natural.fold(words))
            and db.execute("SELECT 1 FROM bookings WHERE call_id=%s AND cancelled_at IS NULL", (call,)).fetchone()):
        asked = "reschedule"
    if row is None and asked:
        db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose) VALUES (%s,'done','identify')", (call,))
        row = session(db, call)
    if row and row[0] not in ("done", "failed"):
        # A corrected request is not an answer to the identity question.
        # Keep attempts and identity fields intact, never carry a previous
        # date into a different operation or redirect an issued code.
        if (asked in ("reschedule", "cancel", "check", "report", "bill")
                and row[0] in ("phone", "confirm_phone", "dob", "who")
                and not (row[0] == "who" and match_name(words, row[3]))):
            # Do not extend a partial number's 60-second lifetime by
            # changing the purpose or repeating this question.
            db.execute("UPDATE hospital_sessions SET purpose=%s,request=%s WHERE call_id=%s",
                       (asked, words, call))
            if row[0] == "confirm_phone":
                return f"I heard {grouped(row[2])}. Is that right?"
            if (row[0] == "phone" and row[2] and len(row[2]) in PARTIAL_PHONE
                    and db.execute("""SELECT updated_at>now()-interval '60 seconds' FROM hospital_sessions
                        WHERE call_id=%s""",(call,)).fetchone()[0]):
                return PARTIAL_PHONE[len(row[2])]
            return REASK[row[0]]
        try:
            return converse(db, call_turn, words, language, handoff, row)
        except hospital_link.Unreachable:
            if row[0] in ("move","cancel"):
                save(db,call,stage="done",target=None,new_slot=None)
                audit.record(db, call, "hospital.change_unconfirmed", operation=row[0], visit=row[9])
                return "I could not confirm the appointment change. " + handoff(db,call,"Appointment change unconfirmed")
            return "I can't reach the patient records right now. " + handoff(db, call, "Hospital records unavailable")
        except hospital_link.Disabled:
            return handoff(db, call, "Voice booking switched off")
        except hospital_link.Refused:
            return "I can't reach the patient records right now. " + handoff(db, call, "Hospital records unavailable")
    if not asked:
        return None
    if asked == "book" and patient:
        return "The patient is already identified on this call. Ask for the next available appointment."
    if not patient:
        return begin(db, call, asked, words)
    if asked in ("reschedule", "cancel"):
        db.execute("""UPDATE calls SET offered=NULL, slot_choices=NULL, offer_expires_at=NULL,
            wants_day=NULL, slots_asked=false WHERE id=%s""", (call,))
    save(db, call, purpose=asked, patient=patient, request=words, code_digest=None, code_until=None)
    try:
        return act(db, call_turn, words, language, handoff, asked, patient)
    except hospital_link.Disabled:
        return handoff(db, call, "Voice booking switched off")
    except (hospital_link.Unreachable, hospital_link.Refused):
        return "I can't reach the patient records right now. " + handoff(db, call, "Hospital records unavailable")


# Repeat only an approved question for the locked stage. Never use the last
# transcript or a stored answer as a prompt. A request to repeat is not a
# failed verification, consent to register, or a replacement patient name.
REASK = {
    "phone": ASK_PHONE_AGAIN, "dob": ASK_DOB_AGAIN, "new_dob": ASK_DOB_AGAIN,
    "who": ASK_WHO, "name": ASK_NAME, "code": ASK_CODE,
    "confirm_name": "Was the name correct? Say yes or no.",
    "confirm_phone": "Was the number correct? Say yes or no.",
    "confirm_dob": "Was the date of birth correct? Say yes or no.",
}


# Whole answers that are not the detail just asked for. Any other word leaves them to the usual screening.
_NAHIN = r"(?:nahi|nahin|nhi|नहीं|नही)"
_CODE = r"(?:code|otp|message|sms|text message|कोड|ओटीपी|मैसेज)"
NO_CODE = re.compile(
    rf"(?:sorry )?(?:but )?i (?:don't|do not|didn't|did not|haven't|have not|never) (?:know|have|get|got|receive|received|see|remember)(?: the| any| a| that| my)? {_CODE}(?: yet)?|"
    rf"(?:no|what|which) {_CODE}(?: yet)?|(?:the )?{_CODE} (?:has not|hasn't|did not|didn't) (?:come|came|arrive|arrived)(?: yet)?|"
    r"where (?:is|do i (?:get|find)) (?:the|my) code|where did you send (?:it|the code)|"
    rf"(?:(?:mujhe|मुझे) )?(?:(?:abhi|अभी)(?: (?:tak|तक))? )?{_CODE} {_NAHIN} (?:pata|mila|aaya|aya|malum|maloom|पता|मिला|आया|मालूम)(?: hai| है)?")
PATIENT_NUMBER = re.compile(
    r"(?:(?:but )?i (?:know|have|remember) |(?:can|could|may) i (?:give|tell|say) (?:you )?)?(?:(?:my|the|his|her|mera|meri|मेरा) )?"
    r"(?:patient|hospital|पेशेंट|मरीज़|मरीज) (?:number|id|नंबर|आईडी)(?: is| hai| है)?(?: (?:\d+|zero|oh|one|two|three|four|five|six|seven|eight|nine|double))*|"
    r"(?:(?:mujhe|मुझे) )(?:patient|पेशेंट|मरीज़|मरीज) (?:number|id|नंबर) (?:pata|yaad|पता|याद) (?:hai|है)")
REGISTERED = re.compile(
    r"(?:(?:but )?(?:i am|i'm|we are|he is|she is|the patient is|i have|i've) )?already (?:been )?(?:a patient|registered)(?: here| there| with you)?|"
    r"(?:(?:main|mai|hum|मैं|हम) )?(?:pehle se|already|पहले से) (?:registered|register|रजिस्टर्ड|रजिस्टर|पंजीकृत) (?:hu|hoon|hun|hai|hain|हूँ|हूं|है|हैं)")


def code_help(db, call, handoff):
    """Say where the code is, three times for one code. Then a person helps, as also when the code has expired."""
    valid, told = db.execute("""SELECT s.code_until>clock_timestamp(), (SELECT count(*) FROM turns t WHERE t.call_id=s.call_id
        AND t.at>s.code_until-interval '5 minutes' AND strpos(t.reply,%s)>0) FROM hospital_sessions s WHERE s.call_id=%s""",
        (CODE_HELP.split(".")[0], call)).fetchone()
    if valid and told < 3:
        return CODE_HELP
    save(db, call, stage="failed", code_digest=None)
    return handoff(db, call, "Patient verification needs staff assistance")


def identity_help(db, call, stage, words, handoff):
    """What to say when the answer is another detail than the one asked for. It is no failed attempt."""
    if stage == "code" and (NO_CODE.fullmatch(words) or PATIENT_NUMBER.fullmatch(words)):
        return code_help(db, call, handoff)
    if stage in ("phone", "dob") and PATIENT_NUMBER.fullmatch(words):
        return ("I find the record by mobile number, not by patient number. " + ASK_PHONE_AGAIN if stage == "phone" else
                "I check the patient by date of birth, not by patient number. " + ASK_DOB_AGAIN)
    if stage == "dob" and REGISTERED.fullmatch(words):
        return "Yes, I have found a record for this mobile number. I only need to check it is the right patient. " + ASK_DOB
    if stage == "phone" and REGISTERED.fullmatch(words):
        return "I can look up the record by mobile number. " + ASK_PHONE_AGAIN
    return None


def clarify(db, call, failures, handoff, prompt):
    """Give a concrete repair, then involve the desk instead of looping."""
    if failures >= 2:
        return handoff(db, call, "Patient verification needs staff assistance")
    save(db, call, failures=failures + 1)
    return prompt


def converse(db, call_turn, words, language, handoff, row):
    call = call_turn.call_id
    stage, purpose, phone, candidates, patient, name, born, code, failures, target, new_slot = row
    if stage in ("dob", "who") and NEW_REQUEST.fullmatch(words):
        # After the second family-name miss we explicitly invite a new
        # registration. A failed date check can never take that path.
        invited = stage == "who" and failures == 2
        if purpose != "book" or (failures and not invited):
            return handoff(db, call, "Patient verification needs staff assistance")
        save(db, call, stage="name", patient=None, candidates=[], failures=0)
        return ASK_NAME
    if stage == "phone":
        if NEW_REQUEST.fullmatch(words) and purpose == "book":
            save(db, call, phone=None)
            return "I can help you register. I need a mobile number for the new record. " + ASK_PHONE_AGAIN
        continuation = REMAINDER.fullmatch(words)
        number = None if continuation else phone_number(words)
        piece = phone_piece(continuation[1], continuation=True) if continuation else phone_piece(words)
        if not number and phone:
            # A caller may pause after the first group. Only join a bare
            # continuation on this locked call, never two complete numbers.
            fresh = db.execute("""SELECT updated_at > now()-interval '60 seconds'
                FROM hospital_sessions WHERE call_id=%s""", (call,)).fetchone()[0]
            if fresh and piece == phone and PHONE_LEAD.match(natural.spelling(words)):
                # Explicit restatement, not five new digits. Do not extend expiry.
                return PARTIAL_PHONE[len(phone)]
            if (fresh and piece and len(phone + piece) == 10
                    and not PHONE_LEAD.match(natural.spelling(words))):
                number = phone + piece
            else:
                save(db, call, phone=None)
        elif not number and not continuation and len(piece) in PARTIAL_PHONE and piece[0] in "6789":
            save(db, call, phone=piece)
            return PARTIAL_PHONE[len(piece)]
        if not number:
            if failures >= 2:
                return handoff(db, call, "Patient verification failed")
            save(db, call, failures=failures + 1)
            heard = piece or digits(words)
            if 6 <= len(heard) <= 13:  # a digit lost or doubled on the way: say what was heard
                return f"I heard {spaced(heard)}. {NOT_TEN}"
            if agreed(words):
                return "I need the number before I can check it. " + ASK_PHONE_AGAIN
            return ASK_PHONE_AGAIN
        save(db, call, stage="confirm_phone", phone=number, failures=0)
        return f"I heard {grouped(number)}. Is that right?"
    if stage == "confirm_phone":
        if phone_piece(words) == phone:
            return clarify(db, call, failures, handoff, "That matches what I heard. " + REASK["confirm_phone"])
        if NO.fullmatch(words):
            save(db, call, stage="phone", phone=None, failures=0)
            return ASK_PHONE_AGAIN
        number = phone_number(words)
        if number:  # the caller corrected it straight away
            save(db, call, phone=number, failures=0)
            return f"I heard {grouped(number)}. Is that right?"
        if not confirms_identity(stage, words):
            return clarify(db, call, failures, handoff, REASK["confirm_phone"])
        save(db, call, failures=0)
        found = hospital_link.request("GET", "/patients/lookup", params={"phone": phone})["patients"]
        audit.record(db, call, "hospital.lookup", matches=len(found))
        if not found:
            if purpose != "book":
                # Looking up private records never implies consent to create one.
                save(db, call, stage="failed")
                return handoff(db, call, "Patient record not matched")
            save(db, call, stage="name", candidates=[])
            return "I could not find a patient record with that number. I can register the patient now. " + ASK_NAME
        if len(found) == 1:
            save(db, call, stage="dob", candidates=found, patient=found[0]["id"])
            return (NEW_HINT if purpose == "book" else "Thank you. ") + ASK_DOB
        save(db, call, stage="who", candidates=found)
        lead = "Who is the appointment for? " if purpose == "book" else "Who are you calling about? "
        return "There is more than one patient on this number. " + lead + ASK_WHO
    if stage == "who":
        chosen = match_name(words, candidates)
        if not chosen:
            if failures >= 2:
                return handoff(db, call, "Patient verification needs staff assistance")
            if failures >= 1:
                save(db, call, failures=2)
                return ("I could not match that name to this number. If the patient is new to the hospital, say new patient. "
                        "Otherwise say speak to staff.")
            save(db, call, failures=failures + 1)
            return "I could not match that name to this number. " + ASK_WHO
        save(db, call, stage="dob", patient=chosen, failures=0)
        return "Thank you. " + ASK_DOB
    if stage == "dob":
        said = date_of_birth(words)
        if not said:
            return clarify(db, call, failures, handoff, ASK_DOB_AGAIN)
        try:
            verified = hospital_link.request("POST", f"/patients/{patient}/verify",
                                             json={"date_of_birth": said.isoformat()})["verified"]
        except hospital_link.Refused as refused:
            if refused.error != "locked":
                raise
            verified = False
            failures = 2
        if not verified:
            audit.record(db, call, "hospital.verification_failed")
            if failures >= 2:
                save(db, call, stage="failed")
                return "I could not verify the patient. " + handoff(db, call, "Patient verification failed")
            save(db, call, failures=failures + 1)
            return "That date of birth does not match our records. Please say it again."
        first = next((c["first_name"] for c in candidates if c["id"] == patient), "")
        return identified(db, call_turn, words, language, handoff, purpose, patient, first)
    if stage == "name":
        if date_of_birth(words):
            return clarify(db, call, failures, handoff, "I need the name first, then the date of birth. " + ASK_NAME)
        said = full_name(words)
        if not said or answer_words(words) or NEW_REQUEST.fullmatch(words):
            return clarify(db, call, failures, handoff, "Please say the first and last name together.")
        save(db, call, stage="confirm_name", name=said, failures=0)
        return f"I have the name as {said}. Is that right?"
    if stage == "confirm_name":
        if NO.fullmatch(words):
            save(db, call, stage="name", name=None, failures=0)
            return "Please say the full name again."
        yes = confirms_identity(stage, words)
        corrected = None if yes or agreed(words) else full_name(words)
        if corrected and corrected.casefold() == name.casefold():
            return clarify(db, call, failures, handoff, "That matches what I heard. " + REASK["confirm_name"])
        if corrected and len(corrected.split()) >= 2 and not NEW_REQUEST.fullmatch(words):
            save(db, call, name=corrected, failures=0)
            return f"I have the name as {corrected}. Is that right?"
        if not yes:
            return clarify(db, call, failures, handoff, REASK["confirm_name"])
        save(db, call, stage="new_dob", failures=0)
        return ASK_DOB
    if stage == "new_dob":
        said = date_of_birth(words)
        if not said:
            return clarify(db, call, failures, handoff, ASK_DOB_AGAIN)
        save(db, call, stage="confirm_dob", born=said, failures=0)
        return born_back(said)
    if stage == "confirm_dob":
        if NO.fullmatch(words):
            return ask_afresh(db, call)
        said = date_of_birth(words)
        if said and said != born:
            save(db, call, born=said, failures=0)
            return born_back(said)
        if said:
            return clarify(db, call, failures, handoff, "That matches what I heard. " + REASK["confirm_dob"])
        if not confirms_identity(stage, words):
            return clarify(db, call, failures, handoff, REASK["confirm_dob"])
        said = born
        made = hospital_link.request("POST", "/patients", key=call_turn.turn_id, json={
            "full_name": name, "date_of_birth": said.isoformat(), "phone": phone, "language": language[:2]})
        if not made["created"]:
            # The number, name and date of birth are those of a record that exists: the caller only did not know, or took up
            # "say new patient". The usual date check decides, with the hospital's own lock. Registration cannot get round a
            # check that failed on this call, and the record number is not read out.
            failed = db.execute("SELECT 1 FROM call_events WHERE call_id=%s AND kind='hospital.verification_failed'", (call,)).fetchone()
            try:
                known = not failed and hospital_link.request("POST", f"/patients/{made['id']}/verify",
                                                             json={"date_of_birth": said.isoformat()})["verified"]
            except hospital_link.Refused as refused:
                if refused.error != "locked":
                    raise
                known = False
            if not known:
                save(db, call, stage="failed")
                return handoff(db, call, "Existing registration needs verification")
            save(db, call, born=None)
            lead = "The patient already has a record."
            reply = identified(db, call_turn, words, language, handoff, purpose, made["id"], name.split()[0], greet=False)
            if reply is READY:
                save(db, call, intro=lead)
                return READY
            return lead + " " + reply
        audit.record(db, call, "hospital.registered", mrn=made["mrn"], created=True)
        save(db, call, patient=made["id"], born=None)
        lead = "The patient is now registered. " + \
            f"The patient number is {spaced(made['mrn'])}. Please keep this number."
        reply = identified(db, call_turn, words, language, handoff, purpose, made["id"], name.split()[0], greet=False)
        if reply is READY:
            save(db, call, intro=lead)
            return READY
        return lead + " " + reply
    if stage == "code":
        said = phone_piece(CODE_LEAD.sub("", words)) or digits(words)
        valid, request = db.execute("SELECT code_until>clock_timestamp(),request FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
        if not valid:
            save(db,call,stage="failed",code_digest=None)
            return handoff(db,call,"Patient verification failed")
        if len(said) != 6 and not plain_answer(db, call, words):
            # Not a code ("I want to reschedule"). It cannot match, so it uses up no attempt.
            return code_help(db, call, handoff)
        if not hmac.compare_digest(code_hash(call,patient,purpose,said), code or ""):
            if failures >= 2:
                save(db, call, stage="failed")
                return "I could not verify the code. " + handoff(db, call, "Patient verification failed")
            save(db, call, failures=failures + 1)
            return "That code does not match. " + ("" if len(said) <= 6 else CODE_LENGTH) + ASK_CODE
        save(db, call, stage="done", failures=0, code_digest="verified")
        return act(db, call_turn, request or words, language, handoff, purpose, patient)
    if stage in ("move", "cancel") and words == "repeat":
        return repeat_change(db, call, patient, stage, target, new_slot)
    if stage == "move":
        return moving(db, call_turn, words, purpose, patient, target, new_slot, language)
    if stage == "cancel":
        return cancelling(db, call_turn, words, patient, target)
    return None


def identified(db, call_turn, words, language, handoff, purpose, patient, first, greet=True):
    call = call_turn.call_id
    db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, call))
    purpose = resume.after_verification(db, call, patient, purpose)
    save(db, call, stage="done", purpose=purpose, patient=patient, failures=0)
    if event := event_call.current():
        save(db, call, verified_subject=event.memory["active"])
    audit.record(db, call, "hospital.identified", purpose=purpose)
    if purpose == "book":
        save(db, call, name=first)
        return READY
    thanks = f"Thank you, {first}. " if greet and first else ""
    if purpose == "identify":
        return thanks + "Your record is found. How can I help you today?"
    request = db.execute("SELECT request FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
    return thanks + act(db, call_turn, request or words, language, handoff, purpose, patient)


def greeting(db, call):
    """What the caller hears before the first offer: thanks, or the new patient number after registering."""
    intro, name = db.execute("SELECT intro, name FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    if intro:
        save(db, call, intro=None)
        return intro
    first = name and name.split()[0]
    return f"Thank you, {first}." if first else "Thank you."


def code_hash(call,patient,purpose,code):
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(),
                       f"verify:{call}:{patient}:{purpose}:{code}".encode(),"sha256").hex()


def send_code(db, call, patient, language):
    code = f"{secrets.randbelow(10 ** 6):06d}"
    hospital_name = os.environ.get("HOSPITAL_NAME_HI" if language == "hi-IN" else "HOSPITAL_NAME") or ""
    body = (f"{hospital_name}: आपका सत्यापन कोड {code} है। यह कोड किसी को न बताएँ।" if language == "hi-IN"
            else f"{hospital_name}: your verification code is {code}. Do not share it with anyone.")
    hospital_link.request("POST", "/messages", json={"patient_id": patient, "kind": "verification", "body": body.strip(": ")})
    purpose = db.execute("""UPDATE hospital_sessions SET code_until=now()+interval '5 minutes'
        WHERE call_id=%s RETURNING purpose""",(call,)).fetchone()[0]
    save(db, call, stage="code", code_digest=code_hash(call,patient,purpose,code), failures=0)
    audit.record(db, call, "hospital.code_sent")
    return ("For your security, I asked for a text message with a six digit code to the mobile number on the patient's record. " + ASK_CODE)


def upcoming(patient):
    return hospital_link.request("GET", f"/patients/{patient}/appointments")


def clinic_of(db, appointment):
    return db.execute("SELECT id, department, clinician FROM clinics WHERE his_doctor=%s",
                      (appointment["doctor_id"],)).fetchone()


def starts(appointment):
    return datetime.fromisoformat(appointment["starts"])


def check_summary(first, department, doctor, count):
    more = f" You have {count - 1} more after that." if count > 1 else ""
    return f"Your next appointment is with {doctor}, {department}, on {spoken(starts(first))}.{more}"


def checked_visit(db, call, previous, language, *, location, prepare):
    """Use only a just-verified check on this call. Never reuse a pending booking preference."""
    marker = "Your next appointment is with "
    if marker not in previous:
        return None
    linked = db.execute("""SELECT h.patient FROM hospital_sessions h JOIN calls c ON c.id=h.call_id
        WHERE h.call_id=%s AND h.stage='done' AND h.purpose='check' AND h.patient=c.his_patient
        AND NOT c.identity_disputed AND h.updated_at > now()-interval '3 minutes'""",(call,)).fetchone()
    if not linked:
        return None
    unavailable = "Please ask reception to check the visit details. Say staff to speak to a person."
    try:
        found = upcoming(linked[0])
    except (hospital_link.Unreachable, hospital_link.Refused, hospital_link.Disabled):
        return unavailable
    if not found:
        return unavailable
    first = found[0]
    row = db.execute("""SELECT department,clinician,location,preparation,preparation_hi
        FROM clinics WHERE active AND his_doctor=%s""", (first["doctor_id"],)).fetchone()
    if not row:
        return unavailable
    department, doctor, floor, prep, prep_hi = row
    current = check_summary(first, department, doctor, len(found))
    if not previous.endswith(current):
        return "The appointment details have changed. Please ask me to check your appointment again."
    if location:
        return f"On the day, please come to {floor}." if floor else unavailable
    if prepare:
        return (prep_hi if language == "hi-IN" else prep) or unavailable
    return current


def visit_day(db, doctor, language):
    """Where to go and how to prepare, as the hospital publishes it for the doctor's department."""
    row = db.execute("SELECT location, preparation, preparation_hi FROM clinics WHERE his_doctor=%s", (doctor,)).fetchone()
    if not row:
        return ""
    location, preparation, preparation_hi = row
    preparation = preparation_hi if language == "hi-IN" and preparation_hi else preparation
    return (f" On the day, please come to {location}." if location else "") + (" " + preparation if preparation else "")


def identifying(db, call):
    """True while the caller is in the middle of giving a number, a date of birth, a name or a code."""
    row = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    return bool(row and row[0] not in (None, "done"))


# Questions about the hospital itself, answered from the hospital system's own catalogue (departments, doctors,
# locations, preparation), never from memory.
DEPARTMENTS_ASKED = re.compile(
    r"\b(?:which|what) (?:all )?(?:departments|clinics|specialit(?:y|ies)|specialt(?:y|ies)|types? of doctors|kinds? of doctors)\b"
    r"|\bdepartments? (?:do you have|are there|are available)\b|\bwhat doctors (?:do you have|are there)\b"
    r"|कौन(?: कौन)? से विभाग|कौन से डॉक्टर (?:हैं|बैठते)|\bkaun ?se (?:department|vibhag)")
DOCTORS_ASKED = re.compile(r"\b(?:which|what|who|how many) (?:doctors?|specialists?|consultants?)\b|\bwho (?:are|is) the doctors?\b"
                           r"|\bdoctors? (?:are there|do you have)\b|कौन से डॉक्टर|कौन डॉक्टर|\bkaun ?se doctor")
WHERE = re.compile(r"\b(?:where|which floor|what floor|which block|how do i (?:get|reach|find)|location)\b"
                   r"|कहाँ|कहां|किधर|मंजिल|\b(?:kahan|kahaan|kidhar)\b")
PREPARE = re.compile(r"\b(?:bring|carry|prepare|preparation|get ready)\b|(?:क्या|कुछ) (?:लाना|लाऊं|लाऊँ|लेकर आना|ले कर आना|साथ लाना)"
                     r"|तैयारी|\bkya (?:laana|lana|laun)\b")
SCHEDULING = re.compile(r"\b(?:availab\w*|free|slots?|tomorrow|today|morning|evening|afternoon|next|earliest|book\w*)\b"
                        r"|कल|आज|परसों|खाली|उपलब्ध|बुक")
NOT_OFFERED = re.compile(
    r"\b(?:cardio\w*|heart (?:doctor|specialist|clinic|department)|neuro\w*|gyn\w*|obstetric\w*|maternity|dent(?:ist|al)\w*"
    r"|psychiat\w*|oncolog\w*|cancer (?:doctor|specialist)|urolog\w*|nephrolog\w*|kidney (?:doctor|specialist)|gastro\w*"
    r"|pulmonolog\w*|lung (?:doctor|specialist)|endocrinolog\w*|physiotherap\w*)\b"
    r"|हृदय रोग|दिल के डॉक्टर|दांत के डॉक्टर|दाँत के डॉक्टर|स्त्री रोग|महिला रोग|न्यूरो|कार्डियो")


def listing(names, joiner):
    return ", ".join(names[:-1]) + f" {joiner} " + names[-1] if len(names) > 1 else "".join(names)


def about(db, call, words, heard, language):
    text = words if words == heard.lower() else f"{words} {heard.lower()}"
    rows = db.execute("""SELECT id, department, clinician, department_code, clinician_hi, location, preparation,
        preparation_hi, his_doctor FROM clinics WHERE active AND source='hospital' ORDER BY his_doctor""").fetchall()
    if not rows:
        return None
    departments = list(dict.fromkeys(row[1] for row in rows))
    named = natural.mentioned_clinics(rows, text)
    if NOT_OFFERED.search(text) and not named:
        return f"The hospital does not have that department. Which department would you like: {listing(departments, 'or')}?"
    if not named:
        if DEPARTMENTS_ASKED.search(text) and not SCHEDULING.search(text):
            return f"The hospital has {listing(departments, 'and')}. Which one would you like?"
        if PREPARE.search(text):
            patient = db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0]
            found = upcoming(patient) if patient else []
            named = [row for row in rows if found and row[8] == found[0]["doctor_id"]]
        if not named:
            return None
    department = named[0][1]
    if len({row[1] for row in named}) > 1:
        return None
    location, preparation = named[0][5], (named[0][7] if language == "hi-IN" and named[0][7] else named[0][6])
    if DOCTORS_ASKED.search(text) and not SCHEDULING.search(text):
        doctors = [row[2] for row in rows if row[1] == department]
        return f"{department} has {listing(doctors, 'and')}."
    if WHERE.search(text) and location:
        if len(named) == 1 and len([row for row in rows if row[1] == department]) > 1:
            return f"{named[0][2]} sees patients in {department}, on the {location}."
        return f"{department} is on the {location}."
    if PREPARE.search(text) and preparation:
        return f"Here is how to prepare for {department}. {preparation}"
    return None


def act(db, call_turn, words, language, handoff, purpose, patient):
    call = call_turn.call_id
    event = event_call.current()
    theirs = purpose == "check" and event and event.relation() != "self"  # a visit that exists is told only to its patient
    if (purpose in SENSITIVE or theirs) and db.execute("SELECT code_digest FROM hospital_sessions WHERE call_id=%s",
                                           (call,)).fetchone()[0] != "verified":
        return send_code(db, call, patient, language)
    if purpose in ("check", "reschedule", "cancel"):
        found = upcoming(patient)
        if purpose != "check":  # one that has already started can no longer be moved or cancelled
            found = [a for a in found if starts(a) > datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)]
        if not found:
            save(db, call, stage="done")
            return ("You have no upcoming appointments." if purpose == "check"
                    else "You have no upcoming appointment to change.")
        if purpose != "check" and len(found) > 1:
            # Avoid guessing which appointment the caller intended.
            save(db,call,stage="done")
            return handoff(db,call,"Multiple appointments need staff selection")
        first = found[0]
        if purpose != "check":
            save(db,call,original_slot=first["slot_id"])
        _, department, doctor = clinic_of(db, first)
        if purpose == "check":
            save(db, call, stage="done")
            return check_summary(first, department, doctor, len(found))
        if purpose == "cancel":
            save(db, call, stage="cancel", target=first["id"])
            return f"Shall I cancel your appointment with {doctor} on {spoken(starts(first))}?"
        save(db, call, target=first["id"])
        return propose_move(db, call, words, first)
    if purpose in ("bill", "report"):
        visits = hospital_link.request("GET", f"/patients/{patient}/visits")
        save(db, call, stage="done")
        if not visits:
            return "I could not find a visit in the last 60 days."
        last = visits[0]
        when = spoken(starts(last["appointment"]))
        if purpose == "bill":
            bill = last["bill"]
            if not bill:
                return f"For your visit on {when}, the bill is not ready yet."
            return (f"For your visit on {when}, the bill status is: {bill['status'].capitalize()}. "
                    f"The amount is {bill['amount']} rupees.")
        if not last["lab"]:
            return f"There was no lab test at your visit on {when}."
        return " ".join(f"Your {lab['test']} report: {lab['status'].capitalize()}." for lab in last["lab"])
    return None


def propose_move(db, call, words, appointment, previous=None, choosing=False):
    """Keep the original visit until a verified caller agrees to a specific replacement."""
    original, department, doctor = clinic_of(db, appointment)
    rows = doctor_choice.catalogue(db)
    group = [r for r in rows if r[1] == department]
    if not group:
        save(db, call, stage="done", new_slot=None)
        return "That appointment can no longer be changed. Say speak to staff for help."
    prior = db.execute("SELECT clinic FROM slots WHERE his_id=%s", (previous,)).fetchone() if previous else None
    day, period = natural.when(words, datetime.now(ZoneInfo("Asia/Kolkata")).date())
    clinic, state = doctor_choice.resolve(db, rows, words, prior[0] if prior else original,
                                          "doctor" if choosing else "named", day, period or "any")
    selected = next((r for r in group if r[0] == clinic), None)
    if not selected or state in ("doctor", "department"):
        save(db, call, stage="move", new_slot=None)
        return (f"Please name a doctor in {department}: {doctor_choice.listing(group)}. "
                "Say speak to staff to change departments.")
    choices, missed = waitlist.choices(db, clinic, day, period or "any", limit=1), ""
    if not choices:
        choices = waitlist.choices(db, clinic, None, period or "any", limit=500 if day else 1)
        if day and choices:  # say so, or the same offer again sounds as if the day was not heard
            choices.sort(key=lambda when: abs(when.date() - day))
            missed = f"{selected[2]} has no free time on {day:%A %B %d}. "
            other = next((r for r in group if r[0] != clinic and waitlist.choices(db, r[0], day, period or "any", limit=1)), None)
            if other:
                missed += f"{other[2]} is free that day. "
    if not choices:
        save(db, call, stage="move", new_slot=None)
        return (f"There is no other free time with {selected[2]} in the next three weeks. "
                f"Your appointment stays on {spoken(starts(appointment))}. "
                f"Please name a doctor in {department}: {doctor_choice.listing(group)}.")
    slot = db.execute("SELECT his_id FROM slots WHERE clinic=%s AND starts=%s", (clinic, choices[0])).fetchone()[0]
    save(db, call, stage="move", new_slot=slot)
    if missed:
        return missed + (f"{selected[2]} can see you on {spoken(choices[0])} instead. "
                         "Say yes to move it, or name another day.")
    return move_prompt(doctor, appointment, selected[2], choices[0])


def move_prompt(doctor, appointment, replacement, when):
    return (f"Your appointment with {doctor} is on {spoken(starts(appointment))}. "
            f"{replacement} can see you on {spoken(when)} instead. Say yes to move it, or name another day.")


def verified_visit(db, call, patient, target):
    """Check expiry after the remote read. now() is frozen at transaction start."""
    appointment = next((a for a in upcoming(patient) if a["id"] == target), None)
    if appointment and db.execute("""SELECT 1 FROM hospital_sessions
        WHERE call_id=%s AND target=%s AND original_slot=%s
        AND code_until>clock_timestamp() AND code_digest='verified'""",
        (call, target, appointment["slot_id"])).fetchone():
        return appointment


def repeat_change(db, call, patient, stage, target, new_slot):
    """Rebuild a question from verified live state. Never select a different slot on repeat."""
    appointment = verified_visit(db, call, patient, target)
    if appointment:
        _, department, doctor = clinic_of(db, appointment)
        if stage == "cancel":
            return f"Shall I cancel your appointment with {doctor} on {spoken(starts(appointment))}?"
        if new_slot is None:
            group = [r for r in doctor_choice.catalogue(db) if r[1] == department]
            if group:
                return (f"Please name a doctor in {department}: {doctor_choice.listing(group)}. "
                        "Say speak to staff to change departments.")
        alternative = db.execute("""SELECT c.clinician, s.starts FROM slots s
            JOIN clinics c ON c.id=s.clinic WHERE s.his_id=%s AND c.active AND c.department=%s
            AND s.his_status='open' AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'""",
            (new_slot,department)).fetchone()
        if alternative:
            return move_prompt(doctor, appointment, *alternative)
    save(db,call,stage="done",target=None,new_slot=None,code_digest=None,code_until=None)
    return "That appointment can no longer be changed. Say speak to staff for help."


def change_visit(action, appointment, turn_id, **changes):
    """Reconcile a lost response by read-only receipt. Never repeat the write."""
    path = f"/appointments/{appointment['id']}"
    try:
        result = hospital_link.request("POST", path+"/"+action, key=turn_id,
                                       json={"expected_slot":appointment["slot_id"], **changes})
    except hospital_link.Unreachable:
        try:
            result = hospital_link.request("GET", path+"/receipt/"+action, key=turn_id)
        except (hospital_link.Refused, hospital_link.Disabled) as exc:
            raise hospital_link.Unreachable("No verified change receipt") from exc
    expected = {"id":appointment["id"], "patient_id":appointment["patient_id"],
                "slot_id":changes.get("slot_id",appointment["slot_id"]),
                "status":"cancelled" if action=="cancel" else "booked"}
    if not isinstance(result,dict) or any(result.get(k)!=v for k,v in expected.items()):
        raise hospital_link.Unreachable("Unconfirmed appointment change")
    return result


def change_refused(db, call, patient, tool, target, new_slot):
    """In an event call, a yes moves or cancels a visit only if the caller heard the question to its end."""
    event = event_call.current()
    reason = event and event.refusal(tool)
    if not reason:
        return None
    if reason == "subject_unverified":
        save(db, call, stage="done", target=None, new_slot=None, code_digest=None, code_until=None)
        forget_patient(db, call)
        return begin(db, call, "reschedule" if tool == "move" else "cancel")
    return repeat_change(db, call, patient, tool, target, new_slot)


def moving(db, call_turn, words, purpose, patient, target, new_slot, language="en-IN"):
    call = call_turn.call_id
    appointment = verified_visit(db, call, patient, target)
    if not appointment:
        save(db, call, stage="done")
        return "That appointment can no longer be changed. Say speak to staff for help."
    if change_consent("move", words) and new_slot is None:
        # An acknowledgement of the doctor menu cannot select a doctor.
        return repeat_change(db, call, patient, "move", target, None)
    if change_consent("move", words) and new_slot is not None:
        if refused := change_refused(db, call, patient, "move", target, new_slot):
            return refused
        try:
            moved = change_visit("reschedule", appointment, call_turn.turn_id, slot_id=new_slot)
        except hospital_link.Refused as refused:
            if str(refused) != "slot_taken":
                save(db,call,stage="done")
                return "That appointment can no longer be changed. Say speak to staff for help."
            db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (new_slot,))
            return "That time was just taken. " + propose_move(db, call, words, appointment, new_slot)
        db.execute("UPDATE slots SET his_status=CASE his_id WHEN %s THEN 'open' ELSE 'booked' END WHERE his_id IN (%s,%s)",
                   (appointment["slot_id"], appointment["slot_id"], new_slot))
        new_clinic, _, _ = clinic_of(db, moved)
        db.execute("UPDATE bookings SET clinic=%s, starts=%s::timestamp WHERE his_appointment=%s",
                   (new_clinic, moved["starts"], target))
        db.execute("UPDATE calls SET clinic=%s, offered=NULL, slots_asked=false WHERE id=%s", (new_clinic, call))
        save(db, call, stage="done", change_ref=moved["reference"], changed_to=starts(moved),cancelled=False)
        day_wait.end_for(db, target, "moved on a call")
        audit.record(db, call, "hospital.rescheduled", appointment=moved["reference"], visit=target)
        return (f"Your appointment is moved to {spoken(starts(moved))}."
                + visit_day(db, moved["doctor_id"], language))
    if (agreed(words) or (NO.fullmatch(words) and not natural.when(words, date.today())[0])
            or set(words.split()) & {"keep","leave","rehne","रहने","cancel","कैंसल","रद्द","book","बुक"}):
        # A conflicting answer must also retire the old proposal. A later
        # isolated yes must not accept it.
        save(db, call, stage="done", target=None, new_slot=None, code_digest=None, code_until=None)
        audit.record(db, call, "call.withdrawn")
        return f"Your appointment stays on {spoken(starts(appointment))}."
    return propose_move(db, call, words, appointment, new_slot, choosing=new_slot is None)


def cancelling(db, call_turn, words, patient, target):
    call = call_turn.call_id
    appointment = verified_visit(db, call, patient, target)
    if appointment and change_consent("cancel", words) and (
            refused := change_refused(db, call, patient, "cancel", target, None)):
        return refused
    save(db, call, stage="done")
    if not appointment:
        return "That appointment can no longer be changed. Say speak to staff for help."
    if not change_consent("cancel", words):
        audit.record(db, call, "call.withdrawn")
        return "Your appointment is not cancelled."
    try:
        change_visit("cancel", appointment, call_turn.turn_id)
    except hospital_link.Refused:
        return "That appointment can no longer be changed. Say speak to staff for help."
    db.execute("UPDATE slots SET his_status='open' WHERE his_id=%s", (appointment["slot_id"],))
    db.execute("UPDATE bookings SET cancelled_at=now() WHERE his_appointment=%s AND cancelled_at IS NULL", (target,))
    save(db,call,change_ref=appointment["reference"],cancelled=True,changed_to=None)
    day_wait.end_for(db, target, "cancelled on a call")
    audit.record(db, call, "hospital.cancelled", appointment=appointment["reference"], visit=target)
    return "Your appointment is cancelled."
