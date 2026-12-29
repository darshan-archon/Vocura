"""Use volunteered details in the current hospital session. A draft is never identity proof."""
import re
from datetime import date

import hospital_desk as desk
import natural
import on_behalf
import recognition
from speech_rules import surface

STAGES = {"phone", "confirm_phone", "dob", "name", "new_dob", "confirm_name"}
NEW = re.compile(r"\b(?:first (?:time (?:here|visiting)|visit|appointment here)|new (?:patient|here)|"
                 r"register me|not registered|naya patient|nayi patient|pehli baar)\b|पहली बार|नया मरीज़?|नई मरीज़?")
INTRO = re.compile(r"(?:^|[ ,])(?:my (?:full )?name is|i am|i'm|this is(?! my)|name is|mera naam|मेरा नाम)\s+", re.I)
BREAK = re.compile(r"[,;!?।]|\.(?:\s|$)|\s+(?:and|aur|और|hai|है|my|i|dob|born|mobile|phone|here|"
                   r"first|new|calling|book|can|need|want|date of birth|number|from|for|please|\d+)(?:\s|$)", re.I)
BIRTH = re.compile(r"\b(?:dob|born|birth|birthday|janam|janm)\b|जन्म")
DATE = re.compile(r"(?<!\d)(?:\d{1,2}(?:st|nd|rd|th)?(?:\s+of)?[ ./-]+(?:\d\d?|"
                  + "|".join(map(re.escape, desk.MONTHS)) + r")[, ./-]+(?:19|20)\d\d|\d{8})(?!\d)", re.I)
CORRECT_YEAR = re.compile(r"(?:(?:no|actually|it's|it is|year|sorry|nahi|नहीं|साल) )*((?:19|20)\d\d)(?: not \d{4})?")
REVIEW = "Is that correct?"
REPAIR = "Which detail should I change?"
BOTH = "What's your mobile number and date of birth?"
NAME_BIRTH = "What's your full name and date of birth?"
SWITCH = re.compile(r"(?:(?:no|actually|sorry|instead|wait|nahi|नहीं|असल में) )*"
                    r"(?:(?:it'?s|it is|this is|this appointment is|this one is|book it|book this) )?"
                    r"for (?:my |our |a )?(?:[a-z]+(?: in law)?|someone else|another patient)(?: instead)?"
                    r"|(?:ye |यह )?(?:meri?|mere|मेरी|मेरे) [^\s]+ (?:ke liye|के लिए)(?: hai| है)?")


def switch_patient(db, turn):
    """A new patient invalidates the old draft, code and offer, never the day or doctor."""
    text = surface(turn.text)
    if not SWITCH.fullmatch(text) or on_behalf.spoken(text) in (None, "self"):
        return None
    call = turn.call_id
    row = db.execute("""SELECT h.stage,h.draft_kind FROM hospital_sessions h JOIN calls c ON c.id=h.call_id
        WHERE h.call_id=%s AND h.purpose='book' AND h.stage NOT IN ('failed','whose')
        AND h.edit_patient IS NULL AND NOT c.paused AND NOT c.identity_disputed AND c.next_visit IS NULL
        AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.call_id=c.id)""", (call,)).fetchone()
    if not row or (row[0] == "phone" and not row[1]):
        return None
    db.execute("""UPDATE calls SET offered=NULL,slot_choices=NULL,offer_expires_at=NULL,
        his_patient=NULL,standing='{}',relations='{}' WHERE id=%s""", (call,))
    db.execute("DELETE FROM call_accounts WHERE call_id=%s", (call,))
    desk.begin(db, call, "book", text)
    desk.save(db, call, last_phone=None, intro=None, recognition="blocked")
    return desk.ASK_PHONE


def details(text, stage=None):
    """Extract only unambiguous fields. A visit date never doubles as a birthday."""
    raw = text.strip().casefold().replace("’", "'")
    phone, _ = desk.number_in(DATE.sub(" birthdate ", raw))
    dates = DATE.findall(raw)
    born = None
    if len(dates) == 1 and (BIRTH.search(raw) or not desk.VISIT_WORDS.search(raw)
                            or NEW.search(raw) and len(dates[0]) > 8):
        born = desk.date_of_birth(dates[0])
        if born and not BIRTH.search(raw) and (date.today() - born).days < 366 and stage not in {"new_dob", "dob"}:
            born = None
    name = None
    introductions = list(INTRO.finditer(raw))
    if len(introductions) == 1 and on_behalf.spoken(text) in (None, "self"):
        name = desk.full_name(BREAK.split(raw[introductions[0].end():], 1)[0])
    elif stage in {"name", "confirm_name"} or (stage and (dates or phone)):
        part = BREAK.split(raw, 1)[0].strip()
        if part and not re.search(r"\b(?:change|actually|born|the|wrong|need|dob|first|new|for|my|please|can|is|from|i)\b", part):
            name = desk.full_name(part)
    if name and (len(name.split()) < 2 or re.search(r"\b(?:not|first|new|here|today|looking|a|an|having|feeling|from)\b", name, re.I)):
        name = None
    return phone, name, born


def active(db, call):
    return db.execute("SELECT draft_kind FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()[0]


def booking_request(text):
    """A concrete booking plus registration details can look like a question about registration.
    Remove dates of birth and phones before resolving the doctor and schedule.
    """
    raw = surface(text)
    if (not NEW.search(raw) or not re.search(r"\b(?:book|need|want|see|chahiye)\b|चाहिए|बुक", raw)
            or re.search(r"\b(?:how|where|what|why|don't|not|cancel|move|change|can i|if|fees?|cost|or)\b", raw)
            or on_behalf.spoken(raw) not in (None, "self") or recognition.LABEL.search(raw)):
        return None
    if not any(details(text)):
        return None
    # Match the booking clause only. "Priya Shah" must not select Dr Neha Shah.
    clause = re.search(r"\b(?:book|need|want|see)\b.*", raw)
    if not clause:
        return None
    words = re.split(r"\s+(?:my name|my number|mobile|my phone|my date|born|dob|i'm|i am|new patient)\b", clause[0])[0]
    return re.sub(r"\b\d{7,}\b", "", DATE.sub("", words)).strip()


def prompt(db, call, kind, phone, name, born):
    if not phone:
        stage, line = "phone", BOTH if name and not born else desk.ASK_PHONE
    elif not born:
        stage, line = "new_dob" if kind == "new" else "dob", NAME_BIRTH if kind == "new" and not name else desk.ASK_DOB
    elif kind == "new" and not name:
        stage, line = "name", desk.ASK_NAME
    else:
        stage = "confirm_name" if kind == "new" else "confirm_phone"
        prefix = f"{name}, born" if name else "Born"
        line = f"{prefix} {born.day} {born:%B %Y}, mobile ending in {desk.spaced(phone[-4:])}. {REVIEW}"
    desk.save(db, call, draft_kind=kind, stage=stage, phone=phone, name=name, born=born,
              born_part=None, failures=0, recognition=None)
    return line


def department_first(text):
    """Keep volunteered registration details and requests for the previous doctor on their own paths."""
    import doctor_choice
    raw = surface(text)
    return not (recognition.LABEL.search(raw) or recognition.RETURNING.search(raw)
                or NEW.search(raw) or doctor_choice.PREVIOUS.search(natural.fold(raw))
                or any(details(text)) or desk.number_in(raw)[0])


def start(db, turn, language, handoff):
    """Only after the normal decision path has actually requested identity."""
    call = turn.call_id
    row = db.execute("""SELECT h.purpose,h.request,c.line_number FROM hospital_sessions h
        JOIN calls c ON c.id=h.call_id WHERE h.call_id=%s AND h.stage='phone' AND h.phone IS NULL
        AND h.edit_patient IS NULL AND h.other_than IS NULL AND h.patient IS NULL AND c.his_patient IS NULL
        AND NOT c.paused AND NOT c.identity_disputed AND c.next_visit IS NULL""", (call,)).fetchone()
    if not row:
        return None
    purpose, request, line = row
    raw = surface(turn.text)
    phone, name, born = details(turn.text)
    new = purpose == "book" and NEW.search(raw) and not re.search(r"\b(?:not (?:a )?new|not my first)\b", raw)
    if new and on_behalf.spoken(raw) in (None, "self") and (name or born or phone or line):
        return prompt(db, call, "new", phone or line, name, born)
    if phone and born and not recognition.LABEL.search(raw):
        return prompt(db, call, "match", phone, None, born)
    try:
        return recognition.begin(db, turn, purpose, request, language, handoff)
    except recognition.FAILED:
        return handoff(db, call, "Hospital records unavailable")


def continue_details(db, turn, words, language, handoff):
    """Intercept compound answers before the one-field dialogue asks for the same information."""
    call = turn.call_id
    raw = surface(turn.text)
    row = desk.session(db, call)
    if not row or row[0] not in STAGES:
        return None
    stage, purpose, phone = row[:3]
    kind = active(db, call)
    if "?" in turn.text or desk.purpose_of(words) not in (None, "book") or on_behalf.spoken(raw) not in (None, "self"):
        return None
    if kind:
        if not (desk.answer_words(words) or any(draft_details(turn.text, row)) or desk.readback_yes(stage, words)
                or CORRECT_YEAR.fullmatch(raw) or stage in ("new_dob", "dob") and desk.date_of_birth(words)):
            return None
        return desk.turn(db, turn, words, language, handoff)
    if stage == "dob" and purpose == "book" and phone:
        try:
            return recognition.correct_mobile(db, turn, phone, language, handoff)
        except recognition.FAILED:
            return handoff(db, call, "Hospital records unavailable")
    if stage == "phone" and phone and len(phone) == 7 and (desk.agreed(words) or recognition.LABEL.search(raw)):
        try:
            return recognition.reply(db, turn, words, language, handoff, purpose, phone)
        except recognition.FAILED:
            return handoff(db, call, "Hospital records unavailable")
    if stage not in ("phone", "confirm_phone") or (stage == "phone" and phone):
        return None
    if stage == "phone" and (recognition.patient_id(raw) or recognition.FORGOT.search(raw)
                             or recognition.RETURNING.search(raw) or recognition.HAS_ID.fullmatch(raw) or
                             re.fullmatch(r"[\d ]{7,13}", raw) and len(raw.replace(" ", "")) == 7):
        try:
            return recognition.reply(db, turn, words, language, handoff, purpose, phone)
        except recognition.FAILED:
            return handoff(db, call, "Hospital records unavailable")
    number, name, born = details(turn.text, stage)
    if not (born or name and number or NEW.search(raw)):
        return None
    eligible = db.execute("""SELECT h.request,c.line_number FROM hospital_sessions h JOIN calls c ON c.id=h.call_id
        WHERE h.call_id=%s AND h.edit_patient IS NULL AND h.other_than IS NULL AND c.next_visit IS NULL
        AND NOT c.identity_disputed AND NOT c.paused AND c.his_patient IS NULL
        AND (h.recognition IS NULL OR h.recognition IN ('ask','mobile'))""",
        (call,)).fetchone()
    if not eligible:
        return None
    new = purpose == "book" and (NEW.search(raw) or NEW.search(eligible[0] or ""))
    if new and stage == "phone" and not (number or name or born or eligible[1]) and desk.NEW_REQUEST.fullmatch(raw):
        return "I can help you register. " + prompt(db, call, "new", None, None, None)
    if new and (number or name or born or eligible[1]):
        return prompt(db, call, "new", number or phone or eligible[1], name, born)
    if born and (number or phone):
        return prompt(db, call, "match", number or phone, None, born)
    return None


def draft_details(text, row):
    # After asking for name and DOB together, accept a bare name first.
    # Once the name is known, only an explicit correction may replace it.
    stage = "name" if row[0] == "new_dob" and not row[5] else row[0]
    phone, name, born = details(text, stage)
    if name and (desk.NEW_REQUEST.fullmatch(surface(text)) or
                 re.search(r"\b(?:repeat|again|wait|minute|moment|appointment|birth|time|doctor|tomorrow|yes|no)\b",
                           name, re.I)):
        name = None
    return phone, name, born


def answer(db, turn, words, language, handoff, row):
    call = turn.call_id
    stage, purpose, phone, _, _, name, born, _, failures = row[:9]
    kind = active(db, call)
    raw = surface(turn.text)
    if stage in ("confirm_name", "confirm_phone") and desk.confirms_identity(stage, words):
        last = db.execute("""SELECT reply FROM turns WHERE call_id=%s
            AND NOT coalesce((dialogue->>'late')::boolean,false) ORDER BY at DESC LIMIT 1""", (call,)).fetchone()
        if (not last or not last[0].endswith(REVIEW) or turn.interrupted or turn.late
                or not phone or not born or (kind == "new" and not name)):
            return prompt(db, call, kind, phone, name, born)
        # No registration or lookup until the patient reviews all the supplied fields.
        desk.save(db, call, draft_kind=None, born=None)
        question = desk.look_up(db, call, phone, purpose, handoff)
        current = desk.session(db, call)
        if current[0] != "dob":
            return question
        if kind == "match":
            return desk.converse(db, turn, born.strftime("%d %B %Y").lower(), language, handoff, current)
        matches = desk.who_is_it(db, call, phone, born, current[3] or [])
        if matches is desk.LOCKED or matches or desk.match_name(natural.fold(name), current[3] or []):
            desk.save(db, call, stage="failed", born=None)
            return handoff(db, call, "Existing registration needs verification")
        return desk.registered(db, turn, language, handoff, purpose, phone, name, born, words)
    if desk.NO.fullmatch(words):
        return desk.clarify(db, call, failures, handoff, REPAIR)
    number, corrected, day = draft_details(turn.text, row)
    if kind == "match":
        corrected = None
    if not day and stage in ("dob", "new_dob") and not number:
        day, question = desk.birth_date(db, call, words)
        if question:
            return question
    if not day and born and (year := CORRECT_YEAR.fullmatch(raw)):
        try:
            day = born.replace(year=int(year[1]))
            if day > date.today() or day.year < 1900:
                day = None
        except ValueError:
            day = None
    if number or corrected or day:
        return prompt(db, call, kind, number or phone, corrected or name, day or born)
    return desk.clarify(db, call, failures, handoff, desk.REASK[stage])
