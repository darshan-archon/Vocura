# Voice responsiveness and recovery · Combined local worktree

The [runtime map](VOCURA_3_RUNTIME_MAP.md) describes the active and optional routes. All hospital records here are synthetic. No participant was recruited. Public recordings stayed in offline local tests and were never sent to Groq or Sarvam.

## Paired load trial

Run in PowerShell at the checkout root with the installed models, Docker images and local Ollama.

~~~powershell
python -B tests/evidence/turn_load.py tests/evidence/repeat_ref.jsonl reference
python -B tests/evidence/turn_load.py tests/evidence/repeat_new.jsonl candidate
python -B tests/evidence/worker_trial.py en hi review
~~~

The reference disables just the new closed process classifier, not the entire change set. Each arm creates a temporary database and uses the real /internal/turn API with synchronized groups of 1, 3 and 5 synthetic callers. Each person starts a booking and asks two process questions. Qwen2.5 3B has two model places. Groq uses a simulated transport, with real budget checks. The five-caller group encountered the test quota. A real upstream network call adds latency. The paired run preceded the expanded Hindi and Hinglish grammar. Raw local files are tests/evidence/paired_reference.jsonl and paired_candidate.jsonl.

| Callers | Turns | Median before → after (ms) | Maximum before → after (ms) |
|---|---:|---:|---:|
| 1 | 3 | 1885 → 414 | 2022 → 2395 |
| 3 | 9 | 1836 → 1163 | 3090 → 2955 |
| 5 | 15 | 2628 → 633 | 3671 → 3237 |
| All | 27 | 1885 → 633 | 3671 → 3237 |

All 27 response texts matched across arms, all remained at phone collection, no unexpected urgent flags, no hospital writes. Across 18 process questions the median changed from 1798.5 to 233 ms. The single-call maximum increased. These are short bursts on one machine with other activity and possible cache effects. They exclude VAD, STT, TTS and network audio and cannot predict typical hospital latency.

## Human speech

Local root is .runtime/voices. For the offline voice container mount that directory at /fixtures, its sample directory at /sample, .runtime/speech-models at /models and tests at /tests, all read-only. Set PYTHONPATH=/app:/tests, SPEECH_MODELS=/models, LOCAL_HINDI_MODEL=indic, VOCURA_LOCAL_HINGLISH=1, HF_HUB_OFFLINE=1 and use --network none. Do not distribute the audio. See [speech sources and licensing](SPEECH_EVALUATION.md) and [DataHive details](HINGLISH_TURNS.md).

~~~text
python -B /tests/evidence/human_load.py
python -B /tests/check_quiet_dialogue.py /fixtures/datahive --mixed
python -B /tests/check_quiet_english.py /fixtures --offset 84
python -B /tests/score_speech.py --set mix --split test
~~~

The first test used three local recognizers, two CPU threads per Whisper instance, synchronized on the first 16 clips per group. The remaining 8 Hindi and 8 Hinglish clips were scored but excluded from latency. Different clip lengths and scripts make these groups unsuitable for comparing model speeds directly. WER counts word insertions, deletions and substitutions divided by reference words. Script and spelling differences can count as errors.

| Group | Clips | Edits / words | WER | Median decode (ms) | Maximum (ms) |
|---|---:|---:|---:|---:|---:|
| L2-ARCTIC, Indian English read speech | 16 | 4 / 147 | 2.72% | 1268.5 | 3949 |
| FLEURS Hindi | 24 | 64 / 520 | 12.31% | 3936.5 | 7285 |
| CoSHE mixed speech | 24 | 1109 / 1939 | 57.19% | 6828.5 | 13208 |

In a separate fixed-language decoder run on the same 24 mixed recordings, 1298 edits / 1939 words (66.94%). No claim of improvement over prior published WER runs. L2-ARCTIC private-window comparison had 4 errors in each configuration but two changed transcripts. The two complete DataHive Hindi dialogues yielded 116 and 139 VAD segments, 12 empty in each. 19 of 24 empty segments were shorter than 1.5 seconds. They are unscripted everyday conversations between people, without hospital intent labels.

## Conversation evidence

The interactive LiveKit experiment used improvised text synthesized via Piper, then local speech recognition, the real API, simulated Groq and a remote reply audio receiver. No browser microphone or humans in these rooms. Three five-turn conversations ended through the call-end endpoint. interactive_long2.jsonl exposed an unnecessary transfer, misunderstood typing questions and repeated verification. voice_recovery2.jsonl was incomplete after a silent answer. voice_recovery3.jsonl completed 15 turns, gave the English caller specific chat controls and accepted the Hindi-script mixed typing request. It still misheard the polite Hindi introduction and OPD. These were subsequently tested through API regressions, including a request to clarify an unknown fee. A correct Hindi price and method must remain bound to their reviewed source spans. Do not use this replay as evidence of a human booking.

The separate worker_trial.py test launches the real local worker, LiveKit, API, PostgreSQL and demo hospital without external speech keys or exposed ports. Early trials failed because of the fixture sign-in configuration, loopback RTC, a local provider crash and stale greeting assertions. The corrected three-room run included a recorded Hindi greeting and a recorded English pain complaint. The review case reached staff review, with first audio 13.56 seconds after the complaint. No proof of staff connection. English and Hindi runs initially failed their expected wording after the API returned a valid invitation to ask a question in English and an apologetic capability listing in Hindi.

A second three-room local trial (worker_trial.py en hi booking) passed all six English exchanges. Five first-audio measurements were 5.46, 6.90, 4.85, 5.26 and 6.69 seconds. A hold was reported without a measured first answer on the other turn. Hindi timed out waiting for the capability answer containing जानकारी. Booking reached a preference, pause, correction, repeat and phone step but timed out expecting पूरा नाम at readback. The assertion alone doesn't distinguish a wrong transcript, wrong wording or absent audio. Neither full flow passed that trial.

## Groq and recovery

The Hinglish rephrasing of why a mobile number is needed passed live validation in phone_recheck_live.jsonl (666 ms API, 546 ms Groq). The preceding explanation used a deliberately simulated outage. Hindi fee plus UPI had an earlier language rejection, a rate limit, then HTTP 200 with invalid provider composition (fee_recheck_live2.jsonl, 2277 ms API, 764 ms Groq). The rejected draft was not saved and the precise last rejection was not identified. A narrower phrase format and a larger allowlist of safe diagnostic labels were added. The final fee_recheck_live3.jsonl received a rate limit and a cooldown of 864 seconds. No further retries. Both returned the verified local fee and accepted methods. That fallback is a correct caller result, not evidence of a validated live composition.

## Changes and regression checks

Closed, fully recognized process questions avoid duplicate inference under the unified controller. Hard warnings and cross-turn screening still take precedence. Clarification protects an unknown service fee. Repeated typing requests get actionable instructions, staff corrections can be acknowledged while requests remain open, and an unfinished doctor question gets longer to finish. The worker reuses an HTTP client within a job and avoids treating a local voice dictionary as a cloud streaming adapter.

During this work, isolated legacy and unified runs each passed 200 dialogue and 119 provider tests. Earlier groups passed 94 contract, 150 repairs and 438 conversation tests per engine. These suites overlap and were run at different revisions. The voice suite passed 145 tests. Test doubles do not establish cloud availability or live patient performance.

## Final Hindi worker replay

The first solo replay showed a correctly transcribed capability question after refusal falling into help_fallback. The unified controller now preserves the refusal and answers a complete Hindi capabilities question before the generic composer. The regression also rejects the previous apology. After this change both dialogue suites passed again. The isolated local worker replay (worker_trial.py hi against the candidate API image) passed five transcript and audio checks. First audio in seconds was 2.67, 2.27, 3.14, 3.56 and 1.71. No hold was detected. This was one scripted room, not a repeat under three-room load. The same candidate was applied to localhost with no active calls.
