"""Callers identify themselves by voice against the hospital system, in connected mode (hospital_link.py).

For an authorized linked account or patient number, see recognition.py. Combined registration details
and edits are handled by registration_flow.py. Otherwise the receptionist asks for a mobile number and the
patient's date of birth, which the hospital checks. The question is the same whether or not the number is on file, and so
is what follows a date that matches nobody: until then the caller learns nothing about who is a patient here. Two people
with one date of birth are told apart by first name; names on file are never read out. A caller with no record is
registered by voice (full name read back), and hears the new patient number. A visit that cannot be found is looked for
under another number before a person is asked. Bill and report status and cancelling need a six-digit code sent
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
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

import audit
import day_wait
import doctor_choice
import hospital_link
import more_visits
import natural
import on_behalf
import permission
import recognition
import resume
import waitlist
from control import gate as call_control
from returning import spoken
import spoken_time
from spoken_time import MONTHS, number_word

READY = object()  # identified just now for a booking: main.py goes on to offer a time

ASK_PHONE = "What mobile number should I use for the patient? You can say it one digit at a time."
ASK_PHONE_AGAIN = "Please say the ten digit mobile number, one digit at a time."
ASK_FIRST_HALF = "Please say the first five digits, then wait for me."
TYPE_PHONE = "You can type the full mobile number here or say staff for help."
SPEAK_PHONE = "Say staff for help, or say the first five digits slowly."
NOT_TEN = "That is not a ten digit mobile number. " + ASK_FIRST_HALF
ASK_DOB = "What is the patient's date of birth?"
ASK_DOB_AGAIN = "Please say the date of birth as day, month and year, for example, 12 March 1985."
ASK_YEAR = "And which year?"
ASK_CODE = "Please say the code, one digit at a time."
CODE_HELP = ("The code comes by text message to the number on the patient's record. If it has not come, reception can help. "
             "Say staff and I will ask reception to take over. " + ASK_CODE)
CODE_LENGTH = "It has six digits and is not the patient number. "
ASK_CALL_BACK = "What mobile number should they call you on?"      # pass_on.py
# Callers pause wherever they like: every digit heard so far is kept until ten are there, and all ten are read back.
PARTIAL_PHONE = {n: f"I got {n} digits. Please say the last {10-n} digits." for n in range(3, 9)} | {
    9: "I got 9 digits. Please say the last digit."}
WAIT_FOR_DIGITS = "Of course. Take your time."
DIGIT_PROMPTS = (WAIT_FOR_DIGITS, ASK_PHONE, recognition.ASK, recognition.ASK_HI, recognition.SEVEN,
                 ASK_PHONE_AGAIN, ASK_FIRST_HALF, TYPE_PHONE, SPEAK_PHONE, NOT_TEN, ASK_DOB, ASK_DOB_AGAIN, ASK_YEAR, ASK_CODE, ASK_CALL_BACK,
                 *PARTIAL_PHONE.values())
ASK_NAME = "What is the patient's full name?"
ASK_WHO = "Please say the patient's first name."
NEW_HINT = "If the patient is new to the hospital, say new patient. "
# The same words whether or not the number is on file: until a date of birth matches, nobody may learn who is a patient here.
NO_MATCH = "I could not match that number and date of birth. "
NEW_OR_NOT = NO_MATCH + "Is the patient new to the hospital?"
OTHER_PHONE = NO_MATCH + "It may be under another mobile number, or you can say staff. " + ASK_PHONE_AGAIN
TRIES = 3           # dates of birth that match nobody, on one call
NEW_REQUEST = re.compile(       # with or without a yes before it: "Is the patient new?" "Yes, new patient."
    r"(?:(?:yes|yeah|yep|haan|han|haa|ji|हाँ|हां|जी)[ ,।]+){0,3}(?:"
    r"(?:(?:i am|i'm) (?:a )?|a )?(?:new patient|not registered|unregistered)|register me|"
    r"(?:main |mai )?(?:naya|nayi|new) patient(?: hu| hoon| hai)?|"
    r"(?:mera )?registration (?:nahi|nahin) (?:hai|hua)|(?:मैं )?(?:नया|नई|नए|new) (?:पेशेंट|मरीज़?|patient)(?: हूँ| हूं| है| हैं)?|"
    r"(?:मेरा )?(?:रजिस्ट्रेशन|पंजीकरण|registration) नहीं (?:है|हुआ))(?:[ ,]+(?:please|ji|जी))?"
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
                        r"|अपॉइंटमेंट (?:को )?(?:बदल|आगे|पीछे|शिफ्ट|रीशेड्यूल|किसी और दिन)|(?:समय|तारीख|दिन|टाइम) बदल"
                        r"|\bappointment (?:badal|change kar|shift kar)")
# "Cancel में appoint" is how the recogniser wrote "cancel my appointment" on a real call
CANCEL = re.compile(r"\bcancel (?:my|the) (?:appointment|booking|visit)\b|(?<!\w)(?:cancel|कैंसल|कैंसिल) (?:(?:में|मे|मेरा|मेरी|माय|माई|mein|me|mera|meri|my|the) )?(?:appoint(?:ment)?|अपॉइंटमेंट)(?!\w)|अपॉइंटमेंट (?:को )?(?:रद्द|कैंसल|कैंसिल|केंसल)"
                    r"|\bappointment (?:cancel|radd) kar")
BILL = re.compile(r"\bbill(?:ing)?(?: status)?\b|\binvoice\b|\bhow much (?:do i|to) pay\b|(?<![\u0900-\u097f])बिल(?![\u0900-\u097f])")
REPORT = re.compile(r"\breport status\b|\b(?:my|lab|test|blood) (?:reports?|results?)\b|मेरी रिपोर्ट|(?:जांच|जाँच|टेस्ट) की रिपोर्ट"
                    r"|रिपोर्ट (?:आ गई|आई|तैयार|कब)")
# Their own place, never how busy the hospital is: "how many are ahead of me?", "when is my turn?", "मेरा नंबर कब आएगा?"
QUEUE = re.compile(r"\bmy (?:place in (?:the )?)?(?:queue|token|turn)\b|\b(?:queue|token) (?:position|status|number)\b|"
                   r"\bhow many (?:people |patients |persons )?(?:are )?(?:there )?(?:ahead of|before|in front of) (?:me|us|him|her)\b|"
                   r"\bmera (?:number|token) kab\b|\bmere (?:aage|pehle) kitne\b|\b(?:meri|hamari) baari\b|"
                   r"मेरा (?:नंबर|टोकन) कब|(?:मेरे|हमारे) (?:आगे|पहले) कितने|(?:मेरी|हमारी) बारी|मेरा टोकन")
REGISTER = re.compile(r"\bnew patient\b|\bregister(?: me| as a patient)?\b|\bregistration\b")
LOOKUP = re.compile(r"\b(?:am i (?:already )?registered|find my (?:patient )?record|look up my record)\b")
# Yes and no as people say them: "yes, that's right", "that is correct", "haan ji, bilkul sahi", "no, that's wrong",
# "नहीं, गलत है". Every word must come from these lists, so a correction ("no, it's 98765 43210") is neither.
YES_WORDS = frozenset("""yes yeah yep yup correct right ok okay sure exactly absolutely perfect fine confirm confirmed
    haan haa ha han ji sahi theek thik bilkul हाँ हां जी सही ठीक बिल्कुल बिलकुल हा""".split())
NO_WORDS = frozenset("no nope nah wrong not incorrect nahi nahin galat mat नहीं नही गलत ना मत".split())
FILLER_WORDS = frozenset("""that that's thats is it it's its this one the number name all good go ahead please
    book do as same i think hai है हैं वो यह ये सब कर करें कीजिए दीजिए दें दो करो बुक kar karo kijiye dijiye de do""".split())
# These say what to do with a visit. With a no they are still a no ("no, leave it as it is"). With a yes they are not a
# plain yes: "ok, leave it" and "yes, cancel it" used to book the time on offer. A move or a cancellation that was just
# read out has its own reader (CHANGE_ACTION).
ACTION_WORDS = frozenset("""move change cancel shift keep leave badal rehne बदल बदलें बदलिए बदलो रद्द कैंसल कैंसिल रहने""".split())


def answer_words(words):
    tokens = words.replace(",", " ").split()
    if not tokens or any(t not in YES_WORDS | NO_WORDS | FILLER_WORDS | ACTION_WORDS for t in tokens):
        return None
    if any(t in NO_WORDS for t in tokens):
        return "no"
    if any(t in ACTION_WORDS for t in tokens):
        return "mixed" if any(t in YES_WORDS for t in tokens) else None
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


FILLERS = frozenset("and then so ok okay yes yeah uh um er haan ji aur phir और फिर जी हां हाँ".split())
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


def figures(words):
    """The digits that can belong to a number or a code: "can I come at 11:30" and "the 29th of December" hold none."""
    if phone_piece(words) or number_in(words)[0]:
        return digits(words)
    return digits(spoken_time.strip(words))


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


def number_in(text):
    """(mobile number, was it all they said) when a sentence holds exactly one: "my number is 98…, I need a skin doctor"."""
    runs, run, other, repeat = [], "", False, 1
    for token in re.findall(r"[^\W\d_]+|\d+", natural.spelling(text.casefold())) + ["."]:
        digit = token if token.isdigit() else PHONE_WORDS.get(token, "")
        if token in ("double", "triple") and run:
            repeat = 2 if token == "double" else 3
            continue
        if digit:
            run += digit * repeat if len(digit) == 1 else digit
        else:
            if len(run) >= 6:
                runs.append(run)
            run = ""
            other = other or token not in NUMBER_LEAD
        repeat = 1
    found = phone_number(runs[0]) if len(runs) == 1 else None
    return found, bool(found) and not other


def without_number(text):
    """The other parts of a sentence that also held the number: "my number is 98… and is there parking?"."""
    parts = re.split(r"[,.;?!।]+\s*|\s+(?:and|aur|और)\s+", text)
    rest = [p for p in parts if p.strip() and not number_in(p)[1]]     # only a part that is nothing but the number goes
    return ", ".join(rest)


NUMBER_LEAD = frozenset(". yes yeah ok okay sure please haan ji it is it's its s my the mobile phone number नंबर मेरा है मोबाइल फोन जी हां हाँ".split())


def use_number(db, call, number, reply, aside=False):
    """They gave the number before it was asked for, or along with something else: read it back instead of asking for it."""
    row = db.execute("""SELECT s.stage, s.phone FROM hospital_sessions s JOIN calls c ON c.id=s.call_id
        WHERE s.call_id=%s AND NOT c.paused""", (call,)).fetchone()
    if not row or row[0] != "phone" or row[1]:
        return reply
    readback = f"I heard {grouped(number)}. Is that right?"
    asks = next((q for q in (ASK_PHONE, ASK_PHONE_AGAIN, ASK_FIRST_HALF) if q in reply), None)
    if not asks and not aside:
        return reply
    save(db, call, stage="confirm_phone", phone=number, failures=0)
    if asks:
        return reply.replace(asks, readback)
    parts = re.split(r"(?<=[.!?।])\s+", reply.strip())          # the answer to the other part, then the number
    if len(parts) > 1 and re.search(r"\?$|carry on|जब आप तैयार", parts[-1]):
        parts = parts[:-1]
    return " ".join([*parts, readback])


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
                       r"the patient is|it'?s|it is|(?:mera|unka|uska|patient ka|mareez ka|mariz ka) (?:poora |pura )?naam|"
                       r"naam|मेरा नाम|उनका नाम|मरीज का नाम|नाम)\s+", re.IGNORECASE)


# A clinician's title is ambiguous during both initial entry and correction.
# Ask for the patient's own name without the title before storing anything.
CLINICIAN_TITLE = re.compile(r"(?:dr|doctor|doc|डॉ|डॉक्टर|डाक्टर)\.?(?:\s|$)", re.I)


# Never part of a patient's name: answers, and the hospital's own words. "हाँ, सही है" once came back from the recogniser as
# "Haan. Dermatology." and was saved as a name.
NOT_NAMES = frozenset("""yes yeah yep yup no nope not ok okay correct right wrong sure confirm confirmed thanks thank please sorry hello
haan haanji nahi nahin sahi theek thik galat bilkul hai hain हाँ हां जी नहीं नही सही ठीक गलत बिल्कुल है हैं
dermatology ophthalmology orthopaedics orthopedics orthopaedic orthopedic paediatrics pediatrics cardiology neurology radiology pathology
gynaecology gynecology dentistry urology oncology psychiatry nephrology gastroenterology physiotherapy ent opd medicine department
hospital clinic appointment booking reception doctor number mobile phone name surname question""".split())
YES_OR_NO_FIRST = re.compile(r"^(?:(?:yes|yeah|yep|yup|no|nope|haan|haanji|ji|nahi|nahin|हाँ|हां|जी|नहीं|नही)[ ,.।]+)+(?=\S)", re.I)


def full_name(words):
    """A name said on its own or as 'my name is ...' / 'the name is ...' / 'it's ...'."""
    text = NAME_LEAD.sub("", YES_OR_NO_FIRST.sub("", words.strip()))
    if CLINICIAN_TITLE.match(text):
        return None
    text = re.sub(r"\s+(?:है|हैं|hai|hain|please)$", "", text, flags=re.I)
    parts = text.split()
    if any(p.strip(".,").casefold() in NOT_NAMES for p in parts):
        return None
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
    if values.get("stage") in ("done","failed","phone") or "target" in values:
        values.update(move_choices=None, move_day=None, move_clinic=None, move_part=None, move_period=None)
        values.setdefault("move_reference",None)
    columns = ", ".join(f"{k}=%s" for k in values)
    db.execute(f"UPDATE hospital_sessions SET {columns}, updated_at=now() WHERE call_id=%s",
               [Jsonb(v) if k == "candidates" else v for k, v in values.items()] + [call])


class TooManyVisits(Exception):
    """Yet another visit is asked for on a call that has booked as many as one call may (more_visits.MOST): a person takes it."""


ANOTHER_VISIT = "Another visit wanted after several were booked"
ANOTHER = re.compile(r"\b(?:another|second|one more|also|too|as well|new|extra|aur ek|ek aur|bhi|doosr\w*|dusr\w*)\b|एक और|और एक|दूसर|भी(?: |$)|नया|नयी|नई")
WANTS_VISIT = re.compile(r"\b(?:i|we|he|she|they|my \w+) (?:\w+ )?(?:wants?|needs?|(?:woul)?d like|have to|has to)\b.{0,30}\b(?:book|appointment|visit|see|slot)|"
                         r"\bi'd like\b.{0,30}\b(?:book|appointment|visit|see)|\b(?:can|could) (?:you |i |we )(?:please )?(?:book|make|get|see|have)\b(?! (?:it|that|this)\b)|"
                         r"\bbook (?:an?|my|for|me|with|him|her)\b|(?:appointment|अपॉइंटमेंट|अपॉइन्टमेंट).{0,12}(?:chahiye|lena|leni|book kar|चाहिए|लेना|लेनी|बुक कर)|"
                         r"(?:dikhana|दिखाना|मिलना) (?:hai|है)")


def another_visit(db, call, text):
    """"Also book my son with Dr Shah", once a visit was booked on this call, and not "yes, book it" said again."""
    raw = natural.fold(text.casefold())
    booked = {v["clinic"] for v in more_visits.booked(db, call)}
    clinics = {r[0] for r in natural.mentioned_clinics(doctor_choice.catalogue(db), raw)}
    return bool(clinics - booked or ANOTHER.search(raw) or WANTS_VISIT.search(raw))


def begin(db, call, purpose, request=None):
    """Start identifying the caller; the request that started it ("move my appointment to Friday") is kept for after."""
    if purpose == "book" and more_visits.settled(db, call):
        more_visits.open_next(db, call)
    db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,request) VALUES (%s,'phone',%s,%s)
        ON CONFLICT (call_id) DO UPDATE SET stage='phone', purpose=excluded.purpose, candidates=NULL, other_than=NULL,
        last_phone=CASE WHEN length(hospital_sessions.phone)=10 THEN hospital_sessions.phone ELSE hospital_sessions.last_phone END, phone=NULL,
        patient=NULL, name=NULL, born=NULL, born_part=NULL, draft_kind=NULL, recognition=NULL, failures=0, code_digest=NULL,code_until=NULL, target=NULL, new_slot=NULL, move_choices=NULL,move_day=NULL,move_clinic=NULL,move_part=NULL,move_period=NULL, request=excluded.request,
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
CHANGE_ACTION = {
    "cancel": re.compile(r"(?:yes |yeah |ok |okay |haan |जी हां |हां )(?:please )?"
                         r"(?:cancel (?:it|that|my appointment)|(?:रद्द|कैंसल) (?:करें|कर दो)|cancel karo)(?: please)?"),
    "move": re.compile(r"(?:yes |yeah |ok |okay |haan |जी हां |हां )(?:please )?"
                       r"(?:(?:move|change|shift|reschedule) (?:it|that|my appointment)|बदल (?:दें|दो)|badal do)(?: please)?"),
}


# The same said in any other order ("haan, cancel kar dijiye", "yes, I want to cancel it"): every word has to be a yes, the
# change just read out, or one of these. One word outside them, a "not" or a "wait", and it is no consent.
CHANGE_WORDS = {"cancel": frozenset("cancel कैंसल कैंसिल रद्द radd".split()),
                "move": frozenset("move change shift reschedule बदल बदलो शिफ्ट चेंज badal badlo".split())}
SAYS_YES = frozenset("yes yeah yep yup sure ok okay correct right absolutely fine works good haan han ha ji bilkul theek thik sahi हां हा जी बिल्कुल ठीक सही".split())
DOES_IT = re.compile(r"\b(?:do it|go ahead|kar (?:do|dijiye|den|dena))\b|कर (?:दो|दें|दीजिए|दीजिये|देना)")
WITH_CONSENT = frozenset("""please it that this one the my appointment visit booking you can could i want to would like and go ahead do that's thats for me
मुझे है को इसे इसको उसे उसको यही यह ये वही वाला करना कर दीजिए दीजिये दो दें देना कीजिए कीजिये करिए करें करो चाहता चाहती हूं हूँ मेरा मेरी अपॉइंटमेंट अपॉइन्टमेंट प्लीज प्लीज़ कृपया
hai ko ise isse usko yahi yeh wahi wala karna kar dijiye den dena kijiye karo mujhe chahta chahti hoon mera meri""".split())


def change_consent(stage, words):
    text = natural.spelling(words)
    if CHANGE_YES.fullmatch(text) or CHANGE_ACTION[stage].fullmatch(text):
        return True
    said = text.split()
    if len(said) < 2 or not all(w in SAYS_YES or w in CHANGE_WORDS[stage] or w in WITH_CONSENT for w in said):
        return False
    if ("you" in said) != bool({"can", "could"} & set(said)):       # "you can cancel it", but not "do you cancel" or "I can"
        return False
    return bool(DOES_IT.search(text) or set(said) & (SAYS_YES | CHANGE_WORDS[stage]))


def retire_change(db, call):
    """A previous spoken proposal cannot survive a change of call ownership."""
    db.execute("""UPDATE hospital_sessions SET stage='done',target=NULL,new_slot=NULL,
        code_digest=NULL,code_until=NULL,original_slot=NULL,updated_at=now()
        WHERE call_id=%s AND stage IN ('move','cancel','code') AND purpose IN ('cancel','reschedule')""", (call,))


def pending_change(db, call):
    return bool(db.execute("""SELECT 1 FROM hospital_sessions WHERE call_id=%s
        AND stage IN ('move','cancel')""", (call,)).fetchone())


# Full first-person questions only. Additional words, symptoms, other
# patients and change instructions require ordinary free-speech screening.
SCHEDULE_QUERY = re.compile(
    r"(?:(?:meri|mera) )?(?:agli |agla |next )?(?:appointment|booking|visit) "
    r"(?:(?:ka |ki )?(?:time|samay|date|timing) )?"
    r"(?:(?:check karna (?:tha|hai)|pata karna (?:tha|hai)|bata (?:do|dijiye))"
    r"(?: kab hai| kitne baje hai)?|kab hai|kitne baje hai)")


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
    if CHECK.search(words) or SCHEDULE_QUERY.fullmatch(words):
        return "check"
    if QUEUE.search(words):
        return "queue"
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
    rest = re.sub(r"\s+(?:है|हैं|hai|hain|please)$", "", NAME_LEAD.sub("", words.strip()), flags=re.I).split()
    if any(natural.fold(word) in natural.QUESTION_VOCAB for word in rest):
        return False
    said = re.sub(r"\s+(?:है|हैं|hai|hain|please)$", "", NAME_LEAD.sub("", re.sub(r"[^\w\s'.-]", " ", heard).strip()), flags=re.I).split()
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
    subject = {"confirm_phone": r"(?:mobile |phone )?number", "confirm_name": r"(?:full )?name"}.get(stage)
    return bool(subject and re.fullmatch(
        rf"(?:(?:yes|yeah|correct) )?(?:that's|thats|that is|this is) my {subject}(?: yes)?", words))


NOW_DOING = {"reschedule": "Sure, I can help you move the visit. ", "cancel": "Sure, I can help you cancel the visit. ",
             "check": "Sure, I can look that up. ", "report": "Sure, I can look that up. ", "bill": "Sure, I can look that up. ",
             "queue": "Sure, I can look that up. "}


CODE_LEAD = re.compile(r"^(?:(?:yes|ok|okay|sorry|जी|हाँ) )?(?:(?:the |my )?(?:code|otp)(?: is|'s)?|it is|it's|(?:mera )?(?:code|otp) hai|(?:मेरा )?(?:कोड|ओटीपी)(?: है)?) ")


def plain_answer(db, call, words, heard=""):
    """True for a digits, date, yes/no or name-only answer to the question just asked: nothing in it needs screening.
    Any other free speech still goes through the intent model."""
    row = db.execute("SELECT stage,phone FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    stage = row and row[0]
    if NEW_REQUEST.fullmatch(words) or NO_PHONE.fullmatch(words) or readback_yes(stage, words):
        return True
    if stage == "phone" and more_visits.SAME_NUMBER.fullmatch(words):
        return True
    if stage == "phone" and (continuation := REMAINDER.fullmatch(words)):
        return bool(phone_piece(continuation[1], continuation=True))
    if stage in ("phone", "confirm_phone"):
        return (bool(phone_number(words)) or agreed(words) or bool(answer_words(words))
                or (stage == "phone" and (1 if row[1] else 3) <= len(phone_piece(words)) <= 9))
    if stage in ("dob", "new_dob"):
        if date_of_birth(words) is not None or spoken_time.only_a_date(words) or with_year(db, call, words):
            return True
        asked_if_new = stage == "dob" and db.execute("SELECT born FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
        return bool(asked_if_new and (agreed(words) or answer_words(words)))
    if stage == "code":
        words = CODE_LEAD.sub("", words)
        return bool(phone_piece(words)) or bool(re.fullmatch(r"(?:\d|zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple|\s)+", words))
    if stage == "move" and doctor_choice.plain(doctor_choice.catalogue(db), words):
        return True
    if stage in ("confirm_name", "move", "cancel"):
        return agreed(words) or bool(answer_words(words))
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
    switch = bool(not asked and patient and doctor_choice.SWITCH.search(natural.fold(words))
                  and more_visits.settled(db, call) and more_visits.booked(db, call, live=True))
    if switch:
        asked = "reschedule"
    if asked == "book" and patient and more_visits.settled(db, call):
        return more_visits.start(db, call_turn, other=True, words=call_turn.text)         # "register my son as a new patient"
    if asked and asked != "book" and more_visits.under_way(db, call):
        import booking_check
        if asked == "check" and row and row[0] in REASK and (line := booking_check.visit(db, call)):
            return line + " " + REASK[row[0]]                       # and on with the visit being arranged
        if row and row[0] != "failed":
            more_visits.let_go(db, call, whatever=True)             # something else is wanted: about a visit that exists
            save(db, call, stage="done", phone=None, candidates=[], failures=0)
            row, patient = session(db, call), db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0]
    if row is None and asked:
        db.execute("INSERT INTO hospital_sessions(call_id,stage,purpose) VALUES (%s,'done','identify')", (call,))
        row = session(db, call)
    if row and row[0] == "relation" and asked not in (None, "book"):
        save(db, call, stage="done")                # something else is wanted now: this question can wait for ever
        row = session(db, call)
    if row and row[0] not in ("done", "failed"):
        # A corrected request is not an answer to the identity question.
        # Keep attempts and identity fields intact, never carry a previous
        # date into a different operation or redirect an issued code.
        if (asked in ("reschedule", "cancel", "check", "report", "bill", "queue")
                and row[0] in ("phone", "confirm_phone", "dob", "who")
                and not (row[0] == "who" and match_name(words, row[3]))):
            # Do not extend a partial number's 60-second lifetime by
            # changing the purpose or repeating this question.
            before = db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
            db.execute("UPDATE hospital_sessions SET purpose=%s,request=%s WHERE call_id=%s",
                       (asked, words, call))
            heard = NOW_DOING[asked] if before == "book" else ""     # they changed their mind: say that it was heard
            if row[0] == "confirm_phone":
                return heard + f"I heard {grouped(row[2])}. Is that right?"
            if (row[0] == "phone" and row[2] and len(row[2]) in PARTIAL_PHONE
                    and db.execute("""SELECT updated_at>now()-interval '60 seconds' FROM hospital_sessions
                        WHERE call_id=%s""",(call,)).fetchone()[0]):
                return PARTIAL_PHONE[len(row[2])]
            return heard + reask(db, call, row[0])
        try:
            return converse(db, call_turn, words, language, handoff, row)
        except hospital_link.NotSent:
            if row[0] in ("move", "cancel"):
                save(db, call, stage="done", target=None, new_slot=None)
                call_control.settled(db, call, "rejected")
                return "I can't reach the hospital's records right now, so nothing was changed. " + handoff(db, call, "Hospital records unavailable")
            return "I can't reach the patient records right now. " + handoff(db, call, "Hospital records unavailable")
        except hospital_link.Unreachable:
            if row[0] in ("move","cancel"):
                save(db,call,stage="done",target=None,new_slot=None)
                audit.record(db, call, "hospital.change_unconfirmed", operation=row[0], appointment=str(row[9]), key=str(call_turn.turn_id))
                call_control.settled(db, call, "unknown")
                return "I could not confirm the appointment change. " + handoff(db,call,"Appointment change unconfirmed")
            return "I can't reach the patient records right now. " + handoff(db, call, "Hospital records unavailable")
        except hospital_link.Disabled:
            return handoff(db, call, "Voice booking switched off")
        except hospital_link.Refused as refused:
            if refused.error == "too_many_codes":
                return "I cannot send another code today. " + handoff(db, call, "Patient verification needs staff assistance")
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
    if not switch and len(mine := more_visits.people(db, call)) > 1:
        # Visits were booked for more than one person on this call. "Cancel my appointment" is never guessed at.
        patient = more_visits.meant(db, call, words)
        if not patient:
            save(db, call, stage="who", purpose=asked, patient=None, request=words, code_digest=None, code_until=None, failures=0,
                 candidates=[{"id": p, "first_name": name} for p, name in mine.items()])
            return more_visits.ask_who(mine.values())
        db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, call))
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
    "who": ASK_WHO, "name": ASK_NAME, "code": ASK_CODE, "whose": "Is this one for the same patient?",
    "relation": on_behalf.ASK,
    "confirm_name": "Was the name correct? Say yes or no.",
    "confirm_phone": "Was the number correct? Say yes or no.",
}


def reask(db, call, stage):
    """The open question again. Digits already given are kept, so only the rest of the number is asked for."""
    if stage == "phone":
        row = db.execute("""SELECT length(phone),recognition FROM hospital_sessions
            WHERE call_id=%s AND stage='phone' AND updated_at>now()-interval '60 seconds'""", (call,)).fetchone()
        if row and row[1] == "ask" and not row[0]:
            return recognition.ASK
        if row and row[1] == "ask" and row[0] == 7:
            return recognition.SEVEN
        if row and row[0] in PARTIAL_PHONE:
            return PARTIAL_PHONE[row[0]]
    return REASK[stage]


def keep_digits(db, call, held):
    """Fewer than ten digits so far: keep them and ask for the rest. From seven on, one may have been lost in the middle,
    so the caller hears which ones they are."""
    save(db, call, phone=held)
    return (f"I heard {spaced(held)}. " if len(held) >= 7 else "") + PARTIAL_PHONE[len(held)]


def look_up(db, call, phone, purpose, handoff):
    """The records on a supplied number, and the next question. DOB must still match."""
    found = hospital_link.request("GET", "/patients/lookup", params={"phone": phone})["patients"]
    audit.record(db, call, "hospital.lookup", matches=len(found))
    bound = db.execute("SELECT edit_patient FROM hospital_sessions WHERE call_id=%s",(call,)).fetchone()[0]
    if bound is not None:
        found = [person for person in found if person["id"] == bound]
        if not found:
            save(db,call,stage="phone",phone=None,candidates=None)
            if db.execute("SELECT language FROM calls WHERE id=%s",(call,)).fetchone()[0]=="hi-IN":
                return "सिर्फ मरीज़ के पंजीकृत मोबाइल नंबर का उपयोग कर सकती हूँ। फिर कोशिश करें या रिसेप्शन से मदद माँगें।"
            return ("I can only use the mobile number registered for this patient. "
                    "You can try again or ask reception for help.")
    before = more_visits.booked(db, call)[-1] if purpose == "book" and more_visits.under_way(db, call) else None
    if before:
        not_them = db.execute("SELECT other_than FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
        found = [p for p in found if p["id"] != not_them]
        if not_them != before["patient"] and [p["id"] for p in found] == [before["patient"]]:
            # The only record there is the one we just booked for: the same person after all, or somebody new to us?
            save(db, call, stage="whose")
            return more_visits.whose(before["name"])
    # What is known about this number stays between us and the hospital: the question is the same for everybody.
    save(db, call, stage="dob", candidates=found, patient=None, born=None, failures=0)
    return (NEW_HINT if purpose == "book" else "Thank you. ") + ASK_DOB


def ask_name(db, call, lead=""):
    """Registering: the name, or the one they said before we asked."""
    import steps
    said = steps.named_so_far(db, call)      # "it is for Charan", said before we asked
    if said and re.search(r"[\u0900-\u097f]", said):
        save(db, call, stage="name", patient=None, name=None, failures=0)      # records are kept in English letters: hear it once more
        return lead + f"What is {said}'s full name?"
    if said and " " in said:
        save(db, call, stage="confirm_name", patient=None, name=said, failures=0)
        return lead + f"I have the name as {said}. Is that right?"
    save(db, call, stage="name", patient=None, name=said, failures=0)
    return lead + (f"What is {said}'s last name?" if said else ASK_NAME)


REGISTERING = "I can register the patient now. "


def misses(db, call):
    """How many dates of birth matched nobody on this call."""
    return db.execute("SELECT count(*) FROM call_events WHERE call_id=%s AND kind='hospital.verification_failed'", (call,)).fetchone()[0]


def no_match(db, call, purpose, said, handoff):
    """The number and date of birth belong to no patient. Said and done alike for a number on file and one that is not."""
    audit.record(db, call, "hospital.verification_failed")
    tries = misses(db, call)
    if tries >= TRIES:
        save(db, call, stage="failed", born=None)
        return "I could not verify the patient. " + handoff(db, call, "Patient verification failed")
    if purpose == "book":
        request = db.execute("SELECT request FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0] or ""
        save(db, call, born=said, failures=0)
        return ask_name(db, call, REGISTERING) if REGISTER.search(request) or NEW_REQUEST.search(request) else NEW_OR_NOT
    if tries == 1:
        save(db, call, born=said, failures=0)
        return NO_MATCH + ASK_DOB_AGAIN
    save(db, call, stage="phone", phone=None, candidates=[], born=None, failures=0)
    return OTHER_PHONE


def who_is_it(db, call, phone, born, found):
    """The patients on this number with this date of birth. LOCKED when too many were tried for the number."""
    import steps
    try:
        ids = {p["id"] for p in hospital_link.check("/patients/identify", {"phone": phone, "date_of_birth": born.isoformat()})["patients"]}
    except hospital_link.Refused as refused:
        if refused.error != "locked":
            raise
        return LOCKED
    not_them = db.execute("SELECT other_than FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
    matched = [p for p in found if p["id"] in ids and p["id"] != not_them]
    named = steps.named_so_far(db, call)
    meant = match_name(natural.fold(named), found) if named and len(found) > 1 else None
    return [p for p in matched if meant in (None, p["id"])]     # "for Rohan", and then their own date of birth: not Rohan


LOCKED = object()


def registered(db, call_turn, language, handoff, purpose, phone, name, born, words):
    """Make the record, and go on with what they called for."""
    call = call_turn.call_id
    try:
        made = hospital_link.request("POST", "/patients", key=call_turn.turn_id, json={
            "full_name": name, "date_of_birth": born.isoformat(), "phone": phone, "language": language[:2]})
    except hospital_link.Refused as refused:
        if refused.error != "too_many_registrations":
            raise
        save(db, call, stage="failed", born=None)
        return handoff(db, call, "Patient verification needs staff assistance")
    if not made["created"]:
        # A matching record already exists. Registration cannot bypass a
        # failed DOB check, expose a record number or issue a new grant.
        save(db, call, stage="failed", born=None)
        return handoff(db, call, "Existing registration needs verification")
    audit.record(db, call, "hospital.registered", mrn=made["mrn"], created=True)
    save(db, call, patient=made["id"], candidates=[], born=None)
    permission.born(db, call, made["id"], born, datetime.now(ZoneInfo("Asia/Kolkata")).date())
    lead = "The patient is now registered. " + \
        f"The patient number is {spaced(made['mrn'])}. Please keep this number."
    reply = identified(db, call_turn, words, language, handoff, purpose, made["id"], name.split()[0], greet=False)
    if reply is READY:
        save(db, call, intro=lead)
        return READY
    return lead + " " + reply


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
def code_help(db, call, handoff):
    """Say where the code is, three times for one code. Then a person helps."""
    told = db.execute("""SELECT count(*) FROM turns t JOIN hospital_sessions s ON s.call_id=t.call_id WHERE t.call_id=%s
        AND t.at>s.code_until-interval '5 minutes' AND strpos(t.reply,%s)>0""", (call, CODE_HELP.split(".")[0])).fetchone()[0]
    if told < 3:
        return CODE_HELP
    save(db, call, stage="failed", code_digest=None)
    return handoff(db, call, "Patient verification needs staff assistance")


def clarify(db, call, failures, handoff, prompt):
    """Give a concrete repair, then involve the desk instead of looping."""
    if failures >= 2:
        return handoff(db, call, "Patient verification needs staff assistance")
    save(db, call, failures=failures + 1)
    return prompt


def with_year(db, call, words):
    """"4 April" in one turn and "1985" in the next are one date of birth."""
    part = db.execute("SELECT born_part FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    return date_of_birth(f"{part[0]} {words}") if part and part[0] and not spoken_time.only_a_date(words) else None


def birth_date(db, call, words):
    """(the date of birth, None), or (None, what to ask) when only the day and month were said."""
    said = date_of_birth(words) or with_year(db, call, words)
    if said:
        save(db, call, born_part=None)
        return said, None
    if spoken_time.only_a_date(words):
        save(db, call, born_part=words)
        return None, ASK_YEAR
    return None, None


def converse(db, call_turn, words, language, handoff, row):
    call = call_turn.call_id
    stage, purpose, phone, candidates, patient, name, born, code, failures, target, new_slot = row
    if stage in ("phone", "confirm_phone", "name", "confirm_name", "new_dob", "dob"):
        import registration_flow
        if registration_flow.active(db, call):
            return registration_flow.answer(db, call_turn, words, language, handoff, row)
    if stage in ("dob", "who") and NEW_REQUEST.fullmatch(words):
        # A new record never opens an old one, so this is safe after a date that did not match, too.
        if purpose != "book":
            return handoff(db, call, "Patient verification needs staff assistance")
        if stage == "who":
            save(db, call, candidates=[], born=None)
        return ask_name(db, call)
    if stage == "relation":                         # the patient is identified; this only says who is calling
        on_behalf.keep(db, call, patient, on_behalf.answered(call_turn.text))
        save(db, call, stage="done", failures=0)
        return permitted(db, call, language, handoff)
    if stage == "whose":
        last = more_visits.booked(db, call)[-1]
        same = more_visits.same_patient(words, last["name"], more_visits.spoken_of(db, call))
        if same is None:
            return clarify(db, call, failures, handoff, REASK["whose"])
        if same:                        # identified earlier on this call
            return identified(db, call_turn, words, language, handoff, purpose, last["patient"], last["name"])
        if phone:                       # the number is known, and the record on it is not theirs
            save(db, call, other_than=last["patient"], failures=0)
            return look_up(db, call, phone, purpose, handoff)
        question = begin(db, call, "book", db.execute("SELECT request FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0])
        save(db, call, other_than=last["patient"])
        return more_visits.SAME_NUMBER_HINT + question
    if stage == "phone":
        result = recognition.reply(db, call_turn, words, language, handoff, purpose, phone)
        if result is not None:
            return result
        if more_visits.SAME_NUMBER.fullmatch(words) and not phone:
            known = db.execute("SELECT last_phone FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]
            if known:                   # read back and confirmed for the visit before
                save(db, call, phone=known, failures=0)
                return look_up(db, call, known, purpose, handoff)
        if NEW_REQUEST.fullmatch(words) and purpose == "book":
            save(db, call, phone=None)
            return "I can help you register. I need a mobile number for the new record. " + ASK_PHONE_AGAIN
        continuation = REMAINDER.fullmatch(words)
        number = None if continuation else phone_number(words)
        piece = phone_piece(continuation[1], continuation=True) if continuation else phone_piece(words)
        kept = False
        if not number and phone:
            # A caller may pause after the first group. Only join a bare
            # continuation on this locked call, never two complete numbers.
            fresh = db.execute("""SELECT updated_at > now()-interval '60 seconds'
                FROM hospital_sessions WHERE call_id=%s""", (call,)).fetchone()[0]
            again = bool(PHONE_LEAD.match(natural.spelling(words)))         # "my number is ..." starts over
            if fresh and piece == phone and again:
                # Explicit restatement, not five new digits. Do not extend expiry.
                return PARTIAL_PHONE[len(phone)]
            if not piece and not figures(words):
                kept = fresh                    # nothing about the number was said: it is not thrown away
            else:
                piece = piece or phone_piece(" ".join(w for w in words.split() if w not in FILLERS))
                if fresh and piece and not again:
                    if number := phone_number(phone + piece):
                        kept = False
                    elif len(phone + piece) in PARTIAL_PHONE:
                        return keep_digits(db, call, phone + piece)
            if not number and not kept:
                save(db, call, phone=None)
        if not number and not kept and not continuation and len(piece) in PARTIAL_PHONE and piece[0] in "6789":
            return keep_digits(db, call, piece)
        if not number:
            if misses(db, call) and NO.fullmatch(words):        # no other number to try
                save(db, call, stage="failed", born=None)
                return handoff(db, call, "Patient record not matched")
            if failures >= 2:
                return handoff(db, call, "Patient verification failed")
            if kept:                                            # without extending the digits' sixty seconds
                db.execute("UPDATE hospital_sessions SET failures=%s WHERE call_id=%s", (failures + 1, call))
                return PARTIAL_PHONE[len(phone)]
            save(db, call, failures=failures + 1)
            heard = piece or figures(words)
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
        return look_up(db, call, phone, purpose, handoff)
    if stage == "who":
        on_call = purpose != "book" and {c["id"] for c in candidates} <= set(more_visits.people(db, call))
        chosen = more_visits.meant(db, call, words) if on_call else match_name(words, candidates)
        if not chosen:
            if failures >= 2:
                return handoff(db, call, "Patient verification needs staff assistance")
            if failures >= 1:
                save(db, call, failures=2)
                return ("I could not match that name to this number. If the patient is new to the hospital, say new patient. "
                        "Otherwise say speak to staff.")
            save(db, call, failures=failures + 1)
            if on_call:
                return more_visits.ask_who(c["first_name"] for c in candidates)
            return "I could not match that name to this number. " + ASK_WHO
        if on_call:                     # both were identified earlier on this call
            return identified(db, call_turn, words, language, handoff, purpose, chosen,
                              next(c["first_name"] for c in candidates if c["id"] == chosen))
        if not born:                    # never without a date of birth that matched
            save(db, call, stage="dob", patient=None, failures=0)
            return "Thank you. " + ASK_DOB
        return matched_one(db, call_turn, words, language, handoff, purpose, candidates, chosen, born)
    if stage == "dob":
        said, ask = birth_date(db, call, words)
        if born and not said and purpose == "book":             # "Is the patient new to the hospital?"
            if agreed(words):
                return ask_name(db, call, REGISTERING)
            if answer_words(words) == "no":
                save(db, call, born=None, failures=0)
                return "All right. " + ASK_DOB_AGAIN
            return ask or clarify(db, call, failures, handoff, "Is the patient new to the hospital?")
        if not said:
            return ask or clarify(db, call, failures, handoff, ASK_DOB_AGAIN)
        if said == born:                # the same date again: the hospital has answered that one
            return no_match(db, call, purpose, said, handoff)
        found = who_is_it(db, call, phone, said, candidates or [])
        if found is LOCKED:
            save(db, call, stage="failed", born=None)
            return "I could not verify the patient. " + handoff(db, call, "Patient verification failed")
        if not found:
            return no_match(db, call, purpose, said, handoff)
        if len(found) > 1:              # twins on one number
            save(db, call, stage="who", candidates=found, born=said, failures=0)
            return "Thank you. " + ASK_WHO
        return matched_one(db, call_turn, words, language, handoff, purpose, candidates, found[0]["id"], said)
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
        corrected = None if yes or agreed(words) or answer_words(words) else full_name(words)
        if corrected and corrected.casefold() == name.casefold():
            return clarify(db, call, failures, handoff, "That matches what I heard. " + REASK["confirm_name"])
        if corrected and len(corrected.split()) >= 2 and not NEW_REQUEST.fullmatch(words):
            save(db, call, name=corrected, failures=0)
            return f"I have the name as {corrected}. Is that right?"
        if not yes:
            return clarify(db, call, failures, handoff, REASK["confirm_name"])
        if born:                        # given before, and it matched nobody
            if match_name(natural.fold(name), candidates or []):
                # Somebody of this name is on this number with another date of birth. A person sorts out which is right.
                save(db, call, stage="failed", born=None)
                return handoff(db, call, "Existing registration needs verification")
            return registered(db, call_turn, language, handoff, purpose, phone, name, born, words)
        save(db, call, stage="new_dob", failures=0)
        return ASK_DOB
    if stage == "new_dob":
        said, ask = birth_date(db, call, words)
        if not said:
            return ask or clarify(db, call, failures, handoff, ASK_DOB_AGAIN)
        return registered(db, call_turn, language, handoff, purpose, phone, name, said, words)
    if stage == "code":
        said = phone_piece(CODE_LEAD.sub("", words)) or digits(words)
        valid, request, marker = db.execute("SELECT code_until>clock_timestamp(),request,recognition FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
        if patient is None:
            patient = recognition.pending(marker)
        if not valid:
            save(db,call,stage="failed",code_digest=None)
            return handoff(db,call,"Patient verification failed")
        if NO_CODE.fullmatch(words) or PATIENT_NUMBER.fullmatch(words):
            return code_help(db, call, handoff)
        if not said:                # not a number at all ("one second, it is on the other phone"): no try is used up
            return ASK_CODE
        if not hmac.compare_digest(code_hash(call,patient,purpose,said), code or ""):
            if failures >= 2:
                save(db, call, stage="failed")
                return "I could not verify the code. " + handoff(db, call, "Patient verification failed")
            save(db, call, failures=failures + 1)
            return "That code does not match. " + ("" if len(said) <= 6 else CODE_LENGTH) + ASK_CODE
        save(db, call, stage="done", failures=0, code_digest="verified")
        if marker and marker.startswith("code:"):
            return recognition.finish_code(db, call_turn, words, language, handoff, purpose, patient)
        permission.confirmed(db, call, patient)
        if purpose == "book":
            return permitted(db, call, language, handoff)
        return act(db, call_turn, request or words, language, handoff, purpose, patient)
    if stage in ("move", "cancel") and target is None:
        return which_one(db, call_turn, words, handoff, purpose, patient, candidates, failures)
    if stage in ("move", "cancel") and words == "repeat":
        return repeat_change(db, call, patient, stage, target, new_slot)
    if stage == "move":
        return moving(db, call_turn, words, purpose, patient, target, new_slot, language)
    if stage == "cancel":
        return cancelling(db, call_turn, words, patient, target, failures)
    return None


def matched_one(db, call_turn, words, language, handoff, purpose, candidates, patient, born):
    call = call_turn.call_id
    save(db,call,edit_patient=None)
    permission.born(db, call, patient, born, datetime.now(ZoneInfo("Asia/Kolkata")).date())
    save(db, call, born=None)
    first = next((c["first_name"] for c in candidates if c["id"] == patient), "")
    return identified(db, call_turn, words, language, handoff, purpose, patient, first)


def identified(db, call_turn, words, language, handoff, purpose, patient, first, greet=True):
    call = call_turn.call_id
    db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, call))
    purpose = resume.after_verification(db, call, patient, purpose)
    save(db, call, stage="done", purpose=purpose, patient=patient, failures=0, **({"name": first} if first else {}))
    audit.record(db, call, "hospital.identified", purpose=purpose)
    shared = len(db.execute("SELECT candidates FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0] or ()) > 1
    on_behalf.note(db, call, patient, call_turn.text, shared)
    if purpose == "book":
        return permitted(db, call, language, handoff, "Thank you. " if greet else "")
    thanks = (f"Thank you, {first}. " if not on_behalf.someone_else(db, call) else "Thank you. ") if greet and first else ""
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
    if on_behalf.someone_else(db, call) and on_behalf.of(db, call) != "named":
        return "Thank you."                         # the caller is not the patient
    return f"Thank you, {first}." if first else "Thank you."


def already_booked(db, call):
    """A visit they already have with the doctor about to be offered. A person at the desk mentions it before booking a
    second one: it is often forgotten, or was made by somebody else in the family. "" when there is none, and for a caller
    who is booking for another person: a date of birth does not show that the patient wants their visits talked about."""
    if on_behalf.someone_else(db, call):
        return ""
    patient, his_doctor, doctor = db.execute("""SELECT c.his_patient, k.his_doctor, k.clinician FROM calls c
        LEFT JOIN clinics k ON k.id=c.clinic WHERE c.id=%s""", (call,)).fetchone()
    if not patient or not his_doctor:
        return ""
    try:
        found = upcoming(patient)
    except (hospital_link.Unreachable, hospital_link.Refused, hospital_link.Disabled):
        return ""                       # nice to know, never a reason to hold up the booking
    now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    visit = next((a for a in found if a["doctor_id"] == his_doctor and starts(a) > now), None)
    return f"There is already a visit booked with {doctor} on {spoken(starts(visit))}. " if visit else ""


def code_hash(call,patient,purpose,code):
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(),
                       f"verify:{call}:{patient}:{purpose}:{code}".encode(),"sha256").hex()


def permitted(db, call, language, handoff, thanks=""):
    """READY when this caller may book for the patient, or what has to come first: who they are, a code from the patient's
    own phone, or a person (permission.py)."""
    may = permission.to_book(db, call)
    if may == "yes":
        return READY
    audit.record(db, call, "booking.permission", needs=may)
    db.execute("UPDATE calls SET offered=NULL, slot_choices=NULL, offer_expires_at=NULL WHERE id=%s", (call,))
    if may == "expired":
        return account_expired(db, call, language, handoff)
    if may == "ask":
        save(db, call, stage="relation", failures=0)
        return thanks + on_behalf.ASK
    if may == "code":
        patient = db.execute("SELECT his_patient FROM calls WHERE id=%s", (call,)).fetchone()[0]
        save(db, call, purpose="book", patient=patient)
        try:
            return thanks + send_code(db, call, patient, language, consent=True)
        except (hospital_link.Refused, hospital_link.Unreachable, hospital_link.Disabled):
            pass                        # too many codes today, or no answer: a person checks who may book
        save(db, call, stage="done", failures=0)
        return thanks + "I could not send a code to the patient's phone. " + handoff(db, call, "Patient verification needs staff assistance")
    save(db, call, stage="done", failures=0)
    return thanks + permission.CHILD_LINE + handoff(db, call, permission.REASON)


def send_code(db, call, patient, language, consent=False):
    code = f"{secrets.randbelow(10 ** 6):06d}"
    hospital_name = os.environ.get("HOSPITAL_NAME_HI" if language == "hi-IN" else "HOSPITAL_NAME") or ""
    body = (f"{hospital_name}: आपका सत्यापन कोड {code} है। यह कोड किसी को न बताएँ।" if language == "hi-IN"
            else f"{hospital_name}: your verification code is {code}. Do not share it with anyone.")
    if consent:                         # this one is meant to be passed on, by the patient, if they agree
        body = (f"{hospital_name}: कोई आपके लिए अपॉइंटमेंट के बारे में कॉल कर रहा है। आप सहमत हों तभी उन्हें यह कोड बताएँ: {code}" if language == "hi-IN"
                else f"{hospital_name}: someone is calling us about a visit for you. Only if you agree, give them this code: {code}")
    hospital_link.request("POST", "/messages", json={"patient_id": patient, "kind": "verification", "body": body.strip(": ")})
    purpose = db.execute("""UPDATE hospital_sessions SET code_until=now()+interval '5 minutes'
        WHERE call_id=%s RETURNING purpose""",(call,)).fetchone()[0]
    save(db, call, stage="code", code_digest=code_hash(call,patient,purpose,code), failures=0)
    audit.record(db, call, "hospital.code_sent")
    if consent:
        return "Because this is for somebody else, I sent a six digit code to the mobile number on the patient's record. " + ASK_CODE
    return ("For your security, I requested a six digit code for the mobile number on the patient's record. " + ASK_CODE)


def upcoming(patient):
    return hospital_link.request("GET", f"/patients/{patient}/appointments")


def private_visit(db, purpose, patient):
    """Is one of the visits we would read out in a department that says something by itself (permission.SENSITIVE)? A
    relative knows the number and the date of birth, so those need the code from the patient's own phone."""
    visits = upcoming(patient) if purpose == "check" else [v["appointment"] for v in hospital_link.request("GET", f"/patients/{patient}/queue")]
    return any(permission.is_sensitive(*(row or ())) for row in (db.execute("SELECT department, department_code FROM clinics WHERE his_doctor=%s",
                                                                          (v["doctor_id"],)).fetchone() for v in visits))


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


def visit_on_call(db, call):
    """The visit this call has booked, moved or just looked up, as the hospital holds it now: (clinic id, doctor, start).

    None when there is none, or when it is no longer certain whose it is; empty when the hospital no longer shows it.
    A visit that was only looked up counts for three minutes, as in checked_visit."""
    row = db.execute("""SELECT c.his_patient, b.his_appointment, CASE WHEN h.cancelled IS NOT TRUE THEN h.changed_to END FROM calls c LEFT JOIN hospital_sessions h ON h.call_id=c.id
        LEFT JOIN bookings b ON b.call_id=c.id AND b.cancelled_at IS NULL AND b.his_patient IS NOT DISTINCT FROM c.his_patient
        WHERE c.id=%s AND c.his_patient IS NOT NULL AND NOT c.identity_disputed
        AND (h.call_id IS NULL OR h.stage='done' AND h.patient=c.his_patient)
        AND (b.his_appointment IS NOT NULL OR h.changed_to IS NOT NULL AND h.cancelled IS NOT TRUE OR h.purpose='check' AND h.updated_at > now()-interval '3 minutes')
        ORDER BY b.made_at DESC NULLS LAST, b.his_appointment DESC NULLS LAST LIMIT 1""",
                     (call,)).fetchone()
    if not row:
        return None
    found = [a for a in upcoming(row[0]) if row[1] in (None, a["id"]) and (row[1] or row[2] in (None, starts(a)))]
    clinic = clinic_of(db, found[0]) if found else None
    return (clinic[0], clinic[2], starts(found[0])) if clinic else ()


def visits_on_call(db, call):
    """Every visit booked on this call, when there are several, as the hospital holds them now:
    [(clinic id, doctor, start, patient, first name)]. None when there are not several, or while a patient is being identified."""
    visits = more_visits.booked(db, call, live=True)
    if len(visits) < 2 or identifying(db, call) or db.execute("SELECT identity_disputed FROM calls WHERE id=%s", (call,)).fetchone()[0]:
        return None
    now = {a["id"]: a for patient in {v["patient"] for v in visits} for a in upcoming(patient)}
    return [(clinic[0], clinic[2], starts(now[v["appointment"]]), v["patient"], v["name"]) for v in visits
            if v["appointment"] in now and (clinic := clinic_of(db, now[v["appointment"]]))]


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
            # what to bring for the patient's next visit would tell somebody else that there is one, and where
            found = upcoming(patient) if patient and not on_behalf.someone_else(db, call) else []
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


def account_expired(db, call, language, handoff):
    save(db, call, stage="failed", target=None, new_slot=None, code_digest=None, code_until=None)
    message = ("खाते की फिर से पुष्टि करनी होगी। " if language == "hi-IN" else "Your account needs another check. ")
    return message + handoff(db, call, "Patient verification needs staff assistance")


def act(db, call_turn, words, language, handoff, purpose, patient):
    import recognition
    call = call_turn.call_id
    if recognition.expired(db, call):
        return account_expired(db, call, language, handoff)
    consent = purpose in ("check", "queue") and not permission.to_be_told(db, call)
    if purpose in SENSITIVE or purpose in ("check", "queue"):
        verified = db.execute("""SELECT code_digest='verified' AND code_until>clock_timestamp()
            FROM hospital_sessions WHERE call_id=%s""", (call,)).fetchone()[0]
        if not verified and (purpose in SENSITIVE or consent or private_visit(db, purpose, patient)):
            if not permission.synthetic_hospital():
                return send_code(db, call, patient, language, consent=consent)
            # No code is issued and no verified identity or durable consent is recorded.
            db.execute("""UPDATE hospital_sessions SET code_digest='local-demo',
                code_until=clock_timestamp()+interval '5 minutes', failures=0, stage='done'
                WHERE call_id=%s AND patient=%s AND purpose=%s""", (call,patient,purpose))
            audit.record(db, call, "hospital.demo_verification", purpose=purpose)
    if purpose in ("check", "reschedule", "cancel"):
        found = upcoming(patient)
        if purpose != "check":  # one that has already started can no longer be moved or cancelled
            found = [a for a in found if starts(a) > datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)]
        if not found:
            save(db, call, stage="done")
            return ("You have no upcoming appointments." if purpose == "check"
                    else "You have no upcoming appointment to change.")
        if purpose != "check":
            selected = recognition.selected_visit(db, call, patient)
            if selected is None and db.execute("""SELECT 1 FROM call_accounts
                    WHERE call_id=%s AND appointment_id IS NOT NULL""", (call,)).fetchone():
                save(db, call, stage="done")
                return ("कृपया अपने खाते से अपॉइंटमेंट दोबारा खोलें।" if language == "hi-IN"
                        else "Please reopen the appointment from your account.")
            if selected is not None:
                found = [visit for visit in found if visit["id"] == selected]
                if not found:
                    save(db, call, stage="done")
                    return ("चुना हुआ अपॉइंटमेंट अब उपलब्ध नहीं है।" if language == "hi-IN"
                            else "The appointment you selected is no longer available.")
            left = which_visits(db, sorted(found, key=starts), words, answering=purpose == "cancel")
            if len(left) == 1:
                return change(db, call, words, purpose, left[0])
            if len(left) > 4:
                save(db, call, stage="done")
                return handoff(db, call, SEVERAL)
            # Never guess which one they mean. The question stays open with no target until one is named.
            save(db, call, stage=STAGE[purpose], target=None, new_slot=None, candidates=[a["id"] for a in left], failures=0)
            return which_question(db, left)
        first = found[0]
        _, department, doctor = clinic_of(db, first)
        save(db, call, stage="done")
        return check_summary(first, department, doctor, len(found))
    if purpose == "queue":
        today = hospital_link.request("GET", f"/patients/{patient}/queue")
        save(db, call, stage="done")
        if not today:
            return "I can't see a visit for you today."
        place = next((v for v in today if v["ahead"] is not None), today[0])
        _, department, doctor = clinic_of(db, place["appointment"])
        if place["ahead"] is None:
            return (f"Your visit with {doctor} is on {spoken(starts(place['appointment']))}, and you have not checked in yet. "
                    "Please check in at outpatient reception.")
        token = f"Your token number is {place['appointment']['token']}. " if place["appointment"].get("token") else ""
        if not place["ahead"]:
            return f"You are checked in. {token}You are next to see {doctor}."
        people = "1 patient is" if place["ahead"] == 1 else f"{place['ahead']} patients are"
        return f"You are checked in. {token}{people} ahead of you for {doctor}."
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


SEVERAL = "Multiple appointments need staff selection"
STAGE = {"cancel": "cancel", "reschedule": "move"}
PLACES = ("first", "second", "third", "fourth")
PLACE = {word: at for at, group in enumerate(("first 1st pehla pahla pehli पहला पहली पहले", "second 2nd doosra dusra doosri dusri दूसरा दूसरी दूसरे",
                                              "third 3rd teesra tisra teesri तीसरा तीसरी तीसरे", "fourth 4th chautha चौथा चौथी"))
         for word in group.split()} | dict.fromkeys("last aakhri akhri आखिरी आखरी आख़िरी".split(), -1)
EVERY = frozenset("both all every each dono donon sab sabhi saare दोनों दोनो सब सभी सारे".split())
NONE_OF_THEM = frozenset("keep leave none neither nothing nevermind rehne रहने छोड़".split())


def which_visits(db, visits, words, *, answering):
    """Those of `visits` (in order of time) the words can mean. In "move my visit with Dr Rao to Friday" the day is where it
    should go, so days, times and places in the list count only for a cancellation or as the answer to "which one?"."""
    clinics = {r[0] for r in natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(words))}
    tests = [lambda a: clinic_of(db, a)[0] in clinics] if clinics else []
    if answering:
        places = {PLACE[w] for w in words.split() if w in PLACE}
        if len(places) == 1 and -1 <= (at := places.pop()) < len(visits):
            return [visits[at]]
        day, period = natural.when(words, datetime.now(ZoneInfo("Asia/Kolkata")).date())
        clock = spoken_time.clock(words)
        tests += ([lambda a: starts(a).date() == day] if day else []) + (
            [lambda a: starts(a).time() == clock[0]] if clock else
            [lambda a: (starts(a).hour < 12) == (period == "morning")] if period in {"morning", "afternoon", "evening"} else [])
    for test in tests:
        visits = [a for a in visits if test(a)] or visits
    return visits


def which_question(db, visits):
    return (f"You have {len(visits)} visits coming up. " + "".join(
        f"The {place} is with {clinic_of(db, a)[2]} on {spoken(starts(a))}. " for place, a in zip(PLACES, visits)) + "Which one do you mean?")


def change(db, call, words, purpose, appointment):
    save(db, call, target=appointment["id"], original_slot=appointment["slot_id"], failures=0,
         move_reference=appointment["reference"] if purpose=="reschedule" else None)
    if purpose != "cancel":
        db.execute("UPDATE calls SET wanted_time=NULL WHERE id=%s",(call,))
        return propose_move(db, call, words, appointment)
    save(db, call, stage="cancel")
    return f"Shall I cancel your appointment with {clinic_of(db, appointment)[2]} on {spoken(starts(appointment))}?"


def which_one(db, call_turn, words, handoff, purpose, patient, asked, failures):
    """The answer to which_question. Nothing changes here: the visit they name is read out for a yes first."""
    call = call_turn.call_id
    request, valid = db.execute("""SELECT request, code_until>clock_timestamp() AND code_digest=ANY(%s)
        FROM hospital_sessions WHERE call_id=%s""", (permission.accepted_proofs(),call)).fetchone()
    visits = sorted((a for a in upcoming(patient) if a["id"] in (asked or ())), key=starts)
    if not valid or not visits:
        save(db, call, stage="done", code_digest=None, code_until=None)
        return "That appointment can no longer be changed. Say speak to staff for help."
    if words == "repeat":
        return which_question(db, visits)
    said = set(words.split())
    left = visits if said & EVERY else which_visits(db, visits, words, answering=True)
    if len(left) == 1 and not (said & NONE_OF_THEM):
        return change(db, call, request or "", purpose, left[0])
    if NO.fullmatch(words) or said & NONE_OF_THEM:
        save(db, call, stage="done", candidates=[], code_digest=None, code_until=None)
        audit.record(db, call, "call.withdrawn")
        return "Nothing is changed."
    if said & EVERY or failures and len(left) == len(visits):
        save(db, call, stage="done")
        return handoff(db, call, SEVERAL)
    save(db, call, candidates=[a["id"] for a in left], failures=failures + (len(left) == len(visits)))
    return "I'm not sure which one. " + which_question(db, left)


def propose_move(db, call, words, appointment, previous=None, choosing=False, *, taken=False):
    """Keep the original visit until a verified caller agrees to a specific replacement."""
    original, department, doctor = clinic_of(db, appointment)
    rows = doctor_choice.catalogue(db)
    group = [r for r in rows if r[1] == department]
    if not group:
        save(db, call, stage="done", new_slot=None)
        return "That appointment can no longer be changed. Say speak to staff for help."
    prior = db.execute("SELECT clinic FROM slots WHERE his_id=%s", (previous,)).fetchone() if previous else None
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    day, period = natural.when(words, today)
    kept_day, kept_clinic, kept_period = db.execute(
        "SELECT move_day,move_clinic,move_period FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    if spoken_time.outside_booking_window(words,today):
        save(db,call,stage="move",new_slot=None,move_day=None,move_part=None)
        return "Please choose a valid date within the next three weeks. Your existing visit is unchanged."
    new_preference = day is not None or bool(period)
    day = day or kept_day
    clock = waitlist.want(db,call,words)
    period = period or (spoken_time.period(clock) if clock else kept_period) or "any"
    save(db,call,move_day=day,move_period=period,move_part=None)
    clinic, state = doctor_choice.resolve(db, rows, words, prior[0] if prior else kept_clinic or original,
                                          "doctor" if choosing and not kept_clinic else "named", day, period)
    selected = next((r for r in group if r[0] == clinic), None)
    if not selected or state in ("doctor", "department"):
        save(db, call, stage="move", new_slot=None, move_clinic=None)
        return (f"Please name a doctor in {department}: {doctor_choice.listing(group)}. "
                "Say speak to staff to change departments.")
    # An unclear follow-up isn't a request to optimise the time again.
    # A slot freed by another caller must not silently replace this offer.
    # Respect explicit changes and the hospital's slot-taken response.
    if (previous and not taken and prior and clinic==prior[0] and state=="named"
            and not new_preference and not clock):
        return repeat_change(db,call,appointment["patient_id"],"move",appointment["id"],previous)
    save(db,call,move_clinic=clinic)
    choices = waitlist.keep(db, call, clinic, day, period, limit=1)
    if not choices and (day or period != "any"):
        save(db,call,stage="move",new_slot=None)
        return (f"I can't offer that date or time with {selected[2]}. Your original visit is unchanged. "
                "What other day or time would suit you?")
    if not choices:
        save(db, call, stage="move", new_slot=None)
        return (f"There is no other free time with {selected[2]} in the next three weeks. "
                f"Your appointment stays on {spoken(starts(appointment))}. "
                f"Please name a doctor in {department}: {doctor_choice.listing(group)}.")
    slot = db.execute("SELECT his_id FROM slots WHERE clinic=%s AND starts=%s", (clinic, choices[0])).fetchone()[0]
    # keep() claims on a different connection. Retire old holds only after it returns.
    db.execute("DELETE FROM slot_holds WHERE call_id=%s AND (clinic,starts)<>(%s,%s)",
               (call,clinic,choices[0]))
    remember_option(db,call,slot)
    return move_prompt(doctor, appointment, selected[2], choices[0])


def remember_option(db,call,slot):
    """Only IDs in this verified change, never transcripts, proofs or consent."""
    db.execute("""UPDATE hospital_sessions SET stage='move',new_slot=%s,updated_at=now(),
        move_choices=CASE WHEN move_choices[cardinality(move_choices)]=%s THEN move_choices
                    ELSE array_append(move_choices,%s::bigint) END WHERE call_id=%s""",
               (slot,slot,slot,call))


def revisit_option(db,call,visit,index,current):
    history = db.execute("SELECT move_choices FROM hospital_sessions WHERE call_id=%s",(call,)).fetchone()[0] or []
    if index == -1:
        index = len(history) - (2 if current else 1)
    candidate = history[index] if 0 <= index < len(history) else None
    _, department, doctor = clinic_of(db,visit)
    # Recheck the catalogue and availability on this turn, not the historical answer.
    option = db.execute("""SELECT s.clinic,s.starts,c.clinician FROM slots s
        JOIN clinics c ON c.id=s.clinic WHERE s.his_id=%s AND c.department=%s AND c.active
        AND s.starts>clock_timestamp() AT TIME ZONE 'Asia/Kolkata'""",(candidate,department)).fetchone()
    if option:
        clinic, at, name = option
        if at in waitlist.to_offer(db,call,clinic,at.date(),"any",400) and waitlist.claim(call,clinic,at):
            save(db,call,move_clinic=clinic,move_day=at.date(),move_period=None)
            db.execute("UPDATE calls SET wanted_time=NULL WHERE id=%s",(call,))
            remember_option(db,call,candidate)
            return move_prompt(doctor,visit,name,at)
    return "I can't offer that earlier option. Your original appointment is unchanged. Which date should I check?"


def move_prompt(doctor, appointment, replacement, when):
    return (f"Your appointment with {doctor} is on {spoken(starts(appointment))}. "
            f"{replacement} can see you on {spoken(when)} instead. Say yes to move it, or name another day.")


def verified_visit(db, call, patient, target):
    """Check expiry after the remote read. now() is frozen at transaction start."""
    appointment = next((a for a in upcoming(patient) if a["id"] == target), None)
    proof = appointment and db.execute("""SELECT code_digest FROM hospital_sessions
        WHERE call_id=%s AND target=%s AND original_slot=%s
        AND code_until>clock_timestamp() AND code_digest=ANY(%s)""",
        (call, target, appointment["slot_id"], permission.accepted_proofs())).fetchone()
    if proof and (proof[0] == "verified" or permission.synthetic_hospital()):
        import recognition
        if not recognition.expired(db, call):
            return appointment


def repeat_change(db, call, patient, stage, target, new_slot):
    """Rebuild a question from verified live state. Never select a different slot on repeat."""
    appointment = verified_visit(db, call, patient, target)
    if appointment:
        _, department, doctor = clinic_of(db, appointment)
        if stage == "cancel":
            return f"Shall I cancel your appointment with {doctor} on {spoken(starts(appointment))}?"
        if new_slot is None:
            draft = db.execute("SELECT move_clinic,move_part FROM hospital_sessions WHERE call_id=%s",(call,)).fetchone()
            if draft[1]:
                return "Which month did you mean?"
            if draft[0]:
                return "Your appointment is unchanged. What day or time would suit you?"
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


def not_agreed(db, call):
    import main
    return main.not_agreed(db, call)


def change_outcome(db, call):
    """What became of the last move or cancellation that got no answer: "confirmed", "rejected", or None while nobody knows."""
    row = db.execute("""SELECT data FROM call_events WHERE call_id=%s AND kind='hospital.change_unconfirmed' ORDER BY seq DESC LIMIT 1""", (call,)).fetchone()
    if not row or "appointment" not in row[0]:
        return None
    action = "cancel" if row[0]["operation"] == "cancel" else "reschedule"
    try:
        hospital_link.request("GET", f"/appointments/{row[0]['appointment']}/receipt/{action}", key=row[0]["key"])
        return "confirmed"
    except hospital_link.Refused as refused:       # made, and changed again since, is still made
        if refused.error == "appointment_changed":
            return "confirmed"  # historical receipt, recover the actual current state separately
        return "rejected" if refused.error in ("slot_taken", "invalid_request") else None
    except (hospital_link.Unreachable, hospital_link.Disabled):
        return None


def change_visit(action, appointment, turn_id, **changes):
    """Reconcile a lost response by read-only receipt. Never repeat the write."""
    path = f"/appointments/{appointment['id']}"
    call_control.require("cancel" if action == "cancel" else "move")
    hospital_link.noting("cancel" if action == "cancel" else "move", appointment=str(appointment["id"]), key=str(turn_id))
    try:
        result = hospital_link.request("POST", path+"/"+action, key=turn_id,
                                       json={"expected_slot":appointment["slot_id"], **changes})
    except hospital_link.NotSent:
        raise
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
        if call_control.refused(db, call_turn, "move", call_control.digest(call, "move", patient, target, new_slot)):
            return not_agreed(db, call) or repeat_change(db, call, patient, "move", target, new_slot)
        try:
            moved = change_visit("reschedule", appointment, call_turn.turn_id, slot_id=new_slot)
            call_control.settled(db, call, "confirmed")
        except hospital_link.Refused as refused:
            call_control.settled(db, call, "rejected")
            if str(refused) != "slot_taken":
                save(db,call,stage="done")
                return "That appointment can no longer be changed. Say speak to staff for help."
            db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (new_slot,))
            return "That time was just taken. " + propose_move(db, call, words, appointment, new_slot, taken=True)
        db.execute("UPDATE slots SET his_status=CASE his_id WHEN %s THEN 'open' ELSE 'booked' END WHERE his_id IN (%s,%s)",
                   (appointment["slot_id"], appointment["slot_id"], new_slot))
        new_clinic, _, _ = clinic_of(db, moved)
        db.execute("UPDATE bookings SET clinic=%s, starts=%s::timestamp WHERE his_appointment=%s",
                   (new_clinic, moved["starts"], target))
        db.execute("UPDATE calls SET clinic=%s, offered=NULL, slots_asked=false WHERE id=%s", (new_clinic, call))
        save(db, call, stage="done", change_ref=moved["reference"], changed_to=starts(moved),cancelled=False)
        day_wait.end_for(db, target, "moved on a call")
        audit.record(db, call, "hospital.rescheduled", appointment=moved["reference"])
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


TURNS_DOWN = re.compile(r"\b(?:no|not|don't|dont|never|nah|nope|keep|leave|wait|stop|mat|nahi|nahin|rehne|mind)\b|नहीं|नही|मत|रहने|छोड़|रुक")


def cancelling(db, call_turn, words, patient, target, failures=0):
    call = call_turn.call_id
    appointment = verified_visit(db, call, patient, target)
    other = SAYS_YES | CHANGE_WORDS["move"] | {"book", "बुक"}         # a yes to something else ends it: no later "yes" may cancel
    if (appointment and not failures and not change_consent("cancel", words) and not TURNS_DOWN.search(words)
            and not other & set(natural.spelling(words).split())):
        save(db, call, failures=1)          # neither a yes nor a no: ask once more before leaving the visit as it is
        return repeat_change(db, call, patient, "cancel", target, None)
    if (appointment and change_consent("cancel", words)
            and call_control.refused(db, call_turn, "cancel", call_control.digest(call, "cancel", patient, target))):
        return not_agreed(db, call) or repeat_change(db, call, patient, "cancel", target, None)
    save(db, call, stage="done")
    if not appointment:
        return "That appointment can no longer be changed. Say speak to staff for help."
    if not change_consent("cancel", words):
        audit.record(db, call, "call.withdrawn")
        return "Your appointment is not cancelled."
    try:
        change_visit("cancel", appointment, call_turn.turn_id)
        call_control.settled(db, call, "confirmed")
    except hospital_link.Refused:
        call_control.settled(db, call, "rejected")
        return "That appointment can no longer be changed. Say speak to staff for help."
    db.execute("UPDATE slots SET his_status='open' WHERE his_id=%s", (appointment["slot_id"],))
    db.execute("UPDATE bookings SET cancelled_at=now() WHERE his_appointment=%s AND cancelled_at IS NULL", (target,))
    save(db,call,change_ref=appointment["reference"],cancelled=True,changed_to=None)
    day_wait.end_for(db, target, "cancelled on a call")
    audit.record(db, call, "hospital.cancelled", appointment=appointment["reference"])
    return "Your appointment is cancelled."
