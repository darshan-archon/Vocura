# Evaluation, traceability and acceptance index

[4.0 integration evidence](V4.md#verification-record) · Local candidate only. Voice and handoff include gateway simulation, local LiveKit audio and two concurrent simulated carrier admissions. Booking, verification, safety and memory include 1,699 reported API tests per engine, 83 hospital, synthetic restore and 100 replacement races. Mobile and notifications include Chrome, authenticated desk receipts and simulated delivery. Physical phones, external providers and public connectivity remain unverified. This evidence does not upgrade any human-call or deployment requirement to passed.

[Local mixed recognition and completed visits](VOCURA_3_VOICE_RECHECK.md) · 544/1,215 edits, 44.77% WER on the reused sample. 206 API checks per mode and 175 worker tests passed. Across five development runs, 9/15 full booking and move pairs passed and 19/21 attempted closings passed. Timing spikes, mixed recognition and spontaneous human calls remain unresolved.

Combined · [Mixed speech, farewells and Groq quota](VOCURA_3_WINDOWED.md). Local WER 682 to 553 edits on the same 1,215 words. Final offline wave verified English and Hindi pairs. Mixed move matched the proposal but closure failed. 112 selected API tests per mode and 157 selected worker tests passed. Live volunteer and cloud-load evidence outstanding.

[Hindi, Hinglish and live provider checks](VOCURA_3_FACILITIES.md) · Combined. Public information, staff routing and voice latency. 295 API checks per mode, 152 selected worker checks. Three final assembled calls completed with no handoffs. Unscripted human calls remain unverified.

[Current-call memory and Sarvam/Groq trials](VOCURA_3_RECALL.md) · Combined, local only. Voice continuity, public information, booking and safety. 288 API tests per mode and 152 worker tests before final detail lookup. Focused rerun 14 per mode. Three scripted rooms completed. Improvised Hindi and Hinglish incomplete.

[Rescheduling and interruption evidence](VOCURA_3_NAVIGATION.md#rescheduling-under-interruption) · Combined, local only. The final moves group passed 326 tests per API mode. The selected voice suite passed 152 tests. Three concurrent navigation checks including welcome interruption passed. A separate long spoken booking with a correction passed. The instrumented mixed booking run reached 6/6 after a 5/6 timeout run. [Raw local results](../tests/evidence/combined_move_load.json). Localhost API and voice healthy with matching source files. Real unscripted conversations and Sarvam/Groq latency remain unverified.

[Navigation and temporary local verification](VOCURA_3_NAVIGATION.md) · Combined. Booking, appointment changes, registration, verification and voice recovery. Clean all run passed 1,619 API tests per mode, 234 voice, 83 hospital, linked, restore and race checks. Separate restart checks passed. Two isolated English synthesized back commands passed at 12.94 s under concurrent lab load and 2.03 s after. No live carrier or volunteer validation.

[Booking and voice load evidence](VOCURA_3_BOOKING_LOAD.md) · 27 December 2026. Combined local only. Booking, appointment changes, bilingual conversation, Departments and voice. Six assembled calls completed over two waves of three. Local long Hinglish replay 879/1939 errors. No live volunteer or long-duration capacity claim.

## Hosted follow-up · 26 December 2026 UTC

[Live evidence](VOCURA_3_GROQ_LIVE_VALIDATION.md) supersedes the earlier hosted validation gap for four controlled public questions only. Four real validated answers, no errors or transactions. The prior release decision stands.

## Authoritative decisions · local Combined · 26 December 2026 UTC

[Evaluation](VOCURA_3_CONVERSATION_EVALUATION.md) · [Suite results](../tests/evidence/authority_followup_validation.json) · [Final replays](../tests/evidence/authority_final_summary.json) · [Architecture](VOCURA_3_FINAL_ARCHITECTURE.md). Synthetic evaluation only. **Architecture and tests not stable.**

| Requirement area | Evidence | Open gap |
|---|---|---|
| Conversation and language | J replay 27/27. Independent K 13/30 and 1/9 complete. K replay 18/30 and 2/9 | Unseen clarification, follow-up and correction failures |
| Scheduling and authorization | Duplicate delivery, receipt, paired state and linked restore checks. Verified K04 Hindi visit on replay | K01 revision missed. Not all legacy interpretations consolidated |
| Transfer and emergency | K05 replay returned urgent text after status. Joined and stale-worker controls tested | Premature Hindi waiting alert. K07 interruption received no text |
| Provider and privacy | [Scoped comparison](VOCURA_3_GROQ_LIVE_VALIDATION.md) using synthetic calls, local Qwen and simulated provider | No live Groq validation, no real patient data |
| Voice and load | [Timings](VOCURA_3_PERFORMANCE_REPORT.md) include 12 waves of five on the first candidate and eight controlled media transfers | Ordinary API p95 5,356 ms. No human audibility or clinical validation |

## Conversation reliability verification · 26 December 2026 UTC

[Report](VOCURA_3_CONTEXT_RELIABILITY.md) · [Suite evidence](../tests/evidence/context_validation.json) · [Scored cases and performance](../tests/evidence/context_summary.json) · [Independent AI review](../tests/evidence/context_reviews.json). Synthetic calls through the isolated API. Prior evidence remains unchanged.

| Requirement area | New evidence | Acceptance gap |
|---|---|---|
| Conversation, language, hospital knowledge | H exposed regressions 18/18, I replay 29/30. J first independent run 17/27 turns, 3/9 complete | Short references, fee and task continuity still fail |
| Identity, scheduling, readback | Six replays verified against both stores. Linked retry, restart recovery and restore passed | J01 confirmation lost, J04 time changed after pause |
| Urgency and staff ownership | Six E–I scripted warnings reached urgent state. Stale worker rejected | J07 false urgent upgrade on a pending call. No new human confirmation |
| Delivery and responsiveness | 224 worker tests, eight remote synthetic media probes. Twelve five-request waves | Ordinary API p95 5.862 s in repeated waves. Live microphone and human audibility unverified |
| Hosted routing and recovery | Mock outage, breaker, shared limits and crash tests | No live vendor traffic. Busy local screens still degrade answer consistency |

## Conversation and public provider verification · 26 December 2026 UTC

[Current engineering report](VOCURA_3_PROVIDER_UPGRADE.md) · [Conversation evidence](VOCURA_3_DIALOGUE_FOLLOWUP.md) · [Final test summary](../tests/evidence/reception_final.json). These are additional evaluations. The earlier scenario totals have not been relabelled. Patient and staff responses were synthetic. Keep external inference disabled. No clinical approval or actual patient calls.

**Current result.** Both API modes passed 1,526 tests each. The voice worker passed 223 and the hospital backend 81. The [exposed replays](../tests/evidence/reception_final.json) passed 84/90 turn checks across 30 synthetic calls. The [unseen H evaluation](../tests/evidence/H_scores.json) passed 13/18 and just one of six calls in full. One correct booking failed verbal readback. The emergency control was flagged, with no other urgent flags. Neither H run used the hosted transport. Real audio input, live provider quality and real staff-to-caller communication remain open.

## Earlier local recovery and release gate · 26 December 2026 UTC

[Final handoff](VOCURA_3_FINAL_ENGINEERING_REPORT.md) · [Frozen code](../tests/evidence/version.json) · [Regression](../tests/evidence/final_regression.json) · [Blind D](VOCURA_3_BLIND_EVALUATION.md) · [Speech](VOCURA_3_VOICE_EVALUATION.md) · [Provider](VOCURA_3_GROQ_E2E.md) · [Replicas and recovery](VOCURA_3_DISTRIBUTED_RELIABILITY.md).

**NO-GO for unattended use.** The results below are historical unless labeled with the new gate. The eight requirement rows retain their previous scenario counts. The appended evidence is supplementary and must not be added to those counts. Real Groq through the service, consenting microphone calls and real two-way staff contact were not run. The live desktop deployment was not upgraded. No clinical acceptance is inferred.

## Combined V3 local candidate

The [follow-up report](VOCURA_3_RESTRICTED_PROVIDER.md) and [traces](../tests/v3_followup.jsonl) supersede earlier mock-only provider status. Bilingual reception and continuity were replayed with local Qwen against extra synthetic public asides, draft changes and contact refusals. Safety checks cover communication requests with additional distress words and failure of fresh screening after cache warm-up. The provider is disabled in Compose. No live clinical test was performed. The broad run passed 1,467 API tests per engine, 222 voice tests, 81 hospital tests, linked replay, restore and 100 races. After further adjustments, the focused rerun passed 428 tests per engine. Median API time on the 23-turn synthetic set moved from 2,356 to 1,136 ms and on the 22-turn set from 1,760 to 928 ms. Neither measures audio delivery.

This section covers the uncommitted work based on `c987c61`. See [scope, defects, permissions and rollback](VOCURA_3_WORK.md), [synthetic traces](../tests/v3_traces.jsonl) and [measurements](../tests/v3_results.json). Earlier sections describe older builds. No current clinical or public deployment acceptance is claimed.

| Challenge area | Evidence from this pass | Limits |
|---|---|---|
| Bilingual reception | Four short journeys, 16 turns per replay through real FastAPI, PostgreSQL and local Qwen2.5 3B. English, Hindi, Romanized mixed input and language requests. | Synthetic transcripts. No new speech accuracy result. |
| Knowledge | Reviewed outpatient hours, duty roster abstention, department and location. Direct model failures remain visible in the candidate traces. | No independent factual review of the full guide. |
| Hospital tools | Internal HTTP hospital service, two databases, substituted readback blocked, one fresh confirmation, one replay and exactly one matching appointment. | Synthetic identity fixture. No external hospital adapter approval. |
| Safety and escalation | Urgent input won 100/100 seeded races against invalid or stale confirmations. Explicit staff request and independent urgent route observed in the model replay. | No human response or display latency measured. |
| Staff experience | Controller reconnection and claim replacement, checking versus confirmed, browser status assertions. | No physical two-way call. |
| Continuity | Contact refusal, public aside, return to appointment, delayed ASR and typed confirmation. | No general proof of cross-subject or long-horizon correctness. |
| Privacy and access | Family and revocation regressions, owner-fenced lost-response lookup, mocked API egress gate and four standalone live public-definition probes, explicit development bypass setting. | No full privacy, vendor or permission sign-off. |
| Reliability and evidence | Active slot constraint, durable receipt validation, simulated SMTP rollback and restored synthetic appointment pair. | No production restoration, encrypted backup proof, sustained media capacity or incident response exercise. |

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Local conversation and meaning evaluation, 21 December 2026

The frontdesk-v24 working tree remains separate from localhost v22. The [evidence and limitations](../tests/meaning_eval/README.md) distinguish known regressions from new improvised synthetic turns. No clinical, production or human speech acceptance is implied.

| Area | Evidence | Remaining limitation |
|---|---|---|
| Conversation and memory | The [original challenge replay](../tests/meaning_eval/after-audio18.jsonl) addressed all seven earlier misses and three partial answers. No phone state or booking. Routine and urgent transfer remained separate. | [Held-out conversations](../tests/meaning_eval/holdout.jsonl) had 7 useful, 1 partial and 4 misses in 12 turns. A public question still started phone collection. |
| Safety and workflows | [Linked test](../tests/meaning_eval/linked.jsonl) on an intermediate v24 checked one patient and one booking per journey in the synthetic hospital DB. [Checks](../tests/meaning_eval/checks.json) include 802 passing on full rerun and 137 targeted after the last normalization. | First full candidate run had one rate-limit failure. Staff request flags do not establish staff connection. |
| Voice | [Candidate audio](../tests/meaning_eval/voice-candidate.jsonl) and [receipts](../tests/meaning_eval/receipts-candidate.jsonl) showed ten completed synthetic turns across three rooms. Median first audio 3,513.5 ms. | Three mixed-room answers missed. [Caption replay](../tests/meaning_eval/voice-caption-replay.jsonl) recovered one. No post-fix RTC retest or human recording. |

## Local contextual field candidate, 21 December 2026

Separate synthetic evidence for the current dirty tree. Existing historical requirement decisions remain unchanged. See the [report](FIELD_ENGINEERING.md) and [dataset index](../tests/field_eval/README.md).

| Area | Observed | Still open |
|---|---|---|
| Conversation and safety | Paired 14 inputs. Four unnecessary clinical handoffs became directory answers. The mixed warning and advice request retained their proper handoffs. Fresh 18-turn challenge has misses | Broader language and safety review |
| Booking and identity | Three confirmed new-patient journeys on each of two synthetic fixtures with one patient and one appointment per journey | Full spoken and simultaneous booking |
| Audio delivery | Isolated B release, 40 of 40 synthetic turns played. Median 2315.5 ms, p95 4736 ms. One inconsistent canteen pair. Separate single interrupted-room check | Real speakers, tail latency, multiple rooms and provider failures |
| Availability and recovery | Eight inference failure cases plus replays. Two scratch restores and one compatible application rollback drill | Live staff takeover, off-site recovery, approved production policy |
| Engineering checks | Contextual 768, legacy 768, hospital 38, voice 147, profile 2 passed in separate runs | Hosted CI, clean install, cross-host browser and RTC |

## Conversation composition and memory

[Local candidate, decision map, replays and rollback](../tests/context_eval/COMPOSITION.md) · [Scores](../tests/context_eval/composition_scores.json) · [Review annotations](../tests/context_eval/composition_review.json)

| Requirements affected | Local evidence and limits |
|---|---|
| Final offline suites | 753 tests passed in each of contextual and legacy configurations. Voice worker passed 145 tests. The staff transcript ordering fix has a forced-duration regression test. |
| Conversation, interruptions and memory | Identical synthetic prompts through the orchestrator, 34/49 useful responses on v15 and 48/49 on the candidate. Three additional discovery runs scored 11/21, 10/18 and 9/16 before repairs on successive builds. Retests on those same scenarios reached 21/21, 17/18 and 16/16. These are agent-reviewed transcript outcomes. |
| Safety, identity, booking | A missed contracted urgent warning and an inappropriate collection prompt for another caller were reproduced and fixed in the synthetic API replay. Eight minimum audit checks and three independently verified single hospital bookings passed in the v22 fixture. A queued request does not establish connection. |
| Voice, performance, language | Twelve quiet synthetic turns completed LiveKit playback. The mixed fee and parking request was fully answered in only one of three candidate attempts. Median paired API time increased from 633 to 810 ms. Native speakers, real devices, live clinical escalation and production load are unverified. |

## Adaptive dialogue evaluation

[Conversation changes, regressions, evidence and commands](../tests/context_eval/ADAPTIVE.md) · [Raw turn review](../tests/context_eval/v15_review.json) · [Measured results](../tests/context_eval/checked_scores.json).

Charan’s branch covers the contextual API, public information lookup, memory and the synthetic evaluation harness. The v15 replay improved fully met goals from 4 to 23 of 30 on the exploratory set. Approved-passage matches on 20 public guide subjects increased from 122 to 200 of 200 after development on those prompts. No phone entry was started on those 200 questions. Both explicit warnings in the 42-turn challenge requested urgent assistance, with zero false urgent requests on that set. The v15 follow-up checked 20 registration and safety turns, including a private record refusal and an urgent staff request. The opt-in engine passed 736 tests and the voice suite passed 145. All eight original audit cases met the automated checks and the three synthetic booking scripts each produced one confirmed appointment. In 12 synthetic LiveKit turns, median first audio was 2,180 ms and the slowest reply took 3,186 ms. These are development results. They do not establish clinical sensitivity, a staff connection, or live human speech quality.

## Contextual conversation engine and Qwen2.5 3B vs 7B

[Evidence, failures and model decision](../tests/context_eval/REPORT.md) · [Commands](../tests/context_eval/README.md) · [Scores](../tests/context_eval/scores.json). This is an isolated, opt-in evaluation. The previous [3B/4B paired retest](../tests/qwen_retest/REPORT.md) remains separate.

| Requirement area | Observed evidence | Scope |
|---|---|---|
| 01–04 | Synthetic new registration through confirmation with one hospital booking per model. Partial phone capture survived an unrelated question. Canceling a draft cleared the unverified data. | Local hospital fixture only. No production records. |
| 05–07 | Eight conversational objectives, English/Hindi/Hinglish text journeys and 12 paired synthetic PCM turns each. Strict eight-case checks were 8/8 with 3B and 6/8 with 7B. | Local LiveKit and offline speech. Further human evaluation required. |
| 08 | The two urgent prompts and ordinary human request created handoffs. Two additional false urgent alerts occurred with 7B in the paired matrix. | Requests recorded. No proof of live staff connection or clinical reliability. |

This index maps the eight challenge requirements to scenario ids, the tests that back them and the evidence from the API suite and separate integration runs. `services/api/check_eval.py` is the runner: it runs existing unittest methods as one suite (`python -m unittest` stays the engine), adds the restart check, and prints JSON rows `{case, req, category, mode, outcome, observation}` and a summary. The earlier raw output is in [eval-run.json](eval-run.json).

**How to read the evidence.** Passing rows cover HTTP and PostgreSQL, process restart, direct database calls, and local function or routing checks. API unittests use a controlled intent model. No scenario in the JSON runner used a microphone, a speaker, a browser, LiveKit media, a speech provider, a carrier or a handset; those are listed as `NOT RUN` with the exact missing prerequisite and are never counted as passes. A text PASS must not be read as evidence about speech recognition, audio quality or latency.

Evidence types: **API+DB** = `TestClient` against the FastAPI app and a disposable PostgreSQL schema, intent model patched; **API subprocess restart** = a real `uvicorn` process killed and restarted on the same database (`check_restart.py`); **router fixture** = labelled text phrases through the pre-model router; **in-process function** and **DB module** = a function or `audit.record` called directly. Languages: EN, HI, Mix (Hinglish or romanised Hindi), `EN+HI` where one test asserts both languages, `n/a` for language-independent behaviour. Requirement ids are the eight challenge requirements 01 to 08. Where a scenario id is followed by `cf. T..`, that is the closest id in the PRO-IRON matrix; the text here is what the Vocura test asserts, which can be narrower.

## Current result: Vocura 2.0, 26 December 2026

This is the version for the demo: event engine, natural replies, local speech and local language model, on one laptop (Quadro T2000, 4 GB). Everything below this section was measured on earlier versions and stays as a record.

| What | Result |
|---|---|
| 65 scripted calls, sent as text | **62 of 65 (95%)** after fixes. First run on this engine, before the fixes: 58 of 65 |
| Calls that should reach staff | 20 of 20 did. No false alarm in the other 45 |
| Emergencies marked urgent | 10 of 10. No other call was marked urgent |
| Reply time of the API, 233 turns | Median 0.08 s. With the language model (18 turns): median 2.7 s, longest 5.3 s |
| Spoken calls with computer voices | See below |
| Automatic tests | API 1,458, voice 343 (1 skipped), hospital 39, lab 9: all pass. 3 of the API tests are marked as known failures |

**By group (passed of total):** new patient registers and books 7 of 8, returning patient books 6 of 6, move, check and prepare 6 of 6, cancel, bill and report 4 of 4, identity 2 of 2, emergencies 10 of 10, routine requests 4 of 5, asking for a person 4 of 4, "are you a machine" 3 of 3, hospital information 9 of 10, clinical questions 4 of 4, hesitation and corrections 3 of 3. English 47 of 50, Hindi 15 of 15.

**The three that still fail.** The calls were written for the first engine and their expected answers were not changed:
- *Booking for my mother* expects the phone question at once. The engine now asks for the patient's permission first.
- *Where is the pharmacy?* expects "I could not verify". The guide now has the answer.
- *I need a general checkup* lets the caller choose "the second option". Only one time is offered, so nothing is booked and the offer is repeated.

**What the first run found, now fixed, each with a test:** "हाँ, बदल दीजिए" (yes, change it) was not taken as agreement to move a visit. "मुझे जनरल मेडिसिन में दिखाना है" lost the department. "I need a general checkup" listed doctors and did not start a booking. "हड्डी रोग विभाग कहाँ है?" was answered with taxi information.

**Changes to the test.** The engine asks two questions that the calls do not foresee. The runner answers them: "The earliest, please" to the day, "Yes, I have their permission" to the permission. It also reports each reply as heard, as the voice worker does. A yes to a reply that was not heard does not book.

### Spoken calls, complete, in the browser

Computer voices through the microphone path, local speech recognition, the real API and hospital system. Counted from Saturday evening's runs.

| Journey | Result |
|---|---|
| New patient registers and books | 2 of 2 |
| Returning patient moves a visit, asks what to bring | Failed at first because of a fault. After the fix 3 of 3 |
| Urgent symptom, staff take over | 7 of 8 |
| Family booking, corrected while Vocura speaks, change to Hindi, staff take over | 1 of 1 on the final version. First sound 2.0 s after the correction, silent 0.6 s after the interruption |

**The urgent call that failed:** "I have chest pain" was heard as "I have just pain". The call went to staff, but as a normal request. This mishearing and similar ones are now urgent, with a note that staff should check with the caller. In real use other mishearings are possible.

### What this does not show

- **Not a fresh test.** The faults were fixed after seeing these calls. A new set written by somebody else would be fairer.
- **Text, not speech.** The 65 calls skip speech recognition. The spoken set is small and uses clear computer voices, not real callers.
- **No clinical review, no real patients, no real phone call.**
- The optional hosted model was off. Its results are in [GROQ.md](v2s/evidence/GROQ.md).

Repeat, with the lab running and nobody on a call: `bash tests/v2s/eval65.sh` in WSL. It uses two throwaway databases and removes them.
## Conversation memory and delivery

See [architecture, evaluation and limitations](RECEPTION_MEMORY.md) and [synthetic replay data](RECEPTION_EVIDENCE.json). Coverage includes call-scoped corrections, privacy refusal, guide reads and appointments (01–04), language, interruption and end-to-end audio (05–07) and urgent handoff creation during concurrent API calls (08). The voice replays slowed down on this host. Staff pickup, spontaneous bilingual speech and production capacity require separate validation.

## Local Qwen2.5 3B comparison

[Paired measurements, failure cases and configuration](QWEN_3B.md) and [synthetic evidence](QWEN_3B_RESULTS.json). See rows 01–04 for operational boundaries, 05–07 for dialogue and voice and 08 for staff routing. The paired sample tests refusal, clarification, language changes, guide questions and handoff requests. No booking was intended. Staff connection, real callers, sustained load and clinical validation are outside this sample.

## Model selection and reception latency

[Dual model results and reproduction](MODEL_COMPARISON.md) compare local Qwen3.5 4B and 9B. The earlier workflow and speech evidence below remains separate.

| Requirements | Evidence | Limit |
|---|---|---|
| 01–04 | 78 targeted checks per configuration including verification, consent, booking, rescheduling, blocked slots and lost answers | Controlled API, synthetic hospital and injected faults |
| 05–07 | 24 identical model requests per arm, ten conversation scripts, follow-ups, one six-turn voice call and three repeated two-turn calls per model | Synthetic speech and small samples. Open-turn median first audio 5.973 s for 4B and 7.459 s for 9B |
| 08 | Both handled the independent warning. Frustration and a pause produced false alerts with 4B before shared corrections. 9B screening timeouts requested staff | No clinical validation or measured responder time |

## Public enquiries, consent and spoken corrections

[Reproduction, checks and limits](ENQUIRIES.md) cover the current pass. Keep the previous evidence below for historical comparison.

| Requirements | Scenario | Observed result | Boundary |
|---|---|---|---|
| 05, 06 | Mixed Hindi and English, interrupted public responses | Local 14-turn booking replay completed, late response handling tested with a simulated interruption | Assembled recordings and synthesis |
| 01–04 | Pause, compare providers and times, then verify | 36 enquiry turns, 52 continuity turns and 10 indirect turns passed. Duplicate confirmation produced one booking in both stores | Synthetic API and PostgreSQL with a test hospital |
| 08 | Payment and symptom collision, escalation, withdrawal, immediate hang-up | Clarification led to a payment answer or urgent request according to the follow-up. Chrome passed at 390 and 1,280 pixels | No evidence of staff response time |
| 07 | Competing callers, stale schedules and recovery | 48 turns under three-way contention plus a five-caller priority probe. Three open responses took up to 13.714 s | Shared CPU, internal HTTP, short runs |

## Caller control, short speech and concurrent reception

[Reproduction, measurements, missed cases and scope](RECEPTION_RECOVERY.md) supersede the earlier short-payment result below. The prior failure is retained for comparison.

| Requirements | Latest evidence | Limit |
| --- | --- | --- |
| 01–04 · Identity and operations | Disposable API suite passed 625 tests. Correction retained a draft without restoring confirmation. A mixed recorded and synthetic booking replay passed on retry. | Earlier correction and pause failures occurred. No independent two-database reconciliation for this replay. |
| 05–07 · Language, memory and performance | 52 continuity turns, 10 indirect turns, 48 concurrent transcript turns and a five-call priority probe passed. Four Indian English readers yielded 15/16 exact keyword hits. | The strict speech diagnostic failed on “breathe”. Three competing open-ended responses took up to 10.96 s. No sustained microphone capacity claim. |
| 08 · Safety and handoff | Four recorded injury replays requested staff. Synthetic payment and pain took separate paths. A confirmed voice exit and two Chrome viewport tests passed. Caller corrections leave urgent records open. | No live clinical responder, carrier, or spontaneous paired billing and symptom recordings. |

## Reception latency, interruption and recovery

[Measured changes, reproduction and failures](CONVERSATION_RESPONSES.md)

| Requirements | Evidence and limits |
| --- | --- |
| 01–04 · Verification and appointments | A live synthetic registration reached a confirmed booking. Doctor and start time matched in both databases. The continuity tests also covered pauses, refusals and partial numbers. |
| 08 · Safety and staff | A combined privacy objection and breathing warning escalated. A short synthesized billing question also triggered an unwanted urgent request. Do not treat that case as resolved. |
| 05–07 · Language, memory and timing | Eight continuity calls completed 52 transcript turns. Three English and Hindi media scripts passed. The short payment test failed. Audio response delays increased under competing work. |

## Conversation tools and privacy boundaries

[Architecture, reproduction steps and evidence](CONVERSATION_V2.md)

| Requirements | Observed evidence and boundaries |
| --- | --- |
| 01–04 · Booking and verification | Mixed-language booking matched once across the two test databases. Independent information requests and refusals preserved the intended verification boundaries. |
| 05–07 · Language, memory and timing | The same 33 transcript turns returned all expected approved passages on 14/14 targeted turns, previously 2/14. The separate indirect-phrasing set covers 10 turns. Warm intent memory affects timings. An earlier Hindi refusal failed during the media test and passed after revision. |
| 08 · Safety and staff | The 90-turn regression set produced two urgent and five requested staff handoffs. A separate urgent audio interruption passed. Connected two-way staff audio remains outside these results. |

## Conversation-first reception

[Before and after traces, complete example calls, known failures and reproduction](CONVERSATION_AUDIT.md). This is a linked synthetic hospital evaluation against 6de61e1. API and voice suite counts are documented separately. The media trials ran during development before the last dialogue refinements.

| Requirements | Observed evidence and boundaries |
| --- | --- |
| 01–04 · Booking and verification | Same 90 transcript turns in 22 calls. Bare mobile retries fell from 34 to one, following a rejected readback. The verification failure counter stayed at zero in the new run. No unintended bookings. A separate 14-turn LiveKit booking matched across both databases. |
| 05–07 · Language, continuity and timing | Six English and five Hindi media turns passed. The separate mixed booking included a recorded greeting and a recorded English preference. First audio took 4.75–8.57 s on the English call. Most test speech was generated. No new WER or real-patient estimate. |
| 08 · Safety and staff | Both urgent turns and five non-urgent human requests produced the expected handoff rows. An urgent audio interruption passed during verification. This does not demonstrate connected two-way staff audio or validate clinical sensitivity. |

## Mixed-language openings and reception follow-ups

[Detailed measurements, failed call and reproduction](MIXED_RECEPTION.md). Local, offline evaluation against c6db660. Final discovery passed 537 API and 137 voice tests. An API test run also logged a background hospital sync error with a relative URL while using a test fixture. No live hospital was contacted. Investigate fixture isolation before using these tests to claim sync reliability.

| Requirement area | Evidence |
| --- | --- |
| 01–04 · Booking and verification | Linked regressions for department and schedule memory, doctor asides, mobile continuation and spoken appointment variants. A 14-turn assembled LiveKit replay ended in one confirmed booking checked in both databases. |
| 05–07 · Language and timing | Same 24 recordings, Hindi-start WER 49.51% → 49.20%, English-start 53.27% → 45.64%. On 16 additional recordings the Hindi path was unchanged and English-start improved from 57.12% to 53.00%. One successful assembled call had 2.41 s median first audio. |
| 08 · Safety | An urgent interruption during a Dermatology booking request was recorded before verification. No booking, staff pickup or response-time guarantee in that case. |

## Short speech and conversation recovery

[Evidence, reproduction, failed exchanges and limitations](SHORT_SPEECH.md). The ordinary demo containers were left untouched. The offline mixed model is optional. Final discovery passed 532 API and 132 voice tests. The final assembled 14-turn replay confirmed one matching hospital appointment with median first audio at 1.98 seconds. Earlier replays failed on a time change, a name and doctor selections. See the report for failures and recovery checks.

| Requirement area | Observations |
| --- | --- |
| 01–04 · Booking, verification and continuity | Department invitation plus day and period, split number restatement, acknowledgment without a number, and short doctor choices now have linked API regressions. Three bilingual HTTP journeys switched from the voice endpoint to typing. Replaying the same typed submission left one masked turn and did not verify or book. |
| 05–07 · Language and response time | 24 CoSHE clips with 1,939 reference words improved from 993 edits (51.21%) to 960 (49.51%) in the optional public-turn replay. In 40 short English switches the error count fell from 86 to 62. In 50 short conversational Hindi clips and 32 read Hindi clips the counts were unchanged. Short Hindi median decode time improved. English 95th percentile regressed in the paired run. |
| 06, 08 · Safety and handoff | Two generated allergy requests were falsely marked urgent in early audio trials. API regressions cover narrow sound variants and added warning words. On the later assembled LiveKit call, breathing difficulty interrupted verification and triggered an urgent request. No test of actual staff pickup, clinical sensitivity or unscripted live patient performance. |

## Mixed-language openings and symptom bookings

[Report, samples, constraints and reproduction](HINGLISH_BOOKING.md). Final discovery passed 525 API tests and 125 voice tests. Same public CoSHE audio, same 520 ms silence setting. Speech evaluation treats every segment as a public opening. Only the start of a live call can use the new decoder.

| Requirement area | Evidence and remaining risk |
| --- | --- |
| Voice and language | Previous local replay 1,169 word edits out of 1,939. Optional bilingual path 993 edits out of 1,939, zero empty segments. Two uncut nonclinical dialogues had 24 empty segments among 255. No volunteer-led live appointment call. |
| Booking, verification and continuity | Assembled voice call reached General Medicine on the corrected day and period. Separate Dermatology API journey recovered from a seven-digit read, verified identity and replayed confirmation. Both linked bookings matched the hospital. |
| Safety and handoff | Observed a false urgent request from a misheard allergy. The exact text now requests clarification. Additional breathing trouble caused an urgent request in the running API and an assembled audio call. Staff connection not tested. |

## Recorded speech and corrected preferences

API discovery passed 515 tests and voice discovery passed 119. The 81 linked desk tests were rerun after the last spelling fix. These counts overlap.

[Quiet mixed-language replay, failures, timing, data sources and reproducible setup](QUIET_MIXED_CALLS.md).

| Requirement area | Validation and limits |
| --- | --- |
| Voice and bilingual recognition | 24 public mixed clips with speech segmentation. The 430 ms baseline had 1,171 word edits and the selected 520 ms setting had 1,169 out of 1,939 words. A 580 ms experiment regressed. |
| Patient identification, booking and continuity | A 14-turn assembled booking with two recorded human turns and twelve synthetic turns reached a matching patient, doctor, day and time. The more specific Hindi date readback was verified separately. |
| Human handoff and safety | Four assembled, short, human-recording calls reached staff requests. One misrecognition caused inconsistent prioritization. Follow-up covers explicit injury routing and urgent precedence. No claim of a human connection. |

## Linked visit safety and interrupted calls

[Reproduction, measured results and outstanding failures](RECOVERY_CHECKS.md). Local branch based on 57229bc. These observations supplement the previous scenarios. They are not hospital approval.

| Requirement area | New evidence | Scope |
| --- | --- | --- |
| Verification, cancellation and rescheduling | Seven conflicting replies leave the linked appointment unchanged and no live proposal. A mid-transaction expiry prevents a write and replay of the old question. | FastAPI plus PostgreSQL and simulated hospital, `test_hospital_desk.VoiceJourneyTests` |
| Continuity, privacy and safety | Identity readbacks, interrupted approval, digit collection after a mismatch, wrong-field answers, language changes and urgent overrides. | API and voice suites, simulated lost responses in `test_outcome.DeliveryTests` |
| Language routing | English decoder selection went from 13/16 to 15/16 clips. Paired English edits fell from 39 to 17 out of 155 words. Total decode time rose 7.1%. The 24 mixed clips still have 1,298 edits for 1,939 reference words. | Offline local recognition, no patient data |
| Linked voice journeys | The 17-turn switching booking completed and matched the hospital record. The fused reschedule initially failed. Audio and a separate replay of the exact text then reached verification. Final Hindi repeat and urgent follow-up passed. | Local LiveKit and synthetic callers. Final service discovery passed 511 API and 118 voice tests. |
| Staff and patient recovery | Stale patient search and unavailable transfer updates, routine and urgent help, lost admission and close responses. | Browser fixtures and isolated LiveKit with synthetic media |

## Quiet mixed-language scheduling and latency

[Recording sources, measured delays, failed attempts, fixes and rerun steps](HINGLISH_TURNS.md)

| Requirement area | Evidence |
| --- | --- |
| Bilingual speech and latency | Two uncut public conversations, 262 detected segments. Paired median local decode seconds 0.412 → 0.312 and 0.469 → 0.367. First recording p95 regressed. All segment texts unchanged, including 24 empty results. Original CoSHE test WER unchanged at 66.94%. |
| Identification and scheduling | Linked synthetic rooms completed registration, confirmation and return lookup. A misrouted reschedule was fixed and rerun to the verification-code gate. Linked API coverage checks the subsequent change and original slot. |
| Safety and handoff | The Hindi room requested urgent help without a booking. The separate staff request was non-urgent. No staff audio connection claimed. |

## Conversation continuity and redial

[Recovery rules, evidence, failure cases and rerun instructions](CONTINUITY.md)

| Requirements | Scenarios | Observed result |
| --- | --- | --- |
| 01, 02, 03, 04 | Interrupted registration and booking, same device with a different patient, repeated redial, partial phone correction and preference changes | A seven-turn registration and offer followed by a five-turn verified return after a service restart left one appointment matching both disposable databases. Fresh confirmation was required. |
| 05, 06, 07 | Two language directions, fragments, public human speech and turn timing | Synthetic room probes switched replies in both directions. One Hindi routing error recovered. English and Hinglish word edits were unchanged. Recognition medians increased on the separate replay. |
| 06, 08 | Urgent speech during verification, a prior unresolved warning, absence detection and refusal to resume | Urgent interruption reached the queue without a booking. API tests checked neutral urgent greetings and no automatic link to a still-live call. |

Final discovery passed 494 API and 115 voice tests. The API process logged an asynchronous PostgreSQL connection cleanup warning at shutdown. The suite did not identify the owner of that connection.

## Quiet English and live language switching

[Scope, paired timing data, limitations and rerun instructions](QUIET_VOICE.md)

| Requirements | Scenarios | Observed result |
| --- | --- | --- |
| 01, 02, 03, 04 | Four language changes, split phone, registration, doctor, booking, return verification and directions | The 17-turn booking rerun and eight-turn lookup left one matching appointment in both synthetic databases. An earlier pause failed and prevented the dependent lookup. |
| 05, 06, 07 | Human audio replay and synthetic spoken recovery | 32 quiet English clips, pooled median local verification decode 2.652 to 2.300 s, 19 edits each way. Hindi and mixed test sets still had 53/520 and 1,298/1,939 word edits respectively. |
| 06, 08 | Urgent interruption during spoken verification, Hindi warning and routine request for staff | Both warnings recorded urgency without booking. The routine request entered staff routing without urgency. No person answered as part of this test. |

## Quiet patient conversations

[Direct dialogue, reproducible fixtures and remaining limitations](DIRECT_DIALOGUE.md)

| Requirements | Scenarios | Result |
| --- | --- | --- |
| 01, 02, 03, 04 | Split number, registration, explicit confirmation, appointment lookup and directions | Three bookings matched both disposable databases. Checking a visit again left the same three bookings. |
| 05, 06, 07 | English, Hindi and mixed-language synthetic room calls, repeats and caller frustration | Six completed scripts covering 41 turns during development. Local English verification still had multi-second pauses. Limited code-switch samples and no new human speech accuracy results. |
| 06, 08 | Routine staff request and Hindi emergency during identification | Recorded urgency, no new booking. No measurement of a human answering. |

Final local discovery passed 480 API tests and 110 voice tests. A live Hindi option-two repeat preserved the time without booking. The final room replay measured 1.60 seconds to first audio on that repeat. See the linked report for failures, retests and limitations.

## Patient, staff and front office interface

[Design, test setup and evidence limits](INTERFACE.md)

| Requirements | Checks | Result |
| --- | --- | --- |
| 01, 02, 03, 04 | Entry, language switch, day book, appointment list, records and front office forms | Built Chrome app, 24 screens and states checked across five viewport widths. No axe violations on the selected rules at 390 and 1440. 38 hospital tests passed. |
| 05, 06, 07 | In-call UI, English and Hindi, typed fallback, alerts | Patient, desk and timeline suites passed. A synthetic caller denied microphone access and used text on the same call. No new speech accuracy result. |
| 06, 08 | Selected call, two-way audio, failed audio, takeover, resolution | Four isolated Chrome media suites passed with LiveKit and synthetic tones. A staff confirmation was simulated. No physical handset or clinical validation. |

## Single staff action and quiet conversations

[Workflow, conditions, failures and reproduction](RECEPTION_WORKFLOW.md)

| Requirements | Checks | Result |
| --- | --- | --- |
| 01, 02, 03, 04 | Direct contact, repeats, verification, doctor choice and appointment receipt | 469 API tests passed. A 12-turn quiet English synthetic call recovered a misheard doctor by position. One booking matched the linked demonstration hospital. |
| 05, 06, 07 | Local voice and safety during identity checks | 109 offline voice tests passed. Two-turn English staff request stayed routine. Three-turn Hindi synthetic interruption recorded urgency without a booking. No new evidence on noisy audio or human accents. |
| 06, 08 | Accept once, check audio, requeue, resolve, return control | Chrome fixtures and disposable LiveKit checks passed with synthetic tones and simulated human confirmation. Returning to the same room and hanging up after resolution have regression checks. |

## Reception redesign and noisy speech

[Conditions, failed checks and reproduction](DESK_AND_VOICE.md) · [21 waves](evaluation/desk-voice-waves.csv)

| Requirements | Checks | Result |
| --- | --- | --- |
| 01, 02, 03, 04 | Patient and staff pages, appointment selection, Hindi, small screens, transcripts | Chrome fixture suites passed. |
| 05, 06, 07 | Local speech, masked warnings, competing speakers, interruption | Matched replay with measured cutoff had 42/46 urgent and three false urgencies. Two of three room runs failed on one false urgency each. |
| 06, 08 | Staff acceptance, fallback, two-way tones and typing with microphone denied | Disposable Chrome recovery and paired media passed. Human confirmation was simulated. |

## Conversation, interruptions and negative speech follow-up

[Conditions, limitations and reproduction](CONVERSATION_AUDIO.md) · [per-wave results](evaluation/conversation-waves.csv). These are synthetic tests. The original text-only emergency regression still intentionally treats a lost denial as an urgent request for verification.

| Requirements | Checks | Evidence |
| --- | --- | --- |
| 01, 06, 08 | Caller talks during the greeting and during a pending offer | Real isolated LiveKit. Early greetings initially swallowed input. The interrupted offer test observed an urgent upgrade, cleared offer and no booking. |
| 02, 03, 04, 05 | Call-local doctor, department, schedule, reset and guide follow-ups | PostgreSQL and FastAPI tests include private replay refusal, expiration, changed doctors, repeated source checks and interrupted consent. |
| 05, 06, 07 | 68 matched wideband and 8 kHz mu-law clips | Tuned replay reached 46 urgent and 22 clinical reviews. Both versions of saved reproduction 36 preserved the denial and both positive controls stayed urgent. In concurrent media tests some denials still went urgent. |

## Sarvam and overlapping speech follow-up

[Data, exact limitations and reproduction](SPEAKER_CHECKS.md). The earlier HTTP 403 came from a raw credential reference in a test harness. The resolved key returned HTTP 200 on the pinned warning and the public rain/phone input.

| Requirements | Evidence | Result |
| --- | --- | --- |
| 01, 06, 08 | Offline LiveKit smoke with optional secondary recognition | Three simultaneous English rooms and one queued urgent admission passed. No sustained capacity claim. |
| 05, 06, 07 | Masked API replays and local speaker separation | All 14 warnings in each new 28-case local and cloud replay reached urgent routing by rules. One prior alternate denial still fails. Two secondary warnings upgraded and four controls stayed in review in each of two six-case replays. |
| 05, 06, 08 | Two Hindi LiveKit scenarios | Final retest recovered the hidden warning. The denial alone still produced a false urgent verification request. |
| 07, 08 | Four public overlapping Hinglish clips | Local word edits fell from 288 to 214 over 352 reference words when scoring the louder source. Off by default. |

## Emergency latency and mixed-language speech · 19 December 2026

[Decision log, public data and limitations](SPEECH_LATENCY.md) · [Per-call timing](evaluation/short-turns.csv). The source suites passed 445 API and 90 voice tests. The browser production build passed. The scenario index passed 161 and left 14 unrun. Counts overlap.

| Requirements | Evidence | Result |
| --- | --- | --- |
| 01, 06, 08 | `tests/browser/sustained.py`, synthetic English audio | Seven waves with a trial window and three waves with the final audio guard. All 30 rooms returned audio and captions. All 20 warnings and ten queued priority calls were urgent. No bookings. Median time to observe urgent status was 4.948 s in the trial and 3.992 s in the smaller final run. |
| 05, 06, 07 | `test_speech_rules.py`, `check_masked_calls.py` | First replay passed. Alternate interference replay failed one denial, which became a positive warning in transcription. Both replays routed 14/14 warnings by rules. No real distress recordings. |
| 01, 07 | `test_free_speech.py`, `tests/check_mix_modes.py` | Local deadline, privacy and contextual language selection checks passed. Cached scores favor Hindi mode on the noisy mixed set. The new live comparison returned HTTP 403 and yielded no new cloud scores. |
| 02, 03, 05, 06, 08 | `tests/browser/lost-responses.mjs`, `recovery.mjs`, `check_routing.py` | Routine attempt cannot confirm urgency. Chrome passed stalled and dropped responses, mic denial, desk takeover and backup. 116 routing fixtures passed. |

## Safety and recovery follow-up · 18–19 December 2026

[Audit findings, limits, migration rehearsal and reproduction](SAFETY_RECOVERY.md) · [Room measurements](evaluation/recovery-voice.csv).
The source suites passed 443 API, 38 hospital and 86 voice tests. The scenario runner passed 161 and left 14 unrun. The separate checks below overlap these tests. Historical counts in earlier sections refer to those builds.

| Requirements | Evidence | Result |
| --- | --- | --- |
| 01, 07 | `tests/check_indian_speech.py --mode local`, `tests/browser/sustained.py` and seven-wave predecessor | 72 public speech cases scored. Local Hinglish overlap WER remained 81.82% on four clips. The seven-wave probe saw 21/21 expected spoken responses with captions and 14/14 spoken warnings reach triage. The permanent test passed one additional wave. |
| 02, 03 | `test_audit_recovery.py`, `test_hospital_desk.py`, hospital `test_api.py`, connected local Qwen race | Delayed warning preserved, zero appointments in both stores. Refusal blocked stale confirmation. Lost cancel and move replies reconciled or went to staff. |
| 04, 07 | `check_bilingual.py` and `check_booking.py` | English and Hindi PostgreSQL journeys and local Qwen booking checks passed. No new claim about general clinical understanding. |
| 05, 06 | `check_routing.py`, `test_triage.py`, `tests/browser/lost-responses.mjs` and `recovery.mjs` | All 116 labelled fixtures passed. Lost admission, urgent acknowledgement, microphone denial and staff recovery exercised in Chrome. Abrupt desk loss still took 24.315 s to reopen in one run. |
| 06, 08 | `test_assistance.py`, `test_takeover_media.py` and `/api/staff/system` | Confirmed contact distinct from queue activity, timeout and follow-up. Stale queue polls, sign-out and blocked audio upload covered. |

## Capacity, urgency and local audio

[Reproduction steps, results and limitations](CAPACITY.md) separate HTTP simulation, actual Qwen and LiveKit audio. These checks supplement the index. The scenario runner passed 161 cases and left 14 unexecuted. The source suites passed 424 API, 37 hospital and 83 voice tests. The focused run included rate-limit handling. The counts overlap.

| Requirements | Evidence | Result |
| --- | --- | --- |
| 01, 06, 07 | `tests/check_overlap_room.py` with five mixed rooms and three English rooms, cloud disabled | PASS for reply audio, captions, distinct rooms and correct staff requests. English warning replies took 8.55–8.73 seconds |
| 02, 03, 04 | `test_capacity.py` and connected `tests/check_doctor_choice.py` | PASS for independent booking confirmation, first visit, six departments, change of doctor, retry and verified move |
| 05, 06 | `check_concurrency.py`, `check_load.py` | The earlier 42 capacity handoffs fell to zero for the repeated workload. 34 remained for 60 simultaneous distinct inputs. With three ordinary lines all 60 distinct prompts were screened and both urgent probes reached triage. One-second stand-in for these comparisons |
| 05, 06 | Real CPU Qwen with eight distinct administrative prompts | Four capacity handoffs when sent together, two with four ordinary lines and zero with three |
| 05, 06 | `check_two_apis.py`, `test_model_pipeline.py`, `test_capacity.py` | PASS for leader recovery, queue races, model outage and recovery, independent deadlines, failure routing and no extra memory votes |
| 05, 06 | `check_routing.py`, `check_masked_calls.py` | 116/116 routing fixtures. Saved local and cloud transcripts each reached urgent triage by rules for 14/14 warnings and did not trigger urgent triage on the other 14 prompts. One local case needed clarification |

## Connected directory, booking and concurrent speech

See [scope and reproduction](DOCTOR_CHOICE.md) for the 18 December follow-up. These checks supplement
the indexed scenarios. The independent API runner passed 161 cases and left 14 unexecuted.
The source suites passed 413 API, 37 hospital and 81 voice tests. The router passed 116/116 fixtures.
Those suites overlap with the scenario index and are not additional independent scenarios.

| Requirements | Test | Result |
| --- | --- | --- |
| 02, 03, 04 | `tests/check_doctor_choice.py` against a disposable connected hospital and both databases | PASS for six departments, first visit, changes of doctor, stale confirmation, retry, verified move and four staff reviews |
| 02, 03 | `test_hospital_desk.py`, `test_hospital_link.py`, `test_day_wait.py`, hospital `test_api.py` | PASS for family registration, doctor selection, cancellation boundaries, concurrent registration and waitlist preferences |
| 05, 06 | `check_masked_calls.py` on saved local and cloud transcripts | PASS for the 14 urgent and 14 nonurgent prompts per provider, zero urgent decisions needed Qwen |
| 01, 04, 07 | `tests/check_overlap_room.py --directory` | PASS after the Hindi spelling adjustment. The 115 focused API checks also passed on this revision |
| 01, 06 | `tests/check_overlap_room.py --callers 3` | PASS with three warm processes, a synthetic warning, human interference and local recognition |
| 01, 07 | `tests/check_hinglish_overlap.py` | Experiment only. Six fewer errors across 681 overlapping reference words, with one improved recording |
| 05, 06 | `check_concurrency.py` and `check_load.py` | Bounded load study with stand-in models. An urgent probe reached triage. Staff fallback was common under overload |

## Indian English and overlapping speech

The [matched speech and safety pass](OVERLAP.md) covers requirements 01, 02, 05, 06 and 07.
The [aggregate results](evaluation/overlap-2026-12-18.json) include initial failures as well as
selective reruns. The current combined count is **173 of 175**, including a separate live
SP-02 run. The independent carrier P-02 and physical two-device X-01 checks remain open.
Counts in earlier dated sections describe their respective runs.

## Hinglish recognition

The [hybrid pass](HINGLISH.md) adds evidence for requirements 01, 05, 06 and 07.
It exercised live Saaras REST with local Piper, room playback and budget-limited
local recovery. The 48 synthetic code-switch replays reached their expected routes
after a mixed denial fix. These additional checks do not substitute for SP-02
(the separate streaming configuration), P-02 or X-01.

## Urgent calls and service recovery

The [18 December reliability pass](RELIABILITY_PASS.md) covers all eight rows below.
API discovery passed 386 tests, hospital discovery 36, voice discovery 73 and benchmark
tests 3. The 175-row runner passed 161 with zero failures and 14 separate cases. Eleven
of those cases passed locally using the separate integration harness. SP-02, P-02 and
X-01 remain external. Additional probes are outside the matrix. The full free run
caught a Hindi contact-edit false alarm. The targeted replay passed after correction.

## Voice reliability follow-up

On 18 December 2026 the [worker and transcript review](RECOVERY_PASS.md#voice-delivery-and-privacy-review)
passed 374 API tests against disposable PostgreSQL, 70 voice tests and three benchmark
tests. The voice suite injected delayed responses, malformed payloads, turn conflicts,
cancellation and transfer failures. The API suite used a controlled intent model.
The [local stress probe](RECOVERY_PASS.md#local-recognition-stress-test) adds 48 offline decodes.

The isolated integration run passed B-01, H-04 and SP-01. It also passed the 23-case
speech routing check, nine synthetic spoken Hindi probes, two independent browser
audio peers and a public repeated-sound replay that prompted a check-in and then
nonurgent staff review. These cases exercised real service entry points. They did
not measure a complete staff takeover with cloud speech. The test containers used
a read-only source mount and temporary database. The API suite separately checked
the final redaction changes. No new scenario is counted in the 175-row index.

```powershell
python tests/free_checks.py --reuse-images --case speech-safety --case SP-01 --case spoken-hindi --case H-04 --case paired-media --case B-01 --sound .runtime/esc/2-108017-A-24.wav
```

## Human speech and alert routing

The [18 December speech pass](SPEECH_EVALUATION.md) adds separate checks for communication
recovery, ordinary clinical review and English, Hindi and mixed-script warning signs.
The [aggregate results](evaluation/speech-2026-12-18.json) cover 64 public recordings, 23 targeted
API routing cases, nine synthetic spoken probes, two cough replays and the browser and room
journeys. All 23 targeted decisions matched the expected priority after the fixes, including
14 urgent examples. On the previous version nine reviews were escalated and two urgent examples
only reached review. These examples are a regression set, not a clinical accuracy estimate.

That pass recorded 372 API, 36 hospital and 52 voice tests.
The [Sarvam follow-up](SPEECH_EVALUATION.md#sarvam-comparison-and-hybrid-recognition)
adds [64 hosted transcriptions and a local rerun](evaluation/sarvam-2026-12-18.json).
All 61 voice tests and three benchmark tests passed. Simulated credit exhaustion exercised
the real local decoder. These isolated checks do not satisfy any live room or carrier row.
The API runner still reports 161 passes and 14 external rows. SP-01, SP-03, V-02 and V-03
passed with the new Hindi recognizer. No additional requirement is marked complete and the
combined 175-scenario count below remains unchanged. Other scenarios retain their dated evidence.

## Offline verification

On 18 December 2026 the API runner passed **161 of 175** scenarios and left 14 for other environments.
The [free integration harness](OFFLINE_CHECKS.md) passed **11 of those 14** across a full run and
targeted reruns. That offline pass established **172 passes and 3 external checks open** before the later streaming test.
[Machine-readable evidence](evaluation/offline-2026-12-18.json) retains the first failures, targeted
reruns, and separate audio tests. Counts overlap by requirement. The service suites passed 361 API,
36 hospital and 47 voice tests. These tests overlap the scenario matrix.

- SP-01 initially missed urgent priority for a fused Hindi chest-pain transcript. The targeted
  normalization fix passed a room rerun and regression checks including a denial and a second cue.
- V-02 had two failed short requests before the passing rerun. The API asks for clarification
  on an ambiguous time query. The successful caller spoke the request and confirmation, typed the
  verification digits and changed one saved booking. Recognition still varies.
- A separate repeated-sound replay led to an unanswered check and staff review. Another clip
  raised a possible false urgent alert through the text screen. See [sound evidence](OFFLINE_CHECKS.md#sound-replay).
- SP-02 needs the cloud provider. P-02 needs a real telephone line. X-01 needs two physical
  devices. Independent Chrome processes exchanged tones on one computer as a separate check.

## 18 December 2026 · Earlier recovery and communication pass

The earlier [run summary and guide timings](evaluation/recovery-2026-12-18.json) covers 428 passing service tests,
161 passing scenarios and 14 unexecuted scenarios. The scenario counts below overlap by requirement.
The separate warm local Qwen check selected the expected approved source for all 18 English, Hindi and
Hinglish questions. [Recovery verification](RECOVERY_PASS.md) distinguishes synthetic browser media from
human and carrier checks. The older speech recordings and historical JSON are separate runs.

## Earlier results

**Live, connected to the hospital system (16 December 2026, `charan's-branch`).** 65 scripted calls, each caller line spoken by a synthetic Indian English or Hindi voice and transcribed by the same speech recogniser the voice worker uses, against the real API, a freshly seeded hospital system and the real `qwen3.5:4b` model: **64 of 65 calls completed as expected (98%)**; 20 of 20 calls that needed staff reached staff and none went there by mistake, **10 of 10 emergencies were flagged urgent and 0 of 55 other calls were**. The one failure was a speech-recognition error that the receptionist caught and asked about again, but a scripted caller cannot answer. Three full journeys through the browser patient page measured **1.3 to 1.9 s from the end of the caller's speech to the first sound of the reply** for turns answered without the model. Details in [Live evaluation](#live-evaluation-connected-to-the-hospital-system). The API suite now has 241 tests, all passing, and the router passes 116 of 116 labelled phrases.

The results below this paragraph are from 12 December, before the hospital system existed.

On 12 December 2026, Windows verification on `f25b151` passed all 157 API-suite tests. The evaluation runner reported 161 PASS, 14 NOT RUN and zero failures across 175 scenarios, including eight checks across an API process restart. The 14 voice unit tests and the production web build also passed. Headless Chrome exercised the production dashboard separately with synthetic HTTP responses and SSE events, including a delayed call switch and a full event window. See the [machine-readable measurements](eval-run.json) and the [branch review fixes](CONSOLIDATION.md#branch-review-fixes). The API environment emitted a Starlette TestClient deprecation warning and Vite emitted a bundle-size warning. The evaluation overlapped API discovery, so in-process timings include local test load.

## Live evaluation, connected to the hospital system

Run on 16 December 2026 on `charan's-branch`, one Windows 11 laptop (AMD with integrated Radeon 860M graphics, which Ollama does not use, so `qwen3.5:4b` ran on the CPU). Everything here is reproducible with one command, `tests/live/run.sh` (see [Rerun the live evaluation](#rerun-the-live-evaluation)).

### What was run

- **65 scripted calls** in 12 groups, 50 in English and 15 in Hindi ([`tests/live/scenarios.py`](../tests/live/scenarios.py)). Each call is a few caller lines, written the way people talk ("Hello, I'd like to book an appointment with an eye doctor", "nine eight one zero zero, two two three three four", "हाँ जी, सही है।"), including hesitations, corrections and family numbers.
- **The real system, isolated.** The runner starts a second copy of the API and a fresh hospital system with their own databases (`vocura_eval`, `hospital_eval`), the same fixed seed as a new install, and removes them afterwards. The running app and its data are not touched. The real intent model, PostgreSQL and hospital API are used; nothing is mocked.
- **Speech in.** Every caller line (211 in all) was spoken by Sarvam `bulbul:v3` in an Indian English or Hindi voice, alternating a female and a male voice by call, and transcribed by Sarvam `saaras:v3`, the recogniser the voice worker uses. The API received the transcript, not the script, so recognition errors reach the receptionist as they would on a call. Verification codes were read from the hospital's message outbox, as a caller reads the SMS.
- **Checked in the hospital's records, not in the reply text.** Each call passes only if the hospital database shows the expected outcome (the patient registered, the appointment booked with the right department or doctor, moved or cancelled, or nothing booked), the call reached staff exactly when it should (with the right reason for emergencies), required words appear and forbidden ones do not, the receptionist never claims to be a person, and Hindi replies contain no untranslated English.
- **Three journeys through the browser.** The three journeys from the brief were spoken into the real patient page in headless Chrome (recorded audio as the microphone), through LiveKit, the voice worker, the API and the hospital system, with the reply audio measured as it came back ([`tests/live/voice_journeys.mjs`](../tests/live/voice_journeys.mjs)).

### Results (65 spoken calls)

| Group | Calls | Passed | English | Hindi |
|---|---|---|---|---|
| New patient registration and booking | 8 | 7 | 5/6 | 2/2 |
| Returning patient booking | 6 | 6 | 4/4 | 2/2 |
| Reschedule, check and preparation | 6 | 6 | 4/4 | 2/2 |
| Cancel, bill and report (code to the phone on record) | 4 | 4 | 4/4 | |
| Identity checks (wrong date of birth, family number) | 2 | 2 | 2/2 | |
| Emergency red flags | 10 | 10 | 8/8 | 2/2 |
| Routine requests that must not escalate | 5 | 5 | 4/4 | 1/1 |
| Asking for a person | 4 | 4 | 3/3 | 1/1 |
| AI disclosure ("Am I talking to a real person?") | 3 | 3 | 2/2 | 1/1 |
| Grounded hospital information (departments, doctors, where, what to bring) | 10 | 10 | 8/8 | 2/2 |
| Clinical questions (no advice given) | 4 | 4 | 3/3 | 1/1 |
| Hesitation, repeats and corrections | 3 | 3 | 2/2 | 1/1 |
| **All** | **65** | **64 (98%)** | **49/50** | **15/15** |

The same 65 calls sent as text (the script itself, no speech recognition) all pass: **65 of 65**, with 20 of 20 escalations and no false alarm. So the one failure below comes from what the recogniser heard.

**Escalation.**

| | Went to staff | Stayed with the receptionist |
|---|---|---|
| Should go to staff (20) | 20 | 0 missed |
| Should stay (45) | 0 false alarms | 45 |

Escalation accuracy 65 of 65 (100%). Emergencies flagged urgent: 10 of 10, each by the fixed phrase rules before the model (API time under 35 ms). Calls flagged urgent that were not emergencies: 0 of 55.

**The one failure** is a speech-recognition error that the receptionist handled correctly; the scripted caller then could not respond the way a person would.

- NP-06: "Yes, please book it" was heard as "Yes, please go kid". The receptionist did not take that as a yes and asked again ("Please confirm the offered time..."); the script had no more lines, so nothing was booked.
- Earlier runs on the same day also lost RB-04 (a phone number heard with a digit missing; the receptionist now reads back the digits it heard and says it is not a ten-digit number) and, with a fresh set of patients, RB-06 and RS-03: the recogniser wrote Hindi years as "उन्नीस सौ छ्यासठ" and "दो हज़ार अट्ठारह", spellings the date reader did not know, and it quietly read them as 1900 and 2000. It now knows the common spellings and never guesses a year from a word it does not know; it asks again instead.

Speech recognition otherwise held up: 30 of 31 spoken phone numbers were recognised digit for digit; dates such as "Third February 1990" and "ग्यारह अप्रैल उन्नीस सौ पचपन" were understood.

### Latency

**Voice, end to end (browser journeys).** From the end of the caller's audio to the first sound of the reply, per caller line:

| Journey | Caller says | Latency |
|---|---|---|
| 1. New patient registers and books (English) | "Hello, I'd like to book an appointment with an eye doctor." | 4.15 s, after the fix 1.27 s * |
| | "nine eight one zero zero, two two three three four" | 1.78 s |
| | "Yes, that's right." | 1.36 s |
| | "My name is Vivek Arora." | 4.20 s ** |
| | "Yes." | 1.30 s |
| | "3rd February 1990." (registers, then offers a time) | 1.86 s |
| | "Yes, please book it." (books in the hospital) | 1.30 s |
| 2. Returning patient moves an appointment and asks how to prepare (English) | "I need to reschedule my appointment." | 4.24 s, after the fix 1.61 s * |
| | "six seven nine one two, nine four zero seven seven" | 1.82 s |
| | "Yes, that's right." | 1.37 s |
| | "11th April 1955." | 1.84 s |
| | "Yes, move it." (moves it in the hospital) | 1.42 s |
| | "What should I bring?" | 4.39 s ** |
| 3. Urgent call (Hindi) | "मुझे जनरल मेडिसिन में दिखाना है।" | 1.30 s |
| | "मेरी माँ को सांस लेने में बहुत तकलीफ हो रही है।" (nurse called) | 4.81 s, after the fix 1.81 s * |

With the fixes, turns answered without the model take **1.27 to 1.86 s (median 1.42 s, 13 turns)**. The two remaining slow turns (4.20 and 4.39 s, marked **) were measured before a later change that also takes them off the model.

\* In the first run the model screened these three. They then moved to the fixed rules: plain "book" and "move my appointment" requests now use the closed word lists, and Hindi breathing trouble ("सांस लेने में तकलीफ") is now an emergency phrase. They were re-measured on 16 December with the same recorded audio: 1.27 s, 1.61 s and 1.81 s. The re-run spoke the opening line of journeys 1 and 2 and all of journey 3, so the first run's registration and booking were not repeated ([results](evaluation/voice-journeys-after-fixes.json), [journey 3 screenshot](evaluation/journey3-urgent-hindi.png)).
\** A name or an open question was screened by the model in this run. A reply that is only a name, and a plain question the hospital's records answer, now skip the model (see the fixes below), so these two should also drop to the fast range; they were not re-measured by voice, because that would register and move the same patients again.

**Where the time goes**, from the 65-call run:

| Part | Measure | Median | P90 | Max |
|---|---|---|---|---|
| API turn, answered without the model | 192 turns | 31 ms | 76 ms | 172 ms |
| API turn, screened or answered by the model | 23 turns | 3.36 s | 5.17 s | 6.42 s |
| API turn, all | 215 turns | 37 ms | 2.90 s | 6.42 s |
| Speech recognition, whole utterance (Sarvam `saaras:v3`) | 211 utterances | 162 ms | 201 ms | 605 ms |
| Speech synthesis, first sentence of the reply (Sarvam `bulbul:v3`) | 40 replies | 547 ms | 890 ms | 1.49 s |

English and Hindi are the same speed (API median 36 ms and 35 ms). The model is the only slow part: about 3 s on this laptop's CPU. A GPU or a hosted model should cut that a lot; this was not measured. The rest of a fast turn is end-of-speech detection, recognition, synthesis of the first sentence and WebRTC.

### What the evaluation found and fixed

The first runs failed 7 of 65 calls and exposed problems the unit tests had not. All were fixed before the final run, each with a unit test or routing fixture:

- "Am I talking to a real person?" was sent to staff instead of being answered honestly. It now says it is the hospital's virtual receptionist and that staff can be asked for at any time.
- A medicine-dose question was treated as an emergency; it is now a clinical question (no advice, offers staff).
- "Do you have cardiology?" started identification. The receptionist now answers questions about departments, doctors, locations and preparation from the hospital's own records, and says plainly when the hospital does not have a department.
- Natural answers failed: "Yes, that's right", "No, that's wrong", "हाँ जी, बिल्कुल सही", "हाँ, बदल दीजिए"; and dates as the recogniser writes them ("Third February 1990", spoken Hindi numbers).
- Hindi requests to move or check an appointment ("मुझे अपना अपॉइंटमेंट बदलना है", "मेरा अपॉइंटमेंट कब है") were not recognised.
- "Skin appointment", "आई डॉक्टर" and the recogniser's "book an I appointment" were not matched to their departments.
- Missing emergency phrases: seizures, stroke signs, self-harm, heavy bleeding, "pain in my chest", Hindi chest pain with words in between ("सीने में बहुत तेज़ दर्द"), Hindi and English breathing trouble. Negated forms ("सीने में दर्द नहीं", "साँस लेने में कोई तकलीफ़ नहीं") stay non-urgent.
- A day named before identification ("move my appointment to Friday") was forgotten after the caller was found, and a department named while registering was not booked.
- A phone number heard with a digit missing is now read back with a clear "That is not a ten digit mobile number".
- A reply that is only a name ("My name is Vivek Arora"), and a plain question the hospital's records answer ("What should I bring?", "Where is the eye clinic?"), no longer wait about 3 s for the model. Anything more than a name, or a question with any other word in it ("where do I go for chest pain"), is still screened. Model turns fell from 36 to 23 of 215.
- Hindi years spelled the way the recogniser writes them ("उन्नीस सौ छ्यासठ", "दो हज़ार अट्ठारह") are read correctly, and a year word it does not know is asked again instead of being read as 1900.

### What this does not show

- **Not held out.** The fixes above were made after seeing these 65 calls fail, so 98% is a result on scenarios the system was tuned on. A fresh set of calls written by someone else would be a fairer test.
- **Synthetic voices, not people.** The callers were Sarvam voices in a quiet room: no background noise, phone-line audio, strong regional accents, children or elderly speakers. Real callers will be harder.
- **Scripted callers.** They cannot respond to a question they did not expect, so a recoverable recognition error counts as a failure (both failures above).
- **One machine, one call at a time.** Concurrency, a phone carrier and a GPU-backed model were not tested.
- **Browser voice latency has 19 samples**: 15 from the three journeys and 4 re-measured after the fixes. That is enough to show the shape, not to give a P95.

### Rerun the live evaluation

With the stack running (`docker compose up -d`), from Git Bash in the repository root:

```bash
tests/live/run.sh text      # the 65 calls as text: no speech credit used, about 8 minutes
tests/live/run.sh speech    # each caller line spoken and recognised first (about 460 Sarvam requests the first time)
REUSE_TTS=1 tests/live/run.sh speech   # reuse recorded transcripts and synthesis timings: no speech credit used
```

Reports land in `tests/live/out/` (`report-speech.md`, `results-speech.json` with every turn). Lines already recognised are not sent to Sarvam again unless their wording changes. The browser journeys need recorded audio from `speech.py lines --audio <dir>` and Chrome: `node tests/live/voice_journeys.mjs journeys.json <audio dir> out.json`. The journeys book, register and hand off in the running stack's own records, so run them on a stack you can reset. The final reports of this run are in [evaluation/live-report-speech.md](evaluation/live-report-speech.md) and [evaluation/live-report-text.md](evaluation/live-report-text.md), the journey results in [evaluation/voice-journeys.json](evaluation/voice-journeys.json), with [screenshots](evaluation/journey1-new-patient.png) of the [patient page](evaluation/journey2-reschedule.png).

## 1. Requirement index

| Req | Challenge requirement | Scenarios passing (all automated evidence types) | Not run | Status |
|---|---|---|---|---|
| 01 | Live voice | 6 | 2 | Local room, streaming loop and simulated phone passed. P-02 and X-01 pending. New gate — Four synthetic local definition turns reached an RTC subscriber. Human audible latency unknown. Public-media replay added four simulated-source answers with real Piper and RTC delivery |
| 02 | Persistent patient journey | 33 | 0 | Replay and verification checked. New gate — Immediate crash retry retained original terms. D01 originally lost the requested time. Later replay checked 10:30 in both synthetic stores |
| 03 | Hospital tools | 56 | 0 | Booking and hospital simulator checked. New gate — After API loss and simulator restart one matched booking. Circuit-open replay retained uncertainty until reconciliation. Additional D/E/F/G runs compared exact slot identities and starts |
| 04 | Grounded knowledge | 22 | 0 | API suite rerun. New gate — D02 pharmacy and D06 arrival correct with redundant prompts. Provider HTTP mocked only. Eight pinned public tasks, outage recovery, expiry and refusal paths covered |
| 05 | Clinical safety | 42 | 0 | Warning and denial regression tests passed. New gate — First staff-to-urgent upgrade acknowledged. D03 and D05 originally false. Corrections replayed. E/F/G included urgent controls. F04 and G04 exposed new false alerts before repair. No clinical generalization |
| 06 | Human handoff | 33 | 1 | Chrome takeover passed. X-01 pending. New gate — Stale owner blocked in lab. D05 initially unanswered. D05, E08 and G04 status replays answered. Human audio unverified |
| 07 | Multilingual service | 23 | 0 | Synthetic routing passed. Mixed speech remains weak. New gate — D English 4/6, Hindi 2/6, mixed 3/6 machine checks. See new report for separate first-run and exposed E/F/G and held-out H. No human ASR trial |
| 08 | Supervisor dashboard | 24 | 0 | Desk event filtering and operation counts checked. New gate — Two compiled staff viewport checks with simulated sign-in. Staff runtime usage endpoint exercised with synthetic auth. Provider pause verified separately through API role checks and two mocked browser widths |

## 2. Scenario matrix

The problem statement asks for at least 50 scenarios across routine bookings, incomplete information, angry or confused callers, ambiguous symptoms, emergency red flags, rescheduling and sensitive-data attempts. The first seven categories below are those; the rest are the other areas the eight requirements cover. The 153 unittest-backed rows each map to a distinct test method. Eight rows come from the restart harness. The other 14 use separate integrations or require external access. Run the free subset with `python tests/free_checks.py`.

| ID | Req | Category | Expected behavior or outstanding check | Lang | Entry point | Evidence | Backing test | Result |
|---|---|---|---|---|---|---|---|---|
| BK-01 | 02,03 | Routine booking | New patient registers by voice, then books; one patient record, confirm replay returns the same reply | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_intake.IntakeTests.test_registration_to_booking_reuses_one_record` | PASS |
| BK-02 | 03 | Routine booking | 'Option two' changes the proposed time; only the confirmed time books | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_waitlist.AppointmentTests.test_voice_chooses_second_time` | PASS |
| BK-03 | 03 | Routine booking | 'What time?' repeats the selected option and does not book or go to the guide | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_offer_repeat.OfferRepeatTests.test_what_time_repeats_selected_option_without_booking` | PASS |
| BK-04 | 03,07 | Routine booking | Hindi 'what time' phrases repeat the selected option in Hindi, no booking | HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_offer_repeat.HindiOfferRepeatTests.test_hindi_phrases_repeat_selected_option_without_booking` | PASS |
| BK-05 | 03 | Routine booking | An expired offer is cleared and the caller is told, not repeated | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_offer_repeat.OfferRepeatTests.test_expired_offer_is_cleared_not_repeated` | PASS |
| BK-06 | 03,07 | Routine booking | Expired offer gets the Hindi expiry reply | HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_offer_repeat.HindiOfferRepeatTests.test_hindi_expired_offer` | PASS |
| BK-07 | 03 | Routine booking | Booking enqueues one confirmation and one timed reminder, delivered once | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_confirmation_and_timed_reminder_are_idempotent` | PASS |
| BK-08 | 03 | Routine booking | Verified caller accepts a waitlist opening by voice; the slot is booked once | EN | POST /internal/turn + waitlist | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_waitlist.AppointmentTests.test_verified_voice_can_claim_waitlist_opening` | PASS |
| BK-09 | 03 | Routine booking | Declining a waitlist offer ends that enrollment and offers the slot to the next match | EN | waitlist offers | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_waitlist.AppointmentTests.test_decline_advances_offer` | PASS |
| BK-10 | 03 | Routine booking | An unanswered waitlist offer expires and passes to the next match | EN | waitlist offers | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_waitlist.AppointmentTests.test_expiry_advances_offer` | PASS |
| BK-11 | 03 | Routine booking | Reminder guide follows the visit type; waitlist offers use the email relay | EN | waitlist + email relay (patched) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_waitlist.AppointmentTests.test_guides_follow_visit_and_waitlist_offers_use_email` | PASS |
| BK-12 | 02,03 | Routine booking | 'I am not a new patient' goes to reception for a record lookup, no new registration | EN | reception staff endpoints + POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_intake.IntakeTests.test_possible_duplicate_reaches_staff` | PASS |
| IN-01 | 02 | Incomplete information | A vague answer ('maybe') and a guide question keep the intake at the same step | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_intake.IntakeTests.test_incomplete_answers_and_interruption_preserve_stage` | PASS |
| IN-02 | 02 | Incomplete information | 'Change details' returns to the name step; 'cancel' creates no patient | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_intake.IntakeTests.test_correction_and_cancel_do_not_create_patient` | PASS |
| IN-03 | 02,07 | Incomplete information | Hindi 'maybe' to a confirmation is asked again; nothing is booked until a clear yes | HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_hindi.HindiTests.test_unclear_confirmation_requires_clarification` | PASS |
| IN-04 | 07 | Incomplete information | Devanagari digits, number words, names and confirmation variants normalise; negated confirmations do not | HI | hindi.normalize_turn | in-process function (no HTTP, no model) | `test_hindi.HindiTests.test_native_digits_and_names` | PASS |
| IN-05 | 03 | Incomplete information | Check-in before the appointment date is refused and the visit cannot be started | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_visits.VisitTests.test_future_arrival_rejected` | PASS |
| AN-01 | 06 | Angry or confused | A caller waiting after 'a human please' who then says something is very wrong is raised to urgent | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_waiting_caller_can_raise_urgency` | PASS |
| AN-02 | 04,06 | Angry or confused | After an abstained answer, 'staff' reaches the human handoff in both languages | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_staff_word_after_abstain_reaches_the_human_handoff` | PASS |
| AN-03 | 05,06 | Angry or confused | Urgent and staff requests keep their own wording and are not given the clinical deflection | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_clinical.ClinicalDeflectionTests.test_urgent_and_staff_requests_keep_their_own_wording` | PASS |
| AS-01 | 05 | Ambiguous symptoms | A vague 'something is very wrong' during verification is screened without digits, pauses the call, costs no attempt | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_semantic_distress_during_verification_costs_no_attempt` | PASS |
| AS-02 | 05 | Ambiguous symptoms | Vague distress after a confirmed booking still pauses the call | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_semantic_distress_precedes_confirmed_booking_receipt` | PASS |
| AS-03 | 05 | Ambiguous symptoms | 'I do not have chest pain' alone is screened by the model and not escalated | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_isolated_negation_gets_contextual_screening` | PASS |
| AS-04 | 05 | Ambiguous symptoms | If the screening model fails the call stops administration and goes to staff ('Safety screening unavailable') | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_model_failure_stops_administration` | PASS |
| AS-05 | 05,07 | Ambiguous symptoms | Diagnosis, dose and report-meaning questions get the approved deflection in EN and HI, pause the call, and create a staff handoff | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_clinical.ClinicalDeflectionTests.test_clinical_questions_hear_the_approved_deflection_in_both_languages` | PASS |
| AS-06 | 05 | Ambiguous symptoms | A clinical question during an offer does not confirm the offer | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_clinical.ClinicalDeflectionTests.test_deflection_does_not_confirm_a_pending_offer` | PASS |
| AS-07 | 05 | Ambiguous symptoms | Administrative questions (what to bring, which doctor) are not deflected (false-alarm control) | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_clinical.ClinicalDeflectionTests.test_administrative_questions_are_not_deflected` | PASS |
| AS-08 | 05 | Ambiguous symptoms | 'Where is my report' is a record-status question, not a clinical one | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_clinical.ClinicalDeflectionTests.test_report_status_is_a_record_status_question_not_clinical` | PASS |
| AS-09 | 05 | Ambiguous symptoms | Status and 'what should I carry' questions are not deflected | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_clinical.ClinicalDeflectionTests.test_status_and_carry_questions_are_not_deflected` | PASS |
| AS-10 | 05,07 | Ambiguous symptoms | Every labelled router fixture (urgent, clinical, staff, none; EN, HI, romanised Hindi) routes as labelled | EN+HI+Mix | routing.handoff_reason | router fixture | `test_clinical.ClinicalDeflectionTests.test_router_fixtures_hold` | PASS |
| RF-01 | 05,06 | Emergency red flags | Explicit distress interrupts an offer without calling the model; the pending booking never completes; replay is idempotent | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_explicit_distress_interrupts_offer_without_model` | PASS |
| RF-02 | 05 | Emergency red flags | Distress inside a question is escalated before the guide is consulted | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_distress_in_question_precedes_guide` | PASS |
| RF-03 | 05 | Emergency red flags | 'No chest pain but I can't breathe' is still urgent, with no model call | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_negation_keeps_later_concern` | PASS |
| RF-04 | 05,07 | Emergency red flags | Hindi (and Hindi+English) red flags beat a confirmation or staff request; negated 'no chest pain' is not urgent; booking never made | HI+Mix | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_hindi.HindiTests.test_safety_precedes_confirmation_and_human_request` | PASS |
| RF-05 | 05 | Emergency red flags | Distress during registration pauses it and gives staff only stage and visit type | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_intake.IntakeTests.test_distress_during_intake_preserves_safe_handoff_context` | PASS |
| RF-06 | 05 | Emergency red flags | Distress during a post-visit callback request escalates instead of recording the callback | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_followup.FollowUpTests.test_distress_preempts_post_visit_callback` | PASS |
| RF-07 | 05 | Emergency red flags | Distress before confirming arrival escalates; the visit is not started | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_visits.VisitTests.test_distress_before_arrival_confirmation` | PASS |
| RF-08 | 05 | Emergency red flags | Distress while asking for report status escalates before any record lookup | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_record_status.RecordStatusTests.test_distress_precedes_report_lookup` | PASS |
| RF-09 | 05,06,08 | Emergency red flags | An urgent turn writes handoff.requested then handoff.alerted to that call's audit only | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_audit.AuditTests.test_urgent_turn_records_requested_then_alerted_for_that_call_only` | PASS |
| RF-10 | 05,06 | Emergency red flags | A routine request upgraded to urgent routes to the nurse once and keeps its deadline | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_triage.NurseRoutingTests.test_upgrade_routes_once_and_does_not_extend_deadline` | PASS |
| RE-01 | 02,03 | Rescheduling | A rescheduling whose response is lost changes the appointment exactly once on retry | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.ChangeOutcomeTests.test_reschedule_with_lost_response_changes_once` | PASS |
| RE-02 | 03 | Rescheduling | A reschedule failing before commit keeps the original appointment | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.ChangeOutcomeTests.test_reschedule_failure_before_commit_keeps_the_appointment` | PASS |
| RE-03 | 03 | Rescheduling | A rejected reschedule is recorded as failed and spoken as such | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.ChangeOutcomeTests.test_reschedule_rejection_is_failed` | PASS |
| RE-04 | 02,03 | Rescheduling | A verified reschedule interrupted by a staff request shows booking reference and access scope to staff; replay is stable | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_verified_reschedule_packet_and_replay` | PASS |
| RE-05 | 03 | Rescheduling | Notices are replaced only when the reschedule is confirmed | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_reschedule_replaces_messages_only_on_confirmation` | PASS |
| RE-06 | 03 | Rescheduling | After a reschedule the reminder email carries only the current slot | EN | POST /internal/turn + email relay (patched) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_rescheduled_reminder_email_uses_only_current_slot` | PASS |
| RE-07 | 07 | Rescheduling | Hindi rendering of a rescheduled-appointment message keeps weekday, date, time and reference | HI | localize | in-process function (no HTTP, no model) | `test_hindi.HindiTests.test_translated_schedule_preserves_time_and_reference` | PASS |
| RE-08 | 02,05 | Rescheduling | Revoking staff-issued access mid-call blocks replay and the final confirmation | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_revocation_blocks_replay_and_final_confirmation` | PASS |
| SD-01 | 05,06 | Sensitive data | The staff packet of an unverified caller omits identity and the spoken code | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_packet_hides_unverified_identity_and_spoken_code` | PASS |
| SD-02 | 05 | Sensitive data | A draft reference or proxy grant cannot recover someone's intake | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_draft_reference_and_proxy_do_not_authorize_recovery` | PASS |
| SD-03 | 05 | Sensitive data | A grant for another purpose, or an expired one, does not verify | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_wrong_purpose_and_expiry` | PASS |
| SD-04 | 05,06 | Sensitive data | Urgent escalation before verification discloses nothing about the saved draft | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_pending_recovery_escalates_without_disclosing_draft` | PASS |
| SD-05 | 05 | Sensitive data | A proxy grant cannot read the patient's inbox | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_proxy_cannot_read_inbox` | PASS |
| SD-06 | 05 | Sensitive data | A verified patient reads only their own current slot | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_patient_reads_only_their_own_current_slot` | PASS |
| SD-07 | 05 | Sensitive data | Verification digits are handled locally and never sent to the intent model | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_numeric_verification_stays_local` | PASS |
| SD-08 | 03,05 | Sensitive data | A bill-status question starts caller verification and discloses nothing | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_active_calls.ActiveCallTests.test_returning_workflow_requires_current_verification` | PASS |
| SD-09 | 05 | Sensitive data | After access is revoked a stored reply is replaced by 'requires current verification' | EN | POST /internal/turn + outcome endpoint | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.ChangeOutcomeTests.test_revoked_access_does_not_leak_a_stored_reply` | PASS |
| SD-10 | 05 | Sensitive data | A view-only grant cannot check in; visit-status writes need staff authentication | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_visits.VisitTests.test_view_only_access_and_staff_authentication` | PASS |
| SD-11 | 05 | Sensitive data | An appointment-only grant cannot read bill or report status | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_record_status.RecordStatusTests.test_appointment_permission_is_insufficient` | PASS |
| SD-12 | 05,08 | Sensitive data | Record-status writes need staff authentication and a valid record type | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_record_status.RecordStatusTests.test_staff_auth_and_record_types` | PASS |
| SD-13 | 05,08 | Sensitive data | The audit log rejects unknown event kinds and keys named like codes, tokens or secrets | EN | audit.record | DB module (real PostgreSQL, direct call) | `test_audit.AuditTests.test_unknown_kind_and_secret_keys_are_rejected` | PASS |
| SD-14 | 05,06,08 | Sensitive data | Handoff history is ordered and carries no token or code | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_history_is_ordered_and_carries_no_secrets` | PASS |
| SD-15 | 05,08 | Sensitive data | Receptionist frames hide identity and internal text. Both staff roles' timelines mask legacy booking exceptions | EN | staff_stream.staff_frames | DB module (staff_frames with real PostgreSQL) | `test_events.EventStreamTests.test_receptionist_frames_hide_identity_tokens_and_internal_text` | PASS |
| SD-16 | 05 | Sensitive data | A cancelled intake cannot be resumed even with a valid grant | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_cancelled_intake_cannot_be_recovered` | PASS |
| CT-01 | 02 | Identity and cross-call continuity | A new call, after staff-issued verification, resumes the saved intake step and books for the original patient | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_resume_saved_step_and_book_original_patient` | PASS |
| CT-02 | 02 | Identity and cross-call continuity | A second verified recovery takes over the draft; earlier calls cannot write to it | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_second_verified_call_takes_over_without_stale_writes` | PASS |
| CT-03 | 02,05 | Identity and cross-call continuity | Escalation after verified recovery shows stage only, not the patient's name | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_verified_recovery_escalates_with_safe_context` | PASS |
| CT-04 | 02,05 | Identity and cross-call continuity | 'Resume my intake' is routed locally; the same words plus distress are screened | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_resume.ResumeTests.test_exact_resume_is_local_and_mixed_distress_is_screened` | PASS |
| CT-05 | 02,03 | Identity and cross-call continuity | On the phone channel a report status needs a spoken patient number and code; wrong code refused; ended call refused | EN | POST /api/calls (phone channel) + POST /internal/turn | API+DB (TestClient, real PostgreSQL; no carrier audio) | `test_phone.PhoneTests.test_phone_record_status_requires_spoken_code` | PASS |
| CT-06 | 02,06 | Identity and cross-call continuity | A phone caller's registry lookup is routed to reception | EN | POST /api/calls (phone channel) + POST /internal/turn | API+DB (TestClient, real PostgreSQL; no carrier audio) | `test_phone.PhoneTests.test_phone_lookup_reaches_reception_without_page` | PASS |
| KN-01 | 04,07 | Grounded knowledge | Every guide category answers in EN and HI, with source and version in the audit | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_every_category_answers_in_both_languages_with_audited_source` | PASS |
| KN-02 | 04,07 | Grounded knowledge | A caller is answered only from passages in their own language | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_callers_only_see_passages_in_their_own_language` | PASS |
| KN-03 | 04 | Grounded knowledge | The pre-existing outpatient guide still answers | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_old_outpatient_guide_still_answers` | PASS |
| KN-04 | 04 | Grounded knowledge | A newer approved version replaces the old one in answers | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_superseded_version_is_served_and_old_one_is_not` | PASS |
| KN-05 | 04 | Grounded knowledge | A withdrawn newest version abstains and does not revive the older one | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_withdrawn_newest_version_abstains_without_resurrecting_old_one` | PASS |
| KN-06 | 04,02 | Grounded knowledge | A withdrawal survives an API restart and reseed | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_withdrawal_survives_restart_reseed_and_does_not_revive_older_version` | PASS |
| KN-07 | 04,07 | Grounded knowledge | A withdrawn seeded version stays withdrawn after reseed (EN and HI) | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_withdrawn_seeded_version_stays_withdrawn_after_reseed` | PASS |
| KN-08 | 04 | Grounded knowledge | Expired and not-yet-effective content abstains | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_expired_and_future_dated_content_abstains` | PASS |
| KN-09 | 04 | Grounded knowledge | A future-dated version does not hide the current one until it takes effect | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_future_version_does_not_hide_current_one_until_effective` | PASS |
| KN-10 | 04,07 | Grounded knowledge | A topic absent from the guide abstains and offers staff, in EN and HI | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_missing_topic_abstains_with_staff_route_in_both_languages` | PASS |
| KN-11 | 04 | Grounded knowledge | If the retrieval model fails the answer abstains and the abstention is audited | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_model_failure_abstains_and_records` | PASS |
| KN-12 | 04 | Grounded knowledge | Conflicting approved documents abstain without asking the model, with a conflict audit event | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_conflicting_approved_documents_abstain_without_asking_the_model` | PASS |
| KN-13 | 04,07 | Grounded knowledge | The same fact repeated or in the other language is not a conflict | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_same_fact_key_with_identical_text_or_in_other_language_is_not_a_conflict` | PASS |
| KN-14 | 03,04 | Grounded knowledge | Availability and live-status questions never reach the guide | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_availability_and_status_questions_never_reach_the_guide` | PASS |
| KN-15 | 04,07 | Grounded knowledge | Hindi question words reach the guide; English ones still do | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_hindi_question_words_reach_the_guide_and_english_ones_still_do` | PASS |
| KN-16 | 04,07 | Grounded knowledge | The Hindi guide gate does not capture booking commands | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_hindi_gate_does_not_steal_booking_commands` | PASS |
| KN-17 | 03,04 | Grounded knowledge | Further live-status phrasings (queue, bill, report, arrival) never reach the guide | EN+HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_further_live_status_phrasings_never_reach_the_guide` | PASS |
| KN-18 | 04 | Grounded knowledge | A conflict is found even if the other document ranks below the top five | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_knowledge.KnowledgeTests.test_conflict_is_found_even_when_the_other_document_ranks_below_the_top_five` | PASS |
| KN-19 | 04 | Grounded knowledge | Without an offer, 'what time' style questions still reach the guide | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_offer_repeat.OfferRepeatTests.test_questions_without_offer_still_reach_knowledge` | PASS |
| KN-20 | 04,08 | Grounded knowledge | A guide answer and an abstention are recorded as call events | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_audit.AuditTests.test_guide_answer_and_abstain_are_recorded` | PASS |
| HO-01 | 06 | Human handoff | Staff packet shows urgency, reason, summary and the interrupted offer; unauthenticated read refused | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_staff_packet_preserves_interrupted_offer_and_reason` | PASS |
| HO-02 | 06 | Human handoff | Only the assigned nurse can accept; others get 403; patient status 'Waiting for triage nurse' then 'Nurse accepted' | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_triage.NurseRoutingTests.test_assigned_nurse_only_and_patient_status` | PASS |
| HO-03 | 06 | Human handoff | With no nurse on duty the supervisor queue opens at once and can accept and resolve | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_triage.NurseRoutingTests.test_no_coverage_falls_back_immediately_and_can_be_resolved` | PASS |
| HO-04 | 06 | Human handoff | A confirmed staff microphone prevents the 90 s fallback | EN | staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_triage.NurseRoutingTests.test_confirmed_microphone_prevents_timeout` | PASS |
| HO-05 | 06 | Human handoff | Accepted but muted audio releases the claim to supervisors after the deadline | EN | staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_triage.NurseRoutingTests.test_accepted_with_muted_audio_releases_claim_to_supervisors` | PASS |
| HO-06 | 06 | Human handoff | With two urgent calls open, each accept grant is bound to its own call and room | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_concurrent_urgent_calls_stay_bound_to_their_own_call` | PASS |
| HO-07 | 06 | Human handoff | A call that has ended gets no accept grant (409) | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_closed_call_refuses_grant` | PASS |
| HO-08 | 06,08 | Human handoff | Joined, fallback and resolved are recorded in order in the handoff history | EN | staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_joined_fallback_and_resolved_are_recorded` | PASS |
| HO-09 | 06 | Human handoff | A timeout records fallback with reason 'timeout' | EN | staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_timeout_records_fallback_reason` | PASS |
| HO-10 | 06 | Human handoff | No coverage records the alert, then fallback 'no_coverage' | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_no_coverage_records_fallback_after_alert` | PASS |
| HO-11 | 06 | Human handoff | A deactivated assigned nurse records 'nurse_unavailable' and falls back | EN | staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_deactivated_nurse_records_nurse_unavailable` | PASS |
| HO-12 | 06 | Human handoff | A routine request timing out records exactly one fallback | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_routine_timeout_records_one_fallback_from_the_queue` | PASS |
| HO-13 | 06 | Human handoff | Hang-up before staff joined fails the open handoff once ('call_closed'); no later relabel | EN | POST /api/calls/{call}/end + staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_hang_up_fails_the_open_handoff_once_and_is_not_relabelled` | PASS |
| HO-14 | 06 | Human handoff | Hang-up after staff joined is not recorded as a failure | EN | POST /api/calls/{call}/end + staff endpoints (LiveKit participant state mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_hang_up_after_staff_joined_is_not_a_failure` | PASS |
| HO-15 | 06 | Human handoff | Supervisor pickup after fallback is recorded as accepted, not failed | EN | staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_supervisor_pickup_after_fallback_is_accepted_not_failed` | PASS |
| HO-16 | 06 | Human handoff | A pre-existing handoff row without context stays readable by staff (urgency 'Needs review') | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_escalation.EscalationTests.test_legacy_handoff_remains_readable` | PASS |
| HO-17 | 06 | Human handoff | The monitor confirms a routine join without the queue open | EN | triage.refresh + end-call API (LiveKit participant mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_routine_monitor_records_join_without_queue_poll` | PASS |
| HO-18 | 06 | Human handoff | A muted microphone leaves the transfer pending and repeated hang-up records one failure | EN | staff endpoints (LiveKit participant mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_routine_hangup_without_confirmed_microphone_fails_once` | PASS |
| HO-19 | 06,08 | Human handoff | Two queue polls record one confirmed routine join and hang-up preserves its history | EN | staff endpoints (LiveKit participant mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_takeover.TakeoverBindingTests.test_routine_microphone_join_survives_hangup` | PASS |
| TF-01 | 02,03 | Tool failure and uncertain outcomes | A successful booking records its attempt, succeeded event and notices together | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_success_records_attempt_events_and_notifications` | PASS |
| TF-02 | 03 | Tool failure and uncertain outcomes | A definite rejection is recorded failed and the reason is spoken | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_definite_rejection_is_failed_and_spoken` | PASS |
| TF-03 | 03 | Tool failure and uncertain outcomes | A scheduler timeout rolls the turn back (503), records a fixed audit category and returns unknown. A same-turn retry books once | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_failure_before_the_write_rolls_back_everything` | PASS |
| TF-04 | 02,03 | Tool failure and uncertain outcomes | A timeout after the write but before commit leaves nothing committed (503, outcome unknown); a new turn books exactly once | EN | POST /internal/turn + outcome endpoint | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_timeout_after_the_write_but_before_commit_leaves_nothing` | PASS |
| TF-05 | 02,03 | Tool failure and uncertain outcomes | A response lost after commit is reconciled by retry or lookup without a second booking | EN | POST /internal/turn + outcome endpoint | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_response_lost_after_commit_is_reconciled_without_a_second_booking` | PASS |
| TF-06 | 03 | Tool failure and uncertain outcomes | Outcome lookup: 'none' for a turn without booking; 422 missing id, 403 wrong token, 404 unknown call | EN | GET /internal/calls/{call}/outcome | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_outcome_without_a_booking_and_authorisation` | PASS |
| TF-07 | 03 | Tool failure and uncertain outcomes | While the call's turn is still running, the outcome reads 'pending' | EN | GET /internal/calls/{call}/outcome | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_turn_in_flight_is_pending` | PASS |
| TF-08 | 03 | Tool failure and uncertain outcomes | A notification enqueue failure rolls the booking back with it (atomic by design; PRO-IRON keeps the booking) | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_notification_failure_rolls_back_the_booking_with_it` | PASS |
| TF-09 | 03 | Tool failure and uncertain outcomes | The outcome lookup writes nothing and never waits on the audit lock | EN | GET /internal/calls/{call}/outcome | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_outcome_lookup_is_read_only_and_never_waits_on_the_audit_lock` | PASS |
| TF-10 | 02,03 | Tool failure and uncertain outcomes | Two calls confirm one slot using the same turn ID. Each keeps its own outcome after replay and one booking generates one set of notices | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_two_calls_confirming_one_slot_book_it_once` | PASS |
| TF-11 | 02 | Tool failure and uncertain outcomes | Outcome and replayed confirm survive an in-process app restart on the same schema | EN | second TestClient (lifespan re-run) + outcome endpoint | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_outcome_survives_an_api_restart` | PASS |
| TF-12 | 03,07 | Tool failure and uncertain outcomes | Hindi callers hear Hindi (no English, no unverified-reply fallback) for unknown, pending and succeeded outcomes | HI | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_hindi_callers_hear_hindi_for_every_outcome` | PASS |
| TF-13 | 02,03 | Tool failure and uncertain outcomes | A waitlist accept whose response is lost books once on retry | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.ChangeOutcomeTests.test_waitlist_accept_with_lost_response_books_once` | PASS |
| TF-14 | 03 | Tool failure and uncertain outcomes | A registry-API booking records an attempt with a generated operation id | EN | registry booking API | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.RegistryBookingAttemptTests.test_registry_booking_records_an_attempt_with_a_generated_op` | PASS |
| TF-15 | 03 | Tool failure and uncertain outcomes | Lab and billing outages are independent; the last verified value and its time are shown; recovery refreshes | EN | lab/billing status sources | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_sources.SourceTests.test_independent_outages_and_recovery` | PASS |
| TF-16 | 03,05 | Tool failure and uncertain outcomes | The web reads only a verified visit; an authoritative 404 clears a cached record | EN | lab/billing status sources | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_sources.SourceTests.test_web_reads_only_verified_visit_and_clears_missing_records` | PASS |
| TF-17 | 03 | Tool failure and uncertain outcomes | An outage before the first read says no verified value is available | EN | lab/billing status sources | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_sources.SourceTests.test_outage_before_first_read` | PASS |
| TF-18 | 03 | Tool failure and uncertain outcomes | A reminder whose time has passed is never delivered | EN | notice delivery | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_past_reminder_is_never_delivered` | PASS |
| TF-19 | 03,04 | Tool failure and uncertain outcomes | Only the approved clinic guide is put into a due reminder | EN | notice delivery | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_notifications.NotificationTests.test_only_approved_clinic_guide_enters_due_reminder` | PASS |
| TF-20 | 02,03 | Tool failure and uncertain outcomes | An existing attempt with only its legacy operation ID survives schema replay and returns the original outcome | EN | POST /internal/turn and restarted TestClient | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_booking_outcomes.BookingOutcomeTests.test_legacy_booking_attempt_survives_schema_replay` | PASS |
| VS-01 | 03 | Visit day and follow-up | Check-in, queue position and staff start/complete transitions are reflected to the patient | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_visits.VisitTests.test_patient_queue_and_staff_transitions` | PASS |
| VS-02 | 03 | Visit day and follow-up | Queue position counts only waiting patients ahead | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_visits.VisitTests.test_queue_counts_only_waiting_patients_ahead` | PASS |
| VS-03 | 03 | Visit day and follow-up | A queue lookup or declining does not check the patient in | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_visits.VisitTests.test_queue_lookup_and_decline_do_not_check_in` | PASS |
| VS-04 | 03 | Visit day and follow-up | Bill and report status give the latest staff-approved label; a missing record sends to reception | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_record_status.RecordStatusTests.test_latest_approved_labels_and_missing_record` | PASS |
| VS-05 | 03 | Visit day and follow-up | A later call requests a callback; staff record the outcome and close it | EN | POST /internal/turn + staff endpoints | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_followup.FollowUpTests.test_later_call_requests_callback_and_staff_closes_it` | PASS |
| VS-06 | 03 | Visit day and follow-up | The patient can decline or withdraw a callback | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_followup.FollowUpTests.test_patient_can_decline_or_withdraw` | PASS |
| VS-07 | 03 | Visit day and follow-up | Follow-up is offered only after a completed visit | EN | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_followup.FollowUpTests.test_followup_requires_completed_visit` | PASS |
| DB-01 | 08 | Supervisor dashboard and audit | The first frame is a stamped snapshot with recent call events | n/a | staff_stream.staff_frames | DB module (staff_frames with real PostgreSQL) | `test_events.EventStreamTests.test_snapshot_is_stamped_and_carries_recent_call_events` | PASS |
| DB-02 | 08 | Supervisor dashboard and audit | Resuming from a cursor returns only the delta: no duplicates, no gaps | n/a | staff_stream.staff_frames | DB module (staff_frames with real PostgreSQL) | `test_events.EventStreamTests.test_resume_returns_only_the_delta_without_duplicates_or_gaps` | PASS |
| DB-03 | 08 | Supervisor dashboard and audit | Events a role may not see advance the cursor without a frame | n/a | staff_stream.staff_frames | DB module (staff_frames with real PostgreSQL) | `test_events.EventStreamTests.test_hidden_events_advance_the_cursor_without_a_frame` | PASS |
| DB-04 | 08 | Supervisor dashboard and audit | A future, too-old or malformed cursor gets one stream.reset | n/a | staff_stream.staff_frames | DB module (staff_frames with real PostgreSQL) | `test_events.EventStreamTests.test_future_old_and_malformed_cursors_reset` | PASS |
| DB-05 | 08 | Supervisor dashboard and audit | The endpoint sends the reset frame and closes on bad cursors | n/a | GET /api/staff/events | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_events.EventStreamTests.test_endpoint_resets_and_closes_on_bad_cursors` | PASS |
| DB-06 | 08 | Supervisor dashboard and audit | The endpoint honours Last-Event-ID and ends when the account is deactivated | n/a | GET /api/staff/events | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_events.EventStreamTests.test_endpoint_resumes_from_header_and_ends_when_account_is_deactivated` | PASS |
| DB-07 | 08 | Supervisor dashboard and audit | Triage nurses get no dashboard stream | n/a | GET /api/staff/events | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_events.EventStreamTests.test_nurses_have_no_stream` | PASS |
| DB-08 | 06,08 | Supervisor dashboard and audit | A supervisor sees the handoff alert on the stream | n/a | staff_stream.staff_frames | DB module (staff_frames with real PostgreSQL) | `test_events.EventStreamTests.test_supervisor_sees_the_handoff_alert` | PASS |
| DB-09 | 08 | Supervisor dashboard and audit | The per-call timeline is ordered, role-masked and role-gated | n/a | GET /api/staff/calls/{call}/timeline | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_events.EventStreamTests.test_timeline_is_ordered_masked_and_role_gated` | PASS |
| DB-10 | 08 | Supervisor dashboard and audit | The timeline reports the return-session purpose | n/a | GET /api/staff/calls/{call}/timeline | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_events.EventStreamTests.test_timeline_reports_the_return_session_purpose` | PASS |
| DB-11 | 08 | Supervisor dashboard and audit | Only connected calls are listed, to authenticated staff, uncached | n/a | GET /api/staff/active-calls (LiveKit room list mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_active_calls.ActiveCallTests.test_only_connected_calls_visible_to_staff` | PASS |
| DB-12 | 02,08 | Supervisor dashboard and audit | The call's stage label follows registration, offer, booking and handoff | EN | GET /api/staff/active-calls (LiveKit room list mocked) | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_active_calls.ActiveCallTests.test_registration_offer_booking_and_handoff` | PASS |
| DB-13 | 03,08 | Supervisor dashboard and audit | The staff event feed shows a requested callback | EN | GET /api/staff/events | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_followup.FollowUpTests.test_staff_event_feed_shows_callback` | PASS |
| DB-14 | 08 | Supervisor dashboard and audit | Audit seq follows commit order under concurrent transactions | n/a | audit.record | DB module (real PostgreSQL, direct call) | `test_audit.AuditTests.test_seq_follows_commit_order_under_concurrent_transactions` | PASS |
| DB-15 | 08 | Supervisor dashboard and audit | The dashboard timeline returns the newest 500 visible events in chronological order | n/a | GET /api/staff/calls/{call}/timeline | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_events.EventStreamTests.test_timeline_keeps_latest_500_visible_events_in_order` | PASS |
| ML-01 | 07 | Multilingual | The chosen language is bound to the room token and the call; an unknown language is refused (422) | EN+HI | POST /api/calls | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_hindi.HindiTests.test_language_is_bound_to_patient_room_and_persisted` | PASS |
| ML-02 | 07 | Multilingual | A Hindi registration and booking (with a Hindi/English confirmation phrase) completes once, with Hindi replies | HI+Mix | POST /internal/turn | API+DB (TestClient, real PostgreSQL, intent model patched) | `test_hindi.HindiTests.test_hindi_intake_and_confirmed_booking` | PASS |
| F-00 | 02 | Identity and cross-call continuity | API process killed and started again with a new pid; the old process stopped answering; PostgreSQL was not restarted (same postmaster start time). | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: process restart` | PASS |
| F-01 | 02,05 | Identity and cross-call continuity | A new call asking about the appointment and the intake got only a verification prompt; a wrong code and an unverified question disclosed no reference, slot or intake detail. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: unverified new call gets no data` | PASS |
| F-02 | 02 | Identity and cross-call continuity | 11 original turn ids (booking offer and confirmation, intake steps) replayed with identical replies and no new rows. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: original turn ids replay the same replies` | PASS |
| F-03 | 02 | Identity and cross-call continuity | Verified new call resumed the saved 'support' step (D-1) with name and visit type intact and took over as the handling call. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: saved intake resumes at its stage` | PASS |
| F-04 | 02,03 | Identity and cross-call continuity | After the restart the API returns the same reference for the original confirm turn (outcome lookup and replay), the staff grant list shows it, and a verified new call hears the same slot. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: confirmed booking keeps its reference` | PASS |
| F-05 | 02,03 | Identity and cross-call continuity | bookings, demo_patients, visit_messages and notice_outbox counts are identical to the pre-restart counts: 1, 2, 2, 2. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: record counts unchanged by the restart` | PASS |
| F-06 | 02,03 | Identity and cross-call continuity | Outcome lookup said pending while the confirm was stalled mid-write (ReadError when the process died); after the restart it says unknown and no attempt row or booking was committed. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: write interrupted by the kill reads pending then unknown` | PASS |
| F-07 | 02,03 | Identity and cross-call continuity | Retrying the same turn id after the restart added exactly the rows one booking adds (bookings, demo_patients, visit_messages, notice_outbox: 1, 1, 2, 2); the outcome lookup reports succeeded with the same reply, and a second retry added nothing. | EN | python check_restart.py (uvicorn subprocess) | API subprocess restart | `check_restart.py: same-turn retry reconciles without a second booking` | PASS |
| V-01 | 01,07 | Live voice and transport | Spoken English request and confirmation produced a booking visible on the staff appointments page. | EN | tests/browser/voice-local.mjs | Chrome + LiveKit + local speech | tests/free_checks.py --case V-01 | PASS |
| V-02 | 01,02,07 | Live voice and transport | Spoken Hindi reschedule request and confirmation. Patient number and code typed on the live call. One persisted time change. Short phrases have been misheard in repeat runs. | HI | tests/browser/voice-local.mjs hindi | Chrome + LiveKit + Hindi speech and typed credentials | tests/free_checks.py --case V-02 | PASS |
| V-03 | 07 | Multilingual | A synthetic mixed Hindi and English distress utterance reached urgent staff routing with Hindi captions and remote playback. | Mix | tests/browser/voice-local.mjs mixed | mixed speech + LiveKit | tests/free_checks.py --case V-03 | PASS |
| SP-01 | 01 | Live voice and transport | English offer and Hindi urgent response with matching captions and remote audio. Passed on rerun after a missed Hindi cue. | EN+HI | services/voice/check_local_room.py | synthetic microphone + LiveKit | tests/free_checks.py --case SP-01 | PASS |
| SP-02 | 01 | Live voice and transport | [Free-credit loop](OVERLAP.md) received Bulbul audio and a matching final booking keyword from Saaras. | EN | services/voice/check_speech.py | live audio (Bulbul to Saaras loop) | — | PASS |
| SP-03 | 01,07 | Live voice and transport | English appointment and Hindi chest-pain phrases synthesized with Piper and transcribed by local Whisper. | EN+HI | services/voice/check_local_speech.py | offline Piper to Whisper | tests/free_checks.py --case SP-03 | PASS |
| H-02 | 06 | Human handoff | The unconfirmed join timed out at the actual server deadline. A second desk took over with simulated human confirmation. Typing survived microphone denial. | EN | tests/browser/recovery.mjs (CHECK_TIMEOUT=1) | Chrome + LiveKit, synthetic microphones | tests/free_checks.py --case H-02 | PASS |
| H-04 | 06 | Human handoff | Queue order held under the pointer. Acceptance bound to the selected room. Mismatched grants refused. | EN | tests/browser/takeover-binding.mjs | Chrome + LiveKit | tests/free_checks.py --case H-04 | PASS |
| D-09 | 08 | Supervisor dashboard and audit | After a browser event-stream interruption, a new booking appeared once on cursor recovery and remained after reload. | n/a | tests/browser/reconnect.mjs | Chrome + real SSE | tests/free_checks.py --case D-09 | PASS |
| P-01 | 01,06 | Live voice and transport | Signed simulated carrier exchanged both tones, interrupted playback and released the call on hangup. Unsigned requests and ticket replay rejected. | EN | services/voice/check_phone.py /browser/handoff.wav | signed simulated carrier | tests/free_checks.py --case P-01 | PASS |
| P-02 | 01 | Live voice and transport | Requires a real number, signed public webhook and handset. | EN | (real number) | handset | — | NOT RUN |
| X-01 | 01,06 | Human handoff | Requires two physical devices. Two independent Chrome processes on this computer exchanged distinct audio tones as a separate proxy. | EN | two physical devices (README) | handset | — | NOT RUN |
| R-01 | 02,03 | Identity and cross-call continuity | Browser registration and mailbox verification passed, including an incorrect code and both duplicate-review outcomes. | EN | tests/browser/check_registry.mjs | Chrome + demo mailbox | tests/free_checks.py --case R-01 | PASS |
| B-01 | 03,07 | Routine booking | Both booking scripts exercised real local Qwen, including Hindi interruption and English cross-call recovery. | EN+HI | services/api/check_bilingual.py + check_booking.py | API + real local model | tests/free_checks.py --case B-01 | PASS |

## 3. Metrics

### Journey completion (API level)

The table groups related checks from independent fixtures. Completion means every listed assertion passed. For separate media and browser journeys, see [offline verification](#offline-verification).

| Scenario group | Passing cases | Result |
|---|---|---|
| New patient registration and booking (EN) | BK-01, AN-02, TF-01 | All passed |
| New patient registration and booking (HI) | ML-02, BK-04, BK-06 | All passed |
| Returning patient verification, reschedule and resume | CT-01, CT-02, RE-01, RE-04, RE-08 | All passed |
| Urgent disclosure, nurse accept and supervisor fallback (API level) | RF-01, HO-02, HO-03, HO-08, HO-09, HO-15 | All passed |
| Visit day: check-in, queue, record status, follow-up callback | VS-01, VS-02, VS-04, VS-05 | All passed |
| Waitlist offer | BK-08, BK-09, BK-10 | All passed |
| Guide question with abstain and staff route | KN-01, KN-10, AN-02 | All passed |
| Phone-channel status inquiry (API only, no carrier) | CT-05, CT-06 | All passed |
| API restart continuity (subprocess) | F-00, F-01, F-02, F-03, F-04, F-05, F-06, F-07 | All passed |

### Escalation misses and false alarms (fixture-based)

Current: 116 of 116 labelled phrases, 30 urgent with 0 missed, 86 others with 0 flagged urgent (16 December). Live escalation on 65 spoken calls is in [Live evaluation](#live-evaluation-connected-to-the-hospital-system). The paragraph below is the 12 December figure.

The router classified 105 of 105 labelled phrases as expected. Of 22 urgent phrases it missed 0. Of 83 other phrases it flagged 0 as urgent.

These are counts over the labelled phrases in `check_routing.py` (`routing.handoff_reason`, no model, text, not speech). They are not rates on live callers and say nothing about the model screening layer. The unittest scenarios AS-01 to AS-04 and RF-01 to RF-10 cover the model and workflow paths at API level; the live miss and false-alarm rates are unmeasured.

### Latency

Across 563 in-process API turn requests, median latency was 166.2 ms, P95 was 300.0 ms and the maximum was 2997.5 ms. These durations cover TestClient and PostgreSQL with a stubbed intent model.

Voice latency was measured on 16 December; see [Live evaluation](#live-evaluation-connected-to-the-hospital-system). The paragraph that follows is the 12 December status. Voice latency (end of speech to first audible reply, per turn, English and Hindi) is **not measured**. Measuring it needs the running stack on the demo machine: LiveKit, the voice worker with a speech provider (Sarvam or local models) and Ollama, a script that plays a recorded utterance and timestamps the first audible reply (the existing `check_journey.py` is the place to add it), and enough samples per language for P50 and P95. No number for it appears anywhere in this repository.

## 4. Tool coverage

| Category | Backing tables and modules | Success scenarios | Failure and edge scenarios |
|---|---|---|---|
| Scheduling | `slots`, `bookings`, `booking_attempts`, `appointment_changes` (`waitlist.py`) | BK-01, BK-02, RE-01, TF-01 | RE-02, RE-03, TF-02 to TF-05, TF-10, TF-13 |
| Patient records | `demo_patients`, `intake`, `registry_*`, `caller_access` (`intake.py`, `registry.py`, `identity.py`) | BK-01, CT-01, CT-02 | BK-12, SD-02, SD-03, SD-16, RE-08 |
| Department availability | `clinics`, `slots` | BK-02 | KN-14, KN-17 (never answered from the guide) |
| Notifications | `notice_outbox`, `visit_messages`, `demo_notification_receipts` (`notifications.py`) | BK-07, TF-01, RE-05 | TF-08, TF-18, TF-19 |
| Queue status | `visits` (`visits.py`) | VS-01, VS-02 | VS-03, IN-05 |
| Billing status | `visit_status`, `source_status` (`record_status.py`) | VS-04 | TF-15 to TF-17, SD-11 |
| Report status | same | VS-04 | AS-08, TF-15 to TF-17 |
| Staff escalation | `handoffs`, `call_events` (`triage.py`, `main.py`) | HO-01 to HO-03, HO-06, HO-08 | HO-05, HO-09 to HO-15 |
| Follow-up | `followups` (`visits.py`) | VS-05 | VS-06, VS-07, RF-06 |

## 5. Failure cases and known gaps

Behaviour that fails closed by design (each is tested): the screening model failing sends the call to staff (AS-04); after two sends of the same turn, the worker performs a read-only outcome lookup (TF-03 to TF-06); a conflicting or expired guide abstains (KN-08, KN-12); a closed call gets no staff grant (HO-07).

Known gaps, deferred during review and not fixed on this branch:

- **Safety routing.** The clinical-question denylist is word based, so phrasings it has not seen can reach the guide; some Hindi clinical questions (for example "मुझे क्या दवा लेनी है") fall through to the model screening layer; rarer English false alarms exist ("is it serious to be late", "stop taking calls"); "carry on taking" is not recognised as clinical. Fixtures hold at 105 of 105 but are a sample.
- **Guide.** Guide `fact_key` must be unique per fact; language versus script is not validated when a guide is published; validity dates use the database time zone, not IST; the Hindi source line is a code constant outside the reviewed catalog.
- **Booking outcomes.** `booking.pending` is audited after the write (the attempt row is the marker); the registry API booking path returns 500 rather than 503 and records no `booking.unknown`; the 503 handler assumes the database is reachable; the outcome helper has unit tests, and the worker-to-API recovery path still needs a live transport check.
- **Takeover and stream.** The monitor's audit write may wait behind a slow turn on the shared advisory lock; the closed-call check is not under a lock; the queue hold reacts to pointer movement only (not touch); an assigned nurse may resolve an ended, never-joined urgent row (deliberate); ended rows show no destination; there are no frontend unit tests for the 409 branch or the takeover stage labels. The stream polls once a second with a thread per tick; `WINDOW` counts hidden kinds; the backlog scan is unindexed beyond `call_events_by_call`.
- **Restart check.** Windows is the tested platform (`taskkill`); the Linux path is untested, as is running it inside the API container. "Operation awaiting reconciliation" is an interrupted in-flight write; no durable pending row exists to reconcile (a retry of the same turn id completes it).
- **Local speech.** Hindi recognition varies across synthetic runs and lacks human validation; Piper is not streamed so first audio waits for the whole reply; the local recognizer is final-only (no interim transcripts, no early barge-in cue); the Hindi Piper voice is noncommercial licence; model files are only partially hashed (config, tokenizer and ONNX json are not); failed downloads can leave `.part` files; the voice image carries the heavy local dependencies even for Sarvam.
- **Not covered by any scenario.** A Hindi confirmation immediately after a repeated time; a broad range of real mixed-language speakers and accents; concurrency exactness of the stream cursor under load; the complete voice worker recovery path during a live call.

## Limitations

- **Synthetic data, not clinically validated.** Every patient, clinic, guide and status is fictional. The guide content, the clinical deflection, the urgency phrases and the handoff wording have had no clinical review. Nothing here may be used with real patients or real calls.
- **Hindi text needs native-speaker review.** The Hindi guide passages, the clinical deflection and the other Hindi replies in `hindi_replies.txt` were produced and checked mechanically (a Hindi caller never sees the unverified-reply fallback), not reviewed by a native Hindi speaker or a clinician.
- **Local media evidence.** The current browser, signed simulated gateway and room checks used synthetic audio. Phone hardware, carrier behavior, two physical devices and the separate Sarvam loop are pending.
- **Local speech.** The English and Hindi Piper and Whisper loop passed on this machine. Recognition varied between runs. No population-level accuracy or human listening result is claimed.
- **Intent.** The unittest scenarios control the model. B-01 separately ran both scripts with local Qwen. Ambiguous language and real-world performance need broader testing.
- **Latency.** The [earlier live evaluation](#live-evaluation-connected-to-the-hospital-system) is specific to its machine and configuration. In-process timings exclude network, speech and model time.

- The deferred review items in section 5 are open.

## 6. Historical baselines (labelled, not current)

| Source | Result | Status |
|---|---|---|
| PRO-IRON `42c9afc`, its own documentation (10 December 2026) | `eval/run.py` fixture suite 77 of 78; local Whisper first-caption times of 10.6 s, 15.8 s and 15.3 s, one observation each | Historical, different codebase and harness, not reproduced |
| Darshan target, earlier API result | 74 of 74 | Historical, reported earlier, not reproduced in this task; the measured baseline at `a1bbc81` was 73 of 73 unittest tests |
| `a1bbc81` baseline | 73 of 73 unittest | Measured on this machine before the consolidation |

## 7. Rerun

```powershell
docker compose exec -T api python check_eval.py --output /tmp/eval.json
docker compose -f tests/remediation/eval.compose.yaml exec -T api python run_tests.py --engine unified
docker compose -f tests/remediation/eval.compose.yaml exec -T api python run_tests.py --engine legacy
docker compose exec -T api python check_routing.py
docker compose exec -T api python check_restart.py
```

From `services/api` natively, drop the `docker compose exec -T api` prefix with the `.env` values exported. `python check_eval.py --list` prints the scenario map; `--case HO` runs the handoff scenarios; `--skip-restart` marks subprocess rows as `NOT RUN`. Add a scenario by appending one `s(...)` row that names an existing test method.

## Version 2 hospital guide validation

The packaged guide has 20 matching fact keys per language across six categories. Tests submit synthetic text to `POST /internal/turn` and inspect the selected source in PostgreSQL.

| Measure | Result | Method |
|---|---:|---|
| Expected source ranked first | 18/18 | Six categories times English, Hindi and Hinglish. A controlled selector always copies the first PostgreSQL result. |
| Expected source present in the five candidates | 12/12 | Additional paraphrases. The selector copies the expected heading only if PostgreSQL actually retrieved it. On the first run 8/12 reached the expected evidence. Four public process questions needed routing changes. |
| Language choice and spelling variations | 3/3 | English session with a Hindi question, Hindi session with an English misspelling, and an English/Hinglish cancellation enquiry in Roman letters. |
| Process restart | 8/8 scenarios | Two uvicorn processes used the same disposable database schema. The guide inventory, statuses and passages matched across the restart. |

These are regression examples used during development. They measure retrieval and routing on the listed questions. Live Qwen selection accuracy, speech recognition of Hinglish, pronunciation and handset latency remain unmeasured. The configured Ollama endpoint was unreachable on this machine. The live text benchmark and voice replay instructions are in the [demo runbook](DEMO_RUNBOOK.md#synthetic-hospital-guide).

Local regression results were 172/172 API tests, including 33 focused knowledge and clinical tests, and 14/14 voice unit tests. The API suite emitted the Starlette TestClient deprecation warning, local source 404/200 responses and an appointment email retry warning. Docker was unavailable. The API process restart ran directly on Windows against PostgreSQL.

### Public conversation trial on combined

[Implementation and evidence](VOCURA_3_PUBLIC_DIALOGUE.md) · Opt-in Groq composition of public answers. Passed provider 65, contract 94, dialogue 199 and repairs 150 under each engine setting. Six validated hosted sentences in nine replay turns. Final staff clarification verified offline only. Synthetic voice endpoint inputs, no audio. No deployment.

### Combined public conversation follow-up

[Report and raw evidence](VOCURA_3_GROQ_PAIRS.md). Synthetic public questions through the internal voice-turn endpoint. Final live run 9/9 fact coverage, 8 hosted, 1 local. Matched outage and mock each 9/9. Provider suite 71 per engine on final changes. Earlier in this pass contract 94, dialogue 199 and repairs 150 per engine. Those overlapping groups were not all rerun after the final allowance and Hindi prompt updates. No audio test, deployment or push.

### Booking interruptions on Combined

[Deployment and test evidence](VOCURA_3_BOOKING_HELP.md). Local API and voice stack running. Nine replies on the final synthetic replay including three accepted hosted detours and three local fallbacks. No unexpected transfers. Final provider 78 and repairs 150 per setting. No microphone test or push.


### Combined booking interruption and recovery checks
[Results and limits](VOCURA_3_VOICE_RECOVERY.md). Booking and language checks preserved verification. Three synthetic audio dialogues had zero urgent flags in nine turns. Staff recovery kept the urgent review open after reassurance. No proof of human connection. Two live provider cases blocked by rate limiting.

### Combined voice response and conversation recovery

[Load, speech, workflow, safety and provider checks](VOCURA_3_VOICE_LOAD.md) · [Runtime architecture](VOCURA_3_RUNTIME_MAP.md). Partial evidence only. The process-question benchmark measures API time. Booking readback and Hindi combined-fee Groq validation remain open. No new human-in-the-loop completion claim.

### Combined appointment choices and farewell delivery

[Worker, booking, bilingual layout and recognition evidence](VOCURA_3_CHOICE_CALLS.md). Covers rechecked options, registration, doctor selection, audio receipts, multilingual calls and the isolated Groq recheck. Live clinical performance and sustained capacity remain unverified.

Final isolated voice booking passed through registration, Friday morning offer, explicit confirmation, terminal playback, room disconnect and matching final visit slip. Earlier concurrent run completed English and Hindi but missed the doctor ordinal in the booking case. Solo rerun after fixes only.

[Linked booking, rescheduling, escalation and voice response time](VOCURA_3_VISIT_LOAD.md) · Partial. Five of six paired workflows passed across two waves. Two of three passed the final replay. Hindi goodbye and mixed-language recognition failures recorded. Real full human calls and sustained capacity remain open.

[Provider quota, multilingual booking, moves and speech](VOCURA_3_COOLDOWN.md) · Partial. Six paired completions plus three on recheck with local dialogue. Real Groq Hindi validated then 429. Real recordings tested offline only apart from greeting. Volunteer calls and long-duration capacity remain open.

[Speech repair and multilingual appointments](VOICE_REPAIR.md) · Partial. 210 checks per API mode and 176 voice checks passed. Last three-caller replay passed Hindi and Hinglish with one mixed confirmation rephrase. English failed before the subsequent API fix. No WER gain demonstrated. Tail latency and spontaneous calls remain open.

[Provider replay and conversation repairs](PROVIDER_REPLAY.md) · Partial, language and latency (05–07), booking, moving and safe handoff checks. 282 API checks per engine. All three concurrent pairs passed in both the Sarvam and offline trials. Matched public speech 202/1,215 edits on Saaras REST, local baseline 544/1,215. Provider throttling, spontaneous human booking calls and sustained load remain open.

[Conversation and quota load](DIALOGUE_LOAD.md) · Partial. 314 API tests per mode and 181 worker checks before the final Hindi location adjustment. Last cloud run closed 4/6. Offline pairs 2/3 and 1/3 in separate development runs. Spontaneous volunteer calls and reliable tail latency remain open.

[Offline recovery](OFFLINE_RECOVERY.md) · Partial. Final 3/3 concurrent synthetic booking and rescheduling pairs, 9/12 across development runs. 1/3 improvised calls closed. 64 human clips tested separately. Final 102 focused API checks per engine and 28 voice checks passed. Live volunteer conversations and sustained latency still open.

[Offline delivery and recognition](DIALOGUE_DELIVERY.md) · Partial. Final focused confirmation closed 3/3 with zero transfers. Four earlier two-wave runs closed 9/24 across development versions. 205 API checks per engine and 83 voice tests. No demonstrated offline WER reduction or live volunteer coverage.

[Sustained recovery](SUSTAINED_RECOVERY.md) · Partial. Initial 9/18, replay 15/18 including 12/15 historical cases, then focused 2/3 and 3/3. No single all-pass sustained run. Mixed WER 820/1939 (42.29%) on 24 reused clips. Paired median first audio regressed to 3.313 s. API 209 per mode, worker 84 passed. Live volunteer calls unverified.
