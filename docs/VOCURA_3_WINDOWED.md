# Combined · speech, closure and quota evidence

Baseline 5873306. Synthetic hospital only. No patient recordings.

## Mixed speech

On the same 16 CoSHE-500 conversational clips (1,215 reference words), local protected selection made 682 errors (56.13%). Four-path beam search alone made 674. Keeping the existing greedy decoder and enabling short windows on eligible long speech gave 553 (45.51%) across 39 speech segments with no empty results. This is 129 fewer edits. This set informed selection. It is neither a fresh holdout nor an appointment accuracy estimate.

See [fixture and licensing notes](MIXED_RECEPTION.md). With the existing voice environment, prepared local models, LOCAL_HINDI_MODEL=indic, STT_PROVIDER=local, VOCURA_LOCAL_HINGLISH=1, two CPU threads, services/voice and tests on PYTHONPATH, run from the repo root:

    python tests/check_mixed_routing.py .runtime/voices/unseen-mix-148
    python tests/compare_quiet_endpoints.py .runtime/voices/unseen-mix-148 --mixed

The former forces the old route for the decoder comparison. Raw diagnostic counts bypass protections and are ineligible for deployment. The latter uses the default windowing. Set VOCURA_LONG_MIXED=0 to disable. Only eligible local Hindi-led public turns longer than 11 and up to 60 seconds with mixed weights use windows. Pieces are assembled before a single decision. No change to cloud decoding, digit handling or verification. Localhost still selects Sarvam first.

## Quota

The provider observes [Groq response headers](https://console.groq.com/docs/rate-limits) and shares a temporary pause through groq_control when a successful request exhausts request allowance or leaves less than the completion budget. A valid answer still reaches validation. Existing budget checks and 429 handling remain. Headers may be absent and parallel requests can already be in flight.

125 API provider tests per mode, including simulated depletion. Separate live synthetic check via tests/evidence/decision_provider.py completed five turns and five outage controls. One validated HTTP 200 from openai/gpt-oss-20b for Hindi payment information took 839 ms (481 tokens, total turn 3,263 ms). Two Hinglish verification questions answered locally in 185 and 212 ms. This small check does not establish cloud throughput. Sarvam returned HTTP 402 during synthesis. No paid top-up or further cloud load test.

## Voice lab

Run python tests/evidence/visit_load.py --offline 1 with the existing demo images and fixtures. Three simultaneous synthetic callers each book then call back to reschedule. Each room begins with a human DataHive Hindi greeting. Subsequent speech uses Piper, synthetic identity fields use text. Hospital checks compare the stored time and active visit count. No Groq or Sarvam in this load test. Separate worker_trial.py booking passed using a recorded Indian English request, Hindi greeting and scripted turns. These are assembled scenarios, not unscripted human calls.

157 selected voice tests passed. The exact public goodbye lines use integrity-checked audio with normal playback tracking. English uses Sarvam and Hindi uses Piper Pratham for this noncommercial demo. Review voice rights and Hindi pronunciation before any broader use. Local Whisper recognized the English closing and made Hindi spelling errors. Human listening quality remains unverified.

## Transaction and playback checks

After the first two waves, exact whole-turn farewells with no interruption, uncertainty or active offer gained the structured-answer route. This avoids an extra intent call. Independent safety rules and receipt requirements still apply. Mixed danger plus goodbye, interrupted playout and typed closure have regression coverage.

The broader API run exposed a repeated readback after the hospital reported a missing write. The controller now records the replacement readback, resolves an explicit retry against the immediately preceding matching offer and reconciles the outstanding key again before the normal permission, version and delivery checks. A status check alone must leave the appointment untouched. Final test_booking_check, test_navigation, test_reception_dialogue, test_provider_budget and test_restricted_groq groups passed 112 tests per mode. The recovery test for an unclear move exercises the API with text, then a Hindi repeat and confirmation.

First lab wave after the audio change had 3 bookings and 2 verified moves. The mixed voice misrecognition during readback failed the third pair. Second wave had 3 bookings, 2 verified moves and a mixed closing with audio but no matching transcript. Both exited 1 with zero handoffs. No automatic reinterpretation of unclear speech as consent. The offline harness logs a first readback miss separately and can rephrase once if the room still has audio, the same pending proposal and no handoff.

Timing measures caller end of input to first response audio, not total hangup time. Missing responses are excluded from the timing distribution and count as failures. The [previous 5.367 s sample](VOCURA_3_COOLDOWN.md) used a different provider path. No matched cloud speedup is established.

## Final wave

All three bookings closed. Three reschedules retained the original reference and matched the proposed time in application progress. English and Hindi also passed disconnect, final slip and hospital database checks. The mixed readback took 7.106 s. The final mixed closing had audio but did not match the expected transcript, so disconnect and independent database verification for this pair remain unproven. The lab exited 1, with zero handoffs. No attempt to infer permission to disconnect from a possibly misheard utterance.

First goodbye audio for five successful closures took 1.314–1.705 s (median 1.523). Across 32 matched audio responses the median was 2.612 s, p95 7.106 s and maximum 8.776 s. The failed closing is excluded. This is a three-caller burst with scripted speech and typed credentials, not sustained capacity or proof of real-world conversational quality.

[Per-turn results](../tests/evidence/combined_windowed.json). Next check the caller audio, recognized closing, reply and client disconnect on the same consented test session. Repeat with independent Indian English, Hindi and mixed speakers and available free cloud quota before making a rollout decision.
