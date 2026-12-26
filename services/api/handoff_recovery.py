"""Caller control while waiting. Called under the call lock, never during staff control."""
import re

from psycopg.types.json import Jsonb

import audit
import dialogue_state
import dialogue_tools
from speech_rules import surface

NOTE = "Caller correction"
MARK = "Caller reported a misunderstanding. Verify directly with the caller."
RETURN_TARGET=re.compile(r"back to (?:the )?(?:ai|assistant|vocura|automated reception|reception)|वापस रिसेप्शन|wapas reception")
BACK = re.compile(
    r"(?:(?:sorry|please|no|actually) )*(?:(?:can we |i want to )?(?:go |take me |get |switch )?back to "
    r"(?:the )?(?:ai|assistant|vocura|automated reception|reception)|"
    r"(?:that|this|it) (?:was|is) (?:a mistake|an accident|a misunderstanding|a false alarm)|"
    r"(?:i )?(?:pressed|hit) (?:it|that|the button) by mistake|cancel (?:the |my )?(?:staff request|transfer))"
    r"(?: please)?|गलती से हो गया|वापस रिसेप्शन पर चलिए|galti se ho gaya|wapas reception par chalo")
END = re.compile(r"(?:please )?(?:end|disconnect|hang up)(?: (?:the |this |my )?call)?(?: please)?|"
                 r"(?:please )?(?:call|कॉल) (?:band|बंद|खत्म|khatam|end|कट|kaat) (?:karo|करो|कर दीजिए|कर दो|kar do)")
END_YES = {"confirm end call", "yes end the call", "yes hang up", "हाँ कॉल बंद करो", "हां कॉल बंद करो", "haan call band karo"}

RESUMED = "You're back with reception. What would you like to do next?"
REVIEW = "I've noted the correction for staff. They still need to check on you. I can answer general hospital questions while you wait."
CONFIRM_END = "To disconnect, say yes, hang up. You can also press End call."
ENDED = "Call ended."


def waiting(db, call):
    return db.execute("""SELECT attempt, reason, triage_at, context FROM handoffs WHERE call_id=%s
        AND accepted_by IS NULL AND accepted_at IS NULL AND joined_at IS NULL AND lost_at IS NULL
        AND ended_at IS NULL AND resolved_at IS NULL FOR UPDATE""", (call,)).fetchone()


def require_review(db, call):
    """Once there is a new concern, cancelling a voluntary request is unsafe."""
    db.execute("""UPDATE handoffs SET context=context || %s
        WHERE call_id=%s AND triage_at IS NULL AND resolved_at IS NULL
          AND reason='Caller requested staff' AND NOT (context ? 'Review needed')""",
        (Jsonb({"Review needed": "New concern during transfer"}), call))


def mode(reason, urgent, context, disputed):
    if NOTE in context:
        return "noted"
    if reason == "Caller requested staff" and not urgent and not disputed and "Review needed" not in context:
        return "withdraw"
    return "review"


def correct(db, call, archive, *, attempt=None):
    # A changed attempt, pending screen, or staff claim always wins.
    row = waiting(db, call)
    if not row or (attempt is not None and row[0] != attempt):
        return None
    if db.execute("SELECT 1 FROM pending_screens WHERE call_id=%s", (call,)).fetchone():
        return None
    disputed = db.execute("SELECT identity_disputed FROM calls WHERE id=%s", (call,)).fetchone()[0]
    if mode(row[1], row[2], row[3], disputed) == "withdraw":
        # Only an elective, unclaimed request is retractable. Do not restore
        # a stale offer, confirmation or permission. Retain the audit trail.
        db.execute("""UPDATE handoffs SET resolved_at=clock_timestamp(),
            resolution='The caller no longer needed a person'
            WHERE call_id=%s""", (call,))
        if not archive(db, call):
            raise RuntimeError("Handoff changed while locked")
        db.execute("UPDATE calls SET paused=false WHERE id=%s", (call,))
        audit.record(db, call, "handoff.withdrawn")
        return "resumed"
    if NOTE not in row[3]:
        db.execute("UPDATE handoffs SET context=context || %s WHERE call_id=%s",
                   (Jsonb({NOTE: MARK}), call))
        audit.record(db, call, "handoff.correction")
    return "review"


def control(db, turn, previous, language, archive, close):
    raw = surface(turn.text)
    if not raw or len(raw) > 175:
        return None
    call = turn.call_id
    # A real replay produced "confirm and call". Never treat an ambiguous
    # transcription, a bare yes, or a cut-off confirmation as consent.
    prompted = previous == CONFIRM_END
    if END.fullmatch(raw) or raw in END_YES or (prompted and raw in {"confirm and call", "yes", "confirm"}):
        if not waiting(db, call) or not db.execute(
                "SELECT 1 FROM calls WHERE id=%s AND channel='web'", (call,)).fetchone():
            return None
        if (prompted and raw in END_YES and not turn.interrupted
                and db.execute("""SELECT t.at > clock_timestamp()-interval '30 seconds'
                        AND t.at >= greatest(h.requested_at, h.triage_at)
                    FROM turns t JOIN handoffs h USING(call_id)
                    WHERE t.call_id=%s ORDER BY t.at DESC LIMIT 1""", (call,)).fetchone()[0]):
            # Preserve every outstanding alert for staff follow-up.
            close(db, call)
            audit.record(db, call, "call.voice_end")
            return ENDED
        return CONFIRM_END
    if correction_request(raw) or dialogue_tools.BILLING_CORRECTION.fullmatch(raw):
        result = correct(db, call, archive)
        if result is None:
            return None
        dialogue_state.aside("correction")
        answer = RESUMED if result == "resumed" else REVIEW
        if dialogue_tools.BILLING_CORRECTION.fullmatch(raw):
            dialogue_state.aside("payment_methods", mode="public", author="guide")
            notice = REVIEW if result == "review" else "You're back with reception."
            return notice + " " + " ".join(dialogue_tools.read(db, turn, language, ["payment_methods"]))
        return answer
    # The alert remains open and all writes remain paused. Only complete,
    # approved public queries are available after a caller correction.
    row = waiting(db, call)
    if row and (NOTE in row[3] or UPDATE in row[3]):
        return dialogue_tools.closed_lookup(db, turn, language, raw)
    return None

# A reassurance is a report, never consent to close a safety case.
REASSURE=re.compile(
    r"(?:(?:no|actually|sorry|please|really|but) )*(?:i am|i'm|im) (?:really |quite |perfectly )?(?:fine|okay|ok|alright)(?: now)?|"
    r"(?:मैं |मै )?(?:अब )?ठीक (?:हूँ|हूं|हु|हू)|(?:main|mai) (?:ab )?(?:theek|thik) (?:hun|hoon|hu)")
UPDATE="Caller update"


def reassurance(db,turn,language):
    if not REASSURE.fullmatch(surface(turn.text)):
        return None
    row=db.execute("""SELECT context,accepted_at,triage_at FROM handoffs
        WHERE call_id=%s AND joined_at IS NULL AND resolved_at IS NULL
        AND lost_at IS NULL AND ended_at IS NULL FOR UPDATE""",(turn.call_id,)).fetchone()
    if not row:
        return None
    context,claimed,urgent=row
    hi=language=="hi-IN"
    dialogue_state.aside("reassurance")
    dialogue_state.record(exact_policy=True)
    if UPDATE not in context:
        db.execute("UPDATE handoffs SET context=context || %s WHERE call_id=%s",
            (Jsonb({UPDATE:"Caller says they feel fine. Confirm directly before clearing the request."}),turn.call_id))
        audit.record(db,turn.call_id,"handoff.reassurance")
        if urgent or claimed or context.get("Review needed") or mode_for_call(db,turn.call_id)!="withdraw":
            return ("आपने बताया कि आप ठीक हैं। मैंने स्टाफ के लिए यह लिख दिया है। जाँच का अनुरोध खुला है।"
                    if hi else "I hear you. I've noted that you feel fine. The staff check is still open.")
        return ("आपकी बात दर्ज कर ली है। अगर स्टाफ नहीं चाहिए तो कहें, वापस रिसेप्शन पर चलिए।"
                if hi else "I've noted that you feel fine. If you requested staff by mistake, say back to reception.")
    return ("आपकी बात दर्ज है। इंतज़ार के दौरान मैं अस्पताल की जानकारी दे सकती हूँ।"
            if hi else "I've already noted that. I can help with hospital information while you wait.")


def mode_for_call(db,call):
    row=waiting(db,call)
    if not row:
        return "review"
    disputed=db.execute("SELECT identity_disputed FROM calls WHERE id=%s",(call,)).fetchone()[0]
    return mode(row[1],row[2],row[3],disputed)


# Compose only complete clauses. A reassurance alone is never withdrawal.
# Reject unknown words, unbounded sequences and added symptoms.
def correction_request(raw):
    if BACK.fullmatch(raw):
        return True
    words=raw.split()
    if len(words)>26:
        return False
    remaining=raw
    corrected=False
    for _ in range(3):
        part=BACK.match(remaining) or REASSURE.match(remaining)
        if not part or (remaining[part.end():] and remaining[part.end()]!=" "):
            return False
        corrected |= part.re is BACK
        remaining=remaining[part.end():].lstrip()
        if not remaining:
            return corrected
    return False
