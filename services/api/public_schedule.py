"""Read-only conversations about doctors and opening slots.

Schedule reads never update a draft. Only an explicit booking request can
pass a preference to verification. No patient lookup, offer or booking consent.
An answer is built from current public hospital rows. The only persisted
references are the bounded public selection, day and period in turns.dialogue.
"""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import dialogue_state as state
import doctor_choice
import hospital_desk
import hospital_link
import natural
import spoken_time
import waitlist
from returning import spoken
from speech_rules import surface


STALE = "I can't verify the hospital schedule right now. You can ask staff or try again later."
WHICH = "Which doctor or department would you like me to check?"
NO_MATCH = "I couldn't match that doctor in the current directory. Which department should I look in?"
CLARIFY = "Which single day and time of day should I check?"
NOT_HELD = "Nothing is reserved."
NO_TIME = "I don't see an opening for that time. Would you like to check another day?"
TIMING = re.compile(r"\b(?:available|availability|free|openings?|slots?|schedule|timings?|times|earlier|earliest|later)\b|"
                    r"खाली|उपलब्ध|समय|खुला|\b(?:khali|khaali|samay)\b")
QUESTION = re.compile(r"\b(?:what|which|who|how|when|would|can|could|do|does|are|is|if|check|show|tell|"
                      r"list|any|anything|kya|kab|kaun|batao|available)\b|कब|क्या|कौन|बताइ|दिखाइ")
PROVIDER = re.compile(r"\b(?:dr|doctors?|consultants?|specialists?|departments?|clinics?|dermatologists?|"
                      r"paediatricians?|ophthalmologists?)\b|डॉक्टर|डॉ |विभाग")
REFERENCE = re.compile(r"\b(?:same|that|this|those|these|another|other|he|she|him|her|they|them|there|"
                       r"first|second|third|one|instead|earlier|later|next|then|uska|unka|wahi)\b|वही|वहाँ|उनका")
APPLY = re.compile(r"\b(?:book|reserve|confirm|cancel|change|reschedule|move|register|submit|take|choose|"
                   r"switch|lookup|my booking|my appointment)\b|बुक|रद्द|कन्फर्म")
EXCLUDE = re.compile(r"\b(?:no|not|don't|without|except|instead of|nahi|nahin|mat|never|after|before|"
                     r"price|cost|fee|parking|visiting|pharmacy|insurance|results?|report|number)\b|नहीं|मत")
PART = re.compile(r"\b(?:morning|afternoon|evening|subah|dopahar|shaam|noon)\b|सुबह|दोपहर|शाम")
DAY = re.compile(r"\b(?:(?:next )?(?:" + "|".join(natural.WEEKDAYS)
                 + r")|today|tomorrow|aaj|kal|parson)\b|आज|कल|परसों")
ORDINAL = re.compile(r"\b(first|second|third|pehla|dusra|doosra|(?:pehle|pahle|dusre|doosre) (?:wale|wala))\b|पहला|दूसरा|तीसरा|(?:पहले|दूसरे) (?:वाले|वाला)")
# Remediation 21 Dec: "pehle wale doctor" after a list is the first listed doctor.
ORDER = {"first": 0, "pehla": 0, "pehle": 0, "pahle": 0, "पहला": 0, "पहले": 0,
         "second": 1, "dusra": 1, "doosra": 1, "dusre": 1, "doosre": 1, "दूसरा": 1, "दूसरे": 1, "third": 2, "तीसरा": 2}
# Only a complete vocabulary can take the short route. Unknown language
# requires the normal clinical classifier. No arbitrary syllables or digits.
ADMIN = frozenset("""
a an and are any anything afternoon available availability about at around also
can check could clinic clinics doctor doctors dr department departments do does day
earlier early evening earliest first for free friday from get have has he her him
his how i if in instead is it just later list last may me monday morning next of on
one open opening openings or please saturday same schedule second see she show
slot slots specialist specialists sunday tell that the their them then there these
they third this those thursday time times timing timings to today tomorrow tuesday
us we wednesday week what when which who with would you your
pehle batao doctor ko kaun se kya kab milenge milte hai hain hote hota available
subah dopahar shaam kal aaj khali khaali samay unka
क्या आज कल खाली उपलब्ध हैं है डॉक्टर डॉ कौन से कब को समय सुबह शाम दोपहर में का के लिए और वही
unme inme unmein inmein unmse wale wala waale waala उनमें इनमें वाले वाला
""".split())
SPECIALTIES = {
    "dermatologist": "skin", "dermatologists": "skin", "ophthalmologist": "eye",
    "ophthalmologists": "eye", "paediatricians": "child", "paediatrician": "child",
}
ZONE = ZoneInfo("Asia/Kolkata")


def current(db):
    return bool(db.execute("""SELECT EXISTS (SELECT 1 FROM hospital_link WHERE enabled AND problem IS NULL
        AND synced_at > clock_timestamp()-interval '30 seconds'
        AND full_sync_at > clock_timestamp()-interval '10 minutes')""").fetchone()[0])


def scope(db, call):
    """Don't silently reuse a clinician from an old booking, a reset or another call."""
    rows = state.recent(db, call)
    for n, row in enumerate(rows[:6]):
        if row.get("mode") in {"reset", "workflow", "permission"} or not row.get("mode"):
            break
        if row.get("enquiry"):
            return row["enquiry"], n == 0
    return {}, False


def safe_vocabulary(raw, rows):
    residue = natural.fold(raw)
    for row in rows:
        for name in (*doctor_choice.names(row), *natural.surnames(row), natural.fold(row[1].lower())):
            residue = re.sub(natural.whole(name), " ", residue)
    return set(residue.split()) <= (ADMIN | SPECIALTIES.keys() | natural.SCHEDULE.keys() | {"eye", "skin"})


def write_focus(rows, day, period, topic):
    state.aside(topic, mode="public", author="directory")
    state.record(enquiry={"clinics": [row[0] for row in rows], "kind": topic,
                          "day": day.isoformat() if day else None, "period": period},
                 expects="schedule_detail")


MISSING_CHOICE = "I didn't list that option. Which doctor or department should I check?"


def missing_choice():
    state.aside("schedule", mode="clarify")
    state.record(expects="select_provider")
    return MISSING_CHOICE


def clarify(text=WHICH):
    state.aside("schedule", mode="clarify")
    state.record(expects="schedule_detail")
    return text


def openings(db, clinic, day, period, limit=1):
    """The hospital divides days at noon. An evening request starts at 4 pm."""
    if period != "evening":
        return waitlist.choices(db, clinic, day, period, limit=limit)
    slots = waitlist.choices(db, clinic, day, "afternoon", limit=400)
    return [slot for slot in slots if slot.time() >= spoken_time.FROM_EVENING][:limit]


def booking_preview(db, call):
    """Read the first matching opening while asking for identity. Never hold it or prompt for consent."""
    row = db.execute("""SELECT k.id,k.clinician,k.department,c.preferred_date,c.period,c.wanted_time
        FROM calls c JOIN clinics k ON k.id=c.clinic JOIN hospital_sessions h ON h.call_id=c.id
        WHERE c.id=%s AND c.doctor_choice IN ('named','any') AND k.active AND k.source='hospital'
        AND h.purpose='book' AND h.stage IN ('phone','dob','new_dob','name','code')
        AND c.his_patient IS NULL AND h.patient IS NULL AND h.edit_patient IS NULL AND h.other_than IS NULL
        AND NOT c.identity_disputed AND NOT c.paused AND c.offered IS NULL AND c.next_visit IS NULL""",
        (call,)).fetchone()
    if not row or not current(db):
        return ""
    clinic, doctor, department, day, period, requested = row
    want = spoken_time.read_note(requested)
    free = waitlist.to_offer(db, call, clinic, day, period, limit=400 if want else 1)
    slots = spoken_time.near(free, want, 1)
    if not slots:
        return ""
    first = slots[0]
    # In the workflow's own words: a caller who changes to Hindi hears it translated. English is made plain when spoken.
    return spoken_time.missed(first, want) + f"{doctor} in {department} is free on {spoken(first)}. "


def describe(db, rows, day, period, directory=False):
    if not current(db):
        return clarify(STALE)
    if not rows:
        return clarify(NO_MATCH)
    if directory:
        if len({r[3] for r in rows}) != 1:
            return clarify()
        write_focus(rows, None, "any", "directory")
        names = hospital_desk.listing([row[2] for row in rows], "and")
        return f"{rows[0][1]} has {names}."
    write_focus(rows, day, period, "schedule")
    # The schedule's public visibility is independent of a caller's
    # assigned doctor. Retain booking/wait-list exclusions from waitlist.
    available = []
    for row in rows:
        free = openings(db, row[0], day, period)
        if free:
            available.append((free[0], row))
    if not available:
        return NO_TIME
    # Give two real alternatives. Save their spoken order, never use a
    # later roster order to interpret "the second one".
    options = sorted(available, key=lambda entry: entry[0])[:2]
    state.record(presented=[row[0] for _, row in options],
                 displayed_starts=[slot.isoformat() for slot, _ in options])
    slot, first = options[0]
    if len(options) == 2 and options[1][0] == slot and options[1][1][3] == first[3]:
        names = hospital_desk.listing([row[2] for _, row in options], "and")
        return f"In {first[1]}, {names} are both free on {spoken(slot)}. " + NOT_HELD
    answers = [f"{row[2]} in {row[1]} is free on {spoken(slot)}." for slot, row in options]
    return " ".join([*answers, NOT_HELD])


def render_again(db, call):
    last = state.recent(db, call)
    focus = last[0].get("enquiry") if last else None
    if not focus:
        return None
    rows = doctor_choice.catalogue(db)
    by_id = {row[0]: row for row in rows}
    if not all(key in by_id for key in focus["clinics"]):
        return clarify(NO_MATCH)
    return describe(db, [by_id[key] for key in focus["clinics"]],
                    date.fromisoformat(focus["day"]) if focus["day"] else None,
                    focus["period"], focus["kind"] == "directory")


def resolve(db, turn, ctx, *, screened=False):
    """Infer a read plan only. Never treat a reply to a visit offer as a public selection."""
    raw = surface(turn.text)
    if (not raw or len(raw) > 200 or ctx.field in {"offer", "cancel", "move", "failed"}
            or APPLY.search(raw) or EXCLUDE.search(raw) or any(c.isdigit() for c in raw)):
        return None
    text = " ".join(natural.SCHEDULE.get(w, w) for w in natural.fold(raw).split())
    # Whisper hears "which eye doctors" as "which I doctors".
    # Constrain the homophone to a provider noun phrase in a public read.
    text = re.sub(r"\b(which|any|the|what) i (doctors|specialists)\b", r"\1 eye \2", text)
    question = QUESTION.search(text)
    provider = PROVIDER.search(text)
    times = TIMING.search(text)
    days, parts = list(DAY.finditer(text)), list(PART.finditer(text))
    directory_query = re.search(r"\b(?:who|doctors|list|specialists|kaun)\b|कौन", text)
    ordinal = ORDINAL.search(text)
    if not (directory_query or provider or times or days or parts or ordinal):
        return None
    prior, direct = scope(db, turn.call_id)
    ref = REFERENCE.search(text)
    follow = prior and (direct or ref or provider) and (question or days or parts or times or ordinal)
    if not follow and not (question and (directory_query or provider or times or days or parts)):
        return None
    rows = doctor_choice.catalogue(db)
    named = doctor_choice.named(rows, text)
    named_group = natural.mentioned_clinics(rows, text)
    department = {SPECIALTIES[w] for w in text.split() if w in SPECIALTIES}
    match = named or named_group or [r for r in rows if r[3] in department]
    # Preserve the established directory flow for an unscoped roster
    # request. In particular a time-free list is not a search across every clinic.
    if screened and not named and provider and natural.unknown_doctor(text, named) and (days or times):
        return clarify(NO_MATCH)
    if not (match or follow or (provider and (days or parts))):
        return None
    if not safe_vocabulary(raw, rows) and (not screened or not (match and times)
            or natural.unknown_doctor(text, named) or re.search(r"\b(?:and|or|but)\b", text)):
        return None
    if not (match or provider or days or parts or ORDINAL.search(text) or re.search(r"\b(?:earlier|later)\b", text)):
        return None
    if not (days or parts or times or follow or (match and re.search(
            r"\b(?:who|doctors|specialists|list|kaun)\b|कौन", text))):
        return None
    if re.search(r"\b(?:last|next|this) week\b", text) and not days:
        return clarify(CLARIFY)
    if len(days) > 1 or len(list(ORDINAL.finditer(text))) > 1:
        return clarify(CLARIFY)
    if len(parts) > 1 or re.search(r"\bnoon\b", text):
        return clarify("Should I check before noon or after noon?")
    if not named and re.search(r"\bdr (?!on|available|have|has|free|in|for|be|is|would|there|at|tomorrow|today|kal|aaj|parson)", text) and not match:
        return clarify(NO_MATCH)
    if len(named) > 1 or len({r[3] for r in match}) > 1:
        return clarify()
    if follow and not match:
        ids = prior["clinics"]
        if ordinal:
            # Only an ordinal adjacent to the listing can select a doctor.
            if not direct:
                return clarify()
            shown = state.recent(db, turn.call_id)[0].get("presented", ids if prior["kind"] == "directory" else [])
            position = doctor_choice.position(ordinal.group())
            if position is None:
                position = ORDER.get(ordinal.group().split()[0])
            if position is None or position >= len(shown):
                return missing_choice()
            ids = [shown[position]]
        elif len(ids) > 1 and re.search(r"\b(?:that|same|this) dr\b|\b(?:he|she|him|her)\b", text):
            # Name the doctors just listed instead of asking as if nothing had been said.
            listed = [r[2] for key in ids for r in rows if r[0] == key]
            return clarify(f"Do you mean {hospital_desk.listing(listed, 'or')}?" if len(listed) == len(ids) else WHICH)
        match = [r for r in rows if r[0] in ids]
        if len(match) != len(ids):
            return clarify(NO_MATCH)
    if not match:
        if re.search(r"\bdr\b|डॉ ", text):
            return clarify()
        match = rows
    today = datetime.now(ZONE).date()
    day, period = natural.when(text, today)
    if waitlist.EVENING.search(text):
        period = "evening"
    old_day = date.fromisoformat(prior["day"]) if prior.get("day") else None
    if follow:
        if not day and re.search(r"\b(?:earlier|later)\b", text):
            if not old_day or not re.search(r"\b(?:day|week)\b", text):
                return clarify(CLARIFY)
            day = old_day + timedelta(days=-1 if "earlier" in text else 1)
        day = day or old_day
        period = period or prior["period"]
    if day and day < today:
        return clarify(CLARIFY)
    directory = not (day or period and period != "any" or times or days or parts)
    return describe(db, match, day, period or "any", directory)


# Scope a booking to exactly what was read. An ordinal on its own is
# always a public enquiry. A patient must explicitly ask to start booking.
BOOK_FROM_LIST = re.compile(
    r"(?:(?:please|ok|okay|yes|then|actually) )*(?:(?:can|could) (?:i|we|you) |i(?:'d| would) like to )?"
    r"(?:book|reserve) (?:me )?(?:with |for )?(?:the )?"
    r"(?:this|that|it|first|second|third)(?: (?:one|time|slot|doctor|appointment))?(?: please)?")
BOOK_TIME = re.compile(
    r"(?:(?:yes|okay|ok|please|then) )*(?:(?:can|could) you )?(?:book|reserve|take|i'll take) (?:me )?(?:the |at )?"
    r"(?:morning|afternoon|evening|\d{1,2}(?:[: ]\d{2})?(?: ?[ap]m)?)(?: one| slot| appointment)?(?: please)?|"
    r"(?:subah|dopahar|shaam)(?: wala| ka)?(?: slot)? book (?:kar do|kar dijiye|karo)|"
    r"(?:सुबह|दोपहर|शाम)(?: वाला| का)?(?: स्लॉट)? बुक (?:कर दो|कर दीजिए|करें)")


def time_choice(raw, displayed):
    """Resolve 'book the morning one' only against the times actually read aloud."""
    if not BOOK_TIME.fullmatch(raw):
        return None
    slots = [datetime.fromisoformat(start) for start in displayed]
    number = re.search(r"\b(\d{1,2})(?:[: ](\d{2}))? *(am|pm)?", raw)
    if number:
        hour, minute, meridian = int(number[1]), int(number[2] or 0), number[3]
        if meridian and not 1 <= hour <= 12:
            return []
        times = {hour % 12 + 12 * (meridian == "pm")} if meridian else (
            {hour % 12, hour % 12 + 12} if 1 <= hour <= 12 else {hour})
        return [n for n, slot in enumerate(slots) if slot.hour in times and slot.minute == minute]
    lo, hi = ((0, 12) if re.search("morning|subah|सुबह", raw) else
              (16, 24) if re.search("evening|shaam|शाम", raw) else (12, 16))
    return [n for n, slot in enumerate(slots) if lo <= slot.hour < hi]
ASK_TO_CHOOSE = "Which doctor did you mean? Please say the doctor's name."
RECHECK = "I can check with {doctor} again after verification. Nothing is reserved."
MORE = "Would you like to compare another time or start a booking?"


def booking_request(db, turn, ctx):
    """Return a prompt or None. Never claim, offer or confirm a slot from the public list."""
    raw = surface(turn.text)
    if (ctx.field not in {"", "phone"} or ctx.declined or ctx.purpose not in {"", "book"}
            or not (BOOK_FROM_LIST.fullmatch(raw) or BOOK_TIME.fullmatch(raw)
                    or raw in {"yes", "ok", "okay", "haan", "हाँ", "हां"})):
        return None
    if ctx.expects == "select_provider":
        state.aside("schedule", mode="clarify")
        state.record(expects="select_provider")
        return NOT_HELD + " " + WHICH
    last = state.recent(db, turn.call_id)
    if not last or last[0].get("enquiry", {}).get("kind") != "schedule":
        return None
    shown = last[0].get("presented", [])
    if not shown:
        return clarify()
    by_time = time_choice(raw, last[0].get("displayed_starts", []))
    if (not BOOK_FROM_LIST.fullmatch(raw) and by_time is None) or turn.interrupted:
        state.aside("schedule", mode="clarify")
        state.record(expects="schedule_detail", enquiry=last[0]["enquiry"], presented=shown,
                     displayed_starts=last[0]["displayed_starts"])
        return MORE
    pos = ORDINAL.search(raw)
    if by_time == []:
        return missing_choice()
    if not pos and len(by_time if by_time is not None else shown) > 1:
        return clarify(ASK_TO_CHOOSE)
    index = by_time[0] if by_time else doctor_choice.position(pos.group()) if pos else 0
    if index is None or index >= len(shown):
        return missing_choice()
    selection = {"clinic": shown[index], "start": last[0]["displayed_starts"][index],
                 "period": last[0]["enquiry"]["period"]}
    if ctx.suspended:
        # Carry only a public reference to the immediate consent turn.
        # A new question, interruption or rejection invalidates it.
        import desk_dialogue as desk
        state.aside("resume", mode="permission")
        state.record(expects="resume_consent", requested=selection)
        return desk.say("limit", "ask")
    return start(db, turn, ctx, selection)


def start(db, turn, ctx, selection):
    """Re-check the exact spoken provider, even after a consent question."""
    row = next((r for r in doctor_choice.catalogue(db) if r[0] == selection["clinic"]), None)
    if not row:
        return clarify(NO_MATCH)
    if not current(db) or hospital_link.switched_off(db):
        return clarify(STALE)
    chosen = datetime.fromisoformat(selection["start"])
    day = chosen.date()
    period = "morning" if chosen.hour < 12 else "afternoon"
    now_free = waitlist.choices(db, row[0], day, "any", limit=400)
    if not now_free:
        return clarify(NO_TIME)
    if chosen not in now_free:
        # Do not swap another time into a caller's request. Read the new
        # availability and require a new selection, even after a consent turn.
        return "The schedule has changed. " + describe(db, [row], day, selection["period"])
    # Never overwrite a verified session, a return flow, or an existing
    # operation. The normal workflow handles these independently.
    if not db.execute("""UPDATE calls SET clinic=%s,doctor_choice='named',preferred_date=%s,period=%s,wanted_time=%s,
                   slots_asked=true,slot_choices=NULL,offer_expires_at=NULL,wants_day=NULL
            WHERE id=%s AND his_patient IS NULL AND NOT identity_disputed AND offered IS NULL
            AND NOT EXISTS(SELECT 1 FROM return_sessions WHERE call_id=%s)
            AND (next_visit IS NOT NULL OR NOT EXISTS(SELECT 1 FROM bookings WHERE call_id=%s))""",
            (row[0], day, period, spoken_time.note((chosen.time(), "at")), turn.call_id, turn.call_id, turn.call_id)).rowcount:
        return clarify(ASK_TO_CHOOSE)
    state.record(mode="workflow", expects="phone", suspended=False)
    if ctx.active:
        question = hospital_desk.REASK[ctx.field]
        if ctx.partial:
            length = db.execute("SELECT length(phone) FROM hospital_sessions WHERE call_id=%s",
                                (turn.call_id,)).fetchone()[0]
            question = hospital_desk.PARTIAL_PHONE.get(length, question)
    else:
        question = hospital_desk.begin(db, turn.call_id, "book")
    return RECHECK.format(doctor=row[2]) + " " + question
