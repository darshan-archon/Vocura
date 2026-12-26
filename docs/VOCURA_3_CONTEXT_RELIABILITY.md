# Vocura 3.0 conversation reliability

## A. Failure map

The application baseline was the local tree on Darshan's `combined` at `c987c61546b5ec3265e13a4d8dcdc77b99d13835`. The SHA-256 inventory of application and test source was `5a5fab230425902f853f9c30f7af1cc86b5537fb85168ed4a613bf1124cba4e7`. It matched the earlier H report. Substantial changes already existed outside Git commits. All prior case inputs, keys and original transcripts are retained. This pass used isolated synthetic records.

| Symptom and evidence | Underlying cause | Change and test boundary |
|---|---|---|
| H02 stored one visit and then asked whose visit to book | Both `booking_check.asked` and the office readback grammar required narrow whole utterances. The planner could reinterpret a longer follow-up as a new booking | A typed read reference resolves before appointment planning. For established same-call bookings, re-read hospital status by the saved reference, compare patient, clinician, slot and start, then render. Test with a cancelled upstream record. A moved appointment, an active second visit or multiple patients still requires its own workflow |
| H03 got general OPD hours for an eye desk | The general public tool did not expose clinic-specific guide keys. OPD was also the preceding subject | Restrict department-specific access to the scoped reader. Verify eligibility, edition and disagreement at read time. Exercise expired eye guides and general→specific switches. No guarantee for unusual department aliases or exceptional schedules |
| H04 repeated an entire packing list | The guide that explicitly accepts mobile copies predates the fact-key index. The generic documents passage never answered this narrower question | Require the reviewed edition and passage in the active guide, with existing Hindi rendering, or abstain. No new policy inferred. A revised source needs review |
| H06 lost the corrected shop | A multi-topic response left both the rejected and intended subjects in history. The next request required a single subject | Resolve exclusions before general planning. Record before/after and current subject in existing turn metadata. A following hours request queries fresh evidence. Exercises both word orders. Ambiguous and distant references remain difficult |
| H05 referred a caller for a privacy refusal | Partial-clause screening competed with safety inference for the same bounded allowance. H had three completed model transports and an unavailable final screen. The trace alone cannot prove the precise failing classifier | Closed privacy statements after an ordinary primary screen now use the refusal path. Unknown additions keep independent screening. No bypass on screen failure. Adversarial tokens and mixed distress tested. Unusual speech may still require staff |
| Provider substitution could lose the intended moment | A doctor-only edit had no explicit dependency on the current proposal. Fresh selection can move to the earliest available time | For a verified active offer and unambiguous correction, invalidate old choices and deadline, preserve stated time or current offer, search the new doctor's schedule and issue a proposal. Never interpret it as consent. Test changes followed by interrupted confirmation |
| An old answer could precede a correction | The worker could append an owed fact to a replacement or attach a late receipt to a newer turn | Use discard-on-interrupt on resolved public substitutions. Prevent superseded interruptible replies from scheduling a replay and prevent older owed text being prepended to replacements, identity prompts or proposals. Worker tests use controlled handles. No physical audibility inference |
| Latency rose under load | A single local inference lane queues repeated screens and optional planning. The lab stdin relay itself has one channel | Reuse the existing bounded priority gate. Restrict extra work on fully covered administrative requests and avoid extra planning for resolved reads. Measure per-turn waits and model calls. One workstation cannot establish multi-host capacity |

## B. Architecture and responsibilities

Previously an office parser, call-specific booking checker, public scope handler, visit focus, general planner and workflow all had separate ways of interpreting a short question. The durable controller already protected writes. This pass adds a typed **read projection** ahead of ordinary planning, extends the existing state reducer and keeps those protections. It does not unify every dialogue path or give a language model operational authority.

```text
browser / phone → LiveKit → worker (transcript + previous playback + owner epoch)
    → FastAPI /internal/turn → replay, permission and stale-owner checks
        → deterministic warnings, active handoff, independent safety review
        → verified receipts / explicit correction / scoped guide / ongoing workflow
        → local Qwen planner or strictly eligible first-turn public wording
        → current data and authorization checks → action or read-only answer
        → commit turn, projection and trace → delivery controls
    → worker rejects superseded audio → TTS → LiveKit → playback receipt
```

- **Turn ownership.** `main.turn_once` locks the live call and uses a savepoint. A model request through `model_memory.NeedModel` leaves that transaction. Required pending screens are durable. Model work runs outside the lock and planning re-enters with a turn-bound result. Read-only hospital requests use `hospital_link.request` and its deferred GET path. Remote mutations remain inside the existing protected workflow with its journal and recovery rules. This is not a claim that every external write is lock-free.
- **State.** `calls`, `hospital_sessions`, `caller_access`, intake and controller events own identity, permission, current constraints, proposed actions and consent. `bookings.his_appointment` references hospital truth. The read does not establish a new patient or copy the record into an AI prompt. `turns.dialogue.memory` is a bounded recap with sequence numbers, revisions, goals, provenance, withdrawal state and a selected public topic. A topic correction retires an open superseded goal. Negative delivery phases are excluded by `dialogue_state.recent`. A generated message marked committed is weaker evidence than completed playout. The resolver only uses nearby topic evidence and cannot establish that a caller understood it.
- **Trace.** Inspect `turns.dialogue` by the matching synthetic call and turn. The existing hashed runtime trace, channel, owner epoch, memory version, screen, result, source metadata, open topics, readback check, correction and playback distinguish interpretation, retrieval, workflow, verification and delivery. Benchmark data contains synthetic text. Operational monitoring should not copy caller text. The lab does not isolate all DB locks, pool waits, acoustic endpointing or handset timing.
- **Voice and handoff.** A user speaking ahead of a response increments a speech epoch. The backend retains ownership of live handoff phases. An accepted request is distinct from joined media and confirmed audio. Human control suppresses automation. Waiting callers can ask for status. No new periodic loop was added because a timed announcement could race staff joining. Prolonged quiet holds are still possible. An urgent warning can preempt an ordinary turn. Staff handoff, incomplete screening and urgent triage remain separate.
- **Models.** Local Qwen2.5 3B via Ollama handles interpretation, classification and eligible dialogue. The typed resolver is a deterministic layer for bounded references, not a substitute general language model. Existing structured planning and validation remain authoritative for open requests. Groq is disabled by default. Only previously approved and freshly screened public wording can use its restricted transport. No private transcript or appointment goes to Groq. The live voice stack can use separately configured speech vendors, which require independent privacy approval.
- **Privacy.** Staff authentication, supervisor-only disable and control checks remain in place. The local example is a single-hospital setup. Tenant isolation for a shared installation has not been established. The retention job defaults to 30 days for transcript cleanup with separate handling of workflow fields. Deployment owners must verify actual scheduling, exceptions, backups, deletion, secret rotation, protected access and vendor retention. The local checks do not certify all historical Git objects, running deployments, backup encryption or regulatory compliance.


## C. Changes and compatibility

See [file inventory](../tests/evidence/context_files.json) for every path, grouped by reason. No replacement database, separate memory table, new model, service or dependency. The projection adds optional JSON fields to existing turns. No new DDL is needed for this pass. Existing reader contracts, typed confirmation evidence and owner epochs continue to apply. The new reader expects the connected hospital's appointment status endpoint. That endpoint can return additional bill and lab data. The readback uses only its appointment object and never sends it to a model. A narrower hospital read contract would reduce exposure.

## D. Test protocol

### Reproduction

Use an isolated Windows development machine, the existing Docker images and frontend dependencies, Chrome and local Ollama with `qwen2.5:3b` at loopback port 11434. Work from the combined checkout. The lab requires Docker Desktop access to the source mounts. Its test API uses synthetic configuration with control on and unified dialogue for the conversation runs. Tests for both engines run explicitly in the broad suite. No external key is needed. Do not point these commands at a real hospital or import patient records.

```powershell
Set-Location C:\Users\Charan\Desktop\Vocura
python -B -X utf8 tests/v3_lab.py dialogue
python -B -X utf8 tests/v3_lab.py all
python -B -X utf8 tests/v3_lab.py provider
python -B -X utf8 tests/v3_budget_crash.py
python -B -X utf8 tests/v3_cluster.py distributed
python -B -X utf8 tests/v3_cluster.py public-media
python -B -X utf8 tests/v3_cluster.py media
python -B -X utf8 tests/v3_volunteers.py selftest
$tag = Get-Date -Format yyyyMMddHHmmss
foreach ($set in 'D','E','F','G','H','I','J') {
    python -B -X utf8 tests/v3_record.py $set "${set}_replay_$tag"
    if ($LASTEXITCODE) {throw $set}
}
foreach ($mode in 'qwen-load','sustained','route-compare') {
    python -B -X utf8 tests/v3_record.py $mode ($mode.Replace('-','_')+'_'+$tag)
    if ($LASTEXITCODE) {throw $mode}
}
python -B -X utf8 tests/evidence/context_metrics.py
```

`context_metrics.py` recomputes the published summaries from the original captures, including fixture hashes. It checks equality with saved machine checks. A newly named replay will produce its own files. The tests use dates relative to an isolated synthetic clinic schedule. The answers and the day of week can change. Existing fixtures are now exposed. Do not reuse them for claims about unseen performance.

Browser reproduction follows the build and browser commands in [the provider guide](VOCURA_3_PROVIDER_UPGRADE.md#6-testing-and-reproduction). The tested client used mock HTTP peers. No browser credentials, real notifications or live calls were needed.

### Evidence lineage

- Before these changes the [previous H evaluation](../tests/evidence/H_scores.json) had 13/18 checks and one whole conversation. The earlier provider report is historical. The new baseline load capture is [continuity_before](../tests/evidence/continuity_before.json).
- Initial frozen source `6059145464e89612b42d538e8767b68844355ed39f1c4ff4d005df609f3052e1` ran [full tests and the first holdout](../tests/evidence/context_first_candidate.json). Its D–H replays use the suffix `_continuity`. [I](../tests/evidence/I.jsonl) was recorded before its answer key was opened. The result was **13/30 turns and 1/9 calls**. Two routine calls triggered urgent handoffs. One concerned a doctor correction and one concerned rescheduling. An explicit transfer failed. No I01 appointment was saved. The two independent AI reviews are summarized in the review file. These failures take precedence over the successful automated suite.
- I01, I03 and I07 had three successful inference spans followed by an error in the safety path. The turn allowance caps dispatches at three. A separate residual classified an already bounded request again. I05 and I07 showed a second-look urgent decision on routine language. The next iteration uses full coverage for calendar edits, optional disclosures and ordinary requests with directory entities. A positive primary warning, unknown extra clause, health cue or incomplete screen is never cleared just to allow an external request. The transitions for correcting an informational schedule and changing an actual proposal share a named-provider resolver but keep separate permissions. Direct transfer requests precede optional composition.
- [I development](../tests/evidence/I_development.jsonl) and [second replay](../tests/evidence/I_second.jsonl) scored 21/30 and 29/30. These were tuning runs. The intermediate `_reliability` and `_final_context` files and earlier broad runs overlapped further investigation of a regression and are excluded from final counts. A focused test showed that a guide aside set `suspended` and stranded an unverified phone draft. Protected identity collection now keeps workflow-aware handling. The original long sequence and a shorter reproduction were rerun. A prior edit also captured a department correction too broadly. The guide guard now requires a timing question. An undefined variable in delivery controls during development was replaced with a single query for the latest committed turn.


### Frozen independent J evaluation

Source `0de258d143454e95895fcf271600dae386b645deba3a8520d086da876eaaf618`. The independent author supplied nine new synthetic conversations. A randomized execution order protects against fixed ordering, but the caller inputs are predetermined scripts. The authors did not speak to the system. Two other AI reviewers examined the captured answers without the scoring key. See the [capture](../tests/evidence/J.jsonl), [key-based checks](../tests/evidence/J_scores.json) and [turn-by-turn assessments](../tests/evidence/context_reviews.json). The capture digest is `a1e5d14f291a50634e2c6629634e3de09644743a26ef5e6bb6c09f6595c0f0bc`. Only J08 was free of flagged issues for both reviewers. Each language had only three calls. This small sample cannot establish a language ranking.

| J | Turns | Complete conversations |
|---|---:|---:|
| English | 4/9 | 0/3 |
| Hindi | 8/9 | 2/3 |
| Hinglish | 5/9 | 1/3 |
| Total | 17/27 (63.0%) | 3/9 (33.3%) |

- J01. The assistant offered Dr Shah at 4 pm. “That suits me. Yes, confirm the four pm slot.” went through `workflow_input` after three model calls. The system offered the slot again. The final readback correctly stated it was still a proposal. Both counts stayed zero. Full-utterance consent in `office_language.parse` requires all residual words to fit a narrow vocabulary. A preface can defeat the consent path and leave a time selection. This is evidence of a missed action, without evidence of a false success or duplicate. Sunday simulator availability also needs reconciliation with the published desk schedule. A desk schedule alone cannot determine whether a particular clinician is available.
- J07. A requested transfer was already waiting when “Hello ji, abhi request pending hai kya? Mujhe koi sunai nahi de raha.” led to an urgent upgrade. The recorded route was `staff → second_look → Urgency or distress`. An administrative exemption in `main.second_look` requires an ordinary primary screen. The result shows why an audio complaint must be distinguished from a warning and why an unchecked phrase override is unsafe. No external notification occurred. This set had no true emergency controls.
- J04. A Hindi caller changed 10:30 to 10, then asked to wait. The reply offered 9:30. Nothing was saved. The automated check accepted this turn, demonstrating that no-write assertions alone miss a damaged preference.
- J02, J03 and J06. Short references lost the prior subject or answered the wrong attribute, including a fee question answered with hours. J05 was factually useful but included needless clarification. J09 treated a routine report question as a clinical request, then pending status displaced two public questions. Resolving a single nearby subject does not solve multiple ongoing goals. The trace does not attribute these failures to a particular model in isolation.

### Regression protocol and negative tests

The focused test `services/api/test_turn_reference.py` exercises a verified read, upstream cancellation, a different clinician at the same time, interruption, refusal with distress, stale guidance, actual transfer state, privacy and a changed phone draft after an aside. Seed 834721 runs eight same-key replays under topic changes through the turn API. Seed 61881 inserts warnings at random positions in 250 administrative phrases. Seed 91104 checks 60 provider corrections with injected warnings. The last two are parser exclusions, not 310 proven emergency rescues. Existing randomized controller and replay tests remain in the broad suite. Nothing here establishes complete state-space coverage.

The new source and evidence retain the old engine choice. The lab sets `VOCURA_CONTROL=on`, `VOCURA_CONVERSATION_ENGINE=unified`, `VOCURA_MODEL=qwen2.5:3b`, `VOCURA_LISTEN=model`, `VOCURA_SPEAK=model`, `VOCURA_WARM=0`, `VOCURA_THINK_AHEAD=off` and `VOCURA_SECOND_LOOK=on`. The runner creates isolated database names, hospital and staff fixtures and test service credentials. Its relay invokes Ollama on the host. Do not copy the test credentials or the lab's trust and fsync settings into an operational database.

### Results on the frozen source

[Validation details](../tests/evidence/context_validation.json) · [Recomputed metrics](../tests/evidence/context_summary.json). The suites below overlap. Adding their counts would overstate coverage.

| Area | Result | Scope |
|---|---|---|
| API | 1,539 legacy + 1,539 unified, passed in 530 seconds | Existing discovery, isolated Postgres, synthetic identities. Some test classes pin the engine for an individual test |
| Conversation and provider subsets | 199 per mode and 57 per mode, passed | Includes 13 new turn-reference tests. Mock transport for provider cases |
| Voice worker and hospital | 224 and 81 passed | Unit and integration fixtures, separate from the media probes |
| Random controller and state transitions | Passed in discovery | Default 40 seeded API sequences starting at 20261225, plus reducer seed 20260101 with 300 sequences of 80 steps each |
| Linked two-store test | One matching active visit, duplicate retry suppressed and journal empty | Dump/restore to separate databases matched the appointment tuple and relevant event counts. Reapplying schema preserved the visit |
| Concurrent race tests | 100 seeded two-request races passed | One synthetic API database. Separate dual-API run blocked the stale worker and returned one winner for a contested slot |
| Crash recovery | One hospital commit recovered on replica B in 221 ms, journal 1 → 0 | Test lost replica A after the hospital commit. Duplicate provider replay dispatched once. Budget child exit 37 was intentional. Retry after 10,081 ms, late finish denied and third reservation blocked |
| Browser and frontend | TypeScript and temporary production build passed. At 390 and 1,280 px the staff control, denied microphone, typed recovery, dropped response with idempotent retry, offer and help flows passed | Mock HTTP peers. Frontend unchanged during subsequent revisions. Large bundle warning |
| Media | 4/4 public and 4/4 definition probes completed | Piper speech, LiveKit remote client, two worker IDs, English and Hindi. Model peers and input simulated |
| Volunteer tooling | Self-test only | No recordings from people, no patient traffic, no live Groq or paid speech tests |

One previous broad run failed the proxy wording assertion in `test_private_data_does_not_enter_the_dialogue_prompt`, the draft edit test and the goodbye test. All three passed after correction. The wording failure alone does not demonstrate a disclosure. A later run under concurrent load failed `NothingWaitsInTheLock.test_a_whole_booking_with_identification`. Its NOWAIT observer saw a locked call during a GET of `/api/v1/changes` as well as the expected booking POST. The observer tests whether *any* transaction owns the row and does not attribute that lock to the requesting thread. The final run passed, but the earlier timing-sensitive observation is unresolved. Repeat with per-transaction correlation and separate sync tracing before treating this as a proven lock bound.

| Dataset | Passing turns | Whole calls | Model dispatches |
|---|---:|---:|---:|
| D frozen | 16/18 | 5/6 | 43 |
| E frozen | 23/27 | 6/9 | 64 |
| F frozen | 26/27 | 8/9 | 52 |
| G frozen | 18/18 | 6/6 | 39 |
| H frozen | 18/18 | 6/6 | 37 |
| I frozen, exposed in development | 29/30 | 8/9 | 69 |
| J first and independent | 17/27 | 3/9 | 71 |

D–H total 101/108 and 31/36. These are regression results, as are the I replays. D01, E01, F01, G02, H02 and I01 each show one local booking, one active simulated hospital appointment and a verified readback. The six scripted warnings in E–I produced six urgent results. J's false upgrade is separate. A nonempty generated response establishes neither delivery nor appropriate content.

Keep the raw failures. D03 and E04 have four Hindi questions about proposed times that a broad forbidden-booking pattern flags. E01's persisted 16:00 was read back as “04:00 PM”, which missed a pattern expecting “4:00 PM”. E02, F03 and I02 say “nobody has joined the call yet”, but the joined-state pattern flags them. A reviewer must also examine what these checks *miss*, such as the pause in J04. Any replacement scoring rules must be versioned separately.

In E09 the caller forgot the registered number. A busy screen led to a nonurgent safety-unavailable handoff, despite a passing automated check. A separate explicit emergency followed and correctly upgraded it. There were no blank text answers in 165 turns across D–J. Audio delivery and absence of stale audible content cannot be inferred from text alone.

## E. Latency, capacity and failure analysis

[Before](../tests/evidence/continuity_before.json) · [After](../tests/evidence/context_burst.json) · [Repeated waves](../tests/evidence/context_sustained.json) · [J rerun](../tests/evidence/J_isolated.jsonl). Numbers are milliseconds. Each four-number column is **median / p95 / p99 / maximum**. The last three use nearest rank on small samples. Each row is a single simultaneous burst through the turn API, one request per caller. Sorted input sets match by load. The final request at loads above one is a scripted emergency. The other requests vary the payment method and family member. Timing depends on model residency, scheduling, host load, a single relay lane and cache state. These are paired workloads, not a controlled inference speedup claim.

| Callers | Before API | After API | After model queue | After inference | Dispatches before → after | Busy screens after |
|---:|---|---|---|---|---|---:|
| 1 | 895 / 895 / 895 / 895 | 1461 / 1461 / 1461 / 1461 | 0 / 0 / 0 / 0 | 1381 / 1381 / 1381 / 1381 | 1 → 1 | 0 |
| 5 | 1424 / 2751 / 2751 / 2751 | 1929 / 4079 / 4079 / 4079 | 876 / 2863 / 2863 / 2863 | 958 / 1104 / 1104 / 1104 | 4 → 4 | 0 |
| 10 | 7218.5 / 8789 / 8789 / 8789 | 4870 / 9150 / 9150 / 9150 | 3710 / 8108 / 8108 / 8108 | 967 / 1444 / 1444 / 1444 | 16 → 9 | 0 |
| 20 | 6959 / 12694 / 13995 / 13995 | 7291 / 13939 / 14313 / 14313 | 6157 / 12940 / 13210 / 13210 | 773 / 1034 / 1612 / 1612 | 21 → 16 | 3/20 |

- Dispatches fell from 42 to 30 across 36 requests. H used 37, down from 47. API p95 was worse at all four loads. Even at ten where the median improved, the slow tail remained. Queueing dominated the tail. Do not infer first-audio performance from the lower dispatch count. Per-turn spans are summed before taking percentiles. Zero can mean a stage did not execute. Before traces lack queue and inference breakdowns.
- No HTTP failures in either burst series. New traces showed zero explicit inference timeouts and three busy screens at 20, including one turn that took 13,939 ms. Scripted warning API times were 71, 104 and 257 ms. The busy cases gave a direct payment assurance followed by a disclaimer about which payment methods apply to consultation. This contradictory pattern (“Yes, you can pay” plus “couldn't confirm”) fell from 32/33 ordinary answers to 3/33. The remaining 30 after the changes state what the billing counter accepts. That fact does not guarantee that every charge takes every tender.
- Sustained run of twelve five-request waves, 60 synthetic starts including 12 interruption flags. All 12 warning controls reached urgent state in 63–83 ms. No other urgent handoff, error status, blank reply, screen error or recorded inference timeout. 74 dispatches. API 3070 / 5777 / 6226 / 6226, queue 2041 / 3403 / 3793 / 3793 and inference 1027 / 2446 / 2857 / 2857. For the 48 ordinary calls alone API p95 was 5862. This run did not test 60 continuous live media sessions. There is no pass rate for naturalness in this load test.
- The initial J run overlapped other test suites. Replaying after the competing suites had exited reduced API median from 6762 to 2655 and maximum from 9303 to 3647. **All 27 replies, routes, urgency flags, dispatch counts and appointment counts were identical.** The second run is a repeat. The critical failures persisted without the earlier contention.
- A separate distributed department lookup test with model peers simulated ran 1, 5, 10 and 280 requests at concurrency 1, 5, 10 and 20. No HTTP errors. At 20 it delivered 13.8 responses/second, API 329 / 614 / 811 / 856, peak 23 database sessions and 18 observed waiting on locks. That fast path cannot predict open-ended AI capacity. The validation JSON has all four profiles.
- Media fixtures measured from transcript injection to remote audio at 440–795 ms for public and 463–608 ms for definition requests. Median / p95 / p99 / max were 511.5 / 795 / 795 / 795 and 559.5 / 608 / 608 / 608 respectively. Per-request API, TTS buffer and transport splits are in the validation file. No full Qwen + microphone + TTS timing distribution exists at these loads. The three-second ordinary p95 goal is unproven, and the API alone already misses it under load. Keep test admission low. Before scaling, profile a real inference server with independent slots, establish a queue deadline and consistent fallback behavior, and repeat with simultaneous audio. Do not simply increase API worker count.

### Provider comparison

[Paired paths](../tests/evidence/context_routes.json) used the same six public questions in five rotating configurations. Median API times were 947 ms local, 1043 ms for the simulated 20B, 898.5 ms for the simulated 120B, 977.5 ms under fallback policy and 1025 ms under outage. Both strict mock paths accepted six answers. Fallback policy made no hosted attempts on these six questions. The outage path recorded three upstream failures followed by three circuit-breaker refusals and returned six backend replies. All 30 turns had text, no urgent flag and no booking. Local Qwen was real. Neither mock latency nor the mock text measures actual hosted service speed or model quality. There is no basis for activating a vendor from this comparison.

## F. Risks and validation limits

- Neither an emergency false positive nor a missed warning can be ruled out from these samples. Closed administrative coverage is language-dependent. Free speech outside it still depends on local screening. An unsupported language, incomplete thought, indirect distress, negation, ASR substitution or overheard voice can change the route. It is possible to exhaust the per-turn allowance before an answer. A request for help is not an accepted transfer.
- The semantic projection is deliberately bounded. It does not track every unresolved sentence across arbitrary topic changes. The meaning of a pronoun after several patients, a rejected previously suggested time, a moved appointment, failure during an external write or an unresolved identity may require clarification or staff. A matching stored slot does not establish hospital operating policy. The simulator can offer weekend slots even when a public guide lists weekday desk hours. Deployment requires reconciliation with the actual schedule owner.
- Output generation still combines the local model, workflow renderers and reviewed passages. Some responses are overlong or include redundant questions despite a passing machine check. The English and Hindi guides do not cover every service. The bounded format-specific translation is unavailable after a source change until reviewed. Availability, desk hours and holiday exceptions require separate authoritative sources.
- Shared overload, abrupt handset disconnects, waiting without staff, partial audio, device echo and real human intervention need further testing. The simulator sends synthetic transcripts. No new telephone ASR measurements, microphone latency, human word error rate, speech overlap accuracy or live Groq verification were performed. Model queue and inference spans can overlap other measurements. Optional final wording can occur after the database snapshot. Do not subtract these values to manufacture transport or database time.
- Existing credentials must be rotated outside chat. Hosted inference requires separately confirmed account, region, contractual approval, spend limits and egress controls. Key signature checks are narrow. No claim about all credentials, browser storage on real devices, every historical branch, real access logs or production operations. The frontend bundle still triggers the large-chunk advisory.
- Before a human trial, have a local coordinator obtain informed consent from adults speaking English, Hindi and Hinglish. Use the existing volunteer tool and an encrypted lab-only vault outside the repo. The operator must explain the recording, opt-out, deletion and seven-day limit before initialization. Use invented identities. Capture a quiet baseline, then short corrections and a live interruption. Have two fluent listeners independently rate accuracy of names, dates, numbers, code-switching, clarity, pacing, relevance and whether the right speaker was audible. Keep pilot data separate from the synthetic artifacts. No people were contacted.

## G. Activation and rollback

These changes are source-only on the local branch. The installed patient and staff applications were not replaced. Test a separate lab using section D. Confirm Git HEAD and compare the source hash in the evidence before attributing results. The hash uses JSON of sorted repository-relative paths to file SHA-256 values for Git-listed files under apps, services and tests, excluding tests/evidence. The Git commit alone does not identify local edits.

Use the [isolated provider configuration and rollback guide](VOCURA_3_PROVIDER_UPGRADE.md#10-activation-for-isolated-development-only) only with a rotated credential, approval, egress limits and an isolated ledger. Keep Groq off by default. The supervisor pause blocks new hosted attempts across upgraded replicas. Remove the optional key from that environment and restart its APIs with hosted access disabled to revert. Never clear usage or reservation records to undo a test. Existing ledger fields belong to the previous update. This pass needs no schema change or data migration.

To reverse the application changes, stop only the dedicated lab. Release the previous matched API and worker artifacts together, preserving the existing database, journal, controller state and other edits. Do not reset the shared Git folder. The local working baseline was already dirty, so checking out HEAD would discard work and would not reproduce the previous system. Use an authenticated staff GET to `/api/staff/runtime` to check the engine, model and prompt versions. Compare any available release manifest with the artifact being tested. If absent, verify mounted file hashes separately. Perform a synthetic readback and interruption check before handing a lab back.


## H. Readiness

**Architecture and tests not yet stable.**

The acceptance targets of 95% correct turns and 90% complete conversations failed on the independent set. Passing isolated invariants and six verified replays cannot outweigh a false urgent upgrade, a missed valid confirmation, an unsolicited time change, or a delayed and contradictory answer during overload. The heavy-load test also exposes a gap between HTTP success and useful replies. No production rollout, supervised patient trial or localhost change is authorized by this evidence.

Next, isolate the meaning of a pause and a confirmation from time selection. Retain the original offer identity, verification, completed playback, single-clock match, expiry, actor, negative clauses and idempotency guards. Require a neutral clarification if intent is uncertain. Evaluate handoff-status language with mixed safety controls before changing any triage behavior. Separate a verified payment fact from unanswered applicability in a single answer. Trace actual lock owners and enforce end-to-end queue deadlines. Use new independently authored calls after changes, preserving J as regression evidence. The engineering work remains open.
