""""Is it booked?": the one question the backend can always answer, at any point of a call, and what becomes of a booking
whose answer from the hospital was lost.

A booking that got no answer is never repeated blindly and never called booked. The hospital is asked under the same key:
when the caller asks or says yes again, and every few seconds in the background after they have hung up. The answer is one
of three: it was made (they are told, or texted), it was not made (it is tried again only on their yes, with the same key,
so it can never become two), or the hospital still does not answer (a person takes over)."""
import logging
import re

import psycopg

import audit
import hospital_link
from control import gate as call_control
import more_visits
import steps
import turn_plan
import waitlist
from speech_rules import surface

NO_ANSWER = "Hospital booking system not answering"      # why the call is handed to a person
UNCLEAR = "The hospital's booking system did not answer, so that is not confirmed yet. Shall I try again?"
STILL_UNCLEAR = ("I still can't reach the hospital's booking system, so I can't say that it is booked. "
                 "I have asked a staff member to check it with you. Please stay on the call.")
NOTHING = "Nothing has been booked on this call yet. "
MADE = "It did go through. "
NOT_MADE = "That booking did not go through. "

# Whole sentences only, about nothing but the booking: they are answered from the record and are not sent to the model's
# safety screen, which took "did it go through?" for an emergency. The fixed distress rules still come first, on every turn.
# CLINICAL REVIEW NEEDED with the other closed answers (steps.CLOSED).
_LEAD = (r"(?:(?:hello|hi|hey|ok|okay|so|and|then|sorry|wait|please|um|uh|hmm|but|actually|just|are you there|just tell me|tell me|"
         r"can you (?:tell me|check)|could you (?:tell me|check)|i want to know|if|whether|to|तो|अच्छा|हेलो|हैलो|और|क्या|kya|toh?|accha|achha|haan) )*")
_THING = r"(?:it|that|this|(?:my|the|our|his|her) (?:booking|appointment|visit|slot|time))"
_AFTER = r"(?: (?:now|yet|then|already|or not|for (?:me|him|her|us|my \w+)|right|no|na|correct|yes|please))*"
_BOOKED = r"(?:booked|confirmed|reserved|fixed)"
_HIS = r"(?:(?:मेरा|मेरी|वो|वह|यह|ये|mera|meri|wo|woh|vo|ye|yeh|अपॉइंटमेंट|अपॉइन्टमेंट|बुकिंग|समय|टाइम|appointment|booking|time) )*"
ASKS = re.compile(_LEAD + rf"""(?:
    (?:is|was|has|did|does)\ {_THING}\ (?:been\ |all\ |already\ |really\ |actually\ |get\ |got\ |now\ )*(?:{_BOOKED}|go\ through|gone\ through|went\ through)(?:\ in)?
    |{_THING}\ (?:is|was|has\ been|went|has\ gone)\ (?:all\ |already\ )?(?:{_BOOKED}|through)(?=\ (?:right|no|na|correct|yes|or\ not))
    |(?:it's|that's)\ (?:all\ |already\ )?{_BOOKED}(?=\ (?:now\ )?(?:right|no|na|correct|yes|or\ not))
    |(?:am\ i|are\ we)\ (?:all\ |already\ )*{_BOOKED}(?:\ in)?
    |(?:is\ he|is\ she)\ (?:all\ |already\ )*booked(?:\ in)?
    |(?:did|have)\ you\ (?:already\ )?(?:book|booked|confirm|confirmed)\ {_THING}
    |{_HIS}(?:बुक|पक्का|पक्की|कन्फर्म|कंफर्म|book|pakka|pakki|confirm)(?:\ (?:हो|ho))?\ (?:गया|गई|गयी|चुका|चुकी|है|gaya|gayi|gya|gyi|chuka|hai|हुआ|हुई|hua|hui)
        (?:\ (?:है|hai))?(?:\ (?:क्या|ना|न|नहीं|कि\ नहीं|या\ नहीं|kya|na|nahi|ki\ nahi|ya\ nahi))*
    )""".replace("\n", "").replace("    ", "").replace("\\ ", " ") + _AFTER, re.I)
RETRY = re.compile(r"(?:(?:yes|yeah|ok|okay|sure|please|haan|ha|ji|हाँ|हां|जी|ठीक है) )*(?:(?:try|check|do) (?:it |that |this )?(?:again|once more|one more time)|"
                   r"(?:phir se|dobara|fir se) (?:try|koshish|check) (?:karo|kijiye|kar do|kariye)|"
                   r"(?:फिर से|दोबारा) (?:कोशिश|ट्राई|चेक|देख) ?(?:करो|करें|कीजिए|कर दीजिए|लीजिए|करिए)?)(?: please| प्लीज)?", re.I)
HELLO = re.compile(r"(?:(?:hello|hi|hey|are you there|हेलो|हैलो|सुन रहे हैं|आप हैं) ?)+", re.I)


# Whole readback questions only. Do not treat these as authority to access
# another record or as instructions to book, move, or cancel a visit.
READBACK = re.compile(
    r"(?:(?:just )?(?:checking|check|show me) my (?:next |upcoming )?(?:appointments?|visits?) )?"
    r"(?:who am i seeing|which doctor am i seeing|who is my doctor) (?:and )?(?:at )?(?:what time|when)"
    r"(?: please)?")


def asked(text):
    """The caller asks, in a sentence about nothing else, whether the visit is booked."""
    said = surface(text)
    if not (ASKS.fullmatch(said) or READBACK.fullmatch(said)):
        return False
    # In Hindi the same words tell and ask ("बुक हो गया"): asked with a question word, a tag or a question mark
    return bool(re.search(r"[A-Za-z]", said) and not re.search(r"\b(?:gaya|gayi|gya|gyi|hai|chuka|hua|hui)\b", said)
                or text.rstrip().endswith("?") or re.search(r"(?:क्या|kya|ना|न|na|नहीं|nahi)(?:$| )", said))


def visit(db, call):
    """"You will see Dr X on ..." for each visit booked on this call, or None."""
    import main
    if visits := more_visits.booked(db, call, live=True):
        return more_visits.sentences([(v["doctor"], v["starts"], v["patient"], v["name"]) for v in visits])
    booked = db.execute(
        """SELECT k.clinician, h.changed_to FROM hospital_sessions h JOIN calls c ON c.id=h.call_id JOIN clinics k ON k.id=c.clinic
        WHERE h.call_id=%s AND h.changed_to IS NOT NULL AND h.cancelled IS NOT TRUE""", (call,)).fetchone()     # one they moved
    return booked and f"You will see {booked[0]} on {main.spoken(booked[1])}."


def read_current(db, call):
    """Verify the same-call receipts again. No recovery, creation or rescheduling."""
    from datetime import datetime
    import dialogue_state
    import main
    visits = more_visits.booked(db, call, live=True)
    if not visits or main.stale_session(db,call):
        return None
    for row in visits:
        try:
            ident = row["appointment"]
            if not ident or not row["patient"]:
                raise ValueError
            remote = hospital_link.request("GET", f"/appointments/{ident}/status")["appointment"]
            if (remote["id"] != ident or remote["patient_id"] != row["patient"]
                    or remote["status"] != "booked" or datetime.fromisoformat(remote["starts"]) != row["starts"]
                    or not db.execute("""SELECT 1 FROM clinics c JOIN slots s ON c.id=s.clinic
                        WHERE c.id=%s AND c.his_doctor=%s AND s.starts=%s AND s.his_id=%s""",
                        (row["clinic"],remote["doctor_id"],row["starts"],remote["slot_id"])).fetchone()):
                raise ValueError
        except (ValueError, TypeError, KeyError, hospital_link.Unreachable,
                hospital_link.Disabled, hospital_link.Refused):
            dialogue_state.record(receipt_check="unconfirmed", exact_policy=True)
            return "I couldn't verify the current appointment details. Say staff to speak with reception."
    dialogue_state.record(receipt_check="verified", exact_policy=True)
    return "Yes, it is booked. " + visit(db, call)


def settle(db, call):
    """("made", ref), ("not made", event) or ("no answer", event) for this call's booking that got no answer; None without one."""
    event = waitlist.unsettled(db, call)
    if not event:
        return None
    try:
        found = hospital_link.find(event["key"])
    except (hospital_link.Unreachable, hospital_link.Disabled):
        return "no answer", event
    except hospital_link.Refused:
        return "no answer", event | {"answered": True}
    if not found:
        call_control.settled(db, call, "rejected")
        return "not made", event
    kept = waitlist.adopt(db, call, event["key"], found)
    if kept:
        call_control.settled(db, call, "confirmed")
    return ("made", kept) if kept else ("no answer", event | {"answered": True})     # it is there but cannot be kept here: a person looks


def answer(db, turn, offered, previous, language, handoff):
    """The reply, or None when this turn is about something else (or is a yes that may simply go ahead)."""
    import conversation
    import main
    call, asks = turn.call_id, asked(turn.text)
    again = bool(RETRY.fullmatch(surface(turn.text)))
    agrees = (again or steps.only_agrees(turn.text)) and not turn.interrupted
    hello = bool(HELLO.fullmatch(surface(turn.text)))
    if not (asks or agrees or hello):
        return None
    outcome = settle(db, call)
    if outcome:
        how, what = outcome
        if how == "made":
            return MADE + main.confirmed_reply(db, what, language)
        if how == "no answer":
            return handoff(db, call, NO_ANSWER)
        # The unresolved key stays in the journal until a successful
        # write. Reconcile again before forwarding a fresh decision.
        if again and agrees:
            from control import decision
            choice=decision.current.get()
            if choice and choice.origin=="retry_readback" and choice.act==decision.Act.CONSENT:
                return steps.Heard("yes confirm")
        if agrees and not again:
            return None
        if offered and main.offer_open(db, call):
            if again:
                import dialogue_state
                dialogue_state.record(retry_after_missing=offered.isoformat())
                return conversation.repeat_selection(db,call,offered)
            return NOT_MADE + conversation.repeat_selection(db, call, offered)
        return NOT_MADE + "Shall I look for a time again?"
    if not asks:
        return None
    if main.stale_session(db,call):
        return "I couldn't verify the current appointment details. Say staff to speak with reception."
    if more_visits.booked(db,call,live=True) and not more_visits.under_way(db,call):
        return read_current(db,call)
    line = visit(db, call)
    if line and not more_visits.under_way(db, call):
        return "Yes, it is booked. " + line
    if line:
        still = (conversation.repeat_selection(db, call, offered) if offered and main.offer_open(db, call)
                 else steps.say_again(db, turn, offered, previous, language)) or ""
        return f"The earlier visit is booked. {line} The next one is not booked yet. {still}".strip()
    if offered and main.offer_open(db, call):
        return "Not yet. " + conversation.repeat_selection(db, call, offered)
    question = steps.say_again(db, turn, offered, previous, language)
    if question and (db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s AND stage NOT IN ('done','failed')", (call,)).fetchone()
                  or question != previous):
        return "Not yet. " + question
    if re.search(r"\b(?:my|his|her|our|the) (?:booking|appointment|visit)\b|मेरा|मेरी|mera|meri|अपॉइंटमेंट|\bappointment\b", surface(turn.text), re.I):
        return None         # a visit they made before this call: the usual checks look it up
    return NOTHING + "Would you like to book a visit, or check one you already have?"


def recover_interrupted_booking(db, call):
    """Caller holds the call row. No in-flight hospital write can have that lock too.

    Before another turn can clear or replace a previous process's journal,
    promote its exact key and terms to the normal reconciliation path.
    Do not call the hospital here. Urgent turns still take precedence.
    """
    rows = db.execute("""DELETE FROM open_writes WHERE call_id=%s AND operation='book'
                         RETURNING data""", (call,)).fetchall()
    for data, in rows:
        audit.record(db, call, "booking.unknown", op=data["key"], operation="book",
                     reason=audit.BOOKING_TRANSACTION_FAILED, **data)
    return bool(rows)


def after_a_crash():
    """Notes of writes whose turn never finished here: this process died, or lost its database, after the request was sent.
    A booking goes the way of every booking without an answer. A move or a cancellation is looked up at once, and what the
    hospital says is written down here, so that the screens and the next answer on the call are right."""
    with psycopg.connect() as db:
        rows = db.execute("SELECT call_id, turn_id, operation, data FROM open_writes WHERE at<now()-interval '45 seconds' ORDER BY at LIMIT 20").fetchall()
    for call, turn, operation, data in rows:
        try:
            _recover_write(call, turn, operation, data)
        except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused, psycopg.Error) as exc:
            logging.warning("Recovery deferred (%s)", type(exc).__name__)
        # Rotate unresolved rows behind independent work. No change to the operation key.
        with psycopg.connect() as db:
            db.execute("""UPDATE open_writes SET at=clock_timestamp()
                WHERE call_id=%s AND turn_id=%s AND operation=%s AND at<now()-interval '45 seconds'""",
                (call,turn,operation))


def _recover_write(call, turn, operation, data):
    import hospital_desk
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE SKIP LOCKED", (call,)).fetchone():
            return                # that turn may still be running
        if not db.execute("DELETE FROM open_writes WHERE call_id=%s AND turn_id=%s AND operation=%s RETURNING 1", (call, turn, operation)).fetchone():
            return
        if operation == "book":
            audit.record(db, call, "booking.unknown", op=data["key"], operation="book", reason=audit.BOOKING_TRANSACTION_FAILED, **data)
            return
        audit.record(db, call, "hospital.change_unconfirmed", operation=operation, appointment=data["appointment"], key=data["key"])
        outcome = hospital_desk.change_outcome(db, call)
        if outcome is None:
            db.rollback()           # still no answer: the note stays for the next round
            return
        if outcome == "confirmed":
            visit = hospital_link.read(f"/appointments/{data['appointment']}/status", origin="messages")["appointment"]
            if visit["status"] == "cancelled":
                db.execute("UPDATE bookings SET cancelled_at=now() WHERE his_appointment=%s AND cancelled_at IS NULL", (data["appointment"],))
            else:
                db.execute("""UPDATE bookings SET starts=%s::timestamp, clinic=coalesce((SELECT id FROM clinics WHERE his_doctor=%s),clinic)
                    WHERE his_appointment=%s""", (visit["starts"], visit["doctor_id"], data["appointment"]))
            audit.record(db, call, "hospital.change_found", operation=operation, appointment=data["appointment"])
        logging.info("A %s without an answer is settled: %s", operation, outcome)


def settle_open():
    """Bookings that got no answer on calls nobody is speaking on any more: ask the hospital what became of them. A visit
    that was made after all is kept and confirmed by text; one that was not leaves staff a reason to ring back."""
    with psycopg.connect() as db:
        calls = [row[0] for row in db.execute(f"""SELECT u.call_id FROM call_events u JOIN calls c ON c.id=u.call_id
            WHERE u.kind='booking.unknown' AND u.at<now()-interval '20 seconds' AND {waitlist.OPEN_QUESTION}
            AND (c.closed_at IS NOT NULL OR NOT EXISTS (SELECT 1 FROM turns t WHERE t.call_id=c.id AND t.at>now()-interval '1 minute'))
            GROUP BY u.call_id ORDER BY random() LIMIT 20""")]   # random: ones that never settle cannot crowd out the rest
    for call in calls:
        with psycopg.connect() as db:
            if not db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE SKIP LOCKED", (call,)).fetchone():
                continue
            outcome = settle(db, call)
            if not outcome:
                continue
            how, what = outcome
            if how == "no answer":
                if what.get("answered"):
                    continue        # this one only: the hospital is there, so the others are still asked
                continue            # an unrelated key may still settle
            if how == "not made":
                audit.record(db, call, "booking.not_made", op=what["key"])
            logging.info("A booking without an answer is settled: %s", how)
