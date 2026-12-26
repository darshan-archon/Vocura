# Booking interruptions on Combined

Base c987c61 with local changes. The desktop stack was rebuilt using compose.yaml, compose.override.yaml and compose.groq-demo.yaml. The running API reported unified, openai/gpt-oss-20b, public dialogue and workflow help enabled, mock false, and 0 of 32 localhost reservations used at verification. The local module checksum matched the container. No database reset. A plain Compose invocation without the extra override can turn the feature off. The demo requires the existing process credential and an available ledger.

## Boundaries

The decision in services/api/control/decision.py recognizes a read during a phone, phone readback, birth date or code step. Process explanations for new registration dates stay local. Workflow help uses the internal voice-turn endpoint and requires a completed preceding playback receipt. Typed, interrupted, stale, offered, private record, mutation and handoff paths remain local. Unknown wording may also stay local. The provider sees an ordered sequence of reviewed semantic cues, current check type, previous support move, language and process fragments. It does not receive raw patient history, digits, identifying values or a booking tool. This remains a restricted dialogue model. The validator requires one grounded meaning and limits connecting language. Some legitimate phrasing is rejected.

The workflow controller retains the draft and verifies the stage, controller revision, turn count, ownership and previous turn. Inference uses the revision before the savepoint, since the submission and playback events roll back during deferred reads. A committed earlier dispatch can be advanced across intervening local turns. The provider budget is shared. Known generation errors returned as HTTP 400 count as failures with finite recovery. Other 400 errors and authentication failures retain the operator lock.

## Measured results

All trials used synthetic caller text through the API and simulated playback receipts with a local Ollama relay. No physical microphone or real patient. The three initial booking requests per run are backend controlled.

- [Earlier scripted replay](../tests/evidence/booking_live5.jsonl) accepted six of six hosted replies. The first integration had a missing language attribute, suppressed replies and a false urgent handoff on an input-method question. See [failed replay](../tests/evidence/booking_dry2.jsonl).
- [Fresh interactive turns](../tests/evidence/booking_fresh2.jsonl) were entered one at a time by the coding agent. A crowded-room question got a generic clarification. Two Hinglish purpose questions did not get explanations. No hosted reply was accepted. The outage rows here use a different script.
- [Final replay](../tests/evidence/booking_checked.jsonl) reused those nine turns after corrections. All nine returned answers, the phone stage was preserved and no handoff occurred. Groq produced three of six accepted detours. The other three used local sources after two validation failures and a provider generation error. The next hosted request after that error succeeded. The median API time was 2964 ms and the maximum 6238 ms while regression tests were running. The matching outage arm returned nine answers with a median of 2028 ms. These figures exclude audio. A response count is not a fluency score.
- A separate simulated provider test in services/api/test_model_router.py completed the phone and birth-date checks, doctor selection and confirmation with two interruptions. Related tests cover a bare yes after a readback detour, privacy, replay, refusal and distress. Provider 78 and repairs 150 passed per engine on the final run. Dialogue 199 and contract 94 passed per engine during development. Groups overlap and some tests force unified mode.

To repeat without live spending, set V3_REPLAY_DIALOGUE to fresh_booking and run the command below in the existing Docker and Ollama lab. Use a new output path.

```powershell
$env:V3_REPLAY_DIALOGUE='fresh_booking'
python -B -X utf8 tests/evidence/decision_provider.py tests/evidence/new_booking_trial.jsonl --dialogue
```

Remaining work includes a blinded conversation sample, physical voice tests, more natural alternatives for unsupported wording, and latency under load. Localhost availability was checked separately from the isolated Groq trials.
