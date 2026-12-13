# Phase 3 voice and telephony validation

13 December 2026 · `integrate/pro-iron-consolidation` · base `e408674` plus local changes. Synthetic data only.

**Decision** — ready for a credentialed demo-host test. End-to-end speech and inbound telephone acceptance remain open. No deployment, public webhook, push or merge was performed.

## Measured locally

Windows ran native PostgreSQL, the FastAPI app, Ollama 0.40.22 with Qwen 3.5 4B, LiveKit Server 1.13.11 and Chrome. The API used disposable schemas. Native Ollama was left listening on loopback port 11434 with its model cache on the G drive. The temporary API and LiveKit servers shut down after each check. The machine lacked Docker and a usable Ubuntu WSL startup. There was no configured Sarvam key or Twilio number on this checkout. The native API fixture used a Windows selector loop because psycopg failed on the default proactor loop. Compose uses Linux. Native management requests can now use `LIVEKIT_API_URL`. Compose keeps its existing internal default.

| Evidence | Result | Limits |
|---|---|---|
| PostgreSQL API regressions | 185 passed in 424.619 s. Routing fixtures 105/105, including 22 urgent examples. | Controlled model, synthetic services. The retry test logged an email delay and the synthetic visit server logged expected 404s. Starlette warned about the test client's HTTP dependency. |
| Real Ollama, API text | Both English and Hindi replays passed. Booking integration checks passed, including contention, replay, access controls, urgent interruption and confirmed cancellation. | Deterministic commands bypass inference. Tests supplied verified synthetic identities and staged a same-day visit in SQL. |
| Real Ollama, guide | Expected audited fact and language on 18/18 fixed questions across six topics and English, Hindi and Hinglish, up from 1/18. Final median API turn 9.37 s, range 4.68–11.62 s with concurrent tests. The preceding run also passed at a median 8.14 s. | Small fixed set used during tuning. No speech recognition, synthesis or network latency to a handset. Too slow to assume fluid conversation. |
| Appointment controls | Three focused tests passed on the real-classifier configuration. Cancellation survives verification and replay, a changed slot invalidates confirmation, and reminders deliver once when due. Two extra English/Hindi digit-word replays matched the new cancellation prompts and database state. | Demo inbox only. These five cases used text. The three focused tests invoked the classifier once in total. |
| Browser | Production build passed. Lookup without a patient number passed with Chrome and the API. Timeline passed with HTTP/SSE fixtures. | Simulated mail. Vite warned about a chunk above 500 kB. |
| LiveKit in Chrome | Two integration runs passed, each with 7/7 audio directions. The isolated redesign snapshot `a29a133` also passed 7/7. | Three browser contexts on one computer. Synthetic microphone tones and API text turns, no speech worker in these runs. |
| Voice tests | 22 passed, including simulated cancellation authorization and timing assertions. | No Sarvam traffic. |
| Phone gateway | Unsigned POST and media requests rejected. A consumed ticket could not reopen the call. Signed synthetic webhook, TwiML, stream ticket, real WebSocket and 8 kHz mono µ-law crossed LiveKit both ways. Hangup closed the call and subsequent turns were refused. | In-process simulated carrier with a temporary signing key and text handoff. No handset, public TLS, Twilio delivery or spoken barge-in. |

Two additional questions, “What should I bring?” and “What should I bring to the visit?”, initially returned referral-specific advice and an abstention respectively. Excluding unsupported visit types produced the approved general preparation source on both replays. The helicopter landing pad and monthly parking pass questions both abstained. The browser check previously accepted only the legacy checklist. Its new matcher accepted both published general checklists and rejected a wrong version and referral paperwork in a local fixture check. The full browser speech test remains pending.

The guide previously asked Qwen to regenerate a passage verbatim. Failures included timeouts, wrong selections and a false urgency classification. Qwen now selects an integer from the ranked approved passages, with zero for abstention. The API returns the original PostgreSQL text and records its version and section. Invalid IDs abstain. Conflict checking precedes removal of overlapping general documents for a follow-up checklist. Whole facility questions can bypass the intent classifier after the urgent and staff checks. Mixed distress still interrupts.

### Audio observations

In the second integration run, browser trigger to remote analyser detection took **90–176 ms** (median 114 ms), including automation overhead. Listen Live received caller audio without opening the supervisor microphone and displayed the caller notice. Join Call, nurse takeover and supervisor takeover each passed both directions. A Hinglish urgent disclosure entered through `/internal/turn`. Nurse mute to loss took 1.92 s, unmute to reconnection 2.38 s and departure to supervisor fallback 16.72 s. Booking stayed suppressed during takeover and after resolution until explicit hand-back. This tests track mute recovery and a voluntary leave. Network partition, physical microphone failure and separate devices still need testing.

A separate real LiveKit AgentSession played prerecorded speech through the reception worker's media callbacks. On the first loaded run interruption took 557 ms and the initial silence assertion failed. With a two-second observation window, two reruns interrupted the handle in 275 and 228 ms. The last audible frames reached the caller 342 and 298 ms after staff microphone publication started. The wider observation window does not establish a guaranteed 500 ms cutoff. The Python LiveKit SDK logged unknown FFI handle warnings on teardown. Repeat under sustained load.

### Reproduce the local checks

From `services/api` in Git Bash on this machine, using the existing private test environment and running native Ollama. The scripts under `/g/work/phase3-e408674` are machine-local fixtures outside Git. They start temporary servers or wrap the listed tests. Use the Compose instructions below on a different machine.

```bash
source /g/work/test-env.sh
export PYTHONUTF8=1 OLLAMA_URL=http://127.0.0.1:11434
py=/g/work/venv-vocura/Scripts/python
"$py" -m unittest discover -q
"$py" check_routing.py
"$py" check_browser_lookup.py
"$py" check_booking.py
export VOCURA_TEST_LIVE_QWEN=1
"$py" /g/work/phase3-e408674/measure.py
"$py" /g/work/phase3-e408674/lifecycle.py
"$py" /g/work/phase3-e408674/cancel.py
"$py" /g/work/phase3-e408674/guide_extra.py
"$py" /g/work/phase3-e408674/stack.py chrome phone interrupt
"$py" /g/work/phase3-e408674/stack.py redesign
```

From the repository root in PowerShell, with installed dependencies.

```powershell
npm.cmd run build --prefix apps/web
node tests/browser/timeline.mjs
Push-Location services/voice
G:/work/venv-voice/Scripts/python -B -X utf8 -m unittest discover -q
Pop-Location
```

### Frontend coordination

The redesign snapshot contains `e408674`. Its exported web sources built using the existing installed dependencies, with no manifest changes. The test uses the actual patient and staff screens, their accessible button and status text, `.active-calls li`, `li[data-call]` and `audio[data-speaker]`. Preserve call identity, remote audio attachment, caller disclosure and microphone permissions when updating the layout. Rerun the browser test after changes to these controls. The snapshot test used a separate copy and left the redesign worktree untouched. Later redesign commits, including `2e99f4e`, were outside this test.

## Credentialed Windows host

Use a disposable demo database and the checkout containing these local fixes. A clean pull of `e408674` alone will omit them. On a separate clean checkout at that commit, validate the local transfer file with `git apply --check PATH/phase3.patch` and then use `git apply PATH/phase3.patch`. Skip this if the working changes are already present. Do not paste keys, codes, passwords or expanded Compose output into a report. Keep the ignored `.env` and any TLS keys on the host. Share only its reachable workspace path for the next validation run.

1. Start Docker Desktop in Linux container mode and start [Ollama on Windows](https://docs.ollama.com/windows). In PowerShell from the repository root run the following. On first setup choose Sarvam and enter its key at the hidden prompt. With an existing `.env`, check `STT_PROVIDER=sarvam`, `SARVAM_API_KEY`, named accounts and the WSL adapter address in `VOCURA_MEDIA_IP` locally. The configuration script preserves existing settings.

```powershell
docker info --format '{{.OSType}}'
docker compose version
ollama pull qwen3.5:4b
ollama run qwen3.5:4b "Reply OK"
powershell -ExecutionPolicy Bypass -File .\Configure.ps1
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose exec -T voice python check_speech.py
docker compose exec -T api python check_booking.py
docker compose exec -T api python check_bilingual.py
docker compose exec -T -e VOCURA_TEST_LIVE_QWEN=1 api python -m unittest test_hospital_guide.HospitalGuideTests.test_first_ranked_passage_across_languages -v
```

2. Require a healthy worker and a matching Saaras final transcript from the Bulbul sample before attempting speech. If Ollama works locally but the API cannot reach it, check `OLLAMA_URL` (default `http://host.docker.internal:11434`), listener and firewall scope. Keep internal services private.
3. Run `docker compose exec api python accounts.py demo_nurse triage_nurse` once. Sign in at `http://localhost:5173/staff` with the supervisor login. Save that nurse under **Triage coverage**. Use separate browser profiles. Set session variables `TEST_NURSE_LOGIN` and `TEST_NURSE_PASSWORD` for that nurse, `TEST_SUPERVISOR_LOGIN` and `TEST_SUPERVISOR_PASSWORD` for the supervisor, and `TEST_STAFF_LOGIN` and `TEST_STAFF_PASSWORD` for reception through a local credential manager. Keep `TEST_API_URL` unset for Compose. The browser probe uses Docker exec to reach the internal turn endpoint. The native alternative needs a trusted local `TEST_API_URL`, `SERVICE_TOKEN` and `TEST_WEB_URL`.
4. Install Chrome and Node 20+ on the host. Run the following modes separately with no other active testers. All except the supervision probe require speech quota. Use the demo mailbox for the registry test.

```powershell
npm.cmd ci --prefix tests/browser
node tests/browser/live-supervision.mjs
node tests/browser/check.mjs
node tests/browser/check_registry.mjs
foreach ($mode in 'CHECK_HINDI','CHECK_URGENT','CHECK_RAG') {
    Set-Item "Env:$mode" '1'
    try {
        node tests/browser/check.mjs
        if ($LASTEXITCODE) { throw "Failed $mode" }
    } finally { Remove-Item "Env:$mode" }
}
```

5. In Chrome open `http://localhost:5173/`, enable the microphone and wear headphones. Check the opening and monitoring notice. Ask “When does the eye clinic open?” and “What should I bring?” before identification. Check that sourced answers produce no appointment. Use “I am a new patient”, “Call me Rima”, “First consultation”, “No”, “Confirm”. Request the Eye Clinic, correct the time and explicitly confirm. Verify one staff row and one confirmation. Use [the detailed journeys](DEMO_RUNBOOK.md#quick-reception-replay) to resume intake, verify a returning caller and check messages before and after a reminder falls due. Use a separate appointment for cancellation. Decline once, then repeat the request, verify, check the exact time and confirm cancellation. Use a different same-day appointment for check-in, queue, staff completion, callback assignment and closure.
6. For automated provider-driven calls, set `TEST_IDENTITY_RECORD` to the same synthetic identity used to enroll that patient. Run the following using fresh upcoming and same-day references as indicated. The cancellation stage **cancels** its disposable booking. Repeat in Hindi with new fixtures.

```powershell
$authArgs = @('-e','TEST_STAFF_LOGIN','-e','TEST_STAFF_PASSWORD','-e','TEST_SUPERVISOR_LOGIN','-e','TEST_SUPERVISOR_PASSWORD','-e','TEST_IDENTITY_RECORD')
docker compose exec -T @authArgs voice python check_journey.py --language en-IN --resume
docker compose exec -T @authArgs voice python check_journey.py --language en-IN --stage return --reference $env:VOCURA_TEST_REF
docker compose exec -T @authArgs voice python check_journey.py --language en-IN --stage cancel --reference $env:VOCURA_CANCEL_REF
docker compose exec -T @authArgs voice python check_journey.py --language en-IN --stage onsite --reference $env:VOCURA_TODAY_REF
docker compose exec -T @authArgs -e TEST_NURSE_LOGIN -e TEST_NURSE_PASSWORD voice python check_journey.py --language hi-IN --urgent --wait-fallback
```

7. Run [the two-device handoff procedure](DEMO_RUNBOOK.md#validate-supervisor-audio-on-two-devices) with consenting participants. Interrupt verification with “Mujhe saans nahi aa rahi”. Listen for acknowledgment, distinguish assignment and acceptance from an audible connection, test reconnect within 15 seconds of detected loss, then leave long enough for fallback. Separately test acceptance without a microphone for the 90-second fallback. Verify no routine processing until resolution and explicit hand-back. Exchange fresh phrases in both directions. Confirm caller notices and check the supervisor timeline.
8. Record task successes over attempts, wrong or duplicate actions, speech errors, interruptions and bidirectional phrase checks separately for English, Hindi, browser and handset. The journey harness estimates input WAV end to the first above-threshold received agent frame using the sender queue, excluding synthetic input generation and appended silence. Report median and p95 with sample size. This includes possible silence in the WAV and is separate from physical speaker latency. Never save verification audio, codes or raw transcripts in results.

## Twilio inbound test

1. Start with the local signed carrier simulator. It generates its own test signing key. Run the WAV version only after the worker passes the provider check. That version speaks over the greeting and requires a playback-clear event.

```powershell
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD voice python check_phone.py --media-only
docker compose cp tests/browser/handoff.wav voice:/tmp/phone-handoff.wav
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD voice python check_phone.py /tmp/phone-handoff.wav
```

2. For an actual call, obtain a voice-enabled Twilio number and its owning account's Auth Token. Store `TWILIO_AUTH_TOKEN`, `PHONE_PUBLIC_ORIGIN=https://your-public-host` (origin only) and `PHONE_LANGUAGE=en-IN` or `hi-IN` locally. The inbound bridge uses [bidirectional Media Streams](https://www.twilio.com/docs/voice/media-streams) and [Connect/Stream](https://www.twilio.com/docs/voice/twiml/stream). It needs neither a SIP trunk nor a REST Account SID to answer this webhook. It does not originate outbound calls.
3. Run `docker compose -f compose.yaml -f compose.phone.yaml up -d --build`. Configure a trusted public TLS reverse proxy to forward only HTTPS POST `/phone/incoming` and WebSocket upgrade `/phone/media` to `127.0.0.1:8090`. Preserve the original signed URL, form data and `X-Twilio-Signature`. Keep private APIs and the dashboard off the public endpoint. Use one gateway instance because the 60-second single-use ticket is held in memory. Calls have a 15-minute limit.
4. In the number's voice settings, choose **A call comes in → Webhook → HTTP POST** and enter the exact public URL ending in `/phone/incoming`. Expect TwiML pointing to `wss://your-public-host/phone/media`. Call from a consenting test handset. Verify greeting, interruption clearing stale speech, public enquiry, explicit booking and a staff transfer with two-way phrase exchange. Confirm the staff join tone, that caller ID alone grants no access, and that hangup releases capacity. Record results separately from simulation. Restore the previous number routing after the test.

## Files to review

- `services/api/knowledge.py`, `main.py`, `active_calls.py`, `triage.py` and `.env.example` cover grounded selection, routing and the native LiveKit management URL.
- `services/api/test_audit.py`, `test_hospital_guide.py` and `test_knowledge.py` cover provenance, visit type, facility routing and invalid selections.
- `services/voice/check_phone.py`, `check_journey.py` and `test_journey_probe.py` cover bridge isolation, cancellation, timing and transcript protection in timeout messages.
- `tests/browser/live-supervision.mjs` and `check.mjs` cover supervision media and matching each approved preparation response to its version and section.
- `README.md` links to this validation report.
