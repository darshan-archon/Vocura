# Choosing a local receptionist model

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

See the [subsequent 3B comparison](QWEN_3B.md) for the new server-wide qwen2.5:3b option. The original run below predates this change.

Baseline 1833415 on Darshan's feature branch. The work covers API configuration, the model cache, conversation repair, Compose, the release check, synthetic replay and the evaluation index. The first comparison predates the shared privacy, pause and frustration corrections described below.

## Decision and configuration

Keep Qwen3.5 4B as the default on this machine. 9B is selectable for experiments. It reduced one extra tool selection on a Hinglish example but its runtime cost caused missed conversational turns at the current deadlines. Neither model can be trusted to authorize a hospital operation or to handle every warning alone.

Set `VOCURA_MODEL=qwen3.5:4b` or `VOCURA_MODEL=qwen3.5:9b` in the local Compose environment and recreate the API during an idle window. Leave `VOCURA_DIALOGUE_MODEL` empty. This legacy override selects only the planner, still allowing qwen2.5:3b. Mixing model sizes may cause swapping on shared memory. Never pass model names from a caller. Unsupported global names fail at startup. The API image must contain these changes.

## Actual execution path

1. LiveKit and the local worker deliver the recognized turn to `/internal/turn`. The API takes the call lock, checks handoffs and urgent language, and resolves supported closed questions or workflow actions before considering model work.
2. The shared Ollama gate calls `/api/chat`. `main.booking_intent` accepts only book, staff or other. `knowledge.pick` selects a passage index. `desk_dialogue.Context.evidence` and `dialogue_tools.scene` project recent topics, identity stage, pending task, partial input and suspension into bounded context. `dialogue_tools.propose` selects from available topics or supplies a constrained question. These are structured decisions. There is no unrestricted hospital tool exposed to either model.
3. `model_memory` includes the selected model in persisted decision keys. Open dialogue stays per-turn. The API releases the call lock during deferred inference and checks state again before committing. A model result cannot substitute for identity, a selected slot or confirmation.
4. One model slot, an eight-second request timeout, a fourteen-second turn budget, a shorter optional planner budget and the existing breaker apply to both. After repeated failures the gate rejects work quickly. Failed screening goes to staff. A failed planner may use a verified guide answer or a clarification. The integration adds no second provider, silent model swap or operation retry.
5. The worker checks for new speech or takeover before sending the authorized answer to the existing TTS path. Only the measurement client streams model tokens. Speaking a partial intent or unvalidated tool selection would bypass the response checks.

## Same-input model comparison

Both existing local Ollama models used 4,096 context slots, CPU placement, thinking off, temperature zero and the original per-task output limits. First model was 9B, then 4B. Tags were 56671c2ab938 and d8b0f5e9760c respectively. No new downloads. All 24 pairs of request bodies matched after removing only the model tag. [Captured prompts, schemas, synthetic history, results and outputs](OLLAMA_RESULTS.json) provide the exact inputs. The direct test uses the actual request builders, substitutes an instrumented streaming transport, then returns the assembled content to the real parser. Its 65-second measurement timeout deliberately separates raw ability from the unmodified application deadlines.

| Milliseconds unless specified | 4B | 9B |
|---|---:|---:|
| Unloaded model, first content / total | 7,922 / 8,598 | 15,168 / 16,244 |
| Ollama load component | 3,679 | 8,502 |
| Warm first content, P50 / P95 / max | 3,519 / 4,207 / 4,251 | 6,606 / 7,190 / 7,326 |
| Warm complete, P50 / P95 / max | 3,922 / 4,946 / 4,994 | 6,820 / 8,344 / 8,411 |
| Warm output tokens/s, median | 8.78 | 5.49 |
| Exact choices across 24 generations | 15 | 18 |
| Classifier agreement | 12/12 | 12/12 |
| Exact topic sets | 0/9 | 3/9 |
| Guide passage | 3/3 | 3/3 |
| Ollama resident GB, decimal | 3.15 | 6.19 |
| Peak sampled system memory, MiB | 24,826 | 27,376 |
| Minimum sampled available, MiB | 7,084 | 4,534 |
| System CPU %, median / P95 / peak | 89.4 / 100 / 100 | 82.45 / 99.7 / 100 |
| CPU samples with tag resident | 87 | 146 |

Each model ran eight inputs three times. One cold request per model means unloaded from Ollama, with possible OS file cache. Warm statistics cover 23 responses using nearest-rank P95. Token throughput uses Ollama evaluation durations. Hardware figures represent the whole active system during the resident sampling windows, including Docker and background activity. Sampling used psutil and Ollama process status with approximately one second of CPU sampling per observation. Ollama reported 100% CPU placement and zero model bytes in VRAM. Separate Radeon engine utilization was not captured. Models ran sequentially.

Both recognized the Hindi booking and Hinglish chest warning in the classifier probe. Both picked documents plus arrival for the Hindi paperwork question when only documents were requested. For “Gaadi kahan chhod sakta hoon?” 9B picked parking, 4B picked parking plus directions. For “I really don't feel comfortable giving that out” the original shortlist excluded decline, so 9B chose help and 4B chose next. This is a tool eligibility defect. The three repetitions of one lexical distinction explain the whole score gap. The data cannot establish general language superiority.

## Measured application behavior

The real isolated API used a fresh PostgreSQL and synthetic hospital per arm. See [the initial and follow-up inputs](../tests/compare_reception.py). Handoffs terminate the scripted sequence, so the first run observed 33 turns for 4B and 29 for 9B. No identity attempt errors or unintended bookings appeared in those turns. Compare only the 29 common turn positions. HTTP median / P95 / max were 39 / 5,223 / 8,029 ms for 4B and 40 / 8,187 / 8,210 ms for 9B. Most turns bypassed generation. A fast fallback can still mean a poor outcome.

* The privacy sequence preserved five digits, answered why verification mattered and a paperwork detour, then awaited consent and requested only the remaining digits. Both arms retained the corrected Thursday afternoon preference across a booking detour. Both handled a direct staff request and an independent breathing warning. In the follow-up set both switched a real schedule answer into Hindi and back before starting verification.
* Only one eye doctor was free in the tested period. Both arms correctly withheld the second choice but the clarification lost useful context. “Book that” after language changes then yielded generic help. That interaction remains weak. A separate two-provider contract test verifies the chosen second doctor, offer, confirmation, duplicate delivery and both booking records.
* In the initial ten conversations 4B requested staff three times, including a false urgent response to frustration. 9B requested staff seven times. One was explicitly requested. A failed passage lookup followed by two eight-second screening failures opened the breaker. Four further screens failed fast. One patient asking about a snack got the approved canteen information with 4B and a staff referral with 9B. The 9B billing sequence ended before the subsequent warning, so the separate direct warning test matters. These counts are sensitive to order, concurrent activity and the unchanged thresholds.
* The 4B follow-up turn “I need a moment” incorrectly received urgent handling. 9B replied with a question, then missed a privacy objection. The shared repair recognizes a complete pause during verification, negative comfort statements and complete feedback about the conversation. The planner also has a wider privacy vocabulary. This does not strip clinical words or accept a fragment as consent. New tests cover protected digits, refusal, warnings appended to a pause or feedback, free-text screening and blocked slots. The original pre-fix model scores are retained. Current request builders now include decline for the previously excluded example.
* The six-turn [continuity call](../tests/browser/dialogue_calls.py) used LiveKit, identical Piper caller input, offline hybrid recognition with cloud credentials absent, and local TTS. Both completed. Audio for “I'm not sure where to start” arrived after 7.26 s with 4B and 8.43 s with 9B. The 4B planner answered. The 9B planner timed out and the API issued a recovery question. Successful audio delivery alone would have hidden this difference.

## Three new calls per model

Each fresh call said “I need an appointment” and then “I'm not sure where to start.” The first sentence established the phone stage. Only the second invoked the planner. The same local voice pipeline sent and received actual audio. The two containers share a clock. A separate observer polled for committed replies. Ready time measures the first visible committed reply after the end of the transmitted input, including recognition and server processing. Poll intervals at detection were at most 30 ms. Audio measures the first non-silent agent frame received at the caller. No hold phrase was detected. Each trial remained at the phone stage without consuming a verification attempt.

| Open question only | 4B | 9B |
|---|---:|---:|
| Reply ready, all three ms | 5,486 / 5,282 / 5,424 | 7,508 / 6,772 / 6,700 |
| Ready P50 / P95 / max | 5,424 / 5,486 / 5,486 | 6,772 / 7,508 / 7,508 |
| First audio, all three ms | 6,075 / 5,770 / 5,973 | 8,238 / 7,192 / 7,459 |
| First audio P50 / P95 / max | 5,973 / 6,075 / 6,075 | 7,459 / 8,238 / 8,238 |
| Planner answers / recovery answers | 3 / 0 | 2 / 1 |

With three observations nearest-rank P95 equals the maximum. The result supports using 4B for this particular interaction. Both feel slow compared to a receptionist. These measurements are separate from the earlier continuity test.

The final targeted regression suite passed 78 tests for each setting. Tests for bad structured data, hospital errors, booking, rescheduling and interruption simulate faults or model decisions. This is evidence for the shared backend protections. It cannot establish that one model completes transactions more reliably.

## Repeating the tests

Use the isolated [recovery Compose setup](RECEPTION_RECOVERY.md) with the offline and direct overlays, local API source mounted under /app and tests/browser available in /browser. Use fresh projects, a random test password with the isolated- prefix, local speech models and no external keys. Pass VOCURA_MODEL under the isolated api service environment and keep the planner override empty. Stop any previous test model between arms. Check free memory and Ollama placement throughout. Keep only one active large model. The test API has local demonstration credentials and must never be exposed.

1. After API startup unload the selected test model once. Pipe [compare_ollama.py](../tests/compare_ollama.py) to Python inside that API. The first turn includes Ollama model loading. The script requires an empty runner list. Compare the resulting JSON request fields after removing the model name, or use the archived inputs for the original schemas.
2. Pipe [compare_reception.py](../tests/compare_reception.py) to the isolated API. Then run the offline voice worker's `python -B -u /browser/dialogue_calls.py continuity`. Check both audio and matching turns.dialogue dispatch records. Repeat the API script with `--followup` for the second set. No live model instruction is supplied by an external caller.
3. Run `python -B -m unittest test_enquiries test_dialogue_v2 test_continuity test_hospital_link test_hospital_desk.VoiceJourneyTests.test_checking_and_moving_an_appointment test_model_selection` in the isolated API test process. Provide MAX_ACTIVE_CALLS=500, MAX_CALLS_PER_MINUTE=10000 and CALLS_PER_ADDRESS_PER_MINUTE=10000 only to that test process. The first 9B run inherited the small demonstration admission limit and two typed turns returned 404. The larger test allowance avoids queueing the many fixture calls left open by the unit suite. Normal application settings were unchanged.
4. Start [observe_turns.py](../tests/observe_turns.py) inside the isolated API just before [compare_voice.py](../tests/browser/compare_voice.py) inside the offline worker. Allow no unrelated calls. Match the same synthetic call and turn index. Store only aggregate metrics and synthetic, reviewed examples. The committed data omits call IDs and clock values.

## Limits

The booking, rescheduling, lost hospital response, sold-out slots, invalid output and timeout tests use the real API and PostgreSQL with controlled model or hospital behavior. They test workflow integrity, not a generative model's ability to write appointments. SQL state, provider-double records and duplicate submission are checked where applicable. Typed interruption flags test control behavior. No new physical microphone barge-in trial was performed. The voice measurements are assembled synthetic speech, not spontaneous conversations with Indian patients. There was no live hospital, carrier, paid provider, clinician or human naturalness panel. No change to the production model default, deadlines or safety precedence is justified by this small comparison.
