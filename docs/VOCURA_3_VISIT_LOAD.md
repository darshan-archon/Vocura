# Linked booking and rescheduling under concurrent speech

From the repository root, use the prebuilt local lab images and the recorded call fixtures described in QUIET_MIXED_CALLS.md. With authorized free-demo SARVAM_API_KEY and GROQ_API_KEY supplied to the process, run `python tests/evidence/visit_load.py --free-demo 2` for two consecutive waves or replace 2 with 1. This uses external services. The runner creates a disposable Compose project, starts three synthetic patients in parallel, and stops on a failed wave. It uses the local synthetic verification overlay. No SMS delivery was tested. See [sanitized measurements](../tests/evidence/combined_visit_load.json).

Each pair books in one LiveKit room, checks the offer and receipt, says goodbye and waits for disconnect. A separate room asks to reschedule, verifies identity again, requests a spoken proposal and explicitly agrees. Checks include the same reference, changed time, final slip, disconnect and exactly one booked appointment at that time in the hospital database. The voice client uses a real DataHive greeting from .runtime/voices/datahive/hi_000004.mp3, then Piper en_US lessac or hi_IN pratham synthesized tasks. The mobile, its confirmation and date of birth use the text entry point. Mixed language uses the Hindi voice. These are scripted RTC tests with Sarvam configured, no complete volunteer calls or per-utterance proof of cloud recognition. Results do not measure human word error rate.

## Findings

* Initial wave failed all three pairs. Two routine booking requests reached nonurgent staff handling when screening failed. The English move proposal was absent from patient progress. Whole scheduling requests and recognized doctor choices now avoid redundant model screening within existing controls. Linked proposals use a nullable hospital_sessions.move_reference, with current patient, proof, stage and slot checks. Existing local references survive the move. Retention clears the new field.
* Other trials exposed output variants of the doctor ordinal, and a garbled affirmative followed by unrelated syllables led to a clinical referral. No write occurred. The decision could still say consent. The final guard rejects those fragments in regression tests. It cannot guarantee that unclear speech will never cause a referral. Typed and spoken proposals remain separately bound.
* Two-wave run before the final consent and repeat changes had all six initial bookings committed. Five pairs passed. Hindi wave two failed waiting for matching audio and captions at goodbye after committing. Its move was never attempted. The exact cause is unresolved. The database reported zero handoffs. Groq logged one rate limit.
* Final one-wave replay had three initial bookings and two fully verified pairs. English and Hindi passed. The mixed caller's request to repeat became “Parking please.” The caller received directions, no move confirmation was sent and the readback assertion failed. Zero handoffs. Groq logged one invalid result. Both batches relied on fallback for provider failures. No successful Groq generation is claimed here.
* A subsequent API regression replays this detour, rejects a bare yes, repeats the proposal and allows the next explicit confirmation. Unified answers parking. Legacy may abstain. This recovery was not replayed through a microphone.

| Successful task turns only | Count | Median seconds | Nearest rank p95 seconds |
|---|---:|---:|---:|
| Two waves | 39 | 1.482 | 4.933 |
| Final single wave | 19 | 1.400 | 4.887 |

Client end of input to first audio includes possible hold speech. Failed checks, greetings, typed turns and farewells are excluded. Small unmatched samples do not establish a sustained speedup. Clear move repeats now use the verified desk directly. English repeat model time fell from 1117 and 2846 ms to zero, yet total API time was still 3429 ms and first audio took 4.887 seconds. Hindi repeat reached audio in 1.503 seconds. Investigate non-model wait time before scaling. No emergency sensitivity estimate is possible from routine calls.

## Regression scope

Disposable moves and history groups passed 329 and 299 checks per mode before the final repeat change. Navigation probe passed. A separate focused history, listening and intake run passed 49 per mode. Selected worker suite passed 152 tests. Final test_navigation passed 34 per mode including the parking detour. Groups overlap. Local API rebuilt after the active call check. Health and checked source hashes matched.
