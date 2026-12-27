# Multilingual voice checks on Combined

## Scope

All application checks used disposable synthetic records. The live tests used actual Sarvam and Groq credentials. No hospital or volunteer participated. No private voice recordings, patient data, keys or audio are in this report. No emergency reporting service or telephone line was exercised.

**Source audio.** The assembled probe uses only the greeting from [DataHive AI Hindi Conversations sample](https://huggingface.co/datasets/datahiveai/hindi-conversations-sample), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), revision and extraction as in [the existing notes](HINGLISH_TURNS.md). File hi_000004.mp3, channel 0, second detected segment, resampled to 16 kHz after verifying the file checksum. It was spoken as repeated “hello”. The same public greeting was used in all three rooms. Only this segment of that recording went to Sarvam. English and Hindi Piper voices generated four facility questions per room and the sign-off. The mixed room used English terms voiced with the Hindi model. The language labels are caller instructions, not independent linguistic identification.

**Offline controls.** A separate two-room run used the DataHive greeting, RRBI's a0390 time preference and ASI's b0396 concern from the noncommercial [L2-ARCTIC release](https://huggingface.co/datasets/chikingsley/l2-arctic-release-v5.0), with synthetic remaining turns as in [the existing procedure](QUIET_MIXED_CALLS.md). Those two L2-ARCTIC clips stayed local. Both room assertions passed. The booking selected a doctor, checked Friday morning and offer display, confirmed, checked the booking and ended after thanks. The concern created a staff request. A nurse did not join. Offline first audio took 14.54 s for the preference and 15.86 s for the concern. These were earlier checks in this pass, not timings on the final cloud stack.

## What changed

- A strictly initial greeting (including repeated greeting words) can precede a verified public answer. Controller and SQL admission require a versioned public turn. A greeting has a playback receipt but no model dispatch, so the first hosted answer uses the original first-send conflict guard. Private or interrupted exchanges stay ineligible.
- For a whole supported facility query the server retains the original speech text through its identity comparison. This fixed a reproducible discrepancy between mixed-script input and local transliteration. Groq receives the public projection only.
- Location, operating hours and parking-price requests are distinguished. An unverified parking price cannot turn into a consultation fee. The approved canteen can be described without claiming there is a separate café. A complete ordinary facility question avoids redundant fragment classification. The fast read is limited to complete administrative clauses. Hard alerts, cross-turn warnings and explicit human requests keep precedence. Dangerous suffixes and interrupted greeting regressions were exercised. A garbled or unfamiliar sentence can still be escalated.
- Verified direct voice reads no longer enter a second local paraphrase queue. This change does not shorten waits for medical screening, identity checks or bookings.

## Reproduction and interpretation

Use a local Docker demo checkout with test images and voice assets. Run `python tests/v3_lab.py history` for the controller and `python tests/evidence/worker_trial.py booking review` for the offline rooms. The final targeted API checks passed 295 tests per mode with overlap, including some fixtures explicitly enabling unified orchestration. 152 selected worker tests passed with expected mock-key and unavailable-turn warnings.

The online test requires explicit authorization to send the public greeting and use provider quota. Supply configured credentials through the local environment. Set VOCURA_ASSEMBLED=1 and run `python tests/evidence/live_dialogue.py --free-demo en hi mix`. The first attempt produced HTTP 403 in the synthetic caller client after the greetings. Identifying the test client in the request header fixed that failure. The successful generator used Groq with synthetic goals and public topic tags. Caller generation requests are separate from application Groq attempts. Set VOCURA_REPLAY=1 as well for the same generated questions. Replays eliminate caller generation and can change contention. The callers were scheduled concurrently. No continuous stress or capacity threshold was measured.

[Sanitized results](../tests/evidence/combined_facility_voice.json) contain shortened captions, replies, API and observed client times. Timing rows list room rank (arbitrary), API ms, included model ms, provider, screen, heard, turn, first PCM and playout ms, plus language, decision, delivery and playback when instrumented. A missing value is unknown. Samples measure utterance end to first client audio, which can include filler. They exclude greeting and goodbye. The client also verifies disconnection after farewell. Completion does not imply factual or clinical correctness. No WER estimate follows from this experiment.

## Results

| Three concurrently launched rooms | Questions | Mean s | Median s | Max s | App Groq answers |
| --- | ---: | ---: | ---: | ---: | ---: |
| First improvised set | 12 | 3.647 | 3.920 | 5.112 | 1 |
| First replay | 12 | 2.301 | 2.285 | 5.679 | 3 |
| Final replay | 12 | 2.144 | 2.573 | 2.685 | 8 |

All three sets reached spoken goodbye and automatic disconnect. The first replay improved typical speed but the café question took 5.679 s. Final replay added mixed-script provider eligibility and a qualified café response. Its median was higher than replay one, while the mean and worst turn improved. The final database reported zero handoffs and all 18 turns (including greetings and farewells) had completed playback. Provider durations ranged from 352 to 550 ms. No partial-question suffix remained on the parking or lift replies. The clinic-address answer still directs the caller to a confirmation SMS instead of providing a street address. It is only partially useful for an unbooked visitor. The improvised caller sometimes changed topics rather than following its suggested goal. These are small facility conversations, not a general safety rate or evidence for full unscripted human booking calls.

Localhost API refreshed with zero active calls. The health endpoint returned true and checked API and worker source hashes matched. No push.
