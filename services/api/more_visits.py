"""Several visits on one call: "also book my son with Dr Shah", once a visit has been booked.

Every booking keeps whose it is (bookings.his_patient). A next visit starts from nothing: no doctor, day, time or
patient is carried over from the one before. Who it is for is never assumed. Either the caller confirms that it is the
same patient, who was identified earlier on this call, or the new patient is identified like any other.

calls.next_visit is set while a next visit is being arranged, to the moment the one before it was finished: what was
said until then ("it's for Ramesh") is about the earlier visit."""
from contextvars import ContextVar
import re

import doctor_choice
import hospital_desk
import natural
from speech_rules import surface

heard = ContextVar("next_visit_heard", default="")      # this turn in the caller's own words, before any rewording for the workflow

MOST = 4        # on one call; a person takes over after that, so that no call can fill up a doctor's day


def booked(db, call, *, live=False):
    """The visits booked on this call in the order they were made."""
    rows = db.execute("""SELECT b.ref, b.his_patient, b.his_name, b.clinic, c.clinician, b.starts, b.his_appointment
        FROM bookings b LEFT JOIN clinics c ON c.id=b.clinic WHERE b.call_id=%s AND (NOT %s OR b.cancelled_at IS NULL)
        ORDER BY b.made_at NULLS FIRST, b.his_appointment""", (call, live)).fetchall()
    return [dict(zip(("ref", "patient", "name", "clinic", "doctor", "starts", "appointment"), row)) for row in rows]


def under_way(db, call):
    return bool(db.execute("SELECT next_visit IS NOT NULL FROM calls WHERE id=%s", (call,)).fetchone()[0])


def settled(db, call):
    """A visit was booked on this call and no other one is being arranged now."""
    return bool(db.execute("""SELECT 1 FROM calls c WHERE c.id=%s AND c.next_visit IS NULL
        AND EXISTS(SELECT 1 FROM bookings b WHERE b.call_id=c.id)""", (call,)).fetchone())


def open_next(db, call):
    """Mark that the next visit is being arranged. Its patient is not known until the caller has said who it is."""
    if len(booked(db, call)) >= MOST:
        raise hospital_desk.TooManyVisits
    db.execute("""UPDATE calls SET his_patient=NULL,
        next_visit=coalesce((SELECT max(at) FROM turns WHERE call_id=calls.id), now()) WHERE id=%s""", (call,))


def let_go(db, call, *, whatever=False):
    """The next visit was given up before its patient was identified: the call is about the last patient again."""
    db.execute("""UPDATE calls c SET next_visit=NULL, his_patient=(SELECT b.his_patient FROM bookings b WHERE b.call_id=c.id
        ORDER BY b.made_at DESC NULLS LAST, b.his_appointment DESC LIMIT 1)
        WHERE c.id=%s AND c.next_visit IS NOT NULL AND (%s OR c.his_patient IS NULL)""", (call, whatever))
    db.execute("""UPDATE hospital_sessions h SET patient=c.his_patient FROM calls c
        WHERE c.id=%s AND h.call_id=c.id AND h.stage='done' AND h.patient IS NULL AND c.next_visit IS NULL""", (call,))


def relations(text):
    """Who is spoken about in the words themselves: {"son"}."""
    import turn_plan                    # it reads this module's importers
    return {turn_plan.person_of(word) for word in turn_plan.PERSON_RX.findall(surface(text or ""))} - {""}


def spoken_of(db, call):
    return set().union(*(relations(said) for (said,) in db.execute(
        "SELECT said FROM turns WHERE call_id=%s AND said<>''", (call,)).fetchall()), set())


# "मुझे और मेरी पत्नी दोनों को दिखाना है", "my wife and I both need to see him": two people, in so many words.
TWO_PEOPLE = re.compile(r"\b(?:me|myself|i) and my \w+|\bmy \w+ and (?:me|i|myself)\b|\bboth of us\b|(?:हम|हमें|\bhum|\bhumein|\bhume) (?:दोनों|dono)|"
                        r"(?:मुझे|मैं|मुझको|mujhe|\bmain) (?:और|aur) (?:मेर[ीेा]|mer[iea])(?= )", re.I)
ASK_SECOND = "You asked for two people. Shall I arrange the other visit too?"


def two_people(db, call):
    """The caller's own sentence that asked for two people, else ""."""
    return next((said for (said,) in db.execute("SELECT said FROM turns WHERE call_id=%s AND said<>'' ORDER BY at", (call,)).fetchall()
                 if TWO_PEOPLE.search(surface(said))), "")


def second_to_ask(db, call):
    """After the first of two visits is booked, the other is not forgotten. Only asked once, and a yes only starts it."""
    return " " + ASK_SECOND if len(booked(db, call)) == 1 and two_people(db, call) else ""


def start(db, turn, *, other=False, words=""):
    """The first question for a next visit."""
    import main
    call = turn.call_id
    last = booked(db, call)[-1]
    said = heard.get() or turn.text
    if other and not words:
        said = two_people(db, call) or said     # the doctor they both wanted
    question = hospital_desk.begin(db, call, "book", said)
    db.execute("""UPDATE calls SET offered=NULL, slot_choices=NULL, offer_expires_at=NULL, wants_day=NULL, preferred_date=NULL,
        period='any', wanted_time=NULL, clinic='general', doctor_choice=NULL, intake_reason=NULL, slots_asked=false WHERE id=%s""", (call,))
    # The turn may have been shortened to "book an appointment" for the workflow by now: the doctor is in their own words.
    named = natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(turn.text))
    main.select_doctor(db, call, main.clean(turn.text if named and (words or not other) else said))
    if other or relations(said) - spoken_of(db, call):
        return SAME_NUMBER_HINT + question
    hospital_desk.save(db, call, stage="whose")
    return "Sure. " + whose(last["name"])


SAME_NUMBER_HINT = "Sure. If the mobile number is the same as before, just say same number. "


def whose(name):
    return (f"The visit I just booked is for {name}. " if name else "") + hospital_desk.REASK["whose"]


SAME_NUMBER = re.compile(
    r"(?:(?:yes|yeah|ok|okay|it's|its|it is|that's|use|on|the|my|his|her|their|haan|ji|हाँ|हां|जी|है|मेरा|उसका|उनका) )*"
    r"(?:(?:the |that )?(?:same|previous|first) (?:mobile |phone )?(?:number|one|as before|as mine|as last time)(?: as (?:before|mine|last time))?|(?:the )?same|"
    r"(?:same|wahi|wohi|usi|isi|yahi|वही|वही वाला|उसी|इसी|यही|सेम|पहले वाला|pehle wala)(?: (?:mobile|phone|मोबाइल|फ़ोन|फोन))?(?: (?:number|नंबर|नम्बर))?)"
    r"(?: (?:please|only|number|hai|है|नंबर|पर|par|से|se|hi|ही|use karo|इस्तेमाल करें|as before))*", re.I)
NOT_THE_SAME = re.compile(r"\b(?:no|nope|not|different|another|other|else|someone|somebody|nahi|nahin|nhi|doosr\w*|dusr\w*|alag|kisi aur|koi aur)\b|"
                          r"नहीं|नही|दूसर|अलग|किसी और|कोई और", re.I)
THE_SAME = re.compile(r"\b(?:same|usi|unhi|wahi|wohi)\b|उसी|उन्हीं|वही|सेम", re.I)


def same_patient(words, name, before=()):
    """The answer to "Is this one for the same patient?": True, False, or None when it is neither."""
    text = surface(words)
    if SAME_NUMBER.fullmatch(text) and re.search(r"number|phone|mobile|नंबर|नम्बर|फोन|फ़ोन|मोबाइल", text):
        return None                     # about the telephone, not the patient
    named = bool(name and len(text.split()) <= 6 and hospital_desk.match_name(natural.fold(text), [{"id": 1, "first_name": name}]))
    if NOT_THE_SAME.search(text):
        if named:
            return None                 # "no, it's for Ramesh", who is the same patient: ask again
        return None if THE_SAME.search(text) and not re.match(r"(?:no|not|nahi|नहीं)\b", text) else False
    if hospital_desk.agreed(words) or THE_SAME.search(text) or re.match(r"(?:yes|yeah|yep|haan|ji)\b|(?:हाँ|हां|जी)(?:$| )", text):
        return None if relations(words) - set(before) else True
    if named:
        return True
    if relations(words) - set(before):
        return False                    # "it's for my wife", who has not been spoken about before
    return None


def people(db, call):
    """{patient id: first name} of everybody with a visit booked on this call. Each was identified on it."""
    return {b["patient"]: b["name"] for b in booked(db, call, live=True) if b["patient"] and b["name"]}


def meant(db, call, words):
    """The one patient a request about "my appointment" can be about: by first name, or by the doctor they will see."""
    visits, mine = booked(db, call, live=True), people(db, call)
    named = hospital_desk.match_name(natural.fold(words), [{"id": p, "first_name": n} for p, n in mine.items()])
    clinics = {row[0] for row in natural.mentioned_clinics(doctor_choice.catalogue(db), natural.fold(words))}
    found = {named} if named else {v["patient"] for v in visits if v["clinic"] in clinics}
    return found.pop() if len(found) == 1 else None


def ask_who(names):
    return f"Is this about {hospital_desk.listing(list(names), 'or')}?"


def sentences(visits):
    """"You will see Dr X on ...", or by name when the visits are for different people. [(doctor, start, patient, name)]"""
    several = len({v[2] for v in visits}) > 1
    return " ".join((f"{name} will see" if several and name else "You will see") + f" {doctor} on {hospital_desk.spoken(start)}."
                    for doctor, start, _, name in sorted(visits, key=lambda v: v[1]))
