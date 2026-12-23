# Reception desk and speech verification

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Charan · darshan-archon/Vocura · charan's-branch · starting from c80a0f1. Scope includes apps/web, hospital styling, local speech handling, safety regressions and evaluation evidence. Test with isolated synthetic sessions.

## Test status

The full API suite passed 461 tests on isolated PostgreSQL. The voice suite passed 109 tests. An earlier suite caught a conflict with the existing one-repeat policy on a two-syllable Hindi fragment. Restoring the repeat when no offer is pending fixed that regression. The separate speech controls below still have failures.

## Website

The desk now reserves separate rows for the caller and controls. The desktop rail groups all seven pages. Smaller displays show every link without a hidden horizontal menu. The first urgent action stays prominent and the Live queue carries its detailed escalation timeline. Redacted birth dates are labelled and consecutive placeholders counted. The wall screen and desk avoid presenting stale caller counts during an outage. Patient screens use the same color and type system, give the call button priority, and keep the microphone notice, emergency guidance and language override. The caption placeholder no longer inherits the staff empty-state grid.

Built with `npm run build` in apps/web. Vite still warns about the large browser bundle. Run `node tests/browser/desk.mjs` and `node tests/browser/patient-orb.mjs` with Chrome installed. Both passed. The desk test uses synthetic data and checks geometry at 320, 390, 820, 1024, 1280, 1536 and 1920 CSS pixels. A separate browser sweep checked every staff page at 320, 375, 1024 and 1360 pixels. The Hindi start button fits a 320 × 568 screen. The separate front office sign-in was inspected without staff credentials.

The recovery and paired-media browser suites passed against a disposable local stack. This covered an unconfirmed request, typed escalation, real RTC tracks, failure to a second desk, simulated confirmation, resolution and a denied microphone. Two Chrome processes decoded distinct tones sent in opposite directions. These are simulated participants. No phone carrier or hospital staff took part.

## Speech and interruption

On the local worker, the first-time web greeting still identifies the virtual receptionist, discloses monitoring when enabled and offers staff. Piper now reads dial instructions digit by digit and expands doctor titles for playback only. With audio checks enabled and the synthetic hospital name, three Piper renders per version gave median durations of 18.88 → 13.71 s in English and 25.15 → 16.63 s in Hindi. These measure generated sound duration, not time to first audio or quality as judged by a listener.

The optional local Hindi retry uses three close rates for a clipped negative. A separate check can recover a warning from a short damaged fragment with repeated positive acoustic evidence. Successfully separated audio is reused in memory only for the matching turn. Unclear speech cannot book. Some short fragments still get one request to repeat. The server routes narrow complete warning variants to urgent verification and sends specified unresolved fragments for human review. A second speaker can still raise urgency. No caller identity is inferred from loudness. A screenshot alone cannot establish what was actually spoken.

## Concurrent media

Follow [the isolation and model instructions](CONVERSATION_AUDIO.md) and run `conversation_load.py --waves 7` with speaker separation enabled. Each wave has three active microphones and a fourth caller asking for priority. [Raw wave results](evaluation/desk-voice-waves.csv) contain no patient identifiers.

| Revision tested | Elapsed | Spoken warnings urgent | Priority requests | Denials incorrectly urgent |
| --- | ---: | ---: | ---: | ---: |
| Initial rate and reuse change | 274.2 s | 10/10 | 7/7 | 1/4 |
| Shorter greeting and clipped syllable retry | 278.8 s | 10/10 | 7/7 | 0/4 |
| Further fragment handling with competing CPU workloads | 289.2 s | 10/10 | 7/7 | 1/4 |

All 84 sessions closed without a booking. No booking confirmation was sent. Rows 1 and 3 failed their strict checks. In the last run the overlapping-reader denial lost a syllable and retry deadline warnings appeared. These are consecutive development runs with different CPU competition. Final narrow transcript guards were checked by replays and automated tests, without a fourth media run. Do not combine these observations into a production accuracy estimate.

## Noisy controls and limits

Run `tests/check_negation.py --saved` and `tests/check_negation.py` in the voice environment, then pipe the combined 68 JSON lines into `services/api/check_negation.py` against a disposable standalone database. Set `VOCURA_REPLAY_DEADLINE=1` in that API process to substitute the original transcript when a retry took at least 2.5 seconds. This approximates a timeout without reproducing the real scheduling of a call. The test intentionally fails on any routing mismatch.

Each replay contains 28 reused wideband and simulated telephone controls, plus 40 wideband and telephone versions of 20 Piper utterances mixed with public Indian English reader audio. Fresh synthesis varies. The test uses a neutral intent double and checks committed PostgreSQL handoffs. The same local decoder is used across repeated readings. These are development controls, including tuned examples.

* The first noisy batch initially yielded 37/46 urgent and 18/22 review. With the final routing rules, reusing that batch's 40 stored transcript pairs plus the redecoded 28 controls yielded 42/46 urgent and 22/22 review. Three warnings reached review and one clipped warning did not trigger a handoff on the first turn.
* A second batch was held locally for matched redecoding. With final rules, the original mixed transcripts yielded 41/46 urgent and 19/22 review. With retries allowed to finish the result was 45/46 urgent and 22/22 review. One phone warning went to review. The known saved reproduction at index 36 recovered its denial in both versions.
* Under CPU contention ten offline checks reached or exceeded the live budget. Applying that cutoff to the second batch yielded **42/46 urgent, four warnings at review, 19/22 denials at review and three false urgencies**. Both versions of index 36 were affected. The retry deadline remains in place.

Separation stays opt-in. Cloud requests and credit settings are unchanged. These results do not establish safe use in a hospital. Validate on independent consented audio, real phone channels, deployment hardware and staff response drills before rollout.
