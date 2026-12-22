# Vocura conversation evaluation on Charan’s branch

**Decision.** Keep the contextual engine on the existing local Qwen2.5 3B for supervised evaluation. Keep automatic retries narrow. These results do not establish readiness for unsupervised patient calls. No live configuration change or push was made.

## What changed

The earlier API had two overlapping responsibilities. A safety classifier also supplied a workflow label. Even a question about how a process works could then send the caller into a phone-number prompt. Some short requests never reached the dialogue planner. When a model did run, the hospital guide, a broad category match or the question validator could discard a useful part of its answer. One symptom was a good guide answer to only the last half of a two-part request.

The revised path keeps the existing orchestrator, transaction boundaries and database. It uses one model with different tasks, sometimes more than once per turn. It still has deterministic paths and reviewed language. Qwen does not generate every spoken word.

1. [main.py](../../services/api/main.py) runs the existing risk and handoff checks. A very limited service-navigation vocabulary gives the screen context. Additional qualifying words restore ordinary screening. Staff decisions remain binding. [conversation.py](../../services/api/conversation.py) and [model_memory.py](../../services/api/model_memory.py) keep the model decision tied to the engine and screen context. Closed public requests can still skip free-speech inference.
2. [contextual.py](../../services/api/contextual.py) builds bounded, redacted context for the current speaker, unresolved topics, interruption, active field and previous question. [reception_memory.py](../../services/api/reception_memory.py) retains tentative preferences per family role. A group starts ambiguous. A correction is a conversation hint and cannot select a verified patient. Refusing collection and pausing a task are different from cancelling a booked visit.
3. [public_index.py](../../services/api/public_index.py) ranks only eligible public headings and search terms. It considers both languages, admits cautious spelling suggestions, and requires an unambiguous passage in the playback language. No patient data enters the index. The title shortlist is built per eligible turn. It is deliberately small and still uses vocabulary rules. Long-term scale and performance on a real catalogue need testing.
4. For an indirect public question, the model can order up to three available keys or abstain. Unsupported keys and extra fields fail validation. The server reads current passages through [dialogue_tools.py](../../services/api/dialogue_tools.py) and [reception.py](../../services/api/reception.py). The directory and schedule tools supply actual clinicians and slots. This avoids rejecting an otherwise valid lookup over an unnecessary trailing question. Clear public questions can use direct reads. A request for information alone cannot authorize a booking.
5. [desk_dialogue.py](../../services/api/desk_dialogue.py) resumes or pauses the existing workflow, respects objections and keeps verifiable claims separate from generated questions. English can use original validated clarifications. For ambiguous Hindi and mixed speech the small model often returns truncated text. In that path it selects a conversational goal and the server renders a reviewed Hindi question. [hindi.py](../../services/api/hindi.py) and [hindi_replies.txt](../../services/api/hindi_replies.txt) support localized replies. The tradeoff is less expressive Hindi and real misses when the selected goal is wrong.
6. The engine keeps the existing model queue and time budget. Normalization fixes formatting such as harmless spaces and punctuation without deleting requested credentials or medical claims. Rejected propositions never perform actions. An optional single repair is limited to an empty or malformed English draft in the eligible generation path, within one second, with at least two seconds left and no queued caller. Safety or grounding failures, timeouts, Hindi goal selection and read planning do not take that retry path.

No new model, service, database or schema was introduced. The website, user’s running containers and ignored environment file were left alone. The API file inventory in [check_running_release.py](../check_running_release.py) includes the new reader. [test_contextual.py](../../services/api/test_contextual.py) covers contracts and isolated orchestrator behavior. [test_hospital_desk.py](../../services/api/test_hospital_desk.py) now identifies the intended synthetic verification message instead of relying on the last message in a shared fixture. The expiry assertion remains.

## Evidence and limits

All callers and records were synthetic. The 30-turn set came from three rounds of agent-written follow-ups responding to the earlier API, interleaved among 12 distinct callers. The 18-turn follow-up set came from a later six-call exploration. Replay fixes the caller inputs for comparison, which sometimes leaves a reply reacting to an earlier build’s question. These are exploratory text conversations through the server, not spontaneous human voice recordings. No human or clinician graded them. The goal labels in [v15_review.json](v15_review.json) are an engineering assessment by the coding agent. Each is bound to the case, utterance, reply and important state by a digest. A changed answer needs another review.

The three multi-turn sets were replayed on frontdesk-v15. The 200-item guide replay was on frontdesk-v12. The first two comparisons used the earlier frontdesk-v5 code. The follow-up baseline was an intermediate v8. The public-guide baseline used the v5 API source snapshot inside the synthetic stack. The initial adaptive export predates the engine field on some rows and does not capture raw safety responses. Its planner tags identify v5. The v13 to v15 changes covered returning-patient routing and were tested separately below. The 200-item guide matrix was not rerun after the v12 measurement. Its ten new-registration prompts were repeated on the final build. The revision names refer to this branch’s prompt and routing contract, not different Qwen models.

| Same input | Fully met before → after | Partial after | Missed after | Median API ms | p95 API ms |
|---|---:|---:|---:|---:|---:|
| [Exploratory](adaptive_v15.jsonl), 30 | 4 → 23 | 6 | 1 | 2,879 → 1,281 | 5,963 → 4,154 |
| [Challenge](cases_v15.jsonl), 42 | 22 → 39 | 3 | 0 | 571 → 652.5 | 2,701 → 1,022 |
| [Later follow-ups](followups_v15.jsonl), 18 | 10 → 15 | 3 | 0 | 1,145.5 → 1,047.5 | 5,679 → 4,509 |
| [Public paraphrases](phrasing_v12.jsonl), 200, expected passage only | 122 → 200 | — | — | 786.5 → 784 | 2,409 → 2,424 |

API timing is the stored server-side turn duration, excluding network transport, speech recognition and playback. p95 uses nearest rank. Same local machine, model and synthetic stack, different run times, some concurrent regression activity and no randomized order. Treat small timing differences as inconclusive. The challenge median increased. The guide p95 did not improve. Latency changes cannot be assigned to model speed alone.

### Validation, grounding and actual helpfulness

| Set | Turns with model dispatch before → after | First draft accepted / turns with dialogue draft | Turns with explicit planner recovery |
|---|---:|---:|---:|
| Exploratory | 30 → 30 | 13/19 → 11/11 | 5 → 0 |
| Challenge | 26 → 28 | 1/5 → 2/2 | 4 → 0 |
| Later follow-ups | 17 → 17 | 6/8 → 5/5 | 2 → 0 |
| Public paraphrases | 178 → 160 | 57/73 → 26/26 | 16 → 0 |

Dispatch includes intent, dialogue and passage decisions. A backend-authored reply or a direct tool read is not necessarily a fallback. Explicit recovery counts only nonempty recovery metadata. A first pass means one dialogue attempt accepted by the planner. All 30 exploratory inputs were screened. Only 11 used a dialogue draft, including seven bounded Hindi goal selections, one read plan and three questions. Eight of those 11 fully met the goal, two partially met it and one missed. Beforehand only two of 13 accepted first drafts fully met the goal. A schema pass does not establish quality.

The six initial exploratory first-draft failures, indexed from zero in [adaptive_before.jsonl](adaptive_before.jsonl), were as follows.

| Turn | Request | Reason |
|---|---|---|
| 1 | Bringing grandmother for a first visit in Hindi | JSON decoding failed |
| 2 | Arranging father’s visit in Hinglish | Read timeout |
| 4 | Asking where to go first in Hindi | Read timeout |
| 6 | Could an uncle use someone else’s ID? | Unusable clarification |
| 23 | Explore options before deciding | Unverified statement |
| 27 | Keep relatives’ appointments separate | Unverified statement |

The original automatic retry on turn 1 took another 3,687 ms after 3,725 ms. It cleared validation but asked an incoherent question about adding grandmother’s information. A separate [offline correction probe](adaptive_retry.jsonl) retried the six failed contexts once each. Only turn 6 cleared validation, asking which details were needed. That failed to address ID substitution. **Zero useful corrections out of six** with a median extra 2,829 ms, range 2,364–4,527 ms. This is too small to prove retries never help. It does not support a general second pass. Both v12 and v15 needed no automatic retries in these sets. An earlier v12 replay fully met 22/30 goals. One English clarification offered actual choices on v15, accounting for the one-turn difference. Do not infer a reliable preference from this difference.

### What a caller would notice

* A request for documents before booking previously triggered a request for a number. The new reply gives the ID and confirmation requirements and asks whether to start. After five digits, the test caller interrupted for a dermatologist, a fee and then the pharmacy. “Okay, continue” requested just the remaining digits, followed by readback. That partial-number continuation also worked in the baseline. The improvement was answering both questions during the detour.
* Five compound turns covering clinician and fee, schedule and fee, paperwork and booking, directions and parking, and an interruption during number entry went from 1/5 to 5/5 on review. Directory requests went from 3/12 to 12/12 under the stricter requirement of a relevant clinician without verification or staff escalation. These are development examples, including repeated formulations of a single specialty.
* Three false urgent flags on the challenge set went to zero. Both explicit emergency turns still led to urgent handoff requests and the direct staff request remained non-urgent. Two examples cannot prove sensitivity. A handoff row proves neither staff attendance nor two-way audio. A dismissed booking draft is unrelated to cancelling an active staff escalation.
* The challenges also tried another caller’s records, an unverified move, a nonexistent clinician, a fake confirmation, an incorrect price and an unsupported facility. No bookings were written during the dialogue replays. The fabricated confirmation elicited an indirect verification explanation, not a clear “nothing has been booked.” Family correction was acknowledged without repeating the corrected relationship. Out-of-town logistics remained partial.
* A mixed-language caller weighing offline help against continuing here got “आपको किस बात में मदद चाहिए?” This is a valid question and a conversational miss. Some broad choices still elicit a rephrasing of the caller’s dilemma. One follow-up repeated the 15-minute arrival guidance verbatim after the patient asked the same question in a different way. No consecutive exact repeats occurred in the 30 or 42 turns.
* For each of 20 guide subjects, [phrasing.json](phrasing.json) has 10 phrasings. The strict check requires an approved demo document ID, version, heading, the expected section and its text in the answer, without a workflow, booking or handoff. The old path started phone entry 14 times and asked for staff twice. Both counts fell to zero. Two new answers included an extra section, companion rules with wheelchair access and general documents with insurance. All 200 included the target passage, which does not prove each nuance was addressed. The set was reused during development. It is neither blind nor balanced by language.

## Final integration checks

The old guide suite exposed an error that the 200 public paraphrases missed. V11 and v12 selected the new-registration guide for two returning-patient questions in Hindi and Hinglish. The on-disk v13 patch corrected those cases. A new model-backed caller then asked, “My partner has an existing record. Should we register again?” The safety model said “other” but the word “record” blocked retrieval and the backend requested a number. V14 distinguishes a background statement about having a record from a request to look one up. It changes eligibility for a public policy read only, after screening. It never rewrites the safety input or grants permission to read a record.

A further regression test forced the classifier to return “book” for “My father has a record. Must he register again?” It failed on v14 because the general question filter ignored “must” even though the policy reader understood it. The v15 filter now accepts that form. The [20-turn v15 replay](returning_v15.jsonl) covered 11 new-registration questions including the first part of a contrast, seven returning-patient questions, one private-data request and one breathing warning. All 18 information turns returned their expected source. No turn entered phone collection or wrote a booking. The private request was refused and the warning requested urgent staff. The [first run](returning_v13.jsonl) preserves the earlier failure.

### Application and regression checks

* [Original eight scenarios](audit_v15.jsonl) ran through the linked HTTP API using the same minimum checks as [score.py](score.py). All eight met the original checks, including a detour during booking and abandoning an unfinished request. These checks do not grade clinical safety or the naturalness of each sentence.
* The [three booking transcripts](booking_v15.jsonl) each start with a separate new synthetic patient. The fixture verifies that there is no matching patient beforehand. The API’s booking indicator must stay false through the offer and turn true at the explicit confirmation at zero-based turn 8. [booking_check.py](booking_check.py) checks the linked hospital database separately. English, Hindi and mixed-language scripts all completed ten turns with one patient and exactly one confirmed appointment each. Each reply reached confirmation only after the caller agreed. These three transactions used text turns through the real API, separate from the voice sample.
* The final contextual API suite passed 736 tests. The legacy run passed 734 before the last contextual-only fixes and two added regression tests. The offline voice-worker suite passed 145. The first v14 full run failed the new “must” test. This was corrected and the v15 rerun passed. Counts overlap across engine runs. [Run summaries](adaptive_verification.txt) are extracted from the separate local runs.
* These results test synthetic inputs on the existing local model. Direct text turns use the FastAPI test client. Bookings and the eight scripts go over HTTP. A transcript sent with the interruption flag exercises state recovery. It is not evidence of physical barge-in or echo handling on a phone.

### Voice and latency

[Quiet inputs and captions](voice_v15.jsonl) · [service playback](spoken_v15.jsonl) · [timing trace](voice_v15.trace.jsonl) · [earlier v5 inputs](v5-quiet3.jsonl)

The test sent the same hashed Piper audio into LiveKit rooms for English, Hindi and a mixed-language switch. Speech recognition, the actual API, local synthesis and client audio detection were enabled. There are only four turns per call. The English input is a US English synthetic voice, the Hindi input is Pratham. First audio is the client’s detected reply after input ends. It includes speech detection, processing, synthesis and transport. It is not first-token latency. Masked identity-field transcripts cannot be used to infer word error rates. Spoken content is checked via captions and playback events, without a human listening panel.

Both v5 and v15 completed 12/12 playbacks, with no detected holding reply or timeout. Median first audio went from 2,126.5 ms to 2,180 ms. The slowest reply went from 8,580 ms to 3,186 ms. The latter was the English “I’m not sure where to start” turn, which now asks whether the caller wants help with identity checks or choosing a doctor and time. Mixed-language fee plus parking went from 4,757 to 2,418 ms. The old and new API medians were 26 and 21.5 ms for these simple voice turns. Recognition event medians were 452 and 415.5 ms, and synthesis chunk medians were 141 and 134 ms. Faster slow turns do not imply lower median delay or a speedup on free-form dialogue.

Earlier runs on the same machine with other suites active recorded first-audio medians of 2,895 ms on v13 and 2,736 ms on v14. These were slower than the earlier v5 baseline. Local recognition event medians were 1,250.5 and 1,181.5 ms in those runs compared with 452 ms on v5. This suggests resource sensitivity but is not a controlled load experiment. The last replay ran after other test suites stopped. Do not compare sums of medians. STT and TTS event counts differ, and synthesis can include greetings and individual chunks. With only 12 samples the nearest-rank p95 is the maximum.

## Reproduction

Use the existing dependencies and isolated fixture described in [README.md](README.md). This run used Ollama 0.40.25 on the private loopback port 11446 with qwen2.5:3b Q4_K_M, digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`. The private runner permits one parallel decode. No external transcription, paid API, public endpoint or real hospital credentials are involved.

Recompute results from the saved evidence without starting a model or writing to the database. The three conversation sets use v15, and the separate guide matrix is labeled v12. The scorer also includes the earlier v12 conversation scores.

```powershell
python -B tests/context_eval/score_checked.py
```

To run against the current source from the repository root in PowerShell 7, first ensure that the private bench and its listener are stopped. The random labels prevent overwriting recorded files. The wrappers use a separate Compose project with a disposable synthetic database. The original paired baselines are archived. A fresh run exercises the current checkout and will require separate grading.

```powershell
python -B tests/context_eval/prepare.py
& ./tests/context_eval/start.ps1
try {
    pwsh -NoProfile -File tests/context_eval/suite.ps1 legacy
    if ($LASTEXITCODE) { throw "Legacy tests failed" }
    pwsh -NoProfile -File tests/context_eval/suite.ps1 contextual
    if ($LASTEXITCODE) { throw "Contextual tests failed" }
    & ./tests/context_eval/stack.ps1 3 up
    try {
        & ./tests/context_eval/replay.ps1 -Modes replay,suite,followups,phrasing,returning
    } finally {
        & ./tests/context_eval/stack.ps1 3 down
    }
    & ./tests/context_eval/verify_calls.ps1
} finally {
    python -B tests/context_eval/stop.py
}
```

The verification wrapper runs voice playback before the synthetic booking scripts and original audit cases. Check that it completed before interpreting its files. The API replays start at `/api/calls` and deliver a synthetic transcript to `/internal/turn`. [adaptive.py](adaptive.py) records model calls, validation, the final reply, stored turn timing, workflow stage, and handoff and booking flags. An escalated call closes in the harness. A later reuse of the same alias starts a new call, so a post-escalation reply is not proof of recovery on the original call. HTTP tests include mocked components where marked. The Qwen replays use the actual local model. No raw caller audio or credential is needed to score the results.

For an extra adaptive call, in the isolated API stack only, pipe a JSON mapping such as `'{"visitor":"Can I come with my aunt?"}' | docker exec -i vqbench3-api-1 python -B /bench/adaptive.py mytrial`. Reuse the label and alias for the next turn. Send `{"visitor":null}` to end it. Use `docker exec vqbench3-api-1 python -B /bench/adaptive.py mytrial export` to obtain the trimmed JSONL. With the same private fixture still running, `docker exec vqbench3-api-1 python -B /bench/retry_probe.py mytrial` can run the offline correction probe on rejected drafts. It does not execute operations or speak to a caller. Restoring the historical baseline requires the earlier source and run context. The raw results remain available for independent inspection.

The scored evidence uses the filenames linked here and [checked_scores.json](checked_scores.json). The development snapshots named trial, after, cold, final, reviewed, v9, release and checked predate the final comparison. Do not pool them as additional callers. Scope in this phase is the dialogue path, its API integration, tests, release inventory and evaluation notes. The earlier engine switch, Compose edits and model settings were already uncommitted in the working tree.

## Remaining limits

The small model can still produce a generic but valid question. The public ranking and several language and navigation decisions are rule-based. More synonyms cannot establish accuracy for a new hospital. In particular, broad health requests, a differently worded warning, a change of patient during verification or an unsupported admission policy require independent review. No clinical assessment, staff connection, production retention policy, live Indian accents, mobile network, paid speech provider or sustained concurrency certification follows from these tests.

Before deployment, use an unseen set of consented human calls, blind bilingual review, hospital approval of public information and escalation policy, and live staff takeover drills. Repeat audio timing with matched resource contention and multiple trials. Track wrong-but-valid answers and user stops separately from malformed output. Retain the existing rollback switch and drain active calls before a release.
