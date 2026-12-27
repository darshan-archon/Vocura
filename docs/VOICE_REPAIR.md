# Combined · repairing uncertain speech

Starting point 7561373. [Development evidence](../tests/evidence/combined_voice_repair.json).

## What changed

* An unclear doctor reference can trigger a roster clarification without silently choosing a doctor. On short, public, local Hindi follow-ups the worker tries IndicHindi first. A complete matching request can skip a second language probe. Reuse the first decoding if further language checks are needed. This shortcut excludes secondary and digit collection turns. A decoder can still be wrong.
* The controller treats a clipped voice confirmation or an ambiguous “हाँ पक्का है” as a request to clarify the live offer. In a synthetic replay before this fix the latter could write a booking. A question must not authorize a transaction. In a separate Piper experiment 14 audio variants of “हाँ पक्का” produced ten exact readings, two with an extra है and two clipped forms. This shows a possible failure mechanism, not the original caller’s exact transcript.
* A damaged farewell after a completed visit can prompt for a new goodbye. This cue alone never hangs up. The server checks visit status and excludes interruptions, active offers and uncertain language.
* The isolated caller can rephrase once at a verified roster, an unchanged uncommitted offer with a matching time readback, or an explicit request to repeat goodbye. These are additional simulated patient turns. They do not count as first-attempt successes.

## Recognition

Follow [the previous local setup](VOCURA_3_VOICE_RECHECK.md). Same 16 reused CoSHE-500 recordings, 39 detected segments, 1,215 reference words. The previous four-path setting had 544 edits (44.77%). A longer minimum tail yielded 545, padding yielded 558 and eight active paths yielded 550. All three candidates were discarded. No improvement demonstrated in this metric. These mixed recordings are conversational, not patient calls.

With the same offline models, run tests/check_short_speech.py with the first six items per source (islice the english and read_pairs generators at six). Indian English 2/6 exact, conversational Hindi 5/6, read Hindi 5/6. All 18 detected. The samples are too small to estimate population accuracy.

## Verification

210 API tests per mode (legacy and unified, booking check, navigation, hospital desk and reception dialogue) and 176 voice checks passed. Local API and worker were rebuilt and source hashes checked.

Run `python tests/evidence/visit_load.py --offline 1` with the local fixtures. The lab uses a recorded DataHive greeting, Piper-generated turns, typed synthetic identity and isolated hospital records. No live Groq or Sarvam was measured. A pair requires booking, disconnect, a fresh move call, final receipt and matching hospital result. Timings are seconds to first matched response audio. Failed or unmatched steps can be missing from percentiles.

An earlier optional passive wait trial (VOCURA_PASSIVE_THREADS=1) completed English and Hindi. The mixed confirmation failed with no appointment in the hospital. Four verified closings, peak 7.743 s. This trial predates the final consent changes. It does not justify a new thread default.

A default run completed English and Hindi but the mixed caller stopped after “हा पक्का”. The synthetic turn record showed a readback asking for confirmation. The lab did not recognize the localized booking question as a request for confirmation. Added that check, still requiring the matching clock time, clinic and unchanged offer. The controller now routes this uncertain voice form directly to clarification.

The last concurrent replay passed Hindi and Hinglish, including the independent move checks and four disconnects. Hinglish required one explicit rephrase at confirmation. No handoffs. English failed when “Why do you need my number?” became “What do you need my number?” and received a generic pause prompt. No English appointment was written. Expanded the whole-question purpose check in desk_dialogue.py afterward and exercised the recognized wording through the API. There was no subsequent English audio replay.

All three development runs exited nonzero. Last wave, 25 matched responses, median 2.191 s, nearest-rank p95 7.782 s and max 9.724 s. The unmatched English reply started at 4.694 s. Doctor selection took 1.516 and 1.691 s but only two calls reached that step. One trace recorded 5,448 ms recognition and 209 ms API processing. These intervals can overlap and must not be added blindly. There is no controlled evidence of a sustained latency reduction. Reproduce with new consented human dialogues, more waves and separate cold starts before drawing capacity conclusions.
