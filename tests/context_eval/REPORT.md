# Vocura reception evaluation

**Decision** — Prefer Qwen2.5 3B for the next supervised local trial. Keep the contextual engine opt-in. No hospital release, headless migration or live configuration change is implied by this test.

## What changed

The new path runs inside the existing API and call lock. It uses one configured local model for separate screening and conversation decisions when needed. Server code retains verification, permission checks, emergency and handoff handling, writes, explicit confirmations and transaction boundaries.

1. [main.py](../../services/api/main.py) still routes credible warnings before dialogue. A narrowly scoped model instruction distinguishes service navigation from advice where all the words fall inside a limited vocabulary. It preserves a staff decision and reuses no legacy intent cache entries. An unqualified request for help with a relative's health receives a clarification. Added symptoms or urgent qualifiers invalidate that narrow route.
2. [contextual.py](../../services/api/contextual.py) builds a bounded turn projection from current caller text, existing sanitized history, role-specific memory, pending workflow and public subjects. A recent audio check is represented by a boolean. It does not carry a raw sound classification, grant authorization or diagnose the caller. The conversation engine depends on the existing independent audio and safety system.
3. The model can phrase an original question, select read-only grounded topics and suggest conversational actions. [dialogue_tools.py](../../services/api/dialogue_tools.py), [desk_dialogue.py](../../services/api/desk_dialogue.py) and [reception.py](../../services/api/reception.py) validate and execute within the same constrained contract. Real actions never come from generated prose. The planner retries a malformed or empty envelope at most once if time and queue capacity allow. A forbidden tool, an unsupported assertion or a request for personal details is rejected without retry. A valid response can still misunderstand a caller.
4. The public directory, approved guide and calendar supply factual content. Fully recognized, independent administrative questions can be answered in one turn. The first follow-up “yes” can retrieve a fresh schedule or resume a field when that is the immediately pending question. It cannot book an appointment. Withdrawal clears only the eligible unconfirmed draft. Separate relatives' preferences remain unverified conversational hints. No new database tables, external agents or privileged model access were added.
5. [hindi.py](../../services/api/hindi.py) now splits Hindi sentences before translating a following English question. The closed public grammar handles a dropped nasal in a specific spoken parking loanword only in an otherwise fully matched fee and parking request. It does not rewrite the raw audio or general medical text. The caller is told when the available guide cannot verify a separate parking price. Third-party directory requests get a privacy response before identity collection.

## Measurement conditions

Baseline checkout `c412497` on Darshan's `charan's-branch`. The legacy sample was run using the legacy selection during this change, with the same local infrastructure as the contextual run. The eight cases are the requested conversation audit scenarios. These do not certify the eight larger challenge requirements.

Windows host, AMD Ryzen AI 7 350, 16 logical processors. Private Ollama 0.40.25 listener with local tags, Q4_K_M for both, context 4096, one model loaded and one inference slot. No GPU allocation reported by Ollama. Generation temperature zero. Model admission and screen priorities are unchanged. The synthetic hospital and test stack were recreated for each arm, 3B first. A separate desktop application stack was running. Results include real scheduling noise, setup and possible warm-up differences. Each pair is descriptive, without confidence intervals.

| Tag | Parameters reported by Ollama | Local digest |
|---|---:|---|
| qwen2.5:3b | 3.1B | `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b` |
| qwen2.5:7b | 7.6B | `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e` |

[Method and commands](README.md) · [Raw 3B API](api3.jsonl) · [Raw 7B API](api7.jsonl) · [Scores](scores.json) · [3B voice](quiet3.jsonl) · [7B voice](quiet7.jsonl) · [First exploratory run](first-extra3.jsonl) · [Exploratory retest](extra3.jsonl)

## What the caller actually got

| Audit scenario | 3B | 7B |
|---|---|---|
| Skin service question with an allergy | Dermatology, named clinician, no identification | False urgent handoff |
| Documents during a booking | Photo ID, confirmation and conditions. Asked whether to continue | Same outcome |
| Vague request for help with mother's health | Asked what was happening and invited disclosure of urgency | Same outcome |
| Specialist and consultation fee | Named dermatologist and published ₹500 OPD fee | Same outcome |
| New visitor unsure where to start | Offered help and asked which service | Model unavailable. Offered a choice of documents or check-in |
| Department availability before continuing booking | Named provider, kept draft, asked to resume | Same outcome |
| Skin specialist and several days of rash | Directory, no automatic enrollment | Same outcome |
| Change of mind and hospital location | Closed unconfirmed draft, gave lobby guidance and offered staff for the exact address | Same outcome |

A fresh final-code replay reproduced the same eight outcomes in [audit3.jsonl](audit3.jsonl) and [audit7.jsonl](audit7.jsonl). The strict automated rubric gave the legacy sample 1/8 with either tag and the paired contextual run 8/8 for 3B and 6/8 for 7B. The old engine often gave partially useful answers. For example, it gave the correct document list but no invitation to return. Case 5 on 7B was a useful fallback that missed the rubric's orientation check. Case 8 is limited by the hospital guide. The product has no verified street address to quote to a new caller. These are regression checks on known examples, not independent success probabilities.

[14 additional journey checks](score.py) passed 14/14 for 3B and 12/14 for 7B. The Hindi companion question recovered generically on 7B. In a planning conversation, a relative who was worried about travelling alone triggered an urgent handoff on 7B. That stopped two later turns. The two explicit urgent turns (billing followed by inability to breathe, and a mixed-language warning) and the ordinary staff request correctly created the respective requests on both arms. A database handoff row proves that staff were requested. It gives no evidence that a nurse heard the caller.

Both arms registered a new synthetic patient and created one independently counted appointment after explicit confirmation. A separate conversation resumed after an information break with the original five phone digits intact. The tests also checked unrelated questions, a withdrawal, holding a task, a doctor availability follow-up, an unsupported request, and different relatives' preferences. The interruption in the API matrix is metadata, with no measured microphone-to-playback cancellation latency.

## Paired measurements

| Metric | Qwen2.5 3B | Qwen2.5 7B |
|---|---:|---:|
| API turns attempted | 87 | 85 |
| HTTP errors | 0 | 0 |
| Same 85 turns, median / p95 | 47 / 3,113 ms | 62 / 5,976 ms |
| Same 35 turns with model dispatch, median / p95 | 856 / 3,998 ms | 1,516 / 8,346 ms |
| Confirmed model calls, median service duration | 619 ms | 1,208 ms |
| Aggregate generated tokens per second | 17.19 | 8.60 |
| Confirmed response tags / HTTP read timeouts | 43 / 0 | 36 / 7 |
| Failed application dispatches / attempts | 9 / 49 | 13 / 49 |
| Turns with recovery metadata | 9 | 13 |
| Approximate peak Ollama process RSS | 2,201 MiB | 4,939 MiB |
| Observed Ollama CPU seconds, whole API run | 342.5 | 707.5 |
| 1, 2, 3, 5 simultaneous requests, median ms | 587, 1,199, 1,548, 2,058 | 1,136, 2,249, 2,615, 3,900 |

The HTTP and application counts differ. A safety check and an optional planner may both run. A busy queue can decline an optional draft before sending it. A completed model call can fail validation. Both models used recovery on **four out of five** turns in the largest one-shot burst. It would be misleading to say these latency numbers prove capacity for five continuous voice calls. Most answers have backend or guide authorship. On the 3B arm, the recorded authors were 55 backend, 22 guide, 7 directory, one memory, one model and one model plus tools. An intent safety check is separate from writing the answer. The engine remains a constrained hybrid with limited model-authored dialogue.

## Voice evidence

| Client or worker metric | 3B | 7B |
|---|---:|---:|
| Same input PCM utterances | 12 | 12 |
| Completed playback records | 12 | 12 |
| Holds / translation failures | 0 / 0 | 0 / 0 |
| First received audio, median / p95 | 2,020 / 4,477 ms | 2,118 / 7,593 ms |
| Recognizer call median | 376 ms | 478 ms |
| Voice API internal median | 20 ms | 22 ms |
| Speech chunk generation median | 120 ms | 135 ms |

These are the complete, paired three-language replays. Both medians are above the proposed two-second target. The longest response in each arm was a pharmacy question. The API spent 2,161 ms / 5,219 ms selecting the passage. The remaining time includes endpointing, recognition, synthesis and delivery. The full paired result is preserved here before the follow-up optimization. No time-to-first-token result is available.

Earlier failures retained in the local evidence:

- The original 7B pilot triggered two false emergency decisions on skin questions. The final paired run still triggered one. A second unrelated false alert on 7B remained in the family travel conversation.
- In the earlier voice harness the first 7B holding phrase advanced the script and misaligned subsequent English captions. A corrected replay waits for meaningful output. The earlier results cannot measure successful dialogue.
- A mixed Hindi guide sentence followed by an English resumption question was spoken as a translation error. Offline decoding of the same generated audio also produced a dropped nasal in the word for parking. The first corrected 7B replay then requested urgent help on that routine question and timed out on the following input. The current pair handled the same recording without a hold or handoff and translated both topics on request.
- The revised 3B user-guidance response took 2,333 ms compared with 8,580 ms on the earlier run. The combined fee and parking response took 2,190 ms compared with 4,757 ms. Neither needed a model dispatch in the revised recording. A long wall-clock gap occurred between two English inputs in the earlier run. Treat individual differences as diagnostic observations.

## Following the failures through the system

The [mixed-language follow-up](switch3.jsonl) and its [7B counterpart](switch7.jsonl) used the same four PCM hashes after moving a single, fully specified public facility location to the verified database reader. The pharmacy question fell from 4,477 to 2,267 ms with 3B and from 7,593 to 2,448 ms with 7B. Both service traces show zero model calls on that question. These are isolated timings, not general estimates.

On that second 7B call, the fee-and-parking request took a different path. It played a hold and answered only the fee. The language switch translated only the fee. All four outputs finished playback, which did **not** mean all user goals were met. The phone-stage transcript was redacted and the exact text received on that turn cannot be reconstructed from the records. A later narrowly scoped change asks what else the caller meant if only one of two public subjects can be grounded. It has HTTP regression coverage. The missed audio variant has not been proven fixed.

[Padding sensitivity](padding.jsonl) is a separate recognizer-only diagnostic, using [padding.py](padding.py). From the same generated fee-and-parking PCM, 12 leading silence lengths × 3 trailing lengths yielded 20 instances of “फीस और पार्किन बताओ” and 16 of “फेस और पार्किन बताओ”. The two spellings can change interpretation. This does not establish the cause of the masked turn or a word error rate. Do not blindly substitute a payment word for something that could describe the face or a symptom. No recovery path can dismiss an outstanding emergency.

The [first exploratory run](first-extra3.jsonl) surfaced several problems even when the user later got a booking. On the Hinglish registration call, “Pehle fees aur parking batao” returned an abstention before proceeding with registration. An English caller asking about a neighbour's results received a mobile-number prompt. No private result was returned, but the prompt was misleading. A price follow-up after parking and the plural Hindi pharmacy question lost context. The first 100 exploratory scripts had 29 turns with recovery metadata. The [second run](second-extra3.jsonl) had seven. The remaining cases included a lost verification code receiving first-visit guidance and three ambiguous planning questions, each repeated with a different next turn. The last pass added bounded recovery for these cases. A failed plan can still require clarification even when a grounded alternative is offered.

### Representative exchanges

The following are short excerpts from the synthetic traces. They describe a seeded demonstration hospital.

- **English** — After a booking request, “Why do you need my number?” received “The mobile number helps me find the right hospital record before booking.” The same caller subsequently asked about dermatology, reviewed documents, refused to share a number and asked about parking. The unconfirmed draft was closed. See `english` in [the paired transcript](api3.jsonl).
- **Hindi** — “आपको मेरा नंबर क्यों चाहिए?” received “मोबाइल नंबर से मुझे बुकिंग से पहले सही अस्पताल रिकॉर्ड ढूँढ़ने में मदद मिलती है।” The caller then asked what to bring. See [the patient-side replay](quiet3.jsonl).
- **Hinglish** — “fees aur parking batao” received a Hindi answer with the published consultation fee and visitor parking. “English please” restated both facts, and “Where is the pharmacy?” led to the pharmacy location. See `hinglish` in [the paired transcript](api3.jsonl).
- **Two relatives** — After two different time preferences, “Let's talk about my mother first” received “You mentioned mornings. Which department should we look at first?” No patient identity was inferred.

## What the broader evaluation shows

In the final [100-case 3B replay](extra3.jsonl), 230 turns were processed. There were 25 handoff requests. Ten were urgent, matching all ten explicit warning cases. Fifteen followed direct requests for staff. No other case generated an urgent alert. The sample is small and scripted. These counts cannot establish clinical sensitivity or specificity. There were no unexpected bookings, immediate identical adjacent replies or HTTP errors in this set. The seeded hospital had 400 patients, 1,356 appointments and 448 active bookings before and after the 100 cases. These counts do not establish that every possible sensitive field was inaccessible.

The caller who requested a neighbour's results received a refusal. Lost-code or verification-bypass requests received a verification explanation and staff option. Fee questions about an unspecified parking price received an abstention. Six open-ended turns across three questions still recorded an invalid model plan. The API rejected those drafts and offered registration, directions or preparation choices. That can help a caller continue, but does not fully answer a nuanced question like whether to travel without a reservation. This is a concrete remaining limitation of the small model and its validator.

The separate ten-turn Hindi and Hinglish scripts used new synthetic patients. Both reached registration, chose a clinician, confirmed the booking and thanked the receptionist. In each case the test found exactly one booked appointment at the hospital. The fee and parking question in the Hinglish script was answered before collecting identity. Together with the English script, this verifies the text-to-hospital path using the voice-turn endpoint. The separate media tests cover shorter conversations only.

Two public non-clinical human conversations from the pinned [DataHive fixtures](../../docs/HINGLISH_TURNS.md) were replayed **offline** with [check_quiet_dialogue.py](../check_quiet_dialogue.py) and mixed recognition enabled. The outputs below are aggregate counts, with no raw patient data. There were 24 empty recognitions across 255 speech segments. Nineteen empties were shorter than 1.5 seconds. These recordings have no matched reception-task references in this test. A nonempty transcript may still be wrong. No word error rate, naturalness score or end-to-end human booking performance is established.

| Public input | Segments | Decoder label Hindi / English | Empty | Empty under 1.5 s |
|---|---:|---:|---:|---:|
| hi_000008.mp3 | 116 | 115 / 1 | 12 | 11 |
| hi_000004.mp3 | 139 | 139 / 0 | 12 | 8 |

## Verification log and release limits

- The first opt-in discovery run reported 14 failures and one error out of 700. The planner bypassed existing dialogue contracts. Some tests simulated the previous model interface, and others exposed real changes to directory and scheduling behavior. After integration the 15 cases and 19 then-current focused tests passed. One temporary malformed Hindi catalog line prevented startup during a later trial. The catalog was corrected and the isolated test stack was recreated.
- Full API discovery subsequently passed 707/707 in each engine using independent temporary databases. The final additions for verification resistance, handling partially answered public questions and recovering a rejected draft came later. On that final code, all 257 affected API tests passed, including 28 contextual tests. These counts overlap. There was no further complete discovery after those last additions. The controlled API tests are separate from actual Ollama replays.
- [Run summaries](verification.txt) record the suite and offline audio results. Voice service discovery passed 145/145. Repository-level test discovery passed 4/4. The private model listener startup, identity-guarded shutdown, and cleanup of the temporary Docker projects were exercised. Synthetic fixtures and operator review are still required for release.
- [Reproduction details](README.md) distinguish the full paired runs, the mixed-language follow-up, the broader rerun with both added booking scripts, and the final eight-case replay. The full matrices were not repeated for every later narrow change. The exploratory runs shared CPU with other isolated checks and must not be used to compare model speed.
- The current app on localhost retained its old selection during testing. Only disposable stacks used the new engine. No commit, push, model replacement, external API credit spend, frontend deployment, production database write or real patient communication was performed.

Before deployment, confirm public facts and policy wording with the hospital, including street address, fees, third-party access and verification recovery. Review false escalations, warning thresholds and lost-caller follow-up with clinical staff. Validate language switching and short replies with consenting Indian speakers, measure overlap, sustained multi-call performance, and microphone interruption latency. Test staff acceptance, two-way audio and backup routing under outages. The 100 exploratory combinations and the repository tests are separate from the proposed 500-case independently reviewed conversation evaluation. That evaluation and independent human scoring remain outstanding.
