# Vocura recovery and communication checks

18 December 2026 · `darshan-archon/Vocura` · `charan's-branch` · base `320d479`

This is a synthetic hospital demo. A displayed alert, an accepted call, audible communication and an outcome
are separate events. The regular local demo used password-free accounts and had no staff phone pager configured
during the browser inspection.

## How to exercise the workflow

1. Open the patient page at `http://localhost:5173/`, two independent profiles at `/staff` and a private
   alert display at `/wall`. The hospital simulator at `http://localhost:8100/` owns connected appointments.
   Check hospital availability, worker status, microphone permissions and alert sound before a call.
2. Check the initial language and its override. Start a synthetic call. Try typing on the same call and retry
   a message after a simulated interruption. The browser reuses the turn id. The API runs the same safety,
   identity and transaction logic as for a final speech transcript. During a human takeover the automated
   receptionist yields. Text entry does not provide a separate staffed live chat.
3. Request urgent help while booking. Watch the queue, caller and wall. No booking should be confirmed by
   the interrupted turn. A caller waiting for admission can request priority or a callback. A pending priority
   line must first be admitted. Recheck the wall with its queue request blocked. It must not indicate all clear.
4. Have one desk accept and another try the same call. Only the first claim can control the room.
   Check both participants can actually hear each other. A microphone alone is insufficient. If either person
   cannot hear, use the failure control. Verify renewed waiting state, a new attempt, a fresh alert and pickup
   by the other desk. A stale failure must not release the replacement. Record the human outcome separately.
5. Repeat with a disconnect, a muted microphone, a disabled staff account, no answer and an ended call.
   Review outstanding callbacks even when a similar call returns. A device match cannot establish identity.
6. Test a shared browser, fresh start, verification expiry, interrupted intake and a simultaneous move at
   the front office. A connected reschedule requires a fresh verification code. Select ambiguous visits with staff.
   A stale appointment slot, conflicting time or mismatched replay must not perform a second write.
   Check the final visit slip against hospital records. Check message delivery with the destination.

The [integration contract](INTEGRATION.md) defines the request fields and phases. The display hides caller
details on the wall. The authenticated desk contains sensitive data and must stay on a private screen.

## Deployment and recovery

- Back up the API and hospital databases before updating. Keep the same Compose project, volumes and keys.
  Run `docker compose exec -T backup sh /setup/backup.sh once` and verify the new pair with
  `docker compose exec -T backup sh /setup/backup.sh verify`. Verification needs scratch database privileges.
  Keep pre-upgrade dumps until a recovery drill succeeds. The two dumps are sequential, local and unencrypted.
  Store protected off-machine copies and reconcile writes between the snapshots for real recovery.
- Wait for active callers to finish. Build and update hospital, API, voice and web together. Refresh existing
  browser tabs and sign in again. Startup applies additive schema changes. Rebuild the optional phone gateway
  too if it is in use. The gateway now authenticates phone admissions. Do not reset the database.
- On rollback, first drain the lines and preserve any new writes. Restore the prior matching service builds
  against a verified compatible schema. If a data restore is necessary, rehearse it in isolation and reconcile
  later bookings and notifications before switching traffic. Never overwrite a live database as a smoke test.
- Web and phone continuity use separate HMAC inputs with `RESUME_KEY`, falling back to `SERVICE_TOKEN`.
  Previous unkeyed identifiers no longer match. Rotating the key also resets matching. Neither action removes
  bookings. No identity, name, result or verified session carries across a returning call.
- Use separate named accounts. Set `VOCURA_ENV=pilot` or `production` to reject the development password
  bypass. Disable `DEV_NO_PASSWORD` and terminate HTTPS before enabling `VOCURA_TLS=1` for secure hospital
  cookies. The console uses revocable eight-hour tickets. Existing Basic clients remain supported.
  The shared desk policy grants broad access. Review privileges and audit access with the hospital.
- Current demo defaults are `STAFF_JOIN_SECONDS=90`, `STAFF_GRACE_SECONDS=15`, `PAGER_AFTER_SECONDS=60`
  and `PAGER_REPEAT_SECONDS=180`. These are configurable thresholds checked by background jobs.
  They are not clinical response guarantees. A failed connection can trigger an immediate fallback page.
  `PAGER_URL` is optional. Retries are leased and can duplicate a page after a crash. An HTTP success
  only shows that the endpoint accepted the request. Arrange staffed coverage and verify receipt.
- Use the Settings view to inspect the local mode, pager backlog, worker restarts and deadlines.
  The elected monitor probes media independently of queue reads. Hospital HTTP connections are reused.
  PostgreSQL still uses per-operation connections. Size and load-test the database before scaling.

## Evidence from this pass

| Check | Observed outcome |
|---|---|
| Python service suites against isolated fixtures | 353 API, 36 hospital and 39 voice tests passed. The original weekend-dependent fixture was reproduced and corrected. |
| `services/api/check_eval.py` | 175 scenarios, 161 passed, 0 failed, 14 not run. The eight subprocess restart scenarios passed. Counts overlap with unit tests. |
| Warm local `qwen3.5:4b` | All 18 approved guide selections passed across English, Hindi and Hinglish in the final run. A cold attempt timed out. The standalone real-model booking, contention, verification, intake recovery and escalation check also passed. |
| Chrome | `patient-orb.mjs`, `desk.mjs`, `timeline.mjs` and `recovery.mjs` passed. The first three include controlled responses. Recovery used the real API, PostgreSQL, hospital service and LiveKit with synthetic microphones. Audio tracks played both ways. The human confirmation was simulated. Microphone denial still allowed an admitted text turn. |
| Builds and local smoke check | Web build and four Docker builds passed. The main web chunk still triggers a size warning. Caller, staff settings and hospital sign-in rendered after the update. All four application services reported healthy. |
| Backup | Both checksums and scratch restores passed on a separate PostgreSQL 16 instance. The demo database was left in place. |

See [run data](evaluation/recovery-2026-12-18.json) and [the evaluation index](EVALUATION.md).
The guide timing is API time on this machine. Do not treat it as spoken response latency.

## Repeat the isolated Chrome check

Use Windows PowerShell from the repository root with Docker, Chrome, Node, the browser test dependencies
and a local ignored `.env` containing a reachable `VOCURA_MEDIA_IP`. Use a trusted network.
This test opens loopback web and signaling ports 15173 and 17880 and uses media ports 17881 and 17882
on the selected interface. It runs without a speech worker, external model, mailer or pager. Keep the
regular desktop demo separate. The temporary database lives in memory and disappears on shutdown.

```powershell
npm.cmd --prefix tests/browser ci
$env:VOCURA_TEST_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:VOCURA_ISOLATED_URL = 'http://127.0.0.1:15173'
$testCompose = @('--env-file','.env','-p','vocura-recovery18','-f','tests/browser/recovery.compose.yaml')
try {
    docker compose @testCompose up --build -d --wait --wait-timeout 140
    if ($LASTEXITCODE -ne 0) { throw 'Test stack startup failed' }
    Start-Sleep -Seconds 3
    node tests/browser/recovery.mjs
    if ($LASTEXITCODE -ne 0) { throw 'Browser check failed' }
} finally {
    docker compose @testCompose down
    Remove-Item Env:VOCURA_TEST_SECRET, Env:VOCURA_ISOLATED_URL -ErrorAction SilentlyContinue
}
```

Run service tests in a disposable environment with synthetic records and outbound integrations disabled.
Use `python -m unittest discover` inside each service directory with its own dependencies. The standalone API
checks use PostgreSQL schemas, no connected hospital, staff passwords enabled and a reachable local Ollama
for `check_booking.py` and `check_guide_latency.py`. Run `check_eval.py` separately for scenario evidence.

## Remaining validation

- The browser uses locale and an explicit language override. There is no automatic mid-call language
  switching. The 18-second inactivity check and explicit communication cues do not diagnose a cough,
  low voice, slurring or a silent emergency. Validate with diverse speakers, background noise, assistive
  devices and clinician-reviewed test cases. Review emergency wording, timeouts and lost callers locally.
- Repeat spoken journeys with the chosen recognizer and synthesizer, two humans on separate devices,
  the intended carrier, pager, SMS and email providers, and hospital-approved integrations. Confirm
  the reschedule code path and actual delivery. No paid speech credits were used to run this pass.
- Run a sustained concurrency and network failure exercise. Verify standby recovery, browser audio
  permissions, alert fatigue, role boundaries, retention, restore consistency and capacity on target hardware.
  Do not use real patient records until the hospital has signed off on the workflow and safeguards.
