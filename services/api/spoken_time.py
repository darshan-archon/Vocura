"""Dates and clock times as callers say them: "on the 28th", "28 दिसंबर को", "at four", "चार बजे", "after half past three".

natural.when reads the day and the time of day for the whole system. Before this module it knew only weekdays, today and
tomorrow, so "Is Dr Kapoor free on the 30th of December?" and "tomorrow at 4 pm" were heard and then answered with the
first free time, as if the caller had not said it. Only what the caller's own words state is read here: nothing is guessed
from a bare number, a date of birth (it has a year, or says so) or a length of time ("after two days")."""
import re
import unicodedata
from datetime import date, time, timedelta

MONTHS = {name: number for number, names in enumerate([
    ("january", "jan", "जनवरी"), ("february", "feb", "फरवरी", "फ़रवरी"), ("march", "mar", "मार्च"),
    ("april", "apr", "अप्रैल", "अप्रेल"), ("may", "मई"), ("june", "jun", "जून"), ("july", "jul", "जुलाई"),
    ("august", "aug", "अगस्त"), ("september", "sep", "sept", "सितंबर", "सितम्बर"), ("october", "oct", "अक्टूबर"),
    ("november", "nov", "नवंबर", "नवम्बर"), ("december", "dec", "दिसंबर", "दिसम्बर")], start=1) for name in names}
L, R = r"(?<![\wऀ-ॿ])", r"(?![\wऀ-ॿ])"


def _fold(text):
    return unicodedata.normalize("NFD", text.casefold().replace("’", "'")).replace("़", "").replace("ँ", "ं")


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
FOLDED_NUMBERS = {_fold(w): n for w, n in NUMBER_WORDS.items()}


def number_word(token):
    """The value of a number said as a word, whatever the nukta or chandrabindu spelling; None for any other word."""
    return NUMBER_WORDS.get(token, FOLDED_NUMBERS.get(_fold(token)))


_MONTH = {_fold(name): number for name, number in MONTHS.items()}
_M = "|".join(sorted(_MONTH, key=len, reverse=True))
_DAY_MONTH = re.compile(rf"{L}(\d{{1,2}}) (?:of )?({_M}){R}(?: (\d{{2,4}}){R})?")
_MONTH_DAY = re.compile(rf"{L}({_M}) (?:the )?(\d{{1,2}}){R}(?: (\d{{4}}){R})?")
_SLASHED = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d/])")
_NOT_A_DATE = (r"(?! (?:one|ones|option|choice|slot|time|floor|visit|appointment|doctor|dr|person|patient|number|digit|digits|letter|call|try|attempt|question|"
               r"wala|wali|"
               r"वाला|वाली|मंजिल|manzil))")
# "the fourth" with nothing before it that asks for a day is a date only where a sentence can go on after a date
_GOES_ON = (r"(?= (?:of|at|in|is|was|are|will|would|and|or|if|around|before|after|between|by|for|with|morning|afternoon|evening|noon|then|instead|"
            r"also|too|works?|suits?|sounds?|should|could|can|may|please|to|i|he|she|we|they|ko|को|as|but|when|because|so)(?![\w\u0900-\u097f])|\s*$)")
_BARE = re.compile(rf"{L}(?:(?P<on>(?:on|for|by|from|till|until|about|after|before|is|and) )(?:the )?(?P<day>\d{{1,2}})(?:st|nd|rd|th){R}{_NOT_A_DATE}|"
                   rf"(?:the )?(?P<alone>\d{{1,2}})(?:st|nd|rd|th){R}{_GOES_ON})|"
                   rf"{L}(?P<hi>\d{{1,2}})(?:st|nd|rd|th)? (?:tareekh|tarikh|taareekh|taarikh|tarik|date|तारीख|तारिख|तारीक|डेट){R}|"
                   rf"(?<!\d )(?<!\d){L}(?P<ko>\d{{1,2}}) (?:ko|को){R}")
_ORDINALS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
             "sixteenth seventeenth eighteenth nineteenth twentieth").split()
_SPELLED = re.compile(rf"{L}(?:(twenty|thirty)[ -])?({'|'.join(sorted([*_ORDINALS, 'thirtieth'], key=len, reverse=True))}){R}")
_BIRTH = re.compile(r"\bborn\b|\bbirth|\bdob\b|\bjanm|\bpaida|जन्म|पैदा")
FAR = 270       # days: a date further off than this is one that has just gone by ("my visit on 3 December"), not a wish


def _spelled(m):
    value = 30 if m[2] == "thirtieth" else _ORDINALS.index(m[2]) + 1
    value += {"twenty": 20, "thirty": 30}.get(m[1], 0) if value < 10 else 0
    return f"{value}th" if m[1] or value > 3 else m[0]         # "the second" is far more often a choice than a date


def _dates(text):
    """The caller's words with spelled-out dates in figures ("twenty eighth of december" -> "28th of december")."""
    text = _SPELLED.sub(_spelled, " ".join(re.sub(r"[,.?!।;]", " ", _fold(text)).split()))
    if re.search(rf"{L}(?:{_M}|tareekh|tarikh|तारीख){R}", text):
        text = re.sub(rf"{L}(twenty|thirty)[ -](one|two|three|four|five|six|seven|eight|nine){R}",
                      lambda m: str(number_word(m[1]) + number_word(m[2])), text)
        text = " ".join(str(number_word(t)) if t not in _MONTH and (number_word(t) or 0) in range(1, 32)
                        and _near_month(i, tokens) else t for tokens in [text.split()] for i, t in enumerate(tokens))
    return text


def _near_month(i, tokens):
    around = tokens[max(0, i - 2):i + 3]
    return any(t in _MONTH or t in {"tareekh", "tarikh", "तारीख"} for t in around)


def _next(today, month, day):
    for year in (today.year, today.year + 1):
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if found >= today:
            return found if (found - today).days <= FAR else None
    return None


def calendar_day(text, today):
    """The date the caller names, or None. A date of birth is never one: it carries a year that is not this one."""
    if _BIRTH.search(_fold(text)):
        return None
    if iso := re.search(r"(?<!\d)\d{4}-\d\d-\d\d(?!\d)", text):
        try:
            day = date.fromisoformat(iso[0])
        except ValueError:
            return None
        return day if 0 <= (day - today).days <= FAR else None
    slashed = _SLASHED.search(text)
    if slashed:
        found = _next(today, int(slashed[2]), int(slashed[1])) if 1 <= int(slashed[2]) <= 12 else None
        return found if found and (not slashed[3] or int(slashed[3]) % 100 == found.year % 100) else None
    text = _dates(text)
    plain = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", text)
    for rx, day, month in ((_DAY_MONTH, 1, 2), (_MONTH_DAY, 2, 1)):
        m = rx.search(plain)
        if m:
            found = _next(today, _MONTH[m[month]], int(m[day]))
            year = m[3]
            if year and (len(year) == 4 or int(year) > 31) and found and int(year) % 100 != found.year % 100:
                return None
            return found
    if (days := _days_ahead(plain)) is not None:
        return today + timedelta(days=days) if days <= FAR else None
    for m in _BARE.finditer(text):
        day = int(m["day"] or m["alone"] or m["hi"] or m["ko"])
        if not 1 <= day <= 31 or m["alone"] and day <= 3:
            continue                            # "the 2nd" on its own picks the second of what was offered
        for ahead in range(3):
            month = (today.month - 1 + ahead) % 12 + 1
            try:
                found = date(today.year + (today.month - 1 + ahead) // 12, month, day)
            except ValueError:
                continue
            if found >= today:
                return found
    return None


# ------------------------------------------------------------------ clock times
_HOURS = {word: n for n, words in {
    1: "one ek एक", 2: "two do दो", 3: "three teen तीन", 4: "four char chaar चार", 5: "five paanch panch पांच पाच",
    6: "six chhe chhah che chah छह छः छे", 7: "seven saat सात", 8: "eight aath aat आठ", 9: "nine nau नौ", 10: "ten das दस",
    11: "eleven gyarah gyara ग्यारह", 12: "twelve barah bara बारह"}.items() for word in words.split()}
_H = r"(?:\d{1,2}|" + "|".join(sorted(map(_fold, _HOURS), key=len, reverse=True)) + ")"
_HOURS = {_fold(word): n for word, n in _HOURS.items()}
_BAJE = r"(?:baje|bajey|bje|बजे|बजेे|o'clock|oclock|o clock)"
_LENGTH = (rf"(?! ?(?:minutes?|mins?|hours?|days?|weeks?|months?|years?|rupees|people|patients|percent|visits?|times|kids|children|"
           rf"st|nd|rd|th|of|and a half|din|ghante|hafte|mahine|saal|दिन|घंटे|हफ्ते|महीने|साल|{_M}){R})(?![\d/])(?! \d{{3}})(?!(?: \d){{3}})")
_AFTER = r"after|past|later than|from|between|post"
_BEFORE = r"before|by|till|until|earlier than"
_AT = r"at|around|about|near"
_CLOCKS = [re.compile(p) for p in (
    rf"{L}(?:(?P<lead>{_AFTER}|{_BEFORE}|{_AT}) )?(?P<h>{_H})(?:[:. ](?P<m>[0-5]\d))? ?(?P<ap>[ap])\.? ?m\b",
    rf"{L}(?:(?P<lead>{_AFTER}|{_BEFORE}|{_AT}) )?(?P<h>{_H})(?:[:. ](?P<m>[0-5]\d))? ?{_BAJE}{R}(?P<tail> (?:ke baad|के बाद|se pehle|se pahle|से पहले|tak|तक))?",
    rf"{L}(?P<lead>{_AFTER}|{_BEFORE}|{_AT}) (?P<h>{_H})(?:[: ](?P<m>[0-5]\d))?{R}{_LENGTH}",
    rf"{L}(?P<h>\d{{1,2}}):(?P<m>[0-5]\d){R}(?P<tail> (?:ke baad|के बाद|se pehle|se pahle|से पहले|tak|तक))?",
    rf"{L}(?P<h>\d{{1,2}})(?:[: ](?P<m>[0-5]\d))? (?:in the |on )?(?=(?:morning|evening|afternoon){R})",
)]
_PARTS = [(re.compile(rf"{L}half past ({_H}){R}"), 0, 30), (re.compile(rf"{L}quarter past ({_H}){R}"), 0, 15),
          (re.compile(rf"{L}quarter to ({_H}){R}"), -1, 45),
          (re.compile(rf"{L}(?:sadhe|saadhe|sade|साढे) ({_H}){R}"), 0, 30), (re.compile(rf"{L}(?:sava|sawa|सवा) ({_H}){R}"), 0, 15),
          (re.compile(rf"{L}(?:paune|pone|पौने) ({_H}){R}"), -1, 45)]


def _hour(token):
    return int(token) if token.isdigit() else _HOURS[token]


# Many recognizers emit both parts as words ("ten thirty"). Treat the pair
# as a clock only in a time context or on its own, never inside a long number.
_MINUTE_WORDS = {name: m for m, names in (
    (15, "fifteen pandrah पंद्रह पन्द्रह"), (30, "thirty tees तीस"), (45, "forty-five paintalis पैंतालीस")
) for name in names.split()}
_WORD_CLOCK = re.compile(rf"{L}({_H}) ({'|'.join(_MINUTE_WORDS)}){R}{_LENGTH}")
_TIME_CUE = re.compile(r"\b(?:at|by|around|after|before|past|from|am|pm|appointment|slot|time|book|confirm|morning|afternoon|"
                       r"evening|tomorrow|today|baje|kal|subah|shaam)\b|बजे|समय|कल|सुबह|शाम|अपॉइंटमेंट")
_REVISE = re.compile(r"(?:\b(?:actually|instead make it|make that|sorry|i mean|rather|nahi|nahin|mera matlab)\b|नहीं|बल्कि|मेरा मतलब)")


def _as_clock(match):
    raw = match.string
    before, after = raw[:match.start()], raw[match.end():]
    if not 1 <= _hour(match[1]) <= 12 or re.search(r"\d\s*$", before) or re.match(r"\s*\d", after):
        return match[0]
    if (before.strip() or after.strip(" .")) and not _TIME_CUE.search(raw):
        return match[0]
    return f"{_hour(match[1])}:{_MINUTE_WORDS[match[2]]:02}"


def _clock_text(text):
    text = " ".join(re.sub(r"[,?!।;]", " ", _fold(text)).split())
    text = re.sub(rf"{L}(?:dedh|डेढ) (?={_BAJE})", "1:30 ", text)
    text = re.sub(rf"{L}(?:dhai|dhaai|ढाई) (?={_BAJE})", "2:30 ", text)
    text = re.sub(r"(?<![\d.])(\d{1,2})\.([0-5]\d)(?![\d.])", r"\1:\2", text)
    text = _WORD_CLOCK.sub(_as_clock, text.replace("forty five", "forty-five"))
    for rx, shift, minutes in _PARTS:
        text = rx.sub(lambda m, shift=shift, minutes=minutes: f"at {(_hour(m[1]) + shift - 1) % 12 + 1}:{minutes}", text)
    text = re.sub(rf"({_AFTER}|{_BEFORE}|{_AT}) at (?=\d)", r"\1 ", text)
    return re.sub(rf"{L}(?:at |around |by )?(?:12 )?(?:noon|midday){R}", "at 12 pm", text)


def clock(text):
    """(time, "at" | "after" | "before") the caller names, or None. Hours without am or pm are the ones a clinic keeps:
    eight to eleven is the morning, twelve to seven the afternoon, unless the caller says otherwise."""
    text = _clock_text(text)
    # Prefer a spoken self-correction only when it contains another clock.
    # A trailing "sorry" on its own cannot invalidate the first time.
    for revision in reversed(list(_REVISE.finditer(text))):
        tail = text[revision.end():]
        if any(rx.search(tail) for rx in _CLOCKS):
            text = tail
            break
    for rx in _CLOCKS:
        for m in rx.finditer(text):
            groups = m.groupdict()
            hour, minute = _hour(m["h"]), int(groups.get("m") or 0)
            if not 1 <= hour <= 23:
                continue
            half = groups.get("ap")
            if hour < 13:
                if not half:
                    half = ("a" if re.search(r"\bmorning\b|\bsubah\b|सुबह", text) else
                            "p" if re.search(r"\b(?:afternoon|evening|night|shaam|sham|dopahar|raat)\b|शाम|दोपहर|रात", text) else
                            "a" if 8 <= hour <= 11 else "p")
                hour = hour % 12 + (12 if half == "p" else 0)
            lead, tail = groups.get("lead") or "", groups.get("tail") or ""
            how = ("after" if re.fullmatch(_AFTER, lead) or "baad" in tail or "बाद" in tail or re.match(r" (?:or later|onwards?)\b", text[m.end():]) else
                   "before" if re.fullmatch(_BEFORE, lead) or tail.strip() and "baad" not in tail and "बाद" not in tail else "at")
            return time(hour, minute), how
    return None


def single_clock(text):
    """Check for one distinct clock span, accounting for overlapping formats."""
    raw = _clock_text(text)
    spans = sorted(m.span() for rx in _CLOCKS for m in rx.finditer(raw))
    if not spans:
        return False
    end = spans[0][1]
    for start, stop in spans[1:]:
        if start >= end:
            return False
        end = max(end, stop)
    return True


def period(want):
    """The half of the day a clock time settles; None when it leaves both open ("after 11", "before 3 pm")."""
    if not want:
        return None
    at, how = want
    if how == "at":
        return "morning" if at.hour < 12 else "afternoon"
    return "afternoon" if how == "after" and at.hour >= 12 else "morning" if how == "before" and at <= time(12) else None


def strip(text):
    """`text` without its dates and clock times, for telling what else was said."""
    if calendar_day(text, date.today()):
        text = re.sub(r"(\d)(?:st|nd|rd|th)(?= (?:of )?(?:" + _M + "))", r"\1", _dates(text))
        text = re.sub(r"((?:" + _M + r") (?:the )?\d{1,2})(?:st|nd|rd|th)\b", r"\1", text)
        for rx in (_DAY_MONTH, _MONTH_DAY, _BARE):
            text = rx.sub(" ", text)
    if clock(text):
        text = _clock_text(text)
        for rx in _CLOCKS:
            text = rx.sub(" ", text)
    return unicodedata.normalize("NFC", " ".join(text.split()))


_AROUND = frozenset("""it's it its is was on the my her his of date day yes ji sir madam mam and i'm um uh in ko hai ki ka meri mera
tareekh tarikh birth born birthday janm जन्म जन्मतिथि जी है को की का मेरी मेरा उनकी उनका तारीख हां हाँ""".split())


def only_a_date(text):
    """"4 April" and nothing else: while a date of birth is being asked it is the start of that, not the day of a visit."""
    plain = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", _dates(text))
    m = _DAY_MONTH.search(plain) or _MONTH_DAY.search(plain)
    return bool(m and not m[3]) and all(w in _AROUND for w in (plain[:m.start()] + " " + plain[m.end():]).split())


# Words that can stand around a time without adding anything to it. A digit, a name or a symptom is never one of them.
_BESIDE_A_TIME = frozenset(map(_fold, """i i'd i'll we we'd like want need would prefer can could take have book choose pick please yes ok okay
the a an at on for by around about is it's its it that this one slot time appointment works fine good best better me us my then and
monday tuesday wednesday thursday friday saturday sunday today tomorrow morning afternoon evening noon
mujhe hume chahiye ka ki ko ke wala din aaj kal subah dopahar shaam baje theek thik hai rahega chalega ji haan
somvar mangalvar budhvar guruvar shukravar shanivar ravivar
सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार आज कल सुबह दोपहर शाम को का की के बजे समय दिन मुझे हमें चाहिए वाला है ठीक रहेगा
चलेगा जी हाँ हां कर दीजिए दो बुक स्लॉट अपॉइंटमेंट""".split()))


def names_a_visit(text, today):
    """"Tuesday 29 December at 11:30 AM", "11:30 please": a time for a visit and nothing else, as a time tapped on the page
    is. Its figures are never a phone number, a date of birth, a code or a name, whichever question is open."""
    if "?" in text or not clock(text) or _BIRTH.search(_fold(text)) or outside_booking_window(text, today):
        return False
    return all(w in _BESIDE_A_TIME for w in re.findall(r"[^\s,.!।;]+", _fold(strip(text))))


# ------------------------------------------------------------------ the time wanted, kept with the call
def note(want):
    return f"{want[1]} {want[0]:%H:%M}" if want else None


def read_note(kept):
    if not kept:
        return None
    how, _, at = kept.partition(" ")
    return time.fromisoformat(at), how


def _apart(slot, at):
    return abs((slot.hour * 60 + slot.minute) - (at.hour * 60 + at.minute))


def near(slots, want, limit=3):
    """The free times to offer someone who named a clock time: that time or the nearest to it, on the first day that has
    one. `slots` are in order; they come back unchanged when nothing on them fits."""
    if not want or not slots:
        return slots[:limit]
    at, how = want
    fit = slots if how == "at" else [s for s in slots if (s.time() >= at if how == "after" else s.time() <= at)]
    if not fit:
        return slots[:limit]
    day = next((s.date() for s in fit if _apart(s, at) <= 60), fit[0].date()) if how == "at" else fit[0].date()
    today = [s for s in fit if s.date() == day]
    return (sorted(today, key=lambda s: (_apart(s, at), s)) if how == "at" else today)[:limit]


def close(slots, want, minutes=90):
    return any(_apart(s, want[0]) <= minutes for s in slots)


FROM_EVENING = time(16)


def meets(slot, want):
    return not want or (slot.time() >= want[0] if want[1] == "after" else slot.time() <= want[0] if want[1] == "before" else True)


def missed(slot, want):
    """A caller who named a time and is offered another is told so first."""
    if not meets(slot, want):
        return f"There is no free time {want[1]} {want[0]:%I:%M %p} that day. "
    return f"{want[0]:%I:%M %p} is not free. " if want and want[1] == "at" and slot.time() != want[0] else ""


BOOKING_DAYS = 21
_LATER = re.compile(
    r"\b(?:next year|agle saal|agale saal|अगले साल|अगले वर्ष|अगले साल में)\b|"
    r"(?:in|after) (?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d+) (?:months?|years?)\b|"
    r"(?:a|one|two|three|six|ek|do|एक|दो|\d+) (?:months?|years?|saal|mahine|साल|महीने) (?:later|from now|baad|बाद)")
_OFFSET = re.compile(
    rf"{L}(?:(in|after) )?(\d+|[a-zऀ-ॿ]+) (days?|weeks?|din|hafte|दिन|हफ्ते){R}(?: (later|from now|baad|बाद){R})?")


def _days_ahead(plain):
    for m in _OFFSET.finditer(plain):
        if not m[1] and not m[4]:
            continue
        token = m[2]
        count = int(token[:5]) if token.isdecimal() else number_word(token)
        if count is None:
            count = {"a":1, "ek":1, "do":2, "teen":3, "chaar":4, "char":4}.get(token)
        if count is not None:
            return count * (7 if m[3].startswith(("week", "haft", "हफ्त")) else 1)
    return None


def outside_booking_window(text, today):
    """Only for scheduling. Never interpret identity details as a requested visit."""
    raw = _fold(text)
    if _BIRTH.search(raw):
        return False
    plain = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", _dates(text))
    if match := re.search(r"(?<!\d)(\d{4})-(\d\d)-(\d\d)(?!\d)", plain):
        try:
            day = date.fromisoformat(match[0])
        except ValueError:
            return True
        return not 0 <= (day - today).days <= BOOKING_DAYS
    if match := _SLASHED.search(plain) or _DAY_MONTH.search(plain) or _MONTH_DAY.search(plain):
        day = calendar_day(text, today)
        return (not day or (day - today).days > BOOKING_DAYS
                or bool(match[3] and len(match[3]) == 4 and day.year != int(match[3])))
    if _LATER.search(plain):
        return True
    if re.search(r"(?:\bin |\bfor |\byear |सन )20\d\d(?!\d)", plain):
        # Ask for a specific date even when the bare year starts inside the window.
        return True
    if (days := _days_ahead(plain)) is not None:
        return days > BOOKING_DAYS
    day = calendar_day(text, today)
    return bool(day and (day - today).days > BOOKING_DAYS)
