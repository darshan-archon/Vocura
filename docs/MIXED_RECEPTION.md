# Local mixed speech and conversational follow-ups

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Working on Darshan's Charan branch from c6db660. This pass covers services/voice (local speech and worker startup), services/api (linked booking follow-ups, doctor_choice.py and tests), Compose health, the offline checks in tests and docs/EVALUATION.md. No API payload changes, new service, database migration or grant of private audio access. Final discovery passed 537 API tests against disposable PostgreSQL and 137 voice tests in the offline container. API tests include controlled intent responses. A background hospital sync attempt logged a relative-URL error with the fixture active. This did not fail the suite and remains unresolved.

## What changed

The Hindi-start path already used the local mixed recognizer. When a call began with the English locale and language detection chose Hindi, it used to return IndicConformer's reading directly. Both paths can now use the existing mixed recognizer on eligible public openings. The decision is per turn. Private capture, digit collection, secondary audio, protected warnings, denials and confirmation handling keep their previous boundaries. A short mixed alternative needs aligned Hindi words and an English word, or two English words for a full switch. This is a conservative selection rule, with no retraining. It can still mishear words or miss an emergency.

In seven synthetic linked reception conversations, the same sequences previously produced 17 turn snapshots with a nonzero failure count at the phone stage. After the changes they produced zero. These are repeated observations of state, not 17 distinct callers or 17 independent errors. We inspected replies, the calls row and hospital_sessions after /internal/turn. The API tests in test_hospital_desk.py cover the new behavior.

| Caller turn | What changed |
| --- | --- |
| “I've been having a headache, can I get an appointment please” | Starts a General Medicine booking request. The routine parser requires a complete, recognized reason and an unambiguous request. |
| “Haan ji kal subah ka appointment de dijiye” after a skin concern | Retains Dermatology and reads back tomorrow morning before resuming verification. |
| “Actually no I meant Friday afternoon”, “same day but morning instead” | Updates the pending preference. A day must already be known for “same day”. |
| “I don't remember the doctor's name”, “any doctor is fine”, “who's the doctor?”, “I'd like Dr Rao” | Answers directory questions and handles a flexible or uniquely identified doctor without counting the aside as a failed mobile attempt. |
| Five digits, “one second please”, “the rest is …” | Uses the saved first group and reads back the complete number. Verification remains a separate step. |
| “staff” during the booking | Requests a human. No assertion about actual pickup. |

## Local word error measurement

[CoSHE-500 source and noncommercial evaluation terms](SPEECH_EVALUATION.md). These are real conversational recordings, not interactions with Vocura. Replayed from disk without extra noise. Each detected segment is treated as a possible opening. In a live call only eligible turns take this path. No cloud provider, background-noise simulation, microphone or patient audio was used.

| Starting locale and set | Clips / segments | Reference words | c6db660 errors | Candidate errors | WER before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hindi, original | 24 / 75 | 1,939 | 960 | 954 | 49.51% → 49.20% |
| Hindi, extra | 16 / 39 | 1,215 | 682 | 682 | 56.13% → 56.13% |
| English, original | 24 / 75 | 1,939 | 1,033 | 885 | 53.27% → 45.64% |
| English, extra | 16 / 39 | 1,215 | 694 | 644 | 57.12% → 53.00% |

WER counts substitutions, deletions and insertions divided by reference words. The Hindi-start improvement is limited to **one** changed segment. No blanks on the original Hindi-start set. The extra Hindi comparison was run during development before the final guard tightening and changed zero segments. English-start changed 26 segments on the original set with one blank each way. English-start changed 18 segments on the extra set, with two blanks in both versions. An earlier English run scored 1,032 and 884, also 148 fewer edits. Locale changes the baseline. These numbers cannot be combined as independent samples or used as a measure of booking success. An unguarded alternative had fewer edits but could replace warnings and commands, so it was rejected.

## Reproducing the checks

1. Follow [short speech setup](SHORT_SPEECH.md) for the pinned models and the original sample. From the repository root run `python tests/prepare_mixed_holdout.py` in the evaluation environment with PyArrow installed. It excludes the original reference texts, shuffles with seed 11618 and chooses 16 additional references with at least three words in each script. The speakers may overlap. The fixtures stay under `.runtime/voices/{sample,unseen-mix-148}`.
2. Use an offline voice image with current voice code at /app, tests at /tests, fixtures at /fixtures and the pinned models at /models. Mount a trusted copy of `services/voice/hinglish.py` from c6db660 under /before. Set `PYTHONPATH=/app:/tests LOCAL_HINDI_MODEL=indic VOCURA_LOCAL_HINGLISH=1 SPEECH_MODELS=/models OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE`.
3. Run `python -B /tests/paired_mixed.py /fixtures/sample --before /before`. Repeat with `--english-start` and repeat both on /fixtures/unseen-mix-148. The comparison shares acoustic inference and endpointing between variants. For English-start the prior branch returns the first Hindi reading when Hindi wins. This harness measures selection accuracy, not latency or two independent builds.
4. For real media use [the isolated hospital setup](QUIET_MIXED_CALLS.md) with no keys or cloud budget and synthetic identities. Run `python /browser/recorded_turns.py followup TNI` and `python /browser/recorded_turns.py headache TNI` in the test worker with /tests on the module path. The fixtures include a DataHive greeting, a TNI preference in the longer scenario and generated speech. These are assembled calls.

## Integration and startup observations

- The four-turn LiveKit replay reached Dermatology, retained tomorrow morning and recorded an urgent interruption before verification. It did not book. An additional English-locale test using a synthesized Hindi first booking request reached the Hindi mobile prompt for General Medicine and retained tomorrow. The latter took 5.82 seconds from end of input to first audio under concurrent test work.
- The first longer replay stalled at the opening. The fallback heard “अपॉइं्टमेंट” with an extra mark. The booking parser already accepted it, but the symptom-plus-booking parser rejected it and replied about medical advice. Both now use the same bounded spelling pattern. A regression exercises that transcript plus denial, warning and medication qualifiers. No global transcript rewriting.
- Compose previously reported registration while speech children were still loading, and some children exceeded their 60-second startup limit. Mixed workers now allow 180 seconds for initialization. The new probe requires registration and evidence that at least one process has loaded. It does not measure continued capacity or guarantee that the optional model loaded. On one local restart four processes needed about 76 seconds. Five warm processes with the model enabled showed about 7.2 GiB for the voice container in one snapshot.
- With concurrent benchmarks and test calls, a spare worker logged a model read error and a Piper parse failure. LiveKit started a replacement. Another process continued with standard recognition. The optional mixed loader now retries a read error once at startup. Missing files, permission failures and checksum mismatches receive no retry. The tests inject read failures. The underlying shared-storage failure was not isolated and the retry cannot repair a damaged model.
- The mixed model remains opt-in in Compose. This development machine has `VOCURA_LOCAL_HINGLISH=1` in its ignored local configuration. See [model setup](HINGLISH_BOOKING.md) before enabling it on another machine. Verify the running API, hospital and worker files and flags with `python tests/check_running_release.py`. The ordinary demo still uses hybrid settings. The controlled tests above used zero cloud credits.
- The revised 14-turn replay passed through the real local media stack, including an English time preference in a Hindi call, pause, Friday morning correction, repeat, mobile, new registration, doctor choice, offer, confirmation and thanks. One confirmed appointment matched the hospital record on patient, slot, time, source and status after the final turn. Median end-of-input to first audio was **2.41 s** (range 1.29–5.65 s). The booking opening was the slowest. No “एक पल” hold phrase was detected. These timings are from one call under concurrent evaluation load. The earlier 1.98 s observation in SHORT_SPEECH.md was a different run. There is no demonstrated latency improvement.
- Remaining gaps include unscripted callers, confirmed staff pickup, routine and urgent cases with independent human labels, repeated cold starts under storage pressure and fair latency measurements at fixed concurrency. No claim about production reliability.
