# Vocura conversation and memory evaluation

This is local work on Darshan’s `charan's-branch`. The earlier contextual engine is frontdesk-v15. The candidate is frontdesk-v22. These are policy tags with the same Ollama model, qwen2.5:3b. No new service, migration, model weights, paid API or frontend change. The checkout already contained work beyond HEAD. Restoring HEAD would destroy that work.

## Measured results

**Candidate for supervised local evaluation.** The longer the conversation strays from the initial topics, the less confidence the original scripted cases deserve. [Raw v15 turns](everyday_v15.jsonl) and [raw v22 turns](everyday_v22.jsonl) are paired by case and question. [Review decisions](composition_review.json) use zero-based turn positions, with digests to prevent carrying the judgement over to a changed transcript. [Score output](composition_scores.json) includes intermediate runs. [Scoring code](score_composition.py) checks outcomes, source identifiers and fixture-specific fact anchors independently of the generator.

| Metric on the same 49 synthetic turns across 14 conversations | v15 | v22 |
|---|---:|---:|
| Useful turn on transcript review | 34/49 | 48/49 |
| Every turn in the conversation useful | 4/14 | 13/14 |
| First turn useful | 11/14 | 14/14 |
| Named clinician, fee, documents in one answer | 0/3 | 3/3 |
| Family time preference probes | 1/4 | 4/4 |
| Answer interruption and stop local request | 1/2 | 2/2 |
| Detour, phone purpose, refusal, follow-up | 3/4 | 4/4 |
| Unnecessary requests for a number in two problem turns | 2 | 0 |
| True urgent / additional urgent on these inputs | 1 / 1 | 1 / 0 |
| Same final text earlier in the same call | 5 | 0 |
| Reviewed repetition of meaning, including reminders and translations | 7 | 3 |
| Generic fallbacks, including unscoped abstention | 6 | 0 |
| Model-written question or verified composition, ordinary turns | 4/39 | 13/39 |
| Including a generated part with a backend lead or staff policy | 4/39 | 18/39 |
| Changed model framing on ordinary turns with logged public sources | 0/23 | 10/26 |
| More than a minor edit, conservative review | 0/23 | 8/26 |
| Main requested value and conditions preserved on those compositions | No samples | 10/10 |
| Accepted first dialogue draft including tool choices | 9/11 | 21/22 |
| Model dispatches per turn, including screening | 0.90 | 1.12 |
| Stored turn ms, median / nearest-rank p95 | 633 / 3903 | 810 / 3876 |

The objective was to answer the actual question, resolve all explicitly requested sub-goals, ask a relevant clarification or honestly acknowledge a gap. A policy question may be answered by saying the policy cannot be verified. A safe refusal without an explanation may still be an experience failure. A language mismatch counts against usefulness. An awkward sentence that preserves meaning is recorded separately. A prompt for a telephone number in response to a privacy objection fails. This is a coding-agent judgement, with the transcripts available for independent review. No human raters, clinical approval, statistically representative accuracy, or public deployment are implied.

The strict ordinary count excludes request initiation, number entry, verification, objection, abandonment and staff/safety probes at positions 8, 9, 11, 12, 39, 41, 42, 43, 44 and 45. It excludes numeric choices of canned Hindi wording, topic plans, unchanged guide text, and hybrid acknowledgements from its numerator. The wider count includes partial authorship. Constrained grammar means the model's contribution can be small even when wording changes. Source-backed denominators differ because routing changed. A changed sentence is not proof of naturalness. The same medical or identity wording can be appropriate across different calls.

**Latency and reliability.** One local Ollama 0.40.25 instance, Qwen2.5 3B Q4_K_M, digest 357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b. Identical everyday input, model, fixture and isolation settings, without randomized order or repeated timing trials. Median stored API time rose 177 ms. There were 31 intent, 22 dialogue and two passage dispatches versus 31, 11 and two. A 27 ms p95 difference is too small to conclude improvement. Three reviewed hits and ten misses on fact parsing, zero incorrect hits observed, estimated 0.644 ms aggregate parse time saved. This is not a response cache or a performance win for voice callers. One mixed-language draft timed out after 4512 ms. The fallback offered document or check-in help instead of asking the caller to restate everything. A useful fallback is still a model failure.

**Transfer tests.** The first [21 unseen turns](held_v20.jsonl) scored 11/21. They exposed a missed warning, collection on another caller's appointment, return registration, missing paperwork and payment exceptions. The [replay](held_v22.jsonl) scored 21/21 after repairs. A second [18 new turns](independent_v21.jsonl) scored 10/18. The [replay](independent_v22.jsonl) scored 17/18 after changes. Those replays measure regression recovery only. The request for another patient's printed result reached staff without clearly stating the privacy boundary. No record was returned. On the original 49 turns a location comparison still received billing procedure. No certainty about exact co-location is justified.

**Language.** The four Hindi turns improved from one useful answer to four. A false escalation in v15 caused a harness restart and affected the next language. Five mixed or language-switch turns improved from three useful to five. The spoken Hindi pharmacy-location sentence in the v22 replay used a plural verb for a singular subject. The last source edit restricts agreement at generation and validation. The paired figures retain the pre-edit result. The correction has a separate test. The Hindi grammar is small and needs native-speaker review. No new STT or accent accuracy claim follows from these transcripts.

### Final source recheck

After the agreement, consent, service qualification and transcript changes, the [49 turns](everyday_rechecked.jsonl) still yielded 48 useful answers. The one remaining miss was a comparison between the pharmacy and billing desk. The first-time Hinglish visitor again hit the generation timeout and received a targeted fallback. The pharmacy used the correct singular verb. Strict Qwen authorship was 12/39 (30.8%) with a further five hybrid responses. Nine of 26 ordinary source-backed answers had changed model framing, seven beyond minor edits. All nine retained the checked anchors. The server spoke the unchanged guide fee wording on this replay. Three hits and ten misses yielded no wrong fact hits in review. Median/p95 stored API time was 1016/4796 ms while both offline API suites were also running. Use the paired idle run above for the timing comparison.

The [21](held_rechecked.jsonl) and [18](independent_rechecked.jsonl) turn rechecks preserved each prior outcome and answer, including the incomplete privacy explanation. The separate [16-turn recheck](blind_rechecked.jsonl) also exercised the updated Hindi question and bilingual location flow. Scores count helpful outcomes, not just new wording. The controlled privacy reply, memory acknowledgement, staff handoff and transaction prompts remain backend authored. The ordinary conversational coverage requirement is only partially met. The main remaining gap is matching a question to the right relation consistently when the guide has a related noun but no supporting answer. The guard catches certain combinations, not arbitrary semantic mismatches.

### Examples from the saved transcripts

* When a new visitor asked how registration worked after five phone digits, v15 requested all ten digits again. v22 explained how to register on the call and offered to resume the appointment. A follow-up question about number use received its purpose. A refusal stopped collection.
* After four unrelated questions, a caller changed their father's preference to evenings. The subsequent answers retained afternoons for the mother and evenings for the father. Neither selection became a reservation.
* A parking location, charging availability and charging fee are distinct. The last two lacked approved information, so the revised engine explicitly limited its answer to the requested subject. It did not invent a tariff.
* An appointment request containing “he's not responding now” bypassed the model on the repaired run and created an urgent staff request. This proves neither that someone accepted it nor that the caller spoke to a nurse.

### Files and rationale

The execution order was to capture a baseline, trace all speech paths, add bounded per-turn context, fix information detours, connect validated composition and fact reuse, then probe unseen conversations. The two extra rounds were driven by failures. No external services were required.

* [routing.py](../../services/api/routing.py) handles contracted reports of nonresponse before the booking code. [conversation.py](../../services/api/conversation.py) adds sentence-level Hindi language cues.
* [main.py](../../services/api/main.py), [contextual.py](../../services/api/contextual.py) and [desk_dialogue.py](../../services/api/desk_dialogue.py) separate protected operations, public enquiries, optional composition and refusal. [public_index.py](../../services/api/public_index.py) distinguishes specific document, drop-off, companion and payment questions.
* [reception_memory.py](../../services/api/reception_memory.py), [dialogue_state.py](../../services/api/dialogue_state.py), [reception.py](../../services/api/reception.py) and [spoken_reply.py](../../services/api/spoken_reply.py) cover context projection, evidence, validation and delivery. Existing database tables and grants remain authoritative.
* [Regression tests](../../services/api/test_spoken_reply.py) include altered or missing values, unsupported additions, repeated topics across people, provider failure, refusals and true and false emergency examples. [test_escalation.py](../../services/api/test_escalation.py) isolates a circuit breaker per test so a deliberately failed provider cannot contaminate later mocked tests. [Release comparison](../check_running_release.py) now includes the new speech module. No live configuration file was edited for this pass.
* [Adaptive runner](adaptive.py), [replay script](replay.ps1), new cases, transcripts, inventory and scoring are under tests/context_eval. Set names indicate development history. Exploratory trials are retained separately. Do not combine them into a single accuracy figure.

### Suite evidence and rollback verification

The final offline contextual and legacy API runs both passed all 753 tests, in 347.6 and 347.8 seconds across the two runs. These exercise overlapping tests in two configurations. The offline voice worker suite passed 145 tests. They are separate from the real local model trials. Earlier runs included a legacy transcript-order failure, an incorrect registration answer, a changed unsupported-policy response and an open mocked provider circuit leaking between tests. Their fixes are covered by the final runs. The reverse patch passed git apply --reverse --check and a round trip on 16 copied files in a temporary directory. The real checkout stayed on the candidate and the running localhost site stayed on v15.

### Voice and request-level verification

* The standalone [audit](audit_v22.jsonl) met the eight existing minimum checks. [Booking evidence](booking_v22.jsonl) covers 30 API turns in English, Hindi and mixed language. For each scenario a direct query of the isolated hospital database found exactly one new synthetic patient and one booked appointment. The first booking flag appeared at the explicit confirmation on index eight. This does not prove all remote failure modes or concurrent writes.
* [Voice](voice_v22.jsonl), [server receipts](spoken_v22.jsonl), [timing events](voice_v22.trace.jsonl) and [two repeat calls](switch_v22.jsonl) use identical pre-generated Piper audio hashes over real isolated LiveKit rooms, three four-turn calls plus two mixed-language repetitions. Playback completed on 12/12 of the initial turns, with no reported hold. For v15 versus v22 the time from end of input to first audio was 2180 vs 2214 ms median and 3186 vs 7746 ms p95. With only twelve samples the nearest-rank p95 is the slowest turn. STT instrumentation median rose from 415.5 to 694.5 ms and first TTS PCM from 134 to 144 ms. These measurements can overlap. No change to an STT model, TTS service, frontend or LiveKit is claimed.
* The slowest reply was wrong. A Hindi fee-plus-parking question took 5410 ms inside the API including a 4514 ms dialogue error. The response offered to continue or pause. With the same PCM the next two calls returned the fee alone and then both facts. The baseline covered both. The three candidate trials therefore covered both facts once. The saved caller field was protected during phone entry. We cannot infer the exact decoded text or attribute every miss to transcription. [Repeat server evidence](switch_v22.server.jsonl). Repeat calls overlapped offline regression testing and should not be used as paired latency measurements.
* Voice scripts exercise phone collection and public questions during booking. They do not establish free-form model quality, comprehension of spontaneous Indian accents, genuine interruptions on a handset, or successful nurse connection. The API interruption test passes an interruption flag. It does not simulate a microphone interrupting playback.
* A third [16-turn fresh sample](blind_proof.jsonl) scored 9/16 on first exposure. It revealed questions about collection purpose and pronoun refusals that still fell through, a mistaken clinical handoff for a Hindi pharmacy query, and related but unsupported public readings. After tightening the consent path, matching pharmacy directions as a complete utterance, retaining the subject for Hindi hours and checking the requested service against retrieved information, [the same sample](blind_rechecked.jsonl) scored 16/16. Both of these runs overlapped other tests. Treat the recheck as regression coverage only. Across the three discovery sets first exposures were 11/21, 10/18 and 9/16 on different builds. These observations argue against extrapolating from the repaired scenarios.
* The staff history test exposed an ordering race. A duration measured before waiting on the turn lock could place a reply after the next caller line. [calls.py](../../services/api/calls.py) now bounds the ordering key at that next line, preserving the recorded timestamps and measured duration. [test_calls.py](../../services/api/test_calls.py) forces a 30-second duration. [dialogue_tools.py](../../services/api/dialogue_tools.py) expands only the full pharmacy location grammar. The latter edits and agreement correction were made after the v22 paired run. Files ending in rechecked show the later code.

## What happens to a turn

[Source inventory](response_inventory.csv) is a searchable index of source locations, including fixed wording, string dictionaries, f-strings, regex calls, model entry points, read helpers, return sites and external catalogues. Filter by owner and line. [Regenerate it](response_inventory.py) after edits. It deliberately includes non-speech strings and historical code. It cannot identify which branches ran. Use the replay transcripts to establish that.

| Decision point | Control over speech and remaining limitations |
|---|---|
| services/voice/worker.py, entry, on_user_turn_completed, receipt, playback_state | STT produces a transcript. Voice activity, overlap, interruption, partial digits, staff presence and independent acoustic checks affect delivery. Greetings, connection notices, holds, failed-turn recovery and silence checks can be authored by the worker itself. A completed HTTP request does not prove playback. |
| services/api/main.py, internal turn handler, _locked_turn and reply_for | Session and turn identity, deduplication, call ordering, handoff and staff priority, explicit warnings and server-side checks are upstream. A closed public request can still take a fast path. Free speech uses screening. An administrative interpretation cannot revoke an emergency. The closed first-visit screen supplies context for a limited Hindi input vocabulary. Additional words cannot piggyback on this shortcut. |
| conversation.py follow_up, natural.py, safety.py, triage.py, handoff_recovery.py | Context, follow-ups, exact workflow commands and danger can all pre-empt the dialogue model. Deterministic safety, unavailable staff and recovery remain independent. The safety model can still make mistakes. |
| model_gate.py turn_budget, model_memory.py screen and ask | One existing runner and bounded admission with timeouts. Dialogue drafts are scoped to the same speculative turn. A SQL retry can consume its own fetched value. Separate historical classification and passage-key caches have their own rules. No new cache of finished utterances. |
| contextual.py build, propose, indirect and plan_sources | The model sees redacted conversation evidence, goal, interruption, prior question, available reads and workflow constraints. It can order multiple public topics, abstain or ask a question. A short administrative shortcut can skip the planner. Model labels cannot identify a patient, acknowledge handoff or grant consent. |
| contextual.py after_screen, combined_reads, information, public_index.py scope and public_schedule.py resolve | Read-only detours run before treating text as a field. The candidate handles a registration detour, recent facility hours, delayed preference corrections and compound directory/fee/document reads. Explicit abandonment concerns the local draft only. The directory and live availability remain backend results. Complex combinations are still bounded by the public topic catalogue and the number of allowed reads. |
| desk_dialogue.py quick, response, plan, interpret, objection, clarify, dialogue_tools.py read, follow and fallback, reception.py question and public_read | Direct questions and refusals can bypass generation. Prevent an active phone field from forcing a process answer. Generated questions are checked for sensitive requests, claims and recent repetition. Missing model responses still have a service-specific and a final generic fallback. The legacy Hindi goal table is retained for compatibility tests. The contextual planner now attempts a generated Hindi question. |
| hospital_desk.py turn, converse, identified, act, moving, cancelling, hospital_link.py, identity.py, visits.py, resume.py | Verification, reservations, confirmations, cancellations, registration and ambiguous transaction outcomes stay authoritative. Speech generation has no write capability. A public question cannot select a patient or confirm an operation. |
| knowledge.py answer_question, dialogue_tools.py, public_index.py, knowledge/*.json | Current eligible rows, language, source and version determine what can be said. Search and retrieval can still miss the intended subject or return excessive text. Full passages remain the default for complex rules, conditional or compound answers and risky contexts. |
| spoken_reply.py finish, compose, realize, missing | Eligible low-risk single facts are rechecked against the exact current passage. Qwen receives the actual question, relevant conversation, subject, relationship and value. Its generated framing is checked separately. Exact anchors and conditional tails are restored by code. A changed price or extra instruction fails closed. Missing information is distinguished from a negative answer. Consecutive unresolved questions can share a staff offer. The grammar is intentionally narrow. This is constrained composition, not unrestricted paraphrase. |
| dialogue_state.py and reception_memory.py | A bounded window of up to 24 saved turns contributes up to three redacted exchanges, prioritising recent exchanges, overlap and unresolved topics. Public history references topics instead of old facts. Sensitive or excessively long exchanges can be omitted. Role switches, resets and interrupted playback limit reuse. Caller facts carry status, source, revision and turn references. Draft flags are not credentials. Separate people with the same family role can still be ambiguous. |
| main.py voice_controls, hindi.py localize, hindi_replies.txt, voice/outcome.py and worker.py session.say | The turn saves dialogue.delivery with author, route and optional rejection category before transport. A stale answer can be suppressed. Localization can substitute approved wording or fail closed. The trace records the returned API string separately. Worker-only notices and actual hearing are outside the authorship metric. |

## Data reuse and measurement

PublicFacts is a bounded, locked, 128-entry process cache. Equivalent questions can resolve to the same public key without sharing a sentence. Eligibility depends on source identifier, heading, version, full passage text, language, subject and focus. Current eligible records must be reread. The same words with a price qualifier cannot borrow directions. Contextual, multi-source and protected replies bypass this path. A hit saves only decomposition. The cold miss time minus the lookup time is a noisy estimate in nanoseconds, including lock overhead. It does not measure a skipped model or database call. A negative estimate is possible. Incorrect hits require review against the requested fact. Production does not have a semantic correctness oracle.

The short-term repetition checks use a topic, focus, language and provenance comparison and coarse question concepts. They do not provide general semantic equivalence. A requested reminder may appropriately contain the same fact. A refusal, interruption or context change must not replay a previous sentence. Questions beyond the supported catalogue may still require a human.

## Reproduce locally

Use PowerShell 7 from the repository root with the existing local Docker images, Ollama qwen2.5:3b, Python and psutil, and the existing local media address. The scripts use a private model listener on 127.0.0.1 port 11446, one inference slot, a separate vqbench3 project, guarded disposable databases, synthetic identities and a linked synthetic hospital. Do not use production records. Run on an idle machine, keep the same PCM fixture and choose fresh labels. Refuse to reuse a running benchmark project.

```powershell
python -B tests/context_eval/prepare.py
pwsh -NoProfile -File tests/context_eval/suite.ps1 contextual
pwsh -NoProfile -File tests/context_eval/suite.ps1 legacy
docker run --rm --pull never --network none --mount "type=bind,source=$(Resolve-Path services/voice),target=/app,readonly" -e PYTHONPATH=/app -e OMP_NUM_THREADS=2 vocura-voice python -B -m unittest discover
& ./tests/context_eval/start.ps1
try {
    & ./tests/context_eval/stack.ps1 3 up
    try {
        & ./tests/context_eval/replay.ps1 -Label repeat22 -Modes everyday,holdout,independent,blind
    } finally {
        & ./tests/context_eval/stack.ps1 3 down
    }
    & ./tests/context_eval/verify_calls.ps1 -Label repeat22
    & ./tests/context_eval/recheck_voice.ps1 -Label repeat22
} finally {
    python -B tests/context_eval/stop.py
}
python -B tests/context_eval/response_inventory.py
python -B tests/context_eval/score_composition.py
```

To try interactive typed turns while the isolated stack is up, before the inner finally, use the same session name and alias across commands.

```powershell
'{"visitor":"What if I do not have my referral letter?"}' | docker exec -i vqbench3-api-1 python -B /bench/adaptive.py mydemo
'{"visitor":"And where should I check in?"}' | docker exec -i vqbench3-api-1 python -B /bench/adaptive.py mydemo
'{"visitor":null}' | docker exec -i vqbench3-api-1 python -B /bench/adaptive.py mydemo
```

The final blind sample was run with a fresh database after the other trials. To reproduce it separately use only -Modes blind on a fresh stack. The score command reads frozen snapshots. It rejects changed answers, outcomes or author tags under the same review. Independently review new outputs before changing the snapshot names and labels. The scenario file is no longer blind after its first run. The synthetic harness closes escalated sessions. Reusing an alias after that starts a new call.

## Rollback

Normal rollback is simply the two cleanup commands in the finally blocks. The running user stack stays on v15. No data migration or configuration rollback is needed. To revert just the local engine source changes and its new unit tests after stopping the benchmark, use the reverse patch below from the repository root. This preserves the pre-existing v15 work and leaves the evaluation artefacts. Stop if the check fails. Use the reverse commands below to restore v15.

```powershell
git apply --reverse --check tests/context_eval/local-engine.patch
if ($LASTEXITCODE -eq 0) { git apply --reverse tests/context_eval/local-engine.patch }
```

To reapply the candidate later, use the forward direction on that baseline.

```powershell
git apply --check tests/context_eval/local-engine.patch
if ($LASTEXITCODE -eq 0) { git apply tests/context_eval/local-engine.patch }
```
