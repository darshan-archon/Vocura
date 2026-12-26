# Vocura

Bilingual (English, Hindi, Hinglish) voice receptionist for a hospital outpatient desk. It registers patients, books, moves and cancels appointments, answers from reviewed hospital guides, and hands urgent or unclear calls to staff. Demo only: **synthetic data, never real patient details**.

## Layout

| Path | What it is |
|---|---|
| `apps/web` | React 19 + TypeScript + Vite. `patient/` is the call page, `staff/` the desk and `/wall` |
| `services/api` | FastAPI. Makes every decision; `main.py` holds most routes and the turn pipeline |
| `services/voice` | LiveKit worker: speech to text, text to speech, phone bridge. Holds no booking logic |
| `services/hospital` | Stand-in hospital system with its own database, REST API and front-office screens |
| `services/db` | Database roles, ownership and backups |
| `tests` | Speech and replay checks, `tests/browser` (Chrome), `tests/live` (spoken evaluation) |

Local URLs: patient http://localhost:5173/, staff `/staff`, wall `/wall`, hospital http://localhost:8100/.

Start with `docs/ARCHITECTURE.md`. `docs/INTEGRATION.md` has the API contract and `docs/EVALUATION.md` the test evidence. `docs/work-notes` is historical.

## Rules to preserve

- **Safety runs first.** In a caller turn, emergency wording is checked before memory, the model, identification or booking (`routing.py`, `safety.py`, `speech_rules.py`, `triage.py`). If the model fails, the call goes to staff.
- **The model cannot book or state facts.** It classifies free speech, picks public lookups and reviewed passages, and may add one short courtesy phrase or question that passes the checks in `desk_dialogue.py` (`social`, `valid_question`). All other reply text comes from code or reviewed guides. Model output must never reach a write or a consent check.
- **The hosted model is off by default and only for invented callers** (`hosted.py`, `reception/interpret.py`, `reception/answer.py`). It reads redacted free speech after the local safety screen, never during identity, permission or staff stages. It may name a wish from closed lists, which the desk then says back, and may choose which approved passages answer a question. They are read out word for word: it never writes a reply. Sentences that may hold a name stay local (`reception/outgoing.py`). If it fails or its allowance is used up, the local model takes the turn.
- **English and Hindi change together.** Hindi replies live in `services/api/hindi_replies.txt`. Test Devanagari, romanized Hindi and negations ("no chest pain").
- **Booking needs a fresh, explicit yes** to the current offer. An interrupted or unclear yes must not book. Hospital writes carry an idempotency key.
- **The hospital system owns patients, slots and appointments.** Vocura reaches it only through its REST API (`hospital_link.py`), never its database.
- **Keep phone numbers, birth dates and codes out of logs, transcripts and model input** (`redact.py`).
- After editing `services/api/knowledge/*.json`, increase the document version and keep its full section list.

## Run

Docker Desktop: run `Configure.ps1` once, then `docker compose up --build -d`.

On the PC with the `VocuraLocal` WSL instance, Docker exists only inside WSL. Use `Start-`, `Status-` and `Stop-Vocura.cmd` in the parent folder. For other compose commands, from PowerShell:

```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura -- bash -c 'export VOCURA_MEDIA_IP=127.0.0.1; docker compose --env-file /root/vocura.env -f compose.yaml -f ../local.yaml build web'
```

- Use that form for `build` only. Start through `Start-Vocura.cmd`, which sets the real media address; without it, calls have no audio.
- The launcher names its compose files, so `compose.override.yaml` applies only to a plain `docker compose` run.
- Replacing the `web` container ends the launcher's keep-alive process. Run `Start-Vocura.cmd` again afterwards, or WSL may shut down.

## Test

**Source is copied into the images.** After an edit, rebuild and recreate that service before `docker compose exec`, or you test the old code. `python tests/check_running_release.py` compares the key files.

| Check | Command |
|---|---|
| API | `docker compose exec -T -e MAX_ACTIVE_CALLS=500 -e MAX_CALLS_PER_MINUTE=500 api python -m unittest discover` (one file: `python -m unittest test_triage`) |
| Hospital | `docker compose exec -T hospital python -m unittest discover` |
| Voice | Mount the source (below). The image has no test files, so `exec` reports "Ran 0 tests" |
| Web types and build | `npm run build` in `apps/web` |
| UI with fixtures | After a web build: `node tests/browser/desk.mjs`, `timeline.mjs`, `patient-orb.mjs` |
| Browser and speech, end to end | `python tests/free_checks.py [--case V-01]`, see `docs/OFFLINE_CHECKS.md` |

```bash
docker run --rm --network none -v "$PWD/services/voice:/app:ro" -v "$PWD/.runtime/speech-models:/models:ro" \
  -e SPEECH_MODELS=/models -e SERVICE_TOKEN=test -e LIVEKIT_API_KEY=test \
  -e LIVEKIT_API_SECRET=testtesttesttesttesttesttesttest -e LIVEKIT_URL=ws://127.0.0.1:7880 \
  vocura-voice python -m unittest discover
```

- Without the raised limits, about 97 API tests fail with "Reception is at capacity": test classes open more calls than the 12-line default and never end them. Raise the limits for the test process only, never to hide a real 429.
- API and hospital tests use disposable schemas, so they are safe against the demo database.
- `free_checks.py` uses its own disposable stack. It needs `docker` on the same machine as Python, Node and Chrome.
- Don't run speech or model checks alongside other heavy work. Model timeouts under load look like wrong answers.
- `free_checks.py` case B-01 makes Ollama unload the model after 2 idle minutes. A reload can exceed the 8 s model timeout, so later checks fail as if the answers were wrong. Load the model again first: `docker compose exec -T api python -c "import model_gate; model_gate.warm()"`.
- Add a new `services/voice` module to the `COPY` line in its Dockerfile, or the worker fails to import it.

## Data and secrets

- Never print or commit `.env` or `/root/vocura.env`.
- Never run `docker compose down -v` or `wsl --unregister VocuraLocal`: both destroy the databases.
- Back up before risky work: `docker compose exec -T backup sh /setup/backup.sh once`, then the same with `verify`.
