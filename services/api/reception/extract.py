"""Deterministic memory proposals from one FINAL caller turn (docs/v2s/M3-DESIGN.md section 2).

A wrong confident proposal is worse than none. The turn is read clause by clause. A day, time, doctor or department
counts as a wish only when every other word of its clause belongs to a request, so statements, reports and questions
about other things do not become preferences. Words that touch the request and are not understood give `unsettle`,
which ends a live offer and changes nothing else.
Pronouns are passed on as references: resolving one, and never guessing a gender, is the memory manager's job.
"""
import re
from collections import namedtuple
from datetime import date, timedelta
from difflib import SequenceMatcher
from functools import lru_cache

import conversation
import desk_dialogue
import dialogue_tools
import doctor_choice
import hospital_desk
import natural
from reception import memory_manager
from speech_rules import surface


def _words(pattern):
    # Lookarounds, not \b: it fails after a Devanagari vowel sign.
    return re.compile(natural.spelling(r"(?<![\w\u0900-\u097f])(?:" + pattern + r")(?![\w\u0900-\u097f])"))


def _ends(pattern):
    return re.compile(natural.spelling(r"(?<![\w\u0900-\u097f'])(?:" + pattern + r") *$"))


def _begins(pattern):
    return re.compile(natural.spelling(r" *(?:" + pattern + r")(?![\w\u0900-\u097f])"))


UNSETTLE, WITHDRAW = {"kind": "unsettle"}, {"kind": "withdraw"}
INFO, RESUME = {"kind": "detour", "goal": "information"}, {"kind": "resume"}
OPEN_GOALS = ("book", "move", "cancel", "check", "register")

# --- Clauses

DOTS = ((re.compile(r"\b([ap])\. ?m\b\.?"), r"\1m"), (re.compile(r"\b(dr|doctor|mr|mrs|ms)\."), r"\1 "),
        (re.compile(r"\b([a-z])\.(?=[a-z]\b)"), r"\1 "), (re.compile(r"\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b"), " somedate "))
STOPS = re.compile(r"[,;!?।\n…]+|\.(?!\d)|\s[-–—]+\s|—")
JOIN = _words(r"and|but|because|then|so|aur|lekin|magar|kyunki|kyonki|और|लेकिन|मगर|क्योंकि")
KEEPS_JOIN = _ends(r"(?:any|every|no|all|some)\w*(?: \w+)?|ear nose|kaan|gala|naak|koi|kisi|कोई|किसी|me|mere|मेरे")
BOTH_OF_US = re.compile(r"(?:i|me|main|मैं)(?: |$)")
SPEAKER = re.compile(r"(?<=\S) (?=(?:i|we) (?:want|need|would)\b|i'd\b|(?:i|we|my) (?:\w+ ){0,3}(?:fever|pain|cough|hurts?)\b)")
INVERTED = _ends(r"that|what|when|if|because|how|where|which|who|as|before|after|until|time|day|all|and|do|did|can|could|should|may|must|will|would")
# Spellings natural.when does not know.
ROMAN = tuple((_words(pattern), word) for pattern, word in (
    (r"som(?:v|w)aa?r", "monday"), (r"mangal(?:v|w)aa?r", "tuesday"), (r"budh(?:v|w)aa?r", "wednesday"),
    (r"guru(?:v|w)aa?r|brihaspati(?:v|w)aa?r", "thursday"), (r"shukr(?:a)?(?:v|w)aa?r", "friday"),
    (r"shani(?:v|w)aa?r", "saturday"), (r"ravi(?:v|w)aa?r|it(?:v|w)aa?r", "sunday"),
    (r"parso", "parson"), (r"mornings", "morning"), (r"afternoons|evenings", "afternoon"), (r"sham", "shaam"), (r"subh?eh", "subah")))
# English dates as the Hindi recogniser writes them, when a caller mixes both languages in one breath. Rough on purpose:
# a weekday that does not fit its date is refused (`on_date`), and the day is read back before anyone can say yes to it.
LOANS = tuple((_words(pattern), word) for pattern, word in (
    (r"एक्चु\S*|एक्चो\S*|एक् चू?\S*", "actually"), (r"(?:मन|मनड|मों|मोंन|मओन?|म) ?(?:डे|ड्य)", "monday"), (r"जन वरी", "january"), (r"(?:ट|च)्यू ?(?:स|ज|इ)?्? ?डेई?", "tuesday"),
    (r"(?:वे|व|व्हे)न ?(?:स ?डे|स्टे)ई?", "wednesday"), (r"(?:थर|थोर|फर|सर)्?स?्?स?्? डे", "thursday"),
    (r"फ्रा[इय] ?डे|फा+यडे", "friday"), (r"सैटर ?डे|सैटर्डे", "saturday"), (r"सं?न ?डे", "sunday"),
    (r"जैन(?:्य\S*| ?यू\S*)(?: (?:यू|व|वे|वरी\S*|वररी|ए|वेव\S*|वेरी\S*|एव\S*|बेव\S*)){0,2}|जैनुअरी", "january"),
    (r"फेब्रुअरी|फेब्रुवरी", "february"), (r"एप्रिल", "april"), (r"ऑगस्ट", "august"), (r"सेप्टें?बर", "september"),
    (r"ऑक्टोबर", "october"), (r"नोवें?बर", "november"), (r"डिसें?बर|डिसेम्बर|ड सेंबर", "december"),
    # Whatever is left of "actually" before a weekday.
    (r"(?:ए|आ)क्\S*(?= (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))", "actually")))
_LOAN_NTH = {natural.spelling(word): n for word, n in (
    ("फ़ोर थ", 14), ("फ़ोरटीन", 14), ("फ़िफ़्टी", 15), ("सिक्सटी", 16), ("सेवनटी", 17), ("सेवेन थ", 17), ("एटीन", 18), ("नाइनटी", 19),
    ("थर्टीन", 13), ("फर्थिं", 13), ("सर्डिय", 30), ("सर्डीय", 30), ("थर्टिए", 30), ("फ़र्स्ट", 1), ("सेकें", 2), ("सेकंड", 2), ("थर्ड", 3),
    ("सर्ड", 3), ("फर्ड", 3), ("फ़ोर्", 4), ("फ़िफ़", 5), ("सिक्स", 6), ("सेव", 7), ("एट", 8), ("हेइट", 8), ("नाइन", 9), ("नॉइ", 9),
    ("थैन", 10), ("टेन", 10), ("इलेव", 11), ("ट्वेल", 12), ("ट्वेंटी", 20))}
_LOAN_DAY = r"(?P<day>monday|tuesday|wednesday|thursday|friday|saturday|sunday) (?:द|दी|थे|थ) "
# "ऑफ जन व", "ऑफ जै यूवरवे": what is left of "of January". Only after a weekday, which then has to fit the date.
LOAN_JANUARY = _words(_LOAN_DAY + r"(?P<nth>\S+(?: (?:सेकें\S*|फर्स\S*|थर्ड|फो\S*|फि\S*|सि\S*|से\S*|ए\S*|ना\S*))?) ?(?:ऑफ|ऑ|फ|सब) ?"
                      r"ज(?!ून|ुल)\S*(?: (?:यू\S*|य|व|वे\S*|वरी\S*|वररी|एव\S*)){0,2}")
# "फ़ोर थ" is the fourth or the fourteenth, "सेवेन थ" the seventh or the seventeenth.
_LOAN_UNSURE = {natural.spelling("फ़ोर थ"): 4, natural.spelling("सेवेन थ"): 7}
# सेव is the start of "seven", but सेवा is service.
LOAN_DATE = _words(rf"(?:(?P<day>{'|'.join(natural.WEEKDAYS)}) )?" + r"(?:(?:द|दी|थे|थ) )?(?:(?P<tens>ट्वेंटी|थ्वेंटी|थर्टी) )?(?P<nth>"
                   + "|".join(word + ("(?=े|न|ं)" if word == natural.spelling("सेव") else "") for word in sorted(_LOAN_NTH, key=len, reverse=True))
                   + r")\S*(?: (?:द?ऑफ|ऑ|सव|सब|फर्फ|सर्फ))? (?P<month>january|february|march|april|may|june|july|august|september|october|november|december|मार्च|जून|जुलाई)")


def _loan_date(match):
    lead = f"{match['day']} " if match["day"] else ""
    if match["nth"] in _LOAN_UNSURE and not match["tens"]:
        # A weekday settles it, because it has to fit the date (`on_date`). Without one the caller is asked.
        return f"{lead}{_LOAN_UNSURE[match['nth']]} {match['month']}" if lead else "somedate"
    n = _LOAN_NTH[match["nth"]] + ({None: 0, "थर्टी": 30}.get(match["tens"], 20))
    return f"{lead}{n} {match['month']}" if n <= 31 else match[0]


MONTH = "|".join(sorted(hospital_desk.MONTHS, key=len, reverse=True))
NTH = r"\d{1,2}(?: ?(?:st|nd|rd|th))?"
# A calendar date that names its month, or its weekday ("Monday the fourth"), is a day like any other. It becomes one word,
# because the day itself needs the hospital's date (`on_date`). Every other date stays unread.
ON = "ondate"
ORDINALS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
            "sixteenth seventeenth eighteenth nineteenth twentieth").split()
ORDINALS = {word: n for n, word in enumerate((*ORDINALS, *("twenty " + word for word in ORDINALS[:9]), "thirtieth", "thirty first"), 1)}
AHEAD = 60  # days. A date further away is more likely a birthday, or a slip, than a visit
DATE = _words(rf"(?:{NTH}(?: of)? (?:{MONTH})|(?:{MONTH}) {NTH}|(?:the )?\d{{1,2}} ?(?:st|nd|rd|th|tarikh|tareekh|तारीख))(?: \d{{4}})?")
WEEKDAY = "|".join((*natural.WEEKDAYS, *(word for word, day in natural.SCHEDULE.items() if day in natural.WEEKDAYS)))
FESTIVAL = _words(r"(?:the )?(?:christmas|xmas|new year(?:'s)?|boxing|easter|good friday|diwali|deepavali|holi|eid|dussehra|dasara|rakhi|"
                  r"navratri|durga puja|republic|independence|दिवाली|दीपावली|होली|ईद|दशहरा|राखी|क्रिसमस|नए साल|नया साल)(?: (?:day|eve))?")
GREETING = _words(r"good (?:morning|afternoon|evening)")

# --- Times

NUMBERS = {natural.spelling(word): n for n, group in enumerate((
    "one ek एक", "two do दो", "three teen तीन", "four char chaar चार", "five paanch panch पांच", "six chhe chhah छह छः",
    "seven saat सात", "eight aath आठ", "nine nau नौ", "ten das दस", "eleven gyarah ग्यारह", "twelve barah baarah बारह"), 1)
    for word in group.split()}
_NTH = r"(?:\d{1,2}(?: ?(?:st|nd|rd|th))?|" + "|".join(sorted((*ORDINALS, *NUMBERS), key=len, reverse=True)) + ")"
_SURE = r"(?:\d{1,2} ?(?:st|nd|rd|th)|" + "|".join(sorted(ORDINALS, key=len, reverse=True)) + ")"
# "The second may be better" names no month.
_MONTH = rf"(?:(?!may (?:be|work|suit|not|also|have|need|come|i|we)(?!\w))(?:{MONTH}))"
CALENDAR = _words(
    rf"(?:(?P<w1>{WEEKDAY}) )?(?:the )?(?:(?P<d1>{_NTH})(?: of)? (?P<m1>{_MONTH})|(?P<m2>{_MONTH}) (?:the )?(?P<d2>{_NTH}))"
    rf"(?: (?P<y>\d{{4}}))?(?: (?P<w2>{WEEKDAY})(?! (?:the )?(?:{_NTH}(?: of)? )?{_MONTH}))?|"
    rf"(?P<w3>{WEEKDAY}) (?:(?=\d)|the )(?P<d3>{_SURE})(?! (?:half|thing|floor|slot|one|available|time|appointment|opening|free|visit|patient|week))")
# "4 to 8 January", "January 4 or 5": which day is not said.
_TO = r"(?:\s*[-–—]\s*|\s+(?:to|or|and|till|until|se|ya|aur|या|और|से)\s+(?:the )?)"
_CLOCK = (r"(?!:\d\d| ?(?:am|pm|a\.m|p\.m|baje|बजे|o'?clock)| (?:people|persons?|patients?|of us|more|others?|kids|children|log|लोग))"
          rf"(?! (?:of )?(?:{MONTH}))")
_DAY_OF = rf"(?:{_NTH}(?: of)? {_MONTH}|{_MONTH} (?:the )?{_NTH})"
DATE_RANGE = _words(rf"(?<!after ){_NTH}{_TO}{_NTH}(?: of)? {_MONTH}|{_DAY_OF}{_TO}(?:\d{{1,2}}|{_SURE}){_CLOCK}|"
                    rf"{_SURE}{_TO}{_SURE}")
# "4 January to 8 January" is a range too, but "change it from 30 December to 4 January" names the new day.
FULL_RANGE = _words(_DAY_OF + _TO + _DAY_OF)
MOVES = _words(r"change|move|shift|reschedule|badal\w*|kar (?:do|dijiye|dein)|बदल\S*|कर (?:दो|दीजिए|दें)")
NO_MOVE = _words(r"between|beech|book|बीच|बुक")
OLD_DAY = _words(rf"(?P<month>{_MONTH} )?(?:the )?{_NTH}\s+(?:to|se|से)(?=\s+(?:the )?{_NTH}(?: of)? {_MONTH})")


def _dated(match):
    """One word for a calendar date, such as ondate20270104x0: year, month, day and weekday, with 0 for what was not said."""
    day = match["d1"] or match["d2"] or match["d3"]
    digits = re.match(r"\d+", day)
    day = int(digits[0]) if digits else ORDINALS.get(day) or NUMBERS[day]
    weekday = match["w1"] or match["w2"] or match["w3"]
    month = hospital_desk.MONTHS[match["m1"] or match["m2"]] if match["m1"] or match["m2"] else 0
    number = lambda word: natural.WEEKDAYS.index(natural.SCHEDULE.get(word, word)) + 1
    named = number(weekday) if weekday else 0
    if match["w1"] and match["w2"] and number(match["w2"]) != named:
        named = 9  # "Monday 4 January Tuesday": no day fits both, so the caller is asked
    return f" {ON}{int(match['y'] or 0):04d}{month:02d}{day:02d}x{named} "


def on_date(word, today):
    """The day that a word of `_dated` means: the next such date. None if there is none soon, or its weekday does not agree."""
    mark = re.fullmatch(ON + r"(\d{4})(\d\d)(\d\d)x(\d)", word)
    if not mark:  # the caller's own word, not one of ours
        return None
    year, month, day, named = map(int, mark.groups())
    for ahead in range(AHEAD):
        one = today + timedelta(days=ahead)
        if one.day == day and month in (0, one.month) and year in (0, one.year) and (month or one.isoweekday() == named):
            return one if named in (0, one.isoweekday()) else None
    return None


HALVES = {"dedh": 1, "डेढ": 1, "dhai": 2, "ढाई": 2}
HOUR = r"(?P<hour>\d{1,2}|" + "|".join(sorted((*NUMBERS, *HALVES), key=len, reverse=True)) + ")"
ANY_HOUR = HOUR.replace("?P<hour>", "?:")
MINUTE = r"(?: (?P<minute>[0-5]\d|thirty|fifteen|forty five))?"
MERIDIEM = r"(?: ?(?P<ampm>[ap]) ?m(?![a-z])| o'?clock)?"
FRACTIONS = {"half past": 30, "sadhe": 30, "saadhe": 30, "साढे": 30, "quarter past": 15, "sawa": 15, "sava": 15, "सवा": 15,
             "quarter to": -15, "paune": -15, "पौने": -15}
FRACTION = "(?:(?P<fraction>" + "|".join(FRACTIONS) + ") )?"
NOT_A_TIME = (r"(?! (?:days?|weeks?|months?|years?|hours?|minutes?|mins?|more|or|of|other|another|people|patients?|doses?|"
              r"tablets?|visits?|din|दिन|ghante|घंटे|hafte|mahine))")
AFTER = (_words(r"after (?:about |around )?" + FRACTION + HOUR + MINUTE + MERIDIEM + NOT_A_TIME),
         _words(FRACTION + HOUR + MINUTE + MERIDIEM + r"(?: (?:baje|बजे))? (?:ke baad|के बाद)(?! (?:ek|एक))"))
PART = r"(?P<am>morning|subah|सुबह|am)|(?P<noon>afternoon|noon|dopahar|दोपहर)|(?P<pm>evening|shaam|शाम|pm)|(?P<night>night|tonight|midnight|raat|रात)"
PARTS = _words(PART)
PART_NEXT = _begins(rf"(?:(?:in the|at|ko|को) )?(?:{PART})")
# An exact time, or a latest one, has no memory key.
OTHER_TIME = _words(
    rf"(?:before|by|until|till|around|at|between|make it) (?:half past |quarter past |quarter to )?{ANY_HOUR}{NOT_A_TIME}|{ANY_HOUR}(?: [0-5]\d)? ?(?:am|pm)|"
    rf"half {ANY_HOUR}|{ANY_HOUR}(?: [0-5]\d)? (?:o'?clock|baje|बजे)|{ANY_HOUR} (?:se pehle|se pahle|tak|से पहले|तक)")
VAGUE_TIME = _words(
    r"somedate|holidays?|vacations?|chhutti\w*|छुट्टि\S*|lunch ?time|earlier|later|sooner|(?:another|different|some other|other) (?:time|day|slot|date)|weeks?|weekend|months?|"
    r"(?:in|within|after|or) \w+ days|days? (?:after(?! tomorrow)|before)|jaldi|der se|(?:din|दिन) (?:baad|ke baad|बाद|के बाद)|hafte|हफ्ते|mahine|महीने|"
    r"(?:aur|dusr[aei]|doosr[aei]|और|दूसर[ाेी]) (?:din|time|samay|date|दिन|समय|तारीख)|(?<!may )(?:" + "|".join(
        name for name in hospital_desk.MONTHS if name not in ("may", "march", "mar", "jan", "dec", "sep")) + ")")
ANY_TIME = _words(r"any ?time|koi bhi (?:time|samay)|कोई भी (?:समय|टाइम)")

# --- What is denied, what is only a limit, what is corrected

SMALL = (r"(?: (?:on|the|a|an|any|for|this|that|next|my|our|in|at|do|make|come|it|to|be|book|dr|डॉ|डॉक्टर|want|need|wish|meet|appointment|slot|"
         r"her|him|me|us|give|about|like|prefer|see|with|visit|is|really))* *$")
DENIED_BEFORE = re.compile(natural.spelling(
    r"(?<![\w'])(?:not|never|neither|nor|cannot|can't|cant|don't|dont|do not|won't|isn't|instead of|rather than|than|over|except|"
    r"excluding|other than|apart from|forget|drop|skip|avoid|nothing|without|(?:any|every|no|all)\w*(?: \w+)? but)" + SMALL))
NO_BEFORE = _ends(r"no")
NO_WORD = r" (?:ko |se |को |से )?(?:nahi|nahin|nhi|नहीं|नही)(?!\S)"
NO_AFTER = _begins(r"(?:slots?|appointments?|times?|bookings?)")
DENIED_AFTER = _begins(
    r"(?:(?:ko|se|ke paas|ke liye|wala|wale|mein|से|के पास|का|को|के लिए|वाला|में|main|hum|मैं|हम|appointment) ){0,2}(?:(?:theek|thik|possible|ठीक|सही) )?"
    r"(?:nahi|nahin|nhi|mat|नहीं|नही|मत)|(?:ko )?(?:ke bajaye|ki jagah|ke alawa|ke siva|chhod\w*|chod ?kar|के बजाय|की जगह|के अलावा|"
    r"के सिवा|को छोड\S*|छोड\S*)|"
    r"nope|nah|no(?= no| *$)|(?:(?:is|are|'s|will be|would be|sounds|seems) )?(?:(?:a bit|a little|much|far|way) )?too \w+|"
    r"bahut (?:late|der|jaldi|door)|बहुत (?:देर|जल्दी|लेट|दूर)|"
    r"(?:is |are |'s )?(?P<no>not|isn't|won't|doesn't|don't|can't|no good|bad|difficult|impossible)")
BESIDE = _words(r"in|the|on|at|ko|early|late|को")
LIMIT_BEFORE = _ends(r"(?:before|until|till|by|after|since|from|past|last|through|earlier than|later than|than)(?: the)?")
LIMIT_AFTER = _begins(r"(?:ke baad|se|tak|onwards?|at the (?:earliest|latest)|or (?:later|after|before|earlier)|के बाद|से|तक)")
ALSO = re.compile(natural.spelling(r" *(?:or|nor|and|ya|aur|या|और)(?: (?:on|the|dr|in|डॉ|डॉक्टर))* *"))
CORRECTED = _words(r"i meant|i mean|sorry|actually|no wait|make it|rather|instead|matlab|मतलब")
CHANGED = _words(r"change|move|shift|from|badal\w*|se|से|बदल\S*")
TO = _words(r"to|se|से")

# --- Words a request is made of

VOCABULARY = natural.ROUTINE_VOCAB | natural.REPLY_VOCAB | frozenset(natural.spelling(w) for w in """
i'm it's change move shift switch reschedule cancel instead actually sorry meant mean rather wait make give put works work suits
suit better best prefer preferably lets let's go me her him she he they them their his says different another other new who
anything something slots times dates date days be am as well if possible only definitely that then too way whichever wants would
rahega rahegi hoga hogi kar karo kardo do dijiye dijiyega de den dena rakh rakho rakhiye wala wale wali sahi behtar chalega chalegi
badal badalna badalni badlo nahi nahin nhi mat bhi hi ko kuch paas to toh come but and or nor than over except excluding besides avoid skip forget drop without
neither either any anyone apart alawa siva jagah bajaye chhodkar chhod chhodke chod aur ya koi matlab uske uski unke unki unko usko woh wo mujhko humko
aayenge aayegi aayega aayengi aana aa sakte sakti sakta mil milega milegi hum main apna apni sahab bas abhi isko ise yeh ye
कर दो दीजिए दीजिएगा करो करें रख रखो रखिए दे दें देना वाला वाले वाली सही बेहतर चलेगा चलेगी रहेगा रहेगी होगा होगी बदल बदलो बदलना बदलनी
नहीं नही मत में कुछ पास अलावा सिवा जगह बजाय छोड़कर छोड़ भी ही तो और या कोई मतलब उसके उसकी उनके उनकी उनको उसको वह वो यह ये इसे इसको आएंगे आएगी आएगा आएंगी आना आ सकते सकती सकता
मिल मिलेगा मिलेगी हम मैं अपना अपनी साहब बस अभी दीजिये दिन समय टाइम
""".split()) | frozenset(natural.spelling(w) for w in natural.SCHEDULE)
NIGHT = frozenset(natural.spelling(w) for w in "night tonight raat रात".split())  # only an hour can follow it
SYMPTOM = _words(r"pain\w*|hurt\w*|ache\w*|aching|fever|cough\w*|bleed\w*|swell\w*|swollen|dizz\w*|vomit\w*|rash|infection|"
                 r"breath\w*|itch\w*|burning|dard|bukhar|khansi|chakkar|sujan|takleef|pareshani|kharab|दर्द|बुखार|खांसी|चक्कर|"
                 r"सूजन|खून|उल्टी|तकलीफ|परेशानी|खराब|भारी")

# --- Statements, reports and questions: nothing in them is a wish

APPT = r"(?:appointments?|apointment|अपॉ\S*|अपो\S*)"
BOOKED = rf"(?:{APPT}|booking|बुकिंग)"
DONE = _words(r"(?:want|need|needs|wants|get|like|to be|must be)\b.{0,40}?(?:booked|cancelled|canceled|rescheduled|moved|changed)")
TALK = _words(
    r"was|were|had|did|came|saw|went|missed|met|visited|booked|cancelled|canceled|rescheduled|forgot|took|last|previous|"
    r"not (?:so |very |too )?sure|don't know|do (?:i|we) (?:need|have)|be there|(?:take|taking) (?:my |a |the )?(?:medicines?|tablets?)|dawa\w*|दवा\S*|" + BOOKED + r" (?:is|are)(?! (?:for|to be))|"
    r"(?:have|got) (?:\w+ )?work|(?:at|for) work|work on|any good|yesterday|already|ago|told|said|says|asked|why|who(?! (?:needs|wants|has to|is the patient))|see you|(?:will |ll )?call (?:me|you|back|on|again|later)|what happens|"
    r"if(?! (?:possible|available|you can|it's ok|that's ok))|(?:cancel|change|move|reschedule)\b.{0,30}? later|"
    r"visiting|com(?:e|es|ing) with|accompan\w*|waiting (?:for|outside)|driv(?:e|es|ing)|bring\w*|drop\w* (?:me|us)|read|reading|"
    r"saath|intezar|tha|thi|hui|hua|gayi|gaya|aaya|mila|mili|bola|bole|bataya|ne kaha|kisne|agar|kyun|kyon|zaroori|"
    r"साथ|इंतजार|था|थी|थे|हुई|हुआ|गई|गयी|गया|आया|मिला|मिली|बोला|बताया|कहा|किसने|अगर|क्यों|जरूरी|"
    r"(?:how|kitne|kitni|kaise|कितने|कितनी|कैसे)(?= )(?! (?:about|abt))")
KYA = _words(r"kya|क्या")
KYA_REQUEST = _words(r"sakt\w+|mil\w*|chahiye|सकत\S+|मिल\S*|चाहिए")
ASKING = _begins(r"is|are|do|does|will|kya|क्या")
REPORTED = re.compile(r"^(?:my |her |his |the )?[^\s]+ (?:said|says|thinks|feels) (?:that )?(?=.*\b(?:fine|better|ok|okay|good|best|works|suits)\b)")
# "I said Dr Shah": the wish again, not a story about it. Only the caller's own words count.
RESTATED = re.compile(natural.spelling(
    r"^(?:(?:no|but) )*(?:i|we) (?:(?:had|just|already|clearly) )?(?:said|told you|asked (?:you )?for)(?= )|"
    r"^(?:(?:no|nahi|nahin|नहीं) )*(?:maine|main ne|humne|hamne|मैंने|मैंनें|हमने)(?= .+ (?:kaha|bola|कहा|बोला)(?: tha| था)?(?: |$))"))
RESTATED_END = re.compile(natural.spelling(r" (?:kaha|bola|कहा|बोला)(?: tha| था)?(?= |$)"))
# "maine kal kaha tha" can also mean "I said it yesterday".
WHEN_SAID = _words(r"kal|parso|parson|aaj|कल|परसों|आज")
# "Nobody but Dr Rao" wants Dr Rao. Only these whole clauses: "is there nobody but Dr Rao?" wants somebody else.
NOBODY_BUT = re.compile(natural.spelling(
    r"(?:(?:no|so|please) )*(?:(?:nobody|no one|none|no (?:other )?dr)(?: else)?|(?:i|we) (?:do not|will not|can not|cannot|cant|dont|"
    r"wont|don't|won't|can't)(?: (?:want|wish|like|need|to|see|meet|visit|book|with))* any(?:one|body| one|(?: other)? dr)(?: else)?)"
    r" (?:but|except|other than|apart from|besides|than) dr \S+(?: \S+)?(?: please)?|"
    r"(?:(?:mujhe|मुझे) )?(?:dr|डॉक्टर|डॉ) \S+(?: \S+)? (?:ke|के) (?:alawa|alava|siva|sivay|अलावा|सिवा|सिवाय) (?:koi|kisi|कोई|किसी)"
    r"(?: (?:aur|और))?(?: (?:dr|डॉक्टर|डॉ))?(?: (?:ko|se|को|से))? (?:nahi|nahin|nhi|नहीं|नही)"
    r"(?: (?:chahiye|dikhana|milna|jana|चाहिए|दिखाना|मिलना|जाना)(?: (?:hai|है))?)?"))
RESTATED_REST = _words(r"with|for|on|at|the|please|not|nahi|nahin|नहीं|ko|ka|ke|को|का|के|ji|जी")
POLICY = _words(r"policy|पॉलिसी|niyam|नियम|how (?:do|can) (?:i|we) (?:book|cancel|reschedule|register)")
ASKS_PLACE = _words(r"where|which floor|how (?:do|can) (?:i|we) (?:reach|find|get to)|which days|when does|"
                    r"kahan|kahaan|kidhar|kab baith\w*|कहाँ|कहां|किधर|कब बैठ\S*")
ASKS_DIRECTORY = _words(r"(?:which|what) (?:doctors|drs|departments)|kaun ?se (?:dr|department|vibhag)|"
                        r"कौन से (?:डॉक्टर|डॉ|विभाग)")
# "I don't know" holds the word for an address.
NOT_ADDRESS = re.compile(r"पता (?:नहीं|नही|है)")
TOGETHER = _words(r"with|along|together|allowed|bring|saath|साथ")

# --- Goals

VERB = {"cancel": r"cancel(?:ling)?|radd|रद्द|कैंसल|कैंसिल", "move": r"reschedul\w*|move|change|shift|postpone|prepone|badal\w*|बदल\S*",
        "register": r"register", "book": r"book|बुक|dikhan[ae]|dikhwana|दिखान[ाे]|दिखवाना"}
ANY_VERB = "|".join(VERB.values())
NO_HI = r"(?:nahi|nahin|nhi|mat|नहीं|नही|मत)"
ASKED_VERB = r"(?:want|wanted|need|to|ask|asked|you|me|please|even|going|trying|wish|like|have|really|just|should|make|get|give|an|any|the|my|it)"
NEGATED = _words(
    rf"(?P<en>(?<!why )(?:don't|dont|do not|didn't|did not|never|not|no need to|no longer|without|instead of|rather not|cannot|"
    rf"can't(?! (?:you|i|we) )|won't(?! you ))(?: {ASKED_VERB}){{0,6}} (?:{ANY_VERB}|{BOOKED}))|"
    rf"(?:{BOOKED} )?(?:{ANY_VERB})(?: (?:kar|karna|karni|karo|कर|करना|करनी))? {NO_HI}|{BOOKED} {NO_HI} (?:{ANY_VERB}|chah\w+|len\w|kar\w*|bana\w*|चाहि\S*|लेन\S|कर\S*|बना\S*)|"
    rf"{BOOKED} (?:mat|मत)|{NO_HI} (?:{BOOKED} )?(?:{ANY_VERB})")
# Not wanting it ends the request. "Do not book it" may only mean "not yet".
UNWANTED = _words(r"(?:don't|dont|do not|no longer) (?:want|need)|chah\w+|len[ai]|karn[ai]|karwan[ai]|dikhan[ae]|चाहि\S*|लेन[ाी]|करन[ाी]|करवान[ाी]|दिखान[ाे]")
LATER = _words(r"mat|मत")
WITHDRAWN = _words(
    r"(?:don't|dont|do not|no longer) (?:want|need) (?:it|this|that)(?: any ?more)?|(?:ab|अब) (?:nahi|nahin|नहीं) (?:chahiye|चाहिए)|"
    r"never ?mind(?! (?:the|about|dr))|leave it(?! (?:to|as|with|at))|forget (?:it|that|about it)|rehne do|rahne do|jaane do|"
    r"रहने दो|रहने दीजिए|जाने दो")
# Nothing in memory says which kind of doctor.
OTHER_DOCTOR = _words(r"(?:lady|female|woman|women|male|gents?|senior|junior|same|mahila|ladies|wahi|bachch?on ka|बच्चों का|महिला|लेडी|वही|पुरुष) (?:dr|डॉक्टर|डॉ)")
UNSURE = _words(r"may(?! (?:i|we|be)\b)|might|maybe|perhaps|probably|possibly|thinking (?:of|about)|shayad|शायद|(?:ho sakta hai|हो सकता है)(?= (?!kya|क्या))")
SET_ASIDE = _words(r"never ?mind|leave it")
YES = r"(?:yes|yeah|yep|ok|okay|haan|han|ji|sure|हां|जी)"
# "cancel it" names nothing: it can only mean the task in hand.
BARE_CANCEL = re.compile(natural.spelling(
    rf"(?P<yes>(?:{YES} )+)?(?:i (?:want|need) to (?=cancel (?:it|that))|please )?(?:cancel|रद्द|कैंसल|कैंसिल)(?: (?:it|that))?"
    r"(?: (?:kar do|kar dijiye|karo|कर दो|कर दीजिए|करें))?(?: please)?"))
# Likewise "yes book it" when the task in hand is a cancellation agrees to nothing.
THIS_ONE = re.compile(rf"(?:(?:{YES} )+(?:please )?reschedule|(?:{YES} )*(?:please )?(?P<verb>move|change|book)) (?:it|that)(?: please| for me)*")
MINE = r"(?<!my )(?<!the )(?<!your )(?<!her )(?<!his )(?<!our )(?<!their )"
BOOK = r"(?<!a )(?<!the )(?<!my )(?<!this )(?<!that )(?<!your )(?<!read )(?<!any )book"
GOALS = tuple((goal, _words(pattern)) for goal, pattern in (
    ("cancel", rf"cancel(?:ling)?\b.{{0,30}}?{BOOKED}|{BOOKED}.{{0,30}}?(?:cancel|radd|रद्द|कैंसल|कैंसिल)(?: \S+)*?|"
               rf"(?:रद्द|कैंसल|कैंसिल) .{{0,30}}?{BOOKED}|(?:want|need|get)\b.{{0,30}}? cancell?ed|"
               r"(?:want|need|would like|have) to cancel(?! (?:it|that|this|the request|the process|registration))|"
               r"(?:cancel|रद्द|कैंसल|कैंसिल) (?:karna|karni|karwana|करना|करनी|करवाना)"),
    ("move", r"reschedul(?:e|ing)|prepone|postpone|"
             rf"(?:move|shift|change|push)\b.{{0,30}}?{BOOKED}|{BOOKED}.{{0,30}}?(?:badal\w*|shift|change|बदल\S*|शिफ्ट)|"
             rf"{BOOKED}.{{0,30}}?(?:to be|want|need) (?:\w+ )?(?:moved|changed|rescheduled)"),
    ("register", r"register(?: \S+)? (?:as )?(?:a )?(?:new )?patient|new (?:patient )?registration|"
                 r"(?:want|need|like) to register(?! (?:a |my )?compl)|register (?:me|him|her|my \w+|karna|karni|karwana)|"
                 r"(?:registration|रजिस्ट्रेशन|पंजीकरण) (?:karna|karni|karwana|chahiye|करना|करनी|करवाना|करवानी|चाहिए)|"
                 r"रजिस्टर करना"),
    ("book", rf"{BOOK}|(?:need|needs|want|wants|get|make|schedule|fix|would like)\b(?:(?! (?:my|the|our|your|her|his|their|back) ).){{0,30}}?{APPT}|"
             rf"{APPT}.{{0,30}}?(?:chahiye|karni|karna|karwani|lena|leni|dena|de do|book|please|चाहिए|करनी|करना|करवानी|लेना|लेनी|बुक)|"
             rf"(?<!have )(?<!had )(?<!got )(?<!is )an? (?:\S+ )?{APPT}|{MINE}{APPT} (?:for|ke liye|के लिए)|"
             rf"(?:ke liye|के लिए) (?:\S+ ){{0,3}}?{APPT}|"
             r"(?:need|needs|want|wants|must|has to|have to|can i|could i|may i)\b.{0,20}?(?:see|visit|consult)\b.{0,25}?(?:dr|specialist|physician)|"
             r"dikhana|dikhane|dikhwana|दिखाना|दिखाने|दिखवाना|(?:booking|बुकिंग) (?:karni|karna|karwani|chahiye|करनी|करना|करवानी|चाहिए)|"
             r"बुक"),
))
# "My mother needs an eye doctor". Only with a department: "she needs a doctor" may be something urgent.
NEEDS_KIND = _words(r"(?:need|needs|want|wants|(?:need|want|would like|'d like) to (?:get|have)) an? (?:\S+ ){1,2}?(?:dr|specialist|physician|checkup)(?!'s)|(?:dr|डॉक्टर|डॉ) (?:ki|की) (?:zar[ou]+rat|jar[ou]+rat|ज़रूरत|जरूरत)")
# After "don't cancel": what to do instead, said without naming the appointment again.
MOVE_INSTEAD = _words(r"reschedul(?:e|ing)|move it|change it|badaln[ai] hai|बदलन[ाी] है")
CHECK = _words(rf"(?:check|status of)\b.{{0,25}}?{BOOKED}|{BOOKED} (?:\S+ )?(?:status|check)")
STATUS = _words(rf"confirm\b.{{0,25}}?{BOOKED}|(?:when|what time) (?:is|was) (?:my|the|our|her|his) .{{0,20}}?{BOOKED}|"
                rf"{BOOKED} (?:\S+ )?(?:kab (?:hai|ki|thi)|कब (?:है|की|थी)|kitne baje|कितने बजे)|"
                rf"(?:is|was|has|have|did)\b.{{0,30}}? {BOOKED} (?:been |got |get )?(?:cancell?ed|confirmed|booked|cancel)|"
                rf"{BOOKED} (?:cancel|confirm|book|रद्द|कैंसल|कैंसिल) (?:ho gayi|ho gaya|hui|हो गई|हो गयी|हुई)(?: (?:hai|है))? (?:kya|क्या)|"
                rf"(?:kya|क्या) .{{0,20}}?{BOOKED} (?:cancel|confirm|book|रद्द|कैंसल|कैंसिल) (?:ho gayi|ho gaya|hui|हो गई|हो गयी|हुई)")
UNEXPLAINED = _words(r"why|who|kyun|kyon|kisne|क्यों|किसने")
OTHER_CHANGE = _words(r"(?:change|update|badal\w*|बदल\S*)\b.{0,20}?(?:number|name|address|email)|(?:number|name|address|नंबर|नाम|पता) (?:badal\w*|बदल\S*)")
CANCEL = _words(VERB["cancel"])
IS_ON = re.compile(natural.spelling(r"(?:hai|hain|है|हैं)$"))
TOUCHES = _words(rf"{BOOKED}|slots?|cancel(?:ling)?|cancelled|{BOOK}|booked|reschedul\w*|रद्द|कैंसल|बुक")
RESUMED = _words(rf"(?<!ride )(?:back to|return to|resume|continue)\b.{{0,30}}?{BOOKED}|(?:wapas|वापस) .{{0,30}}?{BOOKED}(?: \S+)*?|"
                 rf"{BOOKED} (?:pe|par|पर) (?:wapas|वापस)(?: \S+)*?")
REFUSAL = frozenset(natural.spelling(w) for w in "no nope nah not nahi nahin nhi na नहीं नही ना".split())
REFUSAL_FILLER = REFUSAL | frozenset(natural.spelling(w) for w in "that this one thanks thank you please ji sir madam जी wait hmm hm um umm uh way haan हां chahiye चाहिए".split())

# --- People

KIN = {relation: _words(pattern) for relation, pattern in {
    "mother": r"mother|mom|mum|mummy|mumma|mammi|maa|amma|mataji|(?<=meri )ma|(?<=my )ma|माँ|मम्मी|माता(?: जी|जी)?|अम्मा",
    "father": r"father|dad|daddy|papa|pitaji|pita|बाबूजी|पापा|पिता(?: जी|जी)?",
    "wife": r"wife|biwi|patni|पत्नी|बीवी",
    "husband": r"husband|pati|पति",
    "daughter": r"daughter|beti|bitiya|बेटी|बिटिया",
    "son": r"son|beta|bete|बेटा|बेटे",
    "sister": r"sister|behen|behan|bahan|didi|बहन|दीदी",
    "brother": r"brother|bhai|bhaiya|भाई|भैया",
    "grandmother": r"grandmother|grandma|granny|dadi|nani|दादी|नानी",
    "grandfather": r"grandfather|grandpa|dada|nana|दादा|नाना",
    "relative": r"relative|uncle|aunt|aunty|auntie|cousin|nephew|niece|grandson|granddaughter|grandchild|friend|neighbou?r|colleague|"
                r"partner|child|kid|baby|parents?|boss|teacher|saas|sasur|bhabhi|chacha|chachi|mami|bua|mausi|jija|saala|saali|"
                r"nanad|devar|jeth|bahu|damaad|dost|padosi|pota|poti|bachch[aei]|सास|ससुर|भाभी|चाचा|चाची|मामा|मामी|मौसी|बुआ|जीजा|साला|साली|"
                r"ननद|देवर|बहू|दामाद|दोस्त|पड़ोसी|पोता|पोती|बच्च[ाेी]",
}.items()}
# Also ways to address the receptionist, so they need "my", "for" or the like to mean a person.
ADDRESS = _words(r"sister|behen|behan|didi|brother|bhai|bhaiya|beta|beti|son|uncle|aunty|dada|friend|बहन|दीदी|भाई|भैया|बेटा|बेटी|दोस्त|baby|boss")
OWNER = _ends(r"my|our|for|the|meri|mere|mera|hamar[aei]|apn[aei]|मेरी|मेरे|मेरा|हमार[ाेी]|अपन[ाेी]")
SOMEONES = _ends(r"his|her|their|patient's|step|uske|uski|uska|unke|unki|unka|उसके|उसकी|उसका|उनके|उनकी|उनका")
CHAIN = re.compile(natural.spelling(r"'s (?:\w+ )?|(?: ji| जी)? (?:ki|ke|ka|की|के|का) "))
IN_LAW = re.compile(r"(?:'s)? in laws?\b")
FOR = _ends(r"(?<!waiting )(?<!looking )(?<!thanks )(?:for|behalf of)(?: (?:my|our|the|a|an|elderly|old|older|elder|younger|little|dear|own))*")
COMES = _begins(r"(?:should|can|could|will|has to|must|would like to)(?: not)? (?:come|see|visit|be seen)|should")
NEEDS = _begins(r"(?:who )?(?:(?:also|really|just) )?(?:needs?|wants?|would like|requires?|prefers?|has to|must)(?: (?:an?|the|to|see|visit|consult|meet|come|have|"
                r"get|be|seen|by|on|for|some|any|new|urgent|next|this))*"
                rf" (?:{BOOKED}|slots?|dr|specialist|physician|checkup|consultation|clinic|placed|it(?= *$))")
# "My mother wants me to ...": whose request it is cannot be told.
PROXY = _begins(r"(?:needs?|wants?|would like) (?:me|us|him|her|them|my|our)")
PATIENT = _words(r"patient|mareez|mariz|marij|rogi|मरीज|रोगी")
I_AM_PATIENT = _words(r"(?:i'm|i am) the patient(?!')|patient is (?:me|myself)|(?:mareez|mariz|marij|मरीज|रोगी) (?:main|मैं)(?: (?:hi|ही))? (?:hoon|hun|hu|हूं)|"
                      r"(?:main|मैं)(?: (?:hi|ही))? (?:mareez|mariz|marij|मरीज|रोगी) (?:hoon|hun|hu|हूं)")
FOR_MYSELF = _words(r"for me|book me|mujhe|mere liye|मुझे|मेरे लिए")
FOR_HI = _begins(r"(?:(?:ji|sahab|जी) )?(?:ke liye|ke naam|के लिए|के नाम)")
TO_HI = _begins(r"(?:(?:ji|sahab|जी) )?(?:ko|को)")
THEIR_VISIT = _begins(rf"(?:'s|(?:ji )?(?:ki|ka|की|का))(?: \S+)?(?: \S+)? {BOOKED}")
NOT_FOR = _ends(r"(?:not|isn't|instead of|rather than)(?: (?:for|my|our|the))*")
NOT_FOR_HI = _begins(r"(?:(?:ji|जी) )?(?:(?:ke liye|ko|के लिए|को) )?(?:nahi|nahin|नहीं|नही)")
SELF = _words(r"(?P<strong>myself|apne liye|khud (?:ke liye|ko)|अपने लिए|खुद (?:के लिए|को))|(?:for )?me|mere liye|mujhe|मेरे लिए|मुझे")
POLITE = _words(r"(?:it|that|this) for me")
SELF_ANSWER = _words(r"for me|mere liye|मेरे लिए")
TWO = _words(r"dono|दोनों|both")
WITH_ME = _ends(r"(?:me|i|main|hum|mere|मैं|मेरे) (?:and|or|aur|ya|और|या)(?: (?:my|meri|mere|मेरी|मेरे))?")
AND_ME = _begins(r"(?:and|or|aur|ya|और|या) (?:me|i|main|mere|मैं|मेरे)(?! (?:bhai|beti|bete|भाई|बेटे))")
AND_MY = re.compile(natural.spelling(r" (?:and|or|aur|ya|और|या) (?:(?:for|my|the|meri|mere|मेरी|मेरे) )*"))
HER, HIM, THEM, WOH = r"her|she", r"him|he|his", r"them|they|their", r"उस\S*|उन\S*|us[ek]\w*|un[kh]\w*|woh|wo|वो|वह"
PRONOUN = _words(
    rf"(?:for|behalf of) (?P<a>her|him|them)|(?P<b>she|he|they) (?:(?:also|really|just) )?(?:needs?|wants?|would like|has to|can come|will come|prefers?)|"
    rf"(?P<c>her|his|their|uski|uska|unki|unka|उसकी|उसका|उनकी|उनका) (?:\S+ )?{BOOKED}|(?P<d>uske|unke|उसके|उनके) (?:liye|लिए)|"
    rf"(?P<e>usko|unko|use|unhe|unhen|उसको|उनको|उसे|उन्हें) (?:\S+ ){{0,3}}?(?:dikhan[ae]|दिखान[ाे]|{APPT})|"
    r"(?P<f>woh|wo|वह|वो) (?:\S+ ){0,2}?(?:aa(?:y?e)\w*g\w*|आए\S*)")
FILLER = _words(r"it's|it is|this is|that's|the|an?|my|our|for|and|no|not|yes|ok|okay|actually|please|i meant|sorry|also|it|book|"
                r"ji|is|hain|hi|one|ke|ki|ka|ko|liye|meri|mere|mera|hai|yeh|ye|nahi|nahin|haan|elder|younger|old|"
                r"मेरी|मेरे|मेरा|के|की|का|को|लिए|है|हैं|ही|यह|ये|नहीं|हां|जी")

Mention = namedtuple("Mention", "key value start end")
Clause = namedtuple("Clause", "text found")  # found: [(Mention, state)]
KEEP, DENY, DROP, SILENT = "keep", "deny", "drop", "silent"


@lru_cache(maxsize=8)
def _catalogue(rows):
    """(pattern of doctor names, {name: its rows}, [(pattern, department)]) for the catalogue rows."""
    named, departments = {}, {}
    # A name memory would refuse must not cost the caller the rest of the turn.
    rows = [row for row in rows if memory_manager.PREFERENCES["department"](row[1].lower())
            and memory_manager.PREFERENCES["doctor"](row[0])]
    for row in rows:
        for name in {*doctor_choice.names(row), *natural.surnames(row)}:
            named.setdefault(name, []).append(row)
        name = row[1].lower()
        departments.setdefault(natural.whole(natural.spelling(name)), set()).add(name)
        if alias := natural.ALIAS_RE.get(row[3] or row[0]):
            departments.setdefault(alias.pattern, set()).add(name)
    names = "|".join(re.escape(name) for name in sorted(named, key=len, reverse=True))
    return (re.compile(rf"(?<![\w\u0900-\u097f])(?P<title>(?:dr|डॉ|डॉक्टर) )?(?P<name>{names or '(?!)'})(?![\w\u0900-\u097f])"), named,
            [(re.compile(pattern), names) for pattern, names in departments.items()])


ANY_DATE = date(2000, 1, 3)  # for asking only whether a word names a day
SPAN = re.compile(r"day after tomorrow|next (?:" + "|".join(natural.WEEKDAYS) + r")|\S+")
DOCTOR = re.compile(r"\bdr ([^\s']+)")
SOMEBODY_ELSE = re.compile(natural.spelling(r"(?<!\S)(?:कोई|किसी) और (?:dr|डॉक्टर|डॉ)(?!\S)"))
ANY_AT_ALL = _words(r"any|koi|कोई|another|other|different")
ANY_DOCTOR = re.compile(natural.spelling(
    r"(?:(?:ok|okay|yes|haan|ji|हां|जी) )*(?:any (?:dr|one)|anyone|whoever|(?:koi|jo) bhi(?: dr)?|कोई भी(?: (?:डॉक्टर|डॉ|dr))?)"
    r"(?: (?:is|will|would|be|fine|ok|okay|good|do|works|chalega|chalegi|theek|thik|hai|चलेगा|चलेगी|ठीक|है|please))*"))
# All that a request for a half-heard doctor may consist of. Any other word could be a refusal or a story.
REQUEST = frozenset(natural.spelling(w) for w in """
i i'd i'm we want need would like to see meet visit book make get give an a the appointment booking with for please can could you me my
of at from dr hello hi yes ok okay it's is it who mujhe mera meri ko se ke ki ka saath paas milna dikhana hai chahiye karna karni karwana
appointment lena leni book kar do dijiye ji haan namaste मुझे मेरा मेरी को से के की का साथ पास मिलना दिखाना है चाहिए करना करनी लेना लेनी
अपॉइंटमेंट बुक कर दो दीजिए जी हां नमस्ते डॉक्टर डॉ wala wale वाला वाले specialist clinic""".split())
TITLED = re.compile(r"(?:^|(?<= ))(?:dr|डॉ|डॉक्टर) ([^\s']+)")
DEMO_NAMES = frozenset(natural.spelling(w) for w in "shah rao शाह राव".split())
GENERAL_NEXT = _begins(r"medicine|physician|dr|checkup|clinic|department|opd|मेडिसिन|मेडिसन|फिजिशियन|चेकअप|ओपीडी|विभाग|डॉक्टर|डॉ")


@lru_cache(maxsize=4096)
def _when(span, today):
    return natural.when(span, today)


# "Monday, the fourth" and "Monday, January 4": the comma does not make two days of it.
DAY_THEN_DATE = re.compile(natural.spelling(rf"(?<![\w\u0900-\u097f])({WEEKDAY}),\s+"
                                             rf"(?=(?:the )?{_SURE}(?![\w\u0900-\u097f])|{_NTH}(?: of)? {_MONTH}(?![\w\u0900-\u097f])|{_MONTH} (?:the )?{_NTH}(?![\w\u0900-\u097f]))"))


def _clauses(text):
    text = DAY_THEN_DATE.sub(r"\1 ", text.casefold().replace("’", "'"))
    if MOVES.search(text) and not NO_MOVE.search(text):
        text = OLD_DAY.sub(lambda m: m[0] if m["month"] else "to", text)
    else:
        text = FULL_RANGE.sub(" somedate ", text)
    text = DATE_RANGE.sub(" somedate ", text)
    for pattern, new in DOTS:
        text = pattern.sub(new, text)
    for piece in STOPS.split(text):
        piece = natural.fold(surface(piece))
        for pattern, new in ROMAN:
            piece = pattern.sub(new, piece)
        for pattern, new in LOANS:
            piece = pattern.sub(new, piece)
        piece = LOAN_JANUARY.sub(r"\g<day> \g<nth> january", piece)
        piece = LOAN_DATE.sub(_loan_date, piece)
        piece = conversation.split_language(piece)[1]  # how to talk, not what about
        piece = CALENDAR.sub(_dated, piece)
        piece = " ".join(FESTIVAL.sub(" somedate ", DATE.sub(" somedate ", GREETING.sub(" ", piece))).split())
        start = 0
        for cut in sorted([m.span() for m in JOIN.finditer(piece)] + [m.span() for m in SPEAKER.finditer(piece)]):
            before, after = piece[start:cut[0]].strip(), piece[cut[1]:].strip()
            if piece[cut[0]:cut[1]] == " ":
                keep = INVERTED.search(before)
            else:
                beside = lambda word: bool(word) and any(_when(word[0], ANY_DATE))
                person = lambda words: any(rx.search(words) for rx in KIN.values())
                keep = (not before or not after or KEEPS_JOIN.search(before)
                        or (beside(before.split()[-1:]) and beside(after.split()[:1]))
                        or (person(" ".join(before.split()[-1:])) and person(" ".join(after.split()[:2])))
                        or (person(" ".join(before.split()[-1:])) and BOTH_OF_US.match(after))
                        or re.match(r"(?:dr|koi|din|time|samay|दिन|समय|throat|gala|कोई) ", after + " "))
            if not keep:
                yield before
                start = cut[1]
        if piece[start:].strip():
            yield piece[start:].strip()


def _mentions(text, catalogue, today):
    """Every day, part of the day, time, doctor and department in one clause, and whether something was not placed."""
    doctors, named, departments = catalogue
    found, unclear = [], False
    for m in doctors.finditer(text):
        if not m["title"] and (m["name"] in NUMBERS or m["name"] in VOCABULARY - DEMO_NAMES):
            continue
        rows = named[m["name"]]
        found.append(Mention("doctor", rows[0] if len(rows) == 1 else None, *m.span()))
        unclear |= len(rows) > 1
    taken = [(m.start, m.end) for m in found]
    places = {}
    for pattern, names in departments:
        for m in pattern.finditer(text):
            if any(start < m.end() and m.start() < end for start, end in taken):
                continue
            if m[0] in DEMO_NAMES:
                unclear = True
            elif not (m[0] in ("medicine", "medicines", "मेडिसिन") or re.search(r"keep an $", text[:m.start()])
                      or (m[0] in ("general", "जनरल", "सामान्य") and not GENERAL_NEXT.match(text, m.end())
                          and not FILLER.sub(" ", text[:m.start()] + text[m.end():]).strip() == "")):
                places.setdefault(m.span(), set()).update(names)
    for span, names in places.items():
        if not any(o != span and o[0] <= span[0] and span[1] <= o[1] for o in places):
            found.append(Mention("department", next(iter(names)) if len(names) == 1 else None, *span))
            unclear |= len(names) > 1
    for m in SPAN.finditer(text):
        if m[0].startswith(ON):
            day = on_date(m[0], today)
            unclear |= day is None
            if day:
                found.append(Mention("day", day.isoformat(), *m.span()))
            continue
        day, period = _when(m[0], today)
        if day:
            found.append(Mention("day", day.isoformat(), *m.span()))
        elif period:
            found.append(Mention("period", period, *m.span()))
    found += [Mention("period", "any", *m.span()) for m in ANY_TIME.finditer(text)]
    found += [Mention("after_local", m, *m.span()) for pattern in AFTER for m in pattern.finditer(text)]
    found = [m for m in found if m.value is not None]
    if any(not any(m.key == "after_local" and m.start < t.end() and t.start() < m.end for m in found)
           for t in OTHER_TIME.finditer(text)) or VAGUE_TIME.search(text) or (
               "tonight" in text.split() and not any(m.key == "after_local" for m in found)):
        unclear = True
    return sorted(found, key=lambda m: (m.start, m.end)), unclear


def _states(text, found):
    """KEEP, DENY, DROP (only a limit, or unclear) or SILENT (goes with a denied one) for each mention."""
    states = [KEEP] * len(found)
    runs = []  # "Monday morning" is denied or limited as one
    for i, m in enumerate(found):
        close = i and "after_local" not in (m.key, found[i - 1].key) and not BESIDE.sub("", text[found[i - 1].end:m.start]).strip()
        if close and found[i - 1].key != m.key:
            runs[-1].append(i)
        else:
            runs.append([i])
    for run in runs:
        first, last = run[0], run[-1]
        end = found[last].end
        before = text[found[first - 1].end if first else 0:found[first].start]
        after = DENIED_AFTER.match(text, end)
        if after and after["no"]:  # "Thursday, not Monday" denies what follows
            follows = next((m for m in found[last + 1:]), None)
            if follows and not re.sub(SMALL, "", text[after.end():follows.start]).strip():
                after = None
        if DENIED_BEFORE.search(before) or after or (NO_BEFORE.search(before) and NO_AFTER.match(text, end)):
            states[first] = DENY
            for i in run[1:]:
                states[i] = SILENT
            if after and first and found[first - 1].key == found[first].key and ALSO.fullmatch(before):
                states[first - 1] = DENY
        elif first and states[first - 1] == DENY and found[first - 1].key == found[first].key and ALSO.fullmatch(before):
            states[first] = DENY
        elif NO_BEFORE.search(before) and first == 0:
            states[first] = DROP
        for i in run:
            if states[i] == KEEP and found[i].key in ("day", "period") and (
                    LIMIT_BEFORE.search(before) or LIMIT_AFTER.match(text, end)):
                states[i] = DROP
    denied = None
    for i, m in enumerate(found):  # "not Dr Shah on Monday" does not ask for Monday
        if states[i] == DENY:
            denied = m.key if DENIED_BEFORE.search(text[:m.start]) else None
        elif denied and m.key != denied and states[i] == KEEP:
            states[i] = SILENT
        elif states[i] == KEEP:
            denied = None
    return states


def _clock(match, text, denied):
    """HH:MM for an "after ..." match, or None when the hour and the part of the day do not go together."""
    word = match["hour"]
    hour = HALVES.get(word) or NUMBERS.get(word) or int(word)
    minutes = {"thirty": 30, "fifteen": 15, "forty five": 45, None: 0}.get(match["minute"])
    minutes = int(match["minute"]) if minutes is None else minutes
    minutes += FRACTIONS.get(match["fraction"], 0) + (30 if word in HALVES else 0)
    part = {"a": "am", "p": "pm"}.get(match["ampm"])
    if not part:
        follows = PART_NEXT.match(text, match.end())
        if follows and any(a < follows.end() <= b for a, b in denied):
            follows = None
        marks = [m for m in PARTS.finditer(text[:match.end()]) if not any(a <= m.start() < b for a, b in denied)]
        mark = follows or (marks[-1] if marks else None)
        part = mark and mark.lastgroup
    if not 0 < hour < 24:
        return None
    if hour <= 12:
        if (part == "am" and hour == 12) or (part == "night" and (hour == 12 or hour <= 5)):
            return None
        # Hospital hours: a bare one to seven is in the afternoon.
        later = {"am": False, "noon": hour < 10, "pm": True, "night": True, None: hour <= 7}[part]
        hour += 12 if later and hour < 12 else 0
    return "{:02d}:{:02d}".format(*divmod(hour * 60 + minutes, 60))


FORGET, CONFLICT = object(), object()


def _resolve(clauses, key):
    """The one value the caller means for a key: None (not mentioned), FORGET (only denied) or CONFLICT (unclear)."""
    kept, denied, dropped, base, said = [], [], False, 0, " ".join(clause.text for clause in clauses)
    for clause in clauses:
        for m, state in clause.found:
            if m.key == key:
                if state == KEEP:
                    kept.append((m.value, base + m.start, base + m.end))
                elif state == DENY:
                    denied.append(m.value)
                dropped |= state == DROP
        base += len(clause.text) + 1
    if not kept:
        return FORGET if denied else CONFLICT if dropped else None
    if kept[-1][0] == "any" and denied:  # "any time except morning"
        return FORGET
    last = kept[-1]
    others = [m for m in kept if m[0] != last[0]]
    if not others:
        return last[0]
    between = said[others[-1][2]:last[1]]
    if (CORRECTED.search(between) or CORRECTED.search(said[last[2]:])
            or (CHANGED.search(said) and TO.search(between))):
        return last[0]
    return CONFLICT


def _people(text, taken):
    """[(relation, start, end)] of the people named in a clause. "My wife's mother" is one person: a relative."""
    if not any(rx.search(text) for rx in KIN.values()):
        return []
    found = sorted(((relation, *m.span()) for relation, rx in KIN.items() for m in rx.finditer(text)
                    if not any(start < m.end() and m.start() < end for start, end in taken)), key=lambda p: p[1])
    people = []
    for relation, start, end in found:
        law = IN_LAW.match(text, end)
        if law or SOMEONES.search(text[:start]):
            relation, end = "relative", law.end() if law else end
        if people and CHAIN.fullmatch(text, people[-1][2], start):
            people[-1] = ("relative", people[-1][1], end)
        else:
            people.append((relation, start, end))
    return people


BORN = frozenset(natural.spelling(word) for word in """born birth birthday birthdate date of dob is it's its it was she he her his on the in my and
um uh ok okay yes no sorry actually please that's thats ji जी कृपया प्लीज janm tarikh tareekh ko hua hui tha thi hai paida unka unki uska uski
जन्म जन्मदिन तारीख को हुआ हुई था थी है पैदा उनका उनकी उसका उसकी हाँ जी में""".split())


EXACT = (_words(FRACTION + HOUR + MINUTE + r" ?(?P<ampm>[ap]) ?m"), _words(r"at " + FRACTION + HOUR + MINUTE + r"(?P<ampm>(?!))?" + NOT_A_TIME),
         _words(FRACTION + HOUR + MINUTE + r"(?P<ampm>(?!))? ?(?:o'?clock|baje|बजे)"))


def exact_hour(text):
    """HH:MM for "at ten" or "10 a.m.", or None. "Before ten" and "not at ten" name no hour to look for."""
    text = " ".join(re.sub(r"[.,?!।]", " ", re.sub(r"(\d)[:.](\d\d)", r"\1 \2", re.sub(r"\b([ap])\. ?m\.?", r"\1m", natural.spelling(text.lower())))).split())
    for pattern in EXACT:
        for m in pattern.finditer(text):
            before, after = text[:m.start()], text[m.end():]
            if not (LIMIT_BEFORE.search(before) or DENIED_BEFORE.search(before) or LIMIT_AFTER.match(after) or DENIED_AFTER.match(after)):
                return _clock(m, text, [])
    return None


def birthday_like(text):
    """A calendar date and nothing else. After "What is the date of birth?" it is a birthday. A weekday is said only of a visit."""
    said = " ".join(natural.fold(surface(re.sub(r"[,.;!?।]", " ", text.casefold()))).split())
    dates = list(CALENDAR.finditer(said))
    rest = hospital_desk.spoken_numbers(CALENDAR.sub(" ", said)).split()
    return bool(dates) and not any(m["w1"] or m["w2"] or m["w3"] for m in dates) and all(
        word.isdigit() or word in BORN for word in rest)


ONLY = _ends(r"(?:only|just|sirf|keval|सिर्फ|सिर्फ़|केवल)(?: \S+)?")  # "sirf maa ke liye nahi": not only for her


def denies(text, relation):
    """Is this relative named as the wrong one: "not my mother"? "Not only my mother" keeps her."""
    return any(NOT_FOR.search(clause[:start]) or (NOT_FOR_HI.match(clause, end) and not ONLY.search(clause[:start])) for clause in _clauses(text)
               for named, start, end in _people(clause, []) if named == relation)


def people(text):
    """The relatives named in these words, each once."""
    return list(dict.fromkeys(person[0] for clause in _clauses(text) for person in _people(clause, [])
                              if not _addressed(clause, person)))


# "I don't want him give me another doctor": the refusal ends before the wish.
NEXT_WISH = re.compile(r"\b(?:(?:him|her|this|that|it|one) (?=(?:give|show|get|find|book|i) )|dr (?=(?:another|different|other|some|give|show|i) ))")


def _other_doctor(text):
    """Does this clause ask for another doctor, and not refuse one?"""
    other = doctor_choice.SWITCH.search(text) or SOMEBODY_ELSE.search(text)
    return bool(other) and not (DENIED_BEFORE.search(NEXT_WISH.split(text[:other.end()])[-1][:-len(other[0])])
                                or re.search(NO_WORD, text[other.end():]))


def any_doctor(text):
    said = " ".join(_clauses(text))
    return bool(doctor_choice.ANY.search(said) or ANY_AT_ALL.search(said))


def lifts_refusal(text):
    """ "Any doctor is fine": whoever was refused before may be offered again."""
    said = " ".join(_clauses(text))
    return bool(ANY_DOCTOR.fullmatch(said))


MISHEARD_TITLE = re.compile(r"(?<!\S)(?P<sure>डॉक्टर्|डाक्टर|डॉक्टऱ|डोक्टर)(?!\S)|(?<!\S)(?P<daughter>डॉटर|डाटर)(?= (?P<next>\S+(?: \S+)?))")
OWN_DAUGHTER = re.compile(r"(?:मेरी|अपनी|हमारी|उनकी|उसकी|आपकी|छोटी|बड़ी|my|our|meri|apni) $", re.I)
ONE_NAME = re.compile(r"\W*(?:dr\.?|doctor|docter|डॉक्टर|डॉ\.?) +(\S+(?: +\S+)?)\W*", re.I)


def titled(db, text):
    """ "डॉक्टर्" is "डॉक्टर". "डॉटर" is a daughter, unless a doctor of ours, or a name that sounds like one, follows it."""
    def write(m):
        if m["sure"]:
            return "डॉक्टर"
        ours = not OWN_DAUGHTER.search(text[:m.start()]) and sounds_like(db, "डॉक्टर " + m["next"], exact=True)
        return "डॉक्टर" if ours else m[0]
    return MISHEARD_TITLE.sub(write, text)


def sounds_like(db, text, department=None, exact=False):
    """The one doctor whom "Dr Nihasha" may mean, to be asked about and never taken for granted. A row of the catalogue, or None.

    `exact`: a name of the catalogue counts too."""
    said = ONE_NAME.fullmatch(text)
    rows = [row for row in doctor_choice.catalogue(db) if not department or department in (row[1].lower(), row[3])]
    if not said:
        return None
    heard = natural.fold(said[1].lower().strip(" .,?!।"))
    if not exact and any(re.search(natural.whole(name), heard) for row in doctor_choice.catalogue(db)
                         for name in (*doctor_choice.names(row), *natural.surnames(row))):
        return None
    if set(heard.split()) & (VOCABULARY - DEMO_NAMES):
        return None
    scores = sorted(((max(SequenceMatcher(None, heard.replace(" ", ""), one).ratio() for name in doctor_choice.names(row)
                          for one in (name.replace(" ", ""), *name.split())), row) for row in rows), key=lambda one: -one[0])
    if scores and scores[0][0] >= 0.6 and (len(scores) == 1 or scores[1][0] <= scores[0][0] - 0.15):
        return scores[0][1]
    return None


def half_heard(db, department, texts, today):
    """The one doctor of a department who sounds like the newest doctor named in `texts` (newest first), or None.

    For "Dr Sha ... the eye doctor". A name of the catalogue needs no guess, so it ends the search."""
    rows = doctor_choice.catalogue(db)
    catalogue = _catalogue(tuple(tuple(row) for row in rows))
    known = catalogue[0]
    for text in texts:
        said = " ".join(_clauses(text))
        if any(m["title"] for m in known.finditer(said)):
            return None
        heard = [m[1] for m in TITLED.finditer(said) if m[1] not in VOCABULARY]
        found, _ = _mentions(said, catalogue, today)
        rest = TITLED.sub(" ", _without(said, [(m.start, m.end) for m in found]))
        if doctor_choice.SWITCH.search(said) or not set(rest.split()) <= REQUEST:
            return None
        if not heard:
            continue
        scores = sorted(((max(SequenceMatcher(None, heard[-1], word).ratio() for name in doctor_choice.names(row) for word in name.split()),
                          row[0]) for row in rows if row[1].lower() == department), reverse=True)
        close = scores and scores[0][0] > 0.75 and (len(scores) == 1 or scores[1][0] < scores[0][0] - 0.15)
        return scores[0][1] if close else None
    return None


def _without(text, spans):
    for start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    return text


def _addressed(text, person):
    return ADDRESS.fullmatch(text, person[1], person[2]) and not OWNER.search(text[:person[1]])


def _tail(text, end, found):
    """What follows `end`, as long as it is once every day, time, doctor and department reads "placed"."""
    tail = text[end:]
    for m in reversed(found):
        if m.start >= end:
            tail = tail[:m.start - end] + "placed" + tail[m.end - end:]
    return tail


def _who(text, people, asks, found):
    """(wanted relations, whether someone was denied, whether a person's part in this is unclear) for one clause."""
    wanted, denied, unclear = [], False, False
    rest = PATIENT.sub(" ", _without(text, [person[1:] for person in people]))
    bare = not FILLER.sub(" ", rest).strip() and not set(rest.split()) & (REFUSAL - {"no"})
    for person in people:
        relation, start, end = person
        before = text[:start]
        if NOT_FOR.search(before) or NOT_FOR_HI.match(text, end):
            denied = True
        elif (FOR.search(before) and not text.startswith("'s", end)) or COMES.match(text, end) \
                or NEEDS.match(_tail(text, end, found)) or FOR_HI.match(text, end) \
                or THEIR_VISIT.match(text, end) or (TO_HI.match(text, end) and asks) or (bare and not _addressed(text, person)):
            wanted.append(relation)
        elif not _addressed(text, person):
            unclear = True
    return wanted, denied, unclear


_BREAK = re.compile(
    r"(?<![.,?!।;]) +(?="
    r"(?P<ask>(?:is|are|do|does|can|could|will|what|what's|where|where's|how|which|kya|क्या)\b)|(?P<wish>(?:i|we|mujhe|mujhko|मुझे|मुझको|हमें)\s))|"
    r"(?<=चाहिए) +(?=\S)|(?<=chahiye) +(?=\S)", re.I)


def split_run_on(text):
    """Speech recognition can leave out the full stop: "an eye appointment on Wednesday is parking free". A question that our
    own sources answer is set apart from the request beside it. Otherwise the whole turn would read as that question."""
    book = dict(GOALS)["book"]

    def asks(part):
        return bool(dialogue_tools.mentions(part))

    def books(part):
        return any(book.search(one) for one in _clauses(part))
    for gap in _BREAK.finditer(text):
        head, tail = text[:gap.start()], text[gap.end():]
        if len(tail.split()) < 2 or len(head.split()) < 2:
            continue
        if gap["wish"]:
            if asks(head) and not books(head) and books(tail) and not asks(tail):
                return head + "? " + tail
        elif books(head) and not asks(head) and asks(tail) and not books(tail):
            return head + ". " + tail
    return text


def proposals(db, text, language, today, memory):
    """Typed proposals for memory_manager.merge. `today` is the hospital's date; the clock is never read here."""
    if not surface(text):
        return []
    catalogue = _catalogue(tuple(tuple(row) for row in doctor_choice.catalogue(db)))
    active, pending = memory_manager.active_task(memory) if memory else (None, None)
    doing = pending and pending["goal"]
    texts = list(_clauses(text))
    said = " ".join(texts)
    tokens = set(said.split())
    if tokens and tokens <= REFUSAL_FILLER and tokens & REFUSAL:
        return [UNSETTLE]
    if desk_dialogue.STOP.fullmatch(said) and not BARE_CANCEL.fullmatch(said):
        return [WITHDRAW]
    if desk_dialogue.BACK.fullmatch(said):
        return [RESUME]
    if doing and natural.offer_reply(said) == "yes confirm" and (doing == "book" or not GOALS[-1][1].search(said)):
        return []

    public = {"companions"} if not TOGETHER.search(said) else set()
    asks_public = set(dialogue_tools.mentions(NOT_ADDRESS.sub(" ", said))) - public
    clauses, goals, wanted, refs = [], [], [], []
    # lost: something meant for the request was not placed. touched: the request was only mentioned.
    lost = info = withdrawn = touched = started = resumed = not_them = not_me = me = myself = calm = several = alone = False
    ill, others, refused = [], False, None  # relatives said to be unwell; other relatives named; the clause a "no" follows
    for one in texts:
        words = set(one.split())
        if clauses and words <= REFUSAL_FILLER:  # "Friday... hmm, no"
            refused = len(clauses) if words & REFUSAL else refused
            continue
        found, unclear = _mentions(one, catalogue, today)
        if (POLICY.search(one) or ASKS_DIRECTORY.search(one)
                or (any(m.key in ("doctor", "department") for m in found) and ASKS_PLACE.search(one))
                or (asks_public and set(dialogue_tools.mentions(NOT_ADDRESS.sub(" ", one))) - public)):
            info = True
            continue
        if RESUMED.search(one):
            resumed = True
            continue
        if bare := BARE_CANCEL.fullmatch(one):
            if doing == "cancel":
                calm = True
            elif bare["yes"] or not pending:
                touched = True
            else:
                withdrawn = True
            continue
        if doing and (same := THIS_ONE.fullmatch(one)):
            agrees = same["verb"] != "change" and doing == (same["verb"] if same["verb"] == "book" else "move")
            calm, lost = calm or agrees, lost or not agrees
            continue
        reported = REPORTED.match(one)
        if reported:
            one = one[reported.end():]
            found, unclear = _mentions(one, catalogue, today)
        elif frame := RESTATED.match(one):
            bare = RESTATED_END.sub("", one[frame.end():], count=1).strip()
            again, vague = _mentions(bare, catalogue, today)
            hindi = bare != one[frame.end():].strip()
            if hindi and all(m.key == "period" or m.key == "day" and WHEN_SAID.search(bare[m.start:m.end]) for m in again):
                again = []
            if again and not RESTATED_REST.sub(" ", _without(bare, [(m.start, m.end) for m in again])).strip():
                one, found, unclear = bare, again, vague
        states = _states(one, found)
        people = [] if reported else _people(one, [(m.start, m.end) for m in found if m.key == "department"])
        strangers = [person for person in people if not _addressed(one, person)]
        proxy = any(PROXY.match(one, person[2]) for person in strangers)

        # What the clause does with a task
        rest, no, goal = one, NEGATED.search(one), None
        talk = (bool(TALK.search(DONE.sub(" ", one))) or bool(KYA.search(one) and not KYA_REQUEST.search(one))
                or bool(OTHER_CHANGE.search(one)))
        if no:
            against = next((g for g, verb in VERB.items() if _words(verb).search(no[0])), "book")
            strong = bool(UNWANTED.search(one[no.start():]) and not LATER.search(no[0]))
            rest = one[no.end():]
            goal = "move" if against != "move" and MOVE_INSTEAD.search(rest) else None
            slots = any(state == KEEP for state in states)
            if against == "book" and strong:
                states = [DENY if state == KEEP else state for state in states]
            else:
                states = [SILENT if state == KEEP else state for state in states]
            if not goal and not slots and DENY not in states and strong and against == "book" or against == doing != "book":
                withdrawn = True
            else:
                touched |= against != "book" or not strong
        elif WITHDRAWN.search(one):
            withdrawn = True
        elif SET_ASIDE.search(one):
            lost = True
        elif STATUS.search(one) and not UNEXPLAINED.search(one):
            if not pending:
                goal = "check"
            elif re.match(rf"(?:{YES} |please )*confirm\b", one):
                calm = True
            else:
                touched = True
            states = [SILENT if state == KEEP else state for state in states]
        elif CHECK.search(one):
            goal = "check"
        elif not talk and not proxy:
            goal = next((g for g, rx in GOALS if rx.search(one)), None)
            if not goal and not pending and NEEDS_KIND.search(one) and not ASKING.match(one) and any(m.key == "department" for m in found):
                goal = "book"
        if (goal and UNSURE.search(one)) or (no and any(active is None or p[0] != active["relation"] for p in strangers)):
            goal, withdrawn, lost = None, False, True
            states = [SILENT if state in (KEEP, DENY) else state for state in states]
        if goal and goal not in goals:
            goals.append(goal)

        # Which of the values are wishes
        unwell = SYMPTOM.search(one)
        if not goal:
            other = _without(one, [(m.start, m.end) for m in found] + [person[1:] for person in people])
            allowed = VOCABULARY | NIGHT if any(m.key == "after_local" for m in found) else VOCABULARY - NIGHT
            known = all(word in allowed or word.isdigit() for word in other.replace("'s ", " ").split())
            aside = not unwell and (talk or not known)
            if aside and alone and re.match(r"(?:i|we|main|hum|मैं|हम|i'm|we're)\b", one):  # "Thursday, I am travelling"
                clauses[-1] = Clause(clauses[-1].text, [(m, DROP if state == KEEP else state) for m, state in clauses[-1].found])
            existing = CANCEL.search(one) or (IS_ON.search(one) and TOUCHES.search(one))
            if talk or proxy or unwell or existing or not known:
                states = [(SILENT if unwell else DROP) if state == KEEP else state for state in states]
                unclear &= not unwell
        alone = not goal and bool(found) and not FILLER.sub(" ", _without(one, [(m.start, m.end) for m in found])).strip()
        denied = [(m.start, m.end) for m, state in zip(found, states) if state in (DENY, SILENT)]
        timed = []
        for m, state in zip(found, states):
            if m.key == "after_local":
                value = _clock(m.value, one, denied)
                m, state = m._replace(value=value), DROP if value is None and state == KEEP else state
            timed.append((m, state))

        # Who it is for
        about = [relation for relation, _, end in strangers if unwell or any(
            m.key == "department" and re.fullmatch(natural.spelling(r"'s |(?: ji)? (?:ki|ke|ka|की|के|का) "), one[end:m.start]) for m in found)]
        placed = len(wanted)
        myself |= bool(I_AM_PATIENT.search(one))
        if not (no or proxy or (talk and not goal) or (unwell and not goal)):
            asks = bool(goal or KEEP in states) or not FILLER.sub(" ", _without(one, [person[1:] for person in people])).strip()
            mine, other_denied, unplaced = _who(one, people, asks, found)
            wanted += mine
            not_them |= other_denied
            if unplaced and not goal and KEEP in states:
                timed = [(m, DROP if state == KEEP else state) for m, state in timed]
            several |= bool(people) and bool(TWO.search(one)) or any(
                WITH_ME.search(one[:start]) or AND_ME.match(one, end) for _, start, end in people) or any(
                AND_MY.fullmatch(one, a[2], b[1]) for a, b in zip(people, people[1:]))
            if match := PRONOUN.search(one):
                word = match[match.lastgroup]
                nobody = not any(start == match.end(match.lastgroup) + 1 for _, start, _ in people)
                if NOT_FOR.search(one[:match.start()]) or re.search(r"\bnot $", one[:match.start()]) or NOT_FOR_HI.match(one, match.end()):
                    not_them = True
                elif nobody:
                    refs.append(word)
            for match in SELF.finditer(one):
                if NOT_FOR.search(one[:match.start()]) or NOT_FOR_HI.match(one, match.end()):
                    not_me = True
                elif match["strong"]:
                    myself = True
                else:
                    me = me or "for" in match[0] or "liye" in match[0] or "लिए" in match[0] \
                        or re.search(natural.spelling(r"(?:nahi|nahin|नहीं) $"), one[:match.start()])
            if SELF_ANSWER.search(one) and not FILLER.sub(" ", SELF_ANSWER.sub(" ", one)).strip() and not no and not not_me:
                myself = True
        if len(wanted) == placed:
            ill += about
            others |= bool(strangers)
        lost |= bool(OTHER_DOCTOR.search(one)) or proxy
        touched |= not goal and not no and bool(TOUCHES.search(one))
        lost |= unclear or bool(not goal and not no and CANCEL.search(one) and not talk) or any(
            name[1] not in VOCABULARY and not catalogue[0].match(one, name.start()) for name in DOCTOR.finditer(one))
        started |= not ASKING.match(one) and not KYA.search(one) and any(state == KEEP for _, state in timed)
        clauses.append(Clause(one, timed))

    if refused:  # "Friday? no"
        later = {m.key for clause in clauses[refused:] for m, state in clause.found if state == KEEP}
        clauses[refused - 1] = Clause(clauses[refused - 1].text, [
            (m, DENY if state == KEEP and (not later or m.key in later) else state) for m, state in clauses[refused - 1].found])
        if goals and not later:
            return [UNSETTLE]
    if goals == ["book"] and others and not (wanted or refs or myself):
        # "My child has an infection, book an appointment" is not for the person talked about before.
        if len(set(ill)) == 1 and not FOR_MYSELF.search(said):
            wanted = ill[:1]
        elif ill or not FOR_MYSELF.search(said):
            return [UNSETTLE]
    if set(goals) == {"register", "book"}:
        goals = ["book"]  # "register me and book an appointment": a booking registers a new patient on the way
    if (several or len(goals) > 1 or (TWO.search(said) and any(clause.found for clause in clauses))
            or (len(set(wanted)) > 1 and not CORRECTED.search(said))):
        return [UNSETTLE]
    values = {key: _resolve(clauses, key) for key in ("department", "doctor", "day", "period", "after_local")}
    only = {m.value for clause in clauses if NOBODY_BUT.fullmatch(clause.text) for m, _ in clause.found if m.key == "doctor"}
    if values["doctor"] is FORGET and len(only) == 1:
        values["doctor"] = only.pop()
    row = values["doctor"]
    if row not in (None, FORGET, CONFLICT):
        if values["department"] in (None, FORGET, row[1].lower()):
            values["department"], values["doctor"] = row[1].lower(), row[0]
        else:
            values["department"] = values["doctor"] = CONFLICT
    elif row is None and any(_other_doctor(clause.text) for clause in clauses):
        values["doctor"] = FORGET
    lost |= CONFLICT in values.values() or any(state == DROP for clause in clauses for m, state in clause.found
                                              if values[m.key] is FORGET)
    chosen = {key for key, value in values.items() if value not in (None, FORGET, CONFLICT)}
    preferences = [{"kind": "forget", "key": key} if value is FORGET else {"kind": "prefer", "key": key, "value": value}
                   for key, value in values.items() if value not in (None, CONFLICT)]
    refused_doctors = [m.value[0] for clause in clauses for m, state in clause.found if m.key == "doctor" and state == DENY]
    if values["doctor"] is FORGET and refused_doctors:
        preferences.append({"kind": "prefer", "key": "not_doctor", "value": list(dict.fromkeys(refused_doctors))})

    who = []
    relation = wanted[-1] if wanted else "self" if myself or (me and not_them) else None
    if relation:
        who = [{"kind": "subject", "relation": relation}]
        # "It's for my mother" moves the request to her: the goal only, never the preferences.
        if (not goals and doing in OPEN_GOALS and relation != active["relation"]
                and not any(task["status"] not in memory_manager.FINISHED for one in memory["subjects"].values()
                            if one["relation"] == relation for task in one["tasks"])):
            goals = [doing]
    elif refs:
        word = refs[-1]
        who = [{"kind": "reference", "word": "they" if re.fullmatch(THEM, word) else "him" if word == "his" else
                "woh" if re.fullmatch(natural.spelling(WOH), word) else word}]
    elif not_them or not_me or (me and goals and active and active["relation"] != "self" and not POLITE.search(said)):
        lost = True
    # "Eye clinic tomorrow morning" asks for an appointment without saying so, unless some task is already open.
    if (not goals and memory and started and chosen & {"department", "doctor"} and chosen & {"day", "period", "after_local"}
            and all(task["status"] in memory_manager.FINISHED
                    for subject in memory["subjects"].values() for task in subject["tasks"])):
        goals = ["book"]
    if resumed and not goals:
        return who + [RESUME] + preferences
    if withdrawn and not goals and not preferences:
        return who + [WITHDRAW] + [INFO] * info
    out = who + [{"kind": "start", "goal": goal} for goal in goals] + preferences
    if (lost or (touched and not goals and not who and not preferences)) and not info and not (calm and not out):
        out.append(UNSETTLE)
    return out + [INFO] * info
