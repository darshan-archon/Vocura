"""Bounded per-call projection. Stored on the turn, under the existing call lock.

No second store of patient records, no replay of phone digits and no generated
summary that can overwrite facts. Source turns retain previous revisions.
"""
import re
import time

import dialogue_state as state
from redact import redact
from speech_rules import surface

ROLES = {
    "mother": ("mother", "mum", "mom", "mummy", "maa", "माँ", "मम्मी"),
    "father": ("father", "dad", "papa", "पापा", "पिता"),
    "self": ("myself", "for me", "mere liye", "मेरे लिए"),
    "wife": ("wife", "पत्नी"), "husband": ("husband", "पति"),
    "son": ("son", "बेटा"), "daughter": ("daughter", "बेटी"),
    "sister": ("sister", "बहन"), "brother": ("brother", "भाई"),
}
PERIODS = {"morning": ("morning", "subah", "सुबह"), "afternoon": ("afternoon", "दोपहर"),
           "evening": ("evening", "shaam", "शाम")}
DAYS = {d: (d,) for d in "monday tuesday wednesday thursday friday saturday sunday".split()}
UNCERTAIN = re.compile(r"\b(?:maybe|probably|perhaps|think|unsure|not sure|not|instead of|except|nahi|shayad)\b|नहीं|शायद")
PRIVATE = re.compile(r"\d|@|https?://|\b(?:otp|password|pin|code|dob|born|birth|named?|mrn|address|email|"
                     r"zero|one|two|three|four|five|six|seven|eight|nine|double|triple|"
                     r"i am called|i'm called|my name|this is|naam|mera naam)\b|नाम|जन्म|कोड|नंबर", re.I)


def labels(raw, vocabulary):
    padded = " " + raw + " "
    return [key for key, terms in vocabulary.items() if any(" "+v+" " in padded for v in terms)]


def preferences(raw):
    """Split only when every clause unambiguously identifies one subject."""
    roles = labels(raw, ROLES)
    if len(roles) <= 1:
        return [(roles[0] if roles else None, raw)]
    parts = re.split(r" (?:but|and|aur|lekin|और|लेकिन) ", raw)
    pairs = [(labels(part, ROLES), part) for part in parts]
    if not all(len(names) == 1 for names, _ in pairs):
        return []
    return [(names[0], part) for names, part in pairs]


def multiple_requests(text):
    raw = surface(text)
    if len(labels(raw, ROLES)) <= 1:
        return False
    return bool(labels(raw, DAYS) or labels(raw, PERIODS)
                or re.search(r"\b(?:appointment|appointments|visits|booking|slots)\b|अपॉइंटमेंट", raw))


def note_preferences(raw, subject, facts, goals, set_fact):
    for who, part in preferences(raw):
        focus = who or subject
        if focus == "ambiguous" or "?" in part or part.startswith(("when ", "is ", "what ", "can ")):
            continue
        for field, vocab in (("period", PERIODS), ("weekday", DAYS)):
            values = labels(part, vocab)
            if not values:
                continue
            key = focus+"."+field
            status = "uncertain" if len(values) > 1 or UNCERTAIN.search(part) else "stated"
            if status == "stated" and key in facts and facts[key]["value"] != values[0]:
                status = "corrected"
            set_fact(key, values[0] if status != "uncertain" else None, status)
            if multiple_requests(raw):
                goals["visit."+focus] = ["visit."+focus, "pending_information"]


def snapshot(previous):
    return (previous or {}).get("memory") or {}


def commit(db, turn, prior, stage, language, paused, seq, reply):
    """Advance only on an actual new turn. Never pass private values into the projection."""
    meta = state.snapshot()
    old = snapshot(prior)
    phase, purpose, human, booked = db.execute("""
        SELECT s.stage, s.purpose, c.paused,
        EXISTS(SELECT 1 FROM bookings b WHERE b.call_id=c.id)
        FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id WHERE c.id=%s""",
        (turn.call_id,)).fetchone()
    reset = human or paused or meta.get("mode") == "reset"
    if reset:
        old = {}
    raw = surface(turn.text)
    roles = labels(raw, ROLES)
    subject = old.get("subject", "unspecified")
    if roles and not reset:
        subject = roles[0] if len(roles) == 1 else "ambiguous"
    facts = dict(old.get("facts", {}))
    goals = dict(old.get("goals", {}))

    def set_fact(key, value, status, source="caller"):
        prev = facts.get(key, {})
        if (prev.get("value"), prev.get("status")) == (value, status):
            return
        facts[key] = dict(value=value, status=status, source=source, turn=seq,
                          revision=prev.get("revision", 0)+1, supersedes=prev.get("turn"))

    # These are tentative conversational hints only. They cannot select a patient,
    # change a booking or replace the live date/time returned by hospital tools.
    if not reset and not turn.interrupted and not meta.get("digit_edit") and "?" not in turn.text:
        note_preferences(raw, subject, facts, goals, set_fact)
    if "visit."+subject in goals:
        for key in goals:
            if key.startswith("visit."):
                goals[key] = [key, "active" if key == "visit."+subject else "paused"]
    if not human and not paused:
        if meta.get("suspended") or purpose in {"declined", "declined_book"}:
            set_fact("call.collection", "restricted", "suspended" if meta.get("suspended") else "withdrawn", "workflow")
        elif "call.collection" in facts and phase and phase != "done":
            facts.pop("call.collection")
        if purpose and phase != "done":
            goals["workflow"] = [purpose, "paused" if meta.get("suspended") or state.ordinary(meta.get("mode"))
                                  else "awaiting_caller"]
        elif "workflow" in goals:
            if booked and goals["workflow"][0] == "book":
                goals["workflow"] = ["book", "completed"]
            else:
                goals.pop("workflow")
        for topic in meta.get("topics", []):
            if topic in goals and topic not in meta.get("open", []):
                goals.pop(topic)
        for topic in meta.get("open", []):
            if len(goals) < 8:
                goals[topic] = [topic, "unresolved"]
        if meta.get("mode") == "clarify":
            goals["question"] = [(meta.get("topics") or ["unknown"])[0], "awaiting_caller"]
        else:
            goals.pop("question", None)
    # The phone remains in hospital_sessions. Version only an editable draft.
    if phase == "confirm_phone" and not reset:
        if stage != phase:
            set_fact("draft.owner", subject, "unverified", "workflow")
        if meta.get("digit_edit") == "pending":
            set_fact("draft.review", "disputed", "disputed", "workflow")
        elif meta.get("digit_edit") == "applied" or (reply.startswith("I heard ") and not meta.get("mode")):
            facts.pop("draft.review", None)
        changed = stage != phase or meta.get("digit_edit") == "applied" or (
            not meta.get("mode") and not meta.get("digit_edit"))
        if changed or "draft.phone" not in facts:
            set_fact("draft.phone", seq, "pending_confirmation", "workflow")
    else:
        for field in ("draft.phone", "draft.owner", "draft.review"):
            facts.pop(field, None)
    state.record(memory=dict(through=seq, subject=subject, facts=facts, goals=goals,
                             boundary=bool(reset)), language=language,
                 channel="typed" if turn.typed else "voice", playback="committed",
                 generated=bool(reply),
                 protected=bool(human or paused or stage in {"name","confirm_name","who","dob","new_dob","code"}
                                or meta.get("digit_edit") or meta.get("mode") in {"permission","workflow"}))


def context(db, call, text):
    """Retrieve redacted dialogue only from conversational turns, stopping at a reset.

    Omit readbacks, account lookups, clinical handoffs and source passages.
    Old public facts are fetched again, never copied out of previous answers.
    """
    start = time.monotonic()
    rows = db.execute("""SELECT dialogue,said,reply FROM turns WHERE call_id=%s
                         ORDER BY at DESC LIMIT 8""", (call,)).fetchall()
    memory = snapshot(rows[0][0]) if rows else {}
    recent = []
    for meta, said, reply in rows:
        if not meta or snapshot(meta).get("boundary"):
            break
        if meta.get("protected", True) or not state.ordinary(meta.get("mode")):
            continue
        # Redaction at a digit prompt can mask even a whole detour. Keep
        # the safe assistant question, never reconstruct the masked input.
        if not said or PRIVATE.search(said) or "(" in said or redact(said) != said:
            said = None
        # A tool result in history is a reference, never today's evidence.
        answer = None
        if meta.get("playback") in {"interrupted", "suppressed"}:
            answer = "[interrupted]"
        elif meta.get("mode") == "public":
            answer = "/".join(meta.get("topics", [])[:3])
        elif meta.get("author") == "model" and reply and not PRIVATE.search(reply) and not reply.startswith("I heard "):
            answer = reply[:115]
        if state.snapshot().get("interrupted") and not recent:
            answer = "[interrupted]"
        if not said and not answer:
            continue
        recent.append([said[:105] if said else None, answer])
        if len(recent) == 3:
            break
    roles = labels(surface(text), ROLES)
    subject = (roles[0] if len(roles) == 1 else "ambiguous") if roles else memory.get("subject")
    if subject == "ambiguous":
        recent = []  # Never merge two people's histories into the same request.
    facts = {key: [v["status"], v["value"] if v["source"] == "caller" else None, v["turn"]]
             for key,v in memory.get("facts", {}).items()
             if key.startswith(("call.", "draft.", str(subject)+"."))}
    state.record(context_ms=round((time.monotonic()-start)*1000, 2), context_turns=len(recent))
    return {k:v for k,v in dict(history=recent[::-1], subject=subject, facts=facts,
                                 goals=list(memory.get("goals", {}).values())).items() if v}


# A correction never identifies a patient. Only the unconfirmed phone draft
# can be replaced. A separate readback is still required for any lookup.
ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
EDIT = re.compile(
    r"(?:(?:actually|please|sorry|can you|could you|i think i gave you the wrong number) )*"
    r"(?:change|replace|correct|fix) (?:the )?(?P<position>" + "|".join(ORDINAL) + r") digit"
    r"(?: (?:of|in) (?:my|the) (?:phone |mobile )?number(?: i gave you(?: earlier)?)?)?"
    r"(?: (?:to|with) (?P<digit>[a-z]+|[0-9]))?")
ASK_DIGIT = "What should that digit be?"
ASK_AGAIN = "Please repeat the full number so I can check it with you."


def edit_draft(db, turn, ctx):
    import hospital_desk
    if ctx.field != "confirm_phone" or ctx.suspended or ctx.declined:
        return
    text = surface(turn.text)
    prior = state.recent(db, turn.call_id)[0]
    memory = snapshot(prior)
    facts = memory.get("facts", {})
    if "draft.review" in facts and hospital_desk.confirms_identity(ctx.field, text):
        # A "yes" after a disputed draft cannot trigger lookup, even after
        # a topic switch. Start over with a clean, unverified phone field.
        hospital_desk.save(db, turn.call_id, stage="phone", phone=None, failures=0)
        state.record(digit_edit="withdrawn", mode="workflow")
        return ASK_AGAIN
    if turn.interrupted:
        return
    match = EDIT.fullmatch(text)
    if not match and ctx.expects != "replacement_digit":
        return
    pending = prior.get("digit_position")
    if not match and (not pending or not re.fullmatch(r"[a-z]+|[0-9]", text)):
        return
    literal = match["digit"] if match else text
    digit = hospital_desk.WORD_DIGITS.get(literal, literal)
    if literal and not re.fullmatch(r"[0-9]", digit):
        return
    # No inferred positions, verified profiles, aliases or cross-subject edits.
    row = db.execute("""SELECT s.phone, s.updated_at::text FROM hospital_sessions s
        JOIN calls c ON c.id=s.call_id WHERE s.call_id=%s AND s.stage='confirm_phone'
        AND c.his_patient IS NULL AND NOT c.identity_disputed AND NOT c.paused
        AND s.patient IS NULL AND s.code_digest IS NULL FOR UPDATE OF s""", (turn.call_id,)).fetchone()
    owner = facts.get("draft.owner", {}).get("value")
    if not row or not row[0] or len(row[0]) != 10 or not owner or owner == "ambiguous" or owner != memory.get("subject"):
        state.record(digit_edit="pending", mode="workflow")
        return ASK_AGAIN
    if not match and (prior.get("draft_version") != row[1] or
                      prior.get("playback") in {"interrupted", "suppressed"}):
        return ASK_AGAIN
    position = ORDINAL.index(match["position"])+1 if match else pending
    if not digit:
        state.record(digit_edit="pending", digit_position=position, draft_version=row[1],
                     expects="replacement_digit", mode="workflow")
        return ASK_DIGIT
    corrected = row[0][:position-1] + digit + row[0][position:]
    if corrected[0] not in "6789":
        state.record(digit_edit="pending", mode="workflow")
        return ASK_AGAIN
    hospital_desk.save(db, turn.call_id, phone=corrected, failures=0)
    state.record(digit_edit="applied", mode="workflow")
    return f"I heard {hospital_desk.grouped(corrected)}. Is that right?"
