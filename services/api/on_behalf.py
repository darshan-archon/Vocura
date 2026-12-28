"""Who the caller is to the patient: "it's for my son", "I'm his wife", or a visit for somebody they did not explain.

It is the caller's word and nothing more. It opens no record, and what may be done on such a word is for
permission.py to say. What is already on a patient's record (a visit they have, that they are busy at a time) is not told to somebody
who is booking for them. And staff see who they are talking to, and that nobody has checked it.

The answer is kept on the call for each patient (calls.relations): a relation ("son": the patient is the caller's son),
"of:wife" (the caller is the patient's wife), or one of
    self     the caller said it is for themselves
    other    for somebody else ("it's for Priya"), and nobody has said who: asked when a visit is booked
    unsaid   asked, and the answer named no relation
    named    picked from several on one number, and nobody has said whether it is the caller"""
import re

from psycopg.types.json import Jsonb

import relations as kin
from speech_rules import surface

ASK = "And who is the patient to you?"

MORE = {"neighbour": "neighbour neighbor padosi पड़ोसी पड़ोसन", "colleague": "colleague coworker सहकर्मी", "relative": "relative cousin's rishtedar रिश्तेदार",
        "parent": "parent parents माता-पिता", "partner": "partner boyfriend girlfriend fiance fiancee मंगेतर", "roommate": "roommate flatmate",
        "employee": "employee maid driver", "employer": "boss employer", "guardian": "guardian", "carer": "carer caregiver caretaker"}
WORDS = {word: name for name, words in MORE.items() for word in words.split()} | {
    word: name for word, name in kin.PEOPLE.items() if name != "self"}
N = "(?:" + "|".join(re.escape(w).replace(r"\-", "[- ]") for w in sorted(WORDS, key=len, reverse=True)) + ")"
_END = r"(?![\wऀ-ॿ-])"
R = rf"(?<![\wऀ-ॿ])(?P<who>{N}){_END}"
# "the child specialist" is a doctor, "my mother's number" is only a number, "my friend's son" is not the friend
NOT_THEM = rf"(?! (?:specialist|doctor|department|clinic|care|ward|health))(?!'s (?:\w+ )?(?:{N}|number|phone|mobile){_END})"
ANY = re.compile(R + NOT_THEM)
SPOKEN = (
    re.compile(rf"\b(?:for|book|register|bring|bringing|behalf of) (?:(?:my|our|the|a|an) )?(?:\w+ ){{0,2}}?{R}{NOT_THEM}"),
    re.compile(rf"\b(?:my|our) (?:\w+ ){{0,2}}?{R}{NOT_THEM}(?:'s (?:appointment|visit|booking|name|full name|date of birth|birthday|dob)\b|"
               r" (?:needs?|wants?|has|have|had|got|keeps?|should|must|cannot|can't|fell|hurt|would like|is (?:having|not|feeling|suffering|sick|ill|unwell))\b)"),
    re.compile(R + r"(?: जी| ji)? (?:(?:के लिए|को|का|की|के|ke liye|ko|ka|ki|ke)" + _END
               + r"(?! (?:नंबर|नम्बर|मोबाइल|फोन|फ़ोन|number|mobile|phone))|(?:बीमार|bimar|beemar))"))
DENIED = re.compile(rf"\b(?:not|isn't) (?:for )?(?:my |our |the )?{N}{_END}|(?<![\wऀ-ॿ]){N} (?:के लिए|ke liye) (?:नहीं|नही|nahi|nahin)")
MYSELF = re.compile(r"\b(?:myself|it's me|it is me|i am the patient|i'm the patient|(?:it's|it is|this is|that's) for me|apne liye|khud ke liye|mere khud)\b|"
                    r"अपने लिए|खुद के लिए|मैं ही|मेरे ही लिए")
ELSE = re.compile(r"\b(?:some(?:one|body) else|(?:another|other|different) (?:person|patient)|(?:his|her|their) behalf|for (?:him|her|them)|"
                  r"not (?:for )?me|kisi aur (?:ke|ka|ki|ko)|(?:unke|uske) liye)\b|किसी और (?:के|का|की|को)|(?:उनके|उसके|इनके|इसके) लिए|दूसरे मरीज")
# in answer to ASK: "I'm his wife", "main unki beti hoon" is about the caller, "my wife" about the patient
CALLER_IS = re.compile(rf"(?:\b(?:i am|i'm|we are|we're|this is) (?:(?:his|her|their|the|a|patient's|the patient's) )+|"
                       rf"(?:मैं|\bmain) (?:उनका|उनकी|उसका|उसकी|इनका|इनकी|मरीज़? का|मरीज़? की|unka|unki|uska|uski|inka|inki) ){R}")
ONLY_ME = re.compile(r"(?:(?:it's|it is|that's|for|i am|i'm|no|yes|the patient is|haan|ji|जी|हाँ|हां|मैं|main) )*(?:me|myself|self|mine|the patient|khud|खुद|मेरे लिए|mere liye)(?: (?:only|itself|hi|ही|हूँ|हूं|hoon|hun))*")


def spoken(text):
    """The relation of the patient that a sentence states in passing, "self", "other" when it is somebody it does not
    explain, or None when it says nothing about who the patient is."""
    raw = DENIED.sub(" ", surface(text or ""))
    found = [m for rx in SPOKEN for m in rx.finditer(raw)]
    if found:
        return WORDS[max(found, key=lambda m: m.start("who"))["who"].replace(" in law", "-in-law")]
    if MYSELF.search(raw):
        return "self"
    return "other" if ELSE.search(raw) else None


def answered(text):
    """The answer to ASK, "unsaid" when it names no relation."""
    raw = surface(text or "")
    if m := CALLER_IS.search(raw):
        return "of:" + WORDS[m["who"].replace(" in law", "-in-law")]
    if m := ANY.search(DENIED.sub(" ", raw)):
        return WORDS[m["who"].replace(" in law", "-in-law")]
    return "self" if MYSELF.search(raw) or ONLY_ME.fullmatch(raw) else "unsaid"


def names_a_patient(text):
    """"It's for Priya", said by somebody who is not giving their own name."""
    import steps                        # it reads this module's importers
    return bool(steps.named_hindi(text) or any(not m["own"] for m in steps.PATIENT_NAME.finditer(text)))


def of(db, call):
    """What is known about the patient this call is about now, or None."""
    return db.execute("SELECT relations->>(his_patient::text) FROM calls WHERE id=%s", (call,)).fetchone()[0]


def keep(db, call, patient, relation):
    db.execute("UPDATE calls SET relations = relations || %s WHERE id=%s", (Jsonb({str(patient): relation}), call))


def note(db, call, patient, text, shared=False):
    """Work out, once the patient is identified, what the caller has said about them since the visit before this one."""
    if db.execute("SELECT relations ? %s FROM calls WHERE id=%s", (str(patient), call)).fetchone()[0]:
        return
    said = [text] + [row[0] for row in db.execute("""SELECT said FROM turns WHERE call_id=%s AND said<>''
        AND at > coalesce((SELECT next_visit FROM calls WHERE id=call_id),'-infinity') ORDER BY at DESC""", (call,))]
    request = db.execute("SELECT request FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    said += [request[0]] if request and request[0] else []
    heard = [spoken(line) for line in said]
    found = next((h for h in heard if h and h != "other"), None) or next((h for h in heard if h), None)
    if not found and any(names_a_patient(line) for line in said):
        found = "other"                 # "it's for Priya": somebody else, and nobody has said who she is to them
    if not found and shared:
        found = "named"
    if found:
        keep(db, call, patient, found)


def someone_else(db, call):
    """The visit is, or may well be, for somebody other than the caller: their record is not talked about."""
    return of(db, call) not in (None, "self")


def words(relations):
    """For staff, as something the caller said and nobody checked: "Says they are calling for their son." "" for nothing to say."""
    known = list(dict.fromkeys(r for r in (relations or {}).values() if r not in ("self", "named", "other")))
    theirs = [f"their {r.replace('-', ' ')}" for r in known if r != "unsaid" and not r.startswith("of:")]
    callers = [r[3:].replace("-", " ") for r in known if r.startswith("of:")]
    out = []
    if theirs:
        out.append("Says they are calling for " + (theirs[0] if len(theirs) == 1 else ", ".join(theirs[:-1]) + " and " + theirs[-1]) + ".")
    if callers:
        out.append(f"Says they are the patient's {' and '.join(callers)}.")
    if "unsaid" in known:
        out.append("Calling for someone else, and did not say how they are related.")
    return " ".join(out)
