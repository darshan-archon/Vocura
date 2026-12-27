"""Whole-turn constraints on the receptionist. Never bypass safety, create a
workflow or grant permission. Use current public sources and existing policy.
"""
import re

import desk_dialogue as desk
import dialogue_state as state
import dialogue_tools as tools
import visit_focus
from speech_rules import surface


FIELDS = (
    ("phone", re.compile(r"\b(?:phone|mobile|number)\b|फ़?ोन|मोबाइल|नंबर|नम्बर")),
    ("dob", re.compile(r"\b(?:dob|date of birth)\b|जन्मतिथि")),
    ("code", re.compile(r"\b(?:otp|code)\b|कोड")),
    ("name", re.compile(r"\b(?:name|naam)\b|नाम")),
)
# The negation belongs to starting a booking, not to an existing visit.
# No other clauses, medical words, times, cancellations or changes are consumed.
INFO_ONLY = re.compile(
    r"(?:(?:wait|actually|sorry|ek minute|एक मिनट|अभी|abhi|please) )*"
    r"(?:(?:no|not an?|don't book|i don't want (?:an? )?) (?:appointment|booking)|"
    r"(?:appointment|booking|अपॉइंटमेंट|बुकिंग) (?:nahi|nhi|nahin|नहीं)(?: chahiye| karni| चाहिए| करनी)?)"
    r"(?: (?:i want|i need|mujhe|मुझे|just|only|sirf|केवल|सिर्फ|the|to know|tell me|please))* "
    r"(?P<topic>(?:(?:opd|outpatient|visiting|hospital|clinic|pharmacy|canteen|ओपीडी|फार्मेसी) )?"
    r"(?:opening )?(?:timings?|hours|times?|समय|टाइमिंग))"
    r"(?: (?:batao|bataiye|bata do|chahiye|बताओ|बताइए|चाहिए|please))?")
HOURS_QUERY = re.compile(
    r"(?:are you|is (?:the )?(?:opd|clinic|outpatient department)|do you|does (?:the )?(?:opd|clinic)) "
    r"(?:stay |remain )?open(?: on)? (?:mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|weekends?)")
PUBLIC_SCOPE = {"visiting": "visiting_hours", "pharmacy": "pharmacy", "फार्मेसी": "pharmacy", "canteen": "canteen"}


ROSTER = re.compile(
    r"(?:(?:can|could|may) (?:i|we) (?:still )?(?:see|know|check)|(?:can you )?(?:tell|show) me)? ?"
    r"(?:who(?:'s| is)|which doctors? (?:is|are)) (?:on duty|working|available)(?: today| now)?"
    r"|(?:aaj |आज )?(?:kaun|कौन) (?:duty par hai|ड्यूटी पर है)")
SEPARATOR = re.compile(r"[.,?!;।]+|\b(?:but|and|aur|lekin)\b| और | लेकिन ", re.I)


def refused_request(text):
    """A declining clause plus a separate complete, public question. Never
    strip an unrecognized clause, even one word, before the safety screens."""
    parts = [part for piece in SEPARATOR.split(text) if (part := surface(piece))]
    if len(parts) != 2 or not desk.DECLINE.fullmatch(parts[0]):
        return None
    if ROSTER.fullmatch(parts[1]):
        return "roster"
    if desk.WHY.fullmatch(parts[1]):
        return "why"
    return None


def declined_topics(text):
    """Only after independent screening. Split before normalizing punctuation.
    The contact clause must stand on its own, as must every requested fact."""
    for separator in SEPARATOR.finditer(text):
        refusal = visit_focus.clean(text[:separator.start()])
        refusal = re.sub(r"^i'd (?:rather not|prefer not to) ", "i would rather not ", refusal)
        if desk.DECLINE.fullmatch(refusal) and not re.search(r"\b(?:otp|name|birth|dob|code)\b|नाम|जन्म", refusal):
            if topics := visit_focus.subjects(text[separator.end():]):
                return topics
    return ()


# Questions about third-party promises must not start a personal bill lookup.
COVERAGE = re.compile(
    r"(?:.*\b(?:insurer|insurance|claim|coverage|policy|cashless|covered|cover)\b.*"
    r"\b(?:guarantee[d]?|guaranteeing|promise|definitely|full bill|whole bill|in full|100 percent)\b.*|"
    r".*\b(?:guarantee|promise|definitely)\b.*\b(?:cover|coverage|pay|reimburse)\b.*|"
    r".*(?:बीमा|इंश्योरेंस).*(?:गारंटी|पूरा बिल|पूरा खर्च).*?)")


def answer(db, turn, language, previous, offered):
    raw = surface(turn.text)
    if COVERAGE.fullmatch(raw) and state.snapshot().get("screen") in ("other", "book"):
        state.aside("insurance", mode="aside")
        state.record(exact_policy=True, scope="public_only", suspended=True)
        return ("मैं बीमा कवरेज की गारंटी नहीं दे सकती। कृपया अपनी बीमा कंपनी से पुष्टि करें।"
                if language == "hi-IN" else
                "I can't guarantee what your insurance will cover. Please confirm that with your insurer.")
    why = desk.WHY.fullmatch(visit_focus.clean(raw))
    info = INFO_ONLY.fullmatch(raw)
    hours = HOURS_QUERY.fullmatch(raw)
    refusal = refused_request(turn.text)
    ctx = desk.context(db, turn.call_id, previous, language, offered)
    import office_language
    frame = office_language.parse(raw)
    if frame and state.snapshot().get("screen") in ("other", "book"):
        if frame.kind in {"withhold","withhold_hours"} and ctx.field in {"","done","phone","confirm_phone"}:
            if ctx.active and ctx.field in {"phone","confirm_phone"}:
                desk.stop_draft(db,turn.call_id,ctx,declined=True)
            state.aside("decline",mode="reset")
            state.record(withheld=True, scope="public_only", exact_policy=True, draft_ended=ctx.active)
            if frame.kind=="withhold_hours":
                import dialogue_tools
                return desk.say("decline")+" "+" ".join(dialogue_tools.read(db,turn,language,[frame.topic]))
            return desk.say("decline","public")
        if frame.kind == "stop":
            desk.stop_draft(db, turn.call_id, ctx, declined=True)
            state.aside("decline", mode="reset")
            state.record(suspended=False, exact_policy=True, draft_ended=ctx.active)
            return desk.say("decline", "public")
    if not (why or info or refusal or hours):
        if state.snapshot().get("screen") not in (None, "other", "book"):
            return None
        if ctx.field == "phone" and ctx.purpose == "book" and visit_focus.ends_draft(raw):
            import steps
            desk.stop_draft(db, turn.call_id, ctx)
            state.aside("abandon", mode="reset")
            state.record(draft_ended=True, suspended=False, exact_policy=True, orchestrator="withdraw")
            return steps.LEAD["stop"][language == "hi-IN"]
        if ctx.field == "phone" and ctx.purpose == "book" and (move := visit_focus.contact(turn.text)):
            import steps
            state.aside(move, mode="pause" if move == "wait" else "aside")
            state.record(exact_policy=True, orchestrator="communication")
            if move == "type":
                return desk.say("type" if ctx.web else "voice")
            if move in {"wait", "new_patient"}:
                return steps.LEAD[move][language == "hi-IN"]
            return steps.UNKNOWN["phone"][language == "hi-IN"]
        topics = declined_topics(turn.text)
        if topics and not offered and ctx.field in {"", "done", "phone", "confirm_phone"}:
            if ctx.active:
                desk.stop_draft(db, turn.call_id, ctx, declined=True)
            state.record(withheld=True)
            return desk.say("decline") + " " + visit_focus.guide(db, turn, language, topics, declined=True)
        return visit_focus.resolve(db, turn, language, ctx, offered)
    if turn.bilingual and not turn.typed:
        target = desk.language_for_aside(raw, language)
        if target != language:
            language = target
            db.execute("UPDATE calls SET language=%s WHERE id=%s", (language, turn.call_id))
    if refusal:
        if ctx.active and ctx.field in {"phone", "confirm_phone"}:
            desk.stop_draft(db, turn.call_id, ctx, declined=True)
        state.aside("decline", mode="aside")
        state.record(scope="public_only", withheld=True, suspended=bool(ctx.active or offered), exact_policy=True)
        if refusal == "why":
            return desk.say("decline", desk.reason(ctx), "alternative")
        # A directory or a free appointment is not evidence of a live duty roster.
        if language == "hi-IN":
            return "ठीक है, नंबर नहीं चाहिए। मैं ड्यूटी की पुष्टि नहीं कर सकती। किस विभाग के डॉक्टरों का समय देखूँ?"
        return "That's okay. I can't verify who's on duty right now. Which department's appointment times should I check?"
    if info or hours:
        key = PUBLIC_SCOPE.get(info["topic"].split()[0], "opd_hours") if info else "opd_hours"
        if hours:
            return visit_focus.guide(db, turn, language, (key,), day=raw.split()[-1])
        state.aside(key, mode="public", author="guide")
        state.record(suspended=bool(ctx.active or offered), scope="public_only")
        return " ".join(tools.read(db, turn, language, [key]))

    # Explicit referents win. A bare "it" with no open detail belongs to
    # the general dialogue planner, not a fabricated verification step.
    explicit = next((field for field, pattern in FIELDS if pattern.search(raw)), None)
    if explicit is None and not ctx.active:
        return None
    reason = explicit or desk.reason(ctx)
    if reason == "name" and ctx.field not in {"name", "confirm_name", "new_dob"}:
        return None
    if reason == "phone" and ctx.purpose not in ("book", "declined_book"):
        reason = "lookup"
    state.aside("why", mode="aside")
    state.record(exact_policy=True, explained_field=reason, suspended=ctx.suspended)
    followup = "alternative" if ctx.declined or ctx.suspended else "ask" if ctx.active else "anonymous"
    return desk.say(reason, followup)


def protect_refusal(db, turn, reply, language):
    """Carry a withheld contact across public asides. Starting another task
    isn't permission to ask for the same data. Keep the draft resumable."""
    import hospital_desk
    import steps
    if not reply:
        return reply
    recent = state.recent(db, turn.call_id)
    if not next((row["withheld"] for row in recent if "withheld" in row), False):
        return reply
    if recent and recent[0].get("expects") == "allow_verification" and steps.only_agrees(turn.text) and not turn.interrupted:
        state.record(withheld=False)
        return reply
    # Only an explicit response to this question can re-open verification.
    # Keep its wording intact across rendering and replay.
    if reply.endswith(desk.LINES["ask"]) and state.snapshot().get("mode") == "permission":
        state.record(withheld=True, expects="allow_verification", exact_policy=True)
        return reply
    if hospital_desk.ASK_PHONE not in reply and not reply.endswith(hospital_desk.REASK["phone"]):
        return reply
    state.aside("permission", mode="permission")
    state.record(withheld=True, suspended=True, expects="allow_verification", exact_policy=True)
    return desk.say("limit", "ask")


def general(db, turn, language, previous, offered):
    """Optional, exact public concept. Never entered from rehearsal or a tool."""
    import general_answers as public
    import hospital_link
    import model_gate
    import model_memory
    import public_route
    from control import gate

    context = public_route.current.get()
    testing = type(public.simulation) is public.Simulation
    from control import decision as authority
    chosen=authority.current.get()
    brief=chosen.brief if chosen and context and not testing else None
    import workflow_dialogue
    session=bool(brief and brief.stage)
    inquiry=isinstance(brief,workflow_dialogue.Inquiry)
    if session and (not workflow_dialogue.enabled() or chosen.stage!=brief.stage or chosen.origin!="workflow_help"):
        return None
    if brief and not brief.safe():
        return None
    prior_id=None
    if brief and brief.version:
        heard=turn.heard
        if not heard or heard.phase!="completed" or not heard.after_playout:
            return None
        row=db.execute("""SELECT turn_id,dialogue->>'playback',dialogue->>'media_epoch',dialogue->>'public_greeting' FROM turns
                           WHERE call_id=%s ORDER BY at DESC LIMIT 1""",
                       (turn.call_id,)).fetchone()
        if not row or row[0]!=heard.turn_id or session and (
                row[1] in ("interrupted","substituted","suppressed") or row[2]!=str(turn.owner_epoch)):
            return None
        prior_id=heard.turn_id
    if (not (context or testing) or (previous and not prior_id) or offered or turn.typed or turn.late
            or turn.interrupted or (turn.heard and not prior_id) or turn.displayed_turn or not turn.owner_epoch
            or hospital_link.rehearsing.get() or not gate.enforcing.get()
            or model_memory.ready.get() is None or turn.text != gate.own_words.get()):
        return None
    provider = public.simulation if testing else context[0]
    identity = (turn.call_id, turn.owner_epoch, turn.turn_id)
    meta = state.snapshot()
    import model_router as router
    route = (router.PublicTask(brief.concept,language,router.Task(brief.concept.split(".")[1]))
             if brief else router.classify(turn.text, language))
    query=public_route.CLEAN
    if brief:
        query=public_route.PUBLIC_CHAIN
        identity=(turn.call_id,turn.owner_epoch,brief.version,turn.turn_id)
    if session:
        query=public_route.WORKFLOW
        identity=(turn.call_id,turn.owner_epoch,brief.stage,chosen.revision,brief.version,prior_id,turn.turn_id)
        # The last dispatch may predate local-only turns. Advance only a
        # committed fence. An uncommitted in-flight dispatch cannot be replaced.
        last=db.execute("""SELECT d.turn_id FROM public_dispatches d JOIN turns t
            ON t.call_id=d.call_id AND t.turn_id=d.turn_id WHERE d.call_id=%s""",(turn.call_id,)).fetchone()
        prior_id=last[0] if last else None
    if not route or (testing and route.task != router.Task.DEFINITION):
        return None
    policy = "definitions" if testing else provider.config.policy
    sources=brief.routes(language) if brief else [route]
    if not db.execute(query, identity).fetchone() or not all(item.verified(db) for item in sources):
        return None
    if session:
        identity=(*identity[:3],chosen.dispatch_revision,*identity[4:])
    # Fresh screens are compulsory even on a local capacity failure. Local
    # generation has priority under fallback policy. An already-open circuit
    # or saturated local pool needs no speculative extra dispatch.
    prior = any(purpose == "general" for purpose, _ in model_memory.ready.get())
    local = not prior and model_gate.BREAKER.state() == "closed" and model_gate.PLACES.used < model_gate.PLACES.size
    decision = router.ModelRouter.route(router.Request(
        task=route.task, language=language, privacy="public",
        screened=(meta.get("screen") == "other" and not meta.get("unchecked")
                  and not meta.get("screen_error") and not meta.get("second_look")),
        context="none", current=testing or not context[2].is_set(), verified=True,
        seconds=model_gate.remaining() or 0, enabled=True, capacity=True,
        policy=policy, local_available=local))
    state.record(route_reason=decision.reason,provider_eligible=decision.provider=="groq")
    if decision.provider == "stop":
        return ""
    if decision.provider == "local" and route.pin:
        # We already verified the source and resolved the attribute. Sending
        # this to a generic planner could replace clinic hours with OPD hours.
        topic = route.concept.split(".")[0]
        state.aside(topic,mode="public",author="backend")
        state.record(scope="public_only",exact_policy=True,public_task=route.task.value,
                     sources=[dict(doc_id=route.pin[0],version=route.pin[1],fact_key=topic,language=language)])
        return route.pin[2]
    if decision.provider != "groq":
        return None
    if inquiry and brief.previous=="type" and workflow_dialogue.closed_process(turn.text,chosen) and "type" in brief.signals:
        state.aside("type",mode="aside",author="backend")
        state.record(support_move="type",scope="process_help",exact_policy=True,composition="local_source",expects="open")
        return ("‘या यहाँ लिखें’ में टाइप करें, फिर ‘भेजें’ दबाएँ।" if language=="hi-IN"
                else "Yes. Use the ‘Or type here’ box on your call screen, then press Send.")

    def ask():
        budget = model_gate.allowance.get()
        time_left = model_gate.remaining()
        if budget is None or time_left is None or time_left < .1:
            raise model_gate.Busy("No public answer budget")
        budget.reserve_general(hosted_public=bool(brief and not testing and time_left >= .65
                                                  and model_gate.job.get() is None))
        seconds = min(time_left, route.deadline)
        if testing:
            return provider.ask(route.concept, language, seconds)
        return public_route.dispatch(route, identity, min(seconds, provider.config.seconds),brief)

    source = "simulation" if testing else "groq"
    name = provider.model if testing else provider.config.model
    try:
        result = model_memory.ask(db, "general", route.concept, ask, [source, name, language,repr(brief)])
    except model_memory.NeedModel as need:
        # An initial greeting has a playout receipt but no dispatch row.
        # Use the first-send INSERT fence. Conflicts still fail closed.
        greeting=brief and brief.version==1 and not session and row[3]=="true"
        need.previous_public=None if greeting else prior_id
        raise
    except model_gate.Busy:
        result = None
    # NeedModel re-entry checks all exclusions a second time under the lock.
    obsolete = not testing and (context[2].is_set() or result and result.status == "obsolete")
    if inquiry:
        if obsolete:
            return ""
        state.record(provider_trace=dict(model=name,simulated=provider.simulated,selected=True,
                     status=result.status if result else "budget",http=result.http if result else 0,
                     validated=bool(result and result.status=="answer"),tokens=result.tokens if result else None,
                     completion_tokens=result.completion_tokens if result else None))
        state.record(general_result=result.status if result else "budget",provider=source)
        return workflow_dialogue.reply(brief,result,language)
    if session:
        state.record(support_move="guide")
    _, approved = router.context(route.concept, language)
    ok = not obsolete and result and result.status == "answer" and (bool(brief) or result.text in approved)
    if brief and not obsolete:
        state.record(public_brief=brief.concept,public_extra=brief.extra,public_move=brief.move,
                     composition="groq" if ok else "local_source")
    # Keep the local topic and dialogue mode identical to an ordinary guide
    # answer. The next turn may refer to "it" and may switch languages.
    topic = route.concept.split(".")[0]
    state.aside(*(item.concept.split(".")[0] for item in sources),
                mode="public" if route.pin else "aside", author=source if ok else "backend")
    if route.pin:
        state.record(scope="public_only", public_task=route.task.value,
                     sources=[dict(doc_id=item.pin[0],version=item.pin[1],fact_key=item.concept.split(".")[0],
                                   language=language) for item in sources])
    if not testing:
        state.record(provider_trace=dict(model=name,simulated=provider.simulated,selected=True,
                     status=result.status if result else "budget",http=result.http if result else 0,
                     validated=bool(ok),tokens=result.tokens if result else None,
                     completion_tokens=result.completion_tokens if result else None))
    state.record(exact_policy=True, general_result=result.status if result else "budget", provider=source)
    if obsolete:
        return ""
    if ok:
        return result.text
    if brief and route.pin:
        return brief.local(language)
    return approved[-1] if route.pin else public.ABSTAIN[language]
