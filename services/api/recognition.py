"""Match the patient when reception needs a record. Only a confirmed synthetic demo accepts MRN alone.
No signed-in identity is attached to a public enquiry or automatically inherited by a family booking.
"""
import re

from fastapi import HTTPException

import audit
import hospital_link
import limits
import on_behalf
import permission
import v4
from speech_rules import surface


def visitor(request, channel):
    """Only a verified bearer supplied for this web admission. Public calls also work after sign-in expires."""
    auth = request.headers.get("authorization")
    if channel == "web" and auth and hospital_link.connected():
        try:
            return v4.visitor(auth)["subject"]
        except HTTPException:
            return None
    return None


def bind(db, call, subject, appointment_id=None):
    """Snapshot only the current link version. A later relink never switches an active call to someone else."""
    if not subject:
        return
    db.execute("""INSERT INTO call_accounts(call_id,subject,linked_at,expires_at,appointment_id)
        SELECT %s,a.subject,a.linked_at,least(now()+interval '10 minutes',
            (SELECT min(expires_at) FROM account_sessions WHERE subject=a.subject)),%s
        FROM account_patients a
        WHERE a.subject=%s AND (a.checked='code' OR %s)""",
        (call, appointment_id, subject, permission.demo_enabled()))


def _link(db, call):
    return db.execute("""SELECT p.his_patient,p.mrn,p.checked,a.appointment_id FROM call_accounts a
        JOIN calls c ON c.id=a.call_id
        JOIN account_patients p ON p.subject=a.subject AND p.linked_at=a.linked_at
        WHERE a.call_id=%s AND a.expires_at>clock_timestamp() AND c.channel='web' AND NOT c.identity_disputed
        AND c.closed_at IS NULL AND NOT c.paused AND (c.his_patient IS NULL OR c.his_patient=p.his_patient)
        AND c.next_visit IS NULL AND coalesce(c.relations->>(p.his_patient::text),'self')='self'""", (call,)).fetchone()


def selected_visit(db, call, patient):
    """Navigation hint only. The caller must still be authorized for the exact visit and operation."""
    row = _link(db, call)
    if row and row[0] == patient and (row[2] == "code" or permission.synthetic_hospital()):
        return row[3]
    return None


FAILED = (hospital_link.Disabled, hospital_link.Refused, hospital_link.Unreachable)


def _find(mrn, line=None):
    if not re.fullmatch(r"[0-9]{7,12}", mrn):
        return None
    result = hospital_link.check("/patients/recognize", {"mrn": mrn, "line": line})
    card = result.get("patient")
    if (isinstance(card, dict) and type(card.get("id")) is int and card["id"] > 0
            and type(card.get("age")) is int and 0 <= card["age"] <= 130):
        return card
    return None


def _linked(db, call):
    row = _link(db, call)
    if row and (row[2] == "code" or permission.synthetic_hospital()):
        try:
            card = _find(row[1])
        except FAILED:
            return None
        if card and card["id"] == row[0]:
            return card
    return None


def linked_patient(db, call):
    card = _linked(db, call)
    return card["id"] if card else None


LABEL = re.compile(r"(?<![\wऀ-ॿ])(?:(?:patient|hospital|पेशेंट|मरीज़?|मरीज) (?:id|i d|number|no|नंबर|आईडी|आई डी)|"
                   r"my id|mera id|मेरी आईडी|mrn|m r n|uhid|यूएचआईडी|एमआरएन)(?: is| hai| है)?(?: |$)")
FORGOT = re.compile(r"\b(?:forgot|forgotten|lost|don't know|do not know|can't remember|don't remember|"
                    r"don't have|do not have|no id|no patient id|no mrn|yaad nahi|nahi pata|bhool gaya)\b|"
                    r"याद नहीं|नहीं पता|भूल ग")
NEW = re.compile(r"\b(?:new patient|first (?:time|visit)|register me|not registered|unregistered|pehli baar|naya patient)\b|"
                 r"पहली बार|नया मरीज़?|नया मरीज")
RETURNING = re.compile(r"\b(?:already registered|returning patient|existing patient|i(?:'ve| have) (?:been|visited) here before|"
                       r"pehle (?:bhi )?aa(?:ya|yi) hu|pehle se registered)\b|पहले से रजिस्टर|पुरान[ाी] मरीज़?")
HAS_ID = re.compile(r"(?:yes )?i (?:know|have|only have) (?:my |the )?(?:patient (?:id|number)|mrn|hospital id)|"
                    r"(?:mujhe |mera )?patient (?:id|number) (?:pata )?hai|मुझे (?:पेशेंट|मरीज़?) (?:आईडी|नंबर) पता है")
DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))
DIGITS.update(zip("शून्य एक दो तीन चार पांच छह सात आठ नौ".split(), "0123456789"))
DIGITS.update(zip("zero ek do teen chaar paanch chhe saat aath nau".split(), "0123456789"))
DIGITS.update({"oh": "0", "जीरो": "0", "पाँच": "5", "छः": "6", "char": "4", "panch": "5"})


def _number(text, *, whole=False):
    pieces, count = [], 1
    for token in text.split():
        if token in ("double", "triple"):
            count = 2 if token == "double" else 3
            continue
        if token.isdecimal():
            value = "".join(str(int(c)) for c in token)
        elif token in DIGITS:
            value = DIGITS[token]
        elif whole:
            return None
        else:
            break
        if count > 1 and len(value) != 1:
            return None
        pieces.append(value * count)
        count = 1
    result = "".join(pieces)
    return result if 7 <= len(result) <= 12 and count == 1 else None


def patient_id(text):
    """Require an explicit label in free speech. Never combine dates, phone numbers or codes with an ID."""
    raw = surface(text or "")
    labels = list(LABEL.finditer(raw))
    if len(labels) == 1 and not FORGOT.search(raw):
        return _number(raw[labels[0].end():])
    return None


def _without_ids(raw):
    # Keep the scheduling request even for a spoken ID in the middle of a sentence.
    for label in reversed(list(LABEL.finditer(raw))):
        tail = raw[label.end():].split()
        count = 0
        for token in tail:
            if token not in DIGITS and token not in {"double", "triple"} and not token.isdecimal():
                break
            count += 1
        if count:
            raw = raw[:label.start()] + "(patient ID) " + " ".join(tail[count:])
    return raw.strip()


def transcript(text, prompt=""):
    """Hide unverified identifiers without losing the appointment request for reception."""
    from redact import redact
    raw = surface(text or "")
    if LABEL.search(raw):
        masked = _without_ids(raw)
        if masked != raw:
            return redact(masked, prompt)
    if any(q in (prompt or "") for q in (ASK, ASK_HI, SEVEN)):
        from hospital_desk import ASK_PHONE
        number = _number(raw, whole=True)
        if number and len(number) == 7:
            return "(patient ID)"
        # A caller may pause halfway through a mobile number. Mask even the first few digits.
        prompt = ASK_PHONE
    return redact(text, prompt)


ASK = "Could I have your patient ID or registered mobile number?"
ASK_HI = "अपनी मरीज़ आईडी या रजिस्टर्ड मोबाइल नंबर बताइए।"
SEVEN = "Is that your patient ID? For a mobile number, say the last 3 digits."
MOBILE = "What's the patient's registered mobile number?"
MOBILE_HI = "मरीज़ का रजिस्टर्ड मोबाइल नंबर क्या है?"
CODE = "If the ID matches, a code will go to the registered mobile. "
CODE_HI = "आईडी मिलने पर रजिस्टर्ड मोबाइल पर कोड आएगा। कृपया छह अंकों का कोड बताइए।"


def _adopt(db, turn, purpose, language, handoff, card, method, phone=None):
    """Use the same adult/child, family, resume and operation checks as the DOB path."""
    import hospital_desk as desk
    call, patient = turn.call_id, card["id"]
    desk.save(db, call, recognition=None, phone=phone, edit_patient=None, candidates=[])
    permission._keep(db, call, patient, child=card["age"] < permission.ADULT, account=method == "account")
    audit.record(db, call, "hospital.lookup", method=method, matches=1)
    return desk.identified(db, turn, turn.text, language, handoff, purpose, patient, card.get("first_name", ""), greet=False)


def _fallback(db, call, language):
    import hospital_desk as desk
    desk.save(db, call, recognition="mobile", phone=None)
    return MOBILE_HI if language == "hi-IN" else MOBILE


def _challenge(db, turn, purpose, language, handoff, mrn, line, *, typed=False):
    """A wrong MRN, a suppressed SMS and a successful challenge give the same public answer."""
    import hospital_desk as desk
    call = turn.call_id
    if not limits.hit(db, limits.digest("recognition", str(call)), 3, 900):
        return _fallback(db, call, language)
    demo = permission.synthetic_hospital()
    if demo and not typed:
        supplied, _ = desk.number_in(_without_ids(surface(turn.text)))
        if supplied:
            line, typed = supplied, True
    try:
        card = _find(mrn, line)
    except FAILED:
        return _fallback(db, call, language)
    if demo:
        # Caller ID is incidental. A deliberately supplied, conflicting number still needs checking.
        if card and (not typed or card.get("same_line") is True):
            matched_line = line if card.get("same_line") is True else None
            return _adopt(db, turn, purpose, language, handoff, card, "demo", matched_line)
        if not typed:
            return _fallback(db, call, language)
        # Continue the ordinary phone + DOB fallback without asking for this number again.
        desk.save(db, call, recognition="mobile", phone=line, stage="confirm_phone")
        return f"I heard {desk.grouped(line)}. Is that right?"
    # Invalid IDs leave neither an active digest nor a patient. Keep the same expiry and retry behaviour.
    desk.save(db, call, stage="code", recognition="code:" + mrn, phone=None, failures=0, patient=None,
              code_digest=None, candidates=[])
    db.execute("UPDATE hospital_sessions SET code_until=now()+interval '5 minutes' WHERE call_id=%s", (call,))
    if card:
        try:
            desk.send_code(db, call, card["id"], language)
        except FAILED:
            pass
        else:
            # Keep the unverified candidate out of the active patient field, including on edits and handoff.
            desk.save(db, call, recognition=f"code:{mrn}:{card['id']}")
    return CODE_HI if language == "hi-IN" else CODE + desk.ASK_CODE


def pending(marker):
    """The candidate can be used only to verify the code, not as the call's patient."""
    match = re.fullmatch(r"code:([0-9]{7,12}):([1-9][0-9]*)", marker or "")
    return int(match[2]) if match else None


def resend(db, call, language, handoff):
    """Retry without letting the public response reveal whether an ID exists."""
    import hospital_desk as desk
    row = db.execute("""SELECT recognition,failures,code_until>clock_timestamp() FROM hospital_sessions
        WHERE call_id=%s AND stage='code' AND recognition LIKE 'code:%%'""", (call,)).fetchone()
    if not row:
        return None
    marker, failures, current = row
    if failures or not current or not limits.hit(db, limits.digest("recognition", str(call)), 3, 900):
        return handoff(db, call, "Patient verification needs staff assistance")
    patient = pending(marker)
    desk.save(db, call, code_digest=None)
    db.execute("UPDATE hospital_sessions SET code_until=now()+interval '5 minutes' WHERE call_id=%s", (call,))
    if patient:
        try:
            card = _find(marker.split(":")[1])
            if card and card["id"] == patient:
                desk.send_code(db, call, patient, language)
        except FAILED:
            pass
    return CODE_HI if language == "hi-IN" else CODE + desk.ASK_CODE


def expired(db, call):
    """A revoked or replaced account cannot authorize later reads or writes on this call."""
    adopted = db.execute("""SELECT standing->(his_patient::text)->>'account' FROM calls
        WHERE id=%s""", (call,)).fetchone()
    return bool(adopted and adopted[0] == "true" and linked_patient(db, call) is None)


def _guard(db, call, partial=None):
    """Never replace an existing patient, an edit, a disputed identity or a second patient's draft."""
    return db.execute("""SELECT c.line_number,h.recognition FROM calls c JOIN hospital_sessions h ON c.id=h.call_id
        WHERE c.id=%s AND c.closed_at IS NULL AND NOT c.identity_disputed AND NOT c.paused
        AND c.his_patient IS NULL AND h.stage='phone' AND h.patient IS NULL AND h.edit_patient IS NULL
        AND h.recognition IS DISTINCT FROM 'blocked' AND h.draft_kind IS NULL
        AND h.other_than IS NULL AND c.next_visit IS NULL
        AND (h.phone IS NULL OR (h.phone=%s AND h.recognition='ask' AND length(h.phone)=7
        AND h.updated_at>now()-interval '60 seconds'))""", (call, partial)).fetchone()


def _another(db, call, text):
    if on_behalf.spoken(text) not in (None, "self") or on_behalf.names_a_patient(text):
        return True
    return any(on_behalf.spoken(line) not in (None, "self") or on_behalf.names_a_patient(line)
               for (line,) in db.execute("SELECT said FROM turns WHERE call_id=%s AND said<>''", (call,)))


def begin(db, call_turn, purpose, request, language, handoff):
    """Called only for a fresh patient lookup, never as a new workflow on a public question."""
    import hospital_desk as desk
    call = call_turn.call_id
    row = _guard(db, call)
    if not row or row[1] or purpose not in {"book", "check", "reschedule", "cancel", "report", "bill", "queue", "identify"}:
        return None
    raw = surface(call_turn.text or request or "")
    if NEW.search(raw) or desk.NEW_REQUEST.fullmatch(raw):
        return None
    mrn = patient_id(raw)
    if mrn and request:
        desk.save(db, call, request=transcript(request))
    if not mrn and (mobile := desk.number_in(raw)[0]):
        if purpose == "book" and not LABEL.search(raw):
            return _mobile_lookup(db, call_turn, mobile, purpose, handoff)
        return None
    if not row[0] and not _another(db, call, raw):
        card = _linked(db, call)
        if card:
            if not LABEL.search(raw) or (mrn and (current := _link(db, call)) and current[1] == mrn):
                return _adopt(db, call_turn, purpose, language, handoff, card, "account")
    if mrn:
        return _challenge(db, call_turn, purpose, language, handoff, mrn, row[0])
    if FORGOT.search(raw) and LABEL.search(raw):
        return _forgot(db, call, language, row[0], purpose, handoff)
    desk.save(db, call, recognition="ask")
    return ASK_HI if language == "hi-IN" else ASK


def _forgot(db, call, language, line, purpose, handoff):
    import hospital_desk as desk
    if not line:
        return _fallback(db, call, language)
    desk.save(db, call, recognition="mobile", phone=line)
    return desk.look_up(db, call, line, purpose, handoff)


def _mobile_lookup(db, turn, mobile, purpose, handoff):
    """A complete number can go straight to the same private DOB check. It proves nothing alone."""
    import hospital_desk as desk
    if turn.interrupted or turn.late or turn.language_uncertain:
        return None
    desk.save(db, turn.call_id, recognition="mobile", phone=mobile, born_part=None, failures=0)
    return desk.look_up(db, turn.call_id, mobile, purpose, handoff)


def correct_mobile(db, turn, phone, language, handoff):
    """At the DOB fallback the caller can still correct the number or supply a patient ID."""
    import hospital_desk as desk
    import reception_memory
    import steps
    raw = surface(turn.text)
    mrn = patient_id(raw)
    mobile = desk.number_in(raw)[0] if not LABEL.search(raw) else None
    tail = steps.fix_number(raw, phone) if steps.TAIL_COUNT.search(raw) else None
    one = None if turn.interrupted else reception_memory.EDIT.fullmatch(raw)              # "change the fourth digit", with or without the right one
    if not (mrn or mobile or tail or one) or not db.execute("""SELECT 1 FROM hospital_sessions h JOIN calls c ON c.id=h.call_id
            WHERE h.call_id=%s AND h.recognition='mobile' AND h.stage='dob' AND h.purpose='book'
            AND h.patient IS NULL AND h.other_than IS NULL AND h.edit_patient IS NULL AND h.draft_kind IS NULL
            AND c.his_patient IS NULL AND NOT c.paused AND NOT c.identity_disputed AND c.next_visit IS NULL""",
            (turn.call_id,)).fetchone():
        return None
    if mrn:
        desk.save(db, turn.call_id, stage="phone", candidates=[], born=None, born_part=None, phone=None)
        return _challenge(db, turn, "book", language, handoff, mrn, phone, typed=True)
    if one and not tail:
        place, digit = reception_memory.ORDINAL.index(one["position"]), one["digit"] or ""
        digit = desk.WORD_DIGITS.get(digit, digit)
        if re.fullmatch("[0-9]", digit) and len(phone) == 10:
            tail = phone[:place] + digit + phone[place + 1:]
        if not tail or tail[0] not in "6789":
            desk.save(db, turn.call_id, stage="phone", phone=None, failures=0, candidates=[], born=None, born_part=None)
            return reception_memory.ASK_AGAIN
    if tail:
        return review_correction(db, turn.call_id, tail)
    return _mobile_lookup(db, turn, mobile, "book", handoff)


def review_correction(db, call, corrected):
    import hospital_desk as desk
    # Retire the previous lookup before accepting replacement digits.
    desk.save(db, call, stage="confirm_phone", phone=corrected, failures=0,
              candidates=[], born=None, born_part=None)
    return f"I heard {desk.grouped(corrected)}. Is that right?"


def reply(db, call_turn, words, language, handoff, purpose, phone):
    import hospital_desk as desk
    if phone and len(phone) != 7:
        return None
    raw = surface(call_turn.text or words)
    call = call_turn.call_id
    row = _guard(db, call, phone)
    if not row:
        return None
    line, mode = row
    if phone:
        if desk.agreed(words) or LABEL.fullmatch(raw):
            return _challenge(db, call_turn, purpose, language, handoff, phone, line)
        if not patient_id(raw):
            return None
    if mrn := patient_id(raw):
        return _challenge(db, call_turn, purpose, language, handoff, mrn, line)
    if mode in (None, "ask") and (RETURNING.search(raw) or HAS_ID.fullmatch(raw)) and not desk.number_in(raw)[0]:
        desk.save(db, call, recognition="ask")
        return ASK_HI if language == "hi-IN" else ASK
    if mode in ("ask", "mobile") and purpose == "book" and not NEW.search(raw):
        if ((mobile := desk.phone_number(words)) and not LABEL.search(raw)
                and mobile in (desk.number_in(raw)[0], _number(raw, whole=True))):
            return _mobile_lookup(db, call_turn, mobile, purpose, handoff)
    if mode == "ask":
        if FORGOT.search(raw) or desk.NO.fullmatch(raw):
            return _forgot(db, call, language, line, purpose, handoff)
        number = _number(raw.removesuffix(" है").removesuffix(" hai"), whole=True)
        if number and len(number) == 7:
            if number[0] in "6789":
                desk.save(db, call, phone=number)
                return SEVEN
            return _challenge(db, call_turn, purpose, language, handoff, number, line)
        if desk.phone_number(raw) or NEW.search(raw):
            desk.save(db, call, recognition="mobile")
            return None
        if LABEL.search(raw):
            return _fallback(db, call, language)
    return None


def finish_code(db, call_turn, words, language, handoff, purpose, patient):
    """Only after the existing call-, patient- and purpose-bound code check succeeds."""
    import hospital_desk as desk
    call = call_turn.call_id
    row = db.execute("""SELECT recognition FROM hospital_sessions WHERE call_id=%s AND patient IS NULL
        AND code_digest='verified' AND recognition LIKE 'code:%%'""", (call,)).fetchone()
    if not row:
        desk.save(db, call, stage="failed", recognition=None, patient=None, code_digest=None, code_until=None)
        return handoff(db, call, "Patient verification needs staff assistance")
    try:
        card = _find(row[0].split(":")[1])
    except FAILED:
        card = None
    if not card or card["id"] != patient or pending(row[0]) != patient:
        desk.save(db, call, stage="failed", recognition=None, patient=None, code_digest=None, code_until=None)
        return handoff(db, call, "Patient verification needs staff assistance")
    permission.confirmed(db, call, patient)
    return _adopt(db, call_turn, purpose, language, handoff, card, "code")
