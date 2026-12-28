"""A typed, read-only projection over the current turn and delivered public subjects.

No planner, private values or hospital writes. An uncertain reference cannot create
a transaction. Do not use the resolver as a safety screen.
"""
from dataclasses import dataclass

import dialogue_state as state
import dialogue_tools
import knowledge
import office_language as office
import turn_plan
import visit_focus
from speech_rules import surface

words = office.vocabulary
FACILITIES = {
    "pharmacy": words("pharmacy chemist dispensary farmacy दवा दवाई फार्मेसी फ़ार्मेसी केमिस्ट"),
    "canteen": words("canteen cafeteria cafe कैंटीन कैन्टीन कैफेटेरिया"),
}
CORRECT = words("actually instead meant mean sorry correction rather nahi nahin नहीं बल्कि मतलब जगह galti")
NEGATE = words("not nahi nahin नहीं")
WHEN = office.HOURS_WORDS | words("""hours day days weekdays working timing times closed
    schedule din khulna samay खुलते खुलने दिनों दिन समय खुला खुलता लगती कब बंद शनिवार रविवार""")
CONTEXT = office.LINK | office.READ | office.HOURS_CONTEXT | WHEN | words("""
    its their it same shop desk department clinic reception service counter store usi uska wahi wo uski
    when where how about weekdays at from until till tomorrow kal subah shaam tak baje what timings does
    opening closing किसी वही उसी उसका उसके उसकी अपना अपने पर डेस्क रिसेप्शन दुकान क्लिनिक विभाग कल से तक
    वाली वाला सुबह शाम खुला खुलती खुलते बजे जाता जाती होता लगती ओपीडी opd उस किस काम होते करता""")
FORMAT = words("mobile digital electronic screen printed print paper hardcopy kagaz मोबाइल डिजिटल कागज कागज़ प्रिंट छपवाना फोन फ़ोन")
PROOF = words("confirmation proof slip message sms pass पुष्टि संदेश पर्ची")
VISIT = words("visit appointment booking booked appointment's मुलाकात अपॉइंटमेंट बुकिंग")
DETAIL = words("doctor start time date day clinician slot name details naam samay waqt tareekh समय डॉक्टर नाम तारीख तारीख़ बजे")
CHANGE = words("""another new different change cancel cancellation move reschedule instead earlier later available
    availability book make brother father mother son daughter wife husband his her their us other family
    नया नई रद्द बदल बदलना दूसरी दूसरा माता पिता पति पत्नी भाई बहन बेटी बेटा mummy cancel karo badal""")
SENSITIVE = words("report reports result test results lab reports bill payment otp code prescription रिपोर्ट जांच जाँच नतीजे बिल दवा")
HOLIDAY = words("holiday holidays festival diwali छुट्टी त्योहार दिवाली")
FACILITY_KEYS = {*FACILITIES, "department_eye", "department_general", "opd_hours"}


@dataclass(frozen=True)
class Request:
    action: str
    topic: str = ""
    replaces: str = ""


def resolve(text, prior=None):
    raw = surface(text)
    if not raw or len(raw) > 400:
        return None
    seq = raw.split()
    tokens = set(seq)
    # Policy questions are distinct from the caller's personal record.
    # Never treat a public policy as evidence of a particular visit.
    if (tokens & words("permission consent सहमति अनुमति")
            and tokens & words("hasn't haven't नहीं without no")
            and tokens & words("booked visit appointment record")
            and tokens & words("his her uncle aunt parent mother father sister brother husband wife relative family")):
        return Request("fact","proxy_access")
    if (tokens & words("consent proxy behalf permission सहमति अनुमति")
            and tokens & words("policy relative family adult caregiver caretaker रिश्तेदार परिवार")
            and not tokens & words("my his her record appointment booked result status")):
        return Request("fact","proxy_access")
    if tokens & words("receipt receipts raseed rasid रसीद") and tokens & words(
            "where collect counter issue issued desk obtain after provide किस काउंटर कहाँ बाद kahaan kahan"
            ) and not tokens & words("status refund my मेरा मेरी lost duplicate"):
        return Request("fact","billing_process")
    if tokens & words("report reports रिपोर्ट results"):
        if not tokens & words("my me mine his her our was मेरे मेरा मेरी मेरीं मुझे meri mera ready आई received status"):

            if (tokens & words("routine generally normally usually typical generally सामान्य अक्सर आमतौर")
                    and tokens & words("urine blood पेशाब खून") and tokens & words("when time long कब how तक")):
                return Request("fact","report_timing")
            if tokens & words("collect paper printed print pickup लेने लेकर कागज़ कागज") and tokens & words(
                    "id documents bring photo proof पहचान पत्र फोटो"):
                return Request("fact","report_collection")
    if (tokens & words("arrive arrival pahunchun pahuchna पहुंचना पहुँचना पहुंचूं पहुँचना")
            and tokens & words("early before pehle पहले") and not tokens & words("late missed miss")):
        return Request("fact","arrival")
    if tokens & (SENSITIVE - FACILITIES["pharmacy"]):
        return None
    if tokens & words("cancel reschedule move refund price payment medicines tablets symptoms"):
        return None
    if (tokens & {"opd","ओपीडी"} and tokens & words("morning subah सुबह evening शाम")
            and tokens & words("start opening shift shuru शुरू") and not tokens & HOLIDAY):
        return Request("fact","opd_hours")
    if (tokens & PROOF and tokens & FORMAT and
            tokens & words("show copy bring need print carry display enough accept acceptable valid दिखा दिखाना छपवाना दिखाऊं दिखाऊँ laana dikha chalega chahiye")):
        return Request("proof", "confirmation_format")
    if (not {t.removesuffix("'s") for t in tokens} & CHANGE
            and tokens & VISIT and tokens & DETAIL and tokens & {"whose","which","what","when"}
            and tokens & words("write note repeat remind calendar") and not tokens & (CHANGE | NEGATE)):
        return Request("read")
    if (not {t.removesuffix("'s") for t in tokens} & CHANGE and tokens & VISIT and tokens & DETAIL and tokens & (office.READ_REQUEST | {"reminder"})
            and not tokens & (CHANGE | NEGATE | words("fee cost charge charges where why address how location policy fees"))):
        return Request("read")
    if tokens & (CHANGE - words("instead")) and not tokens & WHEN:
        return None
    depts = [k for k, rx in turn_plan.SPECIALTY_RX.items() if rx.search(raw)]
    hits = [(i, key) for i, token in enumerate(seq) for key, names in FACILITIES.items() if token in names]
    if not hits and "public_holidays" in dialogue_tools.mentions(raw):
        return None                             # the guide's own page about holidays covers the clinics
    if (hits or depts or tokens & {"opd","ओपीडी"} or prior) and tokens & HOLIDAY and tokens & WHEN:
        return Request("unknown", "holiday")
    if (tokens & words("documents papers paperwork दस्तावेज़ दस्तावेज कागजात")
            and tokens & words("carry bring take need चाहिए लाना लाने जाने")
            and not tokens & words("book schedule payment insurance how शुल्क बीमा")):
        return Request("fact","documents")
    if ({"check","in"} <= tokens or "checkin" in tokens) and not depts and not hits and (
            tokens & words("where location place jagah kahan kidhar कहाँ कहां")) and not tokens & WHEN:
        return Request("fact","check_in")
    if tokens & words("appointment slot book consultation availability doctor dr fee cost charges appointment's दवा डॉक्टर अपॉइंटमेंट"):
        return None
    if tokens & WHEN and (len(depts)>1 or (hits and depts)):
        return Request("unknown", "location")
    if len(depts) == 1 and tokens & WHEN and not hits and tokens & words(
            "department clinic opd reception desk office hours timing days विभाग क्लिनिक ओपीडी डेस्क रिसेप्शन"):

        key = "department_" + depts[0]
        if tokens & NEGATE:
            return None
        return Request("fact" if key in FACILITY_KEYS else "unknown", key)
    if len({key for _,key in hits}) == 2 and (tokens & (CORRECT | NEGATE)):
        ordered = [key for _,key in hits]
        excluded = set()
        for i,key in hits:
            left = i-1 if i and seq[i-1] in {"the","a","that"} else i
            if ((left and seq[left-1]=="not") or seq[i+1:i+2] in (["nahi"],["nahin"],["नहीं"])
                    or seq[max(0,left-2):left]==["instead","of"]):
                excluded.add(key)
        if len(excluded) == 1:
            winner, = set(ordered) - excluded
            return Request("fact",winner,next(iter(excluded)))
        return Request("clarify")
    if len(set(k for _,k in hits)) == 1 and tokens & (WHEN | CORRECT) and not tokens & NEGATE:
        return Request("fact", hits[0][1], prior if prior and prior != hits[0][1] else "")
    if tokens <= CONTEXT and not hits and not depts:
        if tokens & {"opd","ओपीडी"} and tokens & WHEN:
            return Request("fact","opd_hours")
        if prior in FACILITY_KEYS and tokens & (WHEN | {"tomorrow","kal","कल","baje","बजे"}):
            return Request("follow",prior)
    return None


def previous(db, call, recent=None):
    recent = state.recent(db,call) if recent is None else recent
    if not recent:
        return None
    last = recent[0]
    if last.get("mode") != "public" or last.get("open") or last.get("gap"):
        return None
    topics = last.get("topics") or ()
    hint = last.get("memory",{}).get("facts",{}).get("public.subject",{}).get("value")
    if len(topics)==1 and topics[0] in FACILITY_KEYS and hint in (None,topics[0]):
        return topics[0]
    return None


def answer(db,turn,language,offered):
    import main
    import booking_check
    import more_visits
    import hospital_desk
    import conversation

    meta = state.snapshot()
    if meta.get("screen") not in {"book","other"} or meta.get("second_look") or meta.get("unchecked"):
        return None
    if (offered and not turn.interrupted and main.offer_open(db,turn.call_id)
            and not main.stale_session(db,turn.call_id)):
        if corrected := change_provider(db,turn,offered):
            return corrected
    from control import decision
    chosen = decision.current.get()
    prior = None if turn.interrupted else previous(db,turn.call_id)
    request = chosen.reference if chosen else resolve(turn.text,prior)
    if not request:
        return None
    call = turn.call_id
    # Preserve the existing first-turn hosted boundary. Its classification
    # is exact and context-free. Follow-ups always resolve locally.
    import public_route
    if request.action=="fact" and public_route.current.get() and prior is None:
        import model_router
        if model_router.classify(turn.text,language):
            return None
    if request.action == "read":
        if main.stale_session(db,call) or hospital_desk.identifying(db,call):
            return None
        if offered:
            state.record(exact_policy=True, reference="proposal")
            return conversation.repeat_selection(db,call,offered,read_only=True)
        if more_visits.under_way(db,call):
            return None
        if more_visits.booked(db,call,live=True):
            state.record(exact_policy=True, reference="committed", orchestrator="verified_read")
            return booking_check.read_current(db,call)
        return None
    if hospital_desk.identifying(db,call):
        return None  # Leave suspension and editable draft ownership to its workflow.
    if request.action=="clarify":
        state.aside("pharmacy","canteen",mode="clarify")
        state.record(exact_policy=True, open=["pharmacy","canteen"])
        return ("क्या आप फ़ार्मेसी के बारे में पूछ रहे हैं या कैंटीन के बारे में?"
                if language=="hi-IN" else "Do you mean the pharmacy or the canteen?")
    state.record(exact_policy=True, reference=request.action)
    if request.action=="unknown":
        state.aside(request.topic,mode="clarify")
        state.record(open=[request.topic],gap="unsupported_scope")
        return knowledge.ABSTAIN
    if request.replaces:
        state.record(correction=dict(field="topic",before=request.replaces,after=request.topic))
    if request.action=="proof":
        return dialogue_tools.confirmation_format(db,turn,language)
    if request.topic.startswith("department_") or request.topic=="proxy_access":
        state.aside(request.topic,mode="public",author="guide")
        state.record(visit_focus=request.topic.removeprefix("department_") if request.topic.startswith("department_") else None,scope="public_only", suspended=True)
        return " ".join(dialogue_tools.read(db,turn,language,[request.topic],scoped=True))
    return visit_focus.guide(db,turn,language,(request.topic,))


def provider_edit(db,text):
    """Resolve the entire edit to a single directory entry, without side effects."""
    import re
    import doctor_choice
    import natural
    raw = natural.fold(surface(text))
    if len(raw)>150 or "?" in text:
        return None
    terms = set(raw.split())
    explicit = terms & words("actually instead rather switch change meant badlo बदलिए बदलें बल्कि")
    same = (terms & words("same wahi वही उसी") and terms & words("slot time waqt samay समय")
            and terms & words("try check देखिए देखें दिखाइए dekhiye dekho"))
    if not (explicit or same):
        return None
    rows = doctor_choice.named(doctor_choice.catalogue(db),raw)
    if len(rows)!=1:
        return None
    for name in (*doctor_choice.names(rows[0]),*natural.surnames(rows[0])):
        raw = re.sub(natural.whole(name)," ",raw)
    if set(raw.split()) <= office.LINK | words("""actually instead rather switch change meant badlo बदलिए बदलें बल्कि
            dr doctor डॉ डॉक्टर same slot time check try वही उसी समय उनके पास देखिए देखें दिखाइए waqt samay dekhiye dekho
            याद आया पिछली बार ने देखा last saw previously had referral says referred"""):
        return rows[0][0]
    return None


def proposal_context(db,turn):
    if turn.interrupted:
        return False
    if db.execute("""SELECT 1 FROM calls WHERE id=%s AND offered IS NOT NULL
                   AND offer_expires_at>clock_timestamp()""",(turn.call_id,)).fetchone():
        return True
    last = (state.recent(db,turn.call_id) or [{}])[0]
    return (last.get("mode") in {"public","aside"} and len(last.get("presented") or []) == 1
            and len(last.get("displayed_starts") or []) == 1)


def change_provider(db,turn,offered):
    """Only an unambiguous replacement of a pending proposal. No consent."""
    import steps
    import waitlist
    import spoken_time
    target = provider_edit(db,turn.text)
    if not target:
        return None
    call = turn.call_id
    before = db.execute("""SELECT clinic FROM calls WHERE id=%s AND offered=%s AND next_visit IS NULL
        AND his_patient IS NOT NULL AND NOT EXISTS(SELECT 1 FROM hospital_sessions WHERE call_id=%s
        AND stage<>'done')""",(call,offered,call)).fetchone()
    if not before or target==before[0]:
        return None
    state.record(correction=dict(field="clinic",before=before[0],after=target),exact_policy=True,
                 orchestrator="recheck_proposal")
    db.execute("""UPDATE calls SET clinic=%s,offered=NULL,slot_choices=NULL,offer_expires_at=NULL,
        preferred_date=%s,doctor_choice='named',wants_day=NULL WHERE id=%s""",(target,offered.date(),call))
    slots = waitlist.to_offer(db,call,target,offered.date(),"any",limit=400)
    if not slots:
        state.record(open=["availability"])
        return "There are no available slots for those preferences."
    desired = waitlist.wanted(db,call) or (offered.time(),"at")
    return steps.offer(db,call,target,spoken_time.near(slots,desired),want=desired)
