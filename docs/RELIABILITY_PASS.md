# Urgent calls and service recovery

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

18 December 2026 · `darshan-archon/Vocura` · `charan's-branch` · base `fdda9ee`

The changes cover the caller, staff desk, queue, API and phone adapter. No schema change,
model download, provider switch, real patient, carrier, paid request or deployment was required.
The API and hospital simulator own writes. The language model cannot acknowledge staff contact,
override the deterministic warning checks or complete a booking by itself.

## What changed and how to verify it

| Previously reproducible problem | Current behavior | Evidence |
| --- | --- | --- |
| The urgent button could race with admission. Retrying a wait after closure could return a room grant. | Serialize with admission and check that the call is live. Upgrade the same queue entry once, including just after admission. Refuse closed or expired admissions. | API queue tests, disposable PostgreSQL |
| A phone caller leaving hold could reach the bridge without the newly issued grant. A transient failure could consume digit 9. | Forward the admission token. Keep urgent intent across hold redirects in the same process, state uncertainty and retry before ordinary actions. | Signed local webhook tests, held caller through real LiveKit media |
| An urgent report could drop a joined responder, be ignored during human control or conflict with a resolved handoff. | Preserve an active responder. Screen new typed warnings during takeover while keeping automation paused. Archive the resolved episode atomically before opening a new urgent one. Reject changed text under a reused ID. | Assistance tests including injected media state, stale attempts and replay |
| Some transcribed warnings could escape the deterministic path. A doubled Hindi vowel sign broke the emergency contact exception. | Screen additional English, Romanized Hindi and mixed-script phrases before confirmation. Apply a word-specific correction. Only a whole contact edit qualifies for the exception. Added warnings still win. | Routing, speech rules and synthetic audio checks |
| The UI could imply staff heard a caller based on a microphone or imply receipt from an alert. | Show recording, queue, paging service, acceptance, microphone and staff confirmation separately. Keep urgent feedback separate from ordinary replies. Surface unconfirmed requests and emergency guidance. | Browser checks plus API event assertions |
| Live handoff history exposed internal event fields. Operations did not distinguish unanswered urgent work from screening failures. | Reuse the staff event field allowlist, preserving the protected audit. Expose aggregate counts in Settings and service metrics. | API stream, takeover and operations tests, production web build |
| A dropped database connection could become an opaque server error. | Unhandled PostgreSQL operational failures use an uncached 503 with an unconfirmed outcome. Keep the original operation ID and reconcile before a new write. | Real temporary database connection refusal and restart tests |

## Local verification

Test data was synthetic except for public audio used in offline evaluation. Counts overlap.
The historical scenario JSON has not been relabelled.

- API discovery passed 386 tests against PostgreSQL. Hospital simulator discovery passed 36,
  voice discovery passed 73 and benchmark unit tests passed 3. The API tests control model
  answers and some tests set microphone timestamps directly. The voice suite injects
  timeouts, malformed responses and media failures.
- `check_eval.py` executed 161 of 175 with zero failures and 14 outside this runner.
  The eight restart checks also passed separately. They include a process interruption
  before a booking response and reuse of the same operation. One earlier AS-10 failure
  exposed an overbroad Hindi denial rule. Narrowing it restored the original expectation.
  `check_routing.py` passed 116/116 including 30 urgent fixtures, no misses or false
  alarms on that set. The targeted HTTP speech check passed 14 urgent and 9 review cases.
- The first full free run passed 15 checks, failed one and left three external checks
  unrun. The failure was the seventh Hindi probe, a contact edit. The targeted rerun
  passed speech-safety, H-02, H-04, paired-media and spoken-hindi. All nine synthetic
  spoken probes then passed, including four urgent cases. These results span runs.
- B-01 used local Qwen for booking, contention, replay, interruption, verification and
  cancellation. R-01 used local mail capture. D-09 exercised stream reconnection.
  V-01 through V-03 exercised local spoken journeys including a Hindi return with typed
  verification and a mixed warning. SP-01 and SP-03 exercised local room speech and
  direct recognition. A sample English decode took 1.69 s for 2.0 s audio and a Hindi
  decode took 0.14 s for 1.5 s audio. Model loading took about 5.2 s. These are single
  observations with different inputs.
- H-02 exercised Chrome with a 320 px Hindi view, denied microphone, text escalation,
  a simulated transport interruption, an unconfirmed microphone expiring after the
  configured deadline, second desk, simulated human confirmation and resolution.
  The final H-02 rerun also injected a malformed HTTP 200 and verified that both
  failure cases displayed uncertainty. The queued callback response guard was built
  but its malformed case was not exercised in Chrome. H-04 checked queue changes and mismatched grants. Two Chrome processes decoded
  distinct tones on one machine. P-01 used a simulated signed phone caller, interrupted
  the greeting and exercised two-way audio. No person verified intelligibility.
- The level check covered a sustained 20 dB change, steady audio, quiet speech, brief
  drops and silence with wideband and simulated phone input. The public cough replay
  triggered a check-in and then staff review without an answer. This does not establish
  clinical detection, event sensitivity or speaker attribution.

## Failure and capacity checks

`tests/check_service_recovery.py` passed twice on disposable infrastructure. It restarts
the API after an urgent mixed-script turn, replays the ID, rejects new PostgreSQL
connections, restores them, restarts LiveKit and checks the same pending attempt.
It then uses an occupied line, signed simulated digit 9, a real room and different test
tones in each direction. The first development run found a changing published port.
The test now discovers the port again after restart. This proves persistence of waiting
work only. An already active conversation may break during a media restart.

`check_concurrency.py --gate --urgent-probe --sizes 1,5,10,20` used PostgreSQL,
a real API process, raised line capacity and a controlled one-second model. A separate
urgent request began after model activity started. The probe checked the database for
an open urgent handoff and absence of a booking.

| Ordinary callers | HTTP 200 | Median s | Slowest s | Separate urgent s | Screening unavailable |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1.06 | 1.06 | 0.052 | 0 |
| 5 | 5 | 2.13 | 3.10 | 0.049 | 0 |
| 10 | 10 | 3.19 | 5.22 | 0.128 | 0 |
| 20 | 20 | 4.40 | 5.25 | 0.121 | 10 |

At 20 callers half the ordinary turns needed staff review despite HTTP success.
Keep the screening limit and monitor staff backlog. This experiment excludes voice
inference, a slow operation already holding the same call lock, staff response time
and simultaneous real devices. It cannot establish capacity or a latency guarantee.

## Recognition under noise

The offline rerun of `tests/stress_local_speech.py` used eight development clips per
group, clean and with seeded noise at 10 dB target SNR followed by an 8 kHz mu-law
round trip. The first two groups are public recordings. English is a single US Piper
voice. Median recognition time excludes model loading. Other tests ran on the host,
so use the times as observations only.

| Input and local recognizer | Clean word errors | Noisy word errors | Median s clean / noisy |
| --- | ---: | ---: | ---: |
| Hindi, IndicConformer | 45/176 (25.6%) | 68/176 (38.6%) | 0.891 / 0.884 |
| Hinglish, IndicConformer | 439/603 (72.8%) | 456/603 (75.6%) | 2.974 / 2.944 |
| Synthetic English, Whisper Small | 0/49 | 1/49 (2.0%) | 2.359 / 2.370 |

Noisy English changed “appointment” to “acquaintance” on the booking request.
Two repeats reproduced the same substitution. The [earlier result](RECOVERY_PASS.md#local-recognition-stress-test)
had zero errors in that condition. The reason for the difference is unknown.
A FastAPI TestClient probe with the local model configured and disposable PostgreSQL
replayed the exact misheard text with the same turn ID. A fresh call received a slot
offer. A call with an offer requested explicit confirmation. Neither wrote a booking.

Mixed speech had zero exact matches on the 295 Latin-script reference words in both
conditions. Script and transliteration affect this metric. WER cannot count missed
emergencies. In the [previous matched held-out comparison](SPEECH_EVALUATION.md),
Sarvam v4 scored 11.8% on mixed speech and 15.0% on Hindi, and IndicConformer scored
66.6% and 10.2% respectively. Those use separate samples from this stress test.
No current cloud comparison, billing test or live provider failover was performed.
Keep the local path for the demo. Require independent confirmation of sensitive details.

## Reproduction and remaining gates

Use [the offline setup](OFFLINE_CHECKS.md), Python 3.12, test media configuration,
a reachable local Qwen and the prepared fixtures. Run the following separately from
other test stacks using the same ports. The recovery script uses the prebuilt
`vocura-free18-api`, `vocura-free18-hospital` and `vocura-voice` images, a random
project name and temporary PostgreSQL storage. The web app requires a rebuild after
UI changes. Omit the sound argument if the evaluation fixture is unavailable and
record the resulting gap.

```powershell
$env:LOCAL_HINDI_MODEL = "indic"
docker build -t vocura-free18-web ./apps/web
python tests/free_checks.py --reuse-images --sound .runtime/esc/2-108017-A-24.wav
python tests/check_service_recovery.py
```

1. SP-02 needs authorized Sarvam processing and budget. P-02 needs a real carrier,
   signed public webhook and handset. X-01 needs independent patient and desk devices.
   Validate network transitions, echo, simultaneous speech, microphone loss and
   staff hearing with people. The phone bridge keeps pending digit 9 in memory.
   A process crash before the API records it can still lose that request. A total
   outage needs a separate, staffed communication route.
2. Have the hospital approve urgency wording, language coverage, staffing, escalation
   deadlines, fallback contact, callback responsibility and reconciliation of unknown
   writes. Verify pager receipt and a real scheduling sandbox. Check the [India emergency
   service reference](https://112.gov.in/) for local wording. Public guidance on
   [breathing difficulty](https://www.nhs.uk/conditions/shortness-of-breath/) and
   [unresponsiveness](https://www.nhs.uk/tests-and-treatments/first-aid/cpr/) provides
   context only. No clinical validation has taken place.
3. Evaluate consented Indian English, Hindi and code switching with separate measures
   for missed warnings, unnecessary urgent pages, fallback and staff workload.
   Include overlapping voices, phone loss, pauses and denials. Test throughput,
   per-worker CPU, memory and GPU use with real concurrent speech before sizing.
4. Restrict staff access, disable demo login, rotate any previously shared keys,
   confirm retention and deletion of audit and contact data, and check provider
   approval and [dataset and voice permissions](RECOVERY_PASS.md#operational-boundaries).
   No caller audio, transcripts from public speech, secrets or runtime logs were added.
5. Investigate the LiveKit unknown-handle warning seen on phone teardown after media
   assertions passed. Track Python audioop and Starlette TestClient deprecations and
   the web bundle size warning. No production stability claim follows from these tests.
