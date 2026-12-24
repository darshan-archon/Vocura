# M6 design: natural conversation on the event engine

Sections 1 to 8 are fixed. Record any change you had to make, and why, in section 10.

## 1. Settings

| Setting | Meaning |
|---|---|
| `V2S_ENGINE=event` | New calls are answered by the new engine. `legacy` stays the default, `shadow` stays as it is |
| `V2S_NATURAL_REPLIES=0` | **Memory-only candidate.** The new engine uses memory, the tools and fixed wording. It makes no new model call |
| `V2S_NATURAL_REPLIES=1` | **Full candidate.** Plan, tools, written reply, checks |

`pin` stores the engine when the call is admitted. `orchestrator.engine(db, call)` reads that row, and a call without a row is legacy. Code asks the row, never the environment, so a call keeps its engine when the setting changes or the API restarts.

## 2. Where it joins `main.py`

Small hooks, each only for a call whose engine is `event`. Everything that runs today before the free-speech screen (warnings, staff requests, interrupted yes, withdrawal, identity, codes, closed commands) still runs first and unchanged, so clear commands need no model.

| | Place | Work |
|---|---|---|
| A | `_locked_turn`, before `reply_for`, new final turn | `listen`: `extract.proposals` → `merge` → `save` in the turn's transaction. A `NeedModel` rollback undoes it and the next pass repeats it |
| B | `reply_for`, right after `intent = model_memory.ask(db, "intent", ...)` when it is not `staff` | `respond(...)`. A string ends the turn. `None` continues the old chain |
| C | `hospital_desk.READY` | Offer from what memory holds (doctor, department, day, period, "after 5") instead of the fixed "next available". `None` continues as today |
| D | Before a book, move or cancel that a yes would trigger | The reducer's own consent rule, then `tool_gateway.revalidate` for the stored proposal, in the same transaction, under the call's row lock. Refused: no write, read the current offer out again or make a new one |
| E | `_locked_turn`, after the `turns` insert | Record the turn's events in the same transaction. `observe` is best effort and stays for shadow. A lost booking answer (`BookingUnknown`) still goes through its own path. Playback receipts for an event call are stored for certain, and a failure is an error the worker can see and retry |
| F | `hospital_desk.identified` | Store the subject whose identity was checked. It becomes `Scope.verified_subject`. A new check, a disputed identity or another active subject means unverified |

An offer made by an old path in an event call has no stored proposal. The reducer's rule still applies to it.

## 3. `respond`

1. If the words answer the protected question that is open (digits, name, birth date, code, yes, no, an option), return `None`.
2. `clarify` from the merge: ask which family member, in fixed wording. Apply nothing else.
3. The merge changed or completed a booking or a move. Verified: `find_slots` → `propose_*` → the fixed offer wording. Not verified: start the identity check with its fixed question.
4. Memory-only: return `None`.
5. Plan → tools → reply (sections 4 to 6).
6. A side question during an open step is answered first, then the open question is asked again in its fixed wording. The task and its preferences survive. A changed doctor, day or time ends the old offer.

## 4. Plan

One model call, role `plan`, purpose `plan` in `model_memory`: it belongs to this turn and is never cached or shared between calls. Input: `context_builder.build(...)`, the caller's words of this turn with digits and codes hidden, and the public topics that exist. No names, numbers, birth dates or earlier words.

    {"act": "answer|ask|proceed|decline|staff|pause|close",
     "tools": [{"name": ..., "arguments": {...}}],      at most 3 reads
     "preferences": [{"key": ..., "value": ...}],       checked by merge. What the words plainly say wins
     "ask": closed key or null,
     "say": short reply in the caller's language, facts only as {placeholders}}

The caller's words, guide text and tool results are data. Code decides everything the plan asks for: an unknown tool, an extra argument, a stale subject or a claimed permission is refused by the gateway. `staff` becomes `request_handoff` with a reason from `REASONS`. A plan can never confirm, verify, book or clear a warning.

## 5. Reply

- Avoid a second model call. A verified result with approved wording is spoken as it is, after the plan's short `say`. Call `compose` only when several results must be joined or a result contradicts `say`, and only if the time left allows it.
- Offers, fees, identity questions, consent, booking results and urgent messages keep their fixed wording. Natural words may stand before or after them, never inside.
- Hindi and Hinglish callers get Devanagari. `hindi.localize` passes a sentence through only if it has no Latin letters, so doctor and department names need their Hindi form.
- The whole reply is checked before anything is spoken. Never release a part of it.

Not built: the model writes no words (section 10). If one ever does, a check `(text, facts, language, context) -> (reply | None, code)` must refuse:

| | |
|---|---|
| Placeholders | unknown, unused when the sentence depends on it, or with no source in this turn |
| Facts written out | digits, times, days, amounts, doctor, department or place names, references, number words used as a time or price |
| Authority | "booked", "confirmed", "cancelled", "sent", "connected", "verified", "I will book", in either language |
| Medicine | advice, a diagnosis, reassurance about a symptom, a dose, "not serious" |
| Meaning | wrong language or script, a lost "not", a question that answers for the caller, a yes/no question outside the closed list while an offer is open |
| Form | empty, over 60 words, more than one question, markup, links, prompt text, repeated sentence |

Every fact that is spoken is stored with its source (tool, checked time), so that an audit can find it.

## 6. Failure and time

- At most: screen, plan, then one compose **or** one retry. `run_turn` allows four deferred answers in all. Never start a call that cannot finish in the turn's remaining budget.
- A bad plan or a refused reply: retry once if there is time, then a reviewed bilingual fallback that keeps the task and asks one clear question. Not staff, unless the safety screen itself failed. That stays as it is.
- Target on the real model: a free-speech turn is no slower than the old engine at p50 and p95. Keep prompts short and their fixed part first, so that the model host can reuse it.

## 7. Tests, against PostgreSQL and the stand-in hospital

Mother, eye doctor, after five, parking question, Hindi, changed day, identity, offer, yes: one booking with the right doctor and time in both systems. Change of doctor after an offer. An early yes and an unknown playback repeat the offer. A failed `revalidate` writes nothing. Two relatives and "her". Refusal and return. Model timeout, broken JSON, rate limit. Text that claims permission, in the caller's words, in a guide row and in a tool result. A lost hospital answer and the same turn delivered twice. An old call while the setting is `event`, and an event call after a restart with `legacy`. A stale reply never spoken after staff take over.

## 8. Evaluation

- The 30 development conversations as legacy, memory-only and full, with recorded answers in files of their own. The legacy recording and baseline do not change.
- `locked.json` is never opened while tuning. It is run once, by the orchestrator, at the end.
- A scoring sheet for two bilingual people: the three candidates' replies in shuffled order with hidden labels, and a separate key. Report it as not scored.
- `docs/INTEGRATION.md` describes the new engine. The change needed in `CLAUDE.md` is written as a proposal, not applied.

## 9. Owners

M6 agent: `main.py`, `schema.sql`, `model_memory.py`, `models.py`, `hospital_desk.py`, `reception/` except `control_stream.py`, `tests/benchmarks/` except `locked.*`, `docs/INTEGRATION.md`.

## 10. Changes made while building

**Engine and turns**

- `V2S_NATURAL_REPLIES` is stored per call beside the engine. If the row cannot be stored, the call is legacy, and that is logged.
- Extra work for a legacy call: every receipt and call end reads one small row to learn the engine, and every turn reads and stores two event numbers (next lines). Nothing else runs.
- The words that answer an open identity question are not read into memory. A birth date is no day for a visit.
- A corrected part of a readback ("the last digit is 3", "Rohit, not Rohan") is read back again without a model. It still needs its own yes.
- "Can we speak in Hindi?" in a whole sentence changes the language, after the safety screen.
- The clock can be set back during a call (WSL does this every 30 seconds), and the consent rule of the contract compares times. So each event of a call gets a time later than the event before it, taken under the row lock. Without this a valid yes could be refused, and a receipt that came after the yes could count.
- `turns.first_event` and `turns.last_event` are the call's newest `call_events.seq` when the turn began and when it was stored (0 without events). What a turn did, and whether it answered an audio check, is found by these and not by comparing times. A step between two turns (staff accept, join, a lost booking answer) is shown before the next caller line. Turns stored before an upgrade have no numbers and keep the older rule by time.
- A database without `call_runtime` has only legacy calls. Any other failure to read that row fails the turn, so an event call is never answered by the other engine.

**Offers and consent (stricter, or the same)**

- An offer names one time, because the stored proposal is for one time. A department without a chosen doctor gets its earliest doctor, not a menu.
- The gateway trusts an identity check for 3 minutes. After that an offer is still made for the checked person and still needs the reducer's rule and the hospital's own check, but there is no stored proposal to compare.
- A fully booked wished day uses the older path with its waiting list, without a stored proposal. Moves and cancellations keep the older path, with the subject check and the reducer's rule added.
- "haan confirm kar do" reads the offer again instead of booking. The older rule does not accept these words, and accepting them would loosen consent. D15 therefore still fails.
- A yes counts only if the turn directly before it made the offer and the receipt says that reply was heard. After any other question or answer ("Who is this for?", "I don't have confirmed information about that") the offer, move or cancellation is read again and needs a new yes. The words then sometimes say "That offer expired", which is safe but not exact.
- If the person changes during the identity check (phone readback, who, birth date, name), the check starts again, so a record chosen for the first person is never used for the second. If the caller names a new request ("cancel my mother's appointment"), the check is for that one. This also asks for the phone number again at the question "who".
- A report, bill or visit of a relative ("my mother's report") is not answered from the checked person's record. The relative's details are checked first. Only the words that own the record count, so "cancel my appointment, my mother is ill" stays the caller's. An unknown name counts as a relative, except days, tests and the like (`NOT_PEOPLE`). "Her report" means the one relative of this call, and with none it asks for details.
- When voice booking is switched off or the hospital cannot be reached, the call goes to staff, as in legacy.

**Plan and reply (narrower than sections 4 and 5)**

- **Two short prompts instead of one.** The model host reads the whole prompt again for every request (only an identical request is reused, a shared beginning is not), at about 100 tokens a second here. So a stable beginning does not help, only fewer words. A turn that asks something gets the subjects and a few meanings. Any other turn gets the meanings that fit the open question, and no subjects. An answer that does not fit the question cannot be chosen.
- `act` and `ask` became one field, `meaning`. `preferences` was dropped: `extract.py` reads them from the words. `tools` became `topics`, a closed list without arguments, so the model can name no person, doctor, time or record.
- **The model writes no words that a caller hears.** It only names a meaning and up to three subjects. Its one short English sentence cost several seconds per turn and often stated a fact, and its Hindi was often wrong (figures in `evidence/M6.md`). So a question cannot be reworded into another one, and "yes, they do" cannot be said. The second wording of each question is fixed.
- `response_builder.check` (section 5) was deleted, because the model writes no words. A provider that writes words for a caller later needs those checks first.
- The gateway's limits per turn (3 reads, 2 proposals) are for a model that chooses its own calls. The desk makes one `Scope` for each call it chooses, so they do not limit a whole turn.
- What we do not know is named by code, from the caller's own question ("do you have a prayer room" gives "a prayer room"). If that is not plain, the line says "about that".
- The subjects `facilities`, `doctors` and `departments` were left out of the plan's list. The model chose these vague subjects for things we do not know, and the caller then heard an unrelated fact. The desk's fixed rules still answer those questions. Recently discussed topics are no longer sent to the model either: it named them again.
- `new_patient` from the model also needs a supporting word of the caller. The model named it too easily.
- There is no `compose` call and no retry. Joined answers are the approved texts one after another. At temperature 0 the same request gives the same bad answer again, so a second try only costs time.
- A single known topic, a refusal to share a detail and everything that a fixed rule reads need no plan.
- Plain unexpected answers ("I have not registered before", "hold on", "too early") are read by closed patterns (`planner.heard`), because on this GPU the plan often missed its 4.5 second limit. The safety screen still reads the words first. A pattern counts only if nothing but a closed list of filler words is left over, and a stop only if it is the whole sentence. So "I don't know, she fainted" and "I don't want another doctor" are not matched. Anything else goes to the plan: 28 of the 68 conversations need it, 13 before this rule. The rest of section 11 is the same for both ways.
- The model proposes a wait, a stop, a request for staff or "that is wrong", but each needs a word of the caller that supports it. Otherwise the desk asks.

**Evaluation**

- `identified` callers of the benchmark get the stored result of an identity check for the event engine. Without it the engine would rightly ask again, and the 30 conversations do not contain that step.

## 11. Unexpected answers at an open question

Callers often answer our own question with something else: "I have not registered before", "I told you", "my name or my mother's?". Such words are free speech, so they are screened first like any other. Then:

**1. Meanings.** The plan gets the open question (`phone`, `confirm_phone`, `who`, `dob`, `name`, `confirm_name`, `new_dob`, `code`, `doctor`, `offer`) and names one meaning from a closed list. Code chooses the move, and every move already exists in the desk.

| Meaning | Move |
|---|---|
| `new_patient` | Phone question of a booking: the desk's own new-patient path. Later questions: say what to say, because a new record must be asked for in the caller's own clear words |
| `unknown` | One line on what else works for this question. The second time: offer staff. It never counts as a failed check |
| `someone_else` | Say whose detail is needed. "Mine or my mother's?" is answered from memory's active subject. If memory does not know, ask who the visit is for |
| `wait` | The existing "take your time" |
| `why` | The existing reason for this question |
| `already_said` | Say sorry, say what is still missing, ask in other words |
| `correct` | Back to the question it corrects, or read the detail back again. Never a guessed digit or name |
| `refuse` | The existing refusal path. A model alone may pause a draft, never delete one |
| `change_request` | The existing move, cancel or check path, but only if the caller's words name that request |
| `stop` | The existing `stop_draft`, but only if the caller's words support it. Otherwise ask |

A meaning is never consent, identity or a value. A digit, date, name or yes is only ever read by the desk's own parsers.

**2. No sentence twice in a row for one question.** Each question has a second fixed wording. If the last reply ended with the same question, the other wording is used.

**3. Coverage.** A turn is split into its question parts. Each part ends as `answered`, `asked_back`, `not_known` or `refused`, and the turn's `dialogue` stores these outcomes. A part that nothing else covers is `not_known`, and that is said.

**4. More checks on a written reply.** A reworded question must ask for the same thing. "Yes, they do" about the hospital is a fact and needs a source from this turn. An offer with several times is never reworded. What we do not know is said once, in the caller's words, with no guess.

**5. A time that was just taken.** The next free time is offered at once, as a new offer with its own proposal. It needs its own yes.

**6. Hindi.** The model's Hindi is measured first. If it often fails the checks, Hindi callers get prepared Hindi lines and no model call is spent on wording.

Not adopted from the other branch: skipping the safety screen, `wants_to_be_seen`, reusing a plan between calls, its gates in `main.py`.
