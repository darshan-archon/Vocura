"""A turn of an event call: memory first, offers from memory, and consent checked before any write (M6-DESIGN.md).

`main.py` calls these hooks and does everything else as before. Each hook returns the reply that ends the turn, or None
to go on. This module writes only the conversation memory and the stored proposal. What it needs from the desk (its
questions, its columns in `calls` and `hospital_sessions`, asking for staff) arrives as `desk`, so that the hospital
writers stay where they are and stay the only ones.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from reception import (context_builder, event_call, events, memory_manager, orchestrator, planner, recovery, reducer,
                       response_builder, tool_gateway)

# The checks behind a proposal that send the caller back to the identity questions.
UNVERIFIED = frozenset({"verification_required", "subject_unverified", "identity_disputed"})


def _minute(moment):
    return moment.strftime("%Y-%m-%dT%H:%M")


@dataclass
class EventTurn:
    db: object
    turn: object
    desk: object
    language: str
    at: datetime
    natural: bool
    order: int
    before: dict
    memory: dict
    effects: list
    said: frozenset  # the kinds of memory proposals this turn's words made
    taken: tuple = ()  # the (doctor, time) that was lost in this very turn
    unmet: bool = False  # the booking is clear, but no free time fits it
    restarted: str | None = None  # what for. The visit is now for someone else, so the identity questions began again

    @property
    def call(self):
        return self.turn.call_id

    def pick(self, english, hindi):
        return hindi if self.language == "hi-IN" else english

    @property
    def verified(self):
        row = self.db.execute("SELECT verified_subject FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()
        return row and row[0]

    def scope(self):
        return tool_gateway.Scope(str(self.call), str(self.turn.turn_id), True, self.turn.text, self.memory["active"],
                                  self.memory["revision"], verified_subject=self.verified)

    # -------------------------------------------------------------- what the caller wants

    def booking(self):
        """The active subject's booking, also while a question interrupts it."""
        subject, pending = memory_manager.active_task(self.memory)
        if pending and pending["goal"] != "information":
            return pending if pending["goal"] == "book" else None
        task = next((t for t in reversed(subject["tasks"]) if t["status"] == "suspended"), None)
        return task if task and task["goal"] == "book" else None

    def changed(self):
        """Did this turn's words change or complete the booking? Words that memory could not read settle nothing."""
        return bool(self.said - {"detour"}) and not self.said & {"unsettle", "withdraw"}

    def relation(self):
        return self.memory["subjects"][self.memory["active"]]["relation"]

    # -------------------------------------------------------------- hook B: after the safety screen

    def respond(self, words, offered, answered):
        """`answered`: the words answer the question that is open now, so its own handler must read them."""
        if question := next((e for e in self.effects if e["kind"] == "clarify"), None):
            self.desk.note(mode="clarify")
            return self.which_relative(question["options"])
        if self.restarted:
            task = self.restarted == "book" and self.booking()
            return " ".join(filter(None, [task and self.progress(task), self.desk.question(self.db, self.call)]))
        if answered:
            return None
        if corrected := self.desk.read_back(self.db, self.call, words, self.turn.text):
            return corrected
        if offered and self.desk.agreed(words):
            # A yes in words the booking rule does not accept. Clearing the offer would punish the caller for them.
            return self.desk.repeat_offer(self.db, self.call, offered)
        task = self.booking()
        if not task or not self.changed():
            return None
        return self.work_on(task, offered)

    def which_relative(self, options):
        if not options:
            return self.pick("Who is this for? Please tell me how they are related to you.",
                             "यह किसके लिए है? कृपया बताइए कि वे आपके कौन हैं।")
        names = [planner.RELATION[self.language][name] for name in options]
        if len(names) == 1:
            return self.pick(f"Do you mean {names[0]}?", f"क्या आप {names[0]} के बारे में कह रहे हैं?")
        listed = ", ".join(names[:-1]) + self.pick(" or ", " या ") + names[-1]
        return self.pick(f"Who do you mean: {listed}?", f"आप किसके बारे में कह रहे हैं: {listed}?")

    def work_on(self, task, offered):
        """The booking as it is wanted now: an offer if the patient is verified, else the next identity question."""
        wanted = memory_manager.wanted(task)
        if not wanted.get("department") and not wanted.get("doctor"):
            return None
        self.desk.prefer(self.db, self.call, self.preferences(task))
        stage, closed = self.desk.identity(self.db, self.call)
        patient, *_, booked = self.desk.booking_state(self.db, self.call)
        if closed or booked:  # closed: the caller refused the identity check, and only the caller can start it again
            return None
        if stage:
            return self.progress(task) + " " + self.desk.question(self.db, self.call)
        if offered and "resume" in self.said:
            return self.desk.repeat_offer(self.db, self.call, offered)
        if patient is None or self.verified != self.memory["active"]:
            return self.identify(task)
        reply = self.offer()
        self.unmet = reply is None
        return reply

    def preferences(self, task):
        """Memory's wishes for the columns that the desk and its tests read. `forgotten` ones must not come back."""
        wanted, before = memory_manager.wanted(task), {}
        for subject in self.before["subjects"].values():
            for old in subject["tasks"]:
                if old["id"] == task["id"]:
                    before = memory_manager.wanted(old)
        return {"wanted": wanted, "forgotten": sorted(set(before) - set(wanted))}

    def progress(self, task):
        clinic = task and self.desk.department(self.db, memory_manager.wanted(task))
        if not clinic:
            return self.pick("I have your appointment request.", "मैंने अपॉइंटमेंट के लिए आपका अनुरोध समझ लिया है।")
        return self.pick(f"I have your request for {clinic[1]}.", f"{self.desk.hindi(clinic[1])} के लिए आपका अनुरोध मिला।")

    def identify(self, task):
        """No visit is booked for someone whose identity was not checked in this call."""
        self.desk.forget_patient(self.db, self.call)
        return self.progress(task) + " " + self.desk.begin(self.db, self.call, "book", self.turn.text)

    # -------------------------------------------------------------- offers

    def offer(self, lead=""):
        """Offer the first free time that fits memory. None if memory has too little, or nothing fits."""
        task = self.booking()
        wanted = memory_manager.wanted(task) if task else {}
        if not wanted.get("department") and not wanted.get("doctor"):
            return None
        if self.verified is None or self.verified != self.memory["active"]:
            return None
        self.desk.prefer(self.db, self.call, self.preferences(task))
        _, _, day, period, *_ = self.desk.booking_state(self.db, self.call)
        after = wanted.get("after_local") or "any"
        if self.nobody_left(wanted):
            clinic = self.desk.department(self.db, wanted)
            return lead + self.pick(f"There is no other doctor in {clinic[1]}. You can name a doctor or another department.",
                                    f"{self.desk.hindi(clinic[1])} में कोई और डॉक्टर नहीं है। आप किसी डॉक्टर या दूसरे विभाग का नाम बता सकते हैं।")
        exact = True
        slots = self.free(wanted, day, period, after)
        if not slots and after != "any":
            exact, slots = False, self.free(wanted, day, period, "any")
        if not slots and self.refused_here(wanted):  # the waiting list of the older path could be for the refused doctor
            exact, slots = False, self.free(wanted, None, "any", "any")
            if not slots:  # the older path would offer the refused doctor again
                return lead + self.pick("I cannot find a free time with the other doctors. You can name a doctor or another department.",
                                        "बाकी डॉक्टरों के पास मुझे कोई खाली समय नहीं मिला। आप किसी डॉक्टर या दूसरे विभाग का नाम बता सकते हैं।")
        return self.offer_first(slots, lead, exact)

    def nobody_left(self, wanted):
        """Did the caller refuse every doctor of the department?"""
        clinic = self.desk.department(self.db, wanted)
        return bool(self.refused_here(wanted)) and all(
            row[0] in wanted["not_doctor"] for row in self.desk.catalogue(self.db) if row[3] == clinic[3])

    def refused_here(self, wanted):
        """The doctors of the wanted department whom the caller refused, unless a doctor was named since."""
        clinic = self.desk.department(self.db, wanted)
        return [] if wanted.get("doctor") or not clinic else [
            row[0] for row in self.desk.catalogue(self.db) if row[3] == clinic[3] and row[0] in wanted.get("not_doctor", [])]

    def offer_first(self, slots, lead="", exact=True):
        for slot in slots:
            proposal = self.propose(slot)
            if proposal is None:
                continue
            self.desk.store_offer(self.db, self.call, slot["doctor"], slot["starts"], proposal["expires_at"])
            self.db.execute("UPDATE call_runtime SET proposal=%s WHERE call_id=%s",
                            (Jsonb(proposal) if proposal.get("digest") else None, self.call))
            time = self.desk.spoken(datetime.fromisoformat(slot["starts"]))
            if exact:
                return (f"{lead}{slot['department']} with {slot['name']} has an appointment on {time}. "
                        "Say yes confirm to book this slot. You can also name another doctor or department.")
            return (f"{lead}There are no available slots for those preferences. The next available time for "
                    f"{slot['department']} with {slot['name']} is {time}. Say yes confirm to book. "
                    "You can also name another doctor or department.")
        return None

    def another(self, meaning, offered):
        """The caller wants something else than the time offered, without naming it. A new offer, or which day they want."""
        doctor = self.desk.booking_state(self.db, self.call)[4]
        code = next((row[3] for row in self.desk.catalogue(self.db) if row[0] == doctor), None)
        if code is None:  # the doctor stopped working here since the offer
            return self.instead(self.desk.EXPIRED)
        day, at = offered.date().isoformat(), offered.strftime("%Y-%m-%dT%H:%M")
        self.desk.drop_offer(self.db, self.call)
        found = []
        if self.verified is not None and self.verified == self.memory["active"]:
            if meaning == "other_doctor":
                task = self.booking()
                not_these = memory_manager.wanted(task).get("not_doctor", []) if task else []
                found = [slot for slot in self.free({"department": code, "not_doctor": not_these}, None, "any", "any", refused=doctor)]
            elif meaning == "later":
                found = self.free({"doctor": doctor}, day, "any", (offered + timedelta(minutes=1)).strftime("%H:%M"))
            elif meaning == "earlier":
                found = [slot for slot in self.free({"doctor": doctor}, None, "any", "any") if slot["starts"] < at]
            else:
                found = next(filter(None, (self.free({"doctor": doctor}, (offered + timedelta(days=ahead)).date().isoformat(),
                                                     "any", "any") for ahead in (1, 2))), [])
        return self.offer_first(found) or planner.line("other_day", "offer", self.language)

    def free(self, wanted, day, period, after, refused=None):
        clinic = self.desk.department(self.db, wanted)
        if clinic is None:
            return []
        department = clinic[3]
        refused = {*wanted.get("not_doctor", []), *([refused] if refused else [])}
        doctors = [wanted.get("doctor") or "any"]
        if refused and doctors == ["any"]:
            listed = tool_gateway.call(self.db, self.scope(), "list_doctors", {"department": department})
            doctors = [d["doctor"] for d in listed["facts"].get("doctors", []) if d["doctor"] not in refused]
        found = []
        for doctor in doctors:
            answer = tool_gateway.call(self.db, self.scope(), "find_slots", {
                "department": department, "doctor": doctor, "day": day or "any", "period": period, "after": after})
            found += answer["facts"].get("slots", [])
        return sorted((s for s in found if (s["doctor"], s["starts"]) != self.taken), key=lambda s: s["starts"])

    def propose(self, slot):
        """The gateway's proposal, or only its end if the identity check is older than the gateway allows.

        Such an offer is made as the legacy desk makes it: still for the verified person, and still under the reducer's
        consent rule and the hospital's own check, but nothing is stored to compare it with."""
        made = tool_gateway.call(self.db, self.scope(), "propose_booking", {key: slot[key] for key in ("doctor", "starts")})
        if made["ok"]:
            return made["facts"]
        if made["error"] == "verification_expired":
            now = self.db.execute("SELECT clock_timestamp()").fetchone()[0]
            return {"expires_at": events.stamp(now + tool_gateway.OFFER_FOR)}
        return None

    # -------------------------------------------------------------- free speech, with the plan of one model call

    def converse(self, raw, question, offered, previous):
        """The reply to screened words that no rule could read. The plan only names what they mean and what they ask."""
        known = self.desk.mentions(raw) or planner.also(self.turn.text)
        asked = planner.parts(self.turn.text)
        if len(known) == 1 and len(asked) < 2:
            plan = planner.Plan("none", tuple(known))
        elif not known and planner.SEX.fullmatch(self.turn.text.lower().strip(" .,?!")):
            plan = planner.Plan("none")
        elif not known and (plain := planner.heard(question, self.turn.text)):
            plan = planner.Plan(plain)
        else:
            plan = self.plan(question, bool(asked) or self.turn.text.rstrip().endswith("?"))
        failed = plan is None
        if failed:
            plan = planner.Plan("none" if known or asked else "unclear", tuple(known))
        elif plan.meaning in ("new_patient", "wait") and not planner.supported(plan.meaning, raw):
            plan = planner.Plan("unclear", plan.topics)  # the small model names these too easily
        meaning, supported = plan.meaning, planner.supported(plan.meaning, raw)
        if meaning == "staff" and supported:
            return self.desk.handoff(self.db, self.call, "Caller requested staff")
        topics = list(dict.fromkeys([*known, *plan.topics]))[:3]
        answers, outcomes = self.desk.answer(self.db, self.turn, self.language, topics, raw)
        if missing := self.missing(meaning, asked, known, topics):
            answers.append(missing)
            outcomes["other"] = "not_known"
        again = self.desk.last_plan(self.db, self.call) == [meaning, question]
        line, tail, mode = self.move(meaning, supported, question, offered, previous, again, bool(answers))
        if meaning not in ("none", "unclear"):
            outcomes[meaning] = "asked_back" if tail else "answered"
        elif not answers:
            outcomes["turn"] = "asked_back"
        self.desk.note(topics=topics or [meaning], mode=mode, author="guide" if answers else "backend",
                       plan=[meaning, question], outcomes=outcomes, **({"recovery": "unavailable"} if failed else {}))
        return " ".join(filter(None, [*answers, line, tail]))

    def plan(self, question, asking):
        context = context_builder.build(self.db, self.call, self.memory, recovery.load(self.db, self.call), self.language)
        return self.desk.plan(self.db, self.turn, question, asking, context)

    def missing(self, meaning, asked, known, topics):
        """What was asked and nothing here can answer. Said once, in the caller's own words where they are plain."""
        unread = [part for part in asked if not self.desk.mentions(part)]
        silent = len(unread) - len(set(topics) - set(known))
        if silent <= (meaning not in ("none", "help")):  # another meaning is itself the answer to one of them
            return ""
        return response_builder.not_known(planner.thing(unread[0]) if len(unread) == 1 else "", self.turn.text, self.language)

    def move(self, meaning, supported, question, offered, previous, again, answered):
        """(the desk's line, the question to end with, the listening mode) for a meaning."""
        line = planner.line(meaning, question, self.language, again)
        if meaning == "refuse":
            return self.desk.decline(self.db, self.turn, previous), "", "objection"
        if meaning == "stop" and supported and not offered:
            return self.desk.stop(self.db, self.turn, previous), "", "reset"
        if meaning == "correct" and supported and question in ("confirm_phone", "confirm_name"):
            return "", self.desk.ask_afresh(self.db, self.call), "workflow"
        if meaning == "correct" or meaning == "none" and offered and not answered:
            line = planner.line("unknown" if question == "phone" else "unclear", question, self.language, again)
        if meaning == "why":
            line = self.desk.why(self.db, self.call, previous)
        if meaning == "unclear" and question in planner.CONFIRM:
            return "", self.desk.say_again(self.db, self.call), "workflow"
        if meaning == "someone_else" and not (question == "phone" and planner.parts(self.turn.text)):
            line = planner.whose(question, self.relation(), self.language) or line
        if offered and meaning in ("later", "earlier", "other_day", "other_doctor"):
            return "", self.another(meaning, offered), "workflow"
        if meaning in planner.NO_QUESTION:
            return line, "", "pause" if meaning == "wait" else "aside"
        if offered:
            return line, self.desk.repeat_offer(self.db, self.call, offered), "workflow"
        if question == "start":
            return line, "" if answered else self.desk.HOW_CAN_I_HELP, "public" if answered else "clarify"
        asking = self.desk.question(self.db, self.call) or ""
        if meaning not in ("none", "why"):
            asking = planner.ask_again(asking, self.language)
        return line, asking, "workflow"

    # -------------------------------------------------------------- hook D: before a write

    def refusal(self, tool):
        """Why this turn may not book, move or cancel, or None if it may. The caller holds the row lock of the call."""
        runtime = recovery.load(self.db, self.call)
        key = str(self.turn.turn_id)
        if key in runtime["operations"]:
            return None  # the same turn delivered again: the hospital has its key, and answers with what it did then
        if self.verified is None or self.verified != self.memory["active"]:
            return "subject_unverified"
        offer = runtime["offer"]
        if not offer or offer["tool"] != tool:
            return "offer_mismatch"
        if runtime["turns"][offer["turn_id"]]["order"] != self.order - 1:
            return "no_fresh_consent"  # something else was said since, so the yes may be to that. Reading it out again is an offer
        now = events.stamp(self.db.execute("SELECT clock_timestamp()").fetchone()[0])
        turn = {"interrupted": self.turn.interrupted, "source": "typed" if self.turn.typed else "voice",
                "at": recovery.after(recovery.last(self.db, self.call), self.at), "order": self.order}
        proposed = {"turn_id": key, "occurred_at": now,
                    "payload": {name: offer[name] for name in ("offer_id", "offer_revision", "tool", "digest")}}
        if reason := reducer._write_refusal({**runtime, "turns": {**runtime["turns"], key: turn}}, proposed):
            return reason
        proposal = self.db.execute("SELECT proposal FROM call_runtime WHERE call_id=%s", (self.call,)).fetchone()[0]
        if proposal:
            _, offered, _, _, doctor, _ = self.desk.booking_state(self.db, self.call)
            if tool != "book" or proposal["digest"] != offer["digest"] or not offered or (
                    doctor, _minute(offered)) != (proposal["facts"].get("doctor"), proposal["facts"].get("starts")):
                return "offer_mismatch"
            return tool_gateway.revalidate(self.db, self.scope(), proposal)["error"]
        return None

    def before_booking(self, offered):
        """None if this yes may book the offered time. Otherwise what to say instead, and nothing is written."""
        reason = self.refusal("book")
        if reason is None:
            return None
        if reason in ("staff_in_control", "urgent_open"):
            return self.desk.handoff(self.db, self.call, "Caller requested staff")
        if reason == "switched_off":
            return self.desk.handoff(self.db, self.call, self.desk.SWITCHED_OFF)
        if reason in ("unavailable", "failed"):
            return self.desk.UNREACHABLE + self.desk.handoff(self.db, self.call, "Hospital records unavailable")
        if reason == "operation_outstanding":
            return self.desk.not_confirmed()
        if reason in UNVERIFIED:
            return self.identify(self.booking())
        if reason in ("offer_unheard", "no_fresh_consent", "stale_turn", "offer_mismatch"):
            return self.desk.repeat_offer(self.db, self.call, offered)
        clinic = self.desk.booking_state(self.db, self.call)[4]
        if reason == "slot_unavailable":
            return self.instead(self.desk.TAKEN, clinic, offered)
        return self.instead(self.desk.EXPIRED)

    def instead(self, lead, clinic=None, taken=None):
        """The offered time is gone: offer the next one at once. It is a new offer and needs its own yes."""
        self.desk.drop_offer(self.db, self.call)
        self.taken = (clinic, taken and _minute(taken))
        return self.offer(lead) or lead + self.desk.ASK_AGAIN

    # -------------------------------------------------------------- the reply that leaves

    def finish(self, reply, previous):
        """Never the same question in the same words twice in a row, and never an identity check that began again unasked."""
        if self.restarted and reply and not reply.endswith(self.desk.NUMBER_ENDS) and not self.desk.with_staff(self.db, self.call):
            reply = f"{reply} {self.desk.question(self.db, self.call)}"
        return planner.vary(reply, previous, self.language)


# A goal of memory -> what the desk's identity questions are for.
PURPOSE = {"book": "book", "register": "book", "move": "reschedule", "cancel": "cancel", "check": "check"}


def _with_doctor(db, turn, desk, before, proposals, today):
    """The doctor these proposals mean without a full name: the one just refused, or one half heard earlier."""
    from reception import extract  # it reads through legacy modules, which import this package
    named = {p["key"]: p.get("value") for p in proposals if p["kind"] in ("prefer", "forget")}
    if "doctor" in named and named["doctor"] is None and "not_doctor" not in named:  # "another doctor"
        _, offered, _, _, clinic, _ = desk.booking_state(db, turn.call_id)
        task = memory_manager.active_task(before)[1]
        refused = clinic if offered else task and memory_manager.wanted(task).get("doctor")
        return [*proposals, {"kind": "prefer", "key": "not_doctor", "value": [refused]}] if refused else proposals
    task = memory_manager.active_task(before)[1]
    refused = memory_manager.wanted(task).get("not_doctor", []) if task else []
    if refused and "doctor" not in named and extract.lifts_refusal(turn.text):
        return [*proposals, {"kind": "forget", "key": "not_doctor"}]
    if named.get("department") and "doctor" not in named and not extract.any_doctor(turn.text):
        earlier = db.execute("""SELECT said FROM turns WHERE call_id=%s AND turn_id<>%s AND said IS NOT NULL
            ORDER BY at DESC LIMIT 1""", (turn.call_id, turn.turn_id)).fetchall()
        if any(p["kind"] in ("subject", "reference") for p in proposals):
            earlier = []  # the name was heard for someone else
        doctor = extract.half_heard(db, named["department"], [turn.text, *(row[0] for row in earlier)], today)
        if doctor and doctor not in refused:
            return [*proposals, {"kind": "prefer", "key": "doctor", "value": doctor}]
    return proposals


def listen(db, turn, language, at, desk, own_answer):
    """Hook A: read the turn's words into memory before anything answers them. None if this is not an event call.

    `own_answer()`: whether the words are a number, date, code, name or yes for the open identity question. They are not read,
    because a birth date is not a day for a visit."""
    engine, natural = event_call.pinned(db, turn.call_id)
    if engine != "event":
        return None
    runtime = recovery.load(db, turn.call_id)
    before = memory_manager.load(db, turn.call_id)
    known = runtime["turns"].get(str(turn.turn_id))
    order = known["order"] if known else len(runtime["turns"]) + 1
    own_answer = own_answer()
    proposals = [] if own_answer else orchestrator.read(db, turn.text, language, at, before)
    asked, owners = (None, []) if own_answer else desk.record_of(turn.text)
    if owners == ["them"]:  # the relative of this turn or this call
        named = [p["relation"] for p in proposals if p["kind"] == "subject"] or [
            subject["relation"] for subject in before["subjects"].values()]
        owners = [relation for relation in named if relation != "self"] or ["relative"]
    if len(owners) == 1:  # "my mother's report": her details are needed first, and are kept as hers
        proposals = [{"kind": "subject", "relation": owners[0]}, *(p for p in proposals if p["kind"] not in ("subject", "reference"))]
    proposals = _with_doctor(db, turn, desk, before, proposals, at.astimezone(orchestrator.ZoneInfo("Asia/Kolkata")).date())
    memory, effects = memory_manager.merge(before, order, proposals)
    if len(owners) > 1:
        effects = [*effects, {"kind": "clarify", "options": owners}]
    memory_manager.save(db, turn.call_id, memory)
    heard = EventTurn(db, turn, desk, language, at, natural, order, before, memory, effects,
                      frozenset(p["kind"] for p in proposals))
    verified = heard.verified
    # Nothing checked for one person holds for another. Memory has one "relative", which can be any of them.
    if verified and (verified != memory["active"] or len(owners) > 1 or "relative" in owners):
        desk.forget_patient(db, turn.call_id)
        verified = None
    if not verified and len(owners) == 1 and asked:
        desk.begin(db, turn.call_id, asked, turn.text)
        heard.restarted = asked
    elif not verified and memory["active"] != before["active"]:
        heard.restarted = desk.restart_identity(db, turn.call_id, next(
            (PURPOSE[p["goal"]] for p in reversed(proposals) if p["kind"] == "start"), None), turn.text)
    elif any(e["kind"] == "offer.invalidate" and e["reason"] == "preference_changed" for e in effects):
        desk.drop_offer(db, turn.call_id)
    if not desk.booking_state(db, turn.call_id)[1]:
        db.execute("UPDATE call_runtime SET proposal=NULL WHERE call_id=%s AND proposal IS NOT NULL", (turn.call_id,))
    return heard
