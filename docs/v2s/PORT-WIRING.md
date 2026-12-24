# Wiring the port from Charan's branch

**Wired on 2026-12-24, sections 1 and 1b.** Section 2 is not. The blocks below record what was changed.

Active before that, because only `routing.py`, `safety.py`, `speech_rules.py`, `hindi.py`, `hindi_replies.txt` and `redact.py`
changed: the added urgent phrases, the denial fixes, `wants_a_person` (called by `routing.handoff_reason`), the Hindi
lines and the stricter redaction. The rest waits for the edits below.

Each block is an exact edit: the text above `====` occurs once and becomes the text below it.

## 1. Taking back a request for staff (`handoff_recovery.py`)

Rules: only "Caller requested staff" can be withdrawn, only before anyone accepts it, and only if the caller said nothing
else that went unscreened ("my arm feels weird, get me a human" cannot be withdrawn). A request that staff accepted and then
lost (`audio_failed`) cannot be withdrawn either. Everything else is noted for staff
and stays open. The order in `reply_for` matters: warnings first, then `control`, then the model's screen, then
`answer_while_waiting`. No screen is skipped except for the closed sentences in `BACK`.

`services/api/audit.py`
```
handoff.resolved handoff.failed
====
handoff.resolved handoff.withdrawn handoff.correction handoff.failed
```

`services/api/main.py`: import
```
import leader
====
import handoff_recovery
import leader
```

`services/api/main.py`: the `correct` action
```
    action: Literal["staff", "urgent", "audio_failed"]
====
    action: Literal["staff", "urgent", "audio_failed", "correct"]
```
```
        caller_access(db, call, body.secret)
        if body.action == "audio_failed":
====
        caller_access(db, call, body.secret)
        if body.action == "correct":
            result = body.attempt and handoff_recovery.correct(db, call, archive_resolved, attempt=body.attempt)
            if not result:
                raise HTTPException(409, "Request changed or being checked")
            return {**transfer_state(db, call), "correction": result}
        if body.action == "audio_failed":
```

`services/api/main.py`: `request_handoff`, when a request is already open and a stronger reason arrives
```
        audit.record(db, call_id, "handoff.requested", reason=reason)
====
        audit.record(db, call_id, "handoff.requested", reason=reason)
    elif reason != handoff_recovery.VOLUNTARY:
        handoff_recovery.require_review(db, call_id)
```

`services/api/main.py`: `reply_for`, after the urgent checks
```
    # A bare two-syllable fragment gets the established one repeat when
====
    if (paused and not continuing and not review and reason in (None, handoff_recovery.VOLUNTARY)
            and not turn_limited.get()):
        recovery = handoff_recovery.control(db, turn, archive_resolved)
        if recovery:
            return recovery
    # A bare two-syllable fragment gets the established one repeat when
```

`services/api/main.py`: `reply_for`, after the model's safety screen
```
        return request_handoff(db, turn.call_id, "Urgency or distress")
    if paused:
        return ""
====
        return request_handoff(db, turn.call_id, "Urgency or distress")
    if paused:
        return handoff_recovery.answer_while_waiting(db, turn, language)
```

`services/api/main.py`: `_locked_turn`, after `reply_for`, for every new turn
```
        metadata = dialogue_state.snapshot()
        if metadata.get("suspended") and not metadata.get("mode"):
====
        handoff_recovery.heard(db, turn.call_id, turn.text)
        metadata = dialogue_state.snapshot()
        if metadata.get("suspended") and not metadata.get("mode"):
```

`services/api/main.py`: `transfer_state`
```
    return {"attempt": str(media[0]) if media else None, "confirmed": bool(media and media[1]),
====
    correction = handoff_recovery.mode(db, call)
    return {**({"correctionMode": correction} if correction else {}),
            "attempt": str(media[0]) if media else None, "confirmed": bool(media and media[1]),
```

The patient page needs no change. `Patient.tsx` reads `correctionMode` (`withdraw`, `review`, `noted`) with `attempt` from the
transfer poll. `Assistance.tsx` posts `{action: "correct", attempt}` and reads `correction` (`resumed` or `review`); 409 means the
request changed. `HandoffCard.tsx` already shows the context key `Caller correction`. It will also show `Review needed`.

Staff see both events: the labels are in `calls.py` (`step`), and `staff_stream.SHOWN` lets them through.

Check in the voice worker: after "back to reception" the call is no longer paused, so it must speak the reply and go on listening.

Tests: `test_handoff_recovery`. Its `ThroughTheApi` class is skipped until main.py imports the module, then runs by itself.

## 1b. Staff as the fallback after the safety screen

A new-style request with anything else in it ("my father is acting strange, I want a person") now goes to the model's
screen first, as it did before the port. Without this edit, a request the model calls "other" is answered as ordinary
speech, also as before the port. With it, the caller gets staff.

`services/api/main.py`: import
```
from safety import ADMIN_COMMANDS, DENIAL, DISTRESS, HUMAN, screening_text
====
from safety import ADMIN_COMMANDS, DENIAL, DISTRESS, HUMAN, screening_text, wants_a_person
```
`services/api/main.py`: `reply_for`, right after the screen
```
            screened = True
            if ctx and intent != "staff" and not event:
====
            screened = True
            if intent != "staff" and not paused and wants_a_person(surface(turn.text)):
                return request_handoff(db, turn.call_id, "Caller requested staff")
            if ctx and intent != "staff" and not event:
```

## 2. Spoken Hindi (`hindi_voice.py`), for calls on the new engine only

Pure function: `spoken(reviewed_hindi, names)`. It keeps every number, date and name in `names`, and returns the reviewed
sentence if a rule would lose one. Sentences about emergencies, staff, cancelling or saying yes are never reworded.
In `main.speak`, for an `event` call that is not with staff, wrap the finished Hindi line:

    names = [n for row in db.execute("SELECT department_hi, clinician_hi, location_hi FROM clinics") for n in row if n]
    return hindi_voice.spoken(line, names)

Do not pass `hindi.VALUES` as names: it also holds पूर्वाह्न and अपराह्न, and every line would come back unchanged. Do not call it when
the call is paused or has a handoff. A reviewer who speaks Hindi should hear it before it is switched on.

`hindi.localize` now splits after a danda too, so the split in `main.speak` is no longer needed. It does no harm.

## 3. Needs a clinician before any real use

`routing.WARNING_SIGNS` and `routing.WARNING_EVENTS`: one-sided face, arm or speech trouble, sudden sight loss, a fall and
unable to move, not responding or waking, overdose and poison, self-harm, heart attack, bleeding, burns, blue lips, fits.
Also `WARNING_FALLS`. `LONG_AGO`: an event from last year is left to the model unless the caller also says "now", "again" or
"today". `HISTORY`: a heart attack told with "follow up" or "rehab" is left to the model; a fall is not.
`speech_rules.DENIED`: "chest pain, not at all" counts as a denial only when nothing but a booking request follows. "तो नहीं" without "है", and a sentence cut off at "but", stay urgent.
