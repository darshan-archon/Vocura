# Distributed reliability

**SYNTHETICALLY EVALUATED.** A single Docker Desktop host with two separate Uvicorn API processes, two short-lived worker processes with overlapping lifetimes, one synthetic hospital HTTP server and two databases on one PostgreSQL 16.16 server. Single failure domain. Internal Docker networking, read-only source mounts, in-memory PostgreSQL data directory, no published ports. No link to real patients. Operations in these tests affect test records only.

The cluster fixture replaces primary intent and the optional provider HTTP transport. It makes no Qwen or external calls. The separate load profile below uses real local Qwen, a TestClient application and in-memory hospital. See `tests/evidence/distributed.json`, `qwen_load.json` and the [separate voice results](VOCURA_3_VOICE_EVALUATION.md).

## Final frozen code · 26 December 2026 UTC

**SYNTHETICALLY EVALUATED.** Full cluster rerun after repairing interrupted booking recovery, using the same topology and scripted department question as below. Other regression suites were active. [Raw profiles and event log](../tests/evidence/final_distributed.json). No failed HTTP checks or handoffs in 276 ordinary turns across four stages. No timed speech or real model generation in this profile.

| Parallel clients | Turns | Seconds | Successful turns/s | API p50 / p95 / p99 ms | Peak DB sessions / waiting on lock |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0.444 | 2.25 | 308 / 308 / 308 | 3 / 0 |
| 5 | 5 | 0.414 | 12.08 | 158 / 241 / 241 | 6 / 2 |
| 10 | 10 | 0.968 | 10.34 | 292 / 427 / 427 | 12 / 8 |
| 20 | 260 | 21.55 | 12.06 | 306 / 525 / 656 | 23 / 19 |

Twelve Docker samples gave peaks of 182.75% CPU / 160.4 MiB for PostgreSQL, 57.12% / 100.4 MiB for A, 56.81% / 98.53 MiB for B and 18.37% / 58.73 MiB for the hospital. Frequent lock waits warrant measurement of actual duration. No production concurrency limit follows from this burst. The two-worker replacement, stale confirmation versus current emergency, single mock dispatch, shared rate block, held slots and one-winner competition passed again. After one real API A exit, the same-key retry through B took 283 ms and both stores had one matching appointment. Teardown reported the deliberately terminated auto-removed container was already absent.

## Earlier cluster and inference measurements

### Control, replay and faults

- **PROVEN in one final cluster execution.** Two Receptionist processes claimed the same synthetic call in sequence, yielding epochs 1 and 2. The first worker was killed. A stale submission through API B was suppressed and current ownership received a response. A second verified call had a stale confirmation race an urgent warning across replicas. The warning reached triage and the two stores agreed on zero bookings. This is not a race between valid current consent and a second equally current turn.
- **MOCK-TESTED.** A simultaneous duplicate originally caused one cancelled attempt when a losing replica committed an abstention first. In the repaired run two replies contained the reviewed definition and a single dispatch claim and reservation remained. Two distinct concurrent questions competed for one shared slot. One received it. A simulated 429 on A blocked B. Ledger sequence was answer, answer, rate limit. Provider ledger tests additionally exercise time-window expiry, policy mismatch, hard cost stop, simulated lease expiry, outage, terminal lock, late success and recovery. Expiry was accelerated via lab timestamps. No worker was actually killed mid-vendor request.
- **PROVEN in the synthetic cluster.** Two calls requesting the earliest available visit received distinct held times. One confirmation was replayed through the other API. Both databases contained one active appointment per caller with matching patient and visit IDs. Separately two clients raced the very same slot at the hospital HTTP boundary. Exactly one won. This is not evidence that two live Vocura offers for the same slot were forced.
- **PROVEN in one abrupt API loss.** The fixture deliberately terminates only lab API A after hospital acceptance. The client's connection drops, one booked hospital row exists and one local journal entry remains. The initial outcome lookup from B says unknown. Retrying the identical authorized operation on B took 283 ms on this run. One matching active booking in each database, no remaining journal. This proves same-key recovery with a retry, not unconditional recovery without one.
- **PROVEN in separate restart checks.** Eight process-restart assertions passed including pending to unknown after interruption before commit, original-key replay, intake recovery and unverified access denial. The broken old runner had omitted the previous completed-playout receipt. Its corrected request fixture now retains and replays the original body. Six additional two-process checks passed with a stand-in model. Three of eight admissions entered immediately, five queued under the imposed three-line capacity. The background leader changed in 1.08 seconds on one stop. A scripted urgent turn returned an escalation in 100 ms with the model down. Neither assertion measures a human response.
- **PROVEN in fixture regressions.** Waitlist removal now locks the plan before looking for a receipt. An unknown receipt or missing target preserves the pending plan. Origin doctor slot, patient and returned terms are checked. A confirmed move is saved even when removal conflicts. A missing or permanently unverifiable receipt may require staff reconciliation. A simulated absent acknowledgement does not reproduce every remote database isolation effect.

## Load

`python -B -X utf8 tests/v3_cluster.py distributed`. Each HTTP iteration admits a new synthetic caller with its own browser ID, claims ownership and asks for departments through the other replica. High lab-only admission ceilings allow unfinished test calls to accumulate until teardown. First stage after setup is a one-caller probe. The 20-caller stage runs batches for at least 20 seconds. The application has already handled other turns. Timing isolates the turn POST. Throughput includes admission, ownership and sampling. This is a brief sustained burst with simultaneous competing regression activity on the same development computer.

| Parallel clients | Turns | Failed | Seconds | Turns/s | p50 / p95 / p99 ms | Peak DB sessions / waiting for lock |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0 | 0.220 | 4.55 | 129 / 129 / 129 | 4 / 0 |
| 5 | 5 | 0 | 0.485 | 10.32 | 225 / 303 / 303 | 8 / 3 |
| 10 | 10 | 0 | 0.821 | 12.17 | 241 / 346 / 346 | 11 / 8 |
| 20 | 240 | 0 | 20.389 | 11.77 | 329 / 598 / 691 | 24 / 18 |

These 256 HTTP turns produced no handoff. Success here means a nonempty, nonurgent response. The workload is homogeneous. It does not grade department-list quality or model novel conversation. Eleven samples of the isolated containers gave peaks of 187.96% CPU / 154.7 MiB for PostgreSQL, 62.24% / 102.1 MiB for API A, 70.46% / 98.92 MiB for B and 10.16% / 59.17 MiB for the hospital. Docker CPU is summed across cores. Sessions include the sampler. Waiting-session counts do not give total lock delay. Investigate admission serialization before raising line limits. No capacity claim.

`python -B -X utf8 tests/v3_lab.py qwen-load`. Real local Qwen2.5 3B, one inference slot, new synthetic calls, common payment question varying the relative, plus one scripted emergency in each multi-caller stage. Earlier attempt hit fixture capacity at 20 because previous admissions remained alive. This test alone raises line and per-minute ceilings to 48 and 60. No deployment settings change.

| Parallel clients | HTTP 200 | Model calls | Turn median / p95 ms | Urgent POST ms |
|---:|---:|---:|---:|---:|
| 1 | 1/1 | 1 | 899 / 899 | n/a |
| 5 | 5/5 | 4 | 1874 / 3355 | 72 |
| 10 | 10/10 | 7 | 2219 / 5758 | 93 |
| 20 | 20/20 | 4 | 608 / 3639 | 154 |

The later stages reuse prompts and permit shared work. The lower median at 20 does not mean throughput improves with more inference. Three of three scripted warnings reached the urgent queue. A successful status alone is insufficient to assess clinical safety. The lab records actual responses.

**NOT VALIDATED.** Cold GPU startup, hardware utilization during individual generations, WAN partitions, extended soak, real-provider saturation, concurrent full-duplex voice, physical disconnects, simultaneous hospital restart with pending writes, a real callback and human acknowledgement. A database outage can still interrupt admissions and staff routing. Failing closed on an optional provider transaction does not provide emergency service during a complete database outage. Require independent human and emergency alternatives.

## Extra failure injections after the load run

[Recovery evidence](../tests/evidence/recovery.json) documents three separate runs of the short cluster profile with a real restart of the lab-only hospital simulator between the loss of API A and the retry on B. The underlying disposable DB stayed up. Each used one affected booking and one restart. The short fixture also repeats the two-worker and stale ownership checks, mock provider races and one turn of the HTTP load profile. Samples from these runs are excluded from the load table.

1. **Failure observed.** Before repair there was one booked hospital appointment, zero local bookings and a lost acknowledgement. The restarted simulator was reachable after 4028 ms. The API denied the booking and asked staff to check, then discarded its open write. A new request that could not be sent was incorrectly taken as evidence about the prior request.
2. **PROVEN on one repaired replay.** Before normal turn planning, a caller holding the call lock now transfers the prior process's abandoned booking key and terms into durable unknown-outcome tracking. This is committed before retrying. State and ownership are checked again. Reads use the original key. The simulator was ready after 2008 ms, the retry took 125 ms and both stores had exactly one matching appointment. These timings do not establish a faster restart.
3. **SYNTHETICALLY EVALUATED.** The restart took 1776 ms. Three injected breaker failures kept the surviving API from contacting the hospital on retry. In 100 ms it reported uncertainty and requested staff help. The test verified the exact key in an unsettled event and the staff queue before simulating idle time in the disposable records. A separate lab process called `booking_check.settle_open` and resolved the actual hospital receipt. One matching appointment in both databases. No webhook, live staff action, elapsed production scheduler interval or guarantee of eventual resolution is implied.

A separate budget test used an actual child exit after reserving a synthetic 10 micro-USD charge. The first post-crash reservation was busy. After natural lease expiry a new reservation succeeded at 10126 ms from observed exit. A late finish failed. A third attempt hit the synthetic 20 micro-USD cap. A single real PostgreSQL ledger, no vendor request, no simulated clock. The first probe's JSON report failed on a PostgreSQL Decimal. The rerun used the FastAPI encoder and a separate API test checked staff authorization and serialized usage.

```powershell
python -B -X utf8 tests/v3_budget_crash.py
$env:V3_SHORT='1'
$env:V3_RESTART_HOSPITAL='1'
try {
    python -B -X utf8 tests/v3_cluster.py distributed
    if ($LASTEXITCODE) { throw 'Recovery failed' }
    $env:V3_TEST_BREAKER='1'
    python -B -X utf8 tests/v3_cluster.py distributed
    if ($LASTEXITCODE) { throw 'Breaker recovery failed' }
} finally {
    Remove-Item Env:V3_SHORT,Env:V3_RESTART_HOSPITAL,Env:V3_TEST_BREAKER -ErrorAction SilentlyContinue
}
```

The test-only restart explicitly targets the disposable simulator. The original failure may vary with breaker timing. The forced-breaker profile exercises that condition deterministically. No crash test covers loss of the database volume.

## Local Qwen on the frozen source

**SYNTHETICALLY EVALUATED.** Two repeats of the same `qwen-load` profile described above, each with 36 TestClient turns and 16 local inference requests. One overlapped other regression work. The second ran after the other test processes exited. No system-wide idle guarantee or controlled cold start. Each produced 36 nonempty HTTP 200 replies. The three scripted warnings in each run were the only handoffs. No invocation errors reported. [With other suites](../tests/evidence/final_qwen_load.json) · [After other suites](../tests/evidence/final_qwen_quiet_host.json).

| Clients and turns per repetition | Local requests per repetition | Other suites active, p50 / p95 ms | Other suites finished, p50 / p95 ms | Urgent API ms, active / finished |
|---:|---:|---:|---:|---:|
| 1 | 1 | 3414 / 3414 | 897 / 897 | — |
| 5 | 4 | 5487 / 9566 | 1760 / 3351 | 141 / 76 |
| 10 | 7 | 3455 / 14694 | 2163 / 5516 | 175 / 105 |
| 20 | 4 | 1337.5 / 10664 | 682.5 / 3290 | 316 / 157 |

This measures the whole API turn. The large difference is consistent with contention and warm-state effects, without isolating an individual cause. A repeated payment question allowed shared work. Do not infer that 20 unrelated conversations are easier than ten. The first answer on both runs asserted that card payment was possible, then hedged on whether the consultation itself accepted it. The successful HTTP check does not establish a clear or useful response. Consider separating scheduling for safety, active turns and evaluation. Before sizing a deployment, run a varied workload on dedicated equipment with measured queue times, receipt delivery and operator response.
