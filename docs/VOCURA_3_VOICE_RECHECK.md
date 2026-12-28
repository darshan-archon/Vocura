# Combined · speech and completed visits

Baseline fd0cd9f. This is a development comparison on known recordings, not a holdout. No model weights, credentials, cloud limits, identity or booking permissions changed.

## Local Hinglish

The existing optional transducer can retain four recognition paths instead of one. This operates only inside the existing public opening policy. The mixed model is still opt-in. Set VOCURA_MIXED_BEAM=0 for greedy decoding. Eligible local Hindi-led openings longer than seven seconds (previously eleven) use the existing quiet-gap segmentation up to 60 seconds. One transcript goes to the server. Private, secondary and digit turns remain excluded. Full Hindi scheduling commands can keep their native reading without another decoder. Partial requests and qualifying text stay on the ordinary route.

Replay with the existing pinned weights and fixtures from [Mixed reception](MIXED_RECEPTION.md). In the voice image, mount services/voice as /app, tests as /tests, local weights as /models and the unseen-mix-148 fixture as /fixtures/unseen-mix-148, all read-only. Use PYTHONPATH=/app:/tests, SPEECH_MODELS=/models, LOCAL_HINDI_MODEL=indic, STT_PROVIDER=local, VOCURA_LOCAL_HINGLISH=1 and two CPU threads.

    python /tests/compare_quiet_endpoints.py /fixtures/unseen-mix-148 --mixed

Same 16 real CoSHE-500 clips, 39 speech segments, 1,215 reference words. No empty transcripts. The baseline had 553 word edits. Longer 4–8.5 second cuts with a 10 second tail limit yielded 564. Adding 200 ms of silence before internal segments and 300 ms after each gave 549. Moving the threshold alone yielded 550. These trials informed selection. The result does not measure clinical accuracy, Sarvam, or full dialogue quality.

## Completed visits

A local Piper/IndicHindi probe produced variants such as “धन्यवाद अलविता”. Repeated audio padding did not reliably correct them. After a booking or move, allow a tightly constrained two-word Hindi voice farewell with one exact anchor and a phonetic variation in the other word. The independent safety checks still run first. A question, extra request, ambiguous language, interruption, draft or open offer cannot use this repair. The normal latest-turn and completed-playback checks still own disconnect. A typed turn never enters voice repair.

The previous slow mixed booking included 5,100 ms of STT and 2,237 ms of model wait. Whole greetings and complete administrative requests now avoid unnecessary extra processing. Extra symptoms and incomplete requests are excluded from the new fast paths. The voice harness reports unmatched audio separately without exporting transcripts.

114 selected API tests per mode passed (test_booking_check, test_navigation, test_reception_dialogue, test_provider_budget and test_restricted_groq). 175 worker tests passed after adding the thread-budget check. The expanded suite initially hit an old test passing a null frame at 31 seconds. It now uses real RTC frames and checks both the prior 30-second single-decode boundary and the new windowed limits.

Final four-path decoder scored 544 edits twice (44.77%, 9 fewer edits, 0.74 percentage points). The first six clips of each group from tests/check_short_speech.py using a Hindi starting locale gave the same totals before and after beam selection. Indian English 2/6 exact (9 edits in 18 words), conversational Hindi 5/6 (2 in 12), read Hindi 5/6 (1 in 16). All were detected. This small ordered sample is a smoke test.

## Booking and change under load

In an isolated stack with synthetic records and local speech, run the following from the project root with prebuilt images and the existing [recorded fixtures](QUIET_MIXED_CALLS.md).

    python tests/evidence/worker_trial.py booking
    python tests/evidence/visit_load.py --offline 1

The first passed, including a recorded Indian English time preference (RRBI), Hindi DataHive greeting, pause, correction, verification, doctor selection, confirmation, hangup and receipt. Other speech came from Piper. The load runner starts three callers with English, Hindi and mixed dialogue. Each uses the same recorded Hindi greeting, typed synthetic verification and synthesized speech. No real hospital records or cloud load. No end-to-end improvised human sessions were available.

The first --offline 2 attempt stopped after one wave as designed. All booked. English passed the move. Hindi failed the unchanged-proposal check and mixed failed the move receipt assertion. The previous harness could not distinguish an absent booking from a wrong reference. We have no proof of a wrong database write. Max time 7.958 s on a mixed repeat request. A separate Piper probe showed multiple outputs for repeat please resembling a payment request. These must never become consent.

An unclear follow-up could select a newly freed earlier slot by searching again. The desk now rechecks the verified proposal without a new search in the absence of new scheduling preferences. Explicit changes and the hospital slot-taken path retain fresh selection. This fixes a concrete path, but the cause of each previous call failure is not known. The updated test_booking_check, test_navigation, test_reception_dialogue and test_hospital_desk suites passed 206 checks per mode. A strengthened direct regression against fresh slot selection passed separately.

The next wave completed both English and Hindi pairs. Mixed failed at booking confirmation with a generic booking assertion. Peak 5.277 s. The harness now distinguishes missing booking, unexpected time and reference failures. It independently queries the synthetic hospital even after caller failure. A failed flow still exits nonzero.

Third wave, with independent hospital checks, verified all three moves. The Hindi farewell failed its response check despite receiving audio at 2.918 s. English and mixed completed. The mixed readback had no recognizable repeat cue in the client caption but the proposed time stayed unchanged. Matched responses peaked at 4.507 s.

We cannot reconstruct the missing Hindi utterance from the timing logs. An offline probe segmented 24 newly synthesized Pratham closings via the real VAD. 18 were exact. Three contained अलविता, one अलवेदा, one अलविद and one अिदा. The first three variants are narrowly recoverable with an exact thank-you. The last is too uncertain. A separate issue was found in the final authorization of a pure thank-you. It required a booking created on this call, excluding moves of visits booked earlier. It now checks either completed record. Interrupted or late replies cannot authorize closure. Added assertions after moving a visit for thanks with a question and for an unqualified Hindi thank-you. The 206 checks in each API mode passed again.

In the raw report, "recovered" in runs 1–3 and "visit" in later runs both mean the visit-aware path, which also accepts exact Hindi closings. They are not counts of recognition errors. "database" reports the overall pair result, including closure. The separate "hospital" field in runs 3 onward is the independent row check. Latency uses matched first response audio, not hangup time. "repeat_cue" is diagnostic only. Omitted or unrecognized words cannot grant consent.

Fourth wave after the closing change passed both English and Hindi pairs including disconnect. The mixed doctor selection had audio but no matching response. Independent hospital check found no appointment for that caller. Four successful closing replies took 1.325 s median to first audio. Peak response time was 13.516 s. The long Hindi booking turn included 7,889 ms STT and 3,477 ms API model wait. Another turn spent 8,138 ms on STT. A sample during the run showed the local voice container at 786% CPU and 9.754 GiB of a 15.2 GiB Docker host. Simultaneous model and audio work can contend for CPU. One snapshot cannot establish the cause of every spike.

The optional one-thread profile now applies VOCURA_DECODER_THREADS=1 to the local Hindi, mixed and Piper sessions as well as Whisper. The lab also sets OMP_NUM_THREADS and OPENBLAS_NUM_THREADS to 1 for that experiment. Default worker configuration remains unchanged. In PowerShell, with no active test lab, rerun with

    $env:VOCURA_DECODER_THREADS="1"
    python tests/evidence/visit_load.py --offline 1

The fifth wave passed only English. The Hindi booking existed but did not close successfully, so no move was attempted. The mixed confirmation failed and the independent check found no appointment. Peak matched response was 9.977 s for doctor selection. The one-thread profile is not recommended as a new default. The earlier speedups were inconsistent across runs.

## Verdict

[Raw timings and outcomes](../tests/evidence/combined_voice_recheck.json). All five isolated three-caller runs exited nonzero. A pair requires booking, closing, a new call to move that appointment, final disconnect, matching reference and time and an independent hospital row check. English passed 5/5, Hindi 3/5, mixed 1/5. No handoffs were recorded. Of 21 calls reaching the closing step, 19 verified disconnect and receipt, with median first farewell audio at 1.317 s among those 19. Two Hindi closings returned unmatched audio. These tests span changes and different machine loads. Do not interpret them as a final-build reliability sample. Neither sustained service latency nor a full unscripted human conversation was validated. No claim of suitability for live clinical traffic.

Next collect consented spontaneous caller audio with reference transcripts and trace each speech boundary, doctor selection, consent and disconnect against the authoritative slot. Keep patient data out of shared logs. A faster uncertain confirmation is still not consent.
