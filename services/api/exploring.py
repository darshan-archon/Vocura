"""Caller intent boundaries that are independent of an identity or booking stage."""
import re

import dialogue_state as state
import dialogue_tools as tools
import desk_dialogue as desk
from speech_rules import surface

# Explanations are about capabilities, never claims about an existing record.
EXPLORE = "We can just look at options. Which department or doctor would you like to start with?"
HELD = "I'll pause the booking. We can check doctors and times without sharing a number."
DEFER = "You don't have to say it aloud. We can pause here, or you can type in this call."
PUBLIC = "You can check doctors and times without a number. I only need to verify the patient for a booking or a private request."
EXISTING = "I'll pause the new booking. Would you like to check general availability or ask about an existing appointment?"
COMPARE = "We can compare times without changing a visit. Which doctor or department should I check?"
UNCHANGED = "I've stopped this request. I haven't changed any appointment."
HELP = "We can look at departments first. What would you like help with?"
BROWSE = re.compile(
    r"(?:(?:i'm|i am|we're|we are) (?:just )?(?:browsing|looking|comparing)(?: at)?(?: my| our)?(?: options)?(?: and )? ?)?"
    r"(?:(?:i'm|i am|we're|we are) not ready to book(?: anything| yet)?|"
    r"(?:please )?(?:don't|do not|hold off on) (?:book|booking|reserve|reserving)(?: it| anything| the appointment)?(?: yet| for now)?|"
    r"(?:appointment |अपॉइंटमेंट )?(?:abhi |अभी )?(?:book|बुक) (?:mat karo|मत करो))"
    r"(?: (?:i'd like to |i want to |can we |let's )?(?:see|check|compare|look at) (?:the |my )?"
    r"(?:doctors|options|times|departments)(?: first)?)?")
SPOKEN_PRIVACY = re.compile(
    r"(?:(?:i (?:really )?(?:don't|do not) feel comfortable|(?:i'm|i am) not comfortable) "
    r"(?:saying|reading|speaking|giving|sharing)|"
    r"(?:(?:i'd|i would) (?:prefer|rather) not|i (?:don't want|do not want|would prefer not) to|"
    r"i (?:can't|cannot)) (?:say|give|read|share|tell you|speak)) "
    r"(?:it|that|the rest|the remaining digits|(?:my |the |his |her )?(?:phone |mobile )?number)"
    r" (?:out(?: loud)?|aloud|over the phone|right here|in public|where people can hear me)")
NEED = re.compile(
    r"(?:(?:do|would|must) (?:i|we) (?:really )?(?:need|have) to (?:give|say|share|tell you|provide) "
    r"(?:you )?(?:that|it|(?:my |a |the )?(?:mobile |phone )?number)|"
    r"(?:do|would) you (?:really )?need (?:it|that|(?:my |a |the )?(?:mobile |phone )?number))"
    r" (?:just )?(?:to|before i) (?:see|check|find out|ask about) "
    r"(?:the )?(?:doctor availability|availability|times|the times|the schedule|doctors|"
    r"when (?:someone|a doctor|the doctor|they) (?:is|are) (?:free|available))")
CORRECT = re.compile(
    r"(?:(?:he|she|i|they|my (?:mother|father|parent|friend)) (?:already )?(?:has|have) "
    r"(?:already )?(?:one|an appointment|a booking)(?: already)?|"
    r"(?:it's|it is|this is) (?:about |for )?an existing (?:appointment|booking))")
LEAVE = re.compile(
    r"(?:(?:forget it |please )?(?:leave|keep) (?:my |his |her |the |our )?(?:existing |current |original )?"
    r"(?:visit|appointment|booking) (?:alone|unchanged|as it is)|"
    r"(?:don't|do not|please don't) (?:continue|go ahead with|proceed with) (?:my |the )?(?:appointment|booking|request))")
COMPARE_ONLY = re.compile(
    r"(?:i (?:don't|do not) want to cancel (?:it|that|anything)|(?:please )?(?:don't|do not) "
    r"(?:change|move|cancel) (?:it|anything|the appointment)) (?:i (?:only |just )?want to |just )?"
    r"(?:see|check|look at|compare) (?:if (?:there's|there is) )?(?:another time|other times|other options|availability)")
RETURN_TO_TASK = re.compile(r"(?:(?:could|can) (?:i|we)|let's|please) (?:go |get )?back to "
                            r"(?:what we were doing|where we left off|the earlier request|my original request)")
UNSURE = re.compile(
    r"(?:(?:mujhe|मुझे) (?:kal |कल )?(?:doctor|डॉक्टर) (?:ko|को) (?:dikhana tha|दिखाना था) )?"
    r"(?:(?:but|lekin|लेकिन) )?(?:i'm not sure|i am not sure|pata nahi|पता नहीं) "
    r"(?:kaunsa|kaun sa|कौन सा) (?:department|विभाग)(?: hoga| होगा)?")
THANKS = re.compile(
    r"(?:(?:great|perfect|all right|alright|ok|okay|fine|ठीक है|accha) )?"
    r"(?:(?:thanks|thank you)(?: very much| so much| for (?:your help|that|explaining))?|"
    r"धन्यवाद|शुक्रिया|shukriya|dhanyavaad)")
INTRO = re.compile(r"^(?:(?:okay|actually|no thanks|well|sorry|no thank you) ){1,2}")


# Clarifications name two actual public tools. Only the immediate reply
# can select one, without touching any doctor, appointment or identity.
VISIT_CHOICES = {
    "form": (("registration", "documents"), "Would it help to explain registration or check what documents to bring?"),
    "company": (("companions", "directions"), "Would it help to check who can come along or how to get here?"),
    "first": (("documents", "check_in"), "Would you like to know what to bring or where to check in?"),
    "travel": (("directions", "parking"), "Would directions or parking information help with the drive?"),
    "returning": (("documents", "check_in"), "Would you like to check what to bring or where to check in?"),
    "visit": (("directions", "documents"), "Would you like directions or a list of what to bring?"),
}


def visit_question(raw):
    """A worry about coming alone or a first visit isn't consent to book.
    Only after safety screening. Return an actionable choice, not a guessed policy.
    """
    # A form is the subject of the request. An intent classifier may
    # correctly recognise "registration" but cannot give consent to begin it.
    if (re.search(r"\b(?:forms?|paperwork)\b|फॉर्म|फ़ॉर्म", raw)
            and re.search(r"\b(?:registration|register\w*|patient|admission|sign up|panjikaran)\b|पंजीकरण|रजिस्ट्रेशन", raw)
            and re.search(r"\b(?:stuck|lost|help|confus\w*|trouble|explain|unsure|understand|madad|samajh)\b|मदद|समझ", raw)
            and not re.search(r"\b(?:insurance|cancel|reschedule|staff|speak to|talk to|payment)\b", raw)):
        return offer("form")
    if (re.search(r"\b(?:alone|by (?:my|her|him|them)sel(?:f|ves)|on (?:my|her|his|their) own)\b", raw)
            and re.search(r"\b(?:worr\w*|nervous|anxious|afraid|concern\w*|uneasy)\b", raw)):
        return offer("company")
    if (re.search(r"\b(?:first (?:visit|time)|never been here)\b", raw)
            and re.search(r"\b(?:planning|guidance|prepare|preparing|figure|organise|organize|arrange)\b", raw)
            and not re.search(r"\b(?:book|schedule|appointment|reschedule|cancel|doctor|fees?|parking|hours)\b",raw)):
        return offer("first")


def orient(raw):
    """Called only after a successful independent screen of a visit narrative."""
    subject = ("returning" if re.search(r"\b(?:previous|last) visit\b", raw)
               else "travel" if re.search(r"\b(?:drive|driving|car|lift|ride)\b", raw)
               else "visit")
    return offer(subject)


def offer(subject):
    state.aside("visit_help", mode="clarify")
    state.record(expects="public_choice", choices=list(VISIT_CHOICES[subject][0]))
    return VISIT_CHOICES[subject][1]


def choose(db, turn, ctx, raw):
    if ctx.expects != "public_choice" or turn.interrupted:
        return None
    choices = state.recent(db, turn.call_id)[0].get("choices")
    if not choices or tuple(choices) not in {item[0] for item in VISIT_CHOICES.values()}:
        return None
    ordinal = tools.REFERENCE.fullmatch(raw)
    if ordinal:
        index = tools.POSITION[ordinal[1]]
        if index >= len(choices):
            return None
        choices = [choices[index]]
    elif raw not in {"both", "both please", "yes both", "yes please", "yes", "दोनों", "दोनों बताओ"}:
        return None
    state.aside(*choices, mode="public", author="guide")
    return " ".join(tools.read(db, turn, ctx.language, choices))


def boundary(db, turn, ctx, previous, handoff):
    if ctx.field in {"failed", "move", "cancel", "offer"}:
        return None
    raw = INTRO.sub("", surface(turn.text))
    if len(raw) > 195:
        return None
    if selected := choose(db, turn, ctx, raw):
        return selected
    if THANKS.fullmatch(raw):
        state.aside("thanks")
        return "You're welcome."
    if ctx.active and ctx.suspended and RETURN_TO_TASK.fullmatch(raw):
        return desk.response(db, turn, ctx, "resume", previous, handoff)
    if LEAVE.fullmatch(raw) and ctx.active:
        desk.stop_draft(db, turn.call_id, ctx)
        state.aside("stop", mode="reset")
        state.record(suspended=False)
        return UNCHANGED
    if NEED.fullmatch(raw):
        state.aside("anonymous")
        return PUBLIC
    # Withholding the value entirely is stricter than objecting to its channel.
    if ctx.active and SPOKEN_PRIVACY.fullmatch(raw) and not desk.DECLINE.fullmatch(raw):
        if not ctx.web:
            return desk.objection(db, turn, ctx, previous, handoff, withdraw=False)
        state.aside("type", mode="objection")
        state.record(suspended=True, barrier="aloud")
        return DEFER
    if ctx.active and ctx.purpose == "book" and CORRECT.fullmatch(raw):
        state.aside("existing", mode="objection")
        state.record(suspended=True, barrier="existing")
        return EXISTING
    if COMPARE_ONLY.fullmatch(raw) or BROWSE.fullmatch(raw) or UNSURE.fullmatch(raw):
        state.aside("browse", mode="objection" if ctx.active else "aside")
        state.record(exploring=True)
        if ctx.active:
            state.record(suspended=True, barrier="explore")
        if COMPARE_ONLY.fullmatch(raw):
            return COMPARE
        if UNSURE.fullmatch(raw):
            return HELP
        return HELD if ctx.active and ctx.purpose == "book" else EXPLORE
    return None
