"""Closed, read-only goals after the whole-turn warning and human-request checks.

A plan is admissible only when every clause is accounted for. No partial
match may consume unknown qualifiers. No patient, record or slot tools here.
"""
from dataclasses import dataclass
import re
from typing import Literal

import department_guide as directory
import dialogue_state as state
import doctor_choice
import public_schedule
import reception_public as reception
import runtime_trace
from speech_rules import surface


@dataclass(frozen=True)
class Goal:
    subject: str
    relation: Literal["directory", "location", "hours", "cost", "documents", "information"]


@dataclass(frozen=True)
class Plan:
    goals: tuple[Goal, ...]
    action: Literal["read", "abandon_draft", "orient", "uncertain_fee", "pause_read"] = "read"


# Use existing service taxonomy, with a deliberately restricted subset for
# unqualified directory requests. Exclude risk-bearing modifiers and advice.
NAV = set("""department departments doctor doctors dr specialist clinic
विभाग डॉक्टर""".split())
QUESTION = set("which who what where kis kaun kaunsa konsa कौन किस".split())
LINK = set("""a the my me with for of to go ask about helps help handles handle treats deals see consult
would should can could please tell i do visit in mujhe mere mera ki ke ka me mein liye
ko se dikhau dikhaun dikhana chahiye jaun hai ke mere batao मुझे मेरे में के की का लिए
पर को से जाना दिखाऊं दिखाऊँ जाऊं जाऊँ चाहिए है बताओ बताइए""".split())
PAIN = {"pain", "dard", "दर्द", "problem"}
JOINT = {w for w, code in directory.BY_WORD.items() if code == "bone"}
# Vocabulary used only for screened, public directory requests. Do not
# expand clinical bypasses or booking preferences with these aliases.
JOINT_LABELS = JOINT | set("elbow elbows wrist wrists ankle ankles hip hips kohni kalai कोहनी कलाई टखना कूल्हा".split())


def screened_directory(text):
    """Anatomical service lookup only. Unknown qualifiers stay with the normal path."""
    tokens=set(lexemes(text).split())
    allowed=JOINT_LABELS | NAV | QUESTION | LINK | PAIN | set(
        "we us our painful sore for issue issues problems name names only just need want tell know looking "
        "clinic clinics which department surgeon kis bataye dikhana नाम बताइए जानना".split())
    if (not tokens & NAV or not tokens & QUESTION or len(tokens & JOINT_LABELS)!=1
            or tokens - allowed or not tokens & (PAIN|{"painful","sore","issue","issues","problems"})):
        return None
    return Plan((Goal("bone","directory"),))



def service(part):
    words = set(part.split())
    if (not words & NAV and not part.startswith("where should i ask about ")) or not words & JOINT or len(words & JOINT) != 1:
        return None
    if words - (NAV | QUESTION | LINK | PAIN | JOINT):
        return None
    if not words & QUESTION and not (words & {"department","specialist","विभाग"} and
                                     words & {"help","handles","for","लिए","liye"}):
        return None
    return Goal("bone", "directory")


# Each property is related to a specific subject. A second clause may
# inherit only the immediately preceding unambiguous facility.
FACILITIES = {"parking":"parking","पार्किंग":"parking","pharmacy":"pharmacy",
              "फार्मेसी":"pharmacy","chemist":"pharmacy","canteen":"canteen","कैंटीन":"canteen"}
PLACE = re.compile(r"(?:(?:tell me about|where is|where's|where can i find|how do i get to) (?:the |your |visitor )?)?"
                   r"(?P<place>[a-zऀ-ॿ]+)(?: kaha[n]? hai| kidhar hai| कहाँ है| कहां है)?")
COST = re.compile(r"(?:(?:is (?:it|that|there|parking) (?:free|chargeable))|does (?:it|that|parking) cost (?:anything|money)|"
                  r"how much does (?:it|that|parking) cost|(?:parking|पार्किंग) (?:free hai|फ्री है|charges?))")
HOURS = re.compile(r"(?:(?:when|what time) (?:does|do) (?:it|they|the pharmacy|the canteen) (?:open|close)|"
                   r"(?:pharmacy|canteen|it) hours|(?:कब|कितने बजे) (?:बंद|खुलती) (?:होती )?है)")
PRICE = re.compile(r"(?:(?:how much (?:is|for)|what is|what's) (?:the |a )?)?"
                   r"(?:(?:outpatient |opd )?consultation(?: fee| fees| charge)?|fees?|फीस|परामर्श शुल्क)"
                   r"(?: kitn[ai] hai| कितनी है)?")
PAPERS = re.compile(r"(?:what (?:documents |papers )?(?:do i need to|should i|shall i|must i) (?:carry|bring)|"
                     r"documents|paperwork|क्या लाना है|kya lana hai)")
LEAVE = re.compile(r"(?:(?:we can |let's )?leave (?:that|it)|forget (?:it|that)|never mind|रहने दो|rehne do)"
                   r"(?: for now)? (?:please )?(?:tell me )?")
UNSURE = re.compile(r"(?:which|what) (?:doctor|department|specialist) should i (?:go to|see|visit)|"
                    r"who should i see|kis doctor ko dikhau|किस डॉक्टर को दिखाऊं")
FIRST = re.compile(r"(?:i (?:have never|haven't|have not) been (?:here|to this hospital)(?: before)?|"
                   r"i am new here|मैं पहली बार आ रहा हूं|pehli baar aa raha hu)")
SPLIT = re.compile(r"(?:\s*[,;?।]\s*|\s+)(?:(?:and|aur|और|also)(?: also)?\s+)|\s*[,;?।]\s*")


def lexemes(text):
    # Comparison only, after warning checks. Preserve the original transcript,
    # all unknown words, modifiers, negations and digits. Nukta spelling and
    # duplicate matras vary even on repeated identical local Hindi audio.
    raw = surface(text).replace("फ़","फ").replace("फॉार्मेसी","फार्मेसी")
    raw = re.sub(r"([ािीुूेैोौ])\1+",r"\1",raw)
    return raw


def parse(text, *, spoken=False):
    raw = lexemes(text)
    if spoken:
        # Never turn a doubtful word into a confirmed request. Keep the
        # clear facility and explicitly qualify the possible second goal.
        if re.fullmatch(r"(?:[ठथफ]ीस|फेस) और पार्कि(?:न|न्ग|ंग) (?:बताओ|बताइए|बताएं)",raw):
            return Plan((Goal("consultation_fee","cost"),Goal("parking","location")),
                        "read" if raw.startswith("फीस ") else "uncertain_fee")
        raw = re.sub(r"^पार्कि(?:न|न्ग|ंग) (?:फी|फ्री) है$","पार्किंग फ्री है",raw)
    if re.fullmatch(r"(?:क्या )?पार्किंग (?:फ्री|मुफ्त) है|(?:is )?(?:visitor )?parking (?:free|chargeable)|parking free hai",raw):
        return Plan((Goal("parking","cost"),))
    if re.fullmatch(r"(?:डॉक्टर की |ओपीडी की |परामर्श की )?फीस कितनी है|(?:doctor ki |opd ki )?fees? kitni hai",raw):
        return Plan((Goal("consultation_fee","cost"),))
    if re.fullmatch(r"(?:फार्मेसी|फारमेसी|दवा की दुकान) (?:कहाँ|कहां|किधर) है",raw):
        return Plan((Goal("pharmacy","location"),))
    if re.fullmatch(r"(?:i changed my mind )?how (?:do|can|could) i (?:cancel|reschedule|move)(?: (?:an|my|the) appointment| it)?(?: instead)?",raw):
        return Plan((Goal("cancellation_policy","information"),))
    if re.fullmatch(r"how (?:can|do|could) i (?:check|look up|find|confirm) (?:my |an |the )?"
                    r"(?:existing |current )?appointment(?: i already have| i booked)?",raw):
        return Plan((Goal("existing","information"),))
    # A pause applies only to the draft. Accept a second, complete public
    # enquiry without consuming arbitrary clinical or transactional clauses.
    pause = re.fullmatch(r"(?:leave (?:it|this|that) for later|pause(?: that| this)?|hold off for now) "
                         r"(?:do you have|is there|where is) (?:a |the |an )?([a-z]+)",raw)
    if pause and pause[1] in {*FACILITIES,"lab","laboratory"}:
        return Plan((Goal(FACILITIES.get(pause[1],"lab"),"information"),),"pause_read")
    prefix = LEAVE.match(raw)
    if prefix:
        rest = raw[prefix.end():]
        if UNSURE.fullmatch(rest):
            return Plan((), "abandon_draft")
        item = service(rest)
        return Plan((item,), "abandon_draft") if item else None
    if FIRST.fullmatch(raw):
        return Plan((), "orient")
    if not raw or len(raw)>240:
        return None
    parts = [lexemes(x) for x in SPLIT.split(text.casefold()) if surface(x)]
    if parts and parts[0] in {"pehle batao","first tell me","please tell me","पहले बताओ"}:
        parts=parts[1:]
    if not 1 <= len(parts) <= 3:
        return None
    goals = []
    for part in parts:
        prior = goals[-1].subject if goals else None
        item = service(part)
        place = PLACE.fullmatch(part)
        if item:
            goals.append(item)
        elif place and place["place"] in FACILITIES:
            goals.append(Goal(FACILITIES[place["place"]], "location"))
        elif re.fullmatch(r"can (?:i|we) (?:buy|get|have) (?:lunch|dinner|breakfast|food) (?:here|there)",part):
            goals.append(Goal("canteen","information"))
        elif re.fullmatch(r"(?:do|must) (?:i|we) (?:have to )?pay for (?:car )?parking",part):
            goals.append(Goal("parking","cost"))
        elif re.fullmatch(r"(?:car|gaadi|gadi) (?:kidhar|kahan|kahaan) (?:park karu[n]?|lagau[n]?)",part):
            goals.append(Goal("parking","location"))
        elif (PRICE.fullmatch(part) or re.fullmatch(r"consultation (?:kitne ka|kitna) hai",part)) and prior not in FACILITIES.values():
            goals.append(Goal("consultation_fee", "cost"))
        elif PAPERS.fullmatch(part):
            goals.append(Goal("documents","documents"))
        elif prior in FACILITIES.values() and (COST.fullmatch(part) or HOURS.fullmatch(part)):
            named = {FACILITIES[w] for w in part.split() if w in FACILITIES}
            if named and named != {prior}:
                return None
            goals.append(Goal(prior,"cost" if COST.fullmatch(part) else "hours"))
        else:
            return None
    # Existing single-subject routes retain personal preparation and offer priority.
    if not any(g.relation == "directory" for g in goals) and len(goals)<2:
        return None
    if len(set(goals)) != len(goals):
        return None
    return Plan(tuple(goals))


UNKNOWN_COST = "I can't verify the charge for that facility. Reception can check it for you."
UNKNOWN_TIME = "I can't verify the opening hours for that facility."
NEXT = "Would you like me to check appointment times?"
STOP = "I've stopped the booking request."
NEW = "For a new patient, I can help with registration before we look at times."


def execute(db, turn, ctx, plan):
    import desk_dialogue
    if ctx.field not in {"", "phone", "done"}:
        return None
    if plan.goals == (Goal("existing","information"),):
        state.aside("existing",mode="aside")
        return desk_dialogue.say("existing","desk")
    if plan.action == "orient":
        if ctx.field != "phone" or ctx.purpose != "book" or ctx.partial or ctx.suspended:
            return None
        state.aside("registration", mode="aside")
        return NEW + " " + "You can check doctors and times without a number."
    prefix = []
    if plan.action=="pause_read":
        if ctx.field!="phone" or ctx.declined:
            return None
        state.record(suspended=True,barrier="pause")
        prefix.append("We can pause here.")
    if plan.action=="uncertain_fee":
        prefix.append("If you meant the consultation fee, here's what the guide says.")
    if plan.action == "abandon_draft":
        if ctx.field != "phone" or ctx.purpose != "book":
            return None
        desk_dialogue.stop_draft(db,turn.call_id,ctx)
        state.record(suspended=False, draft_ended=True)
        prefix.append(STOP)
        if not plan.goals:
            state.aside("directory",mode="clarify")
            state.record(expects="department")
            return STOP + " " + directory.INTRO
    # One ordered result per source. A source may answer more than one property.
    # Outside the supported relations a mention never constitutes proof.
    lines, topics, missing, sources = [], [], [], []
    seen = set()
    for g in plan.goals:
        if g.subject=="lab":
            # The guide describes collecting reports, not lab availability.
            missing.append("lab")
            lines.append("I can't confirm lab facilities from the hospital guide. Reception can check for you.")
            continue
        if g.relation == "directory":
            topics.append("directory")
            with runtime_trace.measure("directory"):
                rows = [r for r in doctor_choice.catalogue(db) if r[3] == g.subject]
                if rows and public_schedule.current(db):
                    public_schedule.write_focus(rows,None,"any","directory")
                    if (re.search(r"\b(?:only|just)\b|सिर्फ",surface(turn.text)) and
                            re.search(r"\bdepartment\b|विभाग",surface(turn.text)) and ctx.language=="en-IN"):
                        lines.append(f"The directory lists {rows[0][1]}.")
                    else:
                        lines.append(f"The hospital directory lists {doctor_choice.listing(rows)} in {rows[0][1]}.")
                else:
                    lines.append(directory.MISSING)
                    missing.append("directory")
            continue
        if g.subject in FACILITIES.values() and g.relation == "cost":
            missing.append(g.subject+"_cost")
            lines.append("I can't verify parking charges. Reception can check it for you."
                         if g.subject=="parking" else UNKNOWN_COST)
            continue
        if g.relation == "hours" and g.subject not in {"pharmacy","canteen"}:
            missing.append(g.subject+"_hours")
            lines.append(UNKNOWN_TIME)
            continue
        if g.subject not in seen:
            seen.add(g.subject)
            topics.append(g.subject)
            # Read separately to preserve the order of directory and guide goals.
            result = reception.public_read(db,turn,ctx.language,[g.subject])
            lines.extend(result.passages)
            missing.extend(state.snapshot().get("open",[]))
            if result.status == "answered":
                sources.extend(state.snapshot().get("sources",[]))
    if not topics:
        topics.append("unverified")
    state.aside(*topics,mode="public",author="directory" if "directory" in topics else "guide")
    state.record(sources=sources,open=missing,
                 tool={"name":"public_plan","keys":topics,
                       "status":("partial" if sources or "directory" in topics and "directory" not in missing
                                 else "unavailable") if missing else "answered"})
    if (topics == ["directory"] and not missing and not ctx.declined and not ctx.suspended
            and not re.search(r"\b(?:only|just)\b|सिर्फ", surface(turn.text))):
        lines.append(NEXT)
        state.record(expects="public_times")
    return " ".join(prefix+lines)
