"""The gate's per-attempt interpretation. No mutable conversation store.

Bound only inside locked_turn, after receipt processing. A deferred attempt rolls
back and resolves from the same version again. Never carry a command across calls.
"""
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from datetime import datetime
import re

import dialogue_state as dialogue
import dialogue_tools
import public_dialogue
import workflow_dialogue
import office_language as office
import turn_reference as references
from speech_rules import surface


class Act(str, Enum):
    WORKFLOW = "workflow"
    READ = "read"
    HOLD = "hold"
    DECLINE = "decline"
    CLARIFY = "clarify"
    CONSENT = "consent"
    REVISE = "revise"
    STATUS = "staff_status"
    TRANSFER = "request_staff"


@dataclass(frozen=True)
class Decision:
    version: int
    act: Act
    origin: str
    frame: office.Frame | None
    reference: references.Request | None
    topics: tuple
    offered: datetime | None
    paused: bool
    stage: str | None
    ambiguous: tuple = ()
    policy: str = ""
    proposal: bool = False
    resume_offer: bool = False
    revision: int | None = None
    dispatch_revision: int | None = None
    offer_revision: int | None = None
    tool: str | None = None
    brief: public_dialogue.Brief | workflow_dialogue.Inquiry | None = None

    def __post_init__(self):
        if self.version < 0 or not isinstance(self.act, Act):
            raise ValueError("Invalid turn decision")
        if self.act == Act.CONSENT and (self.paused or self.ambiguous or
                not (self.offered or self.tool in ("cancel","move"))):
            raise ValueError("Consent without a single active proposal")
        if self.act == Act.STATUS and not self.paused:
            raise ValueError("Status without handoff")

    def record(self):
        return dict(contract=1,base_version=self.version,action=self.act.value,
                    controller_revision=self.revision,offer_revision=self.offer_revision,tool=self.tool,
                    origin=self.origin,workflow=self.stage,offer=bool(self.offered),paused=self.paused,
                    frame=self.frame.kind if self.frame else None,
                    subject=self.policy or (self.reference.topic if self.reference else None),
                    previous_topics=list(self.topics),unresolved=list(self.ambiguous),
                    **({"public_attributes":list(self.brief.keys)} if self.brief else {}))


current = ContextVar("locked_turn_decision",default=None)


def resolve(db,turn,version,state,stage):
    import steps
    import main
    offered,paused,_ = state
    text=turn.text
    raw=surface(text)
    rows=[] if turn.interrupted else dialogue.recent(db,turn.call_id)
    topics=[]
    rejected=set()
    for row in rows:
        if row.get("mode")=="reset":
            break
        correction=row.get("correction") or {}
        if correction.get("field")=="topic":
            rejected.add(correction.get("before"))
        for topic in row.get("topics") or []:
            if topic not in rejected and topic not in topics and topic in references.FACILITY_KEYS | references.dialogue_tools.PUBLIC:
                topics.append(topic)
    topics=tuple(topics[:6])
    frame=office.parse(text)
    rev,offer_rev,tool = db.execute("""SELECT revision,(state->'offer'->>'offer_revision')::int,
             state->'offer'->>'tool' FROM call_control WHERE call_id=%s""",(turn.call_id,)).fetchone() or (None,None,None)
    def make(act,origin,**kw):
        return Decision(version,act,origin,frame,kw.pop("reference",None),topics,
                        offered,bool(paused),stage,revision=rev,offer_revision=offer_rev,tool=tool,**kw)
    from speech_rules import unsupported_language
    language_repair=not turn.late and (turn.language_uncertain or unsupported_language(text))
    from control import navigation
    if not paused and not turn.late and not language_repair:
        edit = navigation.classify(raw,stage,offered,rows[0] if rows else {})
        if edit:
            return make(Act.REVISE, "navigation", policy=edit.value)
    import handoff_recovery
    if (not language_repair and not turn.late and not paused and not offered
            and handoff_recovery.correction_request(raw) and handoff_recovery.RETURN_TARGET.search(raw)):
        return make(Act.CLARIFY,"already_reception",ambiguous=("correction",))
    if paused:
        if language_repair:
            return make(Act.CLARIFY,"language_repair",ambiguous=("language",))
        if handoff_recovery.correction_request(raw):
            return make(Act.WORKFLOW,"handoff_correction")
        if handoff_recovery.REASSURE.fullmatch(raw):
            return make(Act.READ,"caller_update")
        if office.line_status(text) and db.execute(
                "SELECT 1 FROM handoffs WHERE call_id=%s AND resolved_at IS NULL AND joined_at IS NULL",
                (turn.call_id,)).fetchone():
            return make(Act.STATUS,"pending_handoff")
        return make(Act.WORKFLOW,"handoff")
    if main.wants_a_person(surface(main.without_refusals(text))):
        return make(Act.TRANSFER,"caller")
    if language_repair:
        return make(Act.CLARIFY,"language_repair",ambiguous=("language",))
    if (version==0 and not turn.typed and not turn.interrupted and not turn.late
            # A literal first greeting needs no provider. Keep the existing
            # call-history decision, including its independent safety checks.
            and not stage and not offered and not tool
            and re.fullmatch(r"(hello|hi|hey|namaste|नमस्ते)(?: \1){0,2}|"
                             r"(?:(?:हैल|हैो) )?(?:हेलो|हैलो|हलो)(?: (?:हेलो|हैलो|हलो)){0,2}",raw)):
        # A greeting cannot discard the existing re-verification choice.
        if main.resume.pending(db,turn.call_id):
            return make(Act.WORKFLOW,"controller")
        return make(Act.READ,"call_history",reference=references.Request("greet"))
    from control import recall
    reference = None if turn.late else recall.resolve(raw,rows)
    if (reference and reference.action!="place_followup"
            and (reference.action!="forget" or (not stage and not offered and rows and
                 all(r.get("mode")=="public" for r in rows)))):
        return make(Act.READ,"call_history",reference=reference)
    if (not offered and not turn.interrupted and not turn.late and not stage
            and (facility:=public_dialogue.facility(raw))):
        if facility=="canteen.alternative":
            return make(Act.READ,"call_history",reference=references.Request("alternative","canteen"))
        if facility in ("parking.external","parking.accessibility"):
            return make(Act.READ,"call_history",reference=references.Request("parking_scope",facility))
        if facility=="parking.charge":
            return make(Act.READ,"call_history",reference=references.Request("price_scope","parking"))
        # Keep an initial greeting eligible for the first reviewed Groq turn.
        # After a local detour use the approved source directly. A fully
        # public chain can still use the conversational provider.
        if (facility.endswith(".details") or (rows and
                (not (rows[0].get("public_brief") or rows[0].get("public_greeting"))
                 or not public_dialogue.candidate(text)))):
            return make(Act.READ,"call_history",reference=references.Request("guide",facility.split(".")[0]))
    if (not stage and not offered and not turn.late and not turn.interrupted and not turn.typed
            and not turn.language_uncertain and public_dialogue.unclear_hours(raw)):
        return make(Act.CLARIFY,"facility_hours",ambiguous=("hours",))
    if (rows and not stage and not offered and not tool and not turn.late and not turn.interrupted
            and not turn.typed and not turn.language_uncertain and public_dialogue.unresolved_hours(raw)
            and not dialogue_tools.SERVICES & set(dialogue_tools.mentions(raw))):
        return make(Act.CLARIFY,"unknown_facility",ambiguous=("facility",))
    if (not stage and not offered and not tool and not turn.late and not turn.interrupted
            and not turn.language_uncertain and public_dialogue.parking_question(raw)
            and not public_dialogue.facility(raw)):
        return make(Act.CLARIFY,"parking_question",ambiguous=("parking_detail",))
    if rows and not stage and not offered and not turn.late and recall.unclear_revisit(raw):
        return make(Act.CLARIFY,"uncertain_revisit",ambiguous=("topic",))
    if not turn.late and not turn.interrupted and public_dialogue.retail_question(raw):
        return make(Act.READ,"call_history",reference=references.Request("unverified_amenity"))
    # An unidentified action on an existing appointment is not an
    # instruction to start a new booking. Free-speech safety still runs.
    if not stage and not offered and not turn.typed and not turn.late and not turn.interrupted:
        import natural
        if not turn.language_uncertain and steps.ambiguous_booking(raw):
            return make(Act.CLARIFY,"unclear_visit_action",ambiguous=("action",))
        action=re.fullmatch(rf"(?:मेरा|मेरी|अपना|अपनी) (?:{natural.SPOKEN_APPOINTMENT}|appointment) "
                            r"([a-zऀ-ॿ]+) (?:करना|करनी) है",raw)
        if (action and action[1] not in {"बुक","book","move","cancel","reschedule","schedule","confirm",
                                         "शेड्यूल","कैंसल","कैंसिल","कन्फर्म","कंफर्म","रद्द","चेक","check","बदल"}
                and not steps.scheduling_fields(raw,None)):
            return make(Act.CLARIFY,"unclear_visit_action",ambiguous=("action",))
    # A recognizer-supplied name in a food question is not evidence
    # of a scheduling request. Retain normal screening before clarifying.
    if (not stage and not offered and not turn.late
            and re.search(r"(?:^| )(?:dr|doctor|डॉ|डॉक्टर) ",raw)
            and set(raw.split()) & {"meals","meal","eat","eating","food","खाना","खाने","भोजन","नाश्ता"}
            and not set(raw.split()) & {"appointment","book","visit","schedule","slot","अपॉइंटमेंट","बुक","मिलना"}):
        return make(Act.CLARIFY,"uncertain_subject",ambiguous=("subject",))
    if not offered and main.department_guide.directory_question(text,""):
        return make(Act.CLARIFY,"directory_help",ambiguous=("service",))
    if (tool in {"move","cancel"} and stage==tool and not turn.interrupted
            and "?" not in text and main.hospital_desk.change_consent(tool,main.normalize_turn(text))):
        return make(Act.CONSENT,"protected_change")
    proposal=bool(offered or (rows and rows[0].get("mode") in ("public","aside") and
                  "availability" in (rows[0].get("topics") or [])))
    if proposal:
        signal=office.appointment_act(text)
        prior_hold=bool(rows and rows[0].get("decision",{}).get("action")=="hold"
                        and rows[0]["decision"].get("offer_after"))
        if prior_hold and offered and raw in {"yes","ok","okay","haan","ji","हाँ","हां","जी","ठीक है","sure"}:
            return make(Act.CLARIFY,"uncertain",ambiguous=("resume_or_book",),proposal=True)
        if signal and signal.kind=="hold":
            return make(Act.HOLD,"caller",proposal=True)
        if raw in {"maybe","perhaps","shayad","शायद","not sure","i'm not sure","i don't know yet"}:
            return make(Act.CLARIFY,"caller",ambiguous=("proposal",),proposal=True)
        if raw in {"no i changed my mind","i changed my mind","no thanks don't book","don't book that one"}:
            return make(Act.DECLINE,"caller",proposal=True)
        if offered:
            # A partly recognized affirmation is never a grant. Require
            # a new, clear answer to the verified offer, even after a yes.
            if (re.fullmatch(r"(?:हाँ|हा|हां|जी|haan|han|ji) (?:पक्का|pakka) (?:है|hai)",raw)
                    or ("?" in text and re.fullmatch(r"(?:हाँ|हा|हां|जी|haan|han|ji) (?:पक्का|pakka)",raw))
                    or (not turn.typed and (raw=="हा पक्का" or re.fullmatch(r"(?:हाँ|हा|हां|जी) (?:पका|पक|पकका|पक्)(?: है)?",raw)))):
                return make(Act.CLARIFY,"uncertain",ambiguous=("unclear_consent",),proposal=True)
            if "?" in text and raw in {"yes","haan","okay","ठीक है","confirm","book it"}:
                return make(Act.CLARIFY,"uncertain",ambiguous=("proposal",),proposal=True)
            # A retry belongs only to the immediately preceding reconciled
            # offer. The normal revision, delivery and write gates still apply.
            if (tool=="book" and not turn.interrupted and not turn.language_uncertain
                    and not turn.late and "?" not in text
                    and raw in {"yes try again","haan try again","हाँ फिर से कोशिश करो"}):
                last=db.execute("""SELECT dialogue->>'retry_after_missing' FROM turns
                    WHERE call_id=%s ORDER BY at DESC LIMIT 1""",(turn.call_id,)).fetchone()
                if last and last[0]==offered.isoformat():
                    return make(Act.CONSENT,"retry_readback",proposal=True)
            frame=frame or office.for_offered_doctor(db,turn.call_id,text) or signal
            if frame and frame.kind in ("timed_consent","explicit_consent"):
                if frame.clock and frame.clock[0]!=offered.time():
                    return make(Act.REVISE,"clock",proposal=True)
                if turn.interrupted:
                    return make(Act.CLARIFY,"interruption",ambiguous=("playout",),proposal=True)
                # An explicit confirmation can follow a non-mutating pause.
                # Track the event, never depend on the sentence in the readback.
                return make(Act.CONSENT,"caller_command",proposal=True,resume_offer=prior_hold)
            if ("?" not in text and (main.normalize_turn(text) in main.CONFIRM or steps.only_agrees(text)
                    or main.natural.offer_reply(main.normalize_turn(text)) in main.CONFIRM
                    or steps.consents(text) or steps.takes_the_first(db,turn.call_id,text,offered))):
                if not turn.interrupted:
                    return make(Act.CONSENT,"workflow_reply",proposal=True)
            if re.fullmatch(r"(?:i am |i'm )?(?:uncertain|undecided|unsure)",raw):
                return make(Act.CLARIFY,"uncertain",ambiguous=("proposal",),proposal=True)
    if not proposal and not stage and not turn.interrupted and not turn.typed:
        import public_route
        scope=public_route.current.get()
        if scope and scope[0].config.policy=="selective" and (brief:=public_dialogue.project(text,rows,version)):
            return make(Act.READ,"public_dialogue",brief=brief,reference=references.Request("fact",brief.topic))
    # Project once, with the actual version. For an ineligible public
    # chain the local guide still has the resolved subject.
    if reference and reference.action=="place_followup":
        return make(Act.READ,"call_history",reference=references.Request("guide",reference.topic))
    if (not proposal and stage=="phone" and not turn.interrupted and not tool
            and (fee:=workflow_dialogue.paused_fee(raw))):
        return make(Act.CLARIFY if fee=="unspecified" else Act.READ,"fee_pause",ambiguous=("fee",) if fee=="unspecified" else ())
    if frame and frame.kind in ("withhold","withhold_hours","stop"):
        return make(Act.DECLINE,"privacy")
    if (not proposal and stage in workflow_dialogue.STAGES and not turn.interrupted and not turn.typed
            and not turn.late and not tool and (not frame or frame.kind=="guide")):
        import public_route
        scope=public_route.current.get()
        if not turn.language_uncertain and (brief:=workflow_dialogue.direct_purpose(text,rows,version,stage)):
            return make(Act.READ,"workflow_help",brief=brief,policy="field_purpose")
        if scope and scope[0].config.policy=="selective" and (brief:=workflow_dialogue.project(text,rows,version,stage)):
            return make(Act.READ,"workflow_help",brief=brief)
    if frame and frame.kind in ("payment","guide","readback","record","balance","personal_schedule"):
        return make(Act.READ,"workflow_read",reference=references.resolve(text))
    subject=office.policy_subject(text,topics)
    if subject:
        return make(Act.READ,"approved_policy",policy=subject,reference=references.Request("fact",subject))
    prior=references.previous(db,turn.call_id,rows)
    ref=references.resolve(text,prior)
    if not ref and set(raw.split()) <= references.CONTEXT and set(raw.split()) & (
            office.HOURS_WORDS | {"hours","timings","open","closed","खुलता","खुलती","खुलते"}) and rows:
        # Resolve a short question only against compatible, non-retired topics.
        candidates=[t for t in topics if t in references.FACILITY_KEYS]
        if len(candidates)==1 and not rows[0].get("open"):
            ref=references.Request("follow",candidates[0])
        elif len(candidates)>1 and not prior and not offered:
            return make(Act.CLARIFY,"topic_history",ambiguous=tuple(candidates))
    if ref:
        return make(Act.READ,"reference",reference=ref)
    if offered and references.provider_edit(db,text):
        return make(Act.REVISE,"provider",proposal=True)
    return make(Act.WORKFLOW,"controller")


def outcome(choice,db,turn,reply):
    meta=dialogue.snapshot()
    final=choice.record()
    final.update(screen=meta.get("screen"),screen_reason=meta.get("screened_by"),
                 result=meta.get("orchestrator") or meta.get("mode") or "workflow",
                 response="committed" if reply else "suppressed",version=choice.version+1)
    row=db.execute("""SELECT c.offered IS NOT NULL,s.stage,
            CASE WHEN h.resolved_at IS NOT NULL THEN 'resolved'
                 WHEN h.confirmed_at IS NOT NULL THEN 'confirmed'
                 WHEN h.joined_at IS NOT NULL THEN 'joined' WHEN h.accepted_at IS NOT NULL THEN 'claimed'
                 WHEN h.requested_at IS NOT NULL THEN 'waiting' END,
            h.triage_at IS NOT NULL AND h.resolved_at IS NULL
            FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id
            LEFT JOIN handoffs h ON h.call_id=c.id WHERE c.id=%s""",(turn.call_id,)).fetchone()
    if row:
        final.update(offer_after=row[0],workflow_after=row[1],handoff=row[2],urgent=row[3])
        if row[3]:
            final["effect"]="urgent"
        elif row[2] and row[2]!="resolved":
            final["effect"]="handoff"
        elif row[0]:
            final["effect"]="proposal_pending"
        elif meta.get("receipt_check"):
            final["effect"]="verified_read" if meta["receipt_check"]=="verified" else "unverified_read"
        else:
            final["effect"]=final["result"]
    dialogue.record(decision=final)
