"""A turn of an event call: memory first, offers from memory, and consent checked before any write (M6-DESIGN.md).

`main.py` calls these hooks and does everything else as before. Each hook returns the reply that ends the turn, or None
to go on. This module writes only the conversation memory and the stored proposal. What it needs from the desk (its
questions, its columns in `calls` and `hospital_sessions`, asking for staff) arrives as `desk`, so that the hospital
writers stay where they are and stay the only ones.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from psycopg.types.json import Jsonb

from reception import (answer, context_builder, event_call, events, interpret, memory_manager, orchestrator, planner, proxy, recovery, reducer,
                       response_builder, tool_gateway, wordings)

# The checks behind a proposal that send the caller back to the identity questions.
UNVERIFIED = frozenset({"verification_required", "subject_unverified", "identity_disputed"})


# What the caller will do later, or advice about arriving, is no wish for another time. "Batao" and "can she come" ask for one.
SAID_LATER = re.compile(
    r"\b(?:call (?:me|you|back)|(?<!can )(?<!could )(?<!may )(?:i|we)(?:'ll| will| shall)?(?: \w+)? (?:tell|ask|decide|think|phone|call|come|arrive|check)|"
    r"should (?:i|we|she|he) (?:come|arrive)|let me (?:tell|ask|think|check|decide)|"
    r"bata(?:u|oo|o?ung|enge|yenge|ti|ta)\w*|pu?o?u?ch\w*|soch\w*|aa(?:u|oo|o?ung|enge|yenge)\w*)\b|बताऊ|बताएंगे|बताएँगे|बताती|बताता|पूछ|सोच|आऊ|आए|आना")
BOOKS = re.compile(r"\b(?:book|appointment|schedule)\b|अपॉइंटमेंट|बुक", re.I)
MONTHS_HI = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
DAYS_HI = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()


# "A bit earlier that day". "Later" alone can mean calling back later, so a word for a little, or for a time, must be beside it.
NEARBY = re.compile(
    r"\b(?:make it|(?:a )?(?:bit|little)(?: bit)?|slightly|something|anything|thoda(?: sa)?) (?:(?:a )?(?:bit|little|slightly) )*"
    r"(?:(?P<early>earlier|sooner|pehle|pahle)|(?P<late>later|baad))\b|"
    r"(?:थोड़ा|थोड़ा|थोडा)(?: सा)? (?:(?P<early_hi>पहले|जल्दी)|(?P<late_hi>बाद|देर))")

AHEAD = 14  # days. With natural replies no visit is offered later than this
ANY_DAY = re.compile(
    r"\b(?:any ?day|any ?time|whichever|whatever|(?:the )?(?:earliest|soonest|first|next) (?:possible|available|free|one|time|slot|appointment|day)|"
    r"earliest|soonest|as (?:soon|early) as possible|asap|you (?:choose|decide|pick)|(?:does not|doesn't|don't) (?:matter|mind)|no preference|"
    r"koi bhi (?:din|time|samay)|kabhi bhi|jaldi se jaldi|sabse (?:pehl\w+|jaldi))\b|कोई भी (?:दिन|समय|टाइम)|कभी भी|जल्दी से जल्दी|सबसे (?:पहल|जल्दी)")
WHICH_DAYS = re.compile(
    r"\b(?:which|what) (?:other )?(?:days?|dates?)\b|\bwhen (?:is|are) (?:(?:the )?doctor|dr|he|she|they|it|you)\b.*\b(?:free|available|open)\b|"
    r"\b(?:kaun ?s[aei]|kis|kon ?s[aei]) din\b|(?:कौन ?स[ाेी]|किस|किन) दिन")
ANOTHER = re.compile(
    r"(?:(?:no|ok|okay|and|please|can i have|give me|is there|are there|do you have|what|any|show me) )*(?:(?:an)?other|different|next|more) "
    r"(?:options?|times?|slots?|one)(?: (?:please|are there|do you have|is there|are free|are available))*|"
    r"(?:koi )?(?:aur|dusra|doosra) (?:option|time|samay|slot)(?: (?:batao|bataiye|hai|dijiye))?|"
    r"(?:कोई )?(?:और|दूसरा) (?:ऑप्शन|विकल्प|समय|टाइम|स्लॉट)(?: (?:बताइए|बताओ|है|दीजिए))?")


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
    had: tuple = ()  # the (doctor, time) that was on offer when the caller began to speak
    taken: tuple = ()  # the (doctor, time) that was lost in this very turn
    unmet: bool = False  # the booking is clear, but no free time fits it
    restarted: str | None = None  # what for. The visit is now for someone else, so the identity questions began again
    previous: str = ""  # what the desk said last
    asking: bool = False  # this reply ends with the question about the patient's permission, or offers staff instead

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
        """The reply to a turn that memory can answer, with the answer to a question asked beside it in front."""
        reply = self.reply(words, offered, answered)
        if self.natural and not answered and self.booking() and not self.permission_open() and planner.WISH.search(
                self.turn.text.lower()) and not planner.SEX.fullmatch(self.turn.text.lower().strip(" .,?!")):
            self.desk.note(outcomes={"other": "not_known"})
            reply = reply or (self.desk.repeat_offer(self.db, self.call, offered) if offered else self.carry_on())
            return " ".join(filter(None, [planner.NOT_LISTED[self.language == "hi-IN"], reply]))
        if not reply or not self.natural or not self.booking() or not self.said - {"detour"}:
            return reply
        return " ".join([*self.beside(), reply])

    def subjects(self, raw):
        """The guide pages that these words ask for. Natural replies also read wordings that no pattern knows."""
        known = self.desk.mentions(raw)
        return wordings.better(raw, known) if self.natural else known

    def beside(self):
        """What our own sources say about the questions asked in the same turn as a request."""
        answers, outcomes = [], {}
        for part in planner.parts(self.turn.text):
            topics = self.subjects(part)
            if topics == ["parking"] and self.desk.unsupported(part, topics):  # where it is, and what we do not know
                found, _ = self.desk.answer(self.db, self.turn, self.language, topics, "parking")
                found, how = [*found, self.desk.PARKING_COST if self.desk.asks_cost(part) else response_builder.PLAIN[self.language]], {
                    "parking": "not_known"}
            else:
                found, how = self.desk.answer(self.db, self.turn, self.language, topics, part)
            answers += [one for one in found if one not in answers]
            outcomes |= how
        if outcomes:
            self.desk.note(topics=list(outcomes)[:3], outcomes=outcomes)
        return answers

    def reply(self, words, offered, answered):
        """`answered`: the words answer the question that is open now, so its own handler must read them."""
        if permitted := self.permission_reply(words):
            return permitted
        if self.natural and not answered and (meant := self.who_was_meant()):
            return meant
        if question := next((e for e in self.effects if e["kind"] == "clarify"), None):
            self.asking = True  # one question at a time
            self.desk.note(mode="clarify")
            return self.which_relative(question["options"])
        if self.restarted:
            task = self.restarted == "book" and self.booking()
            if task and (question := self.permission()):
                return self.progress(task) + " " + question
            return " ".join(filter(None, [task and self.progress(task), self.desk.question(self.db, self.call)]))
        if answered:
            return None
        if corrected := self.desk.read_back(self.db, self.call, words, self.turn.text):
            return corrected
        if offered and self.desk.agreed(words):
            # A yes in words the booking rule does not accept. Clearing the offer would punish the caller for them.
            return self.desk.repeat_offer(self.db, self.call, offered)
        task = self.booking()
        if self.natural and task and not offered and self.desk.agreed(words) and self.desk.identity(self.db, self.call) == (None, False):
            return self.offer()  # a yes to an offer that is gone: it is made again, and needs its own yes
        if self.natural and task and (chosen := self.day_reply(offered)):
            return chosen
        if self.natural and task and offered and not self.said - {"unsettle", "detour"} and (
                near := NEARBY.search(self.turn.text.lower())) and not SAID_LATER.search(self.turn.text.lower()):
            return self.nearby(bool(near["early"] or near["early_hi"]), offered)
        if not task or not self.changed():
            return None
        return self.work_on(task, offered)

    def who_was_meant(self):
        """ "Did you mean Dr Neha Shah?" for a name that nobody here has. Asked once, and only the caller's yes chooses."""
        task = self.booking()
        if not task or self.said & {"prefer", "start", "subject"} or self.desk.identity(self.db, self.call)[0]:
            return None
        from reception import extract
        clinic = self.desk.department(self.db, memory_manager.wanted(task))
        if clinic is None:
            clinic = next((row for row in self.desk.catalogue(self.db) if row[0] == self.desk.booking_state(self.db, self.call)[4]), None)
        row = extract.sounds_like(self.db, self.turn.text, clinic and clinic[3]) or extract.sounds_like(self.db, self.turn.text)
        if row is None or self.previous.endswith(_meant(row)):
            return None
        self.asking = True
        self.desk.drop_offer(self.db, self.call)
        return _meant(row)[self.language == "hi-IN"]

    def carry_over(self, earlier):
        """The earlier call's request, once the same patient is verified again: what was wanted, and for whom. Never the
        permission, an offer or a yes. Nothing if this call has said for itself what is wanted."""
        old = memory_manager.load(self.db, earlier)
        subject = old["subjects"][old["active"]]
        task = next((t for t in reversed(subject["tasks"]) if t["goal"] == "book" and t["status"] in ("pending", "suspended")), None)
        now = self.booking()
        if task is None or self.relation() != "self" or now and now["preferences"]:
            return
        today = self.at.astimezone(orchestrator.ZoneInfo("Asia/Kolkata")).date().isoformat()
        wanted = {key: value for key, value in memory_manager.wanted(task).items()
                  if key != "not_doctor" and not (key == "day" and value < today)}
        # The call's own row has what was said during the identity questions: "actually, make that afternoon". That wins.
        before, now = (self.db.execute("SELECT preferred_date::text, period FROM calls WHERE id=%s", (one,)).fetchone()
                       for one in (earlier, self.call))
        if now[0] and now[0] != before[0]:  # another day keeps its "after five"
            wanted["day"] = now[0]
        if now[1] not in ("any", before[1]):
            wanted = {key: value for key, value in wanted.items() if key != "after_local"} | {"period": now[1]}
        proposals = [{"kind": "subject", "relation": subject["relation"]}] if subject["relation"] != "self" else []
        proposals += [{"kind": "start", "goal": "book"}, *({"kind": "prefer", "key": key, "value": value} for key, value in wanted.items())]
        self.memory, _ = memory_manager.merge({**self.memory, "turn": self.order - 1}, self.order, proposals)
        memory_manager.save(self.db, self.call, self.memory)

    def nearby(self, early, offered):
        """The free time just before or after the offered one, on that day if there is one."""
        doctor = self.desk.booking_state(self.db, self.call)[4]
        if early and self.verified is not None and self.verified == self.memory["active"]:
            found = [slot for slot in self.close_to({"doctor": doctor}, offered.date().isoformat(), "any", offered.strftime("%H:%M"))
                     if slot["starts"] < _minute(offered)]
            if found:
                self.desk.drop_offer(self.db, self.call)
                return self.offer_first(found)
        return self.another("earlier" if early else "later", offered)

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
            return self.next_question() if self.natural else None
        self.desk.prefer(self.db, self.call, self.preferences(task))
        stage, closed = self.desk.identity(self.db, self.call)
        patient, *_, booked = self.desk.booking_state(self.db, self.call)
        if closed or booked:  # closed: the caller refused the identity check, and only the caller can start it again
            return None
        if question := self.permission():
            return self.progress(task) + " " + question
        if stage:
            return self.progress(task) + " " + self.desk.question(self.db, self.call)
        if offered and "resume" in self.said:
            return self.desk.repeat_offer(self.db, self.call, offered)
        if patient is None or self.verified != self.memory["active"]:
            return self.identify(task)
        reply = self.offer(echo=self.new_day(task) if self.natural else "")
        self.unmet = reply is None
        return reply

    # -------------------------------------------------------------- which day, asked before any offer

    def _day(self, **changes):
        """What is known about the day question for the active person. Changes are kept."""
        row = self.db.execute("SELECT day_question FROM call_runtime WHERE call_id=%s", (self.call,)).fetchone()
        now = (row and row[0] or {}).get(self.memory["active"], {})
        if changes:
            now = {**now, **changes}
            self.db.execute("UPDATE call_runtime SET day_question=day_question || %s WHERE call_id=%s",
                            (Jsonb({self.memory["active"]: now}), self.call))
        return now

    def last_day(self):
        """The last day that may be offered."""
        limit = self.at.astimezone(orchestrator.ZoneInfo("Asia/Kolkata")).date() + timedelta(days=AHEAD)
        given = self.desk.open_until(self.db)
        return min(limit, given) if given and self.natural else given

    def ask_day(self, lead=""):
        now = self._day()
        self._day(order=self.order, times=now.get("times", 0) + 1)
        self.asking = True
        last = self.day_name(self.last_day().isoformat())
        if now.get("times"):
            return lead + self.pick(f"Which day should I look at? Any day until {last} is fine, or say the earliest.",
                                    f"मैं कौन सा दिन देखूँ? {last} तक कोई भी दिन बता सकते हैं, या कहिए सबसे पहला समय।")
        return lead + self.pick(f"Which day would you like to come? I can book up to two weeks ahead, until {last}.",
                                f"आप किस दिन आना चाहेंगे? मैं दो हफ़्ते आगे तक, यानी {last} तक बुक कर सकती हूँ।")

    def day_reply(self, offered):
        """The reply to "any day", "which days are free?" and "another option". None if the words are something else."""
        if self.said & {"prefer", "start", "subject"} or self.verified is None or self.verified != self.memory["active"] or (
                self.desk.booking_state(self.db, self.call)[5]):
            return None
        said = " ".join(re.sub(r"[.,?!।]", " ", self.turn.text.lower()).split())
        asked = self._day().get("order") == self.order - 1
        if WHICH_DAYS.search(said) and (days := self.free_days()):
            if offered:
                self.desk.drop_offer(self.db, self.call)
            return self.ask_day(days)
        if offered and ANOTHER.fullmatch(said):
            return self.another("later", offered)
        if asked and ANY_DAY.search(said):
            self._day(any=True)
            return self.offer()
        return None

    def free_days(self):
        """ "Ophthalmology has free times on Monday December 28, ... " The first three days."""
        wanted = memory_manager.wanted(self.booking())
        clinic = self.desk.department(self.db, wanted)
        last = self.last_day()
        days, first = [], self.at.astimezone(orchestrator.ZoneInfo("Asia/Kolkata")).date()
        for ahead in range((last - first).days + 1) if clinic and last else ():
            one = (first + timedelta(days=ahead)).isoformat()
            if len(days) < 3 and self.free(wanted, one, wanted.get("period") or "any", wanted.get("after_local") or "any"):
                days.append(one)
        if not days:
            return ""
        named = [self.day_name(one) for one in days]
        listed = named[0] if len(named) == 1 else ", ".join(named[:-1]) + self.pick(" and ", " और ") + named[-1]
        return self.pick(f"The next days with free times in {clinic[1]} are {listed}. " if len(named) > 1 else f"The next day with a free time in {clinic[1]} is {listed}. ",
                         f"{self.desk.hindi(clinic[1])} में खाली समय इन दिनों है: {listed}। ")

    def carry_on(self):
        """The question that an open booking was waiting for, after something else was asked in between."""
        if not self.booking():
            return None
        return self.permission() or self.desk.question(self.db, self.call) or self.next_question()

    def next_question(self, lead=""):
        """What a booking still needs, or the offer. None if nothing is open or the identity questions are not done."""
        task = self.booking()
        stage, closed = self.desk.identity(self.db, self.call)
        _, offered, *_, booked = self.desk.booking_state(self.db, self.call)
        if not task or stage or closed or booked or offered or self.verified is None or self.verified != self.memory["active"]:
            return None
        wanted = memory_manager.wanted(task)
        if not wanted.get("department") and not wanted.get("doctor"):
            self.asking = True
            return self.desk.choose_department(self.db)
        return self.offer(lead)

    def new_day(self, task):
        """ "All right, Monday January 4." if this turn changed the day."""
        wanted = memory_manager.wanted(task).get("day")
        old = next((memory_manager.wanted(one).get("day") for subject in self.before["subjects"].values()
                    for one in subject["tasks"] if one["id"] == task["id"]), None)
        return self.pick(f"All right, {self.day_name(wanted)}. ", f"ठीक है, {self.day_name(wanted)}। ") if old and wanted not in (None, old) else ""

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
        if clinic and self.natural:
            return self.understood(clinic, memory_manager.wanted(task))
        if not clinic:
            return self.pick("I have your appointment request.", "मैंने अपॉइंटमेंट के लिए आपका अनुरोध समझ लिया है।")
        return self.pick(f"I have your request for {clinic[1]}.", f"{self.desk.hindi(clinic[1])} के लिए आपका अनुरोध मिला।")

    def understood(self, clinic, wanted):
        """The request as memory has it, so that the caller can correct it at once."""
        relation = planner.RELATION[self.language].get(self.relation())
        doctor = next((row for row in self.desk.catalogue(self.db) if row[0] == wanted.get("doctor")), None)
        day = self.day_name(wanted.get("day"))
        after = self.after_name(wanted.get("after_local")) or self.part_name(wanted.get("period"))
        if self.language == "hi-IN":
            what = ", ".join(filter(None, [relation and f"{relation} के लिए", self.desk.hindi(clinic[1]),
                                           doctor and doctor[4], day, after]))
            return f"ठीक है: {what}।"
        what = " ".join(filter(None, [clinic[1], doctor and f"with {doctor[2]}", relation and f"for {relation}",
                                      day and f"on {day}", after]))
        return f"All right, {what}."

    def day_name(self, day):
        if not day:
            return ""
        day = date.fromisoformat(day)
        return self.pick(f"{day:%A %B} {day.day}", f"{DAYS_HI[day.weekday()]}, {day.day} {MONTHS_HI[day.month - 1]}")

    def part_name(self, period):
        """Memory has one word for the afternoon and the evening."""
        return {"morning": self.pick("in the morning", "सुबह"),
                "afternoon": self.pick("in the afternoon or evening", "दोपहर या शाम को")}.get(period, "")

    def after_name(self, after):
        """ "after 5 PM" for 17:00, or "" for no wish."""
        if not after or after == "any":
            return ""
        hour, minute = map(int, after.split(":"))
        clock = f"{hour % 12 or 12}" + (f":{minute:02d}" if minute else "")
        part = "सुबह" if hour < 12 else "दोपहर" if hour < 16 else "शाम" if hour < 20 else "रात"
        return self.pick(f"after {clock} {'AM' if hour < 12 else 'PM'}", f"{part} {clock} बजे के बाद")

    def thanks(self, greeting):
        """The desk's thanks names the patient. The caller may be someone else."""
        name = greeting.removeprefix("Thank you, ").removesuffix(".")
        if not self.natural or self.relation() == "self" or name == greeting or not greeting.startswith("Thank you, "):
            return greeting
        return f"Thank you. I found {name}'s record."

    def identify(self, task):
        """No visit is booked for someone whose identity was not checked in this call."""
        self.desk.forget_patient(self.db, self.call)
        return self.progress(task) + " " + self.desk.begin(self.db, self.call, "book", self.turn.text)

    # -------------------------------------------------------------- the patient's permission, for a visit of a relative

    def permission(self):
        """None if this caller may book for the active person. Otherwise the question to ask, or the offer of staff."""
        if self.relation() == "self":
            return None
        state = self._proxies().get(self.memory["active"], {}).get("state")
        if state == "yes":
            return None
        if state in ("no", "unclear"):
            return self.not_permitted(state)
        return self.ask_permission(state or "asked")

    def _proxies(self):
        row = self.db.execute("SELECT proxy FROM call_runtime WHERE call_id=%s", (self.call,)).fetchone()
        return row and row[0] or {}

    def _keep(self, state):
        self.db.execute("UPDATE call_runtime SET proxy=proxy || %s WHERE call_id=%s", (
            Jsonb({self.memory["active"]: {"state": state, "order": self.order}}), self.call))

    def ask_permission(self, state="asked"):
        """No detail of the patient is taken or looked up before the answer."""
        self.desk.close_identity(self.db, self.call)
        self._keep(state)
        self.asking = True
        who = planner.RELATION[self.language][self.relation()]
        if state == "again":
            return self.pick(f"I need to be sure: has {who} given you permission to make this appointment? Please say yes or no.",
                             f"मुझे पक्का करना है: क्या {who} ने आपको यह अपॉइंटमेंट लेने की अनुमति दी है? कृपया हाँ या नहीं कहिए।")
        return self.pick(f"Do you have {who}'s permission to make this appointment?",
                         f"क्या {who} ने यह अपॉइंटमेंट लेने की अनुमति दी है?")

    def not_permitted(self, state):
        """Nothing is booked, and what was checked for the patient is let go. Staff can help."""
        self.desk.forget_patient(self.db, self.call)
        self.desk.close_identity(self.db, self.call)
        self._keep(state)
        self.asking = True
        who = planner.RELATION[self.language][self.relation()]
        return self.pick(f"I can book for {who} only with their permission. Would you like me to ask our staff to help?",
                         f"{who} की अनुमति के बिना मैं यह अपॉइंटमेंट नहीं ले सकती। क्या मैं हमारे स्टाफ से मदद के लिए कहूँ?")

    def permission_reply(self, words):
        """The reply to an answer about permission. None if this turn has no such answer, and the caller may go on."""
        task = self.booking()
        if not task or self.relation() == "self" or self.desk.booking_state(self.db, self.call)[5]:
            return None
        now = self._proxies().get(self.memory["active"], {})
        state, asked_last = now.get("state"), now.get("order") == self.order - 1
        text = self.turn.text
        if proxy.denied(text):
            return self.settle("no")
        if state in ("no", "unclear"):
            if proxy.says_so(text):
                return self.settle("yes", task)
            if asked_last and not self.changed():
                if self.desk.agreed(words):
                    return self.desk.handoff(self.db, self.call, "Caller requested staff")
                if proxy.answer(text) == "no":
                    return self.pick("All right. No appointment was made. How else can I help you?",
                                     "ठीक है। कोई अपॉइंटमेंट नहीं लिया गया है। मैं और क्या मदद कर सकती हूँ?")
            return None
        if state not in ("asked", "again"):
            return None
        said = proxy.answer(text)
        if not asked_last:  # something else was said since, so this yes or no may be to that
            return self.ask_permission(state) if said and not self.changed() else None
        if said == "yes":
            return self.settle("yes", task)
        if self.changed():  # "no wait, on Monday": the change is taken, and the question asked again
            return None
        if said == "no":
            return self.settle("no")
        if proxy.WHY.search(text.lower()):
            return self.pick("An appointment uses the patient's own details, so I ask whether they agreed. ",
                             "अपॉइंटमेंट में मरीज़ की अपनी जानकारी लगती है, इसलिए मैं उनकी अनुमति पूछती हूँ। ") + self.ask_permission(state)
        if answers := self.beside():
            return " ".join([*answers, self.ask_permission(state)])
        if text.rstrip().endswith("?") or planner.parts(text):
            return None  # a question that others answer. `finish` asks again behind it
        return self.ask_permission("again") if state == "asked" else self.settle("unclear")

    def settle(self, answer, task=None):
        """Record the caller's answer, and go on or offer staff."""
        if self._proxies().get(self.memory["active"], {}).get("state") != answer:
            self.desk.record(self.db, self.call, "proxy.answered", relation=self.relation(), answer=answer)
        if answer != "yes":
            return self.not_permitted(answer)
        self._keep("yes")
        if self.verified is not None and self.verified == self.memory["active"]:
            return self.work_on(task, None)
        if self.changed():
            return self.identify(task)
        return self.pick("Thank you. ", "धन्यवाद। ") + self.desk.begin(self.db, self.call, "book", self.turn.text)

    # -------------------------------------------------------------- offers

    def offer(self, lead="", echo=""):
        """Offer the first free time that fits memory. None if memory has too little, or nothing fits."""
        task = self.booking()
        if question := self.permission():
            return lead + question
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
            here = [row for row in self.desk.catalogue(self.db) if row[3] == clinic[3]]
            if self.natural and len(here) == 1:
                self.asking = True
                if any(self.previous.endswith(one) for one in _only(here[0])):
                    return lead + self.pick("Please name a doctor or a department.", "कृपया किसी डॉक्टर या विभाग का नाम बताइए।")
                return lead + _only(here[0])[self.language == "hi-IN"]
            return lead + self.pick(f"There is no other doctor in {clinic[1]}. You can name a doctor or another department.",
                                    f"{self.desk.hindi(clinic[1])} में कोई और डॉक्टर नहीं है। आप किसी डॉक्टर या दूसरे विभाग का नाम बता सकते हैं।")
        if self.natural:
            last = self.last_day()
            if day and last and date.fromisoformat(day) > last and last < self.desk.open_until(self.db):
                self.desk.drop_offer(self.db, self.call)
                self._day(order=self.order)
                self.asking = True
                last = self.day_name(last.isoformat())
                return lead + self.pick(f"I can book only up to two weeks ahead, until {last}. Which day would suit you?",
                                        f"मैं केवल दो हफ़्ते आगे तक, यानी {last} तक बुक कर सकती हूँ। आपको कौन सा दिन ठीक रहेगा?")
            now = self._day()
            if not day and not now.get("any") and not ANY_DAY.search(self.turn.text.lower()):
                if now.get("times", 0) < 2:
                    return self.ask_day(lead or echo)
                lead += self.pick("I will take the first free time. ", "मैं सबसे पहला खाली समय देखती हूँ। ")
        exact = True
        slots = self.free(wanted, day, period, after)
        if not slots and day and (last := self.desk.open_until(self.db)) and date.fromisoformat(day) > last:
            last = self.day_name(last.isoformat())
            return lead + self.pick(f"Appointments are open only until {last}. Which day would suit you?",
                                    f"अभी अपॉइंटमेंट केवल {last} तक खुले हैं। आपको कौन सा दिन ठीक रहेगा?")
        if not slots and self.natural and day:
            # Never left to the older path: it reads the words again, and knows weekdays only.
            lead += self.nothing_free(wanted, self.day_name(day), self.after_name(after) or self.part_name(period))
            slots = self.close_to(wanted, day, period, after)
            if not slots:
                self.desk.drop_offer(self.db, self.call)
                return lead + self.pick(" Which other day would suit you?", " आपको कौन सा दूसरा दिन ठीक रहेगा?")
            lead += self.pick(" The closest I can offer is this. ", " सबसे नज़दीकी समय यह है। ")
        if not slots and after != "any":
            exact, slots = False, self.free(wanted, day, period, "any")
        if not slots and self.refused_here(wanted):  # the waiting list of the older path could be for the refused doctor
            exact, slots = False, self.free(wanted, None, "any", "any")
            if not slots:  # the older path would offer the refused doctor again
                return lead + self.pick("I cannot find a free time with the other doctors. You can name a doctor or another department.",
                                        "बाकी डॉक्टरों के पास मुझे कोई खाली समय नहीं मिला। आप किसी डॉक्टर या दूसरे विभाग का नाम बता सकते हैं।")
        return self.offer_first(slots, lead or echo, exact)

    def nothing_free(self, wanted, day, part):
        """Only what was searched: one doctor, the doctors who were not refused, or the department."""
        clinic = self.desk.department(self.db, wanted)
        on, at = f"{day} {part}".strip(), f"{day} को {part}".strip()
        if wanted.get("doctor"):
            said = self.pick(f"{clinic[2]} has no free time on {on}.", f"{at} {clinic[4]} के पास कोई खाली समय नहीं है।")
        elif self.refused_here(wanted):
            said = self.pick(f"The other doctors have no free time on {on}.", f"{at} बाकी डॉक्टरों के पास कोई खाली समय नहीं है।")
        else:
            said = self.pick(f"There is no free time in {clinic[1]} on {on}.",
                             f"{at} {self.desk.hindi(clinic[1])} में कोई खाली समय नहीं है।")
        return said

    def close_to(self, wanted, day, period, after):
        """The nearest free times: on that day before the wished hour or in its other half, else as wished on a later day,
        else at any time on a later day. Never on an earlier day."""
        if period == "morning" and after == "any" and (found := self.free(wanted, day, "any", "any")):
            return found
        wished, last = after, self.last_day()
        if period == "afternoon" and after == "any":
            after = "12:00"
        for hour in range(int(after[:2]) - (after.endswith(":00")), 7, -1) if after != "any" else ():
            if found := [slot for slot in self.free(wanted, day, "any", f"{hour:02d}:00") if slot["starts"] < f"{day}T{after}"]:
                while later := [slot for slot in self.free(wanted, day, "any", (
                        datetime.fromisoformat(found[-1]["starts"]) + timedelta(minutes=1)).strftime("%H:%M"))
                                if slot["starts"] < f"{day}T{after}"]:
                    found = later
                return found[::-1]
        later = [(date.fromisoformat(day) + timedelta(days=ahead)).isoformat()
                 for ahead in range(1, min((last - date.fromisoformat(day)).days, 30) + 1)] if last else []
        for part, hour in dict.fromkeys(((period, wished), ("any", "any"))):
            for one in later:
                if found := self.free(wanted, one, part, hour):
                    return found
        return []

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
            if self.natural:
                self._day(any=True)  # a time was heard, so the next one needs no day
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

    def over_the_greeting(self):
        """Words heard over the greeting that ask for nothing: most likely a television or other people. The safety
        screen has passed them. The question is asked again at once, without a second model request or an apology."""
        return (self.turn.interrupted and not answer.asks(self.turn.text) and len(self.turn.text.split()) <= 12
                and not re.search(r"\b(?:i|i'm|we|my|me|need|want|help|book|doctor|staff|please|hindi|english|appointment|mujhe|mera|meri|chahiye)\b|"
                                  r"मुझे|मेर|हम|मैं|चाहिए|डॉक्टर|मदद|बात", self.turn.text, re.I)
                and not self.db.execute("SELECT 1 FROM turns WHERE call_id=%s AND turn_id<>%s AND NOT reply=ANY(%s) LIMIT 1",
                                            (self.call, self.turn.turn_id, [self.desk.HOW_CAN_I_HELP, *planner.OTHER_WORDS[self.desk.HOW_CAN_I_HELP]])).fetchone())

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
        text, known, asked = self.turn.text, self.subjects(raw) or planner.also(self.turn.text), planner.parts(self.turn.text)
        known = planner.answering(known, text) if self.natural else known
        if self.natural and question in ("start", "offer") and (first := self.desk.unfinished(self.db, self.turn)):
            if both := self.subjects(f"{first} {raw}"):  # "I want to ... make a complaint"
                known, asked, raw = both, [], f"{first} {raw}"
        if self.natural and (not known or known == ["documents"]) and (
                same := self.desk.same_subject(self.db, self.call, raw, question == "start")):
            known, asked = same, []
        if self.natural and known and not self.unread(asked, known):
            plan = planner.Plan("none", tuple(known))
        elif len(known) == 1 and len(asked) < 2:
            plan = planner.Plan("none", tuple(known))
        elif not known and planner.SEX.fullmatch(self.turn.text.lower().strip(" .,?!")):
            plan = planner.Plan("none")
        elif not known and (plain := planner.heard(question, self.turn.text)):
            plan = planner.Plan(plain)
        elif self.natural and question == "start" and not known and self.over_the_greeting():
            return self.desk.HOW_CAN_I_HELP
        else:
            asking = bool(asked) or self.turn.text.rstrip().endswith("?")
            plan, proposals = self.hosted(question, answer.asks(self.turn.text), previous)
            if proposals and (reply := self.take_up(proposals, offered)):
                return reply
            if plan == planner.Plan("none") and answer.asks(self.turn.text):
                # A question that no subject answers: the caller hears that it is not known, and what the desk can do.
                asked, plan = asked or [self.turn.text], planner.Plan("help" if question == "start" else "none")
            if plan is None and (plan := self.plan(question, asking)) and self.natural and plan.topics:
                likely = planner.answering(self.desk.likely(self.db, self.language, raw, plan.topics), text)
                plan = planner.Plan("help" if not likely and question == "start" and plan.meaning == "none" else plan.meaning, likely)
                asked = asked or ([] if likely else [text])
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
        guide_question = self.natural and question == "phone" and (bool(topics) or answer.asks(text))
        if guide_question and self.desk.asked_before(self.db, self.call):
            # Two questions about the hospital instead of a number: the caller wants answers, not a visit. The desk stops asking.
            self.desk.close_identity(self.db, self.call)
            self.desk.note(topics=topics, mode="public", author="guide", plan=[meaning, question], outcomes=outcomes)
            return " ".join([*(answers or [response_builder.PLAIN[self.language]]), self.pick(
                "I have put the booking aside. Say book an appointment when you want to go on.",
                "मैंने बुकिंग अभी रोक दी है। जब आगे बढ़ना हो, तो कहिए अपॉइंटमेंट बुक करना है।")])
        if guide_question:
            self.desk.note(guide_question=True)
        again = self.desk.last_plan(self.db, self.call) == [meaning, question]
        line, tail, mode = self.move(meaning, supported, question, offered, previous, again, bool(answers))
        if meaning not in ("none", "unclear"):
            outcomes[meaning] = "asked_back" if tail else "answered"
        elif not answers:
            outcomes["turn"] = "asked_back"
        self.desk.note(topics=topics or [meaning], mode=mode, author="guide" if answers else "backend",
                       plan=[meaning, question], outcomes=outcomes, **({"recovery": "unavailable"} if failed else {}))
        return " ".join(filter(None, [*answers, line, tail]))

    def hosted(self, question, asking, previous):
        """(plan, proposals) from the hosted model, or (None, []) when it is off, not allowed here or gave
        nothing that can be trusted. Then this turn goes on exactly as without it."""
        nothing = None, []
        if question not in ("start", "offer") or self.permission_open() or not self.desk.hosted_ready():
            return nothing
        words = self.desk.without_names(self.db, self.turn.text, previous)
        if not words:
            return nothing
        catalogue = self.desk.catalogue(self.db)
        today = self.at.astimezone(orchestrator.ZoneInfo("Asia/Kolkata")).date()
        try:
            if asking:
                value = self.desk.hosted(self.db, self.call, "answer", answer.prompt(question), words, answer.schema(question))
                found = answer.read(value, question), []
            else:
                value = self.desk.hosted(self.db, self.call, "interpret", interpret.prompt(question, catalogue, today), words,
                                         interpret.schema(question))
                plan, proposals = interpret.read(value, question, words, catalogue, today)
                if not [p for p in proposals if p["kind"] != "start"] and (question == "offer" or plan.meaning != "none"):
                    proposals = []  # nothing new about the visit: "let me check with my wife" is no request
                    plan = plan if plan.meaning != "none" else None
                found = plan, proposals
        except (ValueError, KeyError, TypeError) as exc:  # refused, late, out of allowance, or not an answer
            self.desk.note(hosted=getattr(exc, "code", "refused"))
            return nothing
        self.desk.note(hosted="answer" if asking else "interpret")
        return found

    def take_up(self, proposals, offered):
        """The booking goes on with what the hosted model read. The caller hears it back before any yes can count."""
        kinds = {p["kind"] for p in proposals}
        if "subject" in kinds and (self.verified or self.desk.booking_state(self.db, self.call)[0]):
            return None  # somebody else's visit, in the middle of one: the caller must say that in plain words
        if not self.booking() and self.desk.booking_state(self.db, self.call)[5]:
            return None
        self.memory, effects = memory_manager.merge({**self.memory, "turn": self.order - 1}, self.order, proposals)
        self.effects = [*self.effects, *effects]
        self.said = self.said - {"unsettle", "detour"} | kinds
        memory_manager.save(self.db, self.call, self.memory)
        if any(e["kind"] == "offer.invalidate" for e in effects):
            self.desk.drop_offer(self.db, self.call)
            offered = None
        task = self.booking()
        return self.work_on(task, offered) if task else None

    def plan(self, question, asking):
        context = context_builder.build(self.db, self.call, self.memory, recovery.load(self.db, self.call), self.language)
        return self.desk.plan(self.db, self.turn, question, asking, context)

    def unread(self, asked, known):
        """The questions of this turn that no known subject covers."""
        left = [part for part in asked if not self.subjects(part) and not (self.natural and set(planner.also(part)) & set(known))]
        if not self.natural or not known:
            return left
        if len(known) == 1 and wordings.pages(self.turn.text) == known:
            return []  # the whole sentence is one question
        pieces = [piece for piece in planner.SPLIT.split(self.turn.text.lower()) if piece]
        if len(known) == 1 and len(pieces) > 1 and not any(self.subjects(piece) for piece in pieces):
            return []  # one question with an "and" in it: only the whole sentence names its subject
        return [part for part in left if not planner.same_thing(part)]

    def missing(self, meaning, asked, known, topics):
        """What was asked and nothing here can answer. Said once, in the caller's own words where they are plain."""
        unread = self.unread(asked, known)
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
        if meaning == "correct" and supported and question in planner.CONFIRM:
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
        if question := self.permission():
            self.desk.drop_offer(self.db, self.call)  # the yes to come is about the permission, not about this time
            return question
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
        if reply and not self.asking and not self.desk.with_staff(self.db, self.call):
            if self.permission_open():
                reply = f"{reply} {self.ask_permission(self._proxies()[self.memory['active']]['state'])}"
            elif self.natural and self.booking() and (hollow := self.hollow(reply)) is not None:
                self.language = self.db.execute("SELECT language FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
                again = self.had and hollow == CLEARED and [
                    slot for slot in self.free({"doctor": self.had[0]}, self.had[1][:10], "any", self.had[1][11:]) if slot["starts"] == self.had[1]]
                if question := again and self.offer_first(again) or self.next_question():  # an open booking always goes on with what it still needs
                    reply = f"{reply.removesuffix(hollow).strip()} {question}".strip()
            elif self.restarted and not reply.endswith(self.desk.NUMBER_ENDS):
                reply = f"{reply} {self.desk.question(self.db, self.call)}"
        return planner.vary(reply, previous, self.language)


    def hollow(self, reply):
        """The part of this reply to put the next question of the booking in place of. None if the reply can stand alone."""
        if ending := next((one for one in HOLLOW if reply.endswith(one)), None):
            return ending
        asked = self._day().get("order") == self.order - 1  # the question about the day was not answered
        return "" if asked and not reply.rstrip().endswith("?") else None

    def permission_open(self):
        """Was the question about permission the last thing asked, and has something else just been answered instead?"""
        now = self._proxies().get(self.memory["active"], {})
        if self.relation() == "self" or not self.booking() or (now.get("state"), now.get("order")) not in (
                ("asked", self.order - 1), ("again", self.order - 1)):
            return False
        self.language = self.db.execute("SELECT language FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
        return True


# Replies that ask nothing. While a booking is open they would lose it.
CLEARED = "I have cleared that offer. Please ask for a new time before confirming."
HOLLOW = (CLEARED, "Would you like to go back to your request?", "How can I help you today?", *planner.OTHER_WORDS["How can I help you today?"])


def _meant(row):
    return (f"Did you mean {row[2]}?", f"क्या आप {row[4] or row[2]} कह रहे हैं?")


def _only(row):
    return (f"{row[2]} is the only doctor in {row[1]}. Shall I look for a time there, or would you like another department?",
            f"इस विभाग में केवल {row[4] or row[2]} हैं। क्या मैं उनका समय देखूँ, या आपको कोई और विभाग चाहिए?")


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


def _natural(turn, before, proposals):
    """What a turn means beyond its single wishes, for calls with natural replies."""
    from reception import extract
    kinds = {p["kind"] for p in proposals}
    if kinds & {"start", "prefer", "forget", "subject"}:
        # The question beside a request is answered in the same reply (`EventTurn.beside`), so nothing is left waiting for it.
        proposals = [p for p in proposals if p["kind"] != "detour"]
    if (not any(p.get("key") == "after_local" for p in proposals) and "withdraw" not in kinds
            and (hour := extract.exact_hour(turn.text))):
        proposals = [*(p for p in proposals if p["kind"] != "unsettle"), {"kind": "prefer", "key": "after_local", "value": hour}]
    subject = before["subjects"][before["active"]]
    task = next((t for t in reversed(subject["tasks"]) if t["status"] in ("pending", "suspended") and t["goal"] == "book"), None)
    if not task:
        return proposals
    wanted, named = memory_manager.wanted(task), {p["key"]: p.get("value") for p in proposals if p["kind"] in ("prefer", "forget")}
    late = lambda clock: bool(clock) and clock != "any" and clock >= "12:00"
    if named.get("period") == "morning" and "after_local" not in named and late(wanted.get("after_local")):
        proposals = [*proposals, {"kind": "forget", "key": "after_local"}]
    if late(named.get("after_local")) and "period" not in named and wanted.get("period") == "morning":
        proposals = [*proposals, {"kind": "forget", "key": "period"}]
    moved = [p["relation"] for p in proposals if p["kind"] == "subject"]
    has_own = any(t["goal"] == "book" and t["preferences"] and t["status"] not in memory_manager.FINISHED
                  for other in before["subjects"].values() if moved and other["relation"] == moved[-1] for t in other["tasks"])
    if moved and moved[-1] != subject["relation"] and not has_own and extract.denies(turn.text, subject["relation"]):
        # "For my father, not my mother": it was his request all along, with everything wished for it.
        if not any(p["kind"] == "start" for p in proposals):
            proposals = [*proposals, {"kind": "start", "goal": "book"}]
        proposals = [*proposals, *({"kind": "prefer", "key": key, "value": value} for key, value in wanted.items() if key not in named)]
    return proposals


def listen(db, turn, language, at, desk, own_answer):
    """Hook A: read the turn's words into memory before anything answers them. None if this is not an event call.

    `own_answer()`: whether the words are a number, date, code, name or yes for the open identity question. They are not read,
    because a birth date is not a day for a visit."""
    engine, natural = event_call.pinned(db, turn.call_id)
    if engine != "event":
        return None
    from reception import extract
    if len(turn.text) <= orchestrator.MAX_WORDS_READ and (text := extract.split_run_on(turn.text)) != turn.text:
        turn = turn.model_copy(update={"text": text})  # for the reading only: the safety screen and the record have the original
    said_last = db.execute("SELECT reply FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (turn.call_id,)).fetchone()
    said_last = said_last and said_last[0] or ""
    if natural and len(turn.text) <= orchestrator.MAX_WORDS_READ:
        text = extract.titled(db, turn.text)
        if said_last.endswith("?") and not turn.interrupted and (desk.agreed(turn.text.lower().strip(" .,!।"))):
            # A yes to a doctor whom the desk named is that name. It chooses whom to look for, and books nothing.
            text = next((row[2] for row in desk.catalogue(db) if said_last.endswith((*_meant(row), *_only(row)))), text)
        if text != turn.text:
            turn = turn.model_copy(update={"text": text})
    runtime = recovery.load(db, turn.call_id)
    before = memory_manager.load(db, turn.call_id)
    known = runtime["turns"].get(str(turn.turn_id))
    order = known["order"] if known else len(runtime["turns"]) + 1
    own_answer = own_answer()
    proposals = [] if own_answer else orchestrator.read(db, turn.text, language, at, before)
    if natural and not own_answer and planner.WISH.search(turn.text):
        # "A female doctor on Monday": the Monday holds. Said alone, it leaves the offer unsettled, so a yes hears it again.
        rest = orchestrator.read(db, planner.WISH.sub("", turn.text), language, at, before)
        proposals = rest if any(p["kind"] == "prefer" for p in rest) else proposals
    asked, owners = (None, []) if own_answer else desk.record_of(turn.text)
    if owners == ["them"]:  # the relative of this turn or this call
        named = [p["relation"] for p in proposals if p["kind"] == "subject"] or [
            subject["relation"] for subject in before["subjects"].values()]
        owners = [relation for relation in named if relation != "self"] or ["relative"]
    if len(owners) == 1:  # "my mother's report": her details are needed first, and are kept as hers
        proposals = [{"kind": "subject", "relation": owners[0]}, *(p for p in proposals if p["kind"] not in ("subject", "reference"))]
    proposals = _with_doctor(db, turn, desk, before, proposals, at.astimezone(orchestrator.ZoneInfo("Asia/Kolkata")).date())
    if natural:
        proposals = _natural(turn, before, proposals)
    if desk.identity(db, turn.call_id)[0] in ("dob", "new_dob", "confirm_dob") and extract.birthday_like(turn.text):
        proposals = [p for p in proposals if p.get("key") != "day"]
    if natural and answer.asks(turn.text) and (service := set(wordings.better(turn.text, desk.mentions(turn.text))) & desk.SERVICES):
        kinds = {p["kind"] for p in proposals}
        if "prefer" not in kinds and (service == {"online_consultation"} or not BOOKS.search(turn.text)):
            proposals = [p for p in proposals if p["kind"] not in ("start", "reference")]  # a question about the hospital starts no visit
    elif natural and "records_copy" in wordings.better(turn.text, desk.mentions(turn.text)):
        proposals = [p for p in proposals if p["kind"] != "reference"]  # "उसके लिए" is the copy, not a person
    memory, effects = memory_manager.merge(before, order, proposals)
    if len(owners) > 1:
        effects = [*effects, {"kind": "clarify", "options": owners}]
    memory_manager.save(db, turn.call_id, memory)
    if any(p["kind"] == "subject" and p["relation"] == "relative" for p in proposals):
        # Memory has one "relative", which can be any of them: an answer for one does not hold for the next.
        db.execute("UPDATE call_runtime SET proxy=proxy - %s WHERE call_id=%s AND proxy->%s->>'state'='yes'",
                   (memory["active"], turn.call_id, memory["active"]))
    heard = EventTurn(db, turn, desk, language, at, natural, order, before, memory, effects,
                      frozenset(p["kind"] for p in proposals), previous=said_last)
    if (held := desk.booking_state(db, turn.call_id))[1]:
        heard.had = (held[4], _minute(held[1]))
    if natural and heard.booking() and not own_answer and ANY_DAY.search(turn.text.lower()):
        heard._day(any=True)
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
