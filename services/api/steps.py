"""A booking conversation, one step at a time.

`listen` says what the caller meant; this module decides what that changes. Nothing here books, verifies or registers:
a "yes" becomes the ordinary command the verified workflow already understands, times come from the live schedule, and
a corrected number or name is read back before it is used.
"""
from datetime import datetime, timedelta
import os
import re
from zoneinfo import ZoneInfo

import httpx

import conversation
import dialogue_state as state
import dialogue_tools
import doctor_choice
import hospital_desk
import listen
import model_gate
import model_memory
import more_visits
import natural
import on_behalf
import redact
import spoken_time
import turn_plan
import voice
import waitlist
from hindi import NUMBERS, clean
from returning import spoken
from speech_rules import surface

INDIA = ZoneInfo("Asia/Kolkata")


class Heard(str):
    """The caller's words as the workflow's own command ("yes", "no", "earliest"); main continues the turn with it."""


# ------------------------------------------------------------------ where the call is
def unnumbered(text):
    return re.sub(r"•+ ?(\d{4})", r"a number ending \1", redact.spoken_back(text))


def talk(db, call, turns=3):
    """The last few lines as they were spoken, the older ones clipped. A Hindi call's replies are given in English: the
    same meaning for a third of the tokens. No phone number, code or date of birth is passed on: the caller's words were
    stored without them, and a number we read back is given as "a number ending 2333"."""
    rows = db.execute("""SELECT said, CASE WHEN dialogue->>'playback' IN ('suppressed','interrupted','substituted')
        THEN NULL ELSE coalesce(dialogue->>'spoken', reply) END FROM turns WHERE call_id=%s
        AND NOT coalesce((dialogue->>'late')::boolean, false)
        ORDER BY at DESC LIMIT %s""", (call, turns)).fetchall()
    lines = []
    for age, (said, reply) in reversed(list(enumerate(rows))):
        lines += [f"Caller: {said[:80]}"] if said and age < 2 else []
        lines += [f"You: {unnumbered(voice.plain(reply))[-160 if age == 0 else -70:]}"] if reply else []
    return "\n".join(lines) or "You: Hello! How can I help you today?"


def offer_value(db, call, offered):
    """Give the model only the offer the patient heard. Other page times were not read out."""
    row = db.execute("""SELECT k.clinician, k.department, k.clinician_gender FROM calls c
        JOIN clinics k ON k.id=c.clinic WHERE c.id=%s""", (call,)).fetchone()
    if not row:
        return ""
    doctor, department, gender = row
    who = f"{doctor} ({gender} doctor)" if gender else doctor
    return voice.near(f"{who}, {department}, on {spoken(offered)}")


def current(db, turn, ctx, offered, previous):
    """(step, value) while a question of ours is open, else None."""
    call = turn.call_id
    if ctx.suspended or ctx.declined or ctx.field == "failed":
        return None
    if offered:
        return "offer", offer_value(db, call, offered)
    open_step = (state.recent(db, call)[:1] or [{}])[0].get("open_step")
    if (ctx.expects == "preference" or open_step == "when") and not ctx.active:
        row = db.execute("""SELECT k.clinician, k.department FROM calls c JOIN clinics k ON k.id=c.clinic
            WHERE c.id=%s AND c.his_patient IS NOT NULL""", (call,)).fetchone()
        if row:
            return "when", f"{row[0]}, {row[1]}"
    row = hospital_desk.session(db, call) if ctx.field else None
    if ctx.field == "phone":
        return ("phone" if ctx.purpose == "book" else "phone_private"), ""
    if ctx.field == "confirm_phone":
        return "confirm_phone", hospital_desk.grouped(row[2]) if row[2] else ""
    if ctx.field == "confirm_name":
        return "confirm_name", row[5] or ""
    if ctx.field == "whose":
        return "whose", more_visits.booked(db, call)[-1]["name"] or ""
    if ctx.field in {"who", "dob", "new_dob", "name", "code", "relation"}:
        return ctx.field, ""
    if ctx.field in {"move", "cancel"}:
        return ctx.field, ""
    verified, choosing = db.execute("SELECT his_patient IS NOT NULL, doctor_choice='department' FROM calls WHERE id=%s", (call,)).fetchone()
    if verified:
        menu = doctor_choice.pending_menu(db, call)
        if menu:
            return "doctor", " or ".join(r[2] for r in menu)
    if (verified or choosing) and ("Which department would you like" in previous or open_step == "department"):
        rows = doctor_choice.catalogue(db)
        return "department", ", ".join(dict.fromkeys(r[1] for r in rows))
    return None


# ------------------------------------------------------------------ what is plain enough to skip the safety model
# CLINICAL REVIEW NEEDED before real use. While our own question is open, a reply made ONLY of these words AND naming
# the booking itself ("say that again?", "it's for my mother", "I have not registered before") is not sent to the
# model's safety screen, which paged staff for some of them. The fixed distress rules still run first, on every turn.
# Words for a state, a feeling, an ability or an ending are left out on purpose (ok, fine, wrong, right, well, last,
# hear, hang, going, something, help, now, want, stop): "something is wrong with my son" must reach the screen.
# VOCURA_SCREEN_EVERY_ANSWER=1 sends every reply to the screen again.
CLOSED = frozenset("""
a an the my your his her our this that these those it its it's that's is are was i i'm i've we we've you he she me him us mine yours
yes yeah yep no nope not please thanks thank sorry hmm um uh oh so have haven't has hasn't had do don't does doesn't did didn't can could
what whose which who when where why how and or but for of to from in on at with by before after again already yet never ever here there then just only also
number numbers phone mobile sim name names surname spell record records register registered registration
patient patients hospital appointment appointments booking book booked date birth birthday first full new time
mother father mom mum dad wife husband son daughter brother sister uncle aunt grandmother grandfather child friend
say said tell told asking ask asked repeat mean meant use give gave get check let second minute moment wait one doctor visit visited visiting come came been system person
हाँ हां जी नहीं नही मैं मेरा मेरी मेरे आपका आपकी मुझे हम हमारा यह ये वह वही यही है हैं था थी हूँ हूं नया नई नए पहले पहली बार नंबर फोन मोबाइल नाम जन्मतिथि
के का की को से में लिए और भी तो ही एक मिनट मम्मी माँ मां पापा पिता बेटा बेटे बेटी पत्नी पति भाई बहन दादी दादा नाना नानी कौन सा रजिस्ट्रेशन रजिस्टर रिकॉर्ड कभी आया आई आ रहा रही मरीज़ मरीज
फिर दोबारा बोलिए बताइए कोई चलेगा चलेंगे चलेगी जो खाली हों हो डॉक्टर anyone anybody whoever whichever either free earliest any is
""".split())
ANY_ONE = re.compile(r"\b(?:any(?:one|body)?|whoever|whichever|either|earliest)\b|कोई भी|खाली", re.I)
ABOUT_BOOKING = re.compile(r"\b(?:numbers?|phone|mobile|names?|surname|records?|register(?:ed)?|registration|patients?|appointments?|"
                           r"booking|say (?:it|that)|repeat|mean|minute|second|moment|been to|first time|visit(?:ed)?|"
                           r"for (?:my|me|our|him|her))\b|नंबर|फोन|मोबाइल|नाम|रिकॉर्ड|रजिस्ट|मरीज|के लिए|पहली बार|मिनट|दोबारा", re.I)
ON_RECORD = re.compile(r"\b(?:numbers?|names?|surname|records?|register(?:ed)?|registration|been to|visit(?:ed)?)\b|"
                       r"नंबर|नाम|रिकॉर्ड|रजिस्ट", re.I)
CANNOT = re.compile(r"\b(?:not|no|never)\b|n't\b|नहीं|नही", re.I)
ABILITY = re.compile(r"\b(?:can|could|say|said|tell|told|repeat|mean|get|come)\b|बोल|बता", re.I)
WORD = re.compile(r"[\wऀ-ॣ०-ॿ']+")       # not । and ॥, which end a sentence


def closed_answer(text):
    low = text.lower().replace("’", "'").replace("।", " ")
    found = WORD.findall(low)
    if not 0 < len(found) <= 14 or not all(w in CLOSED for w in found):
        return False
    if CANNOT.search(low):   # "I have not registered before", but never "he can not say his name" or "I don't have anyone"
        return bool(ON_RECORD.search(low) and not ABILITY.search(low) and not ANY_ONE.search(low))
    return bool(ABOUT_BOOKING.search(low) or ANY_ONE.search(low))


def waiting(db, call, offered):
    """True while a question of ours about a booking is open."""
    if offered or doctor_choice.pending_menu(db, call) or (state.recent(db, call)[:1] or [{}])[0].get("open_step"):
        return True
    row = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    return bool(row and row[0] in listen.STEPS)


# Only complete administrative utterances, after independent and cross-turn
# safety checks. No free-text slot, symptom vocabulary, or model paraphrase.
_SERVICE = r"(?:general medicine|ophthalmology|dermatology|paediatrics|orthopaedics|ent|जनरल मेडिसि?न|त्वचा रोग)"
_NEW_VISIT = re.compile(
    rf"(?:(?:please |can you |could you )?(?:book|schedule|arrange) (?:me )?(?:a |an )?(?:{_SERVICE} )?appointment(?: please)?"
    rf"|(?:मुझे |mujhe )?(?:{_SERVICE} (?:का |की |में |ka |ki |mein |me )?)?(?:{natural.SPOKEN_APPOINTMENT}|अपॉइंटमेन्ट|appointment) (?:चाहिए|चाहिये|chahiye|(?:बुक|book) (?:करना है|करनी है|karna hai|karni hai)))")


_CHANGE_VISIT = re.compile(
    r"(?:(?:please |i need to |i want to )?reschedule (?:my |the )?appointment|"
    rf"(?:मुझे |mujhe )?(?:मेरा |मेरी |अपनी |अपना |mera |meri )?(?:appointment|{natural.SPOKEN_APPOINTMENT}) "
    r"(?:(?:का समय |की तारीख )?(?:बदलना है|बदलनी है)|(?:र[िी] ?शेड्यूल|reschedule) (?:करना है|करनी है|karna hai)))")


def closing_after_visit(db, call, text):
    """Two words, one exact anchor, the other a narrow Hindi CTC variant.
    Never close from an approximate match to a single word or a sentence.
    """
    line=" ".join(re.sub(r"[.!,;।]", " ", text).split())
    if not re.fullmatch(r"(?:धन्यवाद|शुक्रिया) अल्?व[िे]?[दत]ा?|ध[ा]?न्य[वर]ा[दध] अलविदा",line):
        return False
    return completed_visit(db,call)


def repeated_farewell(db,call,text):
    """Require two matching utterances separated by an audible end-call prompt."""
    if text.strip().rstrip(".!।")!="अलवेदा":
        return False
    row=db.execute("""SELECT said,dialogue FROM turns WHERE call_id=%s
                      ORDER BY at DESC,turn_id DESC LIMIT 1""",(call,)).fetchone()
    if not row or not row[1] or not row[1].get("closing_clarification") or row[1].get("playback")!="completed":
        return False
    # ASR can spell the two attempts differently. Require a full thanks
    # plus a closing cue, then only the standalone sign-off above.
    return possible_closing(row[0] or "")


def possible_closing(text):
    # Only a cue for clarification. A partial word or a name after
    # thanks cannot authorize a disconnect.
    line=" ".join(re.sub(r"[.!,;।]", " ", text).split())
    # A complete sign-off belongs to the literal closing path first.
    if line in ("धन्यवाद अलविदा","शुक्रिया अलविदा"):
        return False
    return bool(re.fullmatch(r"(?:धन्यवाद|शुक्रिया) अ[लि][ल्विीबे]{0,4}[दत]ा|(?:धन्यवाद|शुक्रिया) अलदिदा|धा?न्य[ वरदा]{1,6} अलविदा",line))


def completed_visit(db,call):
    return bool(db.execute("""SELECT EXISTS(SELECT 1 FROM bookings
        WHERE call_id=%s AND cancelled_at IS NULL) OR EXISTS(
        SELECT 1 FROM hospital_sessions WHERE call_id=%s AND stage='done'
        AND changed_to IS NOT NULL AND cancelled IS NOT TRUE)""",(call,call)).fetchone()[0])


def ambiguous_booking(raw):
    # Acoustic confusion between "book a" and "bokeh". Never turn it
    # into intent, verification or consent. Only a complete service name.
    # An ASR can drop the prefix of "reschedule". A possessive plus
    # schedule does not tell us whether this is an existing appointment.
    return bool(re.fullmatch(
        rf"(?:(?:please |could you |can you )?(?:bokeh|booker) (?:a )?{_SERVICE} appointment|"
        rf"(?:मुझे )?(?:मेरा|मेरी|अपनी|अपना) (?:{natural.SPOKEN_APPOINTMENT}|appointment) "
        r"(?:शेड्यूल|schedule) करन[ाी] है)",raw))


def proposal_repeat(raw):
    import conversation
    # Broken word boundary in Hindi "dobara". Only the verified move
    # readback uses this variant. A number alone is never a repeat.
    return bool(conversation.REPEAT.fullmatch(raw) or
                re.fullmatch(r"दो बाह (?:बताइए|बताइये|बोलिए)",raw))


def scheduling_fields(raw, stage):
    """A booking form expressed in speech. Never a confirmation or a tool grant."""
    import conversation
    if stage == "move":
        # Replaying a verified proposal never implies accepting it. The
        # linked desk still checks the session, target and caller proof.
        return proposal_repeat(raw)
    if stage in ("dob","new_dob"):
        # The parser can extract a date from a sentence. Require the whole
        # input to be one date before treating it as a structured field.
        parts=raw.split()
        return bool(len(parts)==3 and re.fullmatch("[0-9]{1,2}",parts[0])
                    and parts[1] in hospital_desk.MONTHS and re.fullmatch("[0-9]{4}",parts[2])
                    and hospital_desk.date_of_birth(raw))
    if stage == "phone":
        return bool(conversation.TIME_REQUEST.fullmatch(raw) or
                    re.fullmatch(rf"{conversation.DAY} {conversation.TIME} (?:का समय चाहिए|ka time chahiye)",raw))
    return stage is None and bool(_NEW_VISIT.fullmatch(raw) or _CHANGE_VISIT.fullmatch(raw))


def skips_screen(db, call, text, offered):
    """The only two ways a reply skips the model's safety screen: plain agreement, or a closed answer to our own question."""
    if os.getenv("VOCURA_SCREEN_EVERY_ANSWER") == "1":
        return False
    import visit_focus
    if not offered and visit_focus.contact(text):
        return bool(db.execute("""SELECT 1 FROM hospital_sessions WHERE call_id=%s
                               AND stage='phone' AND purpose='book'""", (call,)).fetchone())
    return only_agrees(text) or closed_answer(text) and waiting(db, call, offered)


# ------------------------------------------------------------------ reading the plain parts ourselves
NEGATES = re.compile(r"\b(?:no|not|don't|dont|doesn't|doesnt|isn't|won't|can't|cannot|never|nahi|nahin|wrong|old|mat|"
                     r"leave|cancel|forget|drop|skip|stop|bye|goodbye|let it be|rehne|chhod\w*|chod\w*|purana|purani)\b|"
                     r"नहीं|नही|मत|गलत|रहने|छोड़|छोड|रद्द|कैंसल|कैंसिल|पुरान", re.I)
AGREES = re.compile(r"\b(?:yes|yeah|yep|yup|ya|sure|ok|okay|fine|good|great|perfect|right|correct|exactly|haan|han|ji|"
                    r"theek|thik|sahi|works?|suits?|go ahead|book it|take it|do it|that's (?:it|the one|my|her|his|our))\b|"
                    r"हाँ|हां|जी|ठीक|सही|यही|कर दीजिए|कर दो", re.I)
HEDGES = re.compile(r"\b(?:but|if|unless|other|another|later|earlier|sooner|instead|change|different|wait|think|check|ask|"
                    r"maybe|before|after|first|how|what|which|when|who|where|already|enough|keep|hold|call back|ring back|"
                    r"expensive|costly|early|late|back|somebody|someone|else|phir|fir|soch\w*|pooch\w*|puch\w*|baad)\b|"
                    r"\?|लेकिन|अगर|पहले|बाद|दूसर|क्या|कब|फिर|सोच|पूछ|महंग|महँग", re.I)
FIRST_TIME = re.compile(r"\b(?:new|first|never|not (?:been|come|visited|registered)|haven't|no (?:record|file)|pehli|nay[aei])\b|"
                        r"नया|नई|नए|पहली|कभी नहीं", re.I)


TURNS_AWAY = re.compile(r"\b(?:no|not|never|nothing|nah|nope|cancel|stop|forget|leave|skip|drop|later|private|personal|rather|refuse|bye|"
                        r"nahi|nahin|rehne|chhod\w*|baad)\b|n't\b|dont\b|\bchang\w* (?:my|our|his|her) mind\b|\bsecond thoughts?\b|"
                        r"\b(?:another|some other|other) (?:day|time)\b|\b(?:in person|walk in|myself|let it be|busy)\b|"
                        r"नहीं|नही|मत|रहने|छोड़|रद्द|बाद|फिर कभी|मन बदल", re.I)


def agrees(text, *, hedged=False):
    return bool(AGREES.search(text) and not NEGATES.search(text) and (hedged or not HEDGES.search(text)))


ELSEWHERE = re.compile(r"\b(?:visit|came|ago|year|month|week|time|appointment|doctor)s?\b", re.I)


# "Sure, go ahead and book it": every word is agreement, so no model is needed (and the small one once heard a no).
ONLY_YES = frozenset("""yes yeah yep yup sure ok okay fine good great perfect right alright please thanks thank you go ahead and do it that this one
book take the time slot works for me is absolutely lovely then let's haan han ji theek hai thik kar do dijiye हाँ हां जी ठीक है कर दीजिए दो बुक यही सही बिल्कुल बिलकुल एकदम हाँजी हांजी sahi bilkul
confirm confirmed कन्फर्म कंफर्म करो करें कीजिए दें पक्का ओके karo karein kijiye pakka chalega rahega चलेगा रहेगा""".split())


# "Okay" and "right" also only mean "I heard you". With more words after one ("okay, go back to the booking"), the small
# model once called it a yes and the visit was booked. Such a sentence is no consent by itself: the offer is read again.
ACKNOWLEDGES = frozenset("ok okay right alright good great so then well now fine theek thik hai अच्छा ठीक है ओके accha achha".split())


# A yes followed by undecoded words is not evidence of permission.
# Cover ordinary agreement about a family member's availability without
# treating every sentence beginning with "yes" as a write decision.
_CONSENT_CONTEXT = ONLY_YES | frozenset("""
my our mother father sister brother daughter son wife husband parents mum mom dad
she he we they i her him them us can make free suits suit work works sounds
appointment booking visit slot would be fits that's correct exactly wonderful
पुष्टि अपॉइंटमेंट मेरी मेरा मुझे कृपया haan ji mera meri appointment
""".split())


def consents(text):
    """A yes to a hospital write in the caller's own words, whatever the model made of them."""
    if only_agrees(text):
        return True
    rest = " ".join(w for w in WORD.findall(text.lower().replace("’", "'")) if w not in ACKNOWLEDGES)
    return agrees(text) and agrees(rest) and all(w in _CONSENT_CONTEXT for w in rest.split())


def only_agrees(text):
    found = WORD.findall(text.lower().replace("’", "'"))
    return bool(found) and all(w in ONLY_YES for w in found) and agrees(text)


COUNTS = {"two": 2, "2": 2, "do": 2, "दो": 2, "three": 3, "3": 3, "teen": 3, "तीन": 3, "four": 4, "4": 4, "char": 4, "chaar": 4,
          "चार": 4, "five": 5, "5": 5, "paanch": 5, "पाँच": 5, "पांच": 5}
# "the last two digits", "आखिरी दो अंक": how many digits follow, not one of the digits
TAIL_COUNT = re.compile(rf"(?:\blast|\baa?khi?r(?:i|ee)?|आ(?:ख़?|ख़)ि?री|लास्ट|\bends? (?:in|with)) ({'|'.join(COUNTS)}) "
                        r"(?:digits?|numbers?|ank|अंक|नंबर|डिजिट)(?!\w)", re.I)


UNSURE = re.compile(r"\b(?:or|ya|maybe|perhaps|shaya?d)\b|(?<!\S)(?:या|शायद)(?!\S)", re.I)


def spoken_digits(text):
    """hospital_desk.digits, with Hindi digit words in Hindi letters as well."""
    known = {**hospital_desk.PHONE_WORDS, **NUMBERS}
    return hospital_desk.digits(" ".join(w if w.isascii() else known.get(w, w) for w in natural.spelling(surface(text)).split()))


def fix_number(text, phone):
    """"The last digit is 3", "it ends in 88": the same number with its tail replaced. None when that is not clear."""
    said = spoken_digits(text)
    if len(said) == 10 and said[0] in "6789":
        return said
    if not ELSEWHERE.search(text) and re.search(r"\b(?:last|end|ends|ending|end's|aa?khi?r(?:i|ee)?)\b|आ(?:ख़?|ख़)ि?र|लास्ट", text, re.I) and phone and 1 <= len(said) <= 9:
        tail = re.split(r"\b(?:not|instead of)\b|नहीं", LEADING_NO.sub("", text), flags=re.I)[0]
        if UNSURE.search(tail):
            return None                         # "3 or 4, maybe"
        count = TAIL_COUNT.search(tail)
        if count:
            tail = tail[:count.start(1)] + tail[count.end(1):]
        said = spoken_digits(tail)
        if count and COUNTS[count[1].lower()] != len(said):
            return None                         # "the last two digits are 5": one of them was not heard
        if 1 <= len(said) <= 9:
            return phone[:-len(said)] + said
    return None


NAME_NOISE = frozenset("""just only it it's its is the name first last full surname second my her his their our your
    patient patient's patients please actually sorry no not yes yeah and with a an almost close correct right spelled spelling this that's
    she he called mother's father's wife's husband's son's daughter's mother father wife husband son daughter me i i'm am so
    middle family should be to change make instead of""".split())


def name_words(text):
    return [w.strip(".,!?'\"") for w in text.split()
            if w.strip(".,!?'\"").lower().replace("’", "'") not in NAME_NOISE | hospital_desk.NOT_NAMES and re.fullmatch(r"[A-Z][a-z'][a-z'.-]*[.,!?]?", w.strip("'\""))]


def fix_name(text, name):
    """"It's Rohit, not Rohan" and "the surname is Varma" change the part that was wrong and keep the rest."""
    parts = name.split()
    swap = re.search(r"([A-Z][a-z]+)[,.]? (?:not|instead of) ([A-Z][a-z]+)", text) or None
    if swap:
        new, old = swap[1], swap[2]
    elif swap := re.search(r"\b[Nn]ot ([A-Z][a-z]+)[,.]? (?:it's |but |it is )?([A-Z][a-z]+)", text):
        old, new = swap[1], swap[2]
    if swap:
        close = [i for i, p in enumerate(parts) if p.casefold() == old.casefold()]
        if close:
            parts[close[0]] = new
            return " ".join(parts)
        if len(name_words(text)) <= 2:
            return None                         # "It's Amit, not Sumit" when neither was read back
    found = name_words(text)
    if len(found) == 1:
        if re.search(r"\b(?:surname|last name|family name)\b", text, re.I):
            return " ".join(parts[:-1] + found) if len(parts) > 1 else " ".join(parts + found)
        if re.search(r"\bfirst name\b", text, re.I) and len(parts) > 1:
            return " ".join(found + parts[1:])
        same = [i for i, p in enumerate(parts) if p[0] == found[0][0] and p.casefold() != found[0].casefold()]
        if len(same) == 1:
            parts[same[0]] = found[0]
            return " ".join(parts)
    return " ".join(found) if 2 <= len(found) <= 4 and " ".join(found).casefold() != name.casefold() else None


# ------------------------------------------------------------------ another time, day or doctor
def offer(db, call, clinic, slots, lead="", want=None):
    """Hold a new spoken offer. Same terms as any other offer: three minutes, and nothing booked before a yes."""
    slots = waitlist.secure(call, clinic, slots) or waitlist.secure(call, clinic, [
        s for s in waitlist.to_offer(db, call, clinic, None, "any", limit=400) if s >= slots[0]][:12]) or slots
    return describe_offer(db,call,clinic,slots,lead,want)


def describe_offer(db,call,clinic,slots,lead="",want=None):
    """Persist the selected slots after claim, without a second selection race."""
    # Keep a second selectable time for the page, but ask about one time aloud.
    exact = want and want[1] == "at" and slots[0].time() == want[0]
    slots = [s for s in slots if s.date() == slots[0].date()][:1 if exact else 2]
    lead += spoken_time.missed(slots[0], want)      # the clock time just asked for, when this is not it
    db.execute("""UPDATE calls SET clinic=%s, offered=%s, slot_choices=%s, wants_day=NULL,
        offer_expires_at=now()+interval '3 minutes' WHERE id=%s""", (clinic, slots[0], slots, call))
    department, doctor = db.execute("SELECT department, clinician FROM clinics WHERE id=%s", (clinic,)).fetchone()
    first = f"{department} with {doctor} has an appointment on {spoken(slots[0])}."
    return f"{lead}{first} Say yes confirm to book this slot."


NEXT_SLOT = re.compile(
    r"(?:(?:no|nope|nah|nahi|nahin|नहीं|नही) )?(?:(?:can i have |do you have |is there )?"
    r"(?:another|a different|the next|any other|other|different|next) (?:time|slot|option)s?(?: please)?"
    r"|(?:कोई )?(?:और|दूसरा|अगला) (?:समय|स्लॉट)(?: बताइए| है)?|(?:koi )?(?:aur|dusra|agla) (?:time|slot))")


def next_slot(db, call, offered):
    """Find a fresh alternative in the same session. Never recycle the rejected time."""
    row = db.execute("""SELECT clinic,period FROM calls WHERE id=%s AND offered=%s
        AND offer_expires_at > clock_timestamp() AND wants_day IS NULL""", (call, offered)).fetchone()
    if not row:
        return None
    clinic, period = row
    want = waitlist.wanted(db, call)
    free = waitlist.to_offer(db, call, clinic, offered.date(), period, limit=400)
    later = [s for s in free if s > offered and spoken_time.meets(s, want)]
    choices = waitlist.secure(call, clinic, later[:2])
    if choices:
        state.record(open_step="offer")
        return describe_offer(db, call, clinic, choices)


RANKS = re.compile(r"\b(?:better|best|recommend|more experienced|senior)\b|अच्छे|अच्छा|बेहतर", re.I)
TIMING = re.compile(r"\b(?:late|later|early|earlier|sooner|before|after|time|hour)\b|देर|बाद|जल्दी|पहले|\b(?:der|baad|jaldi|pehle)\b", re.I)
AVOIDS = re.compile(r"\b(?:not|no|never|cannot|dont|cant|hard|difficult|busy|tough|problem|except)\b|n't\b|नहीं|मुश्किल", re.I)
EVENING = re.compile(r"\bevening\b|\bshaam\b|\bafter work\b|शाम", re.I)


LEADING_NO = re.compile(r"^\W*(?:(?:no|nope|nah|nahi|nahin|नहीं|नही|जी नहीं)[\s,.।!-]+)+", re.I)
ASKS_FOR_ANY = re.compile(r"\b(?:any|anything|something|koi|kuch)\b|कोई|कुछ", re.I)


def avoids(text):
    """"Mornings are hard for me" turns the morning down. "No, is there anything in the evening?" asks for the evening."""
    text = LEADING_NO.sub("", text)
    return bool(AVOIDS.search(text)) and not (text.rstrip().endswith("?") and ASKS_FOR_ANY.search(text))


def another_time(db, call, meaning, text, offered):
    """Look for what the caller asked for in the live schedule, and say so plainly when it is not there."""
    clinic = db.execute("SELECT clinic FROM calls WHERE id=%s", (call,)).fetchone()[0]
    today = datetime.now(INDIA).date()
    left, ruled_out = natural.set_aside(surface(text))
    text = re.sub(r"\b(morning|afternoon|evening)s\b", r"\1", text, flags=re.I)
    day, period = natural.when(surface(text), today)
    clock = waitlist.want(db, call, text)       # "do you have anything at four?", "after 11 would be better"
    evening = bool(EVENING.search(text))
    if ruled_out and any(natural.when(left, today)):
        evening = bool(EVENING.search(left))    # "not in the evening, in the morning": what was turned down is already out
    elif period and avoids(text):               # "mornings are hard for me" asks for anything but a morning
        period, evening = ("afternoon" if period == "morning" else "morning"), False
    if ruled_out and day and not any(natural.when(left, today)):
        day = None                              # "not tomorrow" and nothing else: that day is not offered again
        if not (period or evening or clock):
            return None
    if meaning in {"later", "earlier"}:
        # "anything sooner?" and "a bit later" say which way themselves
        sooner, later = re.search(r"\b(?:sooner|earlier)\b", text, re.I), re.search(r"\blater\b", text, re.I)
        meaning = "earlier" if sooner and not later else "later" if later and not sooner else meaning
    if clock and meaning in {"later", "earlier"}:
        meaning = "preference"                  # they said which time, so it is not simply a later or an earlier one
    if meaning in {"later", "earlier"} and not (day or period or evening or TIMING.search(text)):
        return None                             # "I can't make it then": ask what would suit, do not guess
    rows = doctor_choice.catalogue(db)
    mine = next(r for r in rows if r[0] == clinic)
    group = [r for r in rows if r[1] == mine[1]]
    free = waitlist.to_offer(db, call, clinic, None, "any", limit=400)
    if not free:
        return f"{mine[2]} has no free times at the moment. Would another doctor suit you?"
    if offered is None:
        offered = free[0]
        if meaning in {"no_preference", "yes"} and not clock:
            return offer(db, call, clinic, same_day(free))
        meaning = "preference" if meaning == "earlier" else meaning

    def best(slots):
        """The clock time they named or the nearest to it; without one, up to three choices spread over the day."""
        return spoken_time.near(slots, waitlist.wanted(db, call)) if waitlist.wanted(db, call) else same_day(slots)

    def fits(slot):
        if clock and clock[1] != "at" and not (slot.time() >= clock[0] if clock[1] == "after" else slot.time() <= clock[0]):
            return False
        if evening and not clock and slot.hour < 16:
            return False
        if period == "morning":
            return slot.hour < 12
        return period != "afternoon" or evening or slot.hour >= 12

    if meaning == "other_doctor":
        named = [r for r in natural.mentioned_clinics(rows, natural.fold(surface(text))) if r[0] != clinic]
        others = named if len(named) == 1 else [r for r in group if r[0] != clinic]
        kept, kept_period = db.execute("SELECT preferred_date, period FROM calls WHERE id=%s", (call,)).fetchone()
        if not (day or period or evening):
            day, period = kept, kept_period     # only the doctor changes: the day they asked for stays

        def times(of, on):
            return [x for x in waitlist.to_offer(db, call, of[0], on, "any", limit=80) if fits(x)]
        lead, found = "", [(s[0], r) for r in others for s in [times(r, day)] if s]
        if not found and day and others:
            lead = f"{others[0][2]} has no free time on {day:%A %B %d}. " if len(others) == 1 else ""
            day = None
            found = [(s[0], r) for r in others for s in [times(r, day)] if s]
        if not found:
            return (f"{named[0][2]} has no free times at the moment. Would another doctor suit you?" if len(named) == 1 else
                    f"{mine[2]} is the only doctor with free times in {mine[1]} right now. Would another day suit you?")
        _, row = min(found, key=lambda f: f[0])
        return offer(db, call, row[0], best(times(row, day)), lead, clock)
    if day:
        wanted = [s for s in free if s.date() == day and fits(s)]
        if wanted:
            return offer(db, call, clinic, best(wanted), want=clock)
        lead = f"{mine[2]} has no free time on {day:%A %B %d}{' evening' if evening else ' ' + period if period else ''}. " + (
            waitlist.same_day_elsewhere(db, call, clinic, day, period or "any") if not evening else "")
        rest = [s for s in free if s.date() > day and fits(s)] or [s for s in free if s.date() > day] or free
        return offer(db, call, clinic, best(rest), lead, clock) if rest else lead + "Would another doctor suit you?"
    if meaning == "earlier":
        sooner = [s for s in free if s < offered]
        if sooner:
            return offer(db, call, clinic, same_day(sooner))
        quick = [(s[0], r) for r in group if r[0] != clinic for s in [waitlist.to_offer(db, call, r[0], None, "any", limit=1)] if s and s[0] < offered]
        if quick:
            row = min(quick, key=lambda f: f[0])[1]
            return offer(db, call, row[0], same_day(waitlist.to_offer(db, call, row[0], None, "any", limit=10)),
                         f"That is the first free time with {mine[2]}. ")
        first = "That is the earliest free time in the schedule. "
        if db.execute("""UPDATE calls SET offer_expires_at=now()+interval '3 minutes'
                WHERE id=%s AND offered=%s AND offer_expires_at>clock_timestamp() RETURNING id""", (call, offered)).fetchone():
            return first + conversation.repeat_selection(db, call, offered)     # they have heard the other times already
        return offer(db, call, clinic, same_day([s for s in free if s >= offered]) or [offered], first)
    if evening or period or clock:
        wanted = [s for s in free if s >= offered.replace(hour=0, minute=0) and fits(s)]
        same = [s for s in wanted if s.date() == offered.date()]
        if clock and wanted and not (spoken_time.close(same, clock) if clock[1] == "at" else same):
            # "do you have anything at five?" about a day that has nothing near it: say so before another day is offered
            lead = (f"There is nothing near {clock[0]:%I:%M %p} on {offered:%A %B %d}. " if clock[1] == "at" else
                    f"There is no free time then on {offered:%A %B %d}. ")
            return offer(db, call, clinic, best([s for s in wanted if s.date() > offered.date()] or wanted), lead)
        if wanted:
            return offer(db, call, clinic, best(same if clock and same else wanted), want=clock)
        if not (evening or period):
            return offer(db, call, clinic, same_day(free) or [offered], "There is no free time then. ")
        return offer(db, call, clinic, same_day(free) or [offered],
                     f"{mine[2]} has no free time in the {'evening' if evening else period}. ")
    if meaning == "later":
        after = [s for s in free if s.date() > offered.date()]
        later = [s for s in after if s.date() <= offered.date() + timedelta(days=7)      # 10 AM was too early: not 9:30 the next day
                 and s >= datetime.combine(s.date(), offered.time()) + timedelta(minutes=90)]
        # late in the day nothing is much later: then a little later, today or on another day, before any earlier hour
        a_little = [s for s in free if s > offered and s.time() >= offered.time() and s.date() <= offered.date() + timedelta(days=7)]
        wanted = [s for s in free if s.date() == offered.date() and s >= offered + timedelta(minutes=90)] or later or a_little or after
        if wanted:
            return offer(db, call, clinic, same_day(wanted))
    return None   # they did not say what would suit: ask


def same_day(slots):
    """Up to three choices on the first of these days, spread out a little so the choice is real."""
    if not slots:
        return []
    today = [s for s in slots if s.date() == slots[0].date()]
    picked = [today[0]]
    for slot in today[1:]:
        if len(picked) < 3 and slot - picked[-1] >= timedelta(minutes=45):
            picked.append(slot)
    return picked


# ------------------------------------------------------------------ the turn
# If the model's wording is unusable, these drafts carry the same meaning: what is true at this step, then the ask.
ASK = {
    "phone": ("What mobile number should I use for the patient?", "मरीज़ का मोबाइल नंबर बताइए।"),
    "phone_private": ("What is the mobile number on the patient's record?", "मरीज़ के रिकॉर्ड में जो मोबाइल नंबर है, वह बताइए।"),
    "who": ("What is the patient's first name?", "मरीज़ का पहला नाम बताइए।"),
    "dob": ("What is the patient's date of birth, with the day, month and year?", "मरीज़ की जन्मतिथि बताइए, दिन, महीना और साल।"),
    "new_dob": ("What is the patient's date of birth, with the day, month and year?", "मरीज़ की जन्मतिथि बताइए, दिन, महीना और साल।"),
    "name": ("What is the patient's full name?", "मरीज़ का पूरा नाम बताइए।"),
    "code": ("What is the six digit code?", "छह अंकों का कोड बताइए।"),
    "confirm_phone": ("Is that number right?", "क्या वह नंबर सही है?"),
    "confirm_name": ("Is that name right?", "क्या वह नाम सही है?"),
    "whose": ("Is this one for the same patient?", "क्या यह भी उन्हीं मरीज़ के लिए है?"),
    "relation": ("And who is the patient to you?", "और मरीज़ आपके कौन हैं?"),
    "department": ("Which department do you need, or what is the problem?", "आपको किस विभाग में दिखाना है, या क्या तकलीफ़ है?"),
    "doctor": ("Do you have a preference, or should I pick whoever is free first?", "किसी खास डॉक्टर को दिखाना है, या जो पहले खाली हों उन्हें देखूँ?"),
    "offer": ("Shall I book that time, or look for another one?", "क्या मैं यह समय बुक कर दूँ, या कोई और समय देखूँ?"),
    "when": ("Which day or time would suit you?", "आपको कौन सा दिन या समय ठीक रहेगा?"),
    "move": ("Shall I move it, or would another day be better?", "क्या मैं समय बदल दूँ, या कोई और दिन देखूँ?"),
    "cancel": ("Do you want me to cancel it?", "क्या मैं इसे रद्द कर दूँ?"),
}
LEAD = {
    "new_patient": ("That's fine, I can register a new patient on this call.", "कोई बात नहीं, मैं अभी नया रजिस्ट्रेशन कर दूँगी।"),
    "returning": ("Good, then we should have the record.", "अच्छा, तो आपका रिकॉर्ड हमारे पास होना चाहिए।"),
    "for_someone": ("Okay, for someone else.", "ठीक है, उनके लिए देख लेते हैं।"),
    "wait": ("Take your time.", "जी, आराम से बताइए।"),
    "complaint": ("Sorry about that.", "माफ़ कीजिए, मुझसे चूक हुई।"),
    "refuse": ("I understand.", "ठीक है, मैं समझती हूँ।"),
    "stop": ("No problem, I won't book anything.", "कोई बात नहीं, मैं कुछ बुक नहीं कर रही हूँ।"),
    "preference": ("Okay, I'll look for that.", "ठीक है, मैं वही देखूँगी।"),
}
UNKNOWN = {
    "phone": ("The number you use now is fine, or a family member's.", "जो नंबर अभी चल रहा है, वही ठीक है, या घर में किसी का भी।"),
    "phone_private": ("I can only open the record with that number. Reception can help if you don't have it.",
                      "रिकॉर्ड उसी नंबर से खुलता है। नंबर याद न हो तो रिसेप्शन मदद कर देगा।"),
    "dob": ("You can ask the patient, or reception can check it another way.", "आप मरीज़ से पूछ सकते हैं, नहीं तो रिसेप्शन मदद कर देगा।"),
    "new_dob": ("You can check with the patient.", "आप मरीज़ से पूछकर बता सकते हैं।"),
    "code": ("The code can take a minute. Reception can help if it doesn't come.", "कोड आने में एक मिनट लग सकता है। न आए तो रिसेप्शन मदद कर देगा।"),
}
ASKED_FOR = {"dob": "date of birth", "new_dob": "date of birth", "name": "name", "who": "name", "code": "code"}
WHY = {
    "phone": ("It finds the patient's record, and the booking details are sent there.", "इससे मरीज़ का रिकॉर्ड मिलता है और बुकिंग की जानकारी इसी पर आती है।"),
    "phone_private": ("The record can only be opened with it.", "रिकॉर्ड इसी नंबर से खुलता है।"),
    "dob": ("It checks that I have the right patient.", "इससे पक्का होता है कि रिकॉर्ड सही मरीज़ का है।"),
    "new_dob": ("It goes on the new patient record.", "यह नए रिकॉर्ड में लिखी जाती है।"),
    "name": ("It goes on the new patient record.", "यह नए रिकॉर्ड में लिखा जाता है।"),
    "who": ("More than one patient uses this number.", "इस नंबर पर एक से ज़्यादा मरीज़ हैं।"),
    "relation": ("It tells me whether I can book for them. If you would rather not say, the patient can give you a code instead.", "इससे पता चलता है कि मैं उनके लिए बुक कर सकती हूँ या नहीं। न बताना चाहें, तो मरीज़ आपको कोड दे सकते हैं।"),
    "code": ("It protects the patient's record.", "इससे मरीज़ का रिकॉर्ड सुरक्षित रहता है।"),
}


# only the reason and the detail itself: "why is the pharmacy shut?" is a question about something else
ASKS_WHY = re.compile(r"^(?:but |and |par |लेकिन |पर )?(?:(?:[^ ]+ ){0,3}(?:kyu|kyun|kyon|क्यों|kis ?liye|किस ?लिए)(?: (?:chahiye|चाहिए|de|दें|du|दूँ|batau|बताऊँ))?"
                      r"|why (?:(?:do|would|did) (?:you|u) (?:need|want)|is) (?:it|this|that|my \w+|the \w+|his \w+|her \w+)(?: \w+){0,2}|why)$")


NOT_SURE = ("What is the problem you'd like to see a doctor about? If you're not sure, General Medicine is the usual first stop.",
            "आपको क्या तकलीफ़ है? पक्का न हो तो पहले जनरल मेडिसिन में दिखाना ठीक रहता है।")


def ask(db, call, step, hindi):
    """The question that is open. Part of a mobile number may already be here: then only the rest is asked for."""
    if step in {"phone", "phone_private"} and (rest := hospital_desk.reask(db, call, "phone")) != hospital_desk.REASK["phone"]:
        return rest
    return ASK[step][bool(hindi)]


def draft(step, meaning, language):
    index = language == "hi-IN"
    lead = (UNKNOWN.get(step) if meaning == "unknown" else WHY.get(step) if meaning in {"why", "confused"} else LEAD.get(meaning))
    lead = lead[index] if lead else ""
    return lead if meaning in {"wait", "stop"} else " ".join(filter(None, (lead, ASK[step][index])))


UNSAFE = re.compile(r"\b(?:booked|confirmed|reserved|cancelled|canceled|rescheduled|diagnos\w*|prescri\w*|rupees?|"
                    r"(?:have|has) (?:been )?registered|you'?re registered|i am human|i'm human|real person)\b|₹|"
                    r"\bDr\.? ?[A-Z]\b|(?i:\bdr a\b|\bdr b\b)", re.I)
# The model likes to reassure: "I have your record", "Yes, I have the number". Only the workflow can know that.
HAVE = re.compile(r"\b(?:i|we)(?:'ve| have|'ve got| have got| can see| see| found)(?: already)?(?: got| found)? (?:your|the|his|her|their|a)"
                  r"(?: \w+){0,2} (?:records?|numbers?|details|file|name|code|appointment|date)\b|\byou(?:'re| are) (?:new|registered|on file|in)\b", re.I)
NOTHING_YET = re.compile(r"\b(?:nothing|not|won't|isn't|don't|without)\b[^.]{0,30}\bbooked\b", re.I)
CLOCK = re.compile(r"\b\d{1,2}[:.]\d\d\b|\b\d+ ?(?:am|pm|a\.m|p\.m)\b|\bo'?clock\b|\d", re.I)


# Nobody will do these: "Okay, I'll keep you updated", said to someone who had just changed their mind
PROMISES = re.compile(r"\b(?:i|we)(?:'ll| will| can|'m going to| am going to)\b[^.?!]{0,25}\b(?:(?:keep|get) you (?:updated|posted|informed)|let you know|get back to you|"
                      r"(?:call|ring|phone|text|message|email|remind|notify|inform|update|contact) you|send you|follow up|call back|be in touch)\b", re.I)


def safe_line(text, value, said):
    """The model's own line may be spoken only if it states nothing the backend did not give it."""
    if not text or len(text) > 260 or re.search(r"[ऀ-ॿ一-鿿]", text):
        return False
    if UNSAFE.search(NOTHING_YET.sub("", text)) or HAVE.search(text) or PROMISES.search(text) or voice.unsafe(text, value):
        return False
    allowed = set(re.findall(r"\d+", value + " " + said))
    if any(n not in allowed for n in re.findall(r"\d+", text)):
        return False
    if re.search(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow)\b", text, re.I):
        days = re.findall(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow)\b", text.lower())
        if any(d not in (value + " " + said).lower() for d in days):
            return False
    return all(m in value + " " + said for m in re.findall(r"\bDr\.? ([A-Z][a-z]+)", text))


# A line must come back to what this step still needs, and must not wander off to a later question. The small model
# sometimes says "Okay, I'll use that number. Which department?" when it has been given no number.
NEEDS = {
    "phone": (r"number|mobile|phone|which one|what is it|go ahead", r"name\?|birth|department|which doctor|appointment time"),
    "phone_private": (r"number|mobile|phone|remember it|reception", r"name\?|birth|department|which doctor"),
    "who": (r"name", r"number|birth|department"), "name": (r"name|spell|normally", r"number|birth|department"),
    "dob": (r"birth|date|day|check with|ask (?:them|him|her)|reception", r"number|department|which doctor"),
    "new_dob": (r"birth|date|day|check with|ask (?:them|him|her)", r"number|department|which doctor"),
    "code": (r"code|reception", r"department|birth"),
    "department": (r"department|doctor|problem|see|trouble", r"number|birth|\brecords?\b|\btexts?\b"),
    "doctor": (r"doctor|first|prefer|either|them", r"number|birth|department|problem|trouble|\brecords?\b|\btexts?\b"),
    # with times on offer, the next thing said is about one of them ("Which doctor will you be seeing?" is not)
    "offer": (r"\bbook\b|\bslots?\b|\btimes?\b|suits?\b|works? for you|\bday\b|take it", r"\bnumber\b|birth|which doctor|\bname\b"),
}
USES = re.compile(r"\b(?:i'll|i will|i'm|let me) (?:use|using|going with|go with) (?:that|this|the|your) (?:number|name|date)", re.I)


YOURS = re.compile(r"\byour (?:own |full |first |last )*(?:name|date of birth|birthday|birth date)\b", re.I)


def someone(words):
    """The people, other than the caller, that these words mention."""
    return {turn_plan.person_of(m[0]) for m in turn_plan.PERSON_RX.finditer(words.lower())} - {"", "self", None}


# Reading a detail back is the backend's job: it only does so for what it has written down.
READS_BACK = re.compile(r"(?:^|[.,!?;]\s*|\b(?:so|and|okay) )is (?:that|it|this)\b|\bdid you say\b|\byou said\b|\b(?:correct|right)\?", re.I)


def on_step(text, step, meaning, said="", lines=""):
    if voice.echoes(text, said):
        return False
    if USES.search(text) or step in NEEDS and step not in {"department", "doctor"} and READS_BACK.search(text):
        return False
    if re.search(r"\b(?:him|her|he|she|them)\b", text, re.I) and said and not someone(f"{said} {lines}") and not re.search(
            r"\b(?:him|his|her|he|she|them|they|someone|family)\b", said, re.I):
        return False        # "check with him", when nobody was mentioned
    if meaning in {"wait", "stop", "refuse"} or step not in NEEDS:
        return True
    if YOURS.search(text) and someone(f"{said} {lines}"):
        return False        # the record is the patient's, never "your name" by default
    if (step in {"name", "who", "dob", "new_dob"} and said.rstrip().endswith("?") and someone(said)
            and not re.search(r"patient|person|coming|whoever", text, re.I)):
        return False        # "my name or my mother's?" must hear whose
    if step == "name" and re.search(r"\b(?:dr|doctor)\b", text, re.I):
        return False        # "Okay, Doctor Anil Rao": they named a doctor, not the patient
    if step in {"dob", "new_dob"} and not re.search(r"birth|date|\bday\b", text + " " + said, re.I):
        return False        # "he's 45": say what is needed, not only "can you check with him?"
    need, other = NEEDS[step]
    return bool(re.search(need, text, re.I) and not re.search(other, text, re.I))


def lets_go(line, said):
    """The model's own "no problem, I won't book it": it must say so, and promise or claim nothing else."""
    return bool(re.search(r"\b(?:won't|will not|nothing|not)\b[^.?!]*\b(?:book|booked|booking)\b", line, re.I)
                and safe_line(line, "", said) and not re.search(r"number|birth|\bname\b", line, re.I))


def said_again(text, lines):
    """The same sentence twice in a row is what makes a machine sound like one."""
    bits = [b for b in re.split(r"(?<=[.!?])\s+", text) if len(b.split()) > 3]
    return bool(bits) and all(b in lines for b in bits)


# "Can you move that one to the afternoon?", after hearing "there is already a visit booked with Dr Kapoor": a time that is
# only on offer cannot be moved, so the visit they have is meant. The move reads out both times and needs its own yes.
MOVE_IT = re.compile(r"\b(?:move|shift|reschedule|postpone|prepone|push|change|switch)\b(?: \w+){0,3} (?:that|it|this|one|visit|appointment|booking|time)\b|"
                     r"(?:उसी|उसे|उसको|उस|वही|वो|वह|पहले|पुरान\S+|usi|use|usko|wahi|pehle)\s.*(?:बदल|शिफ्ट|आगे|पीछे|badal|shift|change|move|aage)", re.I)


THAT_VISIT = re.compile(r"\b(?:what|which) (?:time|day|date)\b.*\b(?:was|other|old|already|existing|earlier|have)\b|\bwhen\b.*\b(?:was|other|old|already|existing|"
                        r"that|it|visit|appointment)\b|\b(?:forgot|forgotten|remember)\b|(?:कब|कितने बजे|किस दिन|\bkab\b|kitne baje|kis din).*(?:थ[ािी]|वाल|पहले|"
                        r"\bth[aie]\b|wal[aie]|pehle)|भूल|bhool", re.I)


def the_other_visit(db, turn, raw, offered):
    """"Oh, I forgot about that. What time was it?" right after they heard about a visit they already have: that visit again,
    then the time on offer, so neither can be taken for the other."""
    if not THAT_VISIT.search(raw) or MOVE_IT.search(raw):
        return None
    last = db.execute("SELECT reply FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (turn.call_id,)).fetchone()
    visit = re.search(r"There is already a visit booked with .+? India time\. ", last[0] if last else "")
    return visit[0] + conversation.repeat_selection(db, turn.call_id, offered) if visit else None


def moves_the_other(db, call, text, raw):
    if not MOVE_IT.search(raw) or re.search(r"\b(?:doctor|dr)\b|डॉक्टर|डॉ", raw, re.I):
        return None
    if not db.execute("""SELECT 1 FROM turns t WHERE t.call_id=%s AND t.reply LIKE '%%There is already a visit booked with%%'
            AND NOT EXISTS (SELECT 1 FROM bookings b JOIN calls c ON c.id=b.call_id WHERE b.call_id=t.call_id AND b.cancelled_at IS NULL AND c.next_visit IS NULL)""", (call,)).fetchone():
        return None
    release(db, call)
    day, period = natural.when(raw, datetime.now(INDIA).date())
    clock = spoken_time.clock(text)
    who = db.execute("""SELECT substring(reply from 'already a visit booked with (.+?) on ') FROM turns WHERE call_id=%s
        AND reply LIKE '%%There is already a visit booked with%%' ORDER BY at DESC LIMIT 1""", (call,)).fetchone()
    return Heard("move my appointment" + (f" with {who[0]}" if who and who[0] else "") + (f" to {day:%A}" if day else "") + (f" {period}" if period else "") + (f" {clock[1]} {clock[0]:%I:%M %p}" if clock and hasattr(clock[0], "strftime") else ""))


# Said before the request itself. Only these: any other word beside it, "pain" for one, still goes to the safety screen.
LEADS_IN = hospital_desk.YES_WORDS | frozenset("hello hi please so well hmm um accha achha acha अच्छा हेलो हैलो नमस्ते तो".split())


def asks_to_book_again(text):
    """Nothing but "I want an appointment", said again while we are already making one."""
    said = surface(text).split()
    while said and said[0] in LEADS_IN:
        said.pop(0)
    said = " ".join(said)
    # in a sentence of both languages the English word arrives in Hindi letters
    return bool(conversation.BOOK_AGAIN.fullmatch(said) or conversation.BOOK_AGAIN.fullmatch(said.replace("अपॉइंटमेंट", "appointment")))



NOT_THEM = re.compile(r"\b(?:except|besides|avoid|without|other than|instead of|rather than|anyone but|about)\b|के अलावा|छोड़कर|बारे में", re.I)


def the_one_named(menu, text):
    """The one doctor on the list they were just read whom they name, in a sentence the line garbled ("bed you fix Kavita
    Iyer"). This only gets that doctor's times read out, with the name in it: booking one still needs a yes."""
    raw = surface(text)
    found = doctor_choice.named(menu, natural.fold(raw))
    if (len(found) != 1 or "?" in text or len(raw.split()) > 12 or turn_plan.ASKING.search(raw) or RANKS.search(text)
            or TURNS_AWAY.search(text) or NOT_THEM.search(raw)
            or hospital_desk.NO_WORDS.union({"don't", "dont"}).intersection(raw.split())):
        return None
    return found[0]


def turns_to(db, call, text):
    """The other doctor they name while a time is on offer ("no, with Dr Iyer"), or None. The small model often calls
    that "no preference", and the doctor was lost. Their times are only read out: booking still needs a yes."""
    raw = LEADING_NO.sub("", surface(text) + " ").strip()
    found = doctor_choice.named(doctor_choice.catalogue(db), natural.fold(raw))
    if (len(found) != 1 or "?" in text or len(raw.split()) > 14 or turn_plan.ASKING.search(raw) or RANKS.search(raw)
            or NOT_THEM.search(raw) or NEGATES.search(raw)):
        return None
    mine = db.execute("SELECT clinic FROM calls WHERE id=%s", (call,)).fetchone()[0]
    return found[0] if found[0][0] != mine else None


ANOTHER_TIME = re.compile(r"\b(?:another|other|different) (?:time|day|slot|date)s?\b|"
                          r"\b(?:koi (?:aur|dusra|doosra)|aur koi|dusra|doosra) (?:time|samay|waqt|din|slot)\b|"
                          r"(?:कोई (?:और|दूसरा)|और कोई|दूसरा|दूसरे) (?:समय|टाइम|वक़्त|वक्त|दिन|स्लॉट)", re.I)


def time_before_doctor(db, call, text, language):
    """They were asked which doctor and said when instead: "in the evening", "some other time". What they said settles
    it, whatever the model makes of it: whoever is free then, or the question of when. None = neither was said."""
    raw = LEADING_NO.sub("", surface(text) + " ").strip()
    if ("?" in text or len(raw.split()) > 8 or turn_plan.ASKING.search(raw) or turn_plan.SUFFERING.search(raw)
            or NEGATES.search(raw) or TURNS_AWAY.search(raw)
            or natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(raw))):
        return None
    if any(day_and_time(raw)) or spoken_time.clock(raw):
        note_preference(db, call, raw, answering=True)
        return Heard("earliest")
    if ANOTHER_TIME.search(raw):
        state.aside("listen", mode="workflow", author="backend")
        state.record(suspended=False, open_step="doctor")
        return ASK["when"][language == "hi-IN"]
    return None


def plain(db, turn, words, ctx, offered, step, value, language):
    """Answers that need no model: True for the workflow's own readers, a reply, or None."""
    call, text = turn.call_id, turn.text
    raw = surface(text)
    if step in TAKES_A_TIME and ctx.purpose == "book" and spoken_time.names_a_visit(text, datetime.now(INDIA).date()):
        # a time tapped on the page, or said, while we ask for a detail: the time they want, never an answer to the question
        note_preference(db, call, text, answering=True)
        state.aside("listen", mode="workflow", author="backend")
        state.record(suspended=False, open_step=step)
        return noted(db, turn, step, language)
    count = len(hospital_desk.figures(natural.spelling(words)))
    refused = bool(hospital_desk.NO.fullmatch(words)) or words in {"no", "no thanks"}
    if step in {"move", "cancel"} and hospital_desk.session(db, call)[9] is None:       # "Which one do you mean?"
        if turn_plan.social(text) == "greet":
            return Heard("repeat")
        return "?" not in text or None
    if turn_plan.social(text) == "greet":
        if step == "offer" or step == "doctor":
            return True                 # the workflow reads the times or the doctors out again
        # "hello?" part-way through means "are you there?": say so and ask the open question again
        if step in hospital_desk.REASK:
            return "Yes, I am here. " + hospital_desk.reask(db, call, step)
        if step in ASK:
            return ("Yes, I am here. ", "जी, मैं यहाँ हूँ। ")[language == "hi-IN"] + ask(db, call, step, language == "hi-IN")
        return True
    if conversation.REPEAT.fullmatch(raw):          # "I didn't get that" is not an answer to the open question
        if step == "relation":
            return hospital_desk.REASK[step]
        if step in hospital_desk.REASK or step == "offer":
            return True                 # the workflow asks again, and knows how much of a number it has
    if step in {"phone", "confirm_phone", "who", "dob", "new_dob", "name", "offer"} and (told := who_will_see_them(db, call, raw, step, language)):
        return told
    if step == "offer" and takes_the_first(db, call, text, offered) and not turn.interrupted:
        return Heard("yes confirm")     # "Shall I book the first one?" "The first one, please."
    if step == "offer" and FIRST_ONE.fullmatch(raw) and not turn.interrupted:
        return conversation.repeat_selection(db, call, offered)     # "whichever is first": the first of the times just read out
    if step == "offer" and (seen := the_other_visit(db, turn, raw, offered)):
        return seen
    if step == "offer" and (moves := moves_the_other(db, call, text, raw)):
        return moves
    if step == "offer" and (option := option_named(db, call, text)):
        return Heard(option)
    if step == "offer" and spoken_time.clock(text) and all(w in AROUND_A_TIME for w in surface(spoken_time.strip(text)).split()):
        picked = picks_a_time(db, turn, text, offered)      # nothing but a time: no model is needed to know what is meant
        if picked:
            return picked
    if step in {"confirm_phone", "confirm_name"}:
        if hospital_desk.plain_answer(db, call, words, text):
            return True
        if only_agrees(text) and not turn.interrupted:
            return Heard("yes")         # "हाँ, सही है", "yes that is right": agreement in more words than the workflow lists
        if step == "confirm_name" and not turn.interrupted and yes_and_noise(text, value):
            return Heard("yes")
        return corrected(db, call, step, text)
    if step == "offer":
        if words in {"cancel", "never mind"}:
            return offered_answer(db, turn, "stop", offered, ctx, language)
        if (not turn.interrupted and (raw in {"no", "nope", "nah", "nahi", "nahin", "नहीं", "नही"}
                                      or NEXT_SLOT.fullmatch(raw))):
            if alternative := next_slot(db, call, offered):
                return alternative
            return offered_answer(db, turn, "no", offered, ctx, language)
        if refused:
            return offered_answer(db, turn, "no", offered, ctx, language)
        if not turn.interrupted and (only_agrees(text) or hospital_desk.agreed(words)):
            # "हाँ, book कर दीजिए": the workflow does not know every way to say yes, so it is told in its own words
            return Heard("yes confirm")
        fact = about_doctor(db, turn, offered, language)
        if fact:
            return fact
        import main
        return bool(words in main.CONFIRM or words in main.REPEAT or words.removesuffix(" instead") in main.OPTIONS
                    or hospital_desk.agreed(words) or natural.offer_reply(words)) or None
    if step == "when":
        asked = natural.when(raw, datetime.now(INDIA).date())
        if any(asked) or EVENING.search(raw) or spoken_time.clock(text):
            return another_time(db, call, "preference", text, None)
        return None
    if step == "doctor":
        menu = doctor_choice.pending_menu(db, call)
        if doctor_choice.plain(menu, words):
            return True
        row = the_one_named(menu, text)
        if row:
            return book_with(row, True, text)
        return time_before_doctor(db, call, text, language)
    if step == "department":
        rows = doctor_choice.catalogue(db)
        named = natural.mentioned_clinics(rows, natural.fold(raw))
        if named and len({r[1] for r in named}) == 1 and not text.rstrip().endswith("?") and len(words.split()) <= 12:
            return book_with(named[0], len(named) == 1, text)
        return bool(natural.clinic_choice(words) or doctor_choice.plain(doctor_choice.catalogue(db), words)) or None
    if step == "who":
        row = hospital_desk.session(db, call)
        return bool(len(words.split()) <= 5 and hospital_desk.match_name(words, row[3] or [])) or None
    if step == "relation":              # anything but a question or a goodbye is an answer; no answer means a code (permission.py)
        if "?" in text or "abandon" in turn_plan.read_words(text, [], {}).kinds():
            return None
        if on_behalf.answered(text) != "unsaid" or hospital_desk.purpose_of(words) not in (None, "book"):
            return True
        note_preference(db, call, text, answering=True)     # "tomorrow morning please": kept for the times that come next
        return Heard("not said")        # "I'd rather not say" is fine here, the patient is sent a code instead
    if step == "whose":
        return bool(more_visits.same_patient(words, value, more_visits.spoken_of(db, call)) is not None
                    or more_visits.SAME_NUMBER.fullmatch(raw)) or None
    if step in {"phone", "phone_private"} and more_visits.SAME_NUMBER.fullmatch(raw):
        return True
    if step in {"move", "cancel"}:
        return bool(refused or hospital_desk.plain_answer(db, call, words, text) or hospital_desk.change_consent(step, words)
                    or any(natural.when(raw, datetime.now(INDIA).date())) or count) or None
    if step == "phone" and asks_to_book_again(text):
        import main
        return main.direct_response(db, call, "i want an appointment", None)
    if step in {"phone", "phone_private"} and (refused or hospital_desk.agreed(words)):
        return None
    if hospital_desk.plain_answer(db, call, words, text):
        return True
    return count >= (3 if step in {"phone", "phone_private", "code"} else 5) or None


WHO_SEES = re.compile(r"(?:(?:and|so|but|ok|okay) )?(?:who|which doctor|what doctor) (?:will|would|am|are|is) (?:i|we|he|she|they|my \w+|the patient|it) ?(?:be |going to )?(?:be )?"
                      r"(?:see(?:ing)?|meet(?:ing)?|with|get(?:ting)?|consult(?:ing)?)(?: (?:with|there|then|me|us))?|(?:and )?who (?:will|would) (?:see|check|treat) (?:me|us|him|her|them|my \w+)|"
                      r"(?:(?:मैं|मुझे|हम) )?(?:किस|कौन से|कौन सा|कौनसे) डॉक्टर (?:से|को) (?:मिलूँगा|मिलूंगा|मिलूँगी|मिलूंगी|मिलना है|दिखाना है|दिखाऊँगा|दिखाऊंगा|मिलेंगे)|(?:मुझे )?कौन (?:सा डॉक्टर )?देखें?गे?|"
                      r"(?:main )?(?:kis|kaun se) doctor (?:se|ko) (?:milunga|milungi|milna hai|dikhana hai|milenge)")
OTHER_DOCTOR = re.compile(r"(?:(?:no|sorry|actually|wait|please|can|could|i|we|want|to|would|like|i'd|let me|you|मुझे|हमें|नहीं|जी|mujhe|nahi) )*"
                          r"(?:(?:change|switch) (?:the |my )?doctors?|(?:have |see |get |book |with )*(?:a different|another|some other|other) doctor(?: instead)?|"
                          r"(?:डॉक्टर|डॉ) (?:बदलना|बदल|चेंज)(?: (?:है|दो|दीजिए|करना|करना है|चाहता हूँ|चाहती हूँ))*|(?:दूसरे|दूसरा|कोई और|किसी और) डॉक्टर(?: (?:से|को|का|के|चाहिए|मिलना|दिखाना|है|पास))*|"
                          r"doctor (?:badalna|badal|change karna)(?: (?:hai|do|dijiye))*|(?:doosra|dusra|koi aur|kisi aur) doctor(?: (?:se|ko|chahiye|milna|dikhana|hai))*)(?: please| प्लीज़?)?")


# "डॉक्टर का नाम क्या है?" with a time on offer is about that doctor, not about everyone in the department
HIS_NAME = re.compile(r"(?:(?:and|so|ok|okay|और|तो|अच्छा) )*(?:what(?:'s| is| was) (?:the |that |this )?(?:doctor|dr)'?s name(?: again)?|(?:which|what|who) (?:is the )?doctor(?: is (?:it|that|this))?|"
                      r"who(?:'s| is) (?:it|that) with|(?:डॉक्टर|डॉ|doctor|dr) (?:का नाम|ka naam|ka name|का name)(?: क्या| kya)?(?: है| hai)?|"
                      r"(?:(?:ये|यह|वो|ye|yeh) )?(?:कौन(?: से| सा|से)?|kaun(?: se| sa)?) (?:डॉक्टर|doctor)(?: (?:हैं|है|hain|hai))?|(?:डॉक्टर|doctor) (?:कौन|kaun)(?: (?:हैं|है|hain|hai))?)")


def who_will_see_them(db, call, raw, step, language):
    """"Who will I be seeing?" and "I want to change the doctor", from the choice kept on the call. None = neither."""
    seeing, other = WHO_SEES.fullmatch(raw) or step == "offer" and HIS_NAME.fullmatch(raw), OTHER_DOCTOR.fullmatch(raw)
    if not seeing and (not other or step == "offer"):       # for another doctor's times: offered_answer
        return None
    choice, clinic = db.execute("SELECT doctor_choice, clinic FROM calls WHERE id=%s", (call,)).fetchone()
    rows = doctor_choice.catalogue(db)
    mine = next((r for r in rows if r[0] == clinic), None)
    if not mine or (seeing and not choice and step != "offer"):
        return None
    hindi = language == "hi-IN"
    team = [r for r in rows if r[1] == mine[1]]
    spoken_name = lambda r: r[4] if hindi and r[4] else r[2]
    listed = lambda found: (" या " if hindi else " or ").join(filter(None, (", ".join(map(spoken_name, found[:-1])), spoken_name(found[-1]))))
    if seeing:
        ask = (ASK[step][hindi] if step in ASK else hospital_desk.REASK[step])
        if step == "offer" or choice == "named" or len(team) == 1:
            return (f"{spoken_name(mine)}। " if hindi else f"{mine[2]}, in {mine[1]}. ") + ask
        return (f"{listed(team)}, जो भी पहले खाली हों। चाहें तो किसी एक का नाम बता दीजिए। " if hindi else
                f"{listed(team)}, whoever is free first. You can name one if you prefer. ") + ask
    others = [r for r in team if r is not mine]
    if hindi:
        return "ज़रूर। आप किस डॉक्टर से मिलना चाहेंगे?" + (f" इसी विभाग में {listed(others)} भी हैं।" if others else "")
    return (f"Of course. {mine[1]} also has {listed(others)}. " if others else "Of course. ") + "Which doctor would you like?"


NO_MATTER = re.compile(r"\b(?:any\w*|whoever|whichever|either|earliest|first|mind|matter|preference|care|sure|idea|know)\b|कोई|पता", re.I)
HAS_VISIT = re.compile(r"\b(?:mov\w*|shift\w*|chang\w*|resched\w*|postpon\w*|prepon\w*|push\w*|cancel\w*|call(?:ing)? off|drop\w*|"
                       r"appointments?|visits?|bookings?|booked|already|existing|the one|supposed|due|badal\w*|aage|"
                       r"when (?:is|am|was|do)|what time (?:is|am|was))\b|बदल|रद्द|कैंसल|अपॉइंटमेंट|बुकिंग|पहले से|आगे|कब है", re.I)
JUST_IT = re.compile(r"(?:(?:no|ok|okay|actually|please|just|you can|then|so) )*(?:cancel|drop|scrap)(?: (?:it|that|this))?(?: (?:please|then|for now))?|"
                     r"(?:इसे |इसको |नहीं )*(?:रद्द|कैंसल|कैंसिल) (?:कर दो|कर दीजिए|करो|करें)")
# A visit made before this call: "the one I have", "my old appointment", "the visit I booked last week".
MADE_BEFORE = re.compile(r"\b(?:one|appointment|booking|visit)s? (?:that |which )?(?:i|we|he|she|they)(?:'ve|'d)?(?: have| had| already)* ?"
                         r"(?:have|had|got|made|booked)\b|\bi(?:'ve| have)? already (?:have|had|got|made|booked)\b|"
                         r"\b(?:old|existing|previous|earlier|other) (?:one|appointment|booking|visit)\b|(?:पुराना|पुरानी|पहले वाला|पहले वाली)", re.I)
CANCELS = re.compile(r"\b(?:cancel\w*|call(?:ing)? off|scrap)\b|रद्द|कैंसल|कैंसिल", re.I)
KEEPS = re.compile(r"\b(?:don'?t|do not|not|never|without)\b[^.,?!]*\b(?:cancel|call(?:ing)? off|scrap)|(?:रद्द|कैंसल|कैंसिल) (?:मत|नहीं)", re.I)
OTHER_VISIT = {"move_visit": "move my appointment", "cancel_visit": "cancel my appointment",
               "check_visit": "check my appointment"}


def asks_the_guide(text):
    """A question, in so many words, about something the hospital's guide has a page for."""
    raw = surface(text)
    return bool(("?" in text or turn_plan.ASKING.search(raw)) and
                any(g.kind == "info" and g.subject in dialogue_tools.PUBLIC for g in turn_plan.read_words(text, [], {}).goals))


def answer(db, turn, words, ctx, offered, previous, language, step, value):
    """The reply for a turn the plain readers could not take: a string, a Heard command, or None for "a question"."""
    call, text = turn.call_id, turn.text
    if os.getenv("VOCURA_LISTEN", "model") == "off":
        state.record(listen_error="off")
        return None
    if step == "name" and "?" not in text:
        found = said_name(db, call, text)
        if found:                       # "my name is meera joshi" is a name, whatever the model makes of it
            return found
    hindi = language == "hi-IN"
    lines = talk(db, call)
    # the model decides what was meant; it does not need the number itself for that
    given = "" if step == "confirm_phone" else value
    said = redact.RUN.sub(redact._number, text)
    try:
        found = model_memory.ask(db, "dialogue", text, lambda: listen.ask(step, given, lines, said, hindi),
                                 evidence={"listen": step, "talk": lines, "value": given, "v": listen.VERSION})
        meaning, line = found["meaning"], found["say"]
    except model_memory.NeedModel:
        raise
    except (ValueError, TypeError, KeyError, IndexError, httpx.HTTPError, model_gate.Busy, model_gate.Unavailable) as exc:
        # no listener this turn (slow, busy or down): the earlier conversation path takes it. Asking our question
        # again whatever was said is the one thing not to do.
        state.record(listen_error=type(exc).__name__)
        return None
    state.record(heard_as=meaning, step=step, author="model")
    if meaning in {"talk", "unknown", "confused", "wait"} and (asks_the_guide(text) or turn_plan.HOW_LONG.search(surface(text))):
        state.record(heard_as="question")
        return None                     # it names something the guide answers: "I can check that for you" is no answer
    if meaning == "no_preference" and TURNS_AWAY.search(text) and not NO_MATTER.search(text):
        meaning, line = "no", ""        # "actually no, leave it" is a no, whatever the model made of it
    if (meaning in {"wait", "talk", "unknown", "preference", "refuse", "no", "new_patient", "complaint"}
            and (step not in {"offer", "move", "cancel"} or step == "offer" and meaning == "no" and not any(day_and_time(text)))
            and "abandon" in turn_plan.read_words(text, [], {}).kinds()):
        meaning, line = "stop", ""      # "leave it, I'll do it later" ends it in so many words
        state.record(heard_as=meaning)
    if (step == "offer" and meaning in {"yes", "later", "earlier", "other_day", "wait", "talk"} and "?" not in text and not ASKS_FOR_ANY.search(text)
            and not any(day_and_time(text)) and not spoken_time.clock(text)
            and "abandon" in turn_plan.read_words(text, [], {}).kinds()):
        meaning, line = "stop", ""      # "रहने दीजिए, बाद में call करूँगी": later is when they will ring, not a later time
        state.record(heard_as=meaning)
    if meaning == "cancel_visit" and ctx.purpose == "book" and JUST_IT.fullmatch(" ".join(re.findall(r"[\w']+", text.lower()))):
        meaning, line = "stop", ""      # "cancel it" about the booking we are in the middle of
        state.record(heard_as=meaning)
    elif (meaning in {"stop", "no", "wait"} and ctx.purpose == "book" and "cancel_visit" in listen.MEANINGS[step]
            and CANCELS.search(text) and MADE_BEFORE.search(text) and not KEEPS.search(text)):
        meaning, line = "cancel_visit", ""      # and the other way round: "I need to cancel the one I have" is not about this booking
        state.record(heard_as=meaning)
    if meaning in OTHER_VISIT and not HAS_VISIT.search(text):
        # "tomorrow morning if possible" is when they want to come, not a change to a visit they already have
        meaning, line = ("preference" if any(natural.when(surface(text), datetime.now(INDIA).date())) else "talk"), ""
        state.record(heard_as=meaning)
    if meaning in OTHER_VISIT:
        # a different job: the workflow starts it from the beginning, with its own checks and its own yes
        return Heard(OTHER_VISIT[meaning])
    if step in {"confirm_phone", "confirm_name"}:
        if meaning == "yes" and not turn.interrupted and agrees(text, hedged=True):
            return Heard("yes")
        if hospital_desk.date_of_birth(text):
            return readback(step, value)    # they are one answer ahead: a date is neither a yes nor a no to a number
        if meaning in {"correction", "no"} and not only_names_someone(db, text, step):
            if fixed := corrected(db, call, step, text):
                return fixed
            if len(words.split()) == 1 and hospital_desk.answer_words(words) != "no":
                return readback(step, value)    # "अच्छा" is "I see": one such word does not throw away what they gave us
            return Heard("no")
        who = patient_named(db, [text]) if step == "confirm_phone" else None
        if who:                         # they moved on to the name: it is kept, and only the number is still open
            return f"Okay, for {who}. {readback(step, value)}"
        if meaning in {"repeat", "yes", "confused"}:
            return readback(step, value)
    if step == "offer" and meaning in {"stop", "refuse"} and text.rstrip().endswith("?") and not TURNS_AWAY.search(text):
        meaning, line = "talk", ""      # a question is not a "no thanks"
    if step == "offer":
        result = offered_answer(db, turn, meaning, offered, ctx, language)
        if result:
            if meaning == "stop" and result == LEAD["stop"][0] and lets_go(line, text):
                state.record(voiced="listen")
                return line             # the model has already said it: do not make the caller wait for a second wording
            return result
    if meaning == "no" and step in {"department", "doctor"}:
        meaning = "stop"
    if step == "offer" and meaning == "no_preference":
        return another_time(db, call, "earlier", "earliest time", offered)
    if step == "when":
        result = None
        if meaning in {"later", "earlier", "other_day", "other_doctor", "no_preference", "yes", "preference"}:
            result = another_time(db, call, meaning, text, None)
        if result:
            return result
        if meaning not in {"stop", "question"}:
            state.record(expects="preference")
    if step == "relation" and meaning not in {"question", "why", "confused", "stop", "wait"}:
        return Heard("not said")
    if step == "whose" and meaning in {"yes", "no", "for_someone"}:
        # the answer decides whose record the visit goes on: a "yes" that does not plainly say so is asked for again
        if meaning != "yes":
            return Heard("someone else")
        return Heard("yes") if agrees(text, hedged=True) else ASK[step][hindi]
    if step in {"move", "cancel"}:
        if meaning in {"no", "stop"} and len(words.split()) <= 2 and not (
                TURNS_AWAY.search(text) or KEEPS.search(text) or hospital_desk.answer_words(words) == "no"):
            meaning = "repeat"          # "केस" was a "yes" the recogniser misheard: a word that refuses nothing is asked about again
            state.record(heard_as=meaning)
        if meaning in {"no", "stop"}:
            return Heard("no")
        if meaning in {"yes", "repeat", "later", "earlier", "other_doctor", "other_day"}:
            # consent to change an existing visit is never inferred: the exact change is read out again
            return Heard("repeat")
    if step == "doctor":
        pick = doctor_wanted(db, call, text)
        if pick:
            return Heard(pick)
        if (meaning == "no_preference" or meaning == "yes" and agrees(text, hedged=True)
                or only_agrees(text) and not turn.interrupted):     # a bare "yes", whatever the model called it: a time is
            return Heard("earliest")                                # offered, and booking it needs a yes of its own
        if RANKS.search(text):          # the desk never ranks its doctors
            state.record(open_step=step)
            return ("मैं डॉक्टरों की तुलना नहीं कर सकती, सभी यहाँ मरीज़ देखते हैं। " if hindi else
                    "I can't compare the doctors, they all see patients here. ") + ASK[step][hindi]
        if meaning == "repeat":
            return doctor_choice.prompt(doctor_choice.pending_menu(db, call))
    if step == "name" and meaning in {"talk", "unknown"} and "?" not in text:
        found = given_name(db, call, text)
        if found:
            return found
    if meaning == "new_patient" and step in {"dob", "who"} and FIRST_TIME.search(text):
        return Heard("new patient")
    if meaning == "refuse" and text.rstrip().endswith("?"):
        meaning, line = "why", ""       # "what will you do with it?" asks; nobody has said no yet
    if step in WHY and meaning in {"information", "question", "talk", "unknown"} and ASKS_WHY.search(surface(text)):
        meaning, line = "why", ""       # "नंबर क्यों चाहिए?" is about the detail we just asked for, not a question for the guide
    if meaning in {"stop", "refuse"} and not TURNS_AWAY.search(text):
        meaning, line = "talk", ""      # ending or declining something needs words that say so, not just the model
    if step in DETAILS and meaning in {"wait", "talk", "unknown", "stop"} and "?" not in text and any(day_and_time(text)):
        meaning, line = "preference", ""
    elif (step in DETAILS - {"name", "confirm_name", "who"} and meaning in {"talk", "unknown", "correction", "question", "no"} and "?" not in text
            and WISHES.search(text) and natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(surface(text)))):
        meaning, line = "preference", ""    # "I want to see an eye doctor instead" was heard as talk, and the first doctor stayed
    elif step in {"phone", "phone_private"} and meaning in {"wait", "talk", "unknown", "stop"}:
        if only_agrees(text) or turn_plan.BOOK.search(surface(text)) and not HEDGES.search(text) and not TURNS_AWAY.search(text):
            meaning, line = "talk", ""  # "let's go ahead with the booking" is the opposite of waiting
    if meaning == "question" and (re.search(r"\b(?:shall i|i can|i can't|i'm|i am|i'd|i'll)\b", line, re.I)
                                  or re.search(r"[.!]\s+\S", line)):
        meaning = "talk"                # it answered the caller instead of restating their question
    if meaning == "question" and line.endswith("?") and len(line.split()) <= 20 and not hindi:
        state.record(standalone=line)   # "how much will it cost?" -> "How much is the consultation fee?"
    if step == "department" and meaning in {"no_preference", "unknown"}:
        state.aside("listen", mode="workflow", author="model")
        state.record(open_step=step)
        return NOT_SURE[hindi]
    if meaning == "question" or (step == "department" and meaning == "preference"):
        return None
    if step == "name" and meaning in {"why", "confused", "talk"} and "?" in text and WHOSE.search(text):
        state.aside("listen", mode="workflow", author="backend")
        state.record(suspended=False, open_step=step)
        return OF_THE_PATIENT[hindi]        # "my name or my mother's name?"
    if meaning == "refuse" and ctx.active and step in {"phone", "phone_private", "confirm_phone"}:
        import desk_dialogue
        state.aside("decline", mode="objection")
        state.record(suspended=True, withheld=True, exact_policy=True)
        return desk_dialogue.response(db, turn, ctx, "decline", previous, None)
    if meaning == "stop" and ctx.active:   # nothing is booked yet, so ending the draft is safe and matches what is said
        import desk_dialogue
        desk_dialogue.stop_draft(db, call, ctx)
        state.record(draft_ended=True)
    if step in DETAILS and meaning in {"preference", "for_someone"} or ANY_DOCTOR.search(surface(text)):
        note_preference(db, call, text, answering=True)
    state.aside("listen", mode="pause" if meaning == "wait" else "workflow", author="model")
    state.record(suspended=False, open_step=None if meaning == "stop" else step)
    if step in {"phone", "phone_private"} and meaning not in {"wait", "stop", "preference"}:
        rest = ask(db, call, step, hindi)
        if rest != ASK[step][hindi]:        # they have given part of the number: the model does not know that
            return rest
    if not hindi and safe_line(line, value, text) and on_step(line, step, meaning, text, lines) and not said_again(line, lines):
        state.record(voiced="listen")
        return line
    if meaning == "preference" and step in DETAILS and ctx.purpose == "book":
        return noted(db, turn, step, language)
    return draft(step, meaning, language)


WISHES = re.compile(r"\b(?:want|need|prefer|like|rather|instead|change|chahiye|chahte|dikhana|milna)\b|चाहिए|चाहते|दिखाना|मिलना", re.I)
WHOSE = re.compile(r"\b(?:my name|mine|whose|mera naam|kiska)\b|मेरा नाम|किसका", re.I)
OF_THE_PATIENT = ("The patient's own name, please, as it should be on the record.", "मरीज़ का अपना नाम बताइए, जैसा रिकॉर्ड में लिखना है।")
# what is being asked for while a booking is set up, before any time has been offered
DETAILS = frozenset({"phone", "phone_private", "dob", "new_dob", "name", "who", "whose", "confirm_phone", "confirm_name"})
TAKES_A_TIME = DETAILS | {"code", "relation"}


def keep_preference(db, turn, step, language):
    """With no listener this turn, a plain "tomorrow afternoon" or "Dr Rao, please" while details are being taken is
    still kept, or the caller would be told it was noted when it was not. None = there is nothing in it to keep."""
    raw = surface(turn.text)
    import conversation
    if step in {"dob", "new_dob"} and spoken_time.only_a_date(turn.text):
        return None                     # "4 April", without the year
    if (step not in DETAILS or turn.text.rstrip().endswith("?") or conversation.SAME_DAY.fullmatch(raw)
            or turn_plan.ASKING.search(raw) or TURNS_AWAY.search(turn.text) or turn_plan.SUFFERING.search(raw)):
        return None
    # A patient can have the same name as a doctor: while a name is being taken, a doctor's name is not a choice.
    if not (any(day_and_time(turn.text)) or ANY_DOCTOR.search(raw) or step not in {"name", "confirm_name", "who"}
            and natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(raw))):
        return None
    note_preference(db, turn.call_id, turn.text, answering=True)
    state.aside("listen", mode="workflow", author="backend")
    state.record(suspended=False, open_step=step)
    return noted(db, turn, step, language)


def noted(db, turn, step, language):
    """What was just kept, said back, with the question that is still open ("the last five digits", the date of birth)."""
    import conversation
    import main
    raw = surface(turn.text)
    lead = main.booking_progress(db, turn.call_id)
    who = db.execute("""SELECT k.clinician, k.clinician_hi FROM calls c JOIN clinics k ON k.id=c.clinic
        WHERE c.id=%s AND c.doctor_choice='named'""", (turn.call_id,)).fetchone()
    if who:         # the doctor they asked for, not only the department
        lead = f"ठीक है, मैं {who[1] or who[0]} के साथ देखती हूँ। " if language == "hi-IN" else f"Okay, I'll look for {who[0]}. "
    elif language != "hi-IN" and (at := db.execute("""SELECT k.department FROM calls c JOIN clinics k ON k.id=c.clinic
            WHERE c.id=%s AND c.doctor_choice IN ('doctor','any')""", (turn.call_id,)).fetchone()):
        lead = f"Okay, I'll look in {at[0]}. "
    if any(day_and_time(turn.text)):        # with what was kept before: "tomorrow", then "in the afternoon"
        lead = conversation.preference_reply(*db.execute("SELECT preferred_date, period FROM calls WHERE id=%s",
                                                         (turn.call_id,)).fetchone(), waitlist.wanted(db, turn.call_id)) + " "
    question = main.direct_response(db, turn.call_id, raw, None, current_question=True)
    return lead + question if question else draft(step, "preference", language)


def titled(text):
    return bool(hospital_desk.CLINICIAN_TITLE.match(hospital_desk.NAME_LEAD.sub("", text.strip())))


def said_name(db, call, text):
    """A whole name after "my name is", in words that are nothing else. It is still read back before it is kept."""
    lead = hospital_desk.NAME_LEAD.match(text.strip())
    if not lead or not re.search("name|naam|नाम", lead[0], re.I) or titled(text):
        return None
    name = hospital_desk.full_name(text.strip(" .!।"))
    if not name or any(w.lower() in CLOSED or natural.fold(w) in natural.QUESTION_VOCAB for w in name.split()):
        return None
    return Heard(f"my name is {name}")


def bare_name(text):
    """"रवि कुमार" or "amit patel" on its own: name_words looks for capital letters, which Hindi does not have and people who
    type leave out. Two to four words, none of them a word that is used to ask, answer or describe an illness; the name is
    read back before anything is kept."""
    import orchestrator
    import voice
    parts = text.strip(" .!।").split()
    if (2 <= len(parts) <= 4 and all(re.fullmatch(r"[a-z]{2,}", w) and w not in CLOSED and w not in turn_plan.STOP and w not in voice.SPEECH
                                     and natural.fold(w) not in natural.QUESTION_VOCAB and not AGREES.fullmatch(w) for w in parts)
            and not orchestrator.medical_words(text) and not turn_plan.PERSON_RX.search(text) and not turn_plan.SUFFERING.search(text)):
        return [w.capitalize() for w in parts]
    if not 2 <= len(parts) <= 4 or NOT_A_NAME.search(text) or turn_plan.PERSON_RX.search(surface(text)):
        return []
    return parts if all(re.fullmatch(r"[\u0900-\u097f]{2,}", w) and w not in turn_plan.STOP and natural.fold(w) not in natural.QUESTION_VOCAB
                        and not AGREES.fullmatch(w) for w in parts) else []


def given_name(db, call, text):
    """A name said in pieces: "Just Rohan." and then "Sharma." The first piece waits in the draft registration."""
    if titled(text):
        return None                     # "Doctor Anil Rao" names a doctor, not the patient
    lead = hospital_desk.NAME_LEAD.match(text.strip())
    if lead and re.search("name|naam|नाम", lead[0], re.I) and hospital_desk.full_name(text.strip(" .!")):
        parts = hospital_desk.full_name(text.strip(" .!")).split()      # speech arrives without capitals too
    else:
        parts = [w for w in name_words(text) if w.lower() not in CLOSED
                 and natural.fold(w) not in natural.QUESTION_VOCAB and not AGREES.fullmatch(w)] or bare_name(text)
    first = hospital_desk.session(db, call)[5]
    if first and (parts == [first] or re.search(r"\b(?:no|don't have|only|just|that's (?:it|all))\b", text, re.I) and len(parts) < 2):
        return Heard(f"my name is {first}")      # one name is a full name for many people
    if len(parts) == 1 and first:
        return Heard(f"my name is {first} {parts[0]}")
    if len(parts) == 1:
        hospital_desk.save(db, call, name=parts[0])
        state.aside("listen", mode="workflow", author="model")
        # Which half was heard is not known: "Sunita Sharma" can arrive as "Sharma" alone
        return f"Thank you. I heard {parts[0]}. Please say the first name and the last name together."
    return Heard("my name is " + " ".join(parts)) if 2 <= len(parts) <= 4 else None


PATIENT_NAME = re.compile(r"\b(?:(?P<own>my name is|i am|i'm)|for|(?:his|her|their|the|patient'?s?|whose) name is|name's|called|named|patient is) "
                          r"(?:my \w+,? )?(?P<name>[A-Z][a-z'-]+(?: [A-Z][a-z'-]+){0,2})(?![\w'-])")


NAME_HI = re.compile(r"(?:(?:हाँ|हां|जी|यह|ये|वो|वह|अपॉइंटमेंट) )*(?P<name>[\u0900-\u097f]{2,}(?: [\u0900-\u097f]{2,})?)(?: जी)? के लिए(?: (?:है|हैं|चाहिए|जी))*")
# words that are about the body or an illness are never read as a name, whatever the sentence looks like
NOT_A_NAME = re.compile(r"दर्द|बुखार|बुख़ार|खांसी|खाँसी|जुकाम|सर्दी|उल्टी|सांस|साँस|चोट|सूजन|जलन|खून|ख़ून|दवा|दवाई|गोली|इलाज|बीमारी|तकलीफ|"
                        r"जांच|जाँच|टेस्ट|रिपोर्ट|ऑपरेशन|डॉक्टर|डॉ|विभाग|आँख|आंख|कान|नाक|गला|गले|दांत|दाँत|पेट|सिर|सीने|छाती|हड्डी|घुटन|कमर|पैर|हाथ|त्वचा|दिल|"
                        r"छाले|दाने|खुजली|चक्कर|कमज़ोरी|कमजोरी|शुगर|बीपी|टीका|डिलीवरी|मुलाकात|दिखाने|मिलने|पूछने|बात|आज|कल|परसों|अभी|किस|कौन|अपने|मेरे|हमारे|उसके|इसके|उनके")


def named_hindi(text):
    m = NAME_HI.fullmatch(" ".join(re.sub(r"[।.,!?]", " ", text).split()))
    if not m or NOT_A_NAME.search(m["name"]) or someone(text) or turn_plan.PERSON_RX.search(m["name"]):
        return None
    if any(natural.fold(w) in natural.QUESTION_VOCAB for w in m["name"].split()):
        return None
    return m["name"]


def only_names_someone(db, text, step):
    """"It is for Charan", "चरण के लिए": a bare answer to a question of ours about who the patient is. The small safety model
    has called an unusual name a medical question, so for these words alone its "clinical" is not acted on. Its "urgent"
    always is, and any word about the body or an illness keeps the ordinary path."""
    if step not in {"phone", "phone_private", "confirm_phone", "who", "name"} or len(text.split()) > 7:
        return False
    return bool(named_hindi(text) or re.fullmatch(
        r"(?:(?:yes|yeah|ok|okay|it'?s|it is|that'?s|this is|the appointment is|appointment|booking),? )*for [A-Z][\w'-]+(?: [A-Z][\w'-]+)?[.!]?",
        text.strip(), re.I) and patient_named(db, [text]))


def patient_named(db, texts):
    """The patient a caller has already named in passing ("it is for Charan"), latest first, so that the desk never asks
    for it as if nobody had said it. Only a memory: a record is still found or made with the usual checks."""
    others = any(someone(text) for text in texts)
    for text in reversed(texts):
        if hindi := named_hindi(text):
            return hindi
        for m in reversed(list(PATIENT_NAME.finditer(text))):
            if m["own"] and others or re.match(r"(?:Dr|Doctor)\b", m["name"]):
                continue                # "I'm Ravi, it's for my mother" names the caller, not the patient
            parts = name_words(m["name"])
            plain_words = natural.fold(m["name"].casefold())
            if (len(parts) != len(m["name"].split()) or any(w.lower() in CLOSED or natural.fold(w) in natural.QUESTION_VOCAB
                                                            for w in parts)
                    or any(w in turn_plan.DAY_OF or w in turn_plan.PERIOD_OF for w in plain_words.split())
                    or any(natural.when("on " + plain_words, datetime.now(INDIA).date())) or hospital_desk.NOT_OFFERED.search(plain_words)
                    or natural.mentioned_clinics(doctor_choice.catalogue(db), plain_words)
                    or m["name"].split()[0] in os.getenv("HOSPITAL_NAME", "")):
                continue
            return " ".join(parts)
    return None


def named_so_far(db, call):
    return patient_named(db, [r[0] or "" for r in db.execute(
        """SELECT said FROM turns WHERE call_id=%s AND at > coalesce((SELECT next_visit FROM calls WHERE id=call_id),'-infinity')
           ORDER BY at DESC LIMIT 12""", (call,)).fetchall()][::-1])       # not the name given for the visit before


def yes_and_noise(text, name):
    """"Haan. Dermatology." to "I have the name as Sunita Sharma. Is that right?": a yes, then words that are no name at
    all, or the same name again. Another name after the yes is not a yes."""
    said = [w.casefold() for w in re.findall(r"[\w'ऀ-ॣ]+", text)]
    allowed = hospital_desk.NOT_NAMES - {"no", "nope", "not", "wrong", "sorry", "nahi", "nahin", "galat", "नहीं", "नही", "गलत"}
    return (bool(said) and said[0] in {"yes", "yeah", "yep", "yup", "haan", "haanji", "ji", "हाँ", "हां", "जी"} and "?" not in text
            and all(w in allowed or w in (name or "").casefold() for w in said))


def corrected(db, call, step, text):
    row = hospital_desk.session(db, call)
    if step == "confirm_phone":
        number = fix_number(text, row[2])
        if number and number == row[2]:
            return readback(step, hospital_desk.grouped(number))
        if number:
            hospital_desk.save(db, call, phone=number, failures=0)
            return f"I heard {hospital_desk.grouped(number)}. Is that right?"
    elif row[5] and not titled(text):
        if " ".join(name_words(text)).casefold() == row[5].casefold():
            return readback(step, row[5])        # the same name again ("Rohan Sharma, with an H")
        name = fix_name(text, row[5])
        if not name and step == "confirm_name":
            # A complete spelling correction can be uncased (including Hindi).
            # Preserve the submitted spelling, never infer an edit or confirm it.
            parts = bare_name(text)
            prior = row[5].split()
            if (parts and len(parts) == len(prior)
                    and sum(a.casefold()!=b.casefold() for a,b in zip(prior,parts)) == 1
                    and not natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(surface(text)))):
                name = hospital_desk.full_name(" ".join(parts))
        if name and name.casefold() != row[5].casefold():
            hospital_desk.save(db, call, name=name, failures=0)
            return f"I have the name as {name}. Is that right?"
    return None


def readback(step, value):
    return f"I heard {value}. Is that right?" if step == "confirm_phone" else f"I have the name as {value}. Is that right?"


WHICH_DAY = ("No problem, I haven't booked anything. Which day or time would suit you better?",
             "कोई बात नहीं, मैंने कुछ बुक नहीं किया है। आपको कौन सा दिन या समय ठीक रहेगा?")


THE_FIRST = re.compile(r"(?:(?:yes|yeah|ok|okay|sure|alright|fine|great|haan|ha|ji|theek hai|हाँ|हां|जी|ठीक है) )*"
                       r"(?:(?:i'll take|i will take|let's do|book|take|let's go with|go with) )?(?:the )?(?:very )?"
                       r"(?:first|pehla|pahla|पहला)(?: (?:one|slot|time|option|wala|वाला))?"
                       r"(?: (?:please|is fine|is good|works|works for me|sounds good|theek hai|kar do|kar dijiye|ठीक है|कर दीजिए|कर दो))*", re.I)


WHICH_ONE = re.compile(r"(?:(?:yes|yeah|ok|okay|sure|alright|haan|ha|ji|हाँ|हां|जी|ठीक है|no|nahi|नहीं) )*(?:(?:i'll take|i will take|let's do|"
                       r"book|take|let's go with|go with|i'd like|i want|what about|how about|actually) )?(?:the )?"
                       r"(?:(?P<second>second|middle|2nd|doosra|dusra|दूसरा|बीच वाला)|(?P<third>third|3rd|teesra|tisra|तीसरा)|(?P<last>last|aakhri|akhri|आखिरी|आखरी|आख़िरी))"
                       r"(?: (?:one|slot|time|option|wala|वाला))?"
                       r"(?: (?:please|is fine|is good|works|works for me|sounds good|theek hai|kar do|kar dijiye|ठीक है|कर दीजिए|कर दो|चलेगा))*", re.I)


ORDINALS = {word: at for at, group in ((0, "first 1st pehla pehle pahla पहला पहले पहली"), (1, "second 2nd doosra dusra doosre दूसरा दूसरे दूसरी"),
                                        (2, "third 3rd teesra tisra तीसरा तीसरे तीसरी"), (-1, "last aakhri akhri आखिरी आखरी आख़िरी"))
            for word in group.split()}
WITH_A_CHOICE = ONLY_YES | frozenset("""a one ones option slot time i i'll i'd will want like let's give me with wala wale wali samay de dena chahiye chaiye karna karwa hi to
वाला वाले वाली समय टाइम स्लॉट ऑप्शन दे देना दीजिएगा दीजिये चाहिए करना करवा करवाना रख रखें लीजिए ही तो मुझे मैं प्लीज़ प्लीज""".split())


def which_named(text):
    """0, 1, 2 or -1 (the last): the one time they picked by its place, said in any order: "दूसरा वाला टाइम बुक कर दो". None when
    anything else is said with it."""
    said = surface(text).split()
    picked = {ORDINALS[w] for w in said if w in ORDINALS}
    return picked.pop() if len(picked) == 1 and all(w in ORDINALS or w in WITH_A_CHOICE for w in said) else None


def option_named(db, call, text):
    """"The second one", "the last one": the workflow's own word for that option, or None when so many were not read out."""
    m, place = WHICH_ONE.fullmatch(surface(text)), which_named(text)
    if not m and not place:
        return None
    choices = db.execute("SELECT slot_choices FROM calls WHERE id=%s", (call,)).fetchone()[0]
    index = (1 if m["second"] else 2 if m["third"] else len(choices or ()) - 1) if m else place if place > 0 else len(choices or ()) - 1
    return ("option one", "option two", "option three")[index] if choices and 0 < index < len(choices) else None


# Of the times on offer. "Whoever is free first" is about the doctors, and goes to the listener.
FIRST_ONE = re.compile(r"(?:(?:हाँ|जी|haan|ji|ok|okay|ठीक है) )*(?:jo (?:bhi )?(?:sabse )?pehle (?:mile|ho|khali ho)|"
                       r"जो (?:भी )?(?:सबसे )?पहले (?:मिले|मिल जाए|हो|खाली हो))")


def takes_the_first(db, call, text, offered):
    """"Shall I book the first one?" "The first one, please.": a full yes when the first of several is what is on offer."""
    choices = db.execute("SELECT slot_choices FROM calls WHERE id=%s", (call,)).fetchone()[0]
    return bool(choices and len(choices) > 1 and choices[0] == offered
                and (THE_FIRST.fullmatch(surface(text)) or which_named(text) == 0))


AROUND_A_TIME = ONLY_YES | frozenset("""at around about by on would be better best good i'd i i'll like prefer want can could we do make what how
one slot o'clock baje bajey बजे बजेे wala वाला chalega चलेगा theek ठीक rahega रहेगा mil sakta sakti मिल सकता hai है kya क्या ka का ko को se से
have has there there's any anything something free available instead no not actually rather tomorrow today on
monday tuesday wednesday thursday friday saturday sunday somvar mangalvar budhvar guruvar shukravar shanivar ravivar aaj kal subah dopahar shaam
morning afternoon evening सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार आज कल सुबह दोपहर शाम रात""".split())


NOT_THAT = re.compile(r"\bnot\b|n't\b|\bnah[iy]n?\b|नहीं|नही|मत", re.I)
ONE_CLOCK = re.compile(r"\d{1,2}[:.]\d\d|(?<![\d:.])\d{1,2} ?(?:am|pm|a\.m|p\.m|o'?clock|baje|बजे)", re.I)


def refuses_a_time(text):
    """"Not Wednesday at 9:30", "9:30 won't work", with no other time named beside it. "No, 9:30" asks for that time."""
    return bool(NOT_THAT.search(spoken_time.strip(text))) and len(ONE_CLOCK.findall(text)) <= 1 and not re.search(r"\bwhy not\b|\?", text, re.I)


def picks_a_time(db, turn, text, offered):
    """"10:45 works for me", "what about four?" while times are on offer. The time they name is the time that counts: one of
    the times read out is chosen, the one on offer is confirmed only by a plain yes, and any other is looked up. It is never
    answered as if they had said yes to the time on offer. None when they name no exact time."""
    clock = spoken_time.clock(text)
    if not clock or clock[1] != "at" or not offered:
        return None
    import main
    day = natural.when(surface(text), datetime.now(INDIA).date())[0]
    if refuses_a_time(text):
        if clock[0] == offered.time() and day in (None, offered.date()):
            release(db, turn.call_id)   # the time is let go, so a stray "yes" cannot book it
            state.aside("listen", mode="workflow", author="backend")
            state.record(expects="preference", open_step="when")
            return WHICH_DAY[bool(re.search("[\u0900-\u097f]", text))]
        return conversation.repeat_selection(db, turn.call_id, offered)     # another of the times read out: the offer stands
    if clock[0] == offered.time() and day in (None, offered.date()):
        rest = " ".join(w for w in surface(spoken_time.strip(text)).split() if w not in {"at", "the", "one", "for", "slot"})
        return Heard("yes confirm") if (not rest or only_agrees(rest)) and not turn.interrupted else conversation.repeat_selection(db, turn.call_id, offered)
    choices = db.execute("SELECT slot_choices FROM calls WHERE id=%s", (turn.call_id,)).fetchone()[0] or []
    for index, slot in enumerate(choices):
        if slot.time() == clock[0] and slot.date() == (day or slot.date()):
            return Heard(next(name for name, at in main.OPTIONS.items() if at == index))
    return another_time(db, turn.call_id, "preference", text, offered)


def offered_answer(db, turn, meaning, offered, ctx, language):
    call, text = turn.call_id, turn.text
    asked_day, asked_period = natural.when(surface(text), datetime.now(INDIA).date())
    clock = spoken_time.clock(text)
    if meaning not in {"stop", "refuse", "question", "repeat", "cancel_visit"} and turns_to(db, call, text):
        meaning = "other_doctor"        # the name they said counts for more than the model's label
        clock = None
    if meaning == "no_preference" and (asked_day or asked_period or clock or EVENING.search(text)):
        meaning = "preference"          # they named a day or a time, whatever the model called it
        if not (clock and clock[1] == "at"):
            return another_time(db, call, meaning, text, offered)
    if clock and clock[1] == "at" and meaning in {"yes", "no", "later", "earlier", "other_day", "talk", "wait", "preference", "unknown"}:
        return picks_a_time(db, turn, text, offered)
    if (meaning in {"later", "earlier"} and not (asked_day or asked_period or clock or EVENING.search(text) or TIMING.search(text)
                                                 or AVOIDS.search(text) or TURNS_AWAY.search(text))):
        meaning = "wait"                # "I need to think about it": nothing was turned down, so the time stays on offer
    if meaning == "yes":
        # booking needs the model AND a plain agreement with nothing attached; anything else hears the offer again
        if (consents(text) and not asked_day or takes_the_first(db, call, text, offered)) and not turn.interrupted:
            return Heard("yes confirm")
        return conversation.repeat_selection(db, call, offered)
    if meaning == "repeat":
        return conversation.repeat_selection(db, call, offered)
    if meaning in {"later", "earlier", "other_day", "other_doctor"} or (
            meaning in {"no", "question", "talk"} and (asked_day or asked_period or clock or EVENING.search(text))):
        found = another_time(db, call, meaning, text, offered)
        state.record(open_step="offer")
        if found:
            return found
    if meaning in {"no", "other_day", "later"}:
        # the time is let go, so a stray "yes" cannot book it: the open question is now what would suit
        release(db, call)
        state.aside("listen", mode="workflow", author="backend")
        state.record(expects="preference", open_step="when")
        return WHICH_DAY[language == "hi-IN"]
    if meaning == "stop":
        release(db, call)
        state.aside("stop", mode="workflow", author="backend")
        # they may still name another day next ("actually no" ... "tomorrow afternoon?"): it is understood, not asked for
        state.record(open_step="when", quiet=True)
        return LEAD["stop"][language == "hi-IN"]
    if meaning in {"wait", "talk", "confused", "complaint"}:
        db.execute("UPDATE calls SET offer_expires_at=now()+interval '3 minutes' WHERE id=%s AND offered IS NOT NULL", (call,))
    return None


SOMETHING_ELSE = re.compile(r"\b(?:other|another|different|else|next|more|soon\w*|earl\w*|late\w*|free|available|availability|slots?|times?|days?|when|"
                            r"change|instead|doosr\w*|dusr\w*|aur|jaldi|kab|badal\w*|wrong|galat|not|no|"
                            r"doctors?|dr|departments?|clinics?|specialists?|vibhag)\b|दूसर|और|जल्दी|कब|समय|टाइम|खाली|बदल|गलत|नहीं|डॉक्टर|डॉ|विभाग|क्लिनिक", re.I)


def adds_nothing(db, text):
    """Words over an offered time that name no doctor, department, day or time and ask for nothing else. The offer stands:
    looking again could change the time without anybody having asked for that."""
    said = surface(text)
    rows = doctor_choice.catalogue(db)
    return not (any(natural.when(said, datetime.now(INDIA).date())) or spoken_time.clock(text) or SOMETHING_ELSE.search(said)
                or doctor_choice.named(rows, natural.fold(said)) or turn_plan.clause_reading(said, rows).depts)


BOOKS_IT = re.compile(r"\b(?:book|confirm|take)\w*\b|बुक|कन्फर्म|पक्का", re.I)


def answers_us(db, call, text, offered):
    """After "Can you hear me?": words that plainly answer the question we had open, or plainly ask about something here.
    They go on like any other sentence, with every safety check. A bare "yes" only says that they can hear."""
    words = clean(text)
    row = db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    stage = row[0] if row else None
    if (stage in {"dob", "new_dob"} and hospital_desk.date_of_birth(words)
            or stage == "phone" and hospital_desk.number_in(text)[0]
            or stage == "name" and hospital_desk.full_name(words)
            or stage in {"confirm_phone", "confirm_name"} and hospital_desk.answer_words(words) == "no"
            or offered and hospital_desk.agreed(words) and BOOKS_IT.search(words)):
        return True
    asked = turn_plan.clause_reading(surface(text), doctor_choice.catalogue(db))
    return bool(asked.depts or asked.doctors or asked.props)


def release(db, call):
    db.execute("UPDATE calls SET offered=NULL, slot_choices=NULL, offer_expires_at=NULL, wants_day=NULL WHERE id=%s", (call,))


def doctor_wanted(db, call, text):
    """"A lady doctor please": the hospital's own published detail picks the doctor, when it picks exactly one."""
    asked = ("female" if re.search(r"\b(?:lady|female|woman)\b|महिला|लेडी", text, re.I)
             else "male" if re.search(r"\b(?:male|gents?|man)\b|पुरुष", text, re.I) else None)
    if not asked:
        return None
    menu = [r[0] for r in doctor_choice.pending_menu(db, call)]
    found = db.execute("SELECT clinician FROM clinics WHERE id=ANY(%s) AND clinician_gender=%s", (menu, asked)).fetchall()
    return found[0][0] if len(found) == 1 else None


def say_again(db, turn, offered, previous, language):
    """They said yes, or "haan", over a reply that was still being spoken, and nothing is waiting for a yes. A person
    just finishes what they were saying: the open question, or the answer when it was public. None = nothing to go back to."""
    import desk_dialogue
    ctx = desk_dialogue.context(db, turn.call_id, previous, language, offered)
    step = current(db, turn, ctx, offered, previous)
    if step and step[0] in {"confirm_phone", "confirm_name"}:
        return readback(*step)          # the number or the name itself: they spoke before they had heard all of it
    if step and step[0] in ASK:
        state.aside("listen", mode="workflow", author="orchestrator")
        state.record(orchestrator="say_again", open_step=step[0], expects="preference" if step[0] == "when" else "")
        return ask(db, turn.call_id, step[0], language == "hi-IN")
    last = (state.recent(db, turn.call_id)[:1] or [{}])[0]
    if last.get("mode") == "public" and last.get("author") == "orchestrator" and previous:
        state.aside("listen", mode="public", author="orchestrator")
        state.record(orchestrator="say_again", listed=last.get("listed") or [])
        return previous
    return None


def book_with(row, doctor, text):
    """The workflow's own command for the department or doctor they chose, with any day or time they said."""
    day, period = natural.when(surface(text), datetime.now(INDIA).date())
    when = (f" on {day:%A}" if day else "") + (f" {period}" if period else "")
    return Heard(f"book an appointment with {row[2]}{when}" if doctor else f"book an appointment in {row[1]}{when}")


def about_doctor(db, turn, offered, language):
    """"Is that a lady doctor?" while a time with that doctor is on offer: the hospital publishes the answer."""
    asked = re.fullmatch(r"(?:is|so is) (?:that|it|he|she|this|the doctor|dr\.? \w+(?: \w+)?) (?:a )?(?P<w>lady|female|woman|male|man|gents?)(?: doctor)?",
                         surface(turn.text))
    row = asked and db.execute("""SELECT k.clinician, k.clinician_gender FROM calls c JOIN clinics k ON k.id=c.clinic
        WHERE c.id=%s""", (turn.call_id,)).fetchone()
    if not row or not row[1] or language == "hi-IN":
        return None
    wanted = "female" if asked["w"] in {"lady", "female", "woman"} else "male"
    lead = "Yes" if row[1] == wanted else "No"
    db.execute("UPDATE calls SET offer_expires_at=now()+interval '3 minutes' WHERE id=%s", (turn.call_id,))
    return (f"{lead}, {row[0]} is a {'woman' if row[1] == 'female' else 'man'}. "
            + conversation.repeat_selection(db, turn.call_id, offered))


def day_and_time(text):
    """The day and part of day in a sentence, also where the recogniser wrote "फ़्राडे" or "टू मारो"."""
    import conversation
    raw = surface(text)
    return natural.when(conversation.booking_time(raw) or raw, datetime.now(INDIA).date())


ANY_DOCTOR = re.compile(r"\b(?:any|either|whichever|whatever) (?:doctor|dr|one|of (?:them|those|the doctors))\b|\bwhoever\b|"
                        r"\b(?:koi bhi|kisi bhi) (?:doctor|dr)\b|(?:कोई|किसी) भी (?:डॉक्टर|डॉ)")


def note_preference(db, call, text, *, answering=False):
    """Keep the day, time or department they mentioned; it is used after the patient is identified. While they are
    answering a question about the patient (`answering`), a new day or time changes only that: the doctor stays."""
    import main
    day, period = day_and_time(text)
    raw = surface(text)
    named = natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(raw))
    if ANY_DOCTOR.search(raw) and not (day or period):
        raw = "earliest"                # "any doctor is fine": whoever is free first in the department already chosen
    elif (day or period or spoken_time.clock(text)) and not named and answering:
        waitlist.want(db, call, text)
        db.execute("""UPDATE calls SET preferred_date=coalesce(%s,preferred_date), period=coalesce(%s,period)
            WHERE id=%s""", (day, period, call))
        return
    elif (day or period) and not named and not turn_plan.DOCTOR_WORD.search(raw):
        # "kal nahi, parso subah": only when they want to come. The other words must not unsettle the doctor chosen.
        ahead = (day - datetime.now(INDIA).date()).days if day else -1
        raw = " ".join(filter(None, ({-1: "", 0: "today", 1: "tomorrow", 2: "day after tomorrow"}.get(
            ahead, f"on {day.day} {day:%B}".lower() if day else ""), period)))
    if day or period or raw == "earliest" or named:
        main.select_doctor(db, call, raw, said=text)
