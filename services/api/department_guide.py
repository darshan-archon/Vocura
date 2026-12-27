"""Public outpatient directory. A topic describes a service, never a diagnosis or an acuity score."""
import re

import doctor_choice
import natural


# Exact subject words only. No arbitrary text after a matching keyword.
TOPICS = {
    "eye": "eye eyes eyesight vision glasses spectacles aankh aankhon nazar आंख आंखों नजर चश्मा नेत्र",
    "skin": "skin hair scalp acne pimples dandruff twacha baal त्वचा स्किन बाल मुंहासे डैंड्रफ",
    "bone": "bone bones joint joints knee knees shoulder shoulders haddi ghutna ghutne ghutno jod "
            "हड्डी हड्डियों जोड़ जोड़ों घुटना घुटने घुटनों कंधा कंधे",
    "ent": "ear ears nose throat hearing kaan kan naak gala gale sunai कान नाक गला गले सुनने सुनाई",
    "child": "child children baby kids toddler bachcha bachche bacche बच्चा बच्चे बच्चों शिशु",
    "general": "general routine physical fever bukhar सामान्य जनरल बुखार",
}
BY_WORD = {natural.spelling(word): code for code, words in TOPICS.items() for word in words.split()}
FILLER = set(natural.spelling("""
a an the i my me we us our ask about for with which what who where should do can could go to see consult visit handles treats
help find need please want does deal deals is are there dr doctors specialist department clinic hospital
have has in on and or of this check checkup up test exam tests screening care would like get you tell
mujhe mere meri mera ko mein me ka ki ke liye hai hain kisko kise kis kaun konsa kaunsa kaunse se sa si
dikhana dikhau dikhaun jaun jaana jana chahiye batao batayein doctor department checkup pass paas
मुझे मेरे मेरी मेरा में को के की का लिए है हैं किस कौन सा से सी डॉक्टर डॉ विभाग दिखाना दिखाऊं जाना जाऊं
चाहिए बताएं बताइए जांच चेकअप और या तक
""").split())
CONCERNS = set(natural.spelling("""
problem problems issue issues trouble pain hurts hurt ache aching rash itching itchy fever pimples acne dandruff
dard dikkat takleef taklif pareshani bukhar दर्द तकलीफ परेशानी दिक्कत समस्या बुखार खुजली मुंहासे डैंड्रफ
""").split())
QUESTION = set("which what who where kis kaun kaunsa kaunse konsa kisko kise किस कौन".split())
UNSURE = re.compile(
    r"(?:i (?:do not|don't) know|i am not sure|i'm not sure) (?:(?:any |the )?(?:dr|doctors)|(?:which|what) "
    r"(?:dr|department)(?: to (?:see|visit|choose))?)|(?:which|what) (?:dr|department) should i (?:see|visit|choose)"
    r"|help me (?:choose|find) (?:a )?(?:dr|department)|who should i see"
    r"|(?:mujhe )?(?:nahi pata|nahin pata) (?:kis dr ko dikhana hai|kaun sa dr)"
    r"|(?:mujhe )?kis dr ko (?:dikhaun?|dikhana (?:hai|chahiye))|(?:मुझे )?(?:नहीं पता )?किस डॉक्टर को दिखा(?:ऊं|ना है|ना चाहिए)"
)
INTRO = ("You can describe the problem or say what you need checked. "
         "For example, say eye checkup, hearing test, or speak to staff.")
MISSING = "I could not find that service in the hospital directory."
CLINICAL = "Clinical question for staff"


# Reception can offer a department, never assess the complaint. Match one
# complete reason plus only administrative words. In particular, do not
# discard qualifiers (severe, sudden, after a fall), questions or denials.
VISIT_REASON = re.compile(
    r"(?<!\S)(?:(?P<skin>(?:skin|स्किन|त्वचा) (?:(?:ki|की) )?(?:allergy|allergies|एलर्जी|अलर्जी|एलरजी|rash|रैश)|"
    r"(?:acne|pimples|मुंहासे))|"
    r"head ?ache|हेडेक|सिरदर्द|(?:sir|sar|सिर|सर|head|हेड)(?: mein| me| में| मे)? (?:dard|दर्द|pain|पेन)|"
    r"(?:body|physical|physcial|बॉडी|शरीर|badan|sharir|बदन)(?: mein| me| में| मे)? "
    r"(?:aches?|pains?|dard|दर्द|पेन)|bodyaches?)(?!\S)")
# The Hindi decoder can merge the last consonant of "skin" with
# "allergy", or insert a vowel before the consonant cluster. Only a
# complete, unqualified phrase may ask the directory question.
UNCLEAR_SKIN = re.compile(
    r"(?:मुझे )?(?!स्किन (?:ए|अ)लर्जी)इ?स्?क[िी] ?न(?: ?[एअ]|े)?ल(?:र्जी|रजी)(?: है)?")
APPOINTMENT = {"appointment", "अपॉइंटमेंट", "अपॉइंटमेन्ट", "अपॉइंटमेट",
               "अपोइंटमेंट", "अपाइंटमेंट", "अपाइंटमेट"}
ADMIN = set("""
hello hi hey namaste please i'd i im i'm am have having i've got a an the some my for with
it it's is its because of and so can could would you like to me need want get give make
book booking schedule see visit consult doctor doctors doctor's dr tomorrow today morning afternoon evening in
mujhe muje meri mera mere hai hain ho raha rahi rha rhi ke ki ka liye mein me kal aaj subah
chahiye chaahiye karna karni karwani karwana kar do dikhana ko se ji
हाय नमस्ते हेलो प्लीज मुझे मेरे मेरा मेरी है हैं हो रहा रही के लिए की का को में से और
आज कल सुबह दोपहर शाम मॉर्निंग आफ्टरनून चाहिए चाहिये बुक करना करनी करवाना करवानी कर दो दीजिए दिखाना डॉक्टर जी
""".split())
DEPARTMENT = {"general": "General Medicine", "skin": "Dermatology"}
OFFER_VISIT = {code: f"Would you like to book with {name}? For medical advice, say staff."
               for code, name in DEPARTMENT.items()}


def visit_reason(text):
    """Return (directory code, explicit appointment request) or defer the entire turn."""
    text = natural.spelling(text)
    # Reuse the booking parser's bounded ASR spelling variants here too.
    # The rest of the reason and every qualifier still have to match.
    text = re.sub(rf"(?<!\S){natural.SPOKEN_APPOINTMENT}(?!\S)", "अपॉइंटमेंट", text)
    # Quiet calls returned both "इसकी नलर्जी" and "इसकीनलर्जी" for "स्किन एलर्जी".
    # Ask which service the caller wants. No substring rewriting, no booking
    # from this acoustic ambiguity and no other words allowed.
    if UNCLEAR_SKIN.fullmatch(text):
        return "skin", False
    if APPOINTMENT.intersection(text.split()):
        # Past-progressive phrasing still needs a complete, unqualified
        # reason and an explicit booking request below.
        text = re.sub(r"^(i have|i've) been having ", "i have ", text)
    # Remove only a complete directory question, never a symptom qualifier.
    text=re.sub(r" (?:which|what) (?:department|clinic) (?:handles|sees) (?:that|this|it)$","",text)
    text=re.sub(r"^(?:i'm|i am) getting (?=(?:a )?skin (?:rash|allergy)$)","i have ",text)
    match = VISIT_REASON.search(text)
    if not match:
        return None
    code = "skin" if match["skin"] else "general"
    rest = text[:match.start()] + " " + text[match.end():]
    # The directory aliases also include "medicine" and doctors' surnames.
    # Do not consume a request for medication or erase an explicit doctor.
    department = "general medicine|जनरल मेडिसिन" if code == "general" else "dermatology"
    rest = re.sub(rf"(?<!\S)(?:{department})(?!\S)", " ", rest)
    tokens = set(rest.split())
    if tokens - ADMIN - APPOINTMENT or ({"today", "aaj", "आज"} & tokens and {"tomorrow", "kal", "कल"} & tokens):
        return None
    if {"morning", "subah", "सुबह", "मॉर्निंग"} & tokens and {"afternoon", "evening", "शाम", "दोपहर", "आफ्टरनून"} & tokens:
        return None
    explicit = bool(tokens & APPOINTMENT or tokens & {"book", "बुक", "dikhana", "दिखाना"}
                    or (tokens & {"see", "consult", "visit"} and tokens & {"doctor", "dr"}))
    return code, explicit


def named_visit(db, text):
    """Remove only an exact, unambiguous same-department doctor with title."""
    if not VISIT_REASON.search(natural.spelling(text)):
        return None
    folded = natural.fold(text)
    if not re.search(r"(?<!\S)(dr|डॉ|डॉक्टर) ", folded):
        return None
    matches = doctor_choice.named(doctor_choice.catalogue(db), folded)
    if len(matches) != 1:
        return None
    row = matches[0]
    for name in (*doctor_choice.names(row), *natural.surnames(row)):
        rest, count = re.subn(rf"(?<!\S)(?:dr|डॉ|डॉक्टर) {re.escape(name)}(?!\S)", "dr", folded)
        if count == 1 and visit_reason(rest) == (row[3], True):
            return row[3], row[2].lower()
    return None


def preference(code, text):
    times = {"today", "tomorrow", "morning", "afternoon", "evening", "kal", "aaj", "subah",
             "आज", "कल", "सुबह", "दोपहर", "शाम", "मॉर्निंग", "आफ्टरनून"}
    return " ".join([DEPARTMENT[code].lower()] + [w for w in text.split() if w in times])


def classify(words, *, prompted=False):
    """A clinical answer may include directory facts only alongside a staff request."""
    # Local Hindi recognition dropped the nasal mark in "जाँच" during the
    # room probe. Accept it in this closed directory grammar only.
    text = " ".join("जांच" if word == "जाच" else word for word in natural.fold(words).split())
    if UNSURE.fullmatch(text):
        return "ask", None
    tokens = set(text.split())
    codes = {BY_WORD[t] for t in tokens if t in BY_WORD}
    if prompted:
        for code, pattern in natural.ALIAS_RE.items():
            if pattern.fullmatch(text):
                return "directory", code
    if not codes or tokens - FILLER - CONCERNS - BY_WORD.keys():
        return None
    if len(codes) > 1 and "routine" in tokens:
        codes.discard("general")
    if codes == {"child", "general"} and tokens & {"fever", "bukhar", "बुखार"}:
        codes = {"child"}
    if len(codes) > 1:
        return "review", None
    code = codes.pop()
    if tokens & CONCERNS:
        return "review", code
    if "clinic" in tokens or ("विभाग" in tokens and "में" in tokens):
        return None  # preserve the hospital's existing location and roster questions
    if prompted or tokens & QUESTION or tokens & {"test", "exam", "check", "checkup", "care", "screening", "जांच", "चेकअप"}:
        return "directory", code
    return None


def respond(db, call, match, handoff, *, browse=False):
    kind, code = match
    if kind == "ask":
        if not browse:
            clear(db, call, None)
        return INTRO
    rows = [row for row in doctor_choice.catalogue(db) if row[3] == code]
    if kind == "review":
        reply = handoff(db, call, CLINICAL)
        if not rows:
            return reply
        return reply + f" The hospital directory lists {doctor_choice.listing(rows)} in {rows[0][1]}."
    if not rows:
        return MISSING + " " + handoff(db, call, "Department needs staff confirmation")
    if browse:
        return f"The hospital directory lists {doctor_choice.listing(rows)} in {rows[0][1]}."
    clear(db, call, rows[0][0])
    return (f"The hospital directory lists {doctor_choice.listing(rows)} in {rows[0][1]}. "
            "To book, say a name or say earliest. You can also ask for staff.")


def clear(db, call, clinic):
    # This is a new question. Never let a later yes confirm a previous offer.
    db.execute("""UPDATE calls SET clinic=coalesce(%s,clinic), doctor_choice=%s, slots_asked=false,
        offered=NULL, offer_expires_at=NULL, slot_choices=NULL, wants_day=NULL WHERE id=%s""",
        (clinic, "doctor" if clinic else "department", call))

# Closed directory requests without a symptom. Never trim a trailing clause.
CHOOSE=re.compile(
    r"(?:(?:actually|please|sorry|well|so|hi) )*"
    r"(?:(?:can|could|would) you (?:please )?(?:recommend|suggest|tell me|help me decide) |"
    r"i (?:just )?want to know |i (?:do not|don't) know )?"
    r"(?:(?:which|what) (?:dr|department|specialist) (?:should i|i should|do i|to)|who should i) "
    r"(?:go to|see|consult|visit|choose)(?: for(?: (?:my|the))?(?: (?:illness|problem|condition|issue))?)?"
    r"|(?:can|could) you (?:recommend|suggest) (?:a )?(?:dr|specialist|department)(?: for (?:my|the) (?:illness|problem|condition))?")
GENERIC=re.compile(r"(?:my|the) (?:illness|problem|condition|issue)")


def directory_question(text,previous):
    from speech_rules import surface
    raw=natural.fold(surface(text))
    raw=raw.replace(" for my my ", " for my ")
    return bool(CHOOSE.fullmatch(raw) or (previous in (INTRO,DETAIL) and GENERIC.fullmatch(raw)))


DETAIL="What would you like the doctor to check? You can describe the problem in a few words so I can suggest a department."
