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
a an the i my me for with which what who where should do can could go to see consult visit handles treats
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
            if pattern.fullmatch(text) and text not in ("rao", "shah"):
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


def respond(db, call, match, handoff):
    kind, code = match
    if kind == "ask":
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
    clear(db, call, rows[0][0])
    return (f"The hospital directory lists {doctor_choice.listing(rows)} in {rows[0][1]}. "
            "To book, say a name or say earliest. You can also ask for staff.")


def clear(db, call, clinic):
    # This is a new question. Never let a later yes confirm a previous offer.
    db.execute("""UPDATE calls SET clinic=coalesce(%s,clinic), doctor_choice=%s, slots_asked=false,
        offered=NULL, offer_expires_at=NULL, slot_choices=NULL, wants_day=NULL WHERE id=%s""",
        (clinic, "doctor" if clinic else "department", call))
