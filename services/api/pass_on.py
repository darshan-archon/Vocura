"""Something the caller wants the hospital to hear: a complaint, thanks for a nurse, a wallet left in the lobby.

The model says which kind it is and answers in its own words. If that answer offers to pass it on, a yes must do it:
the request goes on the staff list of call-backs (callbacks.py) with what the caller said, and a number if staff are
to ring. Nothing is promised that is not on that list.
"""
import json
import re

import callbacks
import dialogue_state as state
import hospital_desk
import httpx
import model_gate
import model_memory
import runtime_trace
import steps

CALL, NOTE = "call", "note"
FOR_STAFF = {"complaint": CALL, "lost_item": CALL, "praise": NOTE}      # what a yes to "shall I pass it on?" leaves
KINDS = ("complaint", "praise", "lost_item", "about_a_patient", "wrong_number", "wants_a_visit", "not_our_work", "other")
SORT = """A caller on a hospital's phone line said something. Say which kind it is. Return JSON {"kind": "..."}.
complaint - unhappy with the hospital, its staff, waiting, a bill or cleanliness
praise - thanks or praises a doctor or the staff
lost_item - left, lost or dropped a thing of theirs (glasses, a bag, a phone) at the hospital
about_a_patient - asks whether someone is a patient, is admitted, or how they are doing
wrong_number - meant to call somebody else
wants_a_visit - wants a check-up or to be seen, for anyone
not_our_work - asks for food, a taxi, shopping or anything else a hospital does not do
other - an illness, small talk, a question, unclear, anything else"""
SHOTS = (("पिछले हफ़्ते नर्स ने मेरे पिताजी से ठीक से बात नहीं की।", "complaint"),
         ("The receptionist was rude to my wife.", "complaint"),
         ("सिस्टर मेरी को बता दीजिए, उन्होंने पापा का बहुत ध्यान रखा।", "praise"),
         ("Sister Mary was so kind to my dad.", "praise"),
         ("मेरी माँ का चश्मा आपके यहाँ रह गया।", "lost_item"), ("I left my umbrella in the waiting room.", "lost_item"),
         ("क्या मेरे भाई रवि आपके यहाँ भर्ती हैं?", "about_a_patient"), ("अरे, मुझे बैंक फ़ोन करना था।", "wrong_number"),
         ("भाई ने कहा था माँ की जाँच करवा दूँ।", "wants_a_visit"), ("My son fell and hurt his knee.", "wants_a_visit"),
         ("टैक्सी बुला दो।", "not_our_work"), ("आज बहुत गर्मी है।", "other"), ("I was there last month for my eyes.", "other"))

# Only a remark about something that happened is sorted, so an ordinary question does not wait for one more model call.
HAPPENED = re.compile(r"\b(?:was|were|had|did|didn't|got|left|lost|fell|forgot|came|went|told|took|made|kept|gave|waited|[a-z]{3,}ed|"
                      r"thank|complain\w*|complaint|rude|dirty)\b|था|थी|थे|गया|गई|गए|दिया|दी|रखा|देखा|पड़ा|धन्यवाद|शिकायत", re.I)

ASK_NUMBER = hospital_desk.ASK_CALL_BACK
OFFERS = re.compile(r"\b(?:staff|someone|pass|call you|team)\b.*\?$|स्टाफ़.*\?$", re.I)
SPEAKS = re.compile(r"\b(?:speak|talk|connect|transfer)\b", re.I)
SHALL_I = "Shall I pass this on to our staff?"
MORE = " Is there anything else I can help with?"


def sort(db, text):
    """The kind of remark, or "" when the model cannot be asked."""
    try:
        return model_memory.ask(db, "dialogue", "remark: " + text, lambda: sorted_by_model(text))
    except (model_gate.Busy, model_gate.Unavailable):
        return ""


def sorted_by_model(text):
    kinds = {"type": "object", "properties": {"kind": {"type": "string", "enum": list(KINDS)}}, "required": ["kind"]}
    import knowledge
    try:
        with runtime_trace.measure("remark.model"):
            result = model_gate.chat(verify=knowledge.ollama_tls(), priority=model_gate.GUIDE, body={
                "model": model_gate.model(), "think": False, "stream": False, "format": kinds,
                "options": {"temperature": 0, "num_predict": 20},
                "messages": [{"role": "system", "content": SORT},
                             *[{"role": role, "content": line} for said, kind in SHOTS
                               for role, line in (("user", said), ("assistant", json.dumps({"kind": kind})))],
                             {"role": "user", "content": text[:400]}]})
        result.raise_for_status()
        kind = json.loads(result.json()["message"]["content"])["kind"]
        return kind if kind in KINDS else ""
    except (httpx.HTTPError, KeyError, ValueError, TypeError, model_gate.Busy, model_gate.Unavailable):
        return ""


def offering(reply, kind=""):
    """The reply as it will be said, noting what a yes to it means. A remark for staff always ends in the offer."""
    if kind in FOR_STAFF and not OFFERS.search(reply):
        kept = [p for p in re.split(r"(?<=[.!?।])\s+", reply) if not p.endswith("?")]
        reply = " ".join([*kept, SHALL_I])
    if OFFERS.search(reply):
        what = "speak" if SPEAKS.search(reply) else FOR_STAFF.get(kind, CALL)
        state.record(expects="pass_on", pass_on=what)
    return reply


def leave(db, call, language, phone=None):
    """Put what the caller said on the staff list."""
    row = db.execute("""SELECT said FROM turns WHERE call_id=%s AND dialogue->>'expects'='pass_on'
                        ORDER BY at DESC LIMIT 1""", (call,)).fetchone()
    callbacks.leave(db, call, language, (row and row[0] or "")[:200], phone)


def answer(db, turn, words, ctx, language):
    """The reply to an answer to our offer or to the question for a number, or None when they said something else."""
    if ctx.expects not in {"pass_on", "pass_on_number", "pass_on_done"}:
        return None
    prior = (state.recent(db, turn.call_id)[:1] or [{}])[0]
    phone = hospital_desk.phone_number(words)
    refused = steps.TURNS_AWAY.search(turn.text) and not phone

    def done(reply, expects=""):
        state.aside("pass_on", mode="public", author="orchestrator")
        state.record(orchestrator="pass_on", expects=expects)
        return reply

    if phone:           # the number they were asked for, given with the yes, or put right after the read-back
        leave(db, turn.call_id, language, phone)
        return done(f"I heard {hospital_desk.grouped(phone)}. I have passed it on, and our staff will call you on that number."
                    + MORE, "pass_on_done")
    if ctx.expects == "pass_on_done":
        return None
    if ctx.expects == "pass_on":
        if refused and len(words.split()) <= 6:
            return done("No problem." + MORE)
        if not (steps.only_agrees(turn.text) or steps.agrees(turn.text) and len(words.split()) <= 6):
            return None
        if prior.get("pass_on") == "speak":
            return steps.Heard("speak to staff")
        if prior.get("pass_on") == NOTE:
            leave(db, turn.call_id, language)
            return done("Thank you. I have passed it on to our staff." + MORE)
        if line := callbacks.line_number(db, turn.call_id):     # a phone caller: we know the number, and they can still give another
            leave(db, turn.call_id, language, line)
            return done("Sure. I have passed it on, and our staff will call you on the number you are calling from." + MORE, "pass_on_done")
        return done("Sure. " + ASK_NUMBER, "pass_on_number")
    asked_twice = prior.get("pass_on") == "again"
    if refused or asked_twice or hospital_desk.NO_PHONE.search(words):
        leave(db, turn.call_id, language)
        return done("That's fine. I have passed on what you told me, without a number." + MORE)
    if hospital_desk.digits(words):
        state.record(pass_on="again")
        return done("Sorry, I need all ten digits. " + ASK_NUMBER, "pass_on_number")
    return None
