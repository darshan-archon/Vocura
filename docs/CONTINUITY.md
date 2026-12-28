# Conversation continuity and spoken repairs

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Claim and handoff

Charan · darshan-archon/Vocura · charan's-branch · base 0630dd9. Scope covers services/api admission, conversation, resume, hospital verification, audit, staff history and localization, services/voice recognition, worker recovery and tests, room scripts and evaluation. No new service, schema migration or model. Only the synthetic hospital and public research recordings were used. No cloud speech credits or real patient communications.

## What changed

The original consent handler copied clinic, doctor choice, date and period on a yes from a matching device. It discarded the continuation question even on a greeting. A second disconnect could bury the original request. The staff introduction disclosed what a previous caller had requested. The implementation now separates a possible return, an explicit choice to continue and a fresh verified patient match.

| State | Storage and authority |
| --- | --- |
| Current speech | LiveKit and the per-room worker hold the current speech handle, interruption markers and decoder state in memory. The worker can fetch current language and a safe question from the API on replacement. It cannot restore audio that was never delivered. |
| Conversation | PostgreSQL calls and hospital_sessions hold language, workflow stage, patient binding, preferences, partial verification and the pending offer. Existing turns store redacted caller text, server replies and an input fingerprint. They are history, not a source of identity or authorization. Server replies can contain sensitive readbacks. Treat the database and backups as sensitive. |
| Cross-call link | The browser keeps a random vocura.device in local storage. The authenticated phone bridge uses a normalized caller number. Separate keyed digests in calls.device_digest match the channel, without authenticating a person. No browser-to-phone matching. Changing the key, browser or device can prevent resumption. |
| Workflow evidence | calls.resumed_from, resume_pending and resume_purpose track the link. call_events records offered, accepted and verified steps, withdrawals, staff requests and completed actions. The hospital and bookings remain authoritative for appointment outcomes. No transcript is pasted into a model for recovery. model_memory caches classifications and evidence-bound answers separately. |

## Redial rules

1. Prefer unresolved urgent staff requests from the last two hours, and those whose safety check failed. After any other unanswered request the next call starts normally, and the request stays on the staff list. Only an ended, unresolved, unconfirmed request is eligible. Preserve the old callback and require staff to verify any link. The new greeting describes the current staff request without narrating earlier symptoms. A page or connection attempt is never proof of two-way audio.
2. Ordinary recovery uses the latest closed call on that device, with a 30-minute window. A competing open call prevents ordinary recovery. A quiet call is not presumed disconnected. On browser exit the existing page attempts closure. After a crash the reconciler requires a stale browser heartbeat of at least 60 seconds and absence from the room, or the existing 15-minute call limit. If redial beats closure, saying “we got disconnected” again after closure can recover the offer. There is no guaranteed instant detection of a network loss.
3. Offer a neutral continue-or-start-fresh choice. A greeting, repeat or supported language request leaves it pending. A second disconnect before verification follows the original pointer without resetting the deadline. Recheck eligibility on acceptance and on verification. Staff involvement, disputed identity, withdrawal, uncertain outcomes, completed bookings and other terminal events block ordinary carryover. A recent completion near hang-up gives generic guidance to check before repeating. It never reads an old result aloud.
4. Recollect the mobile number, confirmation and required identity details. The same verified hospital patient can recover an active clinic, doctor selection and non-past scheduling preferences. Current choices take precedence. A different verified patient cannot inherit the old visit. An unfinished registration can restart the booking process, but the caller must provide personal fields again. A partially entered phone number stays on its original call. No old codes, raw request, consent, cancellation target, slot or grant is imported. Sensitive changes still use the existing fresh verification and confirmation path.
5. Recompute availability. An offer can change or disappear. A fresh affirmative turn is required before writing. Existing turn IDs and hospital idempotency keys handle delivery retries. The linked-hospital flow uses its own identity rules. The separate standalone draft and return-code workflows remain in place.

Existing retention deletes eligible hospital_sessions and device digests after two hours on a periodic sweep. One exception: a caller who hung up before staff answered keeps their phone number (nothing else) until staff clear the request, for a day at most, so they can be rung back. The number a phone call came from (calls.line_number) is kept for a day for the same reason. The sweep normally runs every six hours. That schedule differs from the shorter eligibility window. Transcript removal defaults to 30 days through TRANSCRIPT_DAYS. Durable audit, booking and hospital records have separate lifecycles. No new long-term conversation archive was added.

## Speech behavior and limitations

* Local and hybrid workers can probe public speech in either direction when both decoders are present. A Hindi-starting public turn needs at least 1.5 seconds and high English confidence to change decoder. A narrow Hindi/Urdu ambiguity rule favors Hindi only with substantial Hindi support and very weak English support. This does not add Urdu service. The API chooses reply language from multi-word cues. Names, short answers, verification and bare language labels do not automatically change it. Explicit requests remain available. A short Hindi contact question was once translated to English by Whisper. Latency and accuracy still vary. Cloud-only streaming and arbitrary within-sentence switching were not established.
* Exact fragments, phone suffix corrections, schedule revisions, pauses and self-interruptions use server rules after safety screening. Replacing a phone suffix requires the declared digit count and another readback. An unfinished correction can retire an offer before a new time is chosen. Unrestricted fragments are never concatenated into consent. The worker starts ordinary recognition after 430 ms of silence instead of 550 ms, with the 1.1-second turn boundary and 1.6-second digit pause preserved. Brief hesitations still require human testing.
* The API provides a fixed stage prompt on worker replacement. An existing offer, pending change or readback marks the next voice turn as interrupted. This was exercised through the API and worker tests. A live worker crash during an utterance was not simulated.

## Evidence

First replayed original recordings locally, without added interference. [Per-clip counts and timings](evaluation/quiet-routing.csv) include the baseline, a run sharing the host with other tests and a final separate run. Same Whisper Small int8 and IndicConformer, two CPU threads, one warm-up, initial language English. These are public read or conversational recordings. They were not screened for all ambient noise and are not live patient calls.

| Group | Edits before → after | Median decoder seconds before → after |
| --- | --- | --- |
| English, four Hindi-first-language L2-ARCTIC readers, 16 clips | 13 → 13 / 155 | 1.128 → 1.462 |
| FLEURS Hindi, first six test clips | 31 → 17 / 115 | 2.020 → 2.144 |
| CoSHE-500 Hinglish, first six test clips | 374 → 374 / 559 | 3.232 → 3.711 |

One Hindi clip accounted for the entire improvement. It previously took 11.416 seconds and went to English. It took 2.117 seconds with zero word edits after the routing change. The clip informed the rule. These small development samples do not establish general accuracy or a broad speedup. Hinglish scoring also penalizes different writing systems. A trial using a shorter English window added an error and was discarded.

In disposable LiveKit rooms with local Piper callers, one seven-turn call registered a synthetic patient and reached an unconfirmed Dr Anil Rao offer. It closed with zero bookings. Restarted the API and worker, leaving PostgreSQL up. The five-turn return call had a different ID. The server showed no linked patient, clinic choice or offer before verification. The same doctor was offered after re-verification. Fresh confirmation resulted in one matching hospital appointment and local booking, including patient, slot, time, source and status. The three resume audit steps were present. First observed audio ranged from 1.75–3.03 seconds on the first call and 2.08–3.27 on return. The script closes the room and calls the end endpoint. Browser absence and fast redial were tested separately in the API.

Initial language probes exposed a lost response-language update on model retries and an appointment spelling split. On rerun, Hindi from an English start led to a Hindi mobile prompt and correct ten-digit readback. English from a Hindi start led to English verification. The caller corrected the last two digits and heard the revised number without a lookup. The first audio on the two booking requests arrived after 1.30 and 1.93 seconds. A separate English warning during audible verification produced urgent status with no booking. The live tests preceded the final withdrawal and fast-redial refinements, covered by API tests.

## Repeat safely

Use the isolated linked hospital in [Quiet voice conversations](QUIET_VOICE.md) with no keys, a disposable database and a fresh synthetic phone fixture. Set PYTHONPATH=/app:/tests for the replay, mount tests as /tests and .runtime/voices as /fixtures read-only, and use LOCAL_HINDI_MODEL=indic. For the room test use PYTHONPATH=/app and the /browser mount. Substitute a fresh UUID in both commands.

~~~sh
python /tests/check_language_routing.py /fixtures
python /browser/rejoin_calls.py start "$DEVICE_UUID"
# Inspect the unconfirmed offer and restart only the test API and voice worker.
python /browser/rejoin_calls.py return "$DEVICE_UUID"
python /browser/interrupt_offer.py --verification
~~~

Verify calls, call_events and bookings against hospital appointments separately. Run unittest discovery in each service with synthetic databases. No new browser automation, carrier test, external provider test, power-loss test or human end-to-end hospital interaction was performed.
