import re
import unicodedata

CONFIRM = {"yes confirm", "confirm", "yes i confirm", "yes please confirm"}
NEW_PATIENT = re.compile(r"\b(new patient|first visit|first time here|register me|register as|registration)\b")
EXISTING_PATIENT = re.compile(
    r"\b(already registered|existing patient|registered before|not a new patient|"
    r"not (?:sure|certain) (?:if|whether) i(?:'m| am) registered)\b"
)
PROMPTS = {
    "name": "Please tell me your name. You can say, my name is, followed by your name.",
    "visit": "Is this a first consultation or a referral?",
    "support": "Would you like assistance on arrival? Say yes or no.",
}


def intake_prompt(stage, name, visit, support):
    if stage in PROMPTS:
        return PROMPTS[stage]
    assistance = "requested" if support else "not requested"
    return f"I have {name}, {visit}, arrival assistance {assistance}. Say yes confirm, change details, or cancel."


def resume_intake(db, call_id, patient, newly_verified):
    row = db.execute("""SELECT i.stage,i.preferred_name,i.visit_type,i.arrival_support,i.handling_call
        FROM intake i JOIN demo_patients p ON p.origin_call=i.call_id
        WHERE p.patient_no=%s FOR UPDATE OF i""", (patient,)).fetchone()
    if not row:
        return "There is no saved intake available for this verification."
    stage, name, visit, support, handler = row
    if newly_verified and stage != "complete":
        db.execute("""UPDATE intake SET handling_call=%s FROM demo_patients p
            WHERE p.origin_call=intake.call_id AND p.patient_no=%s""", (call_id, patient))
        return "Identity verified. Let's continue your intake. " + intake_prompt(stage, name, visit, support)
    if handler != call_id:
        return "This intake is no longer available on this call."
    return None


def intake_turn(db, turn, words, request_handoff):
    row = db.execute("""SELECT stage,preferred_name,visit_type,arrival_support,call_id,handling_call,draft_no
        FROM intake WHERE call_id=%s OR handling_call=%s FOR UPDATE""", (turn.call_id, turn.call_id)).fetchone()
    if not row:
        if EXISTING_PATIENT.search(words):
            return request_handoff(db, turn.call_id, "Existing patient record lookup requested")
        if not NEW_PATIENT.search(words):
            return None
        if db.execute("SELECT 1 FROM return_sessions WHERE call_id=%s", (turn.call_id,)).fetchone():
            return request_handoff(db, turn.call_id, "Patient record review requested")
        if db.execute("SELECT 1 FROM demo_patients WHERE origin_call=%s", (turn.call_id,)).fetchone():
            return "You already have a patient record from this call. Say speak to staff for help."
        number = db.execute("INSERT INTO intake(call_id,stage) VALUES (%s,'name') RETURNING draft_no",
                            (turn.call_id,)).fetchone()[0]
        db.execute("UPDATE calls SET offered=NULL WHERE id=%s", (turn.call_id,))
        return f"I can register you for an outpatient visit. Your draft reference is D-{number}. " + PROMPTS["name"]
    stage, name, visit, support, owner, handler, number = row
    if handler and handler != turn.call_id:
        return "This intake was transferred to another verified call."
    if stage == "complete":
        if NEW_PATIENT.search(words):
            return "Your registration is complete. Ask for the next available appointment."
        return None
    if EXISTING_PATIENT.search(words):
        return request_handoff(db, turn.call_id, "Patient record review requested")
    if words in {"save my intake", "save my draft", "pause intake", "save and exit"}:
        return (f"Your progress is saved under D-{number}. Ask reception for an intake code through your "
                "verified contact channel. On a later call say resume my intake.")
    if words in {"cancel", "cancel registration", "never mind"}:
        db.execute("DELETE FROM intake WHERE call_id=%s", (owner,))
        return "I cancelled the registration draft."
    from control.navigation import intake_edit
    if moved := intake_edit(db, turn.call_id, words, owner, stage):
        return moved
    if stage == "name":
        match = re.fullmatch(r"(?:call me|my name is) (.{1,60})", words)
        if (not match or len(match[1].split()) > 4 or not match[1][0].isalpha()
                or any(c not in "' -" and unicodedata.category(c)[0] not in "LM" for c in match[1])):
            return PROMPTS["name"]
        db.execute("UPDATE intake SET preferred_name=%s,stage='visit' WHERE call_id=%s",
                   (match[1].title(), owner))
        return PROMPTS["visit"]
    if stage == "visit":
        choices = {"first consultation": "first consultation", "a first consultation": "first consultation",
                   "referral": "referral", "a referral": "referral"}
        if words not in choices:
            return PROMPTS["visit"]
        db.execute("UPDATE intake SET visit_type=%s,stage='support' WHERE call_id=%s", (choices[words], owner))
        return PROMPTS["support"]
    if stage == "support":
        if words not in {"yes", "yes please", "no", "no thanks"}:
            return PROMPTS["support"]
        support = words.startswith("yes")
        db.execute("UPDATE intake SET arrival_support=%s,stage='review' WHERE call_id=%s", (support, owner))
    elif words in CONFIRM:
        patient = db.execute("""INSERT INTO demo_patients(origin_call) VALUES (%s)
            ON CONFLICT(origin_call) DO UPDATE SET origin_call=excluded.origin_call RETURNING patient_no""",
                             (owner,)).fetchone()[0]
        db.execute("UPDATE intake SET stage='complete' WHERE call_id=%s", (owner,))
        return ("Registration complete. Your patient number is " + " ".join(str(patient))
                + ". How can I help you today?")
    elif words in {"no", "start over", "change details"}:
        db.execute("""UPDATE intake SET stage='name',preferred_name=NULL,visit_type=NULL,arrival_support=NULL
                      WHERE call_id=%s""", (owner,))
        return PROMPTS["name"]
    return intake_prompt("review", name, visit, support)
