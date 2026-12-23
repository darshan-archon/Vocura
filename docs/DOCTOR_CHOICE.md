# Choosing care, booking and speech under load

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

18 December 2026 · Connected demo hospital · Synthetic records only

## What a caller can do

- Ask “Which doctor should I see?” and then name the service, for example “hearing test”. The directory reads the current hospital roster before asking for identification. English, Hindi and Hinglish questions use the same catalogue. The caller can then choose a doctor or ask for the earliest opening. A listing says who works in the department. Only a schedule check can establish whether anyone has a free slot.
- A caller who says “mere ghutne mein dard hai” hears that staff have been asked to help and hears the Orthopaedics roster. The call pauses for review. The assistant does not decide what condition the caller has or whether it is safe to wait. Explicit urgent warnings take precedence. Multiple or unsupported concerns must not trigger a guessed appointment. The vocabulary is limited. Free speech outside the directory still uses the existing safety screen.
- A first-time patient can say “new patient”, including when a family member shares a phone. Read back the number, confirm the name and collect the birth date. Matching records require verification. Failed verification, a missing mobile number and registration races have a staff path. An unmatched lookup for private information cannot start registration.
- A generic booking asks for the department. A department with several doctors asks for a name or “earliest”. A single active doctor can be offered by name. The caller can change the department, doctor or day before confirming. Each replacement discards the old offer and its waitlist preference. The initial clinic stored on a call is only a routing default. Patients have no permanent doctor assignment.
- For an existing appointment, request a reschedule. The demo verifies a code through the hospital message system. A different doctor in the same department can be proposed. “Yes” must refer to an actual replacement slot. A change of department for an existing visit requires staff. The hospital and reception records retain the same appointment ID.
- This applies to the connected hospital. The optional standalone two-clinic demo uses a separate intake workflow. The hospital message outbox is simulated. A request for a person does not prove a person answered.

## Verification through the product

| Check | Evidence and limits |
| --- | --- |
| Public directory and first visit | `python tests/check_doctor_choice.py` used disposable PostgreSQL, FastAPI and the connected hospital with Ollama unreachable. All six public department queries passed. A new patient switched departments, retried a confirmation and changed doctors after checking the test outbox code. Both databases agreed on one appointment. Four concerns in English, Hindi and Hinglish requested staff with no extra booking. |
| Hindi audio | In `tests/check_overlap_room.py --directory` the first local recognition dropped a nasal mark and the call went to staff. After accepting that spelling in the directory grammar, a synthetic Hindi eye-check question produced both doctors' names, reply audio and no staff request in a fresh room. No cloud speech or Qwen was used. |
| Browser | The web production build and `node tests/browser/patient-orb.mjs` passed. The component harness clicked a doctor and earliest and checked the same-call text requests. The browser used a mock for those responses. |
| Damaged warnings | `check_masked_calls.py` replayed existing transcripts through the real turn endpoint with disposable PostgreSQL and local Qwen available. Both providers reached triage on 14/14 urgent examples via rules and on 0/14 nonurgent examples. This reuses development examples. No fresh transcription was assumed. |
| Room concurrency | Two cold three-room bursts with one warm worker timed out waiting for greetings. With three warm workers, `python tests/check_overlap_room.py --callers 3` received greetings and response audio, with one open urgent desk entry per room. All heard the same synthetic Hindi warning mixed with a human reader at +5 dB. Local fallback only. |
| Hospital registration | Eight simultaneous registration keys for the same synthetic patient produced a single patient in the hospital API test. |

The damaged-speech rule is limited to spoken whole phrases. It asks the desk to verify a possible warning without naming a symptom. A literal reference to Bing or bidding could still match. Typed messages continue through normal screening. The three historical misses were damaged local text that previously needed Qwen to reach the urgent route. The new guard is tested with model use forbidden in `test_speech_rules.py`. These small samples do not measure real patient sensitivity or specificity.

The directory maps service words to hospital department codes. It never constructs a clinician name. The demo roster is in `services/hospital/seed.py`. The hospital must approve the directory, urgent wording, transfer policy and staffing before real use. The [NHS vision-loss guidance](https://www.nhs.uk/conditions/vision-loss/) informed the sudden sight-loss guard. The [Delhi government hospital service list](https://svbph.delhi.gov.in/svbph/service-available) illustrates the distinction between outpatient specialties and emergency care. Neither source validates this demo's routing.

## Speech experiment

The additional matched study used eight long public CoSHE recordings and competing L2-ARCTIC English readers. Four different recordings were used for filter selection. See [attribution and limits](OVERLAP.md#sources-and-scope). Run `python tests/check_hinglish_overlap.py` with the prepared research fixtures and voice environment. It reads cached scores by default. Only an explicit `--confirmed-free-only` enables cloud requests for missing scores. The 32 matched requests represented 808 seconds rounded per clip, excluding development trials. Reconstructed filter inputs and outputs matched the study script byte for byte.

| Saaras v4 Hindi code mixing | Original | Quieter frames attenuated |
| --- | ---: | ---: |
| Competing speaker, 681 reference words | 155 errors (22.76%) | 149 errors (21.88%) |
| Clean, same reference | 54 errors (7.93%) | 54 errors (7.93%) |

Only one mixed clip improved, one worsened and six tied. On clean audio two improved and one worsened. This small difference does not justify enabling attenuation for all patients. A quiet caller could be suppressed. `VOCURA_HI_EXPANSION=1` opts in for fixed Hindi hybrid cloud audio of at least 8 and under 30 seconds. The local fallback keeps the original signal. There is no extra recognition request. This does not separate speakers. Keep the default off pending a larger independent study with softer primary voices, different levels, devices and overlapping Indian languages.

## Capacity and operations

See [the follow-up on the 42 capacity handoffs](CAPACITY.md) for current limits and retests. The following measurements and three-worker setup are historical.

- The ordinary-turn limiter reserves some worker threads for help, staff and urgent traffic. The locked server workflow remains authoritative. The priority check alone never writes or assigns a risk level.
- `check_concurrency.py --sizes 12,32,60 --urgent-probe --gate` uses a one-second model stand-in, two model slots and synthetic admission settings. In the final 60-call burst, all 60 HTTP turns completed. An additional warning reached triage in 0.272 seconds vs 4.698 seconds on a separate baseline run. The urgent call had one triage record and no booking. **42 of the 60 ordinary requests needed staff because screening was unavailable.** Slowest ordinary reply was 9.27 seconds. This is a saturation test, not a latency guarantee.
- `check_load.py --callers 12,32,60 --lines 12 --model-delay 0.2` used a separate serialized model stand-in. The 60-caller round processed 240 turns with zero HTTP errors, 48 callers queued, 28.231 s p95 queue wait and 4.836 s p95 turn latency. Peak reported API memory was 108 MB and peak database connections were 40. All 60 guide answers were unverified with that stub. This run exercises admission and resource use only.
- For the tested local machine, set `VOCURA_VOICE_IDLE=3` and `MAX_ACTIVE_CALLS=3` in the ignored environment file and recreate API and voice. Each idle process loads its own models. The checkout retains defaults of one warm process and 12 admission lines for compatibility. Size both together on each host. Do not extrapolate three rooms to 60 concurrent audio streams.
- Check deployed sources with `python tests/check_running_release.py`. Retest with real devices, a carrier, consented Indian speakers, genuine operational staffing, independent clinical review and network disruption. No patient audio, credentials or transcripts are included in this change.
