# M3 frozen design: memory and hospital tools

Scope: the engine is still `legacy` or `shadow`. `event` stays refused until M6. M3 adds the parts M6 will connect, proven by tests against PostgreSQL and the stand-in hospital, and lets shadow keep memory. No legacy reply, query or row changes when `V2S_ENGINE=legacy`.

## 1. `reception/memory_manager.py` (pure merge; storage kept in two small functions)

Memory is plain JSON:

    {"schema":1, "revision":0, "turn":0, "active":"s1", "question":null,
     "subjects":{"s1":{"relation":"self","revision":0,"tasks":[
        {"id":"t1","goal":"book","status":"pending","preferences":{
            "department":{"value":"ophthalmology","source_turn":3}},
         "offer":null, "outcome":null}]}}}

- Goals: book, move, cancel, check, register, information.
- Status: pending, suspended, completed, withdrawn, unknown. Terminal: completed, withdrawn. `unknown` leaves only through a verified outcome.
- At most one pending task in the whole call. Starting or resuming another suspends it.
- Preference keys: department, doctor, day (ISO date), period (morning|afternoon|any), after_local (HH:MM), visit_type. Unknown keys and bad values are rejected.
- Relations: closed list (self, mother, father, wife, husband, daughter, son, sister, brother, grandmother, grandfather, relative). No names, phone numbers or birth dates, ever. Never infer gender.

`merge(memory, turn, proposals) -> (memory, effects)`. Pure, input not mutated, deterministic, same turn twice is a no-op. Proposals (typed dicts, validated, all or nothing per turn):

- `{"kind":"subject","relation":"mother"}`: select, or create, the subject.
- `{"kind":"reference","word":"she"|"her"|"he"|"they"|"woh"...}`: resolves only if exactly one non-self subject exists. Otherwise the effect is `clarify` with the candidate relations and NOTHING else in that turn is applied.
- `{"kind":"start","goal":...}`, `{"kind":"detour","goal":"information"}`, `{"kind":"resume"}`, `{"kind":"withdraw"}`.
- `{"kind":"prefer","key":...,"value":...}`: a change replaces the value with its new source_turn.
- `{"kind":"forget","key":...}`. Always ends the live offer.
- `{"kind":"unsettle"}`: the caller said something about the request that is not understood. Ends the live offer and changes nothing else.

Backend facts use a separate entry point, `record(memory, fact)`, never reachable from model output: offer_made (id, revision, depends on a copy of the preferences), offer_cleared, outcome (completed|unknown|rejected with an opaque operation id).

Effects: `offer.invalidate {offer_id, offer_revision, reason}`, `clarify {about, options}`, `task.suspended`, `task.resumed`.

Rules: a changed preference, changed subject, withdrawal, or suspension invalidates the live offer. A preference is never a fact, consent, or verification. Nothing crosses subjects. Changing department drops the doctor. Memory does not depend on turn history length.

Storage: `load(db, call)`, `save(db, call, memory)` in table `conversation_subjects(call_id, subject, relation, tasks jsonb, status, source_turn, revision, updated_at, PK(call_id,subject))`, plus `call_memory(call_id PK, turn, active, question jsonb, schema)`. Expiry with retention like call_runtime.

## 2. `reception/extract.py` (deterministic proposals from a final turn)

`proposals(db, text, language, today, memory) -> list`. Reuses natural.when, natural.mentioned_clinics, doctor_choice.named, desk_dialogue.RELATIVE. English, Hindi, Hinglish. Unclear words that touch the request give `unsettle`; anything else unclear gives []. Negation and "not X but Y" must take Y. Only final turns.

## 3. `reception/context_builder.py`

`build(db, call, memory, runtime_state, language) -> dict`, shaped as in section 6.2 of the architecture document. Built from: memory, last 12 `dialogue_state` metadata rows, last heard question, offer playback status, pending items. `can_confirm` is computed from the reducer's rules, not guessed. `fragments`: at most 4 entries of closed-vocabulary metadata (mode and public topics) from recent turns. The caller's earlier words are never sent, because redaction cannot catch every name, number or illness. Hard budget 1,600 characters; drop oldest fragments first and never drop task state.

## 4. `reception/tool_gateway.py`

`REGISTRY`: name -> Tool(category, access, arguments schema, function). `call(db, scope, name, arguments) -> {"ok":bool,"facts":{...},"source":{...},"error":code}`.
Access: `public`, `verified`, `proposal`. No tool writes to the hospital or to bookings. No URL, SQL, or patient id is ever an argument.
`Scope(call, turn_id, final, subject, memory_revision)` is built by the backend. `final=False` or empty text refuses every tool. A stale subject or revision is refused.
Limits: 3 reads and 2 proposals per turn. Every result is reread at use, never cached.

Categories: scheduling (find_slots public; propose_booking/propose_move/propose_cancel), records (my_details status only, verified), departments (list_departments, list_doctors, on_duty), notifications (delivery_status verified), knowledge (hospital_info), emergency (request_urgent_help proposal), billing (report_status verified, fee through knowledge), handoff (request_staff proposal).

Verified access requires, checked in the database at the call: hospital_sessions stage done or a live code, patient equals calls.his_patient, identity not disputed, fresh, and subject is the verified one.
A proposal returns `{tool, digest, facts, expires_at}` for `offer.made`. It holds nothing at the hospital. Revalidated at confirmation by the existing writers (`waitlist.book`, `hospital_desk.moving/cancelling`), which stay the only ones.

## Exit tests

1. Journey: mother needs eye appointment after five; parking question; Hindi; day changed. Same subject, same task, new day, old offer invalidated.
2. Correction at turns 10, 20, 30. 3. Two relatives and "her". 4. Refusal and return. 5. Reconnect (load after save). 6. Expiry.
7. Partial, silent, unrelated input: zero rows in bookings, booking_attempts and hospital.
8. Two and eight simultaneous confirmations of one slot: exactly one booking locally and in the hospital; doctor, slot, reference match.
9. Injection: unknown tool, extra argument, proposed authorization, another patient's id.

## Frozen interfaces between the files

    memory_manager.initial() ; merge(memory, turn, proposals) ; record(memory, fact) ; load(db, call) ; save(db, call, memory)
    memory_manager.active_task(memory) -> (subject dict, task dict | None)
    extract.proposals(db, text, language, today, memory) -> list
    context_builder.build(db, call, memory, runtime_state, language) -> dict
    tool_gateway.Scope(call, turn_id, final, text, subject, memory_revision, reads) ; call(db, scope, name, arguments)

`turn` is the integer order of the turn in the call. An already merged turn (turn <= memory["turn"]) is a no-op.
`memory["revision"]` rises by one with every change. `Scope.memory_revision` is compared with it by the gateway, which loads memory itself.
Preferences changed while no task is pending are kept on the subject's newest non-terminal task, or start nothing if there is none.
A detour does not become a second pending task that outlives its answer: `resume`, or any proposal about the suspended task, resumes it.
Tables are in `schema.sql`. Preferences may hold a department, a doctor's clinic id, a date and times. No caller identity.
