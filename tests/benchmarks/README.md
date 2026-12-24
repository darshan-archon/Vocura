# Benchmark conversations

Each conversation runs through the real API code with its own database schema and the in-memory stand-in hospital. Only the model host is replaced.

```bash
bash tests/v2s/v2s.sh test bench                    # replay, part of `test all`
bash tests/v2s/v2s.sh bench --show --only D10-change-doctor-after-offer
bash tests/v2s/v2s.sh bench --mode record           # real local model, saves cassette.json and baseline.json
bash tests/v2s/v2s.sh bench --mode real             # real local model, saves nothing here
bash tests/v2s/v2s.sh bench --engine shadow         # legacy answers, the new engine watches
bash tests/v2s/v2s.sh bench --engine event             # the event engine, memory only
bash tests/v2s/v2s.sh bench --engine event --natural   # the event engine, full candidate
bash tests/v2s/v2s.sh bench --set answers              # unexpected answers, any engine
```

| File | Purpose |
|---|---|
| `dev.json` | 30 development conversations. Use these while building |
| `locked.json` | 40 locked conversations. **Do not read them while tuning prompts or rules** |
| `cassette.json` | Recorded model answers, keyed by a hash of the request. A model answer that took too long is recorded as a timeout |
| `baseline.json` | Checks that fail today, as `<step> <check>`. Replay fails if a conversation gets worse |
| `answers.json` | 68 unexpected answers to our own questions. Their tag is the open question. Counted apart from the 30 |
| `cassette-*.json`, `baseline-*.json` | The same for the answers set (`-answers`), the event engine (`-event`) and the full candidate (`-natural`) |
| `sheet.py` | Writes the blind scoring sheet and its key from the replies of all three candidates. It refuses replayed transcripts |
| `test_run.py` | Tests of the runner and the sheet: `python -B -m unittest discover -s tests/benchmarks` |

Results go to `.runtime/v2s/bench/` and hold ids, failed checks and times, never the words spoken. Only `--transcript` writes words, and it refuses the locked set.

## Shadow

`--engine shadow` pins new calls to shadow and sends a playback receipt after each turn, cut off when the next step is `interrupted`. It prints same and different per check, and each distinct difference with its scenario ids. In replay it first runs every conversation without shadow. It fails if any reply differs between the two runs (digits and booking references are ignored, because they are random), if a turn was not observed, or if nothing was compared. It cannot record, and cannot run the locked set.

## Event engine

`--engine event` pins new calls to the event engine and sends a playback receipt after each turn, cut off when the next step is `interrupted`. `--natural` also turns on `V2S_NATURAL_REPLIES`. Each candidate has its own recording and baseline, so the legacy files never change. The command line decides the engine, whatever `V2S_ENGINE` the container has.

`v2s.sh bench --mode record` copies only the legacy files back here. Record the others with `bash tests/v2s/try.sh <lane> bench --mode record --engine event ...`, which leaves every result in `.runtime/v2s/try-<lane>/`, and copy the new files from there.

## Scoring sheet

Run each of the three candidates with `--transcript`, for `dev` and for `answers`. This writes the invented conversations with their replies next to the results. Put the six `transcript-*.json` files in `.runtime/v2s/bench/` and run `python tests/benchmarks/sheet.py`. Give `sheet-*.csv` to two bilingual people and keep `key-*.json` until both have finished.

## Rules

- Expectations say what the caller should get, not what the engine does today. Do not weaken one to make it pass.
- After every step an unexpected booking, cancellation, staff request or urgent flag is a failure, even if the step does not mention it. Use `null` only when either result is acceptable.
- Changing a prompt changes the request, so replay reports it as not recorded. Record again and compare `baseline.json` before accepting it.
- Replay times mean nothing. Use `real` for speed.
- The locked set runs once, whole, in M6: `bench --set locked --mode real --final`. Every attempt is written to `docs/v2s/evidence/locked-runs.log`. A changed file is refused.

## Step fields

`say` or `act` (`redial`, `desk_takes_offer`), `interrupted`, `resend` (same turn again), `unless_offer` (skip when a time is already offered), `fault` (`model_timeout`, `model_malformed`, `model_429`, `hospital_lost_write`, `hospital_down`), `expect`.

`caller` of a conversation: `identified` (default), `known`, `new`, or `family` (the caller's number also has a relative).

`{phone}`, `{dob}` and `{code}` are filled with synthetic details. Days are relative to today, because PostgreSQL's clock cannot be faked here.
