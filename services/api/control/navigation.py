"""Navigation is a turn decision, never an independent writer or a tool grant."""
import re
from enum import Enum
import audit
import doctor_choice
import dialogue_state
import hospital_desk as desk
import resume
import waitlist
import spoken_time
from speech_rules import surface


class Edit(str, Enum):
    VISIT = "visit"
    SUPPORT = "support"
    BACK = "back"
    PHONE = "phone"
    CONFIRM = "confirm_edit"
    DOB = "dob"
    NAME = "name"
    CLARIFY = "clarify"
    STOP = "stop"
    RESTART = "restart"
    SKIP = "skip"
    BOOK = "switch_book"
    WHEN = "when"
    DOCTOR = "doctor"
    WAIT = "wait"
    REVISIT = "revisit"
    MOVE_DATE = "move_date"
    SWITCH_MOVE = "switch_move"
    DEPARTMENT = "department"
    RESEND = "resend"


IDENTITY = {"phone", "confirm_phone", "dob", "who", "name", "confirm_name", "new_dob", "code", "relation"}
ACTIVE = IDENTITY | {"move", "cancel"}
PREFIX = re.compile(r"^(?:(?:no|actually|sorry|please|can we|can you|could we|could you|i want to|i need to|let me|नहीं|कृपया|nahi|nahin) )+")
FIELD = re.compile(r"(?:(?:my|the|that|this|a|another|other|different|wrong|patient's|new|previous|registered|mera|dusra|दूसरा|मेरा|गलत) )*"
                   r"(?P<field>(?:mobile|phone|contact)(?: number)?|number|नंबर|नम्बर|मोबाइल नंबर|date of birth|birth date|birthday|dob|जन्म तारीख|नाम|(?:full )?name|doctor|डॉक्टर|(?:appointment )?(?:date|time)|slot|तारीख|समय)")
EDIT = re.compile(r"(?:(?:i gave you|i gave|i said|it's|it is|that's|that is|not|check|try|use|change|correct|fix|replace|edit|go back to|return to|update|switch|choose|pick|look up|check with|मुझे) )?"
                  + FIELD.pattern + r"(?: i (?:gave|said)(?: you)?(?: earlier)?)?(?: instead| again| was wrong| is wrong| is incorrect| isn't right| galat hai| badalna hai| गलत है| बदलना है| चाहिए)?")
BACK = re.compile(r"(?:(?:go|take me|move|come|step) )?back(?: (?:one|a|1) step)?|(?:return to |go to |do )?(?:the )?previous (?:question|step|thing)|(?:piche|peeche) (?:jao|chalo)|पीछे (?:जाओ|चलो)|पिछला सवाल")


REVISIT = re.compile(r"(?:(?:go back to|return to|show me|repeat|check) )?(?:the )?(previous|first|second|third|fourth|fifth|पहला|पिछला|pehla|pichla) (?:option|offer|time you offered|समय|विकल्प|wala)(?: again)?")
INDEX = {"first":0,"second":1,"third":2,"fourth":3,"fifth":4,"पहला":0,"pehla":0}
MOVE_REQUEST = re.compile(r"(?:(?:dr|doctor|i want to|i would like to) )*(?:reschedule(?: (?:it|my appointment|the appointment))?|move my appointment|appointment reschedule karna hai|अपॉइंटमेंट बदलनी है)")
RELATIVE = r"(?:day after tomorrow|today|tomorrow|aaj|kal|parson|parso|आज|कल|परसों)"
DATE_PAIR = re.compile(rf"{RELATIVE} (?:(?:after|or|ya|या) )?{RELATIVE}")


def conflicting_dates(value):
    if DATE_PAIR.fullmatch(value):
        return True
    # The recognizer can join two adjacent turns into one. Allow only date
    # fragments on both sides, never arbitrary text or symptom qualifiers.
    split = re.fullmatch(r"(.+?) (?:move it|change it|or|या) (.+)",value)
    return bool(split and spoken_time.only_a_date(split[1]) and
                (DATE_PAIR.fullmatch(split[2]) or re.fullmatch(RELATIVE,split[2])
                 or spoken_time.only_a_date(split[2])))



ORDINAL = re.compile(r"(?:the )?([0-9]{1,2})(?:st|nd|rd|th)")
CLOCK = re.compile(r"(?:at )?(?:[01]?\d|2[0-3])(?: [0-5]\d)? (?:am|pm)")
MOVE_PREFIX = re.compile(r"^(?:(?:move|change|shift|reschedule) (?:it|that|my appointment) )?(?:(?:to|on|for|the) )*")


def move_value(raw):
    return MOVE_PREFIX.sub("", PREFIX.sub("",raw).removesuffix(" please"))


def classify(raw, stage, offered, prior):
    text = PREFIX.sub("", raw).removesuffix(" please")
    if stage in ("done","phone","confirm_phone","dob","move") and MOVE_REQUEST.fullmatch(text):
        return Edit.WHEN if stage == "move" else Edit.SWITCH_MOVE
    if stage == "move":
        if REVISIT.fullmatch(text):
            return Edit.REVISIT
        value = move_value(raw)
        if (conflicting_dates(value) or re.fullmatch(RELATIVE,value) or ORDINAL.fullmatch(value)
                or spoken_time.only_a_date(value) or value in spoken_time.MONTHS or CLOCK.fullmatch(value)):
            return Edit.MOVE_DATE
    if stage not in ACTIVE and not offered and stage != "done":
        return None
    if text in {"go back to the beginning","back to the start","go back to the start","shuru se","शुरू से"}:
        return Edit.RESTART
    if (stage=="done" or offered) and re.fullmatch(r"(?:go back to|return to|change) (?:the |my )?(?:department|specialty|clinic|विभाग)",text):
        return Edit.DEPARTMENT
    if stage=="done" and not offered and not re.match(r"(?:now go back|go back|take me back|return to|start over|start again|restart|पीछे|peeche)",text):
        return None
    if re.fullmatch(r"(?:change|correct|edit|redo) (?:my |the )?(?:visit|appointment) type",text):
        return Edit.VISIT
    if re.fullmatch(r"(?:change|correct|edit|redo) (?:my |the )?(?:arrival )?(?:support|assistance)",text):
        return Edit.SUPPORT
    # "Now go back" and "go back now" are navigation requests too.
    # Scope the adverb to BACK, never to agreement, refusal or a tool.
    command = text.removeprefix("now ").removesuffix(" now")
    if BACK.fullmatch(command.removesuffix(" but keep the date")):
        # Navigate from the last delivered destination, never replay a past answer.
        previous = prior.get("destination") if prior.get("navigation") else None
        if stage in ("move","done"):
            if previous == "time":
                return Edit.DOCTOR
            if previous == "doctor":
                return Edit.DOB if stage == "move" else Edit.DEPARTMENT
            if previous == "department":
                return Edit.DOB
        return Edit.BACK
    if prior.get("edit_pending") and stage == "phone" and desk.agreed(raw):
        return Edit.CONFIRM
    # Keep the existing appointment reset and multi-visit withdrawal.
    # They restore the previous visit instead of discarding its patient.
    if offered and text == "start over":
        return None
    if text in {"never mind","nevermind"} and stage not in ("code","cancel","move"):
        return None
    if text == "i changed my mind":
        # An active offer already has a specific decline decision.
        return Edit.STOP if stage == "code" else None
    if text in {"cancel", "cancel this", "stop this", "stop this request", "cancel this request",
                "never mind", "nevermind", "रहने दो", "छोड़ दो", "rehne do"}:
        return Edit.CLARIFY if stage=="cancel" and text=="cancel" else Edit.STOP
    if text in {"start over", "start again", "restart", "start from scratch", "फिर से शुरू करो", "dobara shuru karo"}:
        return Edit.RESTART
    if text in {"skip", "skip this", "skip this step", "skip this question", "छोड़ो"}:
        return Edit.SKIP
    if text in {"book instead", "book an appointment instead", "make a new booking instead", "book a new appointment instead"}:
        return Edit.BOOK
    if stage == "code" and text in {"send again","send it again","resend","resend otp","resend the code","send another code","दोबारा भेजो"}:
        return Edit.RESEND
    if stage == "code" and re.fullmatch(r"(?:i )?(?:(?:didn't|did not|haven't|have not|never) (?:get|receive|got|received) (?:the |my |an )?(?:code|otp|it|message)|(?:otp|code) (?:nahi aaya|नहीं आया))", text):
        return Edit.WAIT
    if re.fullmatch(r"(?:(?:mera|meri|मेरा|मेरी) )?(?:phone |mobile |मोबाइल )?(?:number|नंबर|नम्बर) (?:alag hai|galat tha|badal do|अलग है|गलत था|बदल दो)", text):
        return Edit.PHONE
    if text in {"wait","hold on","रुकिए","ruk jao"} and stage=="code":
        return Edit.WAIT
    if text in {"change that", "that's not correct", "that is not correct", "correct something",
                "i meant something else", "start that part again", "redo that",
                "the other one", "i don't want to start again"}:
        return Edit.CLARIFY
    match = EDIT.fullmatch(text)
    if not match or match[0] == match["field"] or not re.search(
            r"wrong|different|another|other|incorrect|instead|not |isn't|change|correct|replace|fix|edit|update|switch|back to|return to|galat|badalna|dusra|गलत|बदलना|दूसरा", text):
        return None
    field = match["field"]
    if field in {"name","full name","नाम"}:
        return Edit.NAME
    if field in {"doctor","डॉक्टर"}:
        return Edit.DOCTOR if offered or stage in ("move","done") else None
    if field in {"date of birth","birth date","birthday","dob","जन्म तारीख"}:
        return Edit.DOB
    if field in {"slot","समय","तारीख"} or field.endswith(("date","time")):
        if offered:
            import steps
            if steps.NEXT_SLOT.fullmatch(text):
                return None  # The open offer can suggest a different slot directly.
        return Edit.WHEN
    return Edit.PHONE


def apply(db, turn, choice, language, handoff):
    call = turn.call_id
    edit = Edit(choice.policy)
    row = desk.session(db,call)
    stage = row[0] if row else None
    purpose = row[1] if row else "book"
    hi = language == "hi-IN"
    def say(en, hindi):
        return hindi if hi else en
    def finish(dest, line, *, reset=False):
        audit.record(db,call,"navigation.transition", action=edit.value, before=stage, after=dest,
                     version=choice.version, turn=str(turn.turn_id))
        proposal = dest=="move" and desk.session(db,call)[10] is not None
        dialogue_state.record(mode="reset" if reset else "workflow" if proposal else "clarify",exact_policy=True,
                              navigation=edit.value, destination=dest, screened_by="navigation")
        return line
    if (stage != choice.stage or waitlist.unsettled(db,call) or
            db.execute("SELECT 1 FROM open_writes WHERE call_id=%s",(call,)).fetchone()):
        return finish(stage,say("I need to check the previous request before changing it.",
                                "पहले पिछले अनुरोध की स्थिति जाँचनी होगी।"))
    if edit == Edit.SWITCH_MOVE:
        # Keep the existing identity, multiple-patient and proof gates.
        line = desk.turn(db,turn,"reschedule my appointment",language,handoff)
        return finish(desk.session(db,call)[0],line or desk.REASK.get(stage,desk.ASK_PHONE))
    if edit in (Edit.MOVE_DATE, Edit.REVISIT):
        value = move_value(surface(turn.text))
        part = db.execute("""SELECT CASE WHEN updated_at>clock_timestamp()-interval '60 seconds'
                          THEN move_part END FROM hospital_sessions WHERE call_id=%s""",(call,)).fetchone()[0]
        desk.save(db,call,new_slot=None,move_part=None)
        if conflicting_dates(value):
            desk.save(db,call,move_day=None)
            return finish(stage,say("I heard two dates. Which day should I check?",
                                    "दो तारीखें सुनाई दीं। किस दिन का समय देखूँ?"))
        if match := ORDINAL.fullmatch(value):
            desk.save(db,call,move_part=int(match[1]),move_day=None)
            return finish(stage,say("Which month did you mean?", "कौन सा महीना?"))
        if value in spoken_time.MONTHS:
            if not part:
                return finish(stage,say("Which day of that month?", "उस महीने की कौन सी तारीख?"))
            value = f"{part} {value}"
        elif CLOCK.fullmatch(value):
            value = turn.text
        elif value == "parso":
            value = "parson"
        try:
            visit = desk.verified_visit(db,call,row[4],row[9])
            if visit:
                if edit == Edit.REVISIT:
                    label = REVISIT.fullmatch(PREFIX.sub("",surface(turn.text)).removesuffix(" please"))[1]
                    line = desk.revisit_option(db,call,visit,INDEX.get(label,-1),row[10])
                else:
                    line = desk.propose_move(db,call,value,visit,row[10],choosing=True)
                return finish(desk.session(db,call)[0],line)
        except (desk.hospital_link.Unreachable,desk.hospital_link.Disabled,desk.hospital_link.Refused):
            return handoff(db,call,"Hospital records unavailable")
        desk.save(db,call,stage="done",target=None,code_digest=None,code_until=None)
        return finish("done",say("Please verify again before moving this appointment.",
                                 "अपॉइंटमेंट बदलने से पहले फिर से पहचान की पुष्टि करें।"))
    if edit == Edit.CONFIRM:
        return finish(stage,desk.ASK_PHONE_AGAIN)
    if edit == Edit.WAIT:
        return finish(stage,say("The message may be delayed. You can ask to resend it, check the mobile number or speak to staff.",
                                "संदेश में देर हो सकती है। दोबारा भेजने, नंबर जाँचने या स्टाफ से बात करने के लिए कहें।"))
    if edit == Edit.RESEND:
        import recognition
        retry = recognition.resend(db, call, language, handoff)
        if retry is not None:
            return finish(stage, retry)
        if not db.execute("""SELECT 1 FROM hospital_sessions WHERE call_id=%s
                AND code_until>clock_timestamp() AND code_digest IS NOT NULL""",(call,)).fetchone():
            return finish(stage,say("That code expired. Say go back to verify your details again or ask for staff.",
                                    "कोड की अवधि खत्म हो गई है। पीछे जाएँ या स्टाफ से बात करें।"))
        if not row[4] or row[8]:
            return handoff(db,call,"Patient verification needs staff assistance")
        try:
            return finish(stage,desk.send_code(db,call,row[4],language,consent=purpose in {"book","check","queue"}))
        except (desk.hospital_link.Refused, desk.hospital_link.Unreachable, desk.hospital_link.Disabled):
            desk.save(db,call,stage="failed",code_digest=None,code_until=None)
            return handoff(db,call,"Patient verification needs staff assistance")
    if edit == Edit.SKIP:
        return finish(stage,say("I need verification to continue. You can change your details, stop this request or ask for staff.",
                                "आगे बढ़ने के लिए पहचान की पुष्टि ज़रूरी है। आप जानकारी बदल सकते हैं या स्टाफ से बात कर सकते हैं।")
                      if stage in IDENTITY else say("I won't confirm anything. Would you like a different time or to stop?",
                                                    "अभी कोई पुष्टि नहीं हुई है। दूसरा समय चाहिए या यहीं रुकें?"))
    dest = edit
    if edit == Edit.BACK:
        dest = {"who":Edit.DOB, "name":Edit.DOB, "new_dob":Edit.NAME, "confirm_name":Edit.NAME,
                "move":Edit.WHEN, "cancel":Edit.STOP}.get(stage, Edit.WHEN if choice.offered else Edit.PHONE)
    if stage=="done" and not choice.offered and edit==Edit.BACK:
        # A completed receipt is not a new request to identify the caller.
        dest = Edit.CLARIFY
    if dest in (Edit.CLARIFY, Edit.VISIT, Edit.SUPPORT) or (dest == Edit.NAME and stage not in {"new_dob","name","confirm_name"}):
        if stage == "cancel":
            return finish(stage,say("Would you like to keep the visit or confirm the cancellation?",
                                    "अपॉइंटमेंट रखनी है या रद्द करने की पुष्टि करनी है?"))
        return finish(stage,say("Which detail should we revisit? You can say the field or ask for staff.",
                                "कौन सी जानकारी बदलनी है? आप स्टाफ से भी बात कर सकते हैं।"))
    if dest in (Edit.WHEN, Edit.DOCTOR) and not choice.offered and stage not in ("move","done"):
        return finish(stage,say("What doctor or time would you prefer? I'll still need to verify the patient.",
                                "कौन सा डॉक्टर या समय चाहिए? मरीज़ की पहचान की पुष्टि भी करनी होगी।"))
    db.execute("DELETE FROM slot_holds WHERE call_id=%s",(call,))
    db.execute("""UPDATE calls SET offered=NULL,slot_choices=NULL,offer_expires_at=NULL,wants_day=NULL
                  WHERE id=%s""",(call,))
    if dest == Edit.DEPARTMENT:
        db.execute("UPDATE calls SET doctor_choice='department',slots_asked=true WHERE id=%s",(call,))
        return finish("department",say("Which department would you prefer?", "कौन सा विभाग चाहिए?"))
    if dest in (Edit.WHEN, Edit.DOCTOR):
        if stage == "move":
            desk.save(db,call,new_slot=None,move_part=None)
            if dest == Edit.DOCTOR:
                desk.save(db,call,move_clinic=None)
                try:
                    visit = desk.verified_visit(db,call,row[4],row[9])
                    if visit:
                        _, department, _ = desk.clinic_of(db,visit)
                        group = [r for r in doctor_choice.catalogue(db) if r[1]==department]
                        if group:
                            return finish("doctor",doctor_choice.prompt(group))
                except (desk.hospital_link.Unreachable,desk.hospital_link.Disabled,desk.hospital_link.Refused):
                    return handoff(db,call,"Hospital records unavailable")
                return finish("doctor",say("Please verify the appointment again.", "कृपया अपॉइंटमेंट फिर से सत्यापित करें।"))
            else:
                desk.save(db,call,move_period=None,move_day=None)
                if row[10]:
                    db.execute("""UPDATE hospital_sessions SET move_clinic=(SELECT clinic FROM slots WHERE his_id=%s)
                                  WHERE call_id=%s""",(row[10],call))
        if dest == Edit.DOCTOR:
            db.execute("UPDATE calls SET doctor_choice='doctor' WHERE id=%s",(call,))
            menu = doctor_choice.pending_menu(db, call)
            if menu:
                return finish("doctor", doctor_choice.prompt(menu))
            return finish("doctor",say("Which doctor would you like to see?", "आप किस डॉक्टर से मिलना चाहेंगे?"))
        db.execute("UPDATE calls SET wanted_time=NULL,period='any' WHERE id=%s",(call,))
        return finish("time",say("What date or time would work better?", "कौन सी तारीख या समय बेहतर रहेगा?"))
    if dest == Edit.NAME:
        desk.save(db,call,stage="name",name=None,born_part=None,failures=0)
        return finish("name",desk.ASK_NAME,reset=True)
    if dest == Edit.DOB and row and stage in {"name","new_dob","confirm_name"}:
        if stage=="confirm_name":
            desk.save(db,call,born=None,born_part=None)
            return finish(stage,say("First confirm the name, then I’ll ask for the date of birth. Is the name correct?",
                                    "पहले नाम की पुष्टि करें, फिर जन्म तारीख पूछूँगी। क्या नाम सही है?"))
        desk.save(db,call,stage="new_dob" if row[5] else "dob")
        desk.save(db,call,born=None,born_part=None)
        return finish("new_dob" if row[5] else "dob",desk.ASK_DOB,reset=True)
    if row and row[7]:
        audit.record(db,call,"verification.invalidated", version=choice.version, purpose=purpose)
    if row and row[4]:
        db.execute("UPDATE calls SET standing=standing-%s::text WHERE id=%s",(str(row[4]),call))
    db.execute("UPDATE calls SET his_patient=NULL WHERE id=%s",(call,))
    resume.forget(db,call)
    if dest in (Edit.RESTART, Edit.STOP, Edit.BOOK):
        db.execute("""UPDATE calls SET preferred_date=NULL, wanted_time=NULL,period='any',
                    doctor_choice=NULL,slots_asked=false WHERE id=%s""",(call,))
        db.execute("""UPDATE hospital_sessions SET stage='done',phone=NULL,last_phone=NULL,patient=NULL,
                   name=NULL,born=NULL,born_part=NULL,candidates=NULL,request=NULL,original_slot=NULL,
                   move_choices=NULL,move_part=NULL,move_clinic=NULL,move_period=NULL,move_day=NULL,
                   other_than=NULL,edit_patient=NULL,intro=NULL,target=NULL,new_slot=NULL,code_digest=NULL,
                   code_until=NULL,recognition=NULL,draft_kind=NULL,updated_at=now() WHERE call_id=%s""",(call,))
        if dest != Edit.BOOK:
            if desk.more_visits.under_way(db,call):
                desk.more_visits.let_go(db,call,whatever=True)
            return finish("idle",say("I've stopped that request. Existing appointments are unchanged. How can I help?",
                                     "वह अनुरोध रोक दिया है। पुरानी अपॉइंटमेंट नहीं बदली हैं। कैसे मदद करूँ?"),reset=True)
        purpose="book"
    request = db.execute("SELECT request FROM hospital_sessions WHERE call_id=%s",(call,)).fetchone()
    desk.begin(db,call,purpose,request[0] if request else None)
    bound = row[4] if row and stage in ("code","move","cancel") else None
    if bound:
        desk.save(db,call,edit_patient=bound)
    desk.save(db,call,original_slot=None,last_phone=None)
    if dest == Edit.DOB and row and row[2] and stage not in ("phone","confirm_phone"):
        desk.save(db,call,phone=row[2])
        return finish("dob",desk.look_up(db,call,row[2],purpose,handoff),reset=True)
    if edit == Edit.PHONE:
        dialogue_state.record(edit_pending=True)
        return finish("phone",say("Of course. Would you like to correct the mobile number you provided?",
                                  "ज़रूर। क्या आप दिया हुआ मोबाइल नंबर बदलना चाहेंगे?"),reset=True)
    return finish("phone",desk.ASK_PHONE_AGAIN,reset=True)


def intake_edit(db, call, raw, owner, stage):
    """Use only after intake_turn has locked the draft and checked its handler."""
    from intake import PROMPTS
    edit = classify(raw, "name", None, {})
    order = ("name", "visit", "support", "review")
    if stage not in order:
        return None
    if edit == Edit.BACK:
        target = order[max(0, order.index(stage)-1)]
    elif edit in (Edit.NAME, Edit.VISIT, Edit.SUPPORT, Edit.RESTART):
        target = "name" if edit == Edit.RESTART else edit.value
    else:
        return None
    if order.index(target) > order.index(stage):
        return PROMPTS[stage]
    db.execute("""UPDATE intake SET stage=%s,
        preferred_name=CASE WHEN %s='name' THEN NULL ELSE preferred_name END,
        visit_type=CASE WHEN %s IN ('name','visit') THEN NULL ELSE visit_type END,
        arrival_support=NULL WHERE call_id=%s""",(target,target,target,owner))
    audit.record(db,call,"navigation.transition",action=edit.value,before=stage,after=target)
    dialogue_state.record(navigation=edit.value,destination=target,exact_policy=True)
    return PROMPTS[target]
