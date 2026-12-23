# Cross-service recovery checks

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Charan’s branch, starting at 57229bc. Work covers the voice worker and turn recovery, linked scheduling and its regression tests, patient call status, staff polling and offline evaluation. Keep existing authentication, provider limits and stored records. Use only synthetic hospital records and isolated services.

## Release judgement

Use the isolated demo for supervised evaluation. Do not rely on it for unattended patient care. A synthetic call and a passing API suite do not establish that a hospital can receive, hear, respond to or safely resolve a real emergency.

## Most significant failure

A linked visit could be cancelled by “yes keep it as it is” or moved by “yes cancel it”. The general acknowledgement parser accepted action verbs as filler. In seven new regression cases the initial run showed four incorrect cancellations, two unintended moves and one still-actionable move proposal. The synthetic hospital held the wrong state despite normal HTTP replies.

The final test checks the hospital's appointment status and slot plus the API's `hospital_sessions` stage after each answer. All seven preserve the existing appointment and retire the proposal. A positive move and a positive cancellation are covered separately. See `test_conflicting_assent_never_changes_an_existing_appointment`, `test_mixed_move_rechecks_identity_code_and_confirmation` and `test_cancelling_needs_the_code_sent_to_the_phone_on_record` in `services/api/test_hospital_desk.py`.

## Changes and coverage

- In `services/api/hospital_desk.py`, `change_consent` separates a plain affirmative from an explicit approval for the requested operation. `confirms_identity` distinguishes a number or name readback from a command. Ambiguous answers can require another question. A doctor menu alone cannot be accepted as a specific alternative.
- `verified_visit` checks the live patient appointment, target, original slot, verified code and wall clock after reading from the hospital. PostgreSQL's transaction time can predate an expiry during a slow read. The expiry regression keeps one transaction open across the deadline, then exercises both the original turn ID and the outcome endpoint. No expired approval is accepted. This does not make two independent databases atomic.
- `repeat_change` rebuilds the same proposal from the verified record. Interruption, repeat and a language change cannot pick a different time or authorize a write. Handoff and handback retire pending linked changes. Tests cover urgent interruption and expiry. Final hospital availability can still change after the prompt.
- Updating a request during identity checks keeps the collected fields and failure count and replaces the original request. It does not extend a partial phone number's lifetime. The pre-answer stage supplies redaction context for verification retries. A spoken date after a mismatch is stored as a placeholder in `turns.said`. This test makes no claim about deletion from all logs, external systems or media.
- `services/api/main.py` and `services/voice/outcome.py` recover the original turn and current speech controls after an ambiguous response. Superseded prompts stay silent. The test uses an HTTP transport double for a dropped response and the real API for lookup, interrupted consent and expiry checks. No new table, schema migration, provider or billable service is required.
- `apps/web/staff/poll.ts` and `Patients.tsx` associate fetched data with its request, clear the previous record on a new search, and expose an error and retry for failed search. `apps/web/patient/Patient.tsx` keeps staff help available while hiding stale offers, invalid receipts and stale transfer status. A broken optional slip leaves valid transfer information available. These checks protect the tested fields and do not constitute a comprehensive schema validator.
- During development an initial redaction change altered an existing verification placeholder. That regression and a doctor-menu repeat problem were corrected and retested.

## Local recognition

The worker already compares two windows when an eligible Hindi-selected public turn looks English. For turns at least three seconds long, both windows can now justify switching the decoder when each assigns English at least 0.80 and Hindi plus Urdu at most 0.10. The standard 0.90 rule still works. No new pass or automatic change to the patient's reply language was added. Short and private answers retain their earlier routing. See `services/voice/local_speech.py` and `test_free_speech.py`.

| Quiet recording set, starting in Hindi | Baseline word edits | Final word edits | Decoder selection |
| --- | --- | --- | --- |
| Indian English, 16 L2-ARCTIC clips, four Hindi L1 readers | 39 / 155 (25.2%) | 17 / 155 (11.0%) | 13 → 15 English |
| Hindi, six FLEURS clips | 17 / 115 (14.8%) | 17 / 115 (14.8%) | All Hindi |
| Mixed, 24 CoSHE clips | 1,298 / 1,939 (66.9%) | 1,298 / 1,939 (66.9%) | All Hindi |

Word error rate counts inserted, removed and replaced words relative to the reference length. Different scripts can count as errors. These small sets helped tune the rule. They are not an independent validation or a comparison with Sarvam. One English clip still routed to Hindi. The mixed-language score remains a significant limitation.

The first version switched three short one-word segments in two uncut DataHive conversations. After the duration guard all 118 and 144 detected segments used the Hindi decoder, with 11 and 13 empty results respectively. We used both channels separately with Silero and the original hash checks. These are public non-clinical recordings without a labelled transcript for this test. They measure routing and empties, not conversation accuracy, intelligibility or overlapping speech.

Median clip decode times in seconds for baseline / final runs were 1.389 / 1.825 English, 0.730 / 1.106 Hindi and 3.080 / 3.743 mixed. The final runs shared the machine with other tests. Those separate runs cannot establish the cost of this change or end-to-end latency.

After shutting down the other test services, we also compared the 16 English clips in one process with warm decoders, alternating which rule ran first. The only override in the baseline was disabling the new two-window agreement rule. Both edit counts reproduced. Median decode time was 1.345 s before and 1.355 s after. Total decode time rose from 27.159 s to 29.100 s (+7.1%). The two newly English-routed clips took 0.881 s and 0.644 s longer. The improved transcripts cost extra decoding time, so this change should be rechecked against more speakers and an agreed latency target. This is one paired run, with no confidence interval.

## Reproduction

Use disposable databases, random local test credentials and the offline overlays described in [Quiet voice](QUIET_VOICE.md). Never point the journey tests at patient records. The source of the recordings and the two DataHive file hashes are documented in [Quiet Hinglish turns](HINGLISH_TURNS.md) and `tests/check_quiet_dialogue.py`. No recordings or credentials are in this change. The L2-ARCTIC reader set in `tests/prepare_indian_english.py` is for noncommercial evaluation. Keep these research files outside deployments and verify rights separately before any wider use.

1. Run `python -B -m unittest discover` from each of `services/api` and `services/voice` in the matching images, with a disposable PostgreSQL 16 database for API tests. Use `python -B -m unittest test_hospital_desk` for focused linked scenarios.
2. In the local voice image mount the current worker at /app, tests at /tests, .runtime/voices at /fixtures and .runtime/speech-models at /models, all read-only. Set PYTHONPATH=/app:/tests, LOCAL_HINDI_MODEL=indic and SPEECH_MODELS=/models. Run `python -B /tests/check_language_routing.py /fixtures --language hi-IN --all-mixed` on each revision. Group printed rows by language and sum word edits and reference lengths separately. For the paired English comparison on the current checkout, replace `--all-mixed` with `--paired-english`. Compare the `baseline` and `en` rows at the same index. For the conversational routing count, use `stereo` and `segments` from `check_quiet_dialogue.py` and run each frame through `LocalRecognizer("hi-IN",decoder).decode(frame,detect_hindi=True)`. Count language and empty text, without logging speech.
3. Run `npm run build` under apps/web. Run the Node scripts in tests/browser for desk, interface, recovery and lost-responses against isolated services as specified in their headers. Use a separate clean database for the direct rooms.
4. In the offline voice container run `PYTHONPATH=/app python -B /browser/direct_calls.py register-hi check-mixed repair-mixed hindi staff switch`. Preserve that order for the first three. They share a newly registered synthetic patient. The move scenario stops at the code gate. The actual move is exercised in the linked API tests.

## Validation record

- At the end of the initial recovery pass, backend discovery passed 511 tests and voice discovery passed 118. These include failures injected into the local provider, transaction, safety and transport paths. These checks do not measure live call volume. A Starlette test-client deprecation warning remains.
- The TypeScript and Vite build passed. Vite reported a 916.98 kB minified main chunk (258.30 kB gzip). Lazy loading and low-end device profiling are still worth evaluating.
- The desk browser test passed search replacement, a failed search, explicit retry and existing desk journeys. The interface run logged 48 screen/width checks at 390 and 1440 pixels with zero reported axe violation types. This automated sample preceded the final patient-response guard. Recovery and lost-responses passed again on the final browser build. That included malformed booking and transfer data, restored polling, denied microphone with typed fallback, a 320 px Hindi view, urgent escalation, LiveKit tracks both ways, a failed join followed by a second desk and simulated human confirmation, admission retry and closure retry. The browser stack had no speech worker and the browser results do not prove audibility.
- The room tests used Piper-generated caller audio, real LiveKit transport, the offline speech worker, captions, API, PostgreSQL and the linked synthetic hospital. An initial five-scenario run passed. A fresh six-scenario run passed registration, lookup, Hindi repeat and urgent routing, staff request and the language-switching booking. The reschedule failed. This difference matters because identical synthesized phrases can receive different transcripts.
- The 17-turn switch run preserved five digits during a pause and two more language switches. It then completed number and name readback, verification, doctor selection, confirmation and thanks. First audio after input ended had median 2.08 s and range 1.31–3.44 s with zero hold messages. This is one local call. The first sound is not a full reply. The nine-turn Hindi registration also completed without a hold.
- In the failed move, “प्लीज़ मेरा अपॉइं्टमेट्र शेड्यूल कर दीजिए” put the request in the new-booking flow. The turn took 4,185 ms in the API and the test timed out waiting for the verification code. No duplicate was booked. The code now asks for clarification when “र” is attached to the appointment noun. It also handles the local variants “बेरी” in a full appointment-time question, “जनरल मेडिसम” and “अपॉं्टमेेंट चाह दे” in strictly bounded booking requests. These are interpretation fixes. The recognizer can still misspell words.
- After restarting the isolated API with the fixes, the reschedule audio reached the change-code gate without a hold. It produced the clearer “रि शेड्यूल” on that run. To isolate the repair, a separate five-turn replay sent the exact failed transcript to the running API. It asked for clarification without creating an identity session and then progressed through reschedule, phone, number confirmation, birth date and code. No slot was offered at any step. The unit regression also covers a second fused spelling and a warning added to the same request.
- The repeated lookup and Hindi urgent call also completed. Lookup reached the existing visit with no hold. The urgent call exposed a slow repeat request while waiting for phone digits. The repeat took 6.00 s to first sound including a hold, with 4,028 ms in the API's model path. In the earlier run the same request had already taken as little as 2.03 s. Verification redaction prevents attributing the live failure to a specific spelling.
- For diagnosis, decoding synthetic Piper “फिर से बोलो” directly produced “फिर से बोला” with each of six leading and three trailing silence lengths. The full-utterance repeat rule in `services/api/conversation.py` now accepts this and polite variants. `test_local_repeat_variant_does_not_spend_a_phone_attempt` verifies the state, model bypass and urgent override. After the final restart, the Hindi appointment, repeat and urgent call passed without a hold. First audio was 1.31 / 2.19 / 2.22 s, the three API decisions used rules in 28 / 21 / 31 ms, and the verification failure count remained zero. These timings are samples, not service guarantees.
- At the end of the fresh stack there were two local active voice bookings, one from each registration. The linked hospital had exactly two voice appointments. Both matched appointment ID, patient, slot, start, source and booked status. The disposable services used synthetic data and were stopped after testing.

## Remaining work before wider evaluation

1. Collect new consented quiet English, Hindi and Hinglish hospital dialogues with human callers, accents and real interruptions. Check task completion and incorrect changes as well as transcript errors. Validate these rules on unseen speakers. Mixed recognition is still weak. Then repeat with real telephones, noise and overlapping speakers.
2. Exercise sustained multi-room load and recovery across separate hosts. Measure speech end to the first meaningful answer, distinguish holds, and measure emergency request, acknowledgement, connection and failure independently. Rehearse provider exhaustion, data-store outages and restarts with calls in flight. The runs above are local, sequential and offline.
3. Test network access, permissions, retention, staffing, escalation deadlines, real two-way audio and notification delivery with hospital owners in a sanctioned test environment. Rehearse reconciliation after remote writes. Verify provider terms, model and dataset rights and production configuration separately. No real patient, production integration, outbound hospital notification, paid transcription or public deployment was used for this evaluation.

## Follow-up work on recorded speech

Charan's branch. Scope covers the offline test harness, mixed-language recognition, conversational replies and scheduling in services/api, and related tests and evidence. No uploaded speech, new provider, credentials or recordings in Git.

See [the follow-up evaluation](QUIET_MIXED_CALLS.md) for newer measurements. The earlier counts and timing in this report describe the preceding recovery pass.
