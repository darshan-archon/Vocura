"""A caller takes back a request for staff that nobody has answered yet. Notes: docs/v2s/PORT-WIRING.md.

Only a plain request may be taken back: the caller asked for a person, said nothing else that went unscreened, and no
one has claimed it. For anything clinical, urgent or unclear, staff are told what the caller said and still call back.
Every function runs under the call lock.
"""
import re

from psycopg.types.json import Jsonb

import audit
import dialogue_state
import dialogue_tools
import natural
from routing import handoff_reason
from safety import plain_request
from speech_rules import review_only, surface

VOLUNTARY = "Caller requested staff"
NOTE, NOTED = "Caller correction", "Caller reported a misunderstanding. Verify directly with the caller."
REVIEW_NEEDED = "Review needed"
BACK = re.compile(
    r"(?:(?:sorry|please|no|actually|never mind|okay|ok) )*(?:(?:can we |i want to )?(?:go |take me |get |switch )?back to "
    r"(?:the )?(?:ai|assistant|vocura|automated reception|reception)|"
    r"(?:that|this|it) (?:was|is) (?:a mistake|a misunderstanding|a false alarm)|"
    r"(?:i )?(?:pressed|hit) (?:it|that|the button) by mistake|(?:cancel|stop) (?:the |my )?(?:staff request|transfer)|"
    r"i (?:don't|do not|dont) need (?:the )?staff(?: any ?more| now)?)(?: please)?|"
    r"गलती से दब गया|वापस रिसेप्शन पर चलिए|(?:अब )?(?:मुझे )?स्टाफ की (?:ज़रूरत|जरूरत) नहीं(?: है)?|"
    r"galti se dab gaya|wapas reception par chalo|(?:ab )?(?:mujhe )?staff ki (?:zaroorat|zarurat|jarurat) nahi(?: hai)?")

RESUMED = "You're back with reception. What would you like to do next?"
REVIEW = ("I've noted the correction for staff. They still need to check on you. "
          "I can answer general hospital questions while you wait.")

WAITING = """SELECT h.attempt, h.reason, h.triage_at IS NOT NULL, h.context, c.identity_disputed, h.fallback_at IS NOT NULL
    FROM handoffs h JOIN calls c ON c.id=h.call_id WHERE h.call_id=%s AND c.closed_at IS NULL
    AND h.accepted_by IS NULL AND h.accepted_at IS NULL AND h.joined_at IS NULL AND h.lost_at IS NULL
    AND h.ended_at IS NULL AND h.resolved_at IS NULL"""
SETTLED = " AND NOT EXISTS (SELECT 1 FROM pending_screens p WHERE p.call_id=h.call_id)"


def require_review(db, call):
    """Something other than the plain request needs a person, so the caller can no longer take it back."""
    db.execute("""UPDATE handoffs SET context=context || %s WHERE call_id=%s AND resolved_at IS NULL AND reason=%s""",
               (Jsonb({REVIEW_NEEDED: "The caller said something else that staff should check"}), call, VOLUNTARY))


def heard(db, call, text):
    """After every new turn. Words that no rule recognised as harmless and no model screened must reach a person."""
    words = surface(text)
    screened = "intent" in dialogue_state.snapshot().get("steps", {})
    harmless = plain_request(words) or BACK.fullmatch(words) or natural.plain_reply(words)
    if review_only(text) or handoff_reason(text) not in (None, VOLUNTARY) or not (screened or harmless):
        require_review(db, call)


def _mode(reason, urgent, context, disputed, released):  # released: staff accepted it once, then lost the caller
    if NOTE in context:
        return "noted"
    return "review" if reason != VOLUNTARY or urgent or disputed or released or REVIEW_NEEDED in context else "withdraw"


def mode(db, call):
    """What the caller's page may offer now: withdraw, review, noted, or None once staff have it."""
    row = db.execute(WAITING + SETTLED, (call,)).fetchone()
    return _mode(*row[1:]) if row else None


def correct(db, call, archive, *, attempt=None):
    """'resumed', 'review', or None when the request changed, is being screened, or staff already have it."""
    row = db.execute(WAITING + SETTLED + " FOR UPDATE OF h", (call,)).fetchone()
    if not row or (attempt is not None and row[0] != attempt):
        return None
    if _mode(*row[1:]) == "withdraw":
        db.execute("""UPDATE handoffs SET resolved_at=clock_timestamp(),
            resolution='Caller withdrew the request before staff accepted' WHERE call_id=%s""", (call,))
        if not archive(db, call):
            raise RuntimeError("Handoff changed while locked")
        # The offer, confirmation and pending change that request_handoff cleared stay cleared.
        db.execute("UPDATE calls SET paused=false WHERE id=%s", (call,))
        audit.record(db, call, "handoff.withdrawn")
        return "resumed"
    if NOTE not in row[3]:
        db.execute("UPDATE handoffs SET context=context || %s WHERE call_id=%s", (Jsonb({NOTE: NOTED}), call))
        audit.record(db, call, "handoff.correction")
    return "review"


def control(db, turn, archive):
    """The reply to "back to reception" while the caller waits, or None. Whole sentences only."""
    if not BACK.fullmatch(surface(turn.text)):
        return None
    result = correct(db, turn.call_id, archive)
    if result:
        dialogue_state.aside("correction")
    return {"resumed": RESUMED, "review": REVIEW}.get(result)


def answer_while_waiting(db, turn, language):
    """After the safety screen: a closed public question, only for a caller who was told they may ask. Else silence."""
    row = db.execute(WAITING, (turn.call_id,)).fetchone()
    if row and NOTE in row[3]:
        return dialogue_tools.closed_lookup(db, turn, language, surface(turn.text)) or ""
    return ""
