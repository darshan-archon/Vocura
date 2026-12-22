# State

Updated 2026-12-22. Phase 1. **M0, M1 and M2 are done and pushed.** M3 (memory and hospital tools) is next and approved. M4 waits for the owner's go-ahead. The owner has also approved committing and pushing M3 once it passes. Commit messages must not mention any AI tool.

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
- Benchmark runner in `tests/benchmarks/` (read its README first). Legacy baseline on the 30 development conversations: **23 pass**. Replay is part of `test all` and fails if a conversation gets worse. The 40 locked conversations are written, format-checked and never run. Do not read `locked.json` while tuning.
- Open legacy failures: changing doctor after an offer (D10), a Hindi food question (D12), switching to Hindi during an offer (D13), "haan confirm kar do" clears the offer (D15), model timeout goes to staff (D28), misheard "paying" (D29) and "pain" (D30). D10 and D30 hit the planner's 4.5 s limit.
- Turn tracing: `services/api/tracing.py`, `services/voice/engine/tracing.py`, `turn_traces` table, `api_log.trace` in the hospital, `/engineering` page. First change to application code. It adds timing only: no reply or decision changes. Results in `docs/v2s/evidence/M1.md`.
- Finding for M5: on turns without the model, speech recognition is most of the wait (about 3.6 s of 4.4 s).

## M2
- `contracts/v2/`: events, reducer rules, 51 worked sequences. Edit there only, then run `python contracts/v2/sync.py`.
- `services/api/reception/`: pure reducer, storage with replay, shadow mode. `V2S_ENGINE=legacy` is the default. `shadow` watches real turns and records where the new rules differ. `event` refuses to start until M6.
- `v2s.sh test shadow` compares both engines over the 30 conversations. It is part of `test all`, which takes about 10 minutes.
- Results, review findings and limits: `docs/v2s/evidence/M2.md`.

## Next step
M3, see `docs/v2s/PLAN.md`: `memory_manager`, `context_builder` and `tool_gateway` in `services/api/reception/`. They must not change a legacy reply.

## Known limits
- Windows stops WSL when nothing uses it, which kills the lab and any build. Keep `wsl -d VocuraLocal -u root -- sleep infinity` open in another window. `Start-V2S.cmd` does this.
- If WSL stops during a build, Docker can cache empty files ("app not found in module main"). Rebuild with `v2s.sh build --no-cache <service>`.
- `qwen2.5:3b` is not installed, so the two-model comparison cannot run.
- The recorded Hindi greeting fixture is missing, so `dialogue_calls.py hi` cannot run.
- The GPU has 4 GB. Run one stack at a time.
- Benchmarks use days relative to today, because PostgreSQL's clock cannot be faked here.
- `free_checks.py` needs Docker and Node on the same system. Here Docker is in WSL and Node is on Windows, so it needs a wrapper.

## Files changed so far
Use `git diff --stat 680e774`. `VOCURA-Team-Roadmap/` is untracked and belongs to the owner.
