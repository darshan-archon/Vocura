"""One misheard word is not yet an emergency: "blood." alone is asked about once, then staff.

Only the words below, said alone, and only where the model's screen (never a rule) wanted staff. A clear no goes on with the
call. A yes, an unclear answer, 20 seconds of silence or hanging up call staff as urgent.
CLINICAL REVIEW NEEDED before any real use: this puts one question before help (the owner's decision, 26 December 2026)."""
import asyncio
import logging
import re

import psycopg

import audit
from natural import spelling

WAIT = 20  # seconds from the question to the alert, which includes speaking it and hearing an answer
WORDS = frozenset(spelling(w) for w in """blood chest heart head eye eyes ear ears nose throat stomach back leg legs arm arms hand hands foot feet knee
    skin lungs kidney khoon khun seena chhati dil sar sir pet aankh खून ब्लड सीना छाती दिल सिर पेट आँख आँखें कान नाक गला पैर हाथ घुटना""".split())
ENDS = ("Is this an emergency? Please say yes or no.", "क्या यह इमरजेंसी है? कृपया हाँ या नहीं कहिए।")
_NO = r"(?:no|nope|nahi|nahin|नहीं|नही|जी नहीं|ji nahi|ji nahin)"
_NOT_ONE = (r"(?:(?:it's|it is|this is|that's|that is)? ?not (?:an )?emergency|no emergency|it's not|it is not|it isn't|"
            r"(?:यह |ये )?(?:कोई )?(?:इमरजेंसी|इमर्जेंसी|आपातकाल) (?:नहीं|नही)(?: है)?|(?:koi )?emergency (?:nahi|nahin)(?: hai)?|नहीं है|nahi hai)")
NO = re.compile(spelling(rf"(?:{_NO} )*(?:{_NO}|{_NOT_ONE})(?: (?:thanks|thank you|please|sorry|जी|ji))?"))
NO_AND = re.compile(rf"\s*{_NO}\s*[,.।]\s*(?P<rest>.+)", re.I | re.S)


def _said(text):
    return " ".join(re.sub(r"[.,?!।]", " ", spelling(text.lower().replace("’", "'"))).split())


def unsure(text):
    """A single word of the list, also when it was heard twice."""
    return len(words := _said(text).split()) in (1, 2) and len(set(words)) == 1 and words[0] in WORDS


def ask(db, call, text, language):
    audit.record(db, call, "safety.asked")
    word = _said(text).split()[0]
    return f"मैंने \"{word}\" सुना। {ENDS[1]}" if language == "hi-IN" else f"I heard \"{word}\". {ENDS[0]}"


def answer(text):
    """"no", ("no", what else was said) or None for everything that is no clear no."""
    if NO.fullmatch(_said(text)):
        return "no", ""
    also = NO_AND.fullmatch(text)
    return ("no", also["rest"]) if also and len(also["rest"].split()) >= 3 else None


OPEN = """SELECT e.call_id FROM call_events e JOIN calls c ON c.id=e.call_id
    WHERE e.kind='safety.asked' AND e.at > now()-interval '20 minutes' AND c.closed_at IS NULL
    AND NOT EXISTS (SELECT 1 FROM turns t WHERE t.call_id=e.call_id AND t.first_event>=e.seq)
    AND NOT EXISTS (SELECT 1 FROM handoffs h WHERE h.call_id=e.call_id AND h.requested_at>=e.at)"""


def unanswered(db, call):
    return bool(db.execute(OPEN + " AND e.call_id=%s", (call,)).fetchone())


def sweep(handoff):
    """Alert staff for every question that nobody answered in time."""
    with psycopg.connect() as db:
        for (call,) in db.execute(OPEN + " AND e.at <= now()-%s*interval '1 second' FOR UPDATE OF c SKIP LOCKED", (WAIT,)).fetchall():
            if unanswered(db, call):
                handoff(db, call, "Urgency or distress")


def monitor(handoff):
    async def one_word_monitor():
        while True:
            try:
                await asyncio.to_thread(sweep, handoff)
            except psycopg.Error:
                logging.exception("Unable to check unanswered safety questions")
            await asyncio.sleep(1)
    return one_word_monitor
