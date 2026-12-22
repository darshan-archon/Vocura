# State

Updated 2026-12-22. Phase 1, milestone **M1** in progress. M0 is `639eaa1`, the test leak fix is `c4446dd`. The known-failure checks are uncommitted.

## Done
- Lab hardened: `tests/v2s/` (`v2s.sh`, `compose.v2s.yaml`, `guard.py`, `test_guard.py`, `manifest.py`, `rtc.v2s.yaml`).
- `tests/check_running_release.py` now requires `--project`, `--env-file` and `-f`, so it cannot inspect the demo by accident.
- Lab recreated with disposable markers. Outside access blocked and checked for api, hospital and voice. Images match source.

- Baseline suites on unchanged application code (logs in `.runtime/v2s/`):
  - lab 2 OK, hospital 38 OK, voice 138 OK, API with raised limits 600 OK.
  - API with default limits: 600 run, 98 failures and 1 error. Tests leave calls open and fill the 12 lines. The 98 are HTTP 429 in `VoiceJourneyTests`. The error is in `test_call_resume` and passes with `MAX_ACTIVE_CALLS=500`; raising only `MAX_CALLS_PER_MINUTE` does not help. Fix in M1, without raising limits.
  - Web build OK. `desk`, `timeline` and `patient-orb` UI fixture checks pass.
- `tests/v2s/README.md` matches the current runner.

- All four replays and both English synthetic voice calls pass. `speech_contrasts.py` fails with 4 misses in 24 ("paying" heard as "peeing", "pain" as "peen").
- Full report: `docs/v2s/evidence/M0.md`.

## M1 progress
- Call leakage fixed in `ConnectedCase.setUp` (`everyone_hung_up`). API suite at default limits: 600 of 600 pass (was 98 failures, 1 error). Limits unchanged.
- `test_visits` raced the 15 second reminder worker on slow runs. The worker is now patched out of `VisitCase`.
- `v2s.sh test all` runs lab, hospital and voice together, then the API in four shards at default limits and again at raised limits. Four lock-sensitive files run alone. A dropped test counts as a failure. About 6 minutes.
- Six known failures characterized: `docs/v2s/evidence/M1-known-failures.md`. Three are `expectedFailure` tests. A misheard "pain" can miss staff.

## Next step
1. Build `tests/benchmarks/`: scenario schema, 30 development cases, 40 locked cases, fake clock, provider doubles, sanitized results.
2. Trace IDs across worker, API, hospital and playback, with a protected timing view.
3. Write `docs/v2s/evidence/M1.md`, then stop for the owner's commit.

## Known limits
- `qwen2.5:3b` is not installed, so the two-model comparison cannot run.
- The recorded Hindi greeting fixture is missing, so `dialogue_calls.py hi` cannot run.
- The GPU has 4 GB. Run one stack at a time.
- `free_checks.py` needs Docker and Node on the same system. Here Docker is in WSL and Node is on Windows, so it needs a wrapper.

## Files changed so far
`tests/check_running_release.py`, `tests/v2s/*`, `docs/v2s/*`. `VOCURA-Team-Roadmap/` is untracked and belongs to the owner.
