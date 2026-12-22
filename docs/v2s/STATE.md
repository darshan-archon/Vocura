# State

Updated 2026-12-22. Phase 1, milestone **M0** (baseline) **complete, waiting for the owner's commit and go-ahead for M1**. Base commit `680e774`. Nothing is committed.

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

## Next step
Do not start until the owner has committed M0 and said go. Then M1, in this order:
1. Fix call leakage in `ConnectedCase` (`services/api/test_hospital_link.py`) so the API suite passes at default limits.
2. Let `v2s.sh test all` run independent suites side by side. Check the results match the M0 counts first.
3. Reproduce the known failures, then build `tests/benchmarks/` and trace IDs, as in `PLAN.md`.

## Known limits
- `qwen2.5:3b` is not installed, so the two-model comparison cannot run.
- The recorded Hindi greeting fixture is missing, so `dialogue_calls.py hi` cannot run.
- The GPU has 4 GB. Run one stack at a time.
- `free_checks.py` needs Docker and Node on the same system. Here Docker is in WSL and Node is on Windows, so it needs a wrapper.

## Files changed so far
`tests/check_running_release.py`, `tests/v2s/*`, `docs/v2s/*`. `VOCURA-Team-Roadmap/` is untracked and belongs to the owner.
