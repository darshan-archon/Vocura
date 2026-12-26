# Booking interruptions, language support and staff recovery

Local Combined worktree. Synthetic fixtures only. No push. The running demo uses unified control with selective Groq openai/gpt-oss-20b and local fallback. Enabled does not establish provider quota.

## What changed

- The controller recognizes bounded directory questions, including a cut-off question followed by “My illness”. A prompted reason is checked against the connected hospital catalogue before generic conversational recovery. An absent department is reported as missing on this aside. It cannot select a doctor, write an appointment or clear a handoff. A request to book a missing service still follows the existing staff route.
- A whole self-report of feeling fine while waiting adds Caller update to the handoff and a single audit event. Staff see the report. A repeat offers help with public information. This does not cancel an urgent review, claim connection, or interpret distress as a retraction. Explicit return to reception remains available for eligible unclaimed voluntary transfers.
- Strong unsupported language signals from transcripts and speech hints ask for English or Hindi, including while waiting. Test coverage includes Telugu and Tamil text, uncertain confirmation, mixed emergency and verification state. Short speech, romanization, shared scripts and ASR mistaken for a supported language remain limitations.
- Workflow composition now pins the required relationships in privacy and phone explanations. Paired public facts are validated separately. The Hindi fee predicate is already complete, so check its exact bound structure. Avoid redundant local inference for narrowly bounded process questions. Keep hard safety checks and screen extra clauses.

## Evidence

Run from the repository root with Docker and the existing model cache. Use new output filenames. No credentials needed for these simulated Groq runs.

~~~powershell
python tests/v3_lab.py provider
python tests/v3_lab.py contract
python tests/v3_lab.py repairs
$env:V3_REPLAY_DIALOGUE='fresh_booking'
python -X utf8 tests/evidence/decision_provider.py tests/evidence/booking_repeat.jsonl --dialogue
$env:V3_REPLAY_DIALOGUE='speech_check'
$env:V3_AUDIO_EXCHANGE='1'
python -X utf8 tests/evidence/decision_provider.py tests/evidence/audio_repeat.jsonl --dialogue
~~~

- Provider 84, contract 94 and repairs 150 passed per engine (legacy and unified). Repairs preceded final paused-language tweak. Provider and contract reran after it. These are overlapping regression suites, not unique patient journeys.
- Local evidence files under tests/evidence are run artifacts. timed_before.jsonl reproduced 3 live failures in 6 eligible turns. English privacy lacked the process fact, Hindi paired payment and fees failed generation, Hinglish follow-up lacked a relation. timed_after.jsonl accepted English privacy (2039 to 1371 ms for that API turn), then hit HTTP 429 on the Hindi pair. The final two live fixes are unconfirmed. timed_mock_checked.jsonl accepted 6/6 simulated compositions and exercised the outage arm separately. No rejected raw generation is required.
- Matched 9-turn outage arms in timed_before and timed_after had median API times 1567 and 984 ms. Local inference timings fell from 19 to 13 entries. A later concurrent test run timed_mock_checked had a 3484 ms outage median. Small samples with variable load, no guaranteed speedup.
- voice_try.jsonl used improvised synthetic turns. speech_replay1.jsonl caught an unexpected transfer for the missing Dermatology listing. speech_replay2.jsonl replayed speech_check.json (three turns each English, Hindi and Hinglish) without urgent flags or hospital writes. The caller got the missing listing and choice to request staff. Median summed time 3324 ms (1286–4174) during other tests. Piper caller and reply through LiveKit, local ASR with known language, actual FastAPI internal turn and isolated Postgres, local Qwen and simulated Groq. Sum of recognition, API and time to first remote reply frame excludes speech endpointing. This does not validate a browser microphone, human speech, full worker VAD, staff connection, a completed booking, or clinical safety.
- Deployment used local image layers after registry metadata failed. Dependency manifests matched the running images. Compose waited for healthy API, web and voice. Source hashes for main.py, workflow_dialogue.py and worker.py matched. No database rebuild.
