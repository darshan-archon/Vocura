"""Bounded per-call projection. Stored on the turn, under the existing call lock.

No second store of patient records, no replay of phone digits and no generated
summary that can overwrite facts. Source turns retain previous revisions.
"""
import re
import time

import dialogue_state as state
from redact import READBACK, redact
from speech_rules import surface

ROLES = {
    "mother": ("mother", "mum", "mom", "mummy", "maa", "माँ", "मम्मी"),
    "father": ("father", "dad", "papa", "पापा", "पिता"),
    "self": ("myself", "for me", "mere liye", "मेरे लिए"),
    "wife": ("wife", "पत्नी"), "husband": ("husband", "पति"),
    "son": ("son", "बेटा"), "daughter": ("daughter", "बेटी"),
    "sister": ("sister", "बहन"), "brother": ("brother", "भाई"),
}
# A qualified role is a conversational label only, never a verification grant.
# Preserve the modifier without also matching the unqualified role.
QUALIFIED = {age+" "+role: tuple(word+" "+noun for noun in ROLES[role] for word in variants)
             for role in ("son","daughter","sister","brother")
             for age,variants in (("elder",("elder","older")),("younger",("younger",)))}
PERIODS = {"morning": ("morning", "mornings", "subah", "सुबह"), "afternoon": ("afternoon", "afternoons", "दोपहर"),
           "evening": ("evening", "evenings", "shaam", "शाम")}
DAYS = {d: (d,) for d in "monday tuesday wednesday thursday friday saturday sunday".split()}
UNCERTAIN = re.compile(r"\b(?:maybe|probably|perhaps|think|unsure|not sure|not|instead of|except|nahi|shayad)\b|नहीं|शायद")
PRIVATE = re.compile(r"\d|@|https?://|\b(?:otp|password|pin|code|dob|born|birth|named?|mrn|address|email|"
                     r"zero|one|two|three|four|five|six|seven|eight|nine|double|triple|"
                     r"i am called|i'm called|my name|this is|naam|mera naam)\b|नाम|जन्म|कोड|नंबर", re.I)


def labels(raw, vocabulary):
    padded = " " + raw + " "
    chosen = []
    if vocabulary is ROLES:
        for key, forms in QUALIFIED.items():
            for form in forms:
                if " "+form+" " in padded:
                    chosen.append(key)
                    padded = padded.replace(" "+form+" ", " ")
    return list(dict.fromkeys(chosen + [key for key, terms in vocabulary.items()
                                 if any(" "+v+" " in padded for v in terms)]))


def stated_pairs(text):
    """Extract explicit role/period statements before a recall request.

    A question about a possible time, or two roles sharing one unclear
    modifier, is never itself an affirmative preference. Keep only labels.
    """
    pieces = re.split(r"[.!?।;]+", text.lower())
    if not re.search(r"\b(?:remember|note|keep in mind|yaad)\b|याद", text.lower()):
        return {}
    result = {}
    for piece in pieces:
        part = re.sub(r"(?<=\w)'s\b", " is", surface(piece))
        if not labels(part, PERIODS):
            continue
        if (UNCERTAIN.search(part) or re.search(
                r"\b(?:if|whether|can i|can we|can my|would|will|could|which|who|what|might|"
                r"can't|cannot|never|don't|won't|avoid|or|is my|does|should|instead|kya|ya)\b|क्या|या ", part)):
            return {}
        for role, clause in preferences(part):
            values = labels(clause, PERIODS)
            if not role or role in result or len(values) != 1 or not re.search(
                    r"\b(?:prefers?|wants?|needs?|free|available|can only|chahiye|pasand)\b|पसंद|चाहिए", clause):
                return {}
            result[role] = values[0]
    return result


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


def corrected_subject(raw):
    """Resolve an explicit positive subject followed by a negated one.
    A memory label only. Never change a verified patient or a workflow field.
    """
    before, sep, after = raw.partition(" not ")
    if not sep or not re.search(r"\b(?:for|meant|actually|instead|sorry)\b", before):
        return None
    chosen, discarded = labels(before, ROLES), labels(after, ROLES)
    if len(chosen) == len(discarded) == 1 and chosen != discarded:
        return chosen[0]


# A group label is intentionally anonymous. Never create two records,
# share verification or copy preferences between members of a group.
GROUP = re.compile(r"\b(?:two|three|both|several|multiple|do|dono) (?:of )?(?:(?:my|our) )?"
                   r"(?:parents|kids|children|sons|daughters|brothers|sisters|relatives|cousins|patients|family members|bachche|log)\b"
                   r"|(?:दोनों|दो|तीन) (?:बच्चों|लोगों|मरीजों|परिजनों)")


def group_request(raw):
    return bool(GROUP.search(raw) and re.search(
        r"\b(?:visits?|appointments?|bookings?|arrang\w*|slots?|organis\w*|organiz\w*|schedule|book|milna)\b|मुलाकात|बुकिंग|अपॉइंटमेंट", raw))


def multiple_requests(text):
    raw = surface(text)
    if len(labels(raw, ROLES)) <= 1:
        return False
    return bool(labels(raw, DAYS) or labels(raw, PERIODS)
                or re.search(r"\b(?:appointment|appointments|visits|booking|slots)\b|अपॉइंटमेंट", raw))


def sibling(raw, previous):
    """Resolve an omitted family noun only from known, qualified labels."""
    match=re.fullmatch(r"(?:(?:my|the|our|and) )*(older|elder|younger) (?:one|child) "
                       r"(?:(?:would|needs?|wants?|prefers?|likes?|only|in|the|instead) )*"
                       r"(?:mornings?|afternoons?|evenings?)",raw)
    if not match:
        return None
    roles={k.split(".")[0].split()[1] for k,f in snapshot(previous).get("facts",{}).items()
           if k.split(".")[0] in QUALIFIED and f.get("source")=="caller" and f.get("status") in {"stated","corrected"}}
    if len(roles)!=1:
        return "ambiguous"
    age="elder" if match[1]=="older" else match[1]
    return age+" "+roles.pop()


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
    phase, purpose, human, booked, offered = db.execute("""
        SELECT s.stage, s.purpose, c.paused,
        EXISTS(SELECT 1 FROM bookings b WHERE b.call_id=c.id AND b.cancelled_at IS NULL), c.offered IS NOT NULL
        FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id WHERE c.id=%s""",
        (turn.call_id,)).fetchone()
    reset = human or paused or meta.get("mode") == "reset" or bool(meta.get("draft_ended"))
    if reset:
        old = {}
    raw = surface(turn.text)
    roles = labels(raw, ROLES)
    subject = old.get("subject", "unspecified")
    if not reset and meta.get("expects") == "visit_subject" and group_request(raw):
        subject = "ambiguous"
    elif roles and not reset:
        subject = corrected_subject(raw) or (roles[0] if len(roles) == 1 else "ambiguous")
    if not reset and meta.get("preference_subject") in QUALIFIED:
        subject = meta["preference_subject"]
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
    if (not reset and not turn.interrupted and meta.get("remember_preferences")
            and not meta.get("digit_edit") and not meta.get("memory_query")):
        for who, period in stated_pairs(turn.text).items():
            key = who+".period"
            old_value = facts.get(key,{}).get("value")
            set_fact(key,period,"corrected" if old_value and old_value != period else "stated")
    elif (not reset and not turn.interrupted and not meta.get("digit_edit")
            and not meta.get("memory_query") and "?" not in turn.text):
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
        # A goal describes the caller's question, never authority to act.
        # The referenced receipt stays in bookings, and is checked at read time.
        if booked and phase in (None,"done"):
            goals["workflow"] = ["book","completed"]
        elif not booked and goals.get("workflow")==["book","completed"]:
            goals.pop("workflow")
        if meta.get("withheld"):
            set_fact("call.collection","restricted","withdrawn","caller")
        if meta.get("correction"):
            goals.pop(meta["correction"]["before"],None)
        subjects = meta.get("topics") or []
        if meta.get("mode")=="public" and len(subjects)==1 and not turn.interrupted:
            set_fact("public.subject",subjects[0],"corrected" if meta.get("correction") else "selected","resolver")
        else:
            facts.pop("public.subject",None)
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
        elif meta.get("digit_edit") == "applied" or (READBACK.match(reply) and not meta.get("mode")):
            facts.pop("draft.review", None)
        changed = stage != phase or meta.get("digit_edit") == "applied" or (
            not meta.get("mode") and not meta.get("digit_edit"))
        if changed or "draft.phone" not in facts:
            set_fact("draft.phone", seq, "pending_confirmation", "workflow")
    else:
        for field in ("draft.phone", "draft.owner", "draft.review"):
            facts.pop(field, None)
    # Older consumers continue to see their existing topic fields. The projection
    # captures final ownership, not predicted actions or raw model output.
    if offered and not reset and not meta.get("suspended") and phase in (None,"done") and meta.get("mode")!="public":
        from control import recall
        recall.checkpoint(db,turn.call_id)
    if not meta.get("plan"):
        action = ("handoff" if human or paused else "reset" if reset else
                  "suspend" if meta.get("suspended") else meta.get("mode") or "workflow")
        state.record(plan=dict(v=1,action=action,
                               goals=[[key,"information"] for key in meta.get("topics",[])[:4]]))
    state.record(memory=dict(version=2, through=seq, subject=subject, facts=facts, goals=goals,
                             boundary=bool(reset)), language=language,
                 channel="typed" if turn.typed else "voice", playback="committed",
                 generated=bool(reply),
                 protected=bool(human or paused or stage in {"name","confirm_name","who","whose","dob","new_dob","code"}
                                or meta.get("digit_edit") or meta.get("mode") in {"permission","workflow"}))


def context(db, call, text):
    """Retrieve redacted dialogue only from conversational turns, stopping at a reset.

    Omit readbacks, account lookups, clinical handoffs and source passages.
    Old public facts are fetched again, never copied out of previous answers.
    """
    start = time.monotonic()
    # Project only the needed fields for older turns. Keep a fixed prompt
    # budget, but let an older relevant turn compete with recent small talk.
    rows = db.execute("""SELECT CASE WHEN rn=1 THEN dialogue ELSE jsonb_build_object(
        'late',dialogue->'late','mode',dialogue->'mode','author',dialogue->'author','protected',dialogue->'protected',
        'topics',dialogue->'topics','open',dialogue->'open','playback',dialogue->'playback',
        'memory',jsonb_build_object('boundary',dialogue->'memory'->'boundary',
                                    'subject',dialogue->'memory'->'subject')) END,said,reply
        FROM (SELECT dialogue,said,reply,row_number() over (ORDER BY at DESC,turn_id DESC) rn
              FROM turns WHERE call_id=%s) h ORDER BY rn""", (call,)).fetchall()
    memory = snapshot(rows[0][0]) if rows else {}
    recent = []
    candidates = []
    cue = set(surface(text).split()) - {"what","how","with","the","this","there","have","that","लिए","मैं"}
    for age,(meta, said, reply) in enumerate(rows):
        if not meta or snapshot(meta).get("boundary"):
            break
        if (meta.get("protected") is not False or not state.ordinary(meta.get("mode"))
                or meta.get("playback") in ("substituted","suppressed") or meta.get("late")
                or snapshot(meta).get("subject") != memory.get("subject")):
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
            answer = "/".join((meta.get("topics") or [])[:3])
        elif meta.get("author") == "model" and reply and not PRIVATE.search(reply) and not READBACK.match(reply):
            answer = reply if len(reply)<=150 else None
        if state.snapshot().get("interrupted") and age == 0:
            answer = "[interrupted]"
        if not said and not answer:
            continue
        # Never send a prefix that could reverse the meaning of a later negation.
        said = said if said and len(said)<=220 else None
        if not (said or answer):
            continue
        overlap = len(cue & set(surface(said or "").split()))
        if age >= 24 and not overlap:
            continue
        priority = 100-age if age < 2 else 5*overlap + 4*bool(meta.get("open")) - min(age/24, 2)
        candidates.append((priority,age,[said,answer]))
    recent = [item for _,_,item in sorted(sorted(candidates,reverse=True)[:3],key=lambda c:c[1])]
    roles = labels(surface(text), ROLES)
    subject = (corrected_subject(surface(text)) or (roles[0] if len(roles) == 1 else "ambiguous")) if roles else memory.get("subject")
    if subject == "ambiguous" or (roles and memory.get("subject") not in {subject,None,"unspecified"}):
        recent = []  # Never merge two people's histories into the same request.
    facts = {key: [v["status"], v["value"] if v["source"] == "caller" else None, v["turn"]]
             for key,v in memory.get("facts", {}).items()
             if key.startswith(("call.", "draft.", str(subject)+"."))}
    state.record(context_ms=round((time.monotonic()-start)*1000, 2), context_turns=len(recent))
    provenance = {k:[v["source"],v.get("revision"),v.get("supersedes")]
                  for k,v in memory.get("facts",{}).items() if k in facts}
    latest = rows[0][0] if rows and rows[0][0] and not memory.get("boundary") else {}
    last = {k:latest[k] for k in ("mode","expects","language","playback","topics","open","focus")
            if latest.get(k) and not latest.get("protected")}
    # Unresolved topics survive unrelated reads. Resolve them only on a
    # matching answer or a conversation reset.
    return {k:v for k,v in dict(history=recent[::-1], subject=subject, facts=facts, provenance=provenance,
                                 last=last,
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
    prior = (state.recent(db, turn.call_id) or [{}])[0]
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
