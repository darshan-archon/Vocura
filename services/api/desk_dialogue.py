"""Conversation while a hospital task is open. No record lookup or write tools for the model."""
import re
from dataclasses import dataclass

import httpx

import audit
import redact
import conversation
import hospital_desk
import dialogue_state as state
import dialogue_tools as tools
import model_memory
import more_visits
import reception_memory
import reception_public as reception
import natural
import resume
import waitlist
from knowledge import answer_question
from speech_rules import surface


# These are verified process facts and dialogue building blocks. Directory
# and guide facts come from the hospital at answer time, never model memory.
LINES = {
    "resume_type": "Yes, you can type in this call. Say resume booking when you want to start the check again.",
    "phone": "The mobile number helps me find the right hospital record before booking.",
    "lookup": "I use the mobile number to look up the patient's hospital record.",
    "dob": "The date of birth helps me check that I have the right patient.",
    "name": "I need the patient's details to complete the new registration.",
    "code": "The code checks access to the phone on the hospital record before I can continue.",
    "ask": "Are you comfortable continuing?",
    "alt": "We can leave that for now.",
    "decline": "That's okay, I'll stop asking.",
    "limit": "I can't finish this booking without verification.",
    "private": "I can't access private records without verification.",
    "public": "You can still ask about doctors or facilities, or speak with reception.",
    "anonymous": "For general questions you don't need to share personal details.",
    "new_visit": "A new booking needs a doctor and a time.",
    "existing": "For a visit already booked, I can help you check or change it after verification.",
    "which_visit": "Do you mean a new appointment or one you already have?",
    "process_detail": "If I find a matching record, I check the patient's identity.",
    "new_detail": "For a new patient, I can help with registration before we look at times.",
    "where": "We're still at the identity check for this booking. I haven't booked a visit for this request.",
    "optional": "You can decide later. I haven't booked anything for this request.",
    "progress": "First I check the patient record, then we can choose a doctor and time.",
    "confirm": "I'll ask before confirming a booking.",
    "fresh": "I won't use the earlier digits. Please start with the patient's full mobile number when you're ready.",
    "relative": "For someone else, use the patient's details rather than your own.",
    "type": "If you'd rather not say it aloud, you can type it in this call.",
    "voice": "If speaking isn't convenient, I can ask reception to help.",
    "unclear": "I'm not sure what you meant.",
    "clarify": "Would you like to continue, ask a question or pause here?",
    "help": "I can help with appointments, explain registration or look up hospital information.",
    "other": "I can only help with hospital reception.",
    "listen": "Of course, what's on your mind?",
    "loop": "Sorry, I was repeating myself.",
    "reset": "Let's start again.",
    "withdraw": "I've stopped this request without changing any appointments.",
    "continue": "We can come back to the booking whenever you're ready.",
    "got": "I have a number waiting for confirmation.",
    "missing": "Sorry, I don't have a complete number to check.",
    "repeat": "Would it help to try the first five digits, or would you prefer to pause?",
    "repeat_alt": "Let me put it another way.",
    "namecheck": "I have a name waiting for confirmation.",
    "step": "I haven't completed that check yet.",
    "resume": "Would you like to go back to your request?",
    "specify": "What would you like to know about the hospital?",
    "desk": "You can say staff if you'd prefer to talk to someone.",
    "timing": "I heard two different times.",
    "choice": "Which time should I use?",
    "recheck": "Before we continue, please check the detail I read back.",
    "how": "What can I help with instead?",
    "directory": "Which department would you like to hear about?",
    "unverified": "I can't verify that from the hospital information I have.",
    "alternative": "We can discuss general information without that check.",
    "refused": "I won't ask for personal details while we're discussing general information.",
    "partial": "I have only part of the number.",
    "resumed": "Let's pick up where we left off.",
    "welcome": "We can start with a question about the hospital or a new appointment.",
    "choosing": "You can choose a doctor or ask for the earliest available time.",
    "simpler": "Let's take it one step at a time.",
    "choose": "What would you like to find out first?",
    "switch": "Of course. What would you like to talk about instead?",
    "uncertain": "What part would you like me to explain?",
    "narrow": "Is it the identity check or choosing a doctor and time?",
    "different": "Would you prefer to type your question or speak with reception?",
    "ask_topic": "Which subject should I go back to?",
    "cost_help": "Are you asking about the consultation fee or how to pay?",
    "visit_help": "What would help you plan your visit?",
    "wayfinding": "Where would you like to go in the hospital?",
    "doctor_help": "Would you like to hear the departments or tell me what you need help with?",
    "public_first": "Of course. What would you like to know about the hospital?",
}


def say(*keys):
    return " ".join(LINES[key] for key in keys if key)


FIELDS = frozenset({"phone", "confirm_phone", "name", "confirm_name", "who", "whose", "relation", "dob", "new_dob", "confirm_dob", "code"})
STOPPED = {"declined", "declined_book"}


@dataclass(frozen=True)
class Context:
    field: str
    purpose: str
    web: bool
    partial: bool
    last: str
    language: str
    mode: str = ""
    suspended: bool = False
    expects: str = ""

    @property
    def active(self):
        return self.field in FIELDS

    @property
    def declined(self):
        return self.purpose in STOPPED

    def evidence(self, db, call, text):
        history = state.project(state.recent(db, call))
        day, period, doctor = db.execute("""SELECT preferred_date IS NOT NULL, period, doctor_choice
            FROM calls WHERE id=%s""", (call,)).fetchone()
        # Include preference state but no dates, clinician or patient identifiers.
        return dict(version=11, memory=reception_memory.context(db, call, text), planner=tools.model(), field=self.field, task=self.purpose, partial=self.partial,
                    has_day=day, period=period if period in {"morning", "afternoon"} else None,
                    doctor_choice=doctor,
                    language=self.language, typing=self.web, suspended=self.suspended,
                    available=tools.index(db, self.language, text, history["recent"]), **history)


def topic_of(reply):
    if not reply:
        return ""
    if " has Dr " in reply or " sees patients in " in reply:
        return "doctors"
    if reply.startswith("The hospital has "):
        return "departments"
    if reply.endswith(tuple(hospital_desk.REASK.values()) + (hospital_desk.ASK_PHONE,)):
        return "requested_field"
    if redact.READBACK.match(reply) or reply.startswith(("I have the name as ", "I have the date of birth as ")):
        return "readback"
    if valid_question(reply):
        return "clarifying"
    return next((key for key, line in LINES.items() if reply.startswith(line)), "")


def after_aside(ctx, previous):
    return bool(state.ordinary(ctx.mode) or ctx.last or topic_of(previous) not in ("", "requested_field", "readback")
                or re.search(r" (?:is on the |sees patients in |has Dr )", previous))


def context(db, call, previous, language, offered=None):
    field, purpose, channel, partial, sourced, prior = db.execute("""
        SELECT s.stage,s.purpose,c.channel,s.stage='phone' AND s.phone IS NOT NULL AND
            s.updated_at > now()-interval '60 seconds',
            EXISTS(SELECT 1 FROM answer_sources a WHERE a.call_id=c.id AND a.turn_id=(
                SELECT turn_id FROM turns WHERE call_id=c.id ORDER BY at DESC LIMIT 1)),
            (SELECT dialogue FROM turns WHERE call_id=c.id ORDER BY at DESC LIMIT 1)
        FROM calls c LEFT JOIN hospital_sessions s ON c.id=s.call_id WHERE c.id=%s""",
        (call,)).fetchone()
    last = next((key for key, line in LINES.items() if previous.endswith(line)), "")
    if sourced:
        last = "hospital_guide"
    if offered:
        field, purpose = "offer", "book"
    prior = prior or {}
    return Context(field or "", purpose or "", channel == "web", bool(partial), last, language,
                   prior.get("mode", ""), bool(prior.get("suspended")), prior.get("expects", ""))


# Full-utterance fast path for frequent unambiguous conversation. Any extra
# content, including a qualifier or new symptom, retains the free-speech screen.
FIELD = (r"(?:(?:my|the|a|your|his|her) )?(?:(?:phone|mobile|contact) )?"
         r"(?:number|mobile|phone|details|information|info|date of birth|dob|name|code|otp|that|this|it)")
WHY = re.compile(
    rf"what (?:do|would) you (?:need|require) my (?:number|phone number|mobile number|date of birth|dob|details)(?: for)?|"
    rf"(?:but )?why (?:(?:do|would|did) )?(?:you|u) (?:need|want|require|asking for|ask for) {FIELD}|"
    rf"why are (?:you|u) asking (?:me )?for {FIELD}|why (?:is|do i have to give) {FIELD}(?: needed|required)?|"
    r"(?:aapko |apko )?(?:mera |meri )?(?:phone |mobile )?(?:number|naam|dob|details) (?:kyu|kyun|kyon) (?:chahiye|chaiye|mang rahe ho)|"
    r"(?:आपको )?(?:मेरा |मेरी )?(?:फोन |मोबाइल )?(?:नंबर|नम्बर|नाम|जन्मतिथि|जानकारी) (?:क्यों|क्यूं) (?:चाहिए|चाहिये|मांग रहे हो)")
DECLINE = re.compile(
    r"(?:(?:i'd|i would) (?:rather not|prefer not to)|i (?:don't|do not) want to|i won't) "
    r"(?:give|share|provide|disclose)(?: you)? (?:that|it|this|those details|my information)(?: out)?|"
    rf"(?:i (?:really )?(?:don't|do not) feel comfortable|(?:i'm|i am) (?:really )?not comfortable) "
    rf"(?:giving|sharing|disclosing|providing) (?:that|it|this|{FIELD})(?: out)?(?: (?:here|over the phone))?|"
    rf"(?:i )?(?:don't|dont|do not|would rather not|prefer not to|won't|will not|wouldn't|can't|cannot)"
    rf"(?: want to| wanna| like to)? (?:give|share|say|tell|provide|disclose)(?: you)?(?: {FIELD})?(?: over (?:a|the) (?:phone|call))?|"
    rf"(?:please )?(?:stop asking(?: me)?(?: for {FIELD})?|don't ask(?: me)?(?: for {FIELD})?)|"
    rf"(?:i'm|im|i am) (?:not comfortable|uncomfortable) (?:sharing|giving)(?: {FIELD})?|"
    r"(?:(?:nahi|nahin|nhi) )?(?:(?:main|mujhe) )?(?:apna |mera )?(?:mobile |phone )?number (?:nahi|nahin|nhi) "
    r"(?:dena|dunga|dungi|bataunga|bataungi)(?: chahta| chahti)?(?: (?:please )?(?:dobara |phir )?mat (?:puchna|poochna|poochiye))?|"
    r"(?:nahi|nahin|nhi) dena (?:mujhe )?(?:apna |mera )?number|"
    r"(?:(?:मैं|मुझे) )?(?:अपना |मेरा )?(?:फोन |मोबाइल )?(?:नंबर|नम्बर|नाम) नहीं (?:देना|दूंगा|दूंगी)(?: चाहता| चाहती| है)?")
BEFORE = r"(?:(?:actually|please|hey|okay|well|first|before (?:booking|that|we book|we continue)) )*"
DIRECTORY = re.compile(
    BEFORE + r"(?:(?:can|could|would) you (?:please )?)?(?:(?:tell|show|give) me )?"
    r"(?:(?:which|what|all|the) )?(?:departments|specialties|specialities)(?: (?:do )?you have| are (?:there|available)| list)?|"
    r"(?:what|which) departments does (?:the|your) hospital have|कौन से विभाग हैं|kaun se departments hain")
BACK = re.compile(r"(?:(?:okay|ok|yes|actually) )?(?:(?:let's|lets|can we|could we|please) )?"
                  r"(?:back to|get back to|go back to|return to|resume|continue(?: with)?)"
                  r"(?: (?:the |my |that )?(?:booking|appointment|registration|request|process))?|"
                  r"आगे बढ़िए|जारी रखो|बुकिंग जारी रखें|continue karo|waapas booking pe chalo")
STOP = re.compile(r"(?:please )?(?:(?:(?:never mind|nevermind|actually) )?(?:let's |lets |we can )?"
                  r"(?:leave (?:it|this|things) (?:here|there)|stop (?:here|now)|end this request)|stop|cancel (?:this|the request|the process|registration)|"
                  r"i(?:'ve| have)? changed my mind(?: about (?:booking|this))?|"
                  r"i (?:don't|dont|do not) (?:want to|wanna) (?:book|register)(?: (?:anymore|now))?|"
                  r"(?:please )?don't register me|बुकिंग नहीं करनी|रहने दो)")
RESTART = re.compile(r"(?:(?:can we|please|let's|lets) )?(?:start (?:again|over|from scratch)|restart(?: the process)?|फिर से शुरू करो)")
HELP = re.compile(r"what (?:else )?can (?:you|u) (?:actually )?(?:do|help (?:me )?with)(?: for me)?|"
                  r"(?:और )?क्या (?:क्या )?कर सक(?:ते|ती) (?:हो|हैं)|what can i ask you(?: instead)?")
ASK = re.compile(r"(?:(?:can|could|may) i (?:just )?ask (?:you )?(?:a question|something(?: else)?)|"
                 r"i (?:need|want) (?:help with|to ask) something else|मुझे बस जानकारी चाहिए)")
SIMPLE = re.compile(r"(?:can you |could you |please )?(?:say|explain|put) (?:that|it|this)"
                    r"(?: (?:again|another way|differently|in (?:plain english|simpler words|simple terms)))?|"
                    r"i (?:don't|dont|do not) (?:understand|get it)|समझ नहीं आया")
# An explicit request for a human should survive a slow or absent planner.
# Require the entire utterance here. A symptom in the same turn still gets screened.
RECEPTION = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:connect|put|transfer|pass|switch) (?:me|us) "
    r"(?:through )?(?:to|with) (?:a |the )?(?:real |live )?(?:person|receptionist|operator|reception)(?: please)?|"
    r"(?:(?:can|could|may) i (?:speak|talk) to )?(?:a |the )?(?:real |live )?(?:receptionist|person|operator)(?: please)?|"
    r"(?:(?:can|could|would) you |please )?(?:get me|connect me to|let me speak to) (?:someone|somebody)(?: else)?(?: please)?|"
    r"(?:(?:can|could|would) )?(?:somebody else|someone else|a (?:real )?(?:human|person|receptionist)|"
    r"another (?:person|receptionist)) (?:please )?(?:help|assist|speak to|talk to) (?:me|us)(?: please)?")
TYPE = re.compile(r"(?:can|could|may) i (?:just )?(?:type|write|text)(?: it| that)?(?: instead)?")
TIMES = re.compile(r"(?:actually )?(?:tomorrow |today )?(morning|afternoon|evening) (?:or|no|and) "
                   r"(?:tomorrow |today )?(morning|afternoon|evening)")


# Only whole feedback about the exchange. Never match "this isn't
# helping my pain" or remove a frustrating preamble from a safety check.
FEEDBACK = re.compile(
    r"(?:(?:i'm|i am) (?:really |getting )?(?:annoyed|frustrated) )?"
    r"(?:that|this|your answer|your reply) (?:doesn't help|does not help|isn't helpful|wasn't helpful)")


def quick(raw, ctx):
    # IndicConformer can insert a stray virama after the nasal vowel
    # in "number". Restrict the repair to this token and the full-turn
    # recognition below. Never rewrite the safety input or a digit value.
    text = natural.spelling(raw).replace("नं्बर", "नंबर")
    if PAUSE_TASK.fullmatch(text):
        return "pause"
    if RECEPTION.fullmatch(text):
        return "person"
    # Complete requests to ask or understand something are not consent
    # to collect a number. Keep the next question about the caller's goal.
    if len(text) <= 155:
        polite = COURTESY.sub("", text, count=1)
        if ASK_ABOUT_VISIT.fullmatch(polite):
            return "visit_help"
        if WAYFINDING.fullmatch(polite):
            return "wayfinding"
        if ASK_PERMISSION.fullmatch(polite) or GENERAL_QUESTION.fullmatch(polite):
            return "listen"
        if DIRECTORY.fullmatch(polite.removesuffix(" first").removesuffix(" please")):
            return "departments"
        if HOW_IT_WORKS.fullmatch(polite):
            return "next"
        if UNSURE_DOCTOR.fullmatch(polite):
            return "doctor_help"
    if REPAIR.fullmatch(text):
        return "repair" if state.ordinary(ctx.mode) or not ctx.active else "explain"
    if SWITCH.fullmatch(text):
        return "switch"
    if ACCESS.fullmatch(text):
        return "alternatives"
    if PROCESS.fullmatch(text) or PROCEDURE.fullmatch(text):
        return "next"
    if PRIVATE_ENQUIRY.fullmatch(text):
        return "explore"
    if BROWSE_FIRST.fullmatch(raw) or BROWSE_FIRST.fullmatch(text):
        return "public_first"
    if HELP.fullmatch(text.removeprefix("आप ")):
        return "help"
    if ASK.fullmatch(text) or ASK_FIRST.fullmatch(text):
        return "listen"
    if WHY.fullmatch(text) or (ctx.active and text in {"why", "why though", "kyu", "kyun", "क्यों"}):
        return "why"
    if DECLINE.fullmatch(text) or WITHHOLD_DETAILS.fullmatch(text):
        return "decline"
    if ctx.active and PRIVACY_PAUSE.fullmatch(text):
        return "defer"
    if TYPE.fullmatch(text):
        return "type"
    if (text in {"you keep repeating yourself", "you keep asking the same thing", "you are not listening"}
            or FEEDBACK.fullmatch(text)):
        return "frustrated"
    if ctx.active:
        if STOP.fullmatch(text):
            return "stop"
        if RESTART.fullmatch(text):
            return "restart"
        if SIMPLE.fullmatch(text) and text != "say that again":
            return "repair" if state.ordinary(ctx.mode) else "explain"
        if ctx.purpose == "book" and (match := TIMES.fullmatch(text)) and match[1] != match[2]:
            return "ambiguous_time"
        if text in {"no", "no thanks", "no thank you", "नहीं", "nahi"} and (
                ctx.field == "phone" or ctx.last == "ask"):
            return "decline"
    if ctx.active or ctx.declined or ctx.field in {"offer", "cancel", "move"}:
        if BACK.fullmatch(text):
            return "resume"
    return None


# Generated conversation can express empathy and ask about the caller's
# goals. Hospital facts, names, commitments and permissions require tools.
SOCIAL = re.compile(
    r"(?:(?:I(?:'m| am) |I'm really )?sorry(?: for (?:the |any )?(?:confusion|mix.up|delay|misunderstanding)|"
    r" (?:I missed that|about that|that (?:was|is) confusing|for repeating myself))?|"
    r"I (?:understand|hear you|see)(?: (?:your concern|that|how (?:frustrating|confusing) (?:that|this) (?:is|can be)))?|"
    r"(?:thanks|thank you)(?: for (?:explaining|clarifying|letting me know|your patience|sharing that))?|"
    r"(?:of course|no problem|no rush|take your time|let's (?:start|slow down|take (?:it|this) (?:one step at a time|slowly))))[.!]?", re.I)
SOCIAL_HI = re.compile(r"(?:जी[،, ]+)?(?:मैं समझ सकती हूँ|मैं समझ रही हूँ|कोई बात नहीं|आराम से बताइए|"
                       r"माफ़? कीजिए|(?:बताने के लिए )?धन्यवाद)[।.]?")


def social(text, language):
    return bool(isinstance(text, str) and len(text) <= 70
                and ((SOCIAL_HI if language == "hi-IN" else SOCIAL).fullmatch(text)
                     or (language == "en-IN" and reception.CAPABILITY.fullmatch(text))))


def valid_question(text, language="en-IN"):
    return reception.question(text, language)


def plan(text, evidence):
    """The model authors a sequence of public reads and/or an original question."""
    actions, question, lead = tools.propose(text, evidence)
    if evidence.get("clarify") and actions == ["unknown"] and (
            not valid_question(question, evidence["language"]) or (
                evidence.get("task") == "book" and re.search(r"(?:to book|schedule an appointment)", question, re.I))):
        raise ValueError("Unsafe or unusable clarification")
    if question and evidence.get("contract") and evidence.get("memory"):
        from spoken_reply import repeated
        history = evidence["memory"].get("history", [])
        if not evidence.get("interrupted") and any(repeated(question,answer) for _,answer in history[-2:]):
            raise ValueError("Repeated clarification")
    if question and not valid_question(question, evidence["language"]) and actions == ["unknown"] and "memory" in evidence:
        raise ValueError("Unsupported dialogue act")
    if isinstance(lead, str) and social(lead, evidence["language"]):
        actions.insert(0, lead)
    if valid_question(question, evidence["language"]):
        actions.append(question)
    return actions


# A short reply belongs to the question that was actually asked.
# These are information topics only, never fields, actions or consent.
DETAIL = {
    "identity": re.compile(r"(?:the )?(?:identity|verification|identity check|check|checking|पहचान|जाँच|पहचान की जाँच)"),
    "scheduling": re.compile(r"(?:the )?(?:doctor|time|scheduling|choosing (?:a )?doctor(?: and time)?|"
                            r"doctor and time|choosing|डॉक्टर और समय|समय|डॉक्टर)"),
}
ORDINAL = re.compile(r"(?:the )?(first|second|former|latter|पहला|दूसरा)(?: one| part| option)?(?: please)?")


def clarification_answer(db, turn, ctx, previous):
    if (ctx.mode != "clarify" or not ctx.active or ctx.suspended or turn.interrupted
            or not (ctx.expects == "identity_or_schedule" or
                    not ctx.expects and previous.endswith(LINES["narrow"]))):
        return None
    choices = state.recent(db, turn.call_id)[0].get("choices")
    if choices != ["identity", "scheduling"]:
        return None
    raw = surface(turn.text)
    if ordinal := ORDINAL.fullmatch(raw):
        key = choices[0 if ordinal[1] in ("first", "former", "पहला") else 1]
    else:
        key = next((k for k in choices if DETAIL[k].fullmatch(raw)), None)
    if key:
        state.aside(key)
        return say(reason(ctx), "alternative") if key == "identity" else say("choosing", "confirm")
    return None


def clarify(ctx, previous):
    if ctx.mode == "clarify":
        return say("help", "desk") if not previous.endswith(LINES["desk"]) else say("listen")
    if ctx.active and ctx.field in FIELDS and not ctx.suspended:
        return say("clarify")
    if ctx.suspended or ctx.declined:
        return say("anonymous", "choose")
    return say("unclear", "clarify" if ctx.active else "specify")


def objection(db, turn, ctx, previous, handoff, *, withdraw):
    """An objection and an independent public question can both be honoured."""
    if withdraw:
        answer = response(db, turn, ctx, "decline", previous, handoff)
    else:
        state.record(suspended=True)
        state.aside("decline", mode="objection")
        answer = say("alt", "anonymous", "public")
    keys = tools.mentions(surface(turn.text))
    import contextual
    if (contextual.enabled() and contextual.COST_QUESTION.search(surface(turn.text))
            and not contextual.FACILITY_PRICE.search(surface(turn.text)) and "consultation_fee" not in keys):
        keys = [*keys,"consultation_fee"]
    if keys and re.search(r"\b(?:where|what|when|how|tell|kahan|kab|kya|batao|bataye|bataiye)\b|कहाँ|कब|क्या|बताइ", surface(turn.text)):
        parts = tools.read(db, turn, ctx.language, keys)
        state.record(topics=["decline", *keys[:3]])
        return " ".join([say("decline" if withdraw else "alt"), *parts])
    return answer


def choose_subject(db, turn, text, ctx, previous):
    """Never merge multiple patients' preferences or start a lookup on a guess."""
    evidence = ctx.evidence(db, turn.call_id, text)
    import contextual
    evidence.update(clarify=True, separate=True)
    if contextual.enabled():
        evidence.update(contract=contextual.VERSION, available=[])
    state.aside("visit", mode="clarify")
    state.record(expects="visit_subject")
    try:
        moves = model_memory.ask(db, "dialogue", text, lambda: plan(text, evidence), evidence)
        line = moves[-1]
        if valid_question(line, ctx.language) and line != previous and re.search(
                r"\b(?:whose|who|first|which person)\b|पहले|किसकी|किसके", line, re.I):
            state.record(author="model", planner=tools.model())
            return line
    except (ValueError, KeyError, TypeError, IndexError, httpx.HTTPError):
        state.record(recovery="subject")
    return "Whose visit would you like to discuss first?"


def converse(db, turn, text, ctx, previous, handoff):
    """Entered only after independent safety screening, before a field can consume an aside."""
    raw = surface(turn.text)
    if PRIVATE.search(raw) and OBJECT.search(raw):
        return objection(db, turn, ctx, previous, handoff, withdraw=True)
    if ctx.active and PRIVATE.search(raw) and (RESERVATION.search(raw) or HESITATE.search(raw)):
        # A concern about consent is enough to suspend. Don't wait for a
        # generation request and never infer an irreversible withdrawal.
        return objection(db, turn, ctx, previous, handoff, withdraw=False)
    if (ctx.active and PURPOSE.search(raw) and not tools.mentions(raw)
            and (PRIVATE.search(raw) or re.search(r"\b(?:this|that|information|it|info)\b", raw))):
        return response(db, turn, ctx, "why", previous, handoff)
    if (PRIVATE.search(raw) and NO_DETAILS.search(raw)) or (BROWSE.search(raw) and not tools.mentions(raw)):
        state.aside("anonymous" if PRIVATE.search(raw) else "listen")
        if PRIVATE.search(raw):
            return say("anonymous", "choose")
        return say("public_first")
    if DELIBERATION.search(raw) and not re.search(r"\b(?:what|where|why) (?:is|are|do|can)\b", raw):
        return response(db, turn, ctx, "pause", previous, handoff)
    direct = tools.mentions(raw)
    if ctx.mode == "public" and not direct:
        if resolved := tools.follow(db, turn, ctx.language, raw, ctx.mode):
            return resolved
    if answer := tools.multi(db, turn, ctx.language):
        return answer
    # An explicit directory request needs live data, not a cached policy.
    if natural.plain_question(raw) or PUBLIC_TOPIC.search(raw):
        answer = hospital_desk.about(db, turn.call_id, "", raw, ctx.language)
        if answer:
            state.aside("directory", author="directory")
            return answer
    if re.search(r"\b(?:doctors|specialists)\b|डॉक्टरों", raw) and re.search(
            r"\b(?:about|list|who|names|kaun|baare|bare)\b|कौन|बारे|सूची", raw):
        state.aside("directory", author="directory")
        return (hospital_desk.about(db, turn.call_id, "which doctors", raw, ctx.language)
                or response(db, turn, ctx, "departments", previous, handoff))

    # Resolve explicit public topics from approved rows. Underspecified and
    # indirect requests go through the planner, with the same public index.
    if ("documents" in direct and re.search(r"\b(?:later|postpone|skip|defer)\b", raw) and ctx.active):
        return response(db, turn, ctx, "decide", previous, handoff)
    if tools.unsupported(raw, direct):
        state.aside("unverified", mode="clarify")
        state.record(open=direct)
        return say("unverified", "desk")
    if len(direct) == 1 and not re.search(
            r"\b(?:why|instead of|except|cancel|reschedule|not sure)\b", raw):
        return interpret(db, turn, ctx, previous, direct, handoff)
    if PUBLIC_TOPIC.search(raw):
        return answer_question(db, turn, ctx.language)
    signal = subject(raw, ctx)
    if signal:
        return response(db, turn, ctx, signal, previous, handoff)
    evidence = ctx.evidence(db, turn.call_id, text)
    import contextual
    if contextual.enabled() and not ctx.declined and not ctx.suspended and ctx.field not in contextual.PROTECTED:
        evidence["contract"] = contextual.VERSION
        evidence["declined"] = ctx.declined
        if ctx.language == "hi-IN" and not ctx.active:
            evidence["last_goal"] = (state.recent(db, turn.call_id) or [{}])[0].get("goal")
        # Carry only the recent communication check, never an acoustic score
        # or a clinical inference. Existing escalation remains independent.
        evidence["audio_check"] = db.execute("""SELECT EXISTS(
            SELECT 1 FROM call_events WHERE call_id=%s AND kind='audio.check_in'
              AND at > now()-interval '45 seconds')""", (turn.call_id,)).fetchone()[0]
    # A compact free question for a genuinely unresolved goal. With no
    # subject there is nothing to retrieve, even if the last turn had one.
    # An ungrounded permission question must not turn into permission,
    # small talk or a pause because the prompt mentions a waiting room.
    if (not evidence["available"] and not direct and re.search(
            r"\b(?:permitted|allowed|policy|policies|rules?)\b|अनुमति|नियम", raw)):
        state.aside("unverified", mode="clarify")
        state.record(tool={"name": "guide", "status": "unavailable"})
        return say("unverified", "desk")
    if (tools.SERVICE_QUERY.search(raw) and not evidence["available"] and not direct
            and "departments" not in tools.options(raw, evidence)):
        state.aside("unverified", mode="clarify")
        return say("unverified", "desk")
    if (UNCERTAIN.search(raw) or (evidence.get("contract") and re.search(
            r"\b(?:options|undecided|unclear|samajh|unsure|confusion|confused)\b|उलझन|शुरुआत|अलग काम|तय नहीं|किस पर बात", raw)
            and not evidence["available"])) and not direct and not PRIVATE.search(raw) and not re.search(
            r"\b(?:person|someone|receptionist|operator|transfer|speak to|wait|hold)\b", raw):
        evidence["clarify"] = True
        evidence["available"] = []
    try:
        moves = model_memory.ask(db, "dialogue", text, lambda: plan(text, evidence), evidence)
        if evidence.get("contract"):
            state.record(contract=contextual.VERSION, repaired=getattr(moves, "repaired", False))
            if getattr(moves, "goal", None):
                state.record(goal=moves.goal)
        state.record(planner=tools.model(), decisions=[v for v in moves if v in tools.PUBLIC or v in tools.ACTS])
    except (ValueError, KeyError, TypeError, IndexError, httpx.HTTPError) as exc:
        if evidence.get("contract"):
            # Record only closed reason codes. Never send raw model text or
            # exception messages to staff events or persistent call metadata.
            category = {"Unsafe or unusable clarification":"question",
                        "Unverified statement":"claim", "Invalid read request":"tool",
                        "Empty response":"empty", "Unexpected fields":"structure", "Repeated clarification":"repeat"}.get(str(exc))
            state.record(contract=contextual.VERSION, planner=tools.model(),
                         rejected=category or ("provider" if isinstance(exc,httpx.HTTPError) else "structure"))
        state.record(recovery="unavailable" if isinstance(exc, httpx.HTTPError) else "invalid")
        # After the independent safety screen only. A recognisable public
        # subject can still be retrieved when the dialogue model times out.
        moves = tools.fallback(raw, evidence) or ["unknown"]
        # A failed draft still has a known conversational subject. Offer
        # grounded choices only when neither records nor changes are involved.
        if (evidence.get("contract") and moves == ["unknown"] and not previous
                and not ctx.active and not ctx.suspended and not ctx.declined and not direct
                and not (PRIVATE.search(raw) or contextual.PRIVATE.search(raw)
                         or contextual.CHANGE.search(raw) or contextual.FORM.search(raw))):
            import exploring
            if re.search(r"\b(?:pehli|pahli|first) (?:baar|bar|time|visit)\b|पहली बार",raw):
                return exploring.offer("first")
            if re.search(r"\b(?:registration|registering|get started|in person|reservation)\b", raw):
                return exploring.offer("form")
            if re.search(r"\b(?:accompany|coming|arranging|travel|travelling|parents)\b", raw):
                return exploring.offer("visit")

    if moves == ["unknown"] and tools.SERVICE_QUERY.search(raw) and not evidence.get("clarify"):
        state.aside("unverified", mode="clarify")
        return say("unverified", "desk")
    if (moves == ["unknown"] and not ctx.active and not ctx.suspended and not ctx.declined
            and not previous and not direct and not PRIVATE.search(raw)):
        prompt = ("cost_help" if COST_CONTEXT.search(raw) else
                  "visit_help" if VISIT_CONTEXT.search(raw) else None)
        if prompt:
            state.aside(prompt, mode="clarify")
            return say(prompt)
    if evidence.get("clarify"):
        if evidence.get("contract") and moves == ["unknown"] and not ctx.active and not ctx.declined:
            import exploring
            return exploring.offer("first")
        if moves == ["unknown"]:
            return response(db, turn, ctx, "repair", previous, handoff)
        if len(moves) > 1 and moves[0] == "unknown" and not previous:
            moves[0] = "help"
    return interpret(db, turn, ctx, previous, moves, handoff)


PUBLIC_TOPIC = re.compile(
    r"\b(?:parking|pharmacy|visiting hours|opening hours|walk ins?|wheelchairs?|accessible|"
    r"cafeteria|toilets?|drinking water|wheelchair ramp|documents|lifts?|directions)\b|"
    r"पार्किंग|व्हीलचेयर|शौचालय|फार्मेसी|मिलने का समय")


def stop_draft(db, call, ctx, *, declined=False):
    # Changing one's mind cannot cancel an existing visit, waive a check,
    # clear a failed-verification lock, or keep a partial credential alive.
    if not ctx.active:
        return
    purpose = "declined_book" if declined and ctx.purpose == "book" else "declined" if declined else "stopped"
    db.execute("""UPDATE hospital_sessions SET stage='done', purpose=%s, request=NULL,
        target=NULL, new_slot=NULL, phone=NULL, name=NULL, candidates=NULL, patient=NULL,
        born=NULL, born_part=NULL, code_digest=NULL, code_until=NULL, updated_at=now()
        WHERE call_id=%s AND stage=ANY(%s)""", (purpose, call, list(FIELDS)))
    db.execute("""UPDATE calls SET offered=NULL,slot_choices=NULL,offer_expires_at=NULL,wants_day=NULL
        WHERE id=%s""", (call,))
    more_visits.let_go(db, call)
    resume.forget(db, call)
    audit.record(db, call, "call.withdrawn")


def reason(ctx):
    if ctx.field in {"dob", "who", "whose"}:
        return "dob" if ctx.field == "dob" else "lookup"
    if ctx.field in {"name", "confirm_name", "new_dob", "confirm_dob"}:
        return "name"
    if ctx.field == "code":
        return "code"
    return "phone" if ctx.purpose == "book" else "lookup"


def response(db, turn, ctx, move, previous, handoff):
    call = turn.call_id
    if move == "decline" and ctx.active and ctx.field == "phone" and hospital_desk.misses(db, call):
        # "No" to "it may be under another number" is not a wish for privacy. They still need their visit found.
        hospital_desk.save(db, call, stage="failed", born=None)
        return handoff(db, call, "Patient record not matched")
    if move in {"stop", "restart", "decline"}:
        state.aside(move, mode="reset")
        state.record(suspended=False)
    elif move == "resume":
        state.record(mode="workflow")
    elif move not in {"person", "progress", "type"}:
        state.aside(move, mode="pause" if move == "pause" else "aside")
    if move == "person":
        return handoff(db, call, "Caller requested staff")
    if move == "decline":
        stop_draft(db, call, ctx, declined=True)
        if ctx.declined:
            return say("refused", "specify")
        limit = ("limit" if ctx.purpose == "book" else "private") if ctx.active else None
        return say("decline", limit, "public")
    if move in {"stop", "restart"}:
        stop_draft(db, call, ctx)
        db.execute("""UPDATE calls SET preferred_date=NULL,wanted_time=NULL,period='any',doctor_choice=NULL,
                      slots_asked=false WHERE id=%s""", (call,))
        return say("reset", "specify") if move == "restart" else say("withdraw", "how")
    if move == "defer":
        return objection(db, turn, ctx, previous, handoff, withdraw=False)
    if move == "why":
        if ctx.suspended:
            return say(reason(ctx), "alternative")
        if ctx.last == "ask" or ctx.declined:
            return say("lookup", "alternative")
        return say(reason(ctx), "ask" if ctx.active else "anonymous")
    if move == "switch":
        return say("switch")
    if move == "repair":
        state.aside("repair", mode="clarify")
        if ctx.mode == "public" or (ctx.mode == "aside" and ctx.last in {"specify", "listen"}):
            seen = tools.history(db, call)
            if seen:
                # Preserve every qualification, including second sentences
                # such as child accompaniment and referral requirements.
                if state.recent(db, call)[0].get("followup") == "rephrase":
                    return say("uncertain", "desk")
                parts = tools.read(db, turn, ctx.language, seen[:1])
                if parts and not state.snapshot().get("open"):
                    state.aside(seen[0], mode="public", author="guide")
                    state.record(followup="rephrase")
                    return say("simpler") + " " + tools.explain_passage(parts[0])
        if ctx.suspended or ctx.declined:
            return say("anonymous", "choose")
        if ctx.mode == "clarify" and (ctx.expects == "identity_or_schedule"
                                    or previous.endswith((LINES["narrow"], LINES["uncertain"]))):
            return say("different" if ctx.web else "desk")
        if ctx.active:
            if ctx.purpose == "book":
                state.record(choices=["identity", "scheduling"], expects="identity_or_schedule")
                return say("simpler", "narrow")
            return say("simpler", "uncertain")
        return say("welcome", "choose")
    if move == "explain":
        return say("repeat_alt", reason(ctx), "alternative") if ctx.active else say("help")
    if move == "resume":
        if ctx.suspended:
            state.aside("resume", mode="permission")
            state.record(expects="resume_consent")
            return say("limit" if ctx.purpose in {"book", "declined_book"} else "private", "ask")
        if ctx.active:
            prompt = hospital_desk.REASK[ctx.field]
            if ctx.partial:
                length = db.execute("SELECT length(phone) FROM hospital_sessions WHERE call_id=%s",
                                    (call,)).fetchone()[0]
                prompt = hospital_desk.PARTIAL_PHONE.get(length, prompt)
            return say("resumed") + " " + prompt
        if ctx.purpose == "declined_book":
            return say("limit", "ask")
        return say("help")
    if move == "progress":
        if ctx.partial:
            return say("partial", "type" if ctx.web else "voice")
        if ctx.field == "phone":
            if ctx.last == "repeat":
                return say("type" if ctx.web else "voice")
            return say("missing", "repeat")
        if ctx.field == "confirm_dob":
            return hospital_desk.REASK[ctx.field]
        if ctx.field in {"confirm_name", "confirm_phone"}:
            return say("namecheck" if ctx.field == "confirm_name" else "got") + " " + hospital_desk.REASK[ctx.field]
        return say("step", "desk") if ctx.active else say("specify")
    if move == "departments":
        rows = db.execute("""SELECT department FROM clinics WHERE active AND source='hospital'
            GROUP BY department ORDER BY min(his_doctor)""").fetchall()
        if not rows:
            return say("unverified", "desk")
        listing = hospital_desk.listing([r[0] for r in rows], "and")
        return f"The hospital has {listing}. Which one would you like?"
    if move == "guide":
        return (hospital_desk.about(db, call, "", turn.text, ctx.language)
                or answer_question(db, turn, ctx.language))
    if (move == "next" and not ctx.suspended and not ctx.declined and
            (ctx.field in {"", "done"} or (ctx.field=="phone" and ctx.purpose=="book"))):
        import contextual
        if (contextual.enabled() and contextual.REGISTRATION_INFO.search(surface(turn.text))
                and contextual.public_index.scope(surface(turn.text)) == "registration"):
            if ctx.field=="phone":
                return contextual.registration_detour(db,turn,ctx,"registration")
            state.aside("registration", mode="public", author="guide")
            return " ".join(reception.public_read(db,turn,ctx.language,["registration"]).passages)
    if move == "next" and ctx.field in {"offer", "cancel", "move"}:
        return say("resume")
    if move == "visits":
        return say("new_visit", "existing", "which_visit")
    if move == "next" and ctx.last == "confirm":
        return say("process_detail", "new_detail")
    if move == "next":
        return say("progress", "confirm") if ctx.purpose in ("", "book", "declined_book") else say(reason(ctx))
    if move == "family":
        # An explicit change of subject can make a saved prefix belong
        # to a different person. A pause or a question alone cannot.
        if (ctx.field == "phone" and natural.routine_booking(surface(turn.text))
                and for_relative(surface(turn.text))):
            cleared = db.execute("""UPDATE hospital_sessions SET phone=NULL
                WHERE call_id=%s AND stage='phone' AND phone IS NOT NULL RETURNING 1""",
                (call,)).fetchone()
            if cleared:
                return say("relative", "fresh")
        return say("relative", "desk")
    if move in {"alternatives", "anonymous"}:
        return say("anonymous", "limit" if ctx.purpose in {"book", "declined_book"} else "private", "desk")
    if move == "type":
        if ctx.declined:
            return say("resume_type" if ctx.web else "voice")
        return say("type" if ctx.web else "voice")
    if move == "ambiguous_time":
        return say("timing", "choice")
    if move == "recap":
        if not (ctx.active and ctx.purpose == "book") or ctx.suspended:
            return say("help")
        day, period, department = db.execute("""SELECT c.preferred_date,c.period,
            CASE WHEN c.doctor_choice IN ('doctor','named','any') AND d.active THEN d.department END
            FROM calls c LEFT JOIN clinics d ON d.id=c.clinic WHERE c.id=%s""", (call,)).fetchone()
        head = f"I have your request for {department}." if department else "I have your appointment request."
        if day or period in {"morning", "afternoon"}:
            return head + " " + conversation.preference_reply(day, period, waitlist.wanted(db, call))
        return head + " " + (say("step") if department else say("optional"))
    if move == "orient":
        return say("where", "alternative") if ctx.active and ctx.purpose == "book" else say("help")
    if move == "decide":
        # This only describes this unverified draft. Do not imply a future
        # slot, resumption on a different call or a cancellation of any visit.
        if ctx.active and ctx.purpose == "book":
            return say("optional")
        return say("alt", "confirm" if ctx.field == "offer" else "how")
    if move == "pause":
        if ctx.active and PAUSE_TASK.fullmatch(natural.spelling(surface(turn.text))):
            state.record(suspended=True, barrier="pause")
            return "We can pause here. Say resume when you're ready to continue."
        return hospital_desk.WAIT_FOR_DIGITS
    if move == "doctor_help":
        return say("choosing", "doctor_help")
    if move == "public_first":
        return say("public_first")
    if move == "explore":
        return say("anonymous", "public")
    if move in {"help", "listen", "wayfinding", "visit_help"}:
        return say(move)
    if move == "offtopic":
        return say("other", "resume" if ctx.active else "specify")
    if move == "frustrated":
        return say("loop", "how") if previous else say("help")
    if move == "unknown":
        if previous.endswith((LINES["clarify"], LINES["specify"])):
            return say("help", "desk")
        return say("unclear", "clarify" if ctx.active else "specify")
    return None


def is_aside(ctx, words, heard):
    """Leave field attempts, corrections and explicit hospital operations with their handlers."""
    if not ctx.active:
        return False
    if (hospital_desk.purpose_of(words) or hospital_desk.answer_words(words)
            or hospital_desk.NO_PHONE.fullmatch(words) or hospital_desk.NEW_REQUEST.fullmatch(words)
            or hospital_desk.readback_yes(ctx.field, words)):
        return False
    if ctx.field == "relation":
        return heard.rstrip().endswith("?")
    if ctx.field == "whose" and (more_visits.same_patient(words, None) is not None or more_visits.SAME_NUMBER.fullmatch(words)):
        return False
    if ctx.field in {"name", "who", "whose", "confirm_name"}:
        return not (hospital_desk.date_of_birth(words) or name_candidate(words, heard))
    # A number word in a sentence ("there are two of us") does not
    # constitute an attempt at giving a credential. Keep malformed digit
    # sequences in the existing repair/attempt-limit path.
    return not (hospital_desk.phone_piece(words) or hospital_desk.date_of_birth(words)
                or len(hospital_desk.digits(words)) >= 3 or hospital_desk.REMAINDER.fullmatch(words)
                or (ctx.field == "phone" and hospital_desk.garbled_phone(words)))


def interpret(db, turn, ctx, previous, moves, handoff):
    """No model-generated strings can reach a write tool or a consent handler."""
    if "staff" in moves or "person" in moves:
        return handoff(db, turn.call_id, "Caller requested staff")
    lead = moves[0] if social(moves[0], ctx.language) else ""
    if lead and previous.startswith(lead):
        lead = ""
    question = moves[-1] if valid_question(moves[-1], ctx.language) else ""
    if question and (question == previous or previous.endswith(question)):
        question = ""
        state.record(recovery="repeat")
    facts = [item for item in moves if item in tools.PUBLIC]
    actions = [item for item in moves if item in tools.ACTS and item not in {"unknown", "guide"}]
    if "decline" in actions:
        # Suspend collection immediately. A model alone may neither delete
        # the draft nor authorize further collection, even after a detour.
        return objection(db, turn, ctx, previous, handoff, withdraw=False)
    if not previous and "frustrated" in actions:
        actions = [] if question else ["help"]
    if actions and actions[0] in {"departments", "help", "orient", "progress"} and not facts:
        if actions[0] == ctx.last or (ctx.last == "hospital_guide" and actions[0] == "progress"):
            actions = []
        if actions and actions[0] == "departments" and previous.startswith("The hospital has "):
            actions = []
    if "pause" in actions and not facts:
        if turn.text.rstrip().endswith("?"):       # a question is never a wish to wait, whatever the model made of it
            actions = [a for a in actions if a != "pause"]
            moves = [*moves, "guide"]              # the guide answers it, or says it could not be verified
        else:
            return response(db, turn, ctx, "pause", previous, handoff)
    # Multiple incompatible social intents are not separate requests.
    if facts:
        actions = [a for a in actions if a in {"why", "type", "departments", "next", "anonymous"}][:1]
    elif len(actions) > 1:
        actions = actions[:1]
    parts = []
    if facts:
        result = reception.public_read(db, turn, ctx.language, facts)
        parts = list(result.passages)
        if result.status != "answered":
            question = ""
    elif "guide" in moves and not actions and not question:
        # Do not issue a second speculative passage request if we already
        # have a useful goal or clarification to respond to.
        return answer_question(db, turn, ctx.language)
    for action in actions:
        if len(parts) >= 3:
            break
        # A subject change interpreted ONLY by a model may explain the
        # rules but must never discard an earlier verification fragment.
        answer = say("relative") if action == "family" else response(
            db, turn, ctx, action, previous, handoff)
        if answer and answer not in parts:
            parts.append(answer)
    if question and not (parts and parts[-1].endswith("?")) and not (
            (ctx.declined or ctx.suspended) and re.search(r"book|registr|identity|verif|पहचान|बुक|पंजीकरण", question, re.I)):
        parts.append(question)
    if not parts and lead and reception.CAPABILITY.fullmatch(lead):
        state.aside("help", author="model")
        return lead
    if not parts:
        state.aside("unknown", mode="clarify", author="model+fallback" if lead else "backend")
        parts.append(clarify(ctx, previous))
        return (lead.rstrip(".!।") + ". " if lead else "") + parts[0]
    generated = bool(lead or parts[-1] == question)
    if lead:
        parts.insert(0, lead.rstrip(".!।") + ("।" if ctx.language == "hi-IN" else "."))
    author = ("model+tools" if facts or actions else "model") if generated else (
        "guide" if facts else "backend")
    topics = facts + actions or state.snapshot().get("topics") or ["clarifying"]
    state.aside(*topics, mode="public" if facts else "aside" if actions else "clarify", author=author)
    return " ".join(parts)


# A lost or unavailable device is an access barrier, not consent to register
# someone else. Match the whole message so clinical qualifiers stay screened.
ACCESS = re.compile(
    r"(?:(?:wait|hang on|sorry|but|actually) )?(?:i |we )?(?:do not|don't|dont) have "
    r"(?:my |a |the |our )?(?:phone|mobile)(?: (?:with (?:me|us)|nearby|here|at hand|right now))?|"
    rf"(?:can|could|would|is it possible (?:to|for me to)) (?:i |we )?(?:book(?: an appointment)?|"
    rf"do (?:that|it)|proceed|continue|register|get an appointment) without {FIELD}|"
    r"(?:(?:he|she|my (?:mother|father|dad|mom|mum|son|daughter|wife|husband)) (?:doesn't|does not|doesnt) have "
    r"(?:a |an? working )?(?:mobile|phone)(?: number)?|"
    r"(?:my |his |her |the )?(?:mobile|phone|sim)(?: is|'s) (?:broken|lost|dead|not working|switched off|unavailable)"
    r"(?: and i (?:only )?(?:know|have) (?:my |the )?(?:patient id|patient number|mrn))?)")
COURTESY = re.compile(r"^(?:(?:hi there|hi|hello|okay|ok|alright|well|so|actually|please|sorry|one more thing) ){1,3}")
ASK_ABOUT_VISIT = re.compile(
    r"(?:i|we)(?: have| have got|'ve got) (?:a few |some |a couple of )?"
    r"(?:questions|doubts|queries) (?:before (?:coming in|visiting|we come|i come)|about (?:my |our )?visit)")
# These are prompts to clarify, never evidence of a fee or consent.
# Use them after screening if the optional planner can't answer.
COST_CONTEXT = re.compile(r"\b(?:budget|expenses?|costs?|prices?|charges?|fees?)\b")
VISIT_CONTEXT = re.compile(
    r"\b(?:plan(?:ning)?|coming|travell?ing|arrangements?|logistics|trip|driving|"
    r"journey|transport|previous visit|last visit|getting there)\b")
LOGISTICS = re.compile(
    r"\b(?:arrangements?|logistics|trip|journey|transport|driving|travell?ing|previous visit|last visit)\b")


def needs_goal(raw, ctx):
    """After screening, a travel narrative alone isn't a request to collect ID."""
    if (ctx.field or ctx.purpose or ctx.suspended or not LOGISTICS.search(raw)
            or hospital_desk.purpose_of(raw) or PRIVATE.search(raw) or tools.mentions(raw)):
        return False
    tokens = set(natural.spelling(raw).split())
    return not (tokens & (natural.BOOKING_SIGNAL - {"visit"}) or
                tokens & {"doctor", "department", "speciality", "specialty", "reserve", "today", "tomorrow"})

GENERAL_QUESTION = re.compile(
    r"(?:is (?:this|that) (?:the right place|the right number|a good place) (?:for|to ask)|"
    r"do you (?:handle|take|answer)|can you (?:help (?:me|us) with|answer)) "
    r"(?:(?:a|some|my) )?(?:(?:general|hospital) )?(?:questions?|enquir(?:y|ies)|inquir(?:y|ies))")
WAYFINDING = re.compile(
    r"(?:(?:(?:can|could|would) you (?:please )?help (?:me|us)(?: to)?|how (?:can|do) (?:we|i)) "
    r"(?:find (?:my|our) way|get) around (?:here|(?:the |your )?(?:building|hospital|clinic))|"
    r"(?:i|we) (?:want|need|would like) (?:some )?(?:help with )?directions(?: please)?)")
ASK_PERMISSION = re.compile(
    r"(?:(?:is (?:it|that) (?:ok|okay|alright|fine) if|can|could|may) (?:i|we) (?:just )?ask|"
    r"(?:i|we) (?:have|have got|wanted to ask|would like to ask)) "
    r"(?:(?:you|just) )?(?:something|a question|a few questions|a couple of (?:things|questions)|some questions)"
    r"(?: about (?:my |the |a |our )?(?:visit|appointment|hospital|booking))?"
    r"(?: first| before (?:i|we) (?:decide|book|start|continue))?")
HOW_IT_WORKS = re.compile(
    r"(?:(?:if (?:i|we) (?:just )?(?:want|need) (?:an appointment|a booking|to book)|"
    r"(?:for|with) (?:a |an )?(?:new )?(?:appointment|booking|registration)) )?"
    r"(?:how (?:does|would|will) (?:that|this|it|booking|registration) work|"
    r"what (?:happens|do (?:i|we) do) (?:first|next))")
UNSURE_DOCTOR = re.compile(
    r"(?:i |we )?(?:don't know|do not know|wouldn't know|am not sure|i'm not sure|not sure) "
    r"(?:what|which) (?:doctor|department|specialist)(?: to (?:choose|see|ask for|go to))?(?: honestly| yet)?")

PROCEDURE = re.compile(
    r"(?:(?:can|could) you (?:please )?(?:tell|show) me )?"
    r"(?:what (?:do|should|would) (?:i|we) (?:need to |have to )?do(?: first| next)?|"
    r"how (?:do|can|should) (?:we|i) (?:start|begin|get started))"
    r"(?: to (?:make|book|schedule|get|arrange) (?:a |an |my |the )?(?:visit|appointment))?(?: please)?|"
    r"(?:appointment |booking )?(?:kaise|कैसे) (?:karu|kare|करें|करूँ)")
BROWSE_FIRST = re.compile(
    r"(?:(?:what if (?:i|we) (?:want|wanted)|would it be (?:okay|possible)) to|"
    r"(?:can|could|may) (?:we|i)|i(?:'d| would) like to) "
    r"(?:just )?(?:find out|talk|ask|learn|hear)(?: more)? about (?:the |your )?hospital(?: first| please)?")
WITHHOLD_DETAILS = re.compile(
    r"(?:i(?:'d| would) (?:prefer to|rather)|i (?:want to|prefer to)) keep "
    r"(?:my |our )?(?:(?:contact|personal) )?(?:details|information|number|phone number) private"
    r"(?: for now| please)?")
PRIVATE_ENQUIRY = re.compile(
    r"(?:(?:can|could|may) (?:i|we)|is it (?:possible|okay) to) (?:still )?"
    r"(?:just )?(?:talk|ask (?:a question|questions)|get (?:some )?information|speak to you)"
    r" without (?:me |us )?(?:giving|sharing|providing|telling) (?:you )?(?:any |my |our )?"
    r"(?:details|number|phone number|anything (?:private|personal)|personal (?:details|information))")

# These expressions refer to process uncertainty only. Other uncertainty,
# including disorientation or symptoms, always goes through full screening.
PROCESS_UNCERTAINTY = re.compile(
    r"(?:i'm|i am|we are|we're) (?:brand )?new to (?:this|booking|registration|hospital appointments) "
    r"and (?:i'm |i am |we're |we are )?(?:(?:a bit |pretty |completely |really )?(?:lost|unsure how to begin)"
    r"|(?:don't|do not) know (?:where|how) to (?:begin|start))|"
    r"(?:(?:i|we)(?:'ve never| have never| haven't| have not) done this before and )?"
    r"(?:i(?:'m| am)|we(?:'re| are)) (?:just |still |really |a bit |a little )?"
    r"(?:(?:not sure|unsure) (?:how|where) to (?:begin|start|get started)|"
    r"(?:confused|unsure|not sure|lost) about (?:the (?:booking|registration) process|how (?:this|it) works)|"
    r"finding (?:this|the process|booking) (?:a bit |a little |very )?confusing)")

PROCESS = re.compile(
    r"(?:can you |could you |please )?(?:give me (?:an idea of )?|tell me |explain |walk me through )?"
    r"(?:(?:what are |how (?:does|would) )?(?:the |this )?(?:booking |registration )?(?:process|steps)(?: work)?|"
    r"what happens (?:next|after (?:that|this))|how (?:this|it|booking|registration) works|"
    r"(?:(?:what(?:'s| is| was)|which (?:is|was)) |remind me (?:of )?)?(?:that |the |our )?"
    r"(?:first|next) step(?: (?:for|in) (?:booking|registration))?(?: again)?|"
    r"(?:pehla|agla) (?:kadam|step) kya hai|(?:पहला|अगला) (?:कदम|स्टेप) क्या है)")
DIGIT_FREE = re.compile(r"(?:(?:i |we )?(?:just )?(?:need|want) to (?:know|ask)|(?:i'm|im) (?:only |just )?asking)")
QUESTION = re.compile(
    r"^(?:i(?:'m| am| want| would| need| don't| do| have| told| already)|we|please|why|is|how|can|"
    r"could|what|that|wait|don't|where|never|actually|are|when|no|yes|sorry|my|which|you|tell|let|"
    r"why|explain|just|would|stop|may|but|do|क्या|नहीं|मुझे|क्यों|नही|कब|कहां|मत|कौन|मेरा|आप)(?: |$)")


def name_candidate(words, heard):
    """A field label is stronger evidence than casing. Keep questions out of name readback."""
    value = hospital_desk.NAME_LEAD.sub("", words).removesuffix(" है")
    return bool(hospital_desk.full_name(words) and not QUESTION.search(value)
                and not DIGIT_FREE.search(value) and "?" not in heard
                and not re.search(r"\b(?:register|appointment|explain|don't|dont|instead|please|asking|help)\b", value))


def language_for_aside(raw, current):
    # Only called on direct non-identity conversational moves.
    if len(re.findall(r"[\u0900-\u097f]+", raw)) >= 3:
        return "hi-IN"
    return current


def compound(raw, ctx, public):
    """Only join two independently complete, read-only requests, after screening the entire turn."""
    clauses = re.split(r" (?:and|और|aur) ", raw)
    if len(clauses) != 2:
        return None
    moves = []
    for clause in clauses:
        move = quick(clause, ctx)
        if move in {"departments", "why", "type", "next", "help", "anonymous", "alternatives"}:
            moves.append((move, clause))
        elif public(clause):
            moves.append(("guide", clause))
        else:
            return None
    if len({move for move, _ in moves}) != 2:
        return None
    return moves

# Classify a topic only after safety screening. An operational request still
# needs the dedicated server handler. None of these rules can verify a field.
PRIVATE = re.compile(
    r"\b(?:myself|private|privacy|personal|share|sharing|giving|disclose|details|number|phone|mobile)\b|निजी|नंबर")
RELATIVE = re.compile(
    r"\b(?:father|mother|mom|mum|dad|wife|husband|daughter|son|kid|child|sister|brother|relative|uncle|"
    r"grandmother|grandfather|partner|parent|family|papa|mummy|beta|beti|bhai|behen)\b|बेटी|बेटे|पिता|माँ|भाई")
RESERVATION = re.compile(
    r"\b(?:isn't|isnt|is not|not for me|not comfortable|uncomfortable|awkward|uneasy|"
    r"reluctant|unwilling|unsure|hesitant|nervous|worried|scared|prefer not|rather not|avoid|privacy)\b|"
    r"डर|घबराहट|निजी|हिचक")
OBJECT = re.compile(
    r"\b(?:uncomfortable|refuse|rather not|not comfortable|don't want|do not want|not giving|won't|"
    r"keep .{0,50}(?:private|myself)|avoid sharing|not keen|not willing|nahi dena)\b|नहीं देना")


# Resolve questions about the unfinished task against the live session.
# A purpose, an object and a relation are stronger than a single topic word.
# For example, a person the caller is waiting for need not be the patient.
DELIBERATION = re.compile(
    r"\b(?:i|we) (?:would )?rather wait\b|\b(?:i'd|we'd) rather wait\b|"
    r"\b(?:hold off|wait|leave (?:this|it)|left (?:this|it)|pause|decide|discuss (?:this|it)) "
    r"(?:a bit |a moment )?(?:until|till|for now|while|later)\b|"
    r"\b(?:skip|put off|leave|hold|defer|set aside|save|postpone)\b.{0,32}\b(?:for now|until|later)\b|"
    r"\b(?:need time|give me some time|think about|think it over|let me think)\b")
INFORMATION_ONLY = re.compile(
    r"\b(?:only|just) (?:want(?:ed)? |need(?:ed)? |looking for |gathering |after )?(?:some |general |public )?"
    r"(?:info(?:rmation)?|browsing|look(?:ing)? around)\b|\b(?:bas|sirf) (?:jaankari|jankari|information)\b|"
    r"(?:केवल|बस|सिर्फ़?) (?:जानकारी|पूछना)")
GOAL = re.compile(r"\b(?:scheduling|schedule|appointments?|book(?:ing)?|visits?|slots?|times?|availability)\b")
REQUIREMENTS = re.compile(
    r"\b(?:what (?:else )?(?:do|would|will|should|must) (?:i|we|you)|what(?:'s| is) (?:needed|required)|"
    r"what (?:steps?|details|information)|how (?:can|do) (?:i|we))\b")
ORIENTATION = re.compile(
    r"\b(?:where (?:are we|did we)|(?:we|you) (?:are|were) (?:still|already)|are we (?:still|already)|"
    r"confused|unsure|a bit lost|where (?:i am|we are) (?:at|in))\b")


def for_relative(raw):
    return bool(RELATIVE.search(raw) and re.search(
        r"\b(?:for (?:my|our|the)|on behalf of)\b|के लिए", raw)
        and not DELIBERATION.search(raw))


def subject(raw, ctx):
    if DELIBERATION.search(raw):
        return "pause"
    if (re.search(r"\b(?:help|questions?|options?|services?|information|ask|find out)\b", raw)
            and re.search(r"\b(?:without|before|apart from|other than) (?:an? )?(?:appointment|booking|registering|register|verification)\b", raw)):
        return "explore"
    if INFORMATION_ONLY.search(raw):
        return "anonymous" if PRIVATE.search(raw) else "listen"
    if ctx.active and ctx.purpose == "book" and re.search(
            r"\b(?:remember|remind|recap|summari[sz]e|saved|noted|so far|earlier request|my preferences?|"
            r"(?:was i|were we) (?:trying|doing|discussing))\b|याद", raw):
        return "recap"
    if ctx.active and ctx.purpose == "book" and GOAL.search(raw):
        if ORIENTATION.search(raw):
            return "orient"
        if REQUIREMENTS.search(raw) and re.search(r"\b(?:before|first|in order to|need to|have to)\b", raw):
            return "next"
    if re.search(r"\b(?:anonymous|anonymously|without (?:my |any )?personal (?:details|information))\b", raw):
        return "anonymous"
    if (re.search(r"\b(?:visits?|appointments?|bookings?)\b", raw)
            and re.search(r"\b(?:difference|kinds|types|versus|vs|old|existing)\b", raw)):
        return "visits"
    if RELATIVE.search(raw) and re.search(
            r"\b(?:appointment|booking|register|on behalf of|whose|patient|details|mine|record)\b|मरीज़|अपॉइंटमेंट", raw):
        # Remediation 21 Dec: a relative mentioned as background to another question is not a
        # question about whose details to use. Let the question itself be answered.
        import dialogue_tools as tools
        if not tools.mentions(raw):
            return "family"
    if re.search(r"\b(?:how (?:this|it) works|next steps|booking process|what happens next)\b", raw):
        return "next"
    return None


# Semantic relations used after screening. They resolve what the caller is
# asking about, independently from the value expected by a workflow field.
# Withholding permission must work even if the model queue is full.
# Only a complete privacy pause is a closed act. Never match e.g. "I
# need a moment to breathe", a disclosure, or any trailing concern.
# Pause the conversation, never the external appointment or a safety response.
PAUSE_TASK = re.compile(
    BEFORE + r"(?:(?:can|could|may|shall) (?:we|i|you) |let's |let us )?(?:please )?"
    r"(?:(?:put|place) (?:it|this|that|things|(?:my |the )?(?:booking|request|registration)) on hold|"
    r"pause(?: (?:it|this|that|here|the booking|the request))?|"
    r"(?:come|get) back to (?:this|that|it) later)(?: for (?:now|a (?:moment|minute)))?(?: please)?|"
    r"(?:abhi |अभी )?(?:thoda |थोड़ा )?(?:ruk jao|ruk jaiye|रुक जाइए|रुक जाओ)")

PRIVACY_PAUSE = re.compile(
    r"(?:(?:i|we) (?:just )?(?:need|want)|(?:please )?give (?:me|us)|can (?:i|we) have) "
    r"(?:a moment|a minute|some time|time) (?:to (?:think about|consider|decide|figure out)|before) "
    r"(?:(?:what|if|whether) (?:i'm|i am|we're|we are) (?:comfortable|ready) (?:with )?|"
    r"what to |whether to |if (?:i|we) (?:should|can) )?"
    r"(?:shar(?:e|ing)|giv(?:e|ing)|provid(?:e|ing)|disclos(?:e|ing))"
    r"(?: (?:you )?(?:(?:my|our|the) )?(?:personal |private |contact |phone |mobile )?"
    r"(?:details|information|number|info))?(?: please)?")
HESITATE = re.compile(
    r"\b(?:unsure|hesitat\w*|trust|privacy|not ready)\b.*\b(?:giving|sharing|sending|saying)\b|"
    r"\b(?:need|give me) (?:a )?(?:moment|minute|time)\b|\bnot (?:keen|happy|ready)\b")
PURPOSE = re.compile(
    r"\b(?:how (?:do |will |would )?(?:you|they|reception|the hospital) (?:use|handle|process)|"
    r"used for|use (?:it|that|this|my \w+) for|what (?:is|are|do you need|do you use|will you use) .{0,55} for|purpose|reason for|"
    r"why .{0,36}(?:need|want|asking|necessary|required))\b|kis liye|किस लिए|किसलिए")
NO_DETAILS = re.compile(
    r"\bwithout\b.{0,50}\b(?:sharing|telling|giving|personal|details|number|phone|information)\b|बिना|bina")
BROWSE = re.compile(
    r"\b(?:ask|discuss|know|learn|hear|find out|talk)\b.{0,36}\b(?:hospital|services|facilities)\b"
    r"(?: (?:a bit|in general|first|for now|please))?$|"
    r"(?:अस्पताल|हॉस्पिटल|hospital) (?:के बारे में|ke baare mein) (?:पूछ|जान|pooch|jaan)")
SWITCH = re.compile(
    r"(?:(?:actually|please|now|okay|ok|but) )*(?:(?:can|could|may) (?:we|i) |let's |i want to )?"
    r"(?:change (?:the )?(?:topic|subject)|(?:talk about|discuss|do|ask about|try) something (?:else|different))"
    r"(?: (?:instead|now|please|first))?|कुछ और पूछना है|kuch aur poochna hai")
REPAIR = re.compile(
    r"^(?:(?:no|sorry|actually|wait|but|i|we|still|just|really) )*(?:don'?t|didn'?t|do not|did not|can'?t)"
    r" (?:quite |really )?(?:get|understand|follow)(?: (?:it|that|this|you|what you mean|any of that))?$|"
    r"^(?:(?:could|can|would) you )?(?:please )?(?:be (?:a little |more |a bit )*(?:specific|clearer)|explain that more)$|"
    r"^(?:मुझे )?(?:अभी भी )?समझ (?:में )?नहीं (?:आया|आ रहा)$|^(?:mujhe )?samajh (?:mein )?nahi aaya$")
UNCERTAIN = re.compile(
    r"\b(?:unsure|confused|confusing|uncertain|not sure|lost|undecided|where to (?:begin|start)|never done|"
    r"no idea|don'?t know (?:where|what|how)|help with (?:this|that)|figure (?:it|this) out)\b|समझ|पता नहीं|pata nahi")
# Only whole, content-free requests to ask a question can take this shortcut.
ASK_FIRST = re.compile(
    r"(?:(?:ek (?:minute|min|second)|ruk[oi]|accha|pehle|bas|mujhe|main) )*"
    r"(?:ek baat|kuch|ek sawaal|ek sawal) (?:puch|pooch)(?:na|ni) (?:hai|tha|thi)|"
    r"(?:(?:एक मिनट|पहले|बस|मुझे) )*(?:एक बात|एक सवाल|कुछ) पूछ(?:ना|नी) (?:है|था|थी)")
