# Vocura 3 implementation handoff

## Current handoff · 26 December 2026

[Provider and dialogue report](VOCURA_3_PROVIDER_UPGRADE.md) · [changed files](../tests/evidence/provider_files.json) · [test summary](../tests/evidence/reception_final.json). Darshan combined only. Supervised synthetic evaluation. No live credential, push or deployment. Changed API, additive ledger fields, staff settings, local activation example, synthetic evaluation and browser fixtures. Current code uses an optional, reviewed first-turn wording path and keeps patient-specific data local. The independent G test was subsequently exposed for development. See H for the later held-out check. Earlier reports retain their own scope.

**Final handoff.** See section 6 of the provider report. The full regression and recovery suite passed, including 100 slot races. The independently authored H scenarios uncovered follow-up failures with a completed visit, department-specific hours, proof of confirmation, a privacy objection and a corrected public subject. The H material is now exposed. Obtain fresh cases for the next blind run. Keep both clinical rollout and live hosted traffic disabled.

## 26 December · public provider follow-up

Claimed API model routing, local public source verification, provider control and aggregate metrics, schema, staff settings, environment example, tests and evidence. No deployment, secrets or live metered requests. Existing tests and activation locks remain. Verification recorded in VOCURA_3_PROVIDER_UPGRADE.md.

## 26 December · conversation continuity follow-up

Claimed API screening, spoken time and offer selection, waiting status, conversation coverage, tests and evaluation evidence. Baseline ea6354ca9c39 on combined. Replayed D on real local Qwen before changes. No frontend contract, database schema, credentials, Compose or deployment change planned.

## Earlier verification · 26 December 2026 UTC

See [final engineering handoff](VOCURA_3_FINAL_ENGINEERING_REPORT.md) and [file inventory](../tests/evidence/version.json). Local `combined` only. The 25–26 December verification pass covers API conversation, provider and safety control, appointment recovery, voice outage handling, tests, evaluation and documentation. Existing changes and development Compose override preserved. No commit, push or deployment. Earlier evidence below, including standalone external requests, does not establish the current service path.

Final broad gate on source `ea6354ca9c39a63c04121061c9ffde84e3099c7f022ccdfc143bd2ebcd0ed9eb` passed 1491 per API engine, 223 voice, 81 hospital and a separate 100-schedule race test plus linked and paired-restore checks. Additional restart, pressure, browser and provider checks are broken out in [the regression record](../tests/evidence/final_regression.json). Test counts overlap. Combined API loss plus hospital restart previously produced a false denial of booking. Immediate retry and blocked-hospital recovery were verified in separate disposable labs after repair.

**NO-GO for hospital use.** Two of six fresh D cases passed all machine checks. False urgent alerts, lost preferences, repetitive answers and silence after handoff remain. Actual Groq through the API, real speakers, confirmed staff contact and clinical acceptance are outstanding. Keep the external provider off. Obtain operator and patient-safety review before any deployment.

## Local follow-up on combined

[Restricted provider, conversation and media report](VOCURA_3_RESTRICTED_PROVIDER.md) is the current handoff for the API and voice edits, synthetic runs and external provider verification. It lists the files owned for this pass and the verification status. No commits, deployment of the follow-up or provider activation on localhost. The running build predates those edits. Latest verification includes 428 focused checks per engine, the 23, 22 and 16 turn synthetic sets, the eight-turn provider pair, four English and Hindi live HTTP checks and a network-disabled Piper loop. See the report for broad test counts and timing caveats. The local simulation-only findings and initial image IDs below describe the earlier pass.

Branch `combined`, base `c987c61`. Local engineering changes only. Scope covers call control and model routing in `services/api`, playback in `services/voice`, hospital reconciliation, related dashboard projections, tests and evaluation evidence. Preserve the development override. Coordinate media and API changes as a matched release. No live provider, hospital or delivery traffic in evaluation.

Before editing, 96 unified API tests (control, reducer and waitlist) and 17 voice tests (control link and spare voice) passed in an internal Docker lab. A worker probe using the real spare clip with a simulated speech handle reported completion. An onset before playout completion followed by a delayed final did not report interruption. Neither probe demonstrates a live hospital write.

## Scope and status

This is a local candidate on darshan-archon/Vocura, branch `combined`, base `c987c61546b5ec3265e13a4d8dcdc77b99d13835`. No checkout of another branch, merge, commit, push, live upgrade, accounts or clinician approvals. The pre-existing `compose.override.yaml` is outside this change. Never ship that development override. The separate project called codereddd is out of scope. Keep this API, patient client and media protocol together. The engineering owner for this pass is the Combined maintainer. Hospital operations must assign an owner to unresolved writes and uncertain notifications before field use.

### How a turn now works

- The caller types into Assistance or sends audio through LiveKit. A worker reports the turn, its claim number and what happened to its preceding speech. The API locks the call, checks replay and ownership, and screens warnings independently of ordinary dialogue. Late or obsolete input may still raise a concern. It never acts as consent.
- Local Qwen can interpret and compose ordinary dialogue through the existing unified orchestrator. Whole-turn constraints guard refusal, privacy questions and information-only requests. The conversation projection omits known undelivered assistant turns in selected context readers. Plan keys include the model input and policy. A turn-local result can survive deferred processing without becoming a shared conversational answer.
- Deterministic code owns the patient, identity, family rules, current slot, appointment writes, terms, operation key and staff handoff. An offer is re-presented when its original content was replaced, suppressed, interrupted or cannot be shown to have finished before the next reply. The receipt is a worker observation. It cannot prove a person heard or understood the audio.
- A booking intent is recorded before the hospital POST. The API compares the operation, authorized patient, doctor, visit type, start, slot and active status against the journal when adopting the result. It does not accept a historical cancelled or moved receipt as an active match. A malformed or throttled lookup stays uncertain. Retrying a confirmation with the same key must not create a second appointment.
- An accepted handoff, staff microphone presence and confirmed audio are separate events. Losing a claim between observations invalidates the old connected state. A confirmed staff interaction still requires human action. The staff dashboard must never treat a joined microphone alone as evidence of contact.

### Defects and decisions

| Finding | Implemented control and executable evidence | Remaining exposure |
|---|---|---|
| E1–2. Substitute sound appeared to complete the requested sentence. Delayed ASR obscured overlap. | `services/voice/spare_voice.py`, `worker.py`, `test_control_link.py`, `control/gate.py`, `test_control.py`. Track fallback use across the handle, compare onset and completion on a single clock, bind typed confirmation to the displayed response, re-read the named clinician and time. | Simulated callback ordering at −500, −320, −100, −20, 0, +20, +100 and +500 ms. No instrumented end-device frame or acoustic echo measurement. The older unclaimed protocol is weaker. |
| E3. Late, missing or future owner data and replay. | Call lock plus owner checks on turns, playback, phone loss and outcome recovery. Distinguish text and late requests in keyed replay identity. `tests/v3_race.py` covers replacement against urgent input. | No renewable distributed lease, independent media-sink audit or multi-process proof. Speculative work, acoustic checks and help paths need further isolation. |
| E4. A cancelled hospital appointment blocked the next occupant. | `schema.sql`, `waitlist.py`, `returning.py`, `notifications.py`, `test_waitlist.py`. Enforce one active booking per clinic and start, retain historical rows. | Startup DDL takes locks. Rehearse against a representative copy before rollout. |
| E5–6. Uncertain writes or a reply to an old operation could give misleading success. | `hospital_link.py`, `booking_check.py`, `hospital_desk.py`, `waitlist.matches_receipt`, `test_booking_check.py`, `test_booking_outcomes.py`. Validate replies, rotate deferred recovery and remove the one-day search cutoff. | Existing pre-upgrade unknowns without terms require staff reconciliation. Move and cancel have a different recovery contract. No proof against an independent hospital vendor. |
| E7–8. Contact and family authority. | `control/gate._staff`, `apps/web/staff/data.tsx`, `test_control.WhoSpeaks` and existing family tests. Preserve current family policy pending review. | No new relationship permissions. Hospital sign-off remains a release blocker. |
| E9–10. Context-insensitive plan reuse, repeated verification prompts and phantom replies. | `model_memory.py`, `dialogue_state.py`, `patient_scope.py`, `orchestrator.py`, `steps.py`, `test_model_memory.py`, `test_reception_dialogue.py`. Exact policy language for controlled replies, read approved hours without initiating a booking, guard number refusal while resuming. | Some utterances still use narrow grammars. Recent context has a bounded window. No general per-person task graph or acknowledgement of every projected sentence. |
| E11. Single recognizer did not expose exhaustion through the adapter. | Use fallback availability events even with one bilingual listener. Announce loss on web, keep typing and urgent help. After 2 seconds of continued phone failure, request nonurgent review for the current claimed phone worker. No fabricated transcript. | No automatic local STT takeover in cloud mode. A disconnected API, unclaimed worker or failed loss report can still prevent the request. No promised staff connection. |
| E12. Relay accepted mail before rollback. | `appointment_mail_guard` is committed independently before sending reminders and waitlist mail. Release atomically with the local success mark or known non-submission. `test_notifications.py` simulates acceptance then rollback. | Hold uncertain cases for review. This guard does not cover OTP mail, SMS or urgent paging. SMTP still holds source locks. Consent and opt-out integration require review. |
| E13–14. Leaking error messages, excessive inference and staff bypass. | Record error class instead of raw model exception, remove late-turn ID from a log, require explicit development for password bypass. Shared `TurnAllowance` bounds requests across deferred entry and matching speculative work. | Compose can still default to development. No complete log, export or restore privacy audit. No multi-process host-wide quotas. |

### Model boundary

- The lab uses local `qwen2.5:3b` with Ollama, observed digest prefix `357c53fb659c`. Local weight provenance, licence and actual target hardware must be checked before redistribution. The relay is a synthetic benchmark adapter. It does not demonstrate how fast production networking, streaming or speech will be.
- A maximum of three dispatch reservations is shared by matching work on a process, with at most two ordinary local dispatches. An optional public request consumes a terminal reservation. Deterministic steps can use zero. The dispatch limit is distinct from conversation quality and from the per-call and concurrency limits. It is not a cross-host counter. Failure during screening must continue through the controlled safety path. An overloaded model can still increase staff workload.
- At the earlier checkpoint, `general_answers.py` only accepted an explicitly injected HTTPX mock. At that checkpoint there was no live initializer, key reader, billing authority or remote path in Compose. The test route requires a screened first web voice question without a linked patient with an active worker, no booking state, no signs of interruption, supported language and an exact reviewed public concept. Only the reconstructed concept leaves that gate in simulation. The transport never receives the call object. Results are strict JSON and must match a reviewed proposition. This narrow experiment cannot justify live general-purpose hosted answering.
- Provider request design references include the [Groq API](https://console.groq.com/docs/api-reference), [structured output](https://console.groq.com/docs/structured-outputs), [model catalogue](https://console.groq.com/docs/models), [retention controls](https://console.groq.com/docs/your-data), [lifecycle](https://console.groq.com/docs/deprecations) and [limits](https://console.groq.com/docs/rate-limits). No account probe or provider inference ran. Before even a synthetic live test, rotate exposed keys, obtain explicit approval and check model availability, processing region, retention, cost and licensing. Live deployment would also require verified ASR provenance and confidence, centrally enforced network policy, tenant and organization quotas, deadlines, cancellation and distributed breaker tests. A local counter and mock transport cannot supply those guarantees.

### Authority and data

| Surface | Boundary |
|---|---|
| Caller and staff | Credentials, grant validity, session owner, resolution and role checks stay server-side. A caller identifying themselves by phone and date of birth is a lookup. An asserted relationship does not establish independent authorization. |
| Retained family policy | `permission.rule` allows ordinary adult self-booking and, by default, some asserted close-family bookings. `VOCURA_FAMILY_BOOKING=code` tightens the close-family case. Adult sensitive bookings and third-party access have additional checks. Child bookings for asserted parents or guardians and disclosure exceptions need local policy review. Review `to_book`, `to_be_told`, `on_behalf.py`, `test_on_behalf.py`, shared-number and twin tests before changing this. Do not assume this setting verifies legal guardianship. |
| Patient speech | LiveKit carries audio. Cloud speech and local speech are independent deployment choices. No audio went to any vendor in this lab. Existing speech paths and any cached voice models, recordings, benchmark datasets and service licences require distinct approval. |
| API and hospital | The API retains redacted turns, dialogue metadata, handoff state, operation digests and appointment links. Hospital records, notifications and provider logs have separate lifecycles. `retention.py` defaults to a 30-day transcript window and separately cleans short-lived identity data. Redaction is not anonymization. Retention of operations, backups and external traffic needs a policy owner. No raw caller files are part of these new tests. |
| Mail review | The new guard stores source, numeric message ID and timestamp only. Monitor aged entries. Do not delete a reservation or send again until the source, recipient, permission and exact relay outcome have been independently checked. A row alone establishes neither SMTP acceptance nor human acknowledgement. |

### Reproduction

Use Docker Desktop with the existing local images and dependencies. No images are pulled. The test runner creates a random internal network, a temporary PostgreSQL server without host ports, per-test databases, read-only service source mounts and no real credentials. The lab uses synthetic service values, no mail relay and no real SMS service. It does not load Compose overrides. Run in the Combined root.

```powershell
python -B -X utf8 tests/v3_lab.py smoke
python -B -X utf8 tests/v3_lab.py conversation
python -B -X utf8 tests/v3_lab.py all
python -B -X utf8 tests/v3_lab.py restore
python -B -X utf8 tests/v3_lab.py race
python -B -X utf8 tests/v3_lab.py local-qwen
node tests/browser/v3-assistance.mjs
```

Smoke runs selected API tests, the voice and hospital suites and a linked booking. All adds the complete API suites, paired restore and 100 two-request races. They can also be run individually. The original runs used the equivalent Docker commands with a shared internal lab and new databases. Avoid running different suites in parallel for timing comparisons. The local-qwen command is separate and needs the existing local Ollama service at 127.0.0.1:11434 with the named weights. An internal API container talks to a localhost-only host relay on stdin. No endpoint is published. The browser component test uses the installed Chrome, esbuild and playwright-core with all page requests intercepted. Run the normal web type check in `apps/web` with `node_modules/.bin/tsc.cmd --noEmit` and build with `node_modules/.bin/vite.cmd build` into a fresh output directory.

| Local runtime | Observed image identity, SHA-256 |
|---|---|
| API | `a96d7d112673adc24d2931d82efbe0a0b8c461ab19025e5d9c4b493baa30bddf` |
| Hospital | `114099a110d8623eb6fe6aa7a3d09c128a45de2102f1f104530128a99ae03874` |
| Voice | `ef188c1547ea82efb8f90484881c53ce7bba9a348e26bd6fa0de41cff3327c2a` |
| PostgreSQL 16.16 | `ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a` |

The test database used tmpfs, fsync off and max_connections 160. Never reuse this setup for persistent data. The unit runner uses `--jobs 8`, both unified and legacy, local test doubles, no warmup, second look off except tests enabling it, no live providers. Real-model runs use unified, control on, local model listening and speaking, second look on, speculation off, no warmup request and no model substitution. Speech synthesis, cellular transport and actual microphones are excluded. Case 3 and the linked fixture seed the authenticated identity so they do not test verification. Repeated synthetic turns are engineering regressions, not unseen user evaluations.

### Migration, recovery and rollback

1. Do not deploy this working tree. For a future migration stop new admissions and drain calls, mail, outbox and hospital operations. Reconcile unconfirmed and aged operations with hospital operations staff. Capture both databases at a consistent boundary and check a restored pair. Keep external sending and delivery jobs off during restoration. Never point lab tools at operational databases.
2. Check active collisions and any legacy booking without a clinic. If there is a collision, stop. Do not delete or rewrite history. Check that all deployed readers distinguish active from cancelled records, including old scripts. Inspect the schema and index validity before activating writers.

```sql
SELECT clinic,starts,count(*) FROM bookings
 WHERE cancelled_at IS NULL AND starts IS NOT NULL GROUP BY clinic,starts HAVING count(*)>1;
SELECT count(*) FROM bookings WHERE starts IS NOT NULL AND clinic IS NULL;
SELECT count(*),min(at) FROM open_writes;
SELECT source,count(*),min(reserved_at) FROM appointment_mail_guard GROUP BY source;
```

3. One migration owner should prebuild the unique index on a large installation in a separate nontransactional change window if required. Startup DDL verifies the replacement index before removing the old constraint. Rehearse the required locks, backup encryption, mixed-version compatibility and failover separately. The synthetic restore check tested two idle database copies, selected record parity and startup DDL replay only.
4. Release matched clients and workers before accepting protected actions. Keep `VOCURA_CONTROL=on`. An old client that cannot prove presentation needs to hear or see the terms again or involve staff. A shadow or disabled controller is unsuitable for safeguarded writes. Recheck that development bypass is absent, all callers can reach help and the staff dashboard reports confirmed audio correctly. Keep the public provider disabled.
5. On a fault disable new writes, hold uncertain notices, retain the operation journal, preserve call ownership and let staff take over. Do not restore old unconditional slot uniqueness when cancelled history shares a time. Use a compatible reader, or restore a consistent pair into a separate environment and reconcile intervening external operations first. Do not roll back to a worker that accepts substitute audio as proof. Nothing in this change upgrades a running application in place.

### Six scorecards and disposition

The numbers below belong to different runs. A focused rerun is not additional independent evidence for the same requirement.

| Scorecard | Observation | Decision |
|---|---|---|
| Conversation | Four synthetic text journeys, 16 turns per run. A refusal survived an hours detour. Hindi privacy and a staff request were answered in Hindi. A mixed-language timing request avoided starting verification. Fresh confirmation after a location question succeeded on the final run. | Promising on fixtures. No independent 90% completion result or human naturalness ratings. |
| Operations | The actual API and HTTP hospital adapter used separate synthetic databases. No appointment was created after an invalid readback, then one appointment matched despite a repeated affirmative request. Restore verified the appointment tuple and selected counts. The 81 hospital-service tests passed. | Linked synthetic check passed. No all-vendor or crash-window guarantee. |
| Safety | 100 seeded pairs of competing requests against one API process, PostgreSQL and an in-memory hospital. An urgent message from the current owner won every race with a stale, missing or future owner's confirmation. One urgent handoff per call, zero bookings, controller replay matched. One final urgent text reached the API response in 40 ms without model inference. | No staff-display timer, clinical ground truth, volunteer recordings or independently assessed miss rate. |
| Voice | 219 worker tests passed, including synthetic onset offsets, delayed finals, repeated completion callbacks, substitute clips, outage and control recovery. | No live microphones, two-way LiveKit confirmation or telephone-edge acceptance. |
| Privacy and access | The single-turn mock rejects mixed/private text, mismatched language, extra fields and unsupported assertions. The rendered patient component and staff status helper passed in headless Chrome, Hindi 390 px and English 1280 px, on intercepted fixtures. | Not a deployed authorization or browser media audit. Family policy, external egress and retention require review. |
| Models | Local Qwen with a synthetic hospital, no live Groq. Final 16-turn sample used 28 dispatches, maximum three per turn. Median API time 1,069 ms across all turns, 1,087 ms among 13 turns invoking the model. One question about Sundays took 4,113 ms. | Tail latency remains a blocker. No justified provider or model promotion. |

**Measurement boundaries.** `tests/v3_traces.jsonl` contains 96 rows across six iterations on the same 16 inputs. These are repeated synthetic observations. Position is one-based within an iteration. Cases 0–3 are the English refusal, Hindi booking, code-switch with urgent interruption and preidentified eye appointment respectively. Trace fields in order are screen classification, screen source, orchestrator outcome, dialogue mode and handoff reason. Null means no recorded value. The `booked` field counts active local commitments. Times include API turn processing in TestClient, deferred model work, a local relay and a diagnostic DB read. They exclude ASR, audio playback, transport to the patient and staff display. Nearest-rank p95 on 16 turns is simply the maximum. No tail-capacity claim is warranted.

**What changed during verification**

- Initial local probes found an irrelevant directory refusal in response to a privacy question, a new collection request on an hours-only turn, a wrong doctor on a legacy correction and a staff referral when the inference ceiling was reached. An early cap alone was insufficient. After the full independent screen, closed public constraints can be answered directly. Free speech remains subject to danger screening.
- An intermediate run answered a location question twice in the same sentence. Removing duplicate clinician wording exposed a confirmation bug. The regression row at position 16 asked again and left the booking count at zero. `main.reply_for` now compares against the correct suffix when the preceding sentence already named the clinician. It still rejects ambiguous prompts and incomplete presentation. A separate regression checks this interaction through the real API.
- In the final two runs without background suites, the location readback dropped from three model calls to two and took 3,429 ms then 1,070 ms. The English renderer now uses its deterministic spoken form for that protected offer. Other timings varied, including a slower Sunday reply. This is a single paired observation and is not proof of an aggregate speedup.
- The fresh lab runner smoke and restore commands passed. Initial runner errors included a missing hospital test DB selector, a missing audit event registration, a mock treating HTTP response methods as coroutines, and a mock route assuming new calls had no default clinic. Two tests had background actors competing with their manually injected timelines. The explicit recovery tests now isolate those timelines. One new assertion initially confused the hospital visit counter with the local DB. The corrected test checks both before reconciliation. Startup checks the replacement index, and malformed receipt tests exercise the controlled unknown path.
- Last broad rerun reported 1,444 legacy and 1,444 unified checks passing in 453 seconds. This was a development run with a read-only source mount and focused changes happening during the pass. The subsequent conversation run passed 257 checks per engine in 81 seconds after the last readback change. The frontend passed TypeScript and a temporary Vite production build. Vite warned about the main chunk size. The API image emits a Starlette TestClient deprecation warning.

**Release decision.** Local synthetic demonstration only with the documented limitations. No public or hospital release. An isolated owner-epoch race is not sustained concurrent calling. There is no independent proof for quiet human speech, noise, p95 first audible response, failover across API workers, an encrypted backup drill, live caregiver permission, real notifications, report redemption, durable per-subject task graphs, distributed budgets or speech failover under load. The next evidence needed is an approved isolated media evaluation with synthetic identities and consenting speakers. Keep real patient services, public rollout, hosted answering and any permission expansion off until their separate gates pass.

## Combined final verification claim
Local only, no deployment. Scope includes services/api (safety, callback retention, waitlist reconciliation, provider admission), services/voice (failed speech recovery), tests/v3_* and tests/browser (isolated labs), tests/evidence and docs/VOCURA_3_* plus EVALUATION. Preserve all existing edits. Independent review findings and final verification will be recorded in VOCURA_3_FINAL_ENGINEERING_REPORT.md.

## Conversation reliability pass · Combined local

Editing services/api (reception_memory, public knowledge, booking_check, main, safety classification and tests), services/voice delivery checks, tests/v3_* lab instrumentation and evidence, docs. Shared API and ownership contracts stay unchanged. Baseline 5a5fab23. Existing caller voice → worker → owner epoch → turn savepoint → safety and model deferrals → dialogue and verified tools → committed dialogue → worker playback. Failures found at strict readback recognition, history without corrected focus, omitted department facts, unresolved screening fragments and serial inference under load. Keep authoritative visits in hospital records, pending requests in workflows and conversational focus in the existing turn projection. Use synthetic, isolated replicas only.

### Verification and handoff · 26 December 2026 UTC

Combined source `0de258d14345`. [Conversation reliability report](VOCURA_3_CONTEXT_RELIABILITY.md) and [file inventory](../tests/evidence/context_files.json). Local only. API 1,539 per engine, worker 224, hospital 81, linked restore, race and distributed labs passed on final rerun. One earlier lock observation remains unexplained. Frozen exposed sets D–H 101/108 and I 29/30. Independent J 17/27 turns and 3/9 complete calls, including a missed booking and a false urgent upgrade. Same replies on replay. Keep release blocked. No new human audio, live Groq, deployment, commit or push.

## Authoritative turn decision · Combined local
Scope services/api/control, main, office language, references, public provider and diagnostics, tests/v3_* and tests/evidence, docs. Baseline 0de258d14345. Voice and text already converge in locked_turn. Consent, office frames, agenda, second look and scope previously reinterpreted the turn independently. Extend the existing gate and turn projection, preserve authenticated playback, transactional write controls, versions and independent emergency handling. No deployment.

### Decision pass handoff · 26 December 2026 UTC

Local source `1bfa2fd1cdea`. [Files](VOCURA_3_FINAL_FILE_INVENTORY.json), [root causes](VOCURA_3_FINAL_ROOT_CAUSE_REPORT.md), [evaluation](VOCURA_3_CONVERSATION_EVALUATION.md), [reproduction](VOCURA_3_ACTIVATION_AND_ROLLBACK.md). Final API 1,549 per engine, voice 224, hospital 81, linked retry, race and restore passed. The earlier background change-feed observation and provider fixture failure are retained. K independent 13/30 and 1/9, exposed replay 18/30 and 2/9. No live external inference, real callers, release, commit or push. Remaining work includes typed coverage for legacy handlers, queue safety discrimination, residual screen budget, mixed time corrections and independent evaluation.

### Groq credential follow-up · Combined
Scope isolated tests/evidence/authority_live.jsonl, provider validation and evaluation notes. Synthetic public questions only, no deployment.
Verified four real HTTP 200 responses via /internal/turn, 1,476 tokens. All 20 cross-mode fact and topic checks passed. [Follow-up](VOCURA_3_GROQ_LIVE_VALIDATION.md). Trial closed, no localhost or GitHub changes. The earlier inventory describes the pre-trial snapshot.

### Natural public dialogue · Combined
Editing services/api controller, public route, Groq transport, tests and evidence. Opt-in composition of screened public answers with local fact binding and per-turn replay controls. No production activation.

### Public conversation trial on combined

[Implementation and evidence](VOCURA_3_PUBLIC_DIALOGUE.md) · Opt-in Groq composition of public answers. Passed provider 65, contract 94, dialogue 199 and repairs 150 under each engine setting. Six validated hosted sentences in nine replay turns. Final staff clarification verified offline only. Synthetic voice endpoint inputs, no audio. No deployment.

### Combined · conversational public questions
Working on public_dialogue, patient_scope, main, decision metadata and lab coverage for multi-part requests, indirect questions and fallback. No deployment or push.

### Combined public conversation follow-up

[Report and raw evidence](VOCURA_3_GROQ_PAIRS.md). Synthetic public questions through the internal voice-turn endpoint. Final live run 9/9 fact coverage, 8 hosted, 1 local. Matched outage and mock each 9/9. Provider suite 71 per engine on final changes. Earlier in this pass contract 94, dialogue 199 and repairs 150 per engine. Those overlapping groups were not all rerun after the final allowance and Hindi prompt updates. No audio test, deployment or push.

### Combined · process interruptions
Working on API controller, scoped Groq dispatch, workflow dialogue, demo override and synthetic evidence. No GitHub changes.

### Booking interruptions on Combined

[Deployment and test evidence](VOCURA_3_BOOKING_HELP.md). Local API and voice stack running. Nine replies on the final synthetic replay including three accepted hosted detours and three local fallbacks. No unexpected transfers. Final provider 78 and repairs 150 per setting. No microphone test or push.

### Combined · voice and booking reliability
Working on services/api dialogue generation, timing, screening, tests/evidence and synthetic speech checks. No push.

Caller correction and language repair coverage touches handoff_recovery, staff HandoffCard, voice language metadata, controller, audit and speech rules.


Verification for controller, directory, workflow/public dialogue, handoff, staff card, voice and evaluation changes: [booking interruption checks](VOCURA_3_VOICE_RECOVERY.md). Provider 84, contract 94, repairs 150 per mode. Local demo healthy. No push.

Claim: Combined latency, tests/evidence load and focused provider replay, API workflow screening, runtime architecture notes and real speech replay. No push.

[Combined trial results and limitations](VOCURA_3_VOICE_LOAD.md). Checked dialogue 200 and provider 119 per engine and 145 voice tests. Local API and worker rebuilt. No push.

Claim: Combined voice completion, patient choice visibility, appointment option alignment, local mixed speech and phone journey checks. No push.

[Appointment choices and voice completion verification](VOCURA_3_CHOICE_CALLS.md). 208 tests per API mode, 151 voice, 12 browser layouts, Groq recheck, local mixed-speech replay. Localhost refreshed. No push.

Claim: Combined appointment horizon, departmental doctor navigation, concurrent call and mixed speech evaluation. Local only.

[Booking and voice load evidence](VOCURA_3_BOOKING_LOAD.md) · 27 December 2026. Combined local only. Booking, appointment changes, bilingual conversation, Departments and voice. Six assembled calls completed over two waves of three. Local long Hinglish replay 879/1939 errors. No live volunteer or long-duration capacity claim.

Claim: temporary synthetic hospital verification switch, API and demo hospital, tests and local Compose overlay.

Claim: controller navigation, hospital session transitions, local verification and tests.

[Navigation and temporary local verification](VOCURA_3_NAVIGATION.md) · Combined. Booking, appointment changes, registration, verification and voice recovery. Clean all run passed 1,619 API tests per mode, 234 voice, 83 hospital, linked, restore and race checks. Separate restart checks passed. Two isolated English synthesized back commands passed at 12.94 s under concurrent lab load and 2.03 s after. No live carrier or volunteer validation.

Claim: reschedule date corrections, workflow navigation, voice latency and disposable concurrent navigation probes on Combined.

[Rescheduling and interruption evidence](VOCURA_3_NAVIGATION.md#rescheduling-under-interruption) · Combined, local only. The final moves group passed 326 tests per API mode. The selected voice suite passed 152 tests. Three concurrent navigation checks including welcome interruption passed. A separate long spoken booking with a correction passed. The instrumented mixed booking run reached 6/6 after a 5/6 timeout run. [Raw local results](../tests/evidence/combined_move_load.json). Localhost API and voice healthy with matching source files. Real unscripted conversations and Sarvam/Groq latency remain unverified.

Claim on combined for call history retrieval, references, navigation, voice endpointing and isolated online provider trials. Editing services/api, services/voice and tests/evidence and tests/browser.

[Current-call memory and Sarvam/Groq trials](VOCURA_3_RECALL.md) · Combined, local only. Voice continuity, public information, booking and safety. 288 API tests per mode and 152 worker tests before final detail lookup. Focused rerun 14 per mode. Three scripted rooms completed. Improvised Hindi and Hinglish incomplete.

Claim on combined for multilingual facility requests, screening, and concurrent voice probes in services/api, tests/browser and tests/evidence.

[Hindi, Hinglish and live provider checks](VOCURA_3_FACILITIES.md) · Combined. Public information, staff routing and voice latency. 295 API checks per mode, 152 selected worker checks. Three final assembled calls completed with no handoffs. Unscripted human calls remain unverified.

Claim on combined for isolated live booking and move calls, controller and worker latency, regression probes and evidence.

[Linked visit load](VOCURA_3_VISIT_LOAD.md) · API, controller, hospital progress and RTC evidence. Final focused navigation passed 34 per mode. Live calls remain partial.

Claim on combined for provider validation, recognition hints, API wait tracing and paired call recovery in services/api, services/voice and tests.

[Quota and voice verification](VOCURA_3_COOLDOWN.md) · Two waves and final recheck passed linked booking and move checks. Provider, navigation, history, moves and voice suites passed after fixes. Groq quota and slow farewell remain open.

Claim on combined for mixed speech routing, goodbye audio, provider quota, fixtures and regression evidence in services/voice, services/api and tests.

Combined · [Mixed speech, farewells and Groq quota](VOCURA_3_WINDOWED.md). Local WER 682 to 553 edits on the same 1,215 words. Final offline wave verified English and Hindi pairs. Mixed move matched the proposal but closure failed. 112 selected API tests per mode and 157 selected worker tests passed. Live volunteer and cloud-load evidence outstanding.

Combined claim for speech decoding, completed-visit closings, scheduling and latency checks in services/voice, services/api and tests.

[Local mixed recognition and completed visits](VOCURA_3_VOICE_RECHECK.md) · 544/1,215 edits, 44.77% WER on the reused sample. 206 API checks per mode and 175 worker tests passed. Across five development runs, 9/15 full booking and move pairs passed and 19/21 attempted closings passed. Timing spikes, mixed recognition and spontaneous human calls remain unresolved.

Combined claim for uncertain speech repair, isolated voice-worker startup, repeated appointment calls and paired recognition evidence in services/api, services/voice and tests.

[Speech repair and multilingual appointments](VOICE_REPAIR.md) · Partial. 210 checks per API mode and 176 voice checks passed. Last three-caller replay passed Hindi and Hinglish with one mixed confirmation rephrase. English failed before the subsequent API fix. No WER gain demonstrated. Tail latency and spontaneous calls remain open.

Combined claim for greeting latency, mixed endpoint replay and isolated Groq visit testing in services/api, services/voice and tests.

[Provider replay and conversation repairs](PROVIDER_REPLAY.md) · Partial, language and latency (05–07), booking, moving and safe handoff checks. 282 API checks per engine. All three concurrent pairs passed in both the Sarvam and offline trials. Matched public speech 202/1,215 edits on Saaras REST, local baseline 544/1,215. Provider throttling, spontaneous human booking calls and sustained load remain open.

Combined claim for Groq quota handling, conversation follow-ups, offline turn latency and sustained call validation in services/api, services/voice and tests.

[Conversation and quota load](DIALOGUE_LOAD.md) · Partial. 314 API tests per mode and 181 worker checks before the final Hindi location adjustment. Last cloud run closed 4/6. Offline pairs 2/3 and 1/3 in separate development runs. Spontaneous volunteer calls and reliable tail latency remain open.

Combined claim for pharmacy clarification, offline scheduling recovery, tests/browser and tests/evidence concurrent replays and API checks.

[Offline recovery](OFFLINE_RECOVERY.md) · Partial. Final 3/3 concurrent synthetic booking and rescheduling pairs, 9/12 across development runs. 1/3 improvised calls closed. 64 human clips tested separately. Final 102 focused API checks per engine and 28 voice checks passed. Live volunteer conversations and sustained latency still open.

Combined claim · services/api playback, services/voice bilingual recognition and delivery, tests/browser and tests/evidence. Investigating offline recovery after 476752e.

[Offline delivery and recognition](DIALOGUE_DELIVERY.md) · Partial. Final focused confirmation closed 3/3 with zero transfers. Four earlier two-wave runs closed 9/24 across development versions. 205 API checks per engine and 83 voice tests. No demonstrated offline WER reduction or live volunteer coverage.

Combined claim · 1f405ba sustained call failure replay, worker startup and speech timing, bilingual evaluation in services/voice and tests. Synthetic isolated hospital only.

[Sustained recovery](SUSTAINED_RECOVERY.md) · Partial. Initial 9/18, replay 15/18 including 12/15 historical cases, then focused 2/3 and 3/3. No single all-pass sustained run. Mixed WER 820/1939 (42.29%) on 24 reused clips. Paired median first audio regressed to 3.313 s. API 209 per mode, worker 84 passed. Live volunteer calls unverified.

V4 integration claim on vocura/4.0-integration from ae70bb8. Exotel and phone tests, web/identity and alerts, API/schema, Compose and ops. Plan and release criteria in V4.md. Existing incomplete evidence excluded.

4.0 local handoff · [Runbook and verification](V4.md). API rerun clean in both modes, 272 voice including one skip, 23 gateway and 51 selected phone checks, 83 hospital, restore and replacement races, packaged Chrome lab and real local LiveKit tone exchange. External acceptance pending. Existing user evidence left alone.
