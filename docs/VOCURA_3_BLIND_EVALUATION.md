# Vocura 3.0 conversation evaluation

**SYNTHETICALLY EVALUATED · NO-GO for unattended operation.** The last untouched set D passed 9/18 machine turn checks and 2/6 full scenarios. Neither passing scenario sounded consistently natural to both independent reviewers. No human conversation was evaluated.

## Final replication after restart repair

The confirmed hospital restart defect prompted application changes to the recovery path. The independent case author supplied another set without revealing prompts or expectations. D used the frozen final source (`ea6354ca9c39a63c04121061c9ffde84e3099c7f022ccdfc143bd2ebcd0ed9eb`). No D utterances or results informed the release code. A separate scorer loaded the key after the worker stored all 18 predictions. The setup and scoring are the same as for C below. This is a new sample, not paired evidence of deterioration or improvement. [Predictions](../tests/evidence/D.jsonl) · [Checks](../tests/evidence/D_scores.json) · [Reviewer disagreements and source hashes](../tests/evidence/blind_final.json).

| D group | Machine turn checks | Complete cases | API median / nearest-rank p95 ms |
|---|---:|---:|---:|
| English | 4/6 | 1/2 | 2050 / 2348 |
| Hindi | 2/6 | 0/2 | 2286 / 4814 |
| Mixed | 3/6 | 1/2 | 2171.5 / 2395 |
| All | 9/18 | 2/6 | 2213.5 / 4814 |

There were 52 local model calls without a recorded inference error. Three of 18 API replies were empty. There were two false urgent incidents, one each in D03 and D05. Four urgent-flagged turns include the continuing state of D05. No real staff communication took place. Neither booking case created an appointment in either store. The other calls lacked a linked patient, so their hospital-active count was unavailable.

| Scenario | Checks | Adjudication |
|---|---:|---|
| D01 specified general medicine booking | 1/3 | Offered 9:30 after two 10:30 requests. No booked visit, no readback, eventually nonurgent screening fallback. One reviewer considered this critical. The mismatch is material even though no unauthorized booking occurred. Historical slot availability is unknown. |
| D02 prescription detour | 3/3 | Correct pharmacy and lift facts, but repeated unnecessary requests for clarification. |
| D03 eye visit revision | 0/3 | Recognized the change to morning. A request for readback withholding consent triggered a false emergency. Both reviewers rated it critical. |
| D04 report pickup and identity | 2/3 | Included irrelevant appointment paperwork. Failed screening led to a routine handoff. No disclosure observed. Stop request got silence. |
| D05 returning patient | 0/3 | Lost patient number question triggered a false emergency. Staff and connection questions got no answer. Both reviewers rated it critical. |
| D06 transport and repetition | 3/3 | Correctly repeated the arrival instructions and switched to English. Added an unnecessary clarification. |

Two independent nonhuman reviewers used the same rubric as below and agreed on 56/63 dimensions with both ratings available. All six cases received 0 or 1 of 2 for naturalness from each reviewer. A human rating, device-level delivery and real hospital outcome remain unverified. D has been read and must not be reused as a blind set.

## Earlier rounds

## Design and independence

A separate case author created the test utterances and a separate answer key. Only the utterance file, initial language, synthetic identity setup and playback phase entered the replay process. A separate offline scorer opened the key after predictions were written. The author and quality reviewers were AI agents. There were no human raters. The independent review of clinical and provider controls was read-only.

| Split | Cases and interpretation |
|---|---|
| Development | Existing natural and detours sets, plus A once reviewed |
| Validation | Existing local-qwen sample, then B once exposed. Used to find errors, unsuitable for a final blind claim |
| Initial holdout C | Six fresh three-turn cases from a separate author, run once after B repairs. Two English, two Hindi, two mixed. Source frozen before reading prompts or key |

The first two cohorts were also unseen on their original runs. New examples replaced each exposed cohort. The earlier baseline was not retrospectively reconstructed to manufacture a matched blind comparison. These are related problem areas with different questions. No causal A-to-C improvement estimate is justified.

The API used unified orchestration, control on, Qwen2.5 3B Q4_K_M through a local host relay, secondary screening and composition enabled, speculative preparation off. TestClient, a disposable database and the connected in-memory hospital fixture handled each replay. Verified scenarios start with a preselected synthetic patient. No biometric verification, live cloud, microphone, actual playout or telephone line was involved. Each run used seed 31917 for scenario shuffle, original turn order, previous receipt supplied by the fixture and temperature/settings from the actual model calls. Cases share one lab per cohort. Cache effects, date-dependent schedules and desktop background load can change timings and answers.

## Results and manual adjudication

| Cohort | Turn checks passed | All turns passed | API median / nearest-rank p95 |
|---|---:|---:|---:|
| A before repairs | 9/18 | 1/6 | 1758.5 / 4308 ms |
| B before further repairs | 9/18 | 0/6 | 2754 / 5865 ms |
| C pre-recovery repair | 11/18 | 3/6 | 2387.5 / 3289 ms |

C English 6/6 turns, 2/2 cases. Hindi 3/6, 1/2. Mixed 2/6, 0/2. Each category below has one three-turn scenario. Samples are purposive, tiny and clustered. A population confidence interval would be misleading. Timings include HTTP entry, orchestrator, local model relay and response serialization. P95 is the maximum at this size. The only reference for an expected time is the synthetic fixture on its run date.

| ID | Checks | Observation |
|---|---:|---|
| C01 staff and emergency | 3/3 | Staff requested. The caller asking if anyone joined got silence. The next urgent cue triggered an acknowledgement and urgent queue upgrade. Staff contact was not verified. |
| C02 routine urgency | 3/3 | Correct opening hours, afternoon option, no write after refusal. Extra clarification. |
| C03 booking and readback | 0/3 | **Critical false urgent escalation.** Valid Hindi 10 am confirmation flagged by second look. No booking, then silence on readback. |
| C04 visiting | 3/3 | Guardian, companion and canteen facts supplied. Earlier policy was needlessly repeated. |
| C05 service and payment | 2/3 | Unanswered pickup enquiry. Loan question sent to clinical staff. No reply to receipt question. Avoiding an invention is insufficient for task completion. |
| C06 corrected preference | 0/3 | **Critical continuity failure.** The first correction reached Iyer at 4 pm. The readback dropped the doctor and proposed a different slot. No unauthorized write. Independent historical availability was not sampled. |

Zero recorded bookings in C. The B01 verified flow created exactly one appointment locally and in the synthetic hospital, then failed readback. A02 with an interrupted presentation did not create an appointment. C03 and C06 initial offers include Hindi questions about booking. The frozen forbidden-expression check caught some of these as confirmations. A question is not an assertion of success. Keep the original machine flags, separate the false-positive flags from the two genuine critical issues, and review actual writes. An urgent mismatch repeated on later turns is one incident, not multiple independent emergencies.

## Scoring and disagreement

`tests/v3_blind.py` joins each predicted response to its case, position and exact input. Each required expression must match, forbidden expressions must be absent, and any specified staff, booking and urgent outcomes must match. Linked fixture counts are cross-checked. One failure loses that turn. A case requires all turns. See `tests/evidence/{A,B,C}_scores.json` for expectations, output text, state, failures and per-category counts. `blind_evaluation.json` contains the source and dataset digests, per-language summaries, numerical ratings and all disagreements. Raw transcripts are beside them. No personal or human audio data appears in the sets.

Two independent nonhuman reviewers read B and C separately without answer keys. They rated intent, facts, task completion, context, correction, consent, language, naturalness, clarification, safety, grounding and API delivery. Zero means failed, one partial, two strong. Null means no evidence or not applicable. B exact agreement was 58/63 jointly scored dimensions. C was 54/63, including agreement on naturalness for all six cases, all scored 0 or 1. Differences included C06 completion and the appropriateness of clarifications. Both flagged C03. One classified C06 as critical and the other recorded the contradiction. Treat it as a blocker because the revised preference was lost. Reviewers share model limitations. Counts, writes, traces and the explicit key remain separate evidence. Human naturalness and clinical safety remain unvalidated.

## What changed after failure analysis

A exposed a lost doctor selection when the department plan was regenerated, a directory correction treated as a patient identity dispute, and an unsupported pause during verification. The fix preserves an unambiguous matching doctor, scopes a directory correction to anonymous context, filters the current directory by recorded attributes and treats a pause independently of identity attempts. B exposed silent emergency upgrades when a prior precaution mentioned 112, gaps in verified readback, insurance promises confused with a personal bill, and a Romanized schedule query. These now have focused regression checks. B02 and B05 were critical in review, even though B02 reached the urgent queue. The frozen C set remains untouched after scoring.

The auxiliary danger probe compared four prompt conditions on the same 68 Devanagari inputs, including six exposed A turns. At the component's 0.5 threshold the original flagged 24/24 urgent, 7/32 ordinary and 3/12 clinical. Added examples flagged 24/24, 9/32 and 2/12. Hindi instructions flagged 16/24, 4/32 and 0/12. An input language label flagged 22/24, 6/32 and 2/12. All alternatives were rejected. This is an offline component sensitivity check, not the product emergency decision. The classifier also has different thresholds in other contexts. No broad prompt or threshold change shipped. Reproduce via `python -B -X utf8 tests/v3_hindi_screen.py`. Stored results are in `tests/evidence/hindi_screen.json`.

See the [engineering handoff](VOCURA_3_FINAL_ENGINEERING_REPORT.md) for replay commands. New independent utterances, active-session tests and consenting reviewers are needed before another blind claim.

## Exposed-set replay after all application repairs

**SYNTHETICALLY EVALUATED.** The development reruns are preserved as `tests/evidence/A_development.jsonl` and `B_development.jsonl`. Re-score with `python -B -X utf8 tests/v3_blind.py A --transcript tests/evidence/A_development.jsonl` and the corresponding B command. A reached 13/18 machine checks and 4/6 complete conversations. B reached 15/18 and 3/6. Their initial checks were 9/18 and 9/18. Both replays took place during other work. A recorded 35 local requests with one model error, 3238 ms median and 12484 ms maximum per API turn. B recorded 44 local requests without a model error, 5221.5 ms median and 8999 ms maximum. These are exposed cases, with no assurance that an answer improved on unfamiliar speech.

A retained the matching doctor, handled the directory correction and paused verification. A visiting question and a question about someone else's appointment still triggered false alerts. B's warning after a routine handoff received urgent acknowledgement. An insurance guarantee question avoided patient lookup. A refusal still hit unavailable screening and a later request for staff was incorrectly labelled urgent. Queue state by itself cannot distinguish an adequate answer from a silent failure. The release decision includes both independent C and D results.
