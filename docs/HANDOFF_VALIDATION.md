# Handoff and supervision implementation report

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Branch `integrate/pro-iron-consolidation` builds on `7f2afcc` and retains the hospital guide in `79ff182`. Both commits were reviewed before implementation.

| Change | Behavior |
|---|---|
| Handoff lifecycle | PostgreSQL records the request, acceptance, connected microphone, connection loss, fallback and resolution. Observed microphone loss gets a 15-second recovery window. An incomplete initial transfer times out after 90 seconds. Fallback requires a supervisor. |
| Return to reception | Resolving a handoff keeps the call paused. A supervisor explicitly hands it back. The API archives the episode, and a later episode gets a distinct room identity when needed. Retired grants are disconnected. A replacement voice worker reads the transfer state before greeting. |
| Supervisor audio | Listen Live grants subscription only. Join Call also permits microphone publication. Takeover pauses reception and respects existing assignments. All grants specify one room, expire for initial admission after 60 seconds, and disable data publication. Server-observed joins, departures and failed connections appear in the role-filtered timeline. |
| Caller notice | The browser displays a disclosure and a live supervisor indicator. The worker announces a listener or consultation when a takeover microphone is idle. The Twilio bridge sends a join tone and relays consultation and takeover audio. |
| Cancellation | The existing verified cancellation path checks the patient, exact booking reference and offered start time at confirmation. Replayed confirmation produces one cancellation notice. |

## Changed files

| Area | Files |
|---|---|
| API and persistence under `services/api/` | `main.py`, `triage.py`, `schema.sql`, `active_calls.py`, `audit.py`, `staff_stream.py` |
| API validation under `services/api/` | `test_supervision.py`, `test_triage.py`, `test_takeover.py`, `check_eval.py` |
| Voice under `services/voice/` | `worker.py`, `room_roles.py`, `phone.py`, `Dockerfile`, `test_takeover_media.py`, `test_phone_supervision.py` |
| Dashboard under `apps/web/` | `app.tsx`, `ActiveCalls.tsx`, `CallTimeline.tsx` |
| Browser and documentation | `tests/browser/check.mjs`, `tests/browser/timeline.mjs`, `docs/DEMO_RUNBOOK.md`, this report |

## Results on this branch

| Check | Result |
|---|---|
| API discovery | 181 passed in 256.549 seconds using PostgreSQL. Includes verified cancellation, changed appointment time, handoffs, role boundaries, observer removal and explicit hand-back. |
| API restart | Eight checks passed across an actual uvicorn process restart on the same PostgreSQL instance. |
| Evaluation runner | HO-04 passed with simulated LiveKit participant state. |
| Voice discovery | 20 passed, including replacement-worker greeting, interruption, handset routing and join-tone callbacks with synthetic media. |
| Frontend | TypeScript and Vite production build passed. Chrome passed dashboard role visibility, call binding, grant mismatch and timeline selection. The separate patient lookup check passed with a blank patient number. |
| Stack browser scripts and physical audio | Three scripts blocked at demo configuration. Browser-to-browser audio and handset audio await the manual run. |

The API run emitted the Starlette TestClient deprecation warning and a delivery-retry warning during outage testing. Vite reported a bundle over its 500 kB advisory threshold.

## Reproduce the checks

Run these commands in Git Bash on the configured development host. The API tests create disposable PostgreSQL schemas. The model and room observations in the handoff tests use fixtures.

```bash
cd /g/work/Vocura/services/api
source /g/work/test-env.sh
export PYTHONUTF8=1
/g/work/venv-vocura/Scripts/python -m unittest discover -q
/g/work/venv-vocura/Scripts/python check_eval.py --case HO-04 --skip-restart --output /g/work/notes/vocura-handoff-ho04.json
/g/work/venv-vocura/Scripts/python check_restart.py
/g/work/venv-vocura/Scripts/python check_browser_lookup.py

cd ../voice
/g/work/venv-voice/Scripts/python -B -X utf8 -m unittest discover -q
cd ../../apps/web
npm run build
cd ../../tests/browser
node timeline.mjs
```

The lookup harness is included in `services/api/check_browser_lookup.py`. It exercised the actual built patient page, local API and PostgreSQL in Chrome. The timeline test exercised the actual built dashboard with synthetic HTTP and SSE. The voice suite used SDK and websocket doubles for takeover and bridge routing.

The stack-backed browser commands `node check.mjs`, `node takeover-binding.mjs`, and `node check_registry.mjs` stopped before browser startup because this checkout has no demo `.env`. Docker and a configured LiveKit stack were unavailable. Neither physical two-way speech, Twilio carrier audio, interruption latency nor speech recognition quality was measured. A published microphone is a track-level observation. A physically silent microphone can still be published and unmuted.

Run the two-device procedure before approving a merge. [Manual LiveKit and handset checks](DEMO_RUNBOOK.md#validate-supervisor-audio-on-two-devices)
