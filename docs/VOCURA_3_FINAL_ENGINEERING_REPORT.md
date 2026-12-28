# Vocura 3.0 engineering handoff

**NO-GO for hospital deployment, real patients or an unattended public demonstration.** Conditional go for isolated, supervised synthetic evaluation with a known operator, no real delivery channels and a manual stop. The final API can preserve an appointment across a process failure in the tested case. In an unseen Hindi conversation it also escalated a routine confirmation as urgent. In a mixed-language conversation it lost the revised doctor/time in the readback. Either defect matters more than the automated test count.

## Scope and provenance

**PROVEN locally.** Darshan's Vocura, branch `combined`, HEAD `c987c61546b5ec3265e13a4d8dcdc77b99d13835` plus existing uncommitted work. The baseline had 73 status entries. A local pre-change backup, diff and hashes were taken. This pass does not commit, push, change branches, modify Compose, migrate deployed data or upgrade localhost. The installed web stack still predates this candidate. Docker CLI inspected image and model metadata and created test resources only. Local inference used the existing Ollama endpoint. Shared hardware can experience load.

[Baseline](../tests/evidence/baseline.json) · [Environment](../tests/evidence/environment.json) · [Application candidate](../tests/evidence/candidate.json) · [Final revision and files](../tests/evidence/version.json) · [Regression](../tests/evidence/final_regression.json).

For reproducibility, source SHA-256 is over the Python default JSON encoding of the sorted relative-path to raw-file-SHA-256 map of tracked plus nonignored untracked files in services, apps and tests, excluding tests/evidence. Documentation, generated evidence, secret configuration, host model files and ignored dependency trees are outside this hash. Use the version manifest to distinguish the earlier benchmark snapshot from the final test fixtures. The base Git revision alone cannot restore any dirty candidate. The historical evaluation index, early simulation reports and older standalone provider success are separate evidence.

## What changed and why

**PROVEN in local code and targeted regressions.**

- **Highest impact fix.** A successful run with one API killed after hospital acceptance initially concealed a second failure. Restarting the hospital simulator before replay left the surviving replica unable to send a request. It declared “nothing is booked” while the hospital had one booking and it discarded the recovery journal. `main.turn_once` now transfers an abandoned booking's key and receipt terms to a durable unknown event under the call lock through `booking_check.recover_interrupted_booking`, commits that transition, and checks live state again. Reconciliation precedes another confirmation. The change keeps evidence through new urgent turns and separates a prior unknown result from a new attempt that never left. In the repaired restart trial the same-key retry returned the original confirmation. With an injected open breaker the reply acknowledged uncertainty, a staff request existed, and `settle_open` after simulated idle time resolved one matching appointment. These were individual failure injections. [Original failure and reruns](../tests/evidence/recovery.json).

- `services/api/public_route.py`, `patient_scope.py` and `main.py`. Fresh screening of optional public turns cannot borrow a cached ordinary classification or another call's in-flight result. Scope rechecked before, during and after external work. Duplicate requests allow a bounded wait for the original dispatch outside the planning transaction. Closed callers, stale owners and newer urgent context can suppress a late answer.
- `services/api/provider_budget.py`, `schema.sql` and `restricted_groq.py`. Added persistent shared reservations and breaker state across API processes. New tables `groq_control` and `groq_attempts` are additive in the lab. Configuration mismatch or unavailable funds deny dispatch. No refunds of unknown expenditure. Operator diagnostics distinguish local from shared counts. [Provider contract, budgets, privacy and live gate](VOCURA_3_GROQ_E2E.md).
- `day_wait.take_off` and `move`. Lock the plan before cancellation and reconcile the original operation. Preserve pending actions on an unknown result or missing target. Check patient, original slot and terms and retain the confirmed move even when removal conflicts. A persistently unknown outcome needs an owner. Never promise a cancelled waitlist change based on a missing receipt.
- `booking_check`, `desk`, `desk_dialogue`, `hospital_desk`, `visit_focus` and `orchestrator`. Keep an unambiguous matching doctor, distinguish public directory corrections from private record conflicts, support pausing during verification, improve verified readback, distinguish coverage questions from patient bill lookup and handle narrowly scoped Romanized scheduling input. These changes do not eliminate corrections lost on later turns.
- `main.rings` and `triage.assign` acknowledge the first upgrade of an existing staff request to urgent even if a prior caution mentioned emergency services. Debounce repeats. `services/voice/worker.py` keeps one hearing-loss notification task per revision with increasing retry delays while applicable. Recovery or shutdown invalidates obsolete work. A worker can only report an observed media state.
- `retention.sweep` clears the previous phone and partial birth date with other temporary fields after the two-hour threshold, including unresolved callback cases. The current callback number follows the existing separate day-long exception. Sweep scheduling adds delay.
- Test infrastructure exercises real API, PostgreSQL and local media paths. Corrected the stale restart fixture to preserve the prior presentation receipt. An erase request no longer requires recording consent still to be active. Extended patient microphone-denial coverage. No new public app dependency, schema reset, frontend redesign, production hospital adapter change or speech model replacement.

## Architecture after implementation

A web or configured phone session carries audio over LiveKit. A voice worker claims a server epoch, receives final speech or typed input and submits a stable call and turn ID. FastAPI screens safety independently of ordinary conversation. Urgent requests can preempt planning. Staff requests, queue availability, staff acceptance, confirmed communication and follow-up are distinct. A queue row cannot prove that someone answered.

Qwen2.5 3B remains the primary local model. The backend combines its proposals with approved knowledge, context, identity and consent checks. The optional external path is disabled and exceptionally narrow. It can return an approved public definition or abstain. It cannot see patient context or invoke hospital tools. Operational actions still use the hospital service, stable keys and the local journal. Reconcile uncertain outcomes before repeating or asserting success. Playback receipts attach to specific responses and worker ownership. An interrupted or stale offer cannot establish valid presentation. The hospital record remains authoritative.

## Independent evaluation

**SYNTHETICALLY EVALUATED.** Separate case generation, held-out key, raw output and scoring. Two independent AI reviews of B, C and D, plus read-only review of controls. Reviewed machine flags against transcripts and state. Some Hindi questions were incorrectly flagged as claims by the scorer. One purportedly passing handoff left the status question unanswered. No compensated scoring or undeclared tuning. Before the combined restart test, fresh C had 11/18 turns and 3/6 complete machine passes with actual local Qwen. English 6/6 turns, Hindi 3/6 and mixed 2/6. After repair a new independent set D on the frozen final source passed only 9/18 turns and 2/6 complete scenarios. English 4/6, Hindi 2/6, mixed 3/6. Median API time 2213.5 ms, p95 4814 ms. All 52 local model calls returned without recorded inference errors. Three API replies were empty. The system repeatedly suggested 9:30 to a caller requesting 10:30. It flagged two nonurgent conversations as urgent and left a caller's staff-status question unanswered. No wrong appointment was written in either booking case. Two independent AI reviewers agreed on 56/63 jointly scored dimensions. C and D are different inputs. Do not infer a trend. See [blind results, failures and exposed reruns](VOCURA_3_BLIND_EVALUATION.md). The separate 68-input screen experiment rejected three alternatives. A reduction in false alerts that also drops urgent examples is unacceptable.

**MOCK-TESTED.** Four English/Hindi definition turns made it from the worker to the real API, simulated provider, local Piper and a second LiveKit participant. Median transcript-callback to signal 984.5 ms, maximum 1076 ms on four final turns. The earlier run had a median of 1291.5 ms on four turns. No external requests. Real authentication and live voice integration were blocked by missing fresh authorization and credential gates. Human speech and human review were not run. See [voice, consent and component results](VOCURA_3_VOICE_EVALUATION.md). Physical speech-end to audible reply remains unknown.

**SYNTHETICALLY EVALUATED.** [Replica and load tests](VOCURA_3_DISTRIBUTED_RELIABILITY.md) used two API processes, two worker probes, synthetic hospital HTTP and separate DBs on one server. A real lab API kill after acceptance and same-key retry recovered one matching appointment and no outstanding write. The final 276-turn HTTP load sequence produced zero failed turns by the limited nonempty, nonurgent criterion. At 20 clients, 260 turns in 21.55 s, p95 525 ms and peak 19 sessions waiting on locks. An earlier separate 36-turn local model test included three immediate warnings. All three reached the urgent queue. No evidence of actual staff response or a sustained full-duplex voice capacity limit.


## Regression evidence

**PROVEN in the stated local test environments.** Use `tests/evidence/final_regression.json` for before, failed, intermediate and final runs. The [frozen revision](../tests/evidence/version.json) covers 1073 source and test files. Its SHA-256 is `ea6354ca9c39a63c04121061c9ffde84e3099c7f022ccdfc143bd2ebcd0ed9eb`. There is no release commit.

| Profile | Initial dirty snapshot, reproduced | Final frozen source |
|---|---|---|
| Default legacy API | 1472 passed | 1491 passed |
| Default unified API | 1472 passed | 1491 passed |
| Voice worker | 222 passed in 8.306 s | 223 passed in 7.670 s |
| Hospital | 81 passed in 43.781 s | 81 passed in 40.680 s |
| Linked booking and replay | Matching active appointment and no outstanding write | Matching appointment, duplicate retry deduplicated, zero outstanding writes |
| Paired restore | Tuple, counts and schema replay passed | Paired synthetic copy verified and startup schema replayed |
| Concurrent scheduling | One test, 100 schedules in 20.444 s | One test, 100 schedules in 15.447 s |

The API suites ran with eight jobs in 420 seconds initially and 524 seconds in the final run. These are full test runner wall times with different host conditions and test counts. No assertion about production request latency follows. Warnings during deliberately simulated audio failures were expected. The FastAPI TestClient still reports a dependency deprecation.

**Overlapping checks.** The final provider subset passed 44 per engine in 38 seconds with four jobs, including an anonymous staff diagnostic denial and authenticated budget visibility. Conversation subset passed 436 per engine in 203 seconds. The recovery subset passed 150 per engine after the journal fix. The two-process checks passed six of six, including one leader replacement at 0.78 s, a three-line limit with three immediate and five queued admissions and one urgent response during model unavailability in 100 ms. Eight separate restart cases passed. No summing across modes. The smoke, restore and race commands overlap the default gate.

**MOCK-TESTED browser flows.** Assistance at 390 px Hindi and 1280 px English covered a dropped response, idempotent retry, urgent help and staff status projection. The separate permission-denied flow recovered by typing at both sizes. The compiled staff client at 390 and 1280 px handled failed then accepted test sign-in with no uncaught page errors or horizontal document overflow. Requests and room access were simulated. No real staff login, working microphone, patient-site deployment or two-way takeover claim. TypeScript passed without emission. Vite built in 4.64 s to temporary storage. The main bundle triggered a size warning at 941.17 kB, 266.39 kB compressed. Client source did not change after these tests.

### Failures and reruns retained

- The first budget tests had an error and a failure per engine before fixture schema selection and SQL array typing were corrected. Named doctor plus time and department also failed in both modes before the preference repair. The restart fixture had omitted the prior presentation receipt. See the regression JSON for other harness failures, including simulated device limits, media mounts, duplicate dispatch and withdrawal.
- A later broad run executed 1488 per engine but one unified registry setup failed in 546 seconds of API tests. It stopped before the downstream suites. A rerun passed before repair, showing intermittency. The test truncated parent then child while the mail worker reads the child then parent. A two-session probe reproduced the lock order, without identifying the other original backend from a trace. Replacing table-exclusive truncation with child-first deletion in the private test fixture completed three controlled trials and both five-test registry groups. An earlier probe erroneously omitted Docker stdin and was discarded. The corrected probe uses an explicit command.
- A passing intermediate gate did not expose the joint API and simulator restart failure. The added recovery scenario, failure transcript and resulting change are documented above. A second replay forces the surviving API's breaker to remain open. Artificially aging the fixture's last activity proves the reconciliation function only. The real background interval, remote SMS and acknowledgement were not exercised.
- The first budget crash report failed to encode a database Decimal. Reran with FastAPI serialization. After one real process exit and natural lease expiration the next reservation succeeded in 10126 ms. A late finish was refused. The remaining cap blocked another attempt. These are lab amounts, no external consumption.

## Final local-model load check

**SYNTHETICALLY EVALUATED.** On the final code two 36-turn Qwen replays each produced 36 nonempty responses. At ten concurrent inputs the API p95 was 14694 ms during parallel regression work and 5516 ms after those suites finished. Each of those stages had ten turns, seven model requests and one scripted warning. Warning API responses took 175 ms and 105 ms respectively. Each repeat had three warnings in total. All six reached a queue. No live staff or end-device timing. The payment response could both assert and qualify card acceptance. Shared prompts, warmup and load confound the comparison. [All stages and raw traces](VOCURA_3_DISTRIBUTED_RELIABILITY.md#local-qwen-on-the-frozen-source).

## File inventory

This pass changed or added 40 source and test files relative to the already dirty working tree. See [per-file hashes](../tests/evidence/version.json). Earlier unrelated modifications are still present. Do not stage the whole working tree by default.

`services/api/booking_check.py`, `services/api/check_restart.py`, `services/api/day_wait.py`, `services/api/desk.py`, `services/api/desk_dialogue.py`, `services/api/hospital_desk.py`, `services/api/main.py`, `services/api/orchestrator.py`, `services/api/patient_scope.py`, `services/api/provider_budget.py`, `services/api/public_route.py`, `services/api/restricted_groq.py`, `services/api/retention.py`, `services/api/schema.sql`, `services/api/test_booking_check.py`, `services/api/test_callbacks.py`, `services/api/test_control.py`, `services/api/test_day_wait.py`, `services/api/test_hardening.py`, `services/api/test_provider_budget.py`, `services/api/test_registry.py`, `services/api/test_visit_focus.py`, `services/api/triage.py`, `services/api/visit_focus.py`, `services/voice/test_owed_answer.py`, `services/voice/worker.py`, `tests/browser/v3-denial.mjs`, `tests/v3_blind.py`, `tests/v3_budget_crash.py`, `tests/v3_cluster.py`, `tests/v3_cross.py`, `tests/v3_hindi_screen.py`, `tests/v3_lab.py`, `tests/v3_local_conversations.py`, `tests/v3_media.py`, `tests/v3_registry_lock.py`, `tests/v3_replica.py`, `tests/v3_score.py`, `tests/v3_volunteers.py`, `tests/v3_worker_probe.py`.

Reports and handoffs are under `docs/`, listed in `version.json`. Structured results, serialized synthetic turns, distinct author keys, reviewer scores and manifests are under `tests/evidence/`. The candidate is for offline engineering review. Use fresh undisclosed material for any future generalization claim.

## Timings before and after

**SYNTHETICALLY EVALUATED.** One replay per set and revision of the same developer inputs via TestClient with real local Qwen, synthetic linked hospital fixture, unified engine, fresh lab per command. Public pair has four provider-disabled and four mock-provider turns per run. Times are median / nearest-rank p95 in ms per API turn. No microphone or playback. A request is an inference invocation. A turn may involve more than one.

| Set | Turns per run | Local requests per run | Baseline | Candidate |
|---|---:|---:|---:|---:|
| natural | 23 | 45 | 1645 / 3263 | 1191 / 2899 |
| detours | 22 | 27 | 1113.5 / 1955 | 918.5 / 1745 |
| local-qwen | 16 | 27 | 1335 / 2385 | 1044.5 / 2144 |
| public-pair | 8 | 20 | 2110.5 / 3220 | 1544.5 / 2325 |

No local inference errors or empty replies recorded in these four sets on either revision. No reduction in request counts. All 69 input texts, reply texts, urgent flags, workflow labels and booked counts matched the baseline. That is useful regression evidence, and gives no indication of better naturalness on those inputs. The earlier intermediate public-pair run was slower at 2940.5 / 4119 ms on eight turns. Differences in warmth and concurrent desktop work, including overlap near the intermediate public pair, prevent an attribution to code. Latency and response quality are separate. Do not cite a generalized speedup or independently measured ASR improvement. See [timing summary](../tests/evidence/final_timings.json), [baseline turns](../tests/evidence/baseline.jsonl) and [candidate turns](../tests/evidence/final.jsonl).

## Security and privacy disposition

- **MOCK-TESTED.** The serialized HTTPX request was compared byte-for-byte for a public definition. Only canonical constants, instruction, schema and provider options are in the body. No caller data is passed to the payload builder. A credential belongs only in transport authentication. Clinical, contextual, private and unread-screen turns must stay local. [Detailed boundaries](VOCURA_3_GROQ_E2E.md). No actual external packet capture or live provider validation. Shared ceilings cover API processes on one DB. They cannot police another DB, isolated account use, an external standalone probe or vendor billing.
- **PROVEN by code review.** Worker service token and owner epoch are separate. Staff authentication can use Basic or a desk ticket. Local development bypass and test-only trusted database access must never be deployed. Restrict internal ports, enforce authenticated transport, rotate exposed credentials and protect Docker control access. Local Ollama is a sensitive service even when nothing goes to Groq. Other speech modes can send audio to a different provider. Obtain separate permission and retention review before using them. No user secret read from chat, output to files or committed by this pass.
- **PROVEN in the examined paths.** Caller identity, target patient, family authority, active offer and actual confirmation remain server concerns. A family relationship is insufficient authorization. Conversation, temporary verification fields, call events, audit data, hospital records and backup copies have different lifetimes. Default transcript threshold is 30 days with periodic sweeping. Callback exceptions and independent backups mean erasure is not immediate. Hospital commitments survive local transcript cleanup. Logs, traces, support exports and previous backups still need access controls and deletion drills. Disposable restore exercised paired synthetic stores, not a real backup inventory.
- **NOT VALIDATED.** Tenant isolation outside this installation, WAN transport, operational secret rotation, external retention settings, actual vault permissions, model and voice distribution approval, legal compliance and clinical safety. Recordings are excluded from the repository. Raw transcripts here are synthetic only. Before any pilot require hospital approval of emergency language and handoff policy, a named reconciliation owner, live routing and fallback drills, and separate speech and provider authorization.

## Remaining priority failures

1. Preserve the warning path while independently validating Hindi false alerts and failures after an unanswered staff request. The narrow Romanized routine check still needs hostile and ambiguous language review. Do not loosen clinical thresholds opportunistically. Test both interrupt and silence after a claimed call, including status questions while waiting.
2. Bind doctor, patient, time, revision and delivered offer through readback and correction. Recheck the canonical hospital result at every commitment. Verify on fresh callers after fixing C03/C06 and D01/D03/D05. All four sets are now exposed, including D.
3. Clarify unsupported nonclinical requests and avoid unnecessary clinical referrals. Review streaming speech guard differences and the phone fallback that can refer to a screen after audio synthesis fails. A speech-loss alert retry is not proof of an audible fallback.
4. Validate the opt-in external path, real consented conversations, physical first audio and staff pickup. Evaluate competing voices and extended load only after quiet call quality is known. Test partial failures during a full incident and lock pressure. Never interpret an outage of the primary DB as a working fallback.

## Reproduction and cleanup

Use Windows PowerShell, Python 3.14.4 host, Node v24.15.0 and the existing browser and web node_modules. Docker Desktop must have the local API, voice, hospital, Postgres and LiveKit images matching [environment.json](../tests/evidence/environment.json). Lab scripts use `--pull=never`, the existing Python dependencies in the images and read-only checkout mounts. Turn off any real delivery configuration in the shell. Do not source .env. The local-model tests need Ollama 0.40.25 at loopback port 11434 and the recorded Qwen2.5 3B Q4_K_M digest. The offline and media tests require the existing model directory. Test launchers create random private networks, temporary PostgreSQL with synthetic data and lab credentials. Do not replace their database settings with a real connection.

```powershell
Set-Location -LiteralPath 'C:\Users\Charan\Desktop\Vocura'
git status --short --branch
git rev-parse HEAD
python -B -X utf8 tests/v3_registry_lock.py
python -B -X utf8 tests/v3_budget_crash.py
python -B -X utf8 tests/v3_lab.py all
foreach ($mode in 'smoke','repairs','conversation','provider','restart','linked','restore','race','local-qwen','natural','detours','public-pair','qwen-load') {
    python -B -X utf8 tests/v3_lab.py $mode
    if ($LASTEXITCODE) { throw $mode }
}
python -B -X utf8 tests/v3_cluster.py distributed
python -B -X utf8 tests/v3_cluster.py media
python -B -X utf8 tests/v3_hindi_screen.py
python -B -X utf8 tests/v3_volunteers.py selftest
```

Run blocks individually and check every exit code. `all` runs the default legacy/unified modules, voice, hospital, linked operations, restore and race. The subsets above intentionally overlap. The initial pre-edit numbers are historical snapshots of this run, not numbers to expect from current files. Temporary databases use lab settings including disabled fsync in the main test lab. They cannot establish power-loss durability. See the linked reports for expected outputs, commands for component audio, staff browser checks, simulator restart, forced breaker and opt-in controls. Do not run the external profile as part of these commands.

```powershell
node tests/browser/v3-assistance.mjs; if($LASTEXITCODE){throw 'assistance regression'}; node tests/browser/v3-denial.mjs; if($LASTEXITCODE){throw 'denial regression'};Push-Location apps/web; & .\node_modules\.bin\tsc.cmd --noEmit --incremental false; if($LASTEXITCODE){throw 'type check'};Write-Output 'typescript OK';$out=Join-Path $env:TEMP ("vocura-v3-"+[guid]::NewGuid()); & .\node_modules\.bin\vite.cmd build --outDir $out | Select-Object -Last 5; if($LASTEXITCODE){throw 'build'}; $env:V3_BUILD=$out; Pop-Location
```

Run the [compiled staff smoke](VOCURA_3_STAFF_CHECK.md) in the same shell. Keep the unique temporary build separate from the deployed site.

```powershell
# Rescore preserved predictions. Replaying an exposed set is no longer blind.
foreach ($split in 'A','B','C','D') {
    python -B -X utf8 tests/v3_blind.py $split
}
$env:V3_DATASET='tests/evidence/heldout/D.json'
$trace=Join-Path $env:TEMP ("vocura-eval-"+[guid]::NewGuid()+".jsonl")
[Console]::OutputEncoding=$OutputEncoding=[Text.UTF8Encoding]::new($false)
python -B -X utf8 tests/v3_lab.py blind | Where-Object { $_.StartsWith('{"dispatches"') } | Set-Content -Encoding UTF8 -LiteralPath $trace
if ($LASTEXITCODE) { throw 'Replay failed' }
python -B -X utf8 tests/v3_blind.py D --transcript $trace
Remove-Item Env:V3_DATASET
```

The context managers stop their own test containers and remove their network. After interruption, use `docker network ls --filter name=voc3-` and identify the exact run from its log. Set `$lab` to that run's network only. Review `docker ps --filter "network=$lab"` and `docker network inspect $lab`. Stop only individually verified fixture container IDs with `docker stop $fixtureId` and then `docker network rm $lab`. No pruning, Compose teardown or removal of deployed volumes. If desired, remove only the specific temporary trace and temporary Vite directory created by the commands after verifying their absolute paths. Preserve the backup of earlier work.

### Verify the code snapshot locally

Run from the checkout. A match establishes the measured source scope only. It cannot verify ignored assets or runtime secret settings.

```powershell
@'
import hashlib, json, subprocess
from pathlib import Path
files = subprocess.check_output(["git","ls-files","-z","--cached","--others","--exclude-standard"]).decode().strip("\0").split("\0")
hashes = {p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in files
          if p.startswith(("apps/","services/","tests/")) and not p.startswith("tests/evidence/") and Path(p).is_file()}
actual = hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
assert actual == json.loads(Path("tests/evidence/version.json").read_text("utf8"))["source_sha256"]
print(len(hashes),actual)
'@ | python -B -X utf8 -
```
