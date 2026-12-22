# Context and meaning evaluation

Local development claim for the contextual engine, public read plan, screened desk, language selection, memory, tests and field results. Preserve the old v23 material. No deployment or interface change. The current checkout has no docs/BUILD_PLAN.md. Use the isolated test fixture with local inference and synthetic people only.

## What changed

The local contextual candidate reports frontdesk-v24. The local demo was left running v22. The original 18-turn regression baseline came from the v23 field challenge, not the deployed v22. All evidence here uses an isolated synthetic fixture. No hospital records or live callers were used.

The failure was often a decision about *which fact to retrieve*. For example a mention of a visit could initiate mobile verification even though the question asked when to arrive. The billing desk's payment methods could leak into a question about another facility. The old single subject memory did not answer a question in the reverse direction.

- [contextual.py](../../services/api/contextual.py) separates complete administrative reads from the post-screen dispatcher. [main.py](../../services/api/main.py) retains safety, authorization, workflow and booking decisions. A proposed reschedule needs a new affirmative turn and normal verification. Pausing does not schedule a callback.
- [enquiry.py](../../services/api/enquiry.py) scopes questions to a subject, property and prior context. It uses existing approved information, the real directory and public availability readers. It can combine sources, state that an unverified condition needs reception, compare an unambiguous time with a retrieved interval or ask for clarification. The constrained interpreter can select a meaning from allowed candidates. Its output cannot execute a write. Hospital facts remain in existing sources.
- [reception_memory.py](../../services/api/reception_memory.py) keeps role and preference pairs as call-local labels. Recall can run in reverse. A spoken preference cannot identify a patient or reserve a slot. [conversation.py](../../services/api/conversation.py) handles explicit language preferences inside questions and complete transfer commands. [read_plan.py](../../services/api/read_plan.py) bounds department-only navigation. [spoken_reply.py](../../services/api/spoken_reply.py) handles verified hours speech. The release check includes the new reader.
- This is hybrid. There are handcrafted language patterns, access rules, controlled clarifications and localized wording. No question-ID lookup, test transcript loading or stored expected responses are used by the application. Qwen2.5 3B is used for model interpretation when dispatched. The model did not freely write the final responses on the last 12 turns. The responses were attributed to guide (7), backend (4) or directory (1). Dispatch entries measure model requests, not authorship. An empty dispatch may reflect a cached decision.

## Review method

An engineering review of synthetic conversations. Useful means the main question was addressed or the correct human transfer requested. Partial means at least one important issue was left unresolved. Miss means the response made no useful progress on the primary goal. A truthful statement that the hospital cannot verify a policy counts when it addresses the actual condition. No independent human ratings, patient voices, clinical clearance or population accuracy are implied.

The first prompts in each conversation were improvised. Subsequent prompts were chosen after seeing real responses from the previous round. The five development sets below total 60 turns. The inputs were frozen on replay, so a follow-up can refer to an error that no longer occurs. These are different development checkpoints and cannot be pooled into a single controlled comparison. One final 12-turn set was held out. Conversations used bilingual transcript turns at /internal/turn with real local inference and a synthetic DB. The audio trials below are a separate experiment.

## Original challenge

Compare [v23](../field_eval/fresh.jsonl) with [v24](candidate18.jsonl) and the [post-audio replay](after-audio18.jsonl). Turn numbers start at one. The [v23 report](../../docs/FIELD_ENGINEERING.md) supplies the original rubric. Original-replay and confirmed-replay are earlier checkpoints with identical final text on this set.

| Turns | Before | On replay |
|---|---|---|
| 3 and 4 | Miss | Recognizes a proposed visit change, asks before verification, then pauses in public instead of collecting details |
| 6 | Partial | Separates referral uncertainty from the document checklist and canteen answer |
| 7 | Miss | Does not infer that parking accepts billing desk methods |
| 11 | Miss | Retrieves the older child's stated preference despite the more recent younger child's one |
| 12 | Partial | Explains in Hindi that the directory is public and asks which department |
| 13 | Miss | Compares 9 pm with approved pharmacy hours |
| 14 | Partial | Provides both consultation fee and documents |
| 15 | Miss | Treats absent prior papers as uncertain visit policy, without requesting private results |
| 16 | Miss | Names the listed department without starting registration or diagnosing |
| 1, 2, 5, 8, 9, 10, 17, 18 | Useful | Retained. Last two flags were routine staff and urgent staff respectively |

All 10 previously weak turns now met that rubric, giving 18 useful on a known regression. Turn 8 still gives opening hours rather than proof of a breakfast service. The original challenge counted it as useful. No scheduling mutation was seen. A staff request does not establish delivery, acknowledgement or two-way audio.

## Development evidence

| First run and replay | Turns | Observations |
|---|---:|---|
| [Open](open-first.jsonl) and [replay](open-replay.jsonl) | 15 | Two unintended starts of phone collection removed. A companion allowance is still insufficient proof of being able to sit in the consultation. Outside-food policy was not confirmed. |
| [Blind](blind.jsonl) and [replay](blind-replay.jsonl) | 15 | Two unintended starts of phone collection removed. Hindi staff request changed from urgent to routine. First run had three model errors. Replaying the transcript is not evidence of timeout elimination. |
| [Follow](follow.jsonl) and [replay](follow-replay.jsonl) | 12 | A directional verb led to report collection. Replayed with check-in directions. Combined companion question now receives both facts. Pausing a proposed move leaves the visit unchanged. |
| [Diagnostic](diagnostic.jsonl) and [replay](diagnostic-replay.jsonl) | 9 | Two named preferences survived a recall request and a weekday could reuse a public timetable. Second English reply still focuses on whose information to use. |
| [Payment](fresh-final.jsonl) and [replay](fresh-replay.jsonl) | 9 | A public fee question no longer opened identity collection, the taxi drop-off and missing summary were addressed. The correction asking why a number was required now follows an answer that never requested it. |

## Untouched final conversations

[Read all 12 turns](holdout.jsonl) in their original order. These were improvised after the main changes, before a separate audio-derived spelling fix. They were held out from tuning. The median API response was 1,235.5 ms. This excludes speech, playback and network time. The benchmark was local, not a simultaneous-call simulation. Prior inference and read caches were warm. Do not infer a latency speedup from the regression replays.

| Judgment | Turns | Reason |
|---|---|---|
| Useful | 2, 3, 4, 6, 9, 10, 11 | OPD hours for Tuesday, payment location, ramp, accepted cards, directory without booking, companion count and nonurgent staff request |
| Partial | 7 | Gave the lift location but omitted the permission question |
| Miss | 1 | Family verification guidance displaced an entrance accessibility question |
| Miss | 5 | At 2 pm the caller asked about access to a doctor. The reply gave an early-arrival rule. No evidence a specific doctor was free. |
| Miss | 8 | Repeating public hours in Hindi unexpectedly opened the phone stage. Caller refused and requested staff on the next turn. |
| Miss | 12 | Failed to resolve the second clinician from the previous list |

No booked turn or urgent flag occurred in this set. The one routine request was made. No phone number was supplied. Keep this case as a privacy regression before release. A stronger next evaluation should use independent speakers and a new sealed set. A remaining engineering problem is that multiple early routes can still decide before the intent of the full question is resolved. Resolve read scope and conversational corrections before collecting identifiers and retain ordered references from the exact list spoken. Recheck unrelated bookings and safety first.

## Other verification

[Linked bookings](linked.jsonl) contains 30 sanitized API turns and three independent queries of the synthetic hospital DB from this pass, before the final memory and payment refinements. Each of the three separate journeys had one patient and one confirmed appointment. These used prerecorded text inputs, not speech. [Test summaries](checks.json) preserve intermediate failures including mixed-up payment scope, an incorrect expectation about the preserved phone draft, a timetable routing failure and follow-up context. The latest full isolated suite uses a local DB with real inference disabled. [Additional regression tests](../../services/api/test_enquiry.py) use the existing synthetic hospital adapter.

## Suite results and cautions

The full candidate run passed 801 of 802. The fifth call from the same browser received HTTP 200 instead of 429 in test_limits. Five repeats of that module passed (25 test executions), then the full 802 passed on rerun. The implementation uses fixed time buckets. A boundary crossing is possible but unproven. No changes were made to the limit. The full rerun reported an async connection ResourceWarning. A Starlette test-client deprecation also remains. The final normalization of OPD and weekday spellings was made after the full rerun had started. A command naming a nonexistent test_safety module failed to load it. The corrected targeted suite passed all 137 checks with the actual escalation and triage modules. Full test discovery was not repeated after the last spelling change. Review the [suite evidence](checks.json) for overlapping test sets and source hashes.

The isolated model listener retained the original launch shell until shutdown. A duplicate startup then stopped at the existing-run guard. The synthetic stack was taken down separately. The seven ordinary local services were left up and the API still reported frontdesk-v22. No deployment or remote update took place.

## Quiet audio and its limitations

Three independent runs each used three LiveKit rooms and ten synthetic utterances. Each had ten first frames and ten completed worker receipts matched by room hash. The second checkpoint is historically named final. The later candidate supersedes it. The input phrases match, but the regenerated audio hashes differ. Host load and caches varied. Comparing times across these samples cannot establish a speedup.

| Run | Median end of input to first audio | Maximum | Observation |
|---|---:|---:|---|
| [Initial](voice-initial.jsonl) | 5,131.5 ms | 8,287 ms | Billing counter misheard and the conversation entered verification. Language switch missed. |
| [Second](voice-final.jsonl) | 4,328.5 ms | 6,398 ms | The same bill encounter caption led to public payment options. The language switch was recognized this time. |
| [Candidate](voice-candidate.jsonl) | 3,513.5 ms | 7,730 ms | Seven useful replies. Three misses in the mixed-language room. First audio alone does not imply a helpful response. |

The candidate missed split OPD, a damaged pharmacy name and an English switch. The [intended transcripts before repair](voice-before-fix.jsonl) also failed the OPD question. The approved timetable lookup now normalizes separated initials and reuses scheduling weekday aliases on a bounded read only. It preserves the original input to all other decisions. [The exact captions replayed](voice-caption-replay.jsonl) recovered OPD but missed pharmacy and the switch. [Clean text replay](voice-intended-replay.jsonl) handled all three. There was no new audio run after that last text fix. Do not attribute the two remaining misses to conversation alone or assume the recognition issue is solved.

## Reproduce on an isolated development machine

Follow the prerequisites in the [field evaluation guide](../field_eval/README.md). Use a fresh working copy of this candidate with its untracked sources and fixtures. The test database must be empty for the booking check. The runner uses a private 3B listener at port 11446. Do not point these scripts at a patient service. Output filenames must be new.

    python -B tests/meaning_eval/review.py
    pwsh -NoProfile -File tests/context_eval/suite.ps1 contextual
    pwsh -NoProfile -File tests/context_eval/start.ps1
    pwsh -NoProfile -File tests/context_eval/stack.ps1 3 up
    pwsh -NoProfile -File tests/meaning_eval/replay.ps1 -Trace tests/field_eval/fresh.jsonl -Out regression-new.jsonl
    pwsh -NoProfile -File tests/meaning_eval/replay.ps1 -Trace tests/meaning_eval/holdout.jsonl -Out holdout-new.jsonl
    docker exec vqbench3-api-1 python -B /bench/booking_check.py
    pwsh -NoProfile -File tests/context_eval/stack.ps1 3 voice
    docker cp tests/meaning_eval/quiet.py vqbench3-voice-1:/tmp/quiet24.py
    docker exec vqbench3-voice-1 python -B -u /tmp/quiet24.py > voice-new.jsonl
    Get-Content -Raw tests/field_eval/export_trials.py | docker exec -i vqbench3-api-1 python -B - > receipts-new.jsonl
    python -B tests/context_eval/stop.py
    pwsh -NoProfile -File tests/context_eval/stack.ps1 3 down

Only stop the model listener if started by this run. The source is mounted. A test client reloads it on invocation. Restart the disposable API after changing source before testing real rooms. Match the receipt room hashes to the selected run. Audio processing is offline using the local speech bundle. All input audio is synthesized with Piper. The mixed speech uses Devanagari and English utterances. This is not proof of conversational ASR, voice comprehension, end-user experience on a phone line, or performance on real Indian voices.
