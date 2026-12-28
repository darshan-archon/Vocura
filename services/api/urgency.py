"""How soon a person should look at a call: four levels, in one table that a clinician can read and change.

    1  Possible emergency        rings every desk and pages phones; the caller is told to dial 112
    2  Needs prompt attention    a health matter with a worrying sign, several symptoms at once, or a call we could not read
    3  Health question           a medical question with nothing worrying in it
    4  Routine request           bookings, records, somebody who asked for a person

Level 1 is decided on the call itself, by the emergency checks (main.reply_for), and never here. Everything else is only
the order and the label staff see: nothing on this page can stop a call from reaching a person, or quieten an alarm.
CLINICAL REVIEW NEEDED before real use: which words and reasons belong to which level."""
import re

NAMES = {1: "Possible emergency", 2: "Needs prompt attention", 3: "Health question", 4: "Routine request"}

# Why the call was passed on. A reason that is not in the table counts as level 2, never lower.
REASONS = {
    "Clinical question for staff": 3,               # 2 when what they said has a sign below in it
    "Safety screening unavailable": 2, "Audio check unanswered": 2, "Unclear response to audio check": 2,
    "Repeated unclear speech": 2, "Needs staff assistance": 2,
    "Caller requested staff": 4, "Voice booking switched off": 4, "Another visit wanted after several were booked": 4,
    "Confirmation needs staff": 4,
    "Booking for someone else needs permission": 4, "Patient verification failed": 4,
    "Patient verification needs staff assistance": 4, "Patient verification requested": 4, "Patient identity correction": 4,
    "Existing patient record lookup requested": 4, "Existing registration needs verification": 4, "Patient record review requested": 4,
    "Patient record not matched": 4, "Registration needs staff assistance": 4, "Department needs staff confirmation": 4,
    "Multiple appointments need staff selection": 4, "Appointment change unconfirmed": 4, "Hospital records unavailable": 4,
    "Hospital booking system not answering": 4, "Staff took over the call": 4}

_B, _E = r"(?<![\wऀ-ॿ])", r"(?![\wऀ-ॿ])"
# Signs that should not wait behind a question about a report, in what the caller said.
WORRYING = re.compile(_B + r"(?:sudden\w*|sever\w*|worst|unbearabl\w*|getting worse|worse|high fever|very high|chest|heart|breath\w*|blood\w*|bleed\w*|faint\w*|dizz\w*|"
                      r"confus\w*|numb\w*|weak\w*|vomit\w*|swell\w*|swollen|burn\w*|injur\w*|accident|fell|fallen|pregnan\w*|baby|infant|newborn|months? old|"
                      r"seizures?|strokes?|unconscious|can(?:not|'t) (?:eat|drink|walk|stand|see|sleep)|not (?:eating|drinking|feeding)|"
                      r"achanak|khoon|behosh\w*|chakkar|ulti\w*|tez bukhar|saans|garbhvati|अचानक|तेज़? बुखार|खून|चक्कर|उल्टी\S*|साँस|सांस|छाती|सीने|सूज\S*|जल\S*|गिर\S*|चोट|कमज़?ोरी|"
                      r"गर्भ\S*|नवजात|बेहोश\S*|दौर[ेा]|लकवा)" + _E, re.I)
# One of these is ordinary. Three different ones together are not.
SYMPTOMS = [re.compile(_B + "(?:" + words + ")" + _E, re.I) for words in (
    r"fever|temperature|bukhar|बुखार", r"cough\w*|khansi|खाँसी|खांसी", r"head ?aches?|sir dard|सिर ?दर्द|सिर में दर्द", r"rash\w*|spots|चकत्ते|दाने",
    r"tired\w*|fatigue|exhausted|thak\w*|थक\S*", r"stomach|tummy|belly|pet|पेट", r"loose motions?|diarr?h\w+|dast|दस्त", r"nausea|nauseous|ji michla\w*|जी मिचला\S*",
    r"body aches?|joint pains?|badan dard|बदन दर्द", r"stiff\w*|akad\w*|अकड़\S*", r"chills|shiver\w*|thand lag\w*|कंपकंपी|ठंड लग\S*", r"thirst\w*|pyaas|प्यास",
    r"weight loss|losing weight|wazan|वज़?न", r"sore throat|throat|gala|गला|गले", r"sweat\w*|pasina|पसीन\S*", r"not hungry|no appetite|bhookh|भूख")]


def level(reason, emergency, said=()):
    """1 to 4 for a call passed on for `reason`, whose caller's last words were `said`."""
    if emergency:
        return 1
    found = REASONS.get(reason, 2)
    if found >= 3:
        words = " . ".join(said)
        if found == 3 and WORRYING.search(words) or sum(1 for symptom in SYMPTOMS if symptom.search(words)) >= 3:
            return 2
    return found
