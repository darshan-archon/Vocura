"""Resolve booking preferences from the active hospital catalogue, never a patient assignment."""
import re

import natural
import spoken_time
import waitlist


ANY = re.compile(r"\b(?:earliest|soonest|first available|next available|any (?:dr|one)|whoever|koi bhi|jo bhi)\b"
                 r"|कोई भी|सबसे पहले|पहला खाली|जल्दी से जल्दी"
                 # the answer to our own "or whoever has the first free time?"; "जो पहले मिले थे" is a doctor met before
                 r"|\b(?:jo|jinka) (?:bhi )?(?:samay |time )?pehle (?:mil\w*|khali|free|ho\w*)\b(?! th)"
                 r"|(?:जो|जिनका) (?:भी )?(?:समय |टाइम )?पहले (?:मिल\S*|खाली|फ्री|फ़्री|हो\S*)(?= |$)(?! थ)")
SWITCH = re.compile(r"\b(?:(?:another|different|other|other available|dusra|dusre|doosra|doosre|aur) dr"
                    r"|change (?:the |my )?dr|switch (?:the |my )?dr|dr (?:badal\w*|change)|someone else|who else)\b"
                    r"|दूसर[ाे] (?:डॉ|डॉक्टर)|(?:डॉक्टर|डॉ) बदल|किसी और डॉक्टर")
MENU = re.compile(r"(?:please )?(?:which doctors|which drs|list doctors|show doctors|doctors|doctor options|"
                  r"kaun se doctor|कौन से डॉक्टर|डॉक्टर के नाम)(?: please)?")
EXTRA = set(natural.spelling("another different other change switch someone else who instead dusra dusre doosra doosre "
                             "aur badal do badlo koi bhi jo sabse pehle earliest whoever free first "
                             "दूसरा दूसरे कोई भी बदलें बदल दो सबसे पहले खाली किसी और "
                             "jinka samay mile milen mil jaye jaaye ho hon hain जो जिनका समय टाइम मिले मिलें मिल जाए जाएँ फ्री हो हों हैं").split())


def catalogue(db):
    return db.execute("""SELECT id,department,clinician,department_code,clinician_hi FROM clinics
        WHERE active AND source='hospital' ORDER BY his_doctor""").fetchall()


def names(row):
    for name in (row[2], row[4]):
        if name:
            value = re.sub(r"^(?:dr|डॉ|डॉक्टर)\.?\s+", "", natural.fold(name.lower()))
            yield value


def named(rows, text):
    """A full name takes precedence over a shared surname, never over a second distinct name."""
    found = []
    rest = text
    for row in rows:
        for name in names(row):
            if re.search(natural.whole(name), text):
                found.append(row)
                rest = re.sub(natural.whole(name), " ", rest)
                break
    return [row for row in rows if row in found or any(
        re.search(natural.whole(n), rest) for n in natural.surnames(row))]


def titled_matches(rows, words):
    """Require a title and the entire name or surname, never a substring."""
    title = re.fullmatch(r"(?:dr|डॉक्टर|डॉ) (.+)", natural.fold(words))
    if not title:
        return []
    return [row for row in rows if title[1] in (*names(row), *natural.surnames(row))]


def exact_preference(rows, words):
    """Allow a complete catalogue entry, never extract one from a longer sentence."""
    text = natural.fold(words)
    if text in {"any dr", "earliest", "koi bhi dr", "कोई भी डॉक्टर"}:
        return True
    return any(text == natural.fold(row[1].lower()) or
               any(text in {name, "dr " + name} for name in names(row)) for row in rows)


def plain(rows, words):
    """Only closed scheduling language plus literal catalogue names can bypass free speech screening."""
    text = natural.fold(words)
    if MENU.fullmatch(words):
        return True
    picked = named(rows, text)
    if not (picked or ANY.search(text) or SWITCH.search(text)):
        return False
    for row in picked:
        for name in names(row):
            text = re.sub(natural.whole(name), " ", text)
        for surname in natural.surnames(row):
            text = re.sub(natural.whole(surname), " ", text)
    return set(text.split()) <= natural.ROUTINE_VOCAB | EXTRA


def earliest(db, rows, day, period, want=None):
    """Whoever is free first; with "after 4" or "in the evening" (`want`), whoever is free first then."""
    want = want if want and want[1] != "at" else None
    for wanted in ((day, period), (None, period), (None, "any")):
        free = [(not spoken_time.meets(slots[0], want), slots[0], index) for index, row in enumerate(rows)
                for slots in [spoken_time.near(waitlist.choices(db, row[0], *wanted, limit=400 if want else 1), want, 1)] if slots]
        if free:
            return rows[min(free)[2]]
    return rows[0]


def listing(rows):
    return ", ".join(r[2] for r in rows[:-1]) + " or " + rows[-1][2] if len(rows) > 1 else rows[0][2]


MENU_HINT = "Say a name, first doctor, second doctor, or earliest."
POSITION = re.compile(
    r"(?:please )?(?:the )?(first|second|third|पहले|पहला|दूसरा|दूसरे|तीसरा|तीसरे|pehla|dusra|doosra)"
    r"(?: doctor| dr| one| option| डॉक्टर| विकल्प| वाला| वाले| wala| wale)?(?: please)?")
OPTION = re.compile(r"(?:please )?option (?:number )?(one|two|three|1|2|3)(?: please)?")
INDEX = {word: i for i, group in enumerate(("first पहले पहला pehla", "second दूसरा दूसरे dusra doosra",
                                           "third तीसरा तीसरे")) for word in group.split()}


def prompt(rows):
    hint = MENU_HINT if len(rows) >= 2 else "Say a name or say earliest."
    return f"Which doctor would you like in {rows[0][1]}: {listing(rows)}? {hint}"


def pending_menu(db, call):
    department = db.execute("""SELECT k.department FROM calls c JOIN clinics k ON k.id=c.clinic
        WHERE c.id=%s AND c.doctor_choice='doctor' AND c.offered IS NULL AND NOT c.identity_disputed
        AND NOT EXISTS (SELECT 1 FROM hospital_sessions s WHERE s.call_id=c.id AND s.stage<>'done')""",
        (call,)).fetchone()
    return [r for r in catalogue(db) if r[1] == department[0]] if department else []


def uncertain_ordinal(words):
    # Hindi ASR sometimes loses the initial consonant of an English ordinal.
    # A near match is grounds to repeat the roster, never to choose a doctor.
    return (position(words) is None and re.fullmatch(
        r"(?:प्लीज )?(?:[क-ह]?र्सस?्ट|[फह]स(?:्ट)?|सेक[ंन]ड|थरड) (?:वाल[ेा]|वाल एक) (?:डॉक्टर|doctor)(?: प्लीज)?",
        natural.spelling(words)) is not None)


def position(words):
    # Prefer the exact roster position only after the roster was read.
    # No automatic doctor selection outside the pending menu.
    # A repeated स in the local CTC transcript is only folded inside
    # this whole-utterance, roster-bound selection.
    normalized = natural.spelling(words).replace("फर्सस्ट", "फर्स्ट")
    # ASR may omit the halant. Require the doctor noun in this variant
    # so a bare fragment, date or qualification cannot choose a clinician.
    normalized = re.sub(r"^फर्सट(?= वाल[ाे] (?:डॉक्टर|doctor|dr)(?: |$))","फर्स्ट",normalized)
    # Numeric ordinals are accepted only with a doctor noun. A bare
    # number may be a day or time correction rather than a menu choice.
    ordinal=re.fullmatch(r"(?:the )?(1st|2nd|3rd)(?: वाले| वाला| wale| wala)? (?:doctor|dr|डॉक्टर)(?: please| प्लीज)?",normalized)
    if ordinal:
        return int(ordinal[1][0])-1
    spoken = re.fullmatch(
        r"(?:(?:प्लीज|please) )?(फर्स्ट|सेकंड|थर्ड|first|second|third|पहले|पहला|दूसरे|दूसरा|तीसरे|तीसरा)"
        r"(?: वाले| वाला| wale| wala)?(?:(?P<one> एक| ek)? (?:डॉक्टर|doctor|dr))?"
        r"(?: प्लीज| please)?", normalized)
    if spoken:
        index = {"फर्स्ट":0, "सेकंड":1, "थर्ड":2, **INDEX}[spoken[1]]
        # A quiet room replay produced “फ़र्स्ट वाले एक डॉक्टर”. Never
        # ignore a conflicting number, e.g. “second ... one doctor”.
        return None if spoken["one"] and index != 0 else index
    if option := OPTION.fullmatch(normalized):
        return {"one": 0, "1": 0, "two": 1, "2": 1, "three": 2, "3": 2}[option[1]]
    match = POSITION.fullmatch(words)
    return INDEX[match[1]] if match else None


def resolve(db, rows, words, clinic, state, day, period, *, availability=False, want=None):
    """Return a clinic and selection state. A pending state's clinic only scopes the list of choices."""
    text = natural.fold(words)
    current = next((r for r in rows if r[0] == clinic), None)
    doctors = named(rows, text)
    matches = doctors or natural.mentioned_clinics(rows, text)
    unknown = ((not SWITCH.search(text) and natural.unknown_doctor(text, doctors))
               or (not doctors and not SWITCH.search(text) and re.search(r"(?:डॉ|डॉक्टर)\s+([^\s]+)", text)
                   and any(w not in natural.ROUTINE_VOCAB | EXTRA for w in
                           re.findall(r"(?:डॉ|डॉक्टर)\s+([^\s]+)", text))))
    if len(doctors) > 1 and len({r[1] for r in doctors}) == 1 and not unknown:
        return doctors[0][0], "doctor"
    if unknown or len(doctors) > 1 or len({r[1] for r in matches}) > 1:
        return clinic, "department"
    if doctors and re.search(r"\b(?:not|except|nahi|nahin)\b|नहीं|नही", text):
        return doctors[0][0], "doctor"
    if doctors:
        # "eye appointment with Dr Rao" must not silently switch departments.
        rest = text
        for name in names(doctors[0]):
            rest = re.sub(natural.whole(name), " ", rest)
        for surname in natural.surnames(doctors[0]):
            rest = re.sub(natural.whole(surname), " ", rest)
        if any(r[1] != doctors[0][1] for r in natural.mentioned_clinics(rows, rest)):
            return clinic, "department"
        return doctors[0][0], "named"
    if not matches and natural.names_unknown_place(text) and not ANY.search(text):
        return clinic, "department"
    if not matches and (not current or state == "department" or (state is None and not availability)):
        return clinic, "department"
    group = matches or [r for r in rows if r[1] == current[1]]
    if SWITCH.search(text) or MENU.fullmatch(words):
        return group[0][0], "doctor"
    if ANY.search(text) or availability:
        return earliest(db, group, day, period, want)[0], "any"
    if matches:
        return group[0][0], "doctor" if len(group) > 1 else "named"
    if state == "any":
        return earliest(db, group, day, period, want)[0], "any"
    return clinic, state or "department"
