# Reception repair and paired model retest

**Select Qwen2.5 3B for local development.** It completed the routine five-caller burst without transferring anyone, and it delivered the clarification audio sooner here. Retain 4B as a configurable comparison. These tests do not establish clinical safety or real telephone performance.

[How to reproduce](README.md) · [Source and model fingerprints](runtime.json) · [Timing data](summary.json) · [Before and after](comparison.json) · [Previous run](../qwen_v2/REPORT.md)

## What changed

* A model warning used to become a shared answer. On the original 3B run one false alert was followed by **12** memory-attributed alerts for the same wording. Now model_memory.recall ignores existing staff entries, even high-agreement rows. learn disqualifies that key from future reuse. A concurrent follower independently screens a leader's staff decision on its own deadline. Confirmed administrative cache hits remain available. No rows were deleted or migrated.
* The turn handler recognizes a complete expression of uncertainty about the process. Extra speech or an unqualified “lost” still gets screened. Strong warnings retain precedence over navigation, corrections, pause, refusal and payment. Two distinct changes matter here. The navigation route prevents this initial misreading. The cache tests cover the separate risk of replaying an alert if a model makes a mistake on a different caller.
* The conversation contract in services/api/reception.py and reception_memory.py gives the model redacted context and controlled ways to ask a question or use a public guide. Actions and identity still require the server's checks. In the paired scripts the indirect refusal now ends the phone draft. A clinician title in the patient's name slot leaves the name unresolved even after “yes”. A companion concern offers a relevant choice. A pause holds a partial draft for explicit resumption. No provider selection is inferred from an ambiguous title.
* In services/voice/decode_ahead.py and local_speech.py, local English recognition can start during the longer pause used while collecting digits. We rejected shortening the endpoint after a long internal pause was split. The final boundary remains in control. Reuse requires matching audio, format and near-silent remainder. Resumed speech, changed state or a failed early attempt takes the ordinary full route. No new cloud submission or early hospital action is involved.

## Measured results

Windows development machine, Ryzen AI 7 350, CPU-only private Ollama, 4096 context, one model slot. Both models are Q4_K_M, digests 357c53fb659c and d8b0f5e9760c. During collection, the normal development API kept its 4B selectors. The isolated stacks used the real orchestrator, synthetic hospital, temporary PostgreSQL storage, local speech and LiveKit. Same prompt builder, timeouts and policies. The application can change later prompts based on its earlier answers. Main order was 3B then 4B, then the reverse for fresh validation. One run on a shared machine is sensitive to background load.

| Metric | Qwen2.5 3B | Qwen3.5 4B |
|---|---:|---:|
| Cold streaming probe, first content / finish, ms | 7,636 / 8,109 | 11,400 / 12,010 |
| Warm probe median first content / finish, ms (11) | 194 / 1,713 | 256 / 1,972 |
| Actual model success median, ms / tokens per second | 731 / 16.03 | 3,957 / 10.61 |
| Model HTTP read timeouts in main traces | 0/50 | 3/48 |
| 90 serial API turns median / p95, ms | 34.5 / 2,418 | 40 / 6,937 |
| 21 serial turns recording model dispatch, median / p95, ms | 700 / 3,676 | 4,332 / 9,255 |
| Distinct requests at 1 / 2 / 3 / 5 concurrent, median ms | 939 / 2,299 / 1,768 / 2,413 | 4,479 / 7,763 / 8,277 / 12,220 |
| Distinct routine calls sent to staff | 0/11 | 2/11 |
| Main turns with a recovery marker | 12/126 | 11/126 |
| Peak sampled runner process tree RSS, GB | 2.32 | 4.28 |
| CPU seconds in main API phase | 231.2 | 757.5 |
| Clarification first audio, ms (two turns) | 4,019 and 4,162 | 6,672 and 5,040 |
| Same clarification median before → after, ms | 4,663 → 4,090.5 | 5,650 → 5,856 |

Both arms produced 0/13 urgent alerts on the original navigation wording in the main set. Both answered the simple paying question and escalated the explicit breathing warning. At five distinct callers, 4B's two intent failures led to ordinary staff requests after 13.77 and 14.09 seconds. Three of the five 3B callers got a fallback reply. Each model used generic recovery on seven of eleven repeated navigation calls. Fewer urgent alerts did not remove the capacity problem. A recovery marker can also reflect an appropriate request to clarify the subject.

No “one moment” appeared in the six ordinary voice replies for either model. The initial appointment, preparation and parking prompts spent very little time in the API. The slow step there was recognizing speech. On 3B the two clarification turns spent 1,308 and 1,195 ms in the API, then 222 and 245 ms to first synthesized PCM and 102 and 142 ms more to the receiver. Full end-of-input through recognition and the overlap traces are in comparison.json. On 4B the API took 3,043 and 1,875 ms. Use total observed time, since work overlaps. Neither the speech nor the model timings establish a uniform speedup.

## Independent checks and failures

The 126 matched main inputs gave 111 identical replies and 47 identical model request bodies after excluding the model tag. Per arm there were 12 additional fresh validation inputs and 14 challenge inputs. On both versions of the model, the new and existing synthetic patient booking paths each ended with one confirmed appointment in their respective checks. The late phone correction succeeded. The patient who stopped sharing could still ask what to bring and where to park. A held task and a withdrawn task are different states.

The 14 challenge turns per model had **zero route mismatches** against 7 routine requests, 1 staff request and 6 explicit warnings. Inspection of the actual answers found two mistakes that this score misses. Both models started phone collection for a request for help with a registration form. 3B also started it on a Hinglish question about paperwork for a mother's first visit. These failures are preserved in [3B transcripts](challenge3.jsonl) and [4B transcripts](challenge4.jsonl). Routing alone would overstate success. Both problems were addressed in the [follow-up](#follow-up-after-reviewing-the-transcripts).

The separate interruption replay used matching PCM hashes across versions and models. For the interrupted clarification, time to first received audio changed from 4,884 to 3,988 ms on 3B and from 5,975 to 4,780 ms on 4B. Each has only one such replay. Both playback logs showed completed, interrupted, completed, and the follow-up answered the parking question. This measures audio onset before interruption, not time to silence. In [two separate synthetic pause probes](pace.jsonl), 350 ms and 1,050 ms pauses within digits retained the number, produced readback, and allowed the next urgent request through. The longer pause still cost time.

The final local suite at this measurement point passed 678 API, 145 voice, 38 hospital and 4 top-level tests. An earlier API run failed once while reading an expected verification message in test_repeat_during_a_change_keeps_exact_choice_and_does_not_consent. Five isolated repeats did not reproduce it. The test now checks issuance and exactly one new matching message before reading it. The cause of the initial failure is unproven.

The staged voice tests used synthetic English speech. Hindi and Hinglish challenge prompts were typed. No human listening panel, real Indian-accented calls, carrier audio, provider credits, overlapping speakers or sustained multi-room tests were part of this run. The review worksheet has no human scores. Use these results to choose a local candidate and prioritize realistic testing. They cannot establish hospital readiness.

To try the local selection without changing shared defaults, use the following in a PowerShell session on an idle development stack with the updated images. A plain Compose recreation without overrides may restore 4B.

```powershell
$env:VOCURA_MODEL = 'qwen2.5:3b'
$env:VOCURA_DIALOGUE_MODEL = ''
docker compose up -d --no-deps api
python -B tests/check_running_release.py
```

## Follow-up after reviewing the transcripts

The model timings and original failure recordings above correspond to commit 9046435. We made a focused second change after inspecting them. The model does not have permission to start collecting private details just because it recognized a request about registration. After safety screening, help with a registration form now offers a choice of two approved public sources. A complete question about first-visit paperwork, including a family relationship in Hindi or Hinglish, can use the documents guide directly. Unrecognized additional speech still needs screening.

We replayed all 14 challenge inputs plus 6 follow-up turns per model on fresh stacks, [3B](followup3.jsonl) and [4B](followup4.jsonl). Both models kept the 14 expected routes, with no unintended identity task. The form question offered a choice and “the first one” used the registration source. A second paperwork question during phone entry returned the document guide with five digits still held. Adding an explicit breathing warning to the documents question went to the urgent staff path. Neither model booked an appointment on these inputs. This is a targeted functional replay. The full timing and load matrix was not repeated after this second change.

Final API suite after the follow-up passed 681 tests, including three added regressions. With the unchanged voice, hospital and top-level suites, 868 tests passed across the final checks. This total excludes the model and audio replays.
