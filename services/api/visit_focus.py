"""Public enquiries during a visit. No patient data or appointment tools.

A directory subject is a conversation reference, never a doctor selection.
Keep one unambiguous focus only across delivered, related asides. Always
re-read the active directory and the current, language-specific guide.
"""
import re

import dialogue_state as state
import dialogue_tools as tools
import turn_plan as plan
from speech_rules import surface


# Frame the entire clause. Never remove a symptom or use this to skip screening.
LEAD = re.compile(
    r"^(?:(?:well|okay|ok|so|please|hang on|wait|first|and|also|but|then|before that|"
    r"ruko|pehle|accha|aur|और|पहले|अच्छा|एक मिनट) )+")
REQUEST = re.compile(
    r"^(?:(?:can|could|may|would) (?:i|we|you) (?:still )?)?(?:(?:tell me|check|know|see|find out|"
    r"number dene se pehle|नंबर देने से पहले|show me|what are|what's|ask about|about|just|the|a bit about|more about|your|sirf|बस|सिर्फ) )*")
TAIL = re.compile(r" (?:please|batao|bataiye|bata do|bataoge|bata dijiye|बताएं|बताओ|बताइए|बता दो)$")
TOPICS = {
    "arrival": r"(?:(?:अपॉइंटमेंट के |मुलाकात के )?(?:समय से )?कितने मिनट पहले (?:अस्पताल )?(?:आना|पहुँचना|पहुंचना)(?: चाहिए| ठीक रहेगा| है)?|"
               r"(?:वहाँ |वहां |अस्पताल )?(?:पहुँचकर |पहुंचकर )?(?:चेक इन|चेकइन) कहाँ (?:करें|करना है)|"
               r"how (?:early|many minutes early) should (?:we|i) (?:arrive|come)(?: for (?:my|our) appointment)?)",
    "opd_hours": r"(?:(?:opd|outpatient|clinic|ओपीडी) )?(?:opening )?(?:hours|timings?|समय|टाइमिंग)",
    "consultation_fee": r"(?:(?:opd(?: ki)?|consultation|outpatient|doctor|डॉक्टर की) )?(?:fees?|charge|फीस|फ़ीस)(?: कितनी (?:है|होगी)| kitni hai)?",
    "documents": r"(?:(?:do|should|would) (?:i|we) (?:need to )?bring (?:anything|anything with me)|"
                 r"what (?:do|should|would) (?:i|we) (?:need to )?bring|documents?|kya lana hoga|क्या लाना होगा)",
    "payment_methods": r"(?:payment (?:options|methods)|ways to pay)",
    "visiting_hours": r"(?:visiting (?:time|hours|timings?))",
}
TOPICS = {k: re.compile(v) for k, v in TOPICS.items()}
DAY = re.compile(
    r"(?:(?:what|how) about |(?:are you|is it|is the clinic) open (?:on )?)?"
    r"(?P<day>(?:mon|tues|wednes|thurs|fri|satur|sun)days?|[ऀ-ॿ]+वार|(?:som|mangal|budh|guru|shukra|shani|ravi)va?r)"
    r"(?: ko| को)?(?: bhi| भी| too| as well)?(?: open (?:hai|hain)| खुल[ेाी] (?:है|हैं))?")
COST = re.compile(r"(?:how much (?:would|will|does) (?:it|this|that|the consultation) cost|what does it cost|kitna lagega|कितना लगेगा)")
WHERE = re.compile(
    r"(?:where (?:is|are) (?:it|they|that|(?:that|the|this) (?:clinic|department))(?: located)?|where (?:do|would|should) (?:i|we) (?:need to )?go|"
    r"(?:वो |वे |वह |डॉक्टर )?(?:बैठते |बैठती )?कहाँ (?:है|हैं|जाना है|बैठते हैं)|(?:woh |wo )?kaha[n]? (?:hai|hain|jana hai|baithte hain))")
WHO = re.compile(r"(?:who (?:can|could|would) (?:i|we) (?:see|meet)(?: there)?|which doctors? (?:are there|work there)|वहाँ कौन से डॉक्टर हैं|wahan kaun se doctors hain)")
NO_BOOK = re.compile(
    r"(?<!\S)(?:(?:please )?(?:don't|dont|do not|rather not|not ready to|not looking to|don't want to|do not want to) "
    r"(?:make an appointment|book|schedule|reserve)(?! (?:with|for|on|dr|doctor))|"
    r"(?:अभी )?(?:बुक|बुकिंग|अपॉइंटमेंट) (?:मत|नहीं) (?:करना|करो|करें|करनी)|"
    r"(?:abhi )?(?:book|booking|appointment) (?:mat|nahi|nahin) (?:karna|karo|kijiye|karni))(?!\S)")
CORRECT = re.compile(r"(?:(?:actually|sorry|no|wait) )?(?:i (?:meant|mean)|make that|i meant to say|mera matlab|मेरा मतलब) (.+)")
DONE = re.compile(r"(?:(?:बस|सिर्फ) जानकारी चाहिए थी|bas (?:information|jaankari) chahiye thi|"
                  r"(?:that's|that is) all i (?:needed|wanted))(?: thanks| thank you| धन्यवाद| शुक्रिया| shukriya)?")
HELP = re.compile(r"(?:(?:can|could) you )?(?:tell me (?:a (?:bit|little) )?about )?what (?:you do|do you do|can you (?:do|help (?:me )?with))(?: here| for me)?")


# Complete communication moves only while a phone check is open.
# Unknown words, signs, numbers and extra clauses never qualify.
CONTACT = {
    "type": re.compile(
        r"(?:(?:is there (?:any|a) way (?:that )?i can|can i|could i|may i) type "
        r"(?:this|that|it|(?:my |the )?(?:phone )?number)(?: here)?(?: instead(?: of (?:saying|speaking) it)?)?|"
        r"क्या मैं (?:नंबर |इसे )?टाइप कर सकत[ाी] हूँ|(?:kya )?main (?:number )?type kar sakt[ai] hu)"),
    "wait": re.compile(
        r"(?:(?:ek (?:minute|pal|second)|zara) )?(?:(?:appointment|booking) )?(?:abhi |thodi der )?"
        r"(?:rok (?:do|dijiye)|rukiye|ruko|hold (?:karo|kijiye))"
        r"(?: (?:main |mai )?(?:apna )?(?:calendar|diary|schedule|time|number) (?:check kar|dekh) (?:lu|loon|lun))?|"
        r"(?:(?:please |can you )?(?:pause|hold) (?:my |the |this )?(?:appointment|booking|request)"
        r"(?: for (?:a moment|a second|now))?)(?: (?:while i|let me|i need to) check (?:my |the )?(?:schedule|calendar|diary))?|"
        r"(?:एक (?:मिनट|पल|सेकंड) (?:रुकिए|रुको|ठहरिए)(?: मैं (?:पता करती|पता करता|देखती|देखता) हूँ)?|"
        r"ek (?:minute|min|second) (?:ruko|rukiye)(?: main (?:dekhta|dekhti) hu)?|"
        r"(?:give me (?:a moment|a little time|a minute)|hold on|just a moment) "
        r"(?:(?:i have|i need) to|let me) (?:find|check|get) (?:my|the) (?:phone|number))"),
    "whose": re.compile(
        r"(?:i(?:'m| am) calling for my (?:dad|father|mom|mother|son|daughter) )?"
        r"(?:does it have to be (?:his|her|my|their) number|whose (?:phone |mobile )?number (?:should i give|do you need))|"
        r"किसका (?:मोबाइल )?नंबर चाहिए(?: मेरा या (?:मम्मी|पापा|उन) का)?"),
    "new_patient": re.compile(
        r"(?:(?:he's|she's|i've|we've|he has|she has|i have|we have) never (?:visited|been to) "
        r"(?:this|the|your) hospital(?: before)?|(?:he|she|i|we) (?:has|have) never registered here)"
        r"(?: does that matter| is that (?:ok|okay|a problem))?"),
    "changed": re.compile(
        r"(?:i(?:'ve| have)? changed my (?:sim|phone number|mobile number)(?: since (?:my last visit|the last time))?|"
        r"(?:agar )?(?:mera )?purana number yaad nahi hai(?: to kya kar[uoa]n)?|पुराना नंबर याद नहीं है(?: तो क्या करूँ)?)"),
}


def ends_draft(raw):
    # Scope a trailing adverb to the act of stopping, not a new appointment
    # date. Never consume a second instruction, a change or a cancellation.
    base = re.sub(r" for (?:now|today|the moment)$", "", raw)
    return base != raw and bool(plan.ABANDON.fullmatch(base))


def contact(text):
    if not re.fullmatch(r"[\wऀ-ॿ .,?'’!]+", text):
        return None
    raw = surface(text)
    return next((k for k, pattern in CONTACT.items() if pattern.fullmatch(raw)), None)


TRANSIT = {
    "bus": ("बस", r"bus(?:es)?|बस"),
    "metro": ("मेट्रो", r"metro|subway|मेट्रो"),
    "train": ("ट्रेन", r"train|rail|ट्रेन"),
}
ROUTE = re.compile(
    r"(?:(?:can|could|may) i ask )?(?:how (?:do i |can i |to )?(?:get|go|come|travel) (?:here|there|to (?:the |your )?hospital) "
    r"(?:by |on (?:a |the )?)|(?:what|which) )(?P<mode>bus|metro|train)(?: route| stop| station)?(?: instead| please)?|"
    r"(?P<mode_hi>बस|मेट्रो|ट्रेन|bus|metro|train) (?:se|से) (?:hospital |अस्पताल )?(?:kaise (?:aau|aaun|pahunche)|कैसे (?:आऊँ|पहुँचें|आएं))")


def travel(db, turn, language, match, active):
    # Search keywords route to the guide, but only the passage is evidence.
    # A taxi drop-off point is not a bus route. Do not send callers to an
    # unsupported stop or fill a transit gap with unrelated travel modes.
    key = match["mode"] or match["mode_hi"]
    english, (hindi, rx) = next((name, pair) for name, pair in TRANSIT.items()
                                if key in (name, pair[0]))
    state.aside("directions", mode="public", author="guide")
    state.record(suspended=active, orchestrator="travel", exact_policy=True)
    parts = tools.read(db, turn, language, ["directions"])
    if state.snapshot().get("sources") and re.search(r"(?<!\S)(?:" + rx + r")(?!\S)", surface(parts[0])):
        return parts[0]
    state.record(open=["directions"], gap="transport_mode")
    if language == "hi-IN":
        return f"मेरे पास {hindi} के रास्ते की पक्की जानकारी नहीं है। रिसेप्शन से पूछ सकते हैं।"
    return f"I don't have verified {english} directions. Reception may be able to help."


def clean(text):
    return LEAD.sub("", surface(text))


def subjects(text):
    """Every item must have a closed public reading. No partial matches."""
    parts = re.split(r" (?:and|aur|और|plus|also) ", TAIL.sub("", clean(text)))
    if len(parts) > 3:
        return ()
    result = []
    for part in parts:
        item = REQUEST.sub("", part)
        topic = next((k for k, rx in TOPICS.items() if rx.fullmatch(part) or rx.fullmatch(item)), None)
        if not topic:
            return ()
        result.append(topic)
    return tuple(dict.fromkeys(result))


def department(text):
    found = {key for key, rx in plan.SPECIALTY_RX.items() if rx.search(text)}
    found -= plan.negated_depts(text)
    return next(iter(found)) if len(found) == 1 else None


def correction(text):
    match = CORRECT.fullmatch(text)
    if not match:
        return None
    value = match[1]
    # An edit consisting solely of department names and exclusions. Any
    # dates, patient switches or other goals go to the full turn planner.
    residue = value
    for pattern in plan.SPECIALTY_RX.values():
        residue = pattern.sub(" ", residue)
    if set(residue.split()) - {"not", "the", "department", "clinic", "nahi", "नहीं", "विभाग", "instead", "of"}:
        return None
    # Punctuation may be absent in a transcript. English "not" negates
    # the following object, whereas Hindi "nahi" follows its object.
    if " not " in value and not value.startswith("not "):
        value, excluded = value.split(" not ", 1)
        if not department(excluded) or department(value) == department(excluded):
            return None
    return department(value)


def guide(db, turn, language, keys, focus=None, *, day=None, declined=False):
    parts = tools.read(db, turn, language, keys)
    # A complete sentence is enough for an explicit closure. Require an
    # exact, unqualified statement in the current source. Don't infer from
    # a missing day or apply OPD hours to a particular doctor's schedule.
    if day and day.lower() in {"sunday", "sundays", "रविवार", "ravivar"} and keys == ("opd_hours",):
        closure = ("रविवार को ओपीडी बंद रहती है।" if language == "hi-IN"
                   else "Outpatient clinics are closed on Sunday.")
        if parts and parts[0].count("रविवार" if language == "hi-IN" else "Sunday") == 1 and parts[0].endswith(" " + closure):
            parts = [closure]
    state.aside(*keys, mode="public", author="guide")
    state.record(visit_focus=focus, scope="public_only", suspended=True, orchestrator="guide_followup")
    if declined or day or len(keys) > 1 or "consultation_fee" in keys or "arrival" in keys:
        state.record(exact_policy=True)
    return " ".join(parts)


def directory(db, turn, language, code, *, location=False, explore=False, change=False):
    import orchestrator as orch
    rows = [row for row in orch.catalogue(db) if row[3] == code]
    hi = language == "hi-IN"
    if not rows:
        return None
    dept = orch.dept_name(rows[0], language)
    ids = [r[0] for r in rows]
    state.aside("location" if location else "directory", mode="public", author="directory")
    state.record(visit_focus=code, scope="public_only", suspended=True,
                 orchestrator="visit_focus", directory_ids=ids, exact_policy=True)
    if location:
        places = {orch.place(row, language) for row in rows}
        if len(places) == 1 and "" not in places:
            return orch.say("where_dept", language, dept=dept, location=places.pop())
        return ("इस विभाग का सही स्थान रिसेप्शन से पूछ लीजिए।" if hi else
                "I can't confirm one location for this department. Reception can help with directions.")
    if change:
        import steps
        steps.note_preference(db, turn.call_id, rows[0][1])
        state.record(provider_correction=True)
        return (f"ठीक है, {dept} के लिए देखते हैं।" if hi else f"Got it. We'll look at {dept} instead.")
    names = orch.names_of(rows, language)
    prefix = ""
    if explore:
        prefix = "अभी बुक नहीं करते। " if hi else "We can just look at your options. "
    state.record(listed=ids[:4])
    line = orch.say("lists", language, dept=dept, names=orch.joined(names[:4], language))
    return prefix + line


# A public directory subject must not become either a patient identity
# correction or a scheduling choice. Resolve against the current catalogue.
SPECIALTY = re.compile(
    r"(?:(?:sorry )?(?:i (?:read|said|gave) (?:the )?)?wrong name )?"
    r"(?:(?:actually )?(?:i (?:meant|mean)|it was) )?"
    r"(?:dr|doctor) ([a-z ]+?) (?:what(?:'s| is) (?:his|her|their) (?:specialty|speciality|department)|"
    r"which department (?:is|are) (?:he|she|they) in)")
FILTER = re.compile(
    r"(?:(?:usi|us|is|same) department (?:mein|me) (?:koi )?|(?:are there |is there )?(?:any |a )?)"
    r"(lady|female|woman|male|mahila) doctors?(?: in (?:that|the same) department| hain?| hai)?"
    r"(?: naam bata (?:do|dijiye)| please)?|"
    r"(?:उसी|उस|इस) विभाग में (?:कोई )?(महिला|पुरुष) डॉक्टर हैं?(?: नाम बता दीजिए)?")


def public_doctor(db, text):
    match = SPECIALTY.fullmatch(surface(text))
    if match:
        import doctor_choice
        import orchestrator as orch
        rows = [row for row in orch.catalogue(db) if match[1] in doctor_choice.names(row)]
        if len(rows) == 1:
            return rows[0]


def provider_directory(db, turn, language):
    import orchestrator as orch
    hi = language == "hi-IN"
    row = public_doctor(db, turn.text)
    if row:
        state.aside("directory", mode="public", author="directory")
        state.record(visit_focus=row[3], scope="public_only", directory_ids=[row[0]], exact_policy=True)
        name, dept = orch.doctor_name(row, language), orch.dept_name(row, language)
        return f"{name} {dept} विभाग में हैं।" if hi else f"{name} is in {dept}."
    request = FILTER.fullmatch(surface(turn.text))
    if not request:
        return None
    last = db.execute("""SELECT dialogue FROM turns WHERE call_id=%s
        ORDER BY at DESC LIMIT 1""", (turn.call_id,)).fetchone()
    prev = last and last[0] or {}
    code = prev.get("visit_focus")
    if not code or prev.get("playback") in {"interrupted","substituted","started","suppressed"}:
        return "किस विभाग में?" if hi else "Which department do you mean?"
    gender = "male" if (request[1] or request[2]) in {"male","पुरुष"} else "female"
    rows = [r for r in orch.catalogue(db) if r[3] == code and r[8] == gender]
    if not rows:
        return ("मैं विभाग की सूची में इसकी पुष्टि नहीं कर सकी।" if hi else
                "I can't confirm a match in that department's directory.")
    state.aside("directory", mode="public", author="directory")
    state.record(visit_focus=code, scope="public_only", directory_ids=[r[0] for r in rows], exact_policy=True)
    return orch.say("lists", language, dept=orch.dept_name(rows[0], language),
                    names=orch.joined(orch.names_of(rows,language)[:4],language))


def resolve(db, turn, language, ctx, offered):
    """Resolve narrow public follow-ups before a waiting field consumes them."""
    raw = clean(turn.text)
    if offered or ctx.field not in {"", "done", "phone"}:
        return None
    if line := provider_directory(db, turn, language):
        return line
    if route := ROUTE.fullmatch(raw):
        return travel(db, turn, language, route, ctx.active)
    if HELP.fullmatch(raw):
        import desk_dialogue
        state.aside("help")
        state.record(suspended=ctx.active, orchestrator="orientation", exact_policy=True)
        return desk_dialogue.say("help", "anonymous")
    if DONE.fullmatch(raw):
        state.aside("thanks", mode="pause")
        state.record(suspended=ctx.active, exact_policy=True, orchestrator="pause")
        return "धन्यवाद।" if language == "hi-IN" else "You're welcome."
    if NO_BOOK.search(raw) and not re.search(r"\b(?:cancel|reschedule|move|instead|except|existing|already)\b|रद्द", raw):
        code = department(raw)
        if code and (answer := directory(db, turn, language, code, explore=True)):
            return answer
        if code:
            import orchestrator as orch
            rows = orch.catalogue(db)
            names = list(dict.fromkeys(orch.dept_name(r, language) for r in rows))
            if names:
                state.aside("directory", mode="public", author="directory")
                state.record(exact_policy=True, suspended=ctx.active, scope="public_only")
                prefix = "अभी बुक नहीं करते। हमारे विभाग हैं " if language == "hi-IN" else "We can leave booking aside. Our departments are "
                return prefix + orch.joined(names, language) + ("।" if language == "hi-IN" else ".")
        state.aside("explore", mode="pause")
        state.record(suspended=True, exact_policy=True, scope="public_only", orchestrator="pause")
        return ("अभी बुक नहीं करते। आप क्या जानना चाहेंगे?" if language == "hi-IN" else
                "We can leave booking aside. What would you like to find out?")
    if ctx.field == "phone" and ctx.purpose == "book" and not ctx.partial and (code := correction(raw)):
        return directory(db, turn, language, code, change=True)
    keys, day = subjects(raw), DAY.fullmatch(raw)
    if not (WHERE.fullmatch(raw) or WHO.fullmatch(raw) or COST.fullmatch(raw) or day or keys):
        return None
    previous = next(iter(state.recent(db, turn.call_id)), {})
    focus = previous.get("visit_focus")
    answered = [k for k in previous.get("topics", []) if k not in previous.get("open", [])]
    if day and previous.get("sources") and "opd_hours" in answered and "visiting_hours" not in answered:
        return guide(db, turn, language, ("opd_hours",), focus, day=day["day"])
    if not focus and WHERE.fullmatch(raw) and "consultation_fee" in answered:
        import orchestrator as orch
        names = list(dict.fromkeys(orch.dept_name(row, language) for row in orch.catalogue(db)))
        if names:
            state.aside("location", mode="clarify")
            state.record(exact_policy=True)
            choices = orch.joined(names, language, "या" if language == "hi-IN" else "or")
            return (f"आप किस विभाग का पता चाहते हैं, {choices}?" if language == "hi-IN"
                    else f"Which department do you mean, {choices}?")
    if focus:
        if WHERE.fullmatch(raw) or WHO.fullmatch(raw):
            return directory(db, turn, language, focus, location=bool(WHERE.fullmatch(raw)))
        if COST.fullmatch(raw):
            keys = ("consultation_fee",)
        if day and re.search("खुल|open", raw):
            keys = ("opd_hours",)
    if keys and (focus or len(keys) > 1 or keys == ("arrival",)):
        return guide(db, turn, language, keys, focus)
    return None
