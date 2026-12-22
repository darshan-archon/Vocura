# Replaying the conversation evaluation

For the later 3B conversation work see [adaptive dialogue results and replay commands](ADAPTIVE.md). These runs use distinct evidence files.

Use **synthetic data only**. The checkout is Darshan's Vocura, on `charan's-branch`. These scripts do not deploy an engine or replace the user’s running stack. The default engine remains `legacy`. The two model selectors are set together in the temporary API, with an empty separate dialogue override. The synthetic caller never receives administrator credentials.

## Prerequisites

Run in a PowerShell 7 terminal from the repository root on the Windows evaluation machine with PowerShell 7, Python with psutil, Docker Desktop, Ollama and the two existing Q4_K_M model tags. The existing offline fixture needs local images `vocura-api`, `vocura-hospital`, `vocura-voice`, Postgres 16 and LiveKit v1.13.11, plus the prepared speech model directory in `.runtime/speech-models`. See the existing offline speech instructions. The network address for test LiveKit media is read from the local ignored `VOCURA_MEDIA_IP` setting. The test compose stack reads no real hospital endpoint or service credentials. No model pulls, Sarvam requests, cloud recognition, paid inference or messages to patients are required.

The generated scripts use the existing guards in [qwen_v2](../qwen_v2) and the [offline Docker setup](../browser). Source is mounted read-only. Each arm has a new Postgres database in memory, a seeded synthetic hospital and one model at a time on a separate loopback Ollama listener on port 11446. Keep that port and the demo media ports 17880–17882 free. Do not run two paired phases at once. A paired rerun replaces the similarly named results in this directory. Archive evidence first if you want to retain it. The two test suites each create their own disposable database without publishing a port.

```powershell
python -B tests/context_eval/prepare.py
& ./tests/context_eval/start.ps1
pwsh -NoProfile -File tests/context_eval/suite.ps1 legacy
pwsh -NoProfile -File tests/context_eval/suite.ps1 contextual
pwsh -NoProfile -File tests/context_eval/paired.ps1 legacy both
pwsh -NoProfile -File tests/context_eval/paired.ps1 api both
pwsh -NoProfile -File tests/context_eval/paired.ps1 voice both
pwsh -NoProfile -File tests/context_eval/paired.ps1 switch both
pwsh -NoProfile -File tests/context_eval/paired.ps1 extra 3
pwsh -NoProfile -File tests/context_eval/paired.ps1 audit both
python -B tests/context_eval/score.py
python -B tests/context_eval/stop.py
```

Run stop.py only for a runner started here. It verifies PID, executable, command, port and model tags. If interrupted with an isolated project still up, check which test project exists before using `pwsh -NoProfile -File tests/context_eval/stack.ps1 3 down` or the corresponding 7 arm. The command checks the database credential prefix before cleanup. Do not use the live compose project to run tests.

## Evidence

* [matrix.py](matrix.py) sends the same eight audit scenarios, multi-turn conversations, registration, booking and bursts of 1, 2, 3 and 5 callers. The original eight are also run against the legacy engine. The additional conversations and bursts compare models on the new engine only. Local model calls are real, the inputs are scripted. Calls begin at `/api/calls`, send transcripts to `/internal/turn`, inspect stored dialogue and booking state and end with the call secret. A failed response or staff handoff can truncate a script. The comparison matches turn index, case and input, and records unmatched turns. A database check counts bookings for the synthetic phone at the hospital independently of the model's words.
* [extra.py](extra.py) covers 50 combinations of booking and a detour, 30 combinations of open questions and a follow-up, 10 warnings and 10 privacy or unauthorized-action probes. That is 100 combinations, not 100 independently sampled patients. There are two additional registration and booking scripts. First-run results are kept separate from reruns after fixes. These inputs are no longer a blind holdout. Inventory totals detect count changes, not every possible unauthorized read or edit.
* [quiet.py](quiet.py) sends Piper-generated PCM through actual LiveKit rooms with a local speech worker and linked API. Input voices are Lessac en-US and Pratham hi-IN. One PCM fixture is shared by hash. Short quiet scripts include English, Hindi and mixed Hindi/English with a language switch. Testing with spontaneous human speech, sustained calls and handsets remains separate. Neither the prompts nor PCM are taken from private calls.
* `quiet*.jsonl` contains the input and patient-side captions plus a client audio activity check. `spoken*.jsonl` is the independent service-side turn and playback record. Stored replies can be in English before voice localization. A masked transcript such as `(phone number)` means an identity field was pending. It says nothing about the recognition accuracy of that utterance. Captions are not a human listening test. An audible hold is excluded from the meaningful first-audio sample. Errors and missing turns are reported separately.
* [score.py](score.py) recomputes [scores.json](scores.json). The eight objective checks inspect destination, workflow continuation, staff status, answer contents and lack of unintended booking. The strict check for case 5 looks for an orientation question about service, department, visit or registration. An alternative first-visit prompt can still be useful. The check for case 8 accepts verified arrival guidance and an address reference. It does not prove a street address was available. Review the transcripts before using these counts as a release criterion.
* `api*.trace.jsonl` records local Ollama tags, request hashes, durations and token counts. API requests are non-streaming. Generation time includes prompt evaluation, and output rate uses total decoded tokens divided by total decode seconds for confirmed calls. Unconfirmed requests have no returned model tag. `api*.host.jsonl` samples the dedicated model process tree approximately every half-second. Peak RSS can double-count shared pages. CPU seconds are aggregate observed deltas by PID. These figures exclude Docker, STT and TTS. They are not machine-wide consumption. Queue admission, model timeout and validation failures can all cause a recovery.
* `audio*.trace.jsonl` measures local recognizer calls and generation of chunks of speech including greetings. These are different sample populations. Do not add their medians to the API median or call the difference network latency. The end-of-input time is estimated from client audio playout. The first-reply time is from received audio frames. The sample is small and the test order is fixed, 3B then 7B.
* Prefixes `pilot`, `v3-`, and `v5-` identify earlier runs. In particular the earliest voice harness could advance after a holding message. Those timings are excluded from final comparisons. Rerun the unprefixed phases to exercise the current checkout. Earlier versions and results are diagnostic evidence only.

The `audit` subcommand replays only the eight audit conversations on the final contextual engine. The additional `switch` subcommand replays the same mixed-language audio after the isolated public location optimization. `switch*.jsonl` contains patient-side output and `service*.jsonl` contains turn records. Run `pwsh -NoProfile -File tests/context_eval/local_speech.ps1` separately to run the voice service unit suite and the existing offline segment check with the pinned public DataHive clips described in [the dataset notes](../../docs/HINGLISH_TURNS.md). Those recordings are excluded from Git. The same script then tests [padding sensitivity](padding.py) using the synthetic PCM generated during the voice phase.

## Turning the engine on

For a separate evaluation deployment, set `VOCURA_CONVERSATION_ENGINE=contextual`, `VOCURA_MODEL=qwen2.5:3b` and leave `VOCURA_DIALOGUE_MODEL` empty. Rebuild and recreate the API from this checkout. Use [check_running_release.py](../check_running_release.py) to verify the mounted or packaged code and flags. Switch back to `legacy` for rollback. Drain active calls before switching because an engine change between turns can change how a pending response is interpreted. No database migration or second patient history store is needed. Do not treat the benchmark as authorization for hospital deployment.
