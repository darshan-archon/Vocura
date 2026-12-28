# Multilingual reception under Groq quota pressure

Combined, 27 December 2026. [Raw sanitized events and statistics](../tests/evidence/combined_cooldown_calls.json). Compare against the [previous paired run](VOCURA_3_VISIT_LOAD.md).

## What the tests mean

Each pair uses a disposable synthetic hospital. Two different RTC rooms book and then move one appointment. Success requires both calls to close, the same reference, the requested replacement time and one booked appointment in the hospital database. Three callers run simultaneously per wave. This is a short concurrent burst test. We have no volunteer calls or all-day load result.

Speech uses the public DataHive greeting excerpt credited in [Quiet mixed calls](QUIET_MIXED_CALLS.md), English and Hindi Piper for scripted task turns, and typed synthetic mobile, confirmation and DOB. The lab uses the opt-in synthetic no-SMS overlay. Sarvam was configured for speech. The cooldown runs explicitly disabled Groq and used local dialogue. The runner makes no claim that every utterance used cloud inference.

Use the [paired setup](VOCURA_3_VISIT_LOAD.md) with the same free-demo opt-in and credentials. Set `VOCURA_LAB_GROQ_COOLDOWN=1` for this experiment and run `python tests/evidence/visit_load.py --free-demo 2`. Use 1 for the single-wave check. The harness now records redacted stage timing spans, separates final wording time and serializes concurrent output lines. One earlier step log interleaved, with complete measured audio and database results.

## Results

| Run | Verified pairs | Successful task turns | Median | p95 | Max |
|---|---:|---:|---:|---:|---:|
| Previous two waves | 5/6 | 39 | 1.482 | 4.933 | 5.337 |
| First cooldown attempt | 2/3 | 19 | 1.490 | 4.463 | 4.463 |
| Revised two waves | 6/6 | 42 | 1.422 | 2.320 | 4.799 |
| Final one-wave replay | 3/3 | 21 | 1.360 | 2.755 | 2.967 |

The revised and final runs had zero handoffs. In the final wave English move consent reached audio in 1.535 seconds with zero reported API model wait. All three readbacks succeeded. A separate English farewell took 5.367 seconds to first audio despite a recorded API time of 39 ms. The room closed and database verification succeeded. STT, synthesis, scheduling and transport cannot be separated from this receipt. A subsequent harness change exports available media stage times on future runs. It has only been checked with a synthetic receipt.

Seconds from client end of input until first audio, possibly including hold speech. Nearest-rank p95. Excludes typed identity, greetings, farewells and failed checks. These are different-sized samples across changing provider availability and machine load. A short successful series does not establish a reliable service-level target.

* First cooldown attempt lost the prefix of “reschedule” in mixed speech and took a new booking path. No move was approved. The voice worker now uses schedule, reschedule and repeat alongside directory names, removing generic facility bias. We never map “parking” to “repeat” or a new booking to a move by guessing. Check real facility lookup accuracy separately.
* Clear questions about the current check now take a local read-only path. The first three responses to mobile-purpose questions took 2.630, 3.659 and 4.463 seconds. The six revised responses took 1.216–1.583 seconds. Corrections, ambiguous objections and other questions retain their ordinary checks.
* In one English replay the desk completed its last reply pass by 137 ms yet final API time was 2974 ms. The English wording layer could generate again after commit. It now uses the existing deterministic formatter for verified move readbacks and DOB prompts. In the revised waves English move readbacks reached audio in 1.660 and 1.810 seconds.
* The revised run still had a slow mixed readback with 4566 ms of model wait, plus an English move confirmation with 2550 ms of model wait. Follow-up changes cover mixed-script polite repeats and complete affirmative move commands to a current proposal. Independent danger checks, original text, ownership, delivery and final transaction guards remain in place. The slow recording's precise cause is unproven.

## Provider and fallback

An initial Groq request returned 429 with 864 seconds of cooldown. After waiting, the synthetic live API test used `tests/evidence/decision_provider.py` with `--dialogue --live` and `V3_REPLAY_DIALOGUE=provider_recheck` in its guarded disposable environment. The outage arm produced five turns. Live openai/gpt-oss-20b answered the Hindi fee and UPI question with validated facts in 705 ms (3786 ms whole turn). The next provider attempt returned 429 in 88 ms. Local verification help answered in 326 ms total. The live arm correctly stopped after four turns, leaving the fifth untested live. Those same Hinglish verification questions now pass API tests with zero outbound requests. Other indirect questions still exercise Groq via a mocked transport. A previous invalid result cannot be reconstructed. Truncated output now carries a separate status and valid token counts survive malformed inner JSON. No rejected text is spoken. Runtime status exposes remaining cooldown and invalid/truncated counts. A provider quota cannot be removed by code.

## Real speech replay

The network-disabled local recognizer ran with two CPU threads, Indic Hindi and mixed recognition enabled. See [short speech](SHORT_SPEECH.md) and [mixed reception](MIXED_RECEPTION.md) for sources and restrictions. Run `check_short_speech.py /fixtures` and `compare_quiet_endpoints.py /fixtures/unseen-mix-148 --mixed` per those instructions.

| Material | Clips | Word errors / reference words | WER |
|---|---:|---:|---:|
| L2-ARCTIC Indian English | 40 | 62 / 119 | 52.1% |
| Short conversational Hindi | 50 | 46 / 107 | 43.0% |
| Short read Hindi | 32 | 17 / 88 | 19.3% |
| Held-out conversational Hinglish | 16 | 682 / 1215 | 56.1% |

These isolated clips are local-model results. They do not measure Sarvam, a change in word error rate or full human booking success.

## Verification

The provider suite passed 123 per mode, history 304 and moves 332 per mode. The final focused provider, routing and navigation check passed 106 per mode. Worker checks passed 153. Sets overlap. Development runs caught a changed invalid-proposition exception contract, a stale network call count, shared appointment fixture exhaustion and a clock assertion that treated a leading zero as a different time. Corrected and reran. Local API and voice worker rebuilt with zero active calls. Health and checked source hashes matched.
