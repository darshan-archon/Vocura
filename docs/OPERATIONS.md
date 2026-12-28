# Operating Vocura: the long reference

This was the README until 23 December 2026. It was written over several weeks, so parts describe earlier versions. For
what Vocura is and how to start it, read the [README](../README.md) first. Commands below run from the repository root.

For the local contextual candidate, see the [field engineering report](FIELD_ENGINEERING.md) and [isolated test guide](../tests/field_eval/README.md). The synthetic stage uses local speech and separate credentials. It needs no Sarvam key.

[Finding a doctor, registering and changing a visit](DOCTOR_CHOICE.md) covers the connected
hospital. Try “Which doctor should I see?” followed by “hearing test”, or ask for a doctor
by name. The directory is public. Booking still requires identification and a separate confirmation.
See [concurrent calls and capacity tests](CAPACITY.md) before changing line limits.
On the measured local host, three ordinary lines and five warm voice workers left room for urgent
traffic. The five-room test used over 7 GiB in the voice container. English fallback remains slow.

[Indian English, overlap and distress checks](OVERLAP.md) covers the matched speech study,
automatic check-ins, booking consent, and what still needs physical devices. Run
`python tests/check_running_release.py` before demonstrating a running Compose stack.

[Hinglish setup and measured fallback behavior](HINGLISH.md) covers optional
Sarvam recognition on both call languages, cumulative credit limits and local recovery.

[Hindi, Hinglish and false-alert results](SPEECH_EVALUATION.md) includes the public speech sources, local decoder choices, and alert regressions.

[Run the free voice and communication checks](OFFLINE_CHECKS.md) to test English, Hindi, mixed speech, registration, handoff and recovery in an isolated local stack. The optional audio check can ask a caller to respond and request staff review if they cannot. It is experimental and disabled by default. [Latest scenario evidence](EVALUATION.md#offline-verification).

See the [18 December recovery and verification notes](RECOVERY_PASS.md) for the current handoff protocol, deployment steps, test boundaries and outstanding checks.

Vocura is a bilingual (English and Hindi) voice receptionist for a hospital outpatient desk: it registers new patients, books, reschedules and cancels appointments, answers from reviewed hospital guides, reports queue, bill and report status after verification, and hands urgent or unclear calls to hospital staff at once: every staff desk is alerted, and the first to accept takes the call. The [conversation engine](CONVERSATION_V2.md) uses local AI for intent, public information requests and follow-up questions. The API enforces safety, verification, permissions and appointment changes. Synthetic data only, not clinically validated.

- [Architecture](ARCHITECTURE.md): the parts, how each caller turn is decided, where the AI is and is not.
- [Hospital system](HOSPITAL_SYSTEM.md): the hospital's own records, front-office screens (http://localhost:8100) and the API Vocura books through.
- [Product brief](PRODUCT_BRIEF.md): target user, one-department pilot, deployment, costs to measure, path to production.
- [Integration contract](INTEGRATION.md): endpoints, turn and outcome shapes, staff event cursor, accept grant, handoff vocabulary.
- [Demo runbook](DEMO_RUNBOOK.md): the three required demos and in-hospital coordination, with what was verified and what needs the stack.
- [Phase 3 validation](PHASE3_VALIDATION.md) covers real Qwen results, browser audio checks, the simulated telephone bridge and the credentialed test procedure. See [latency and interruption measurements](PHASE3_PERFORMANCE.md) for the follow-up.
- [Evaluation index](EVALUATION.md): requirement index, scenario matrix, measured results, limitations, and the [live evaluation](EVALUATION.md#live-evaluation-connected-to-the-hospital-system) of 65 spoken calls (`tests/live/run.sh`). [Consolidation record](CONSOLIDATION.md): what changed on this branch and how it was verified.
- [.env.example](../.env.example): deployment settings and example placeholders.

Local Windows demo for a synthetic outpatient. The patient chooses the next available general medicine slot in India time. The voice path depends on STT_PROVIDER. Hybrid uses Saaras v4 with local recovery and Piper. Streaming Sarvam uses Saaras v4 and Bulbul v4 (v3 as the fallback). Local mode uses local recognition and Piper. All three use LiveKit, FastAPI and PostgreSQL. Ambiguous turns can use local Qwen through Ollama. The React staff console receives confirmed appointments through authenticated server-sent events.

## Run from this directory in PowerShell

1. Start Docker Desktop in Linux container mode. Run `docker info --format '{{.OSType}}'` and `docker compose version`. The engine should report linux.
2. Start Ollama. Run `ollama pull qwen2.5:3b` and `ollama run qwen2.5:3b "Reply with OK"`. Keep Ollama running.
3. Run `powershell -ExecutionPolicy Bypass -File .\Configure.ps1`. Enter your Sarvam key in the hidden prompt. Use the account with Saaras streaming and Bulbul access. This creates a local ignored .env and random service credentials. Protect that file as a password file.
4. Run `docker compose up --build -d` and `docker compose ps`. The worker downloads its VAD assets during the build.
5. Run `docker compose exec -T api python check_booking.py` for the booking, staff authentication, consent, scheduling and visit integration checks in an isolated schema. Explicit booking requests use deterministic routing. Ambiguous requests use Ollama. If Ollama is unreachable, verify Docker Desktop host networking, Ollama's listen address and Windows firewall scope.
6. Open http://localhost:5173/staff in one tab. The console has its own sign-in screen: enter RECEPTION_LOGIN and RECEPTION_PASSWORD from .env (with `DEV_NO_PASSWORD=1`, pick the Reception desk card instead). Each tab keeps its own sign-in, so a supervisor and a nurse can work side by side. Then open http://localhost:5173/ in another tab. Use the microphone permission prompt and headphones. Say “Book the next available appointment.” Listen to the offered date and time. The staff view should still be empty on a new database. Say “Yes, confirm.” Match the spoken reference with the new staff row. Repeat the confirmation and reload the staff tab. The same reference should appear once.
7. Run `docker compose stop` when finished. Appointments persist in the named PostgreSQL volume.

## Traceability and verification checks

The unittest suite and restart check use disposable PostgreSQL schemas. The evaluation runner also includes direct function and routing checks. Each is shown in its compose form and its native form, run from `services/api` (or `services/voice`) with the `.env` values exported (PG*, SERVICE_TOKEN, the staff logins, LIVEKIT_API_KEY and LIVEKIT_API_SECRET). The native speech check needs the voice requirements installed.

| Check | Compose | Native |
|---|---|---|
| Unit and API suite, on both conversation engines | `docker exec -w /app vqeval-api-1 python run_tests.py` in the isolated stack (see the [README](../README.md#tests)) | needs its own PostgreSQL; use the container |
| Requirement-traced scenarios as JSON rows and summary (needs no Ollama, LiveKit or speech) | `docker compose exec -T api python check_eval.py --output /tmp/eval.json` | `python check_eval.py --output eval.json` |
| Process restart and cross-call continuity (starts its own uvicorn on a disposable schema, restarts it) | `docker compose exec -T api python check_restart.py` | `python check_restart.py` |
| Routing fixtures | `docker compose exec -T api python check_routing.py` | `python check_routing.py` |
| Prepare local speech models, once, to a folder with about 0.6 GB free | `python services/voice/prepare_models.py --output <folder>` on the host (compose never downloads) | same |
| Local speech loop (Piper to Whisper, English and Hindi) | `docker compose exec -T voice python check_local_speech.py` | `$env:SPEECH_MODELS="<folder>"` then `python check_local_speech.py` |

`check_eval.py` prints `{case, req, category, mode, outcome, observation}` rows and a summary, exits non-zero on any FAIL, and lists browser, live-audio, carrier and handset scenarios as `NOT RUN` with their prerequisites. `--case ID` (repeatable) runs a subset and `--skip-restart` marks the selected subprocess cases as `NOT RUN`.

## Scope and troubleshooting

The patient and staff pages bind to localhost. LiveKit media binds to the Windows WSL virtual adapter using ICE Lite. If the virtual adapter address changes after reboot, update VOCURA_MEDIA_IP in .env to the IPv4 address reported by `Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -like '*WSL*'`, then run `docker compose up -d`.

For an independent provider check, run `docker compose exec -T voice python check_speech.py`. It synthesizes one booking phrase with streaming Bulbul and sends that audio to streaming Saaras. A pass requires a matching final transcript.

## Optional offline speech (local provider)

`STT_PROVIDER=sarvam` (default) uses Sarvam Saaras and Bulbul and needs `SARVAM_API_KEY` (`SARVAM_API_KEY_2` and `_3` are optional spares, used when one runs out of credit). `STT_PROVIDER=local` runs faster-whisper (small, int8, CPU) for recognition and Piper for speech on the worker, with no cloud call and no Sarvam key. Interim recognition: only the Sarvam configuration can emit interim transcripts. The local recognizer is final-only (`interim_results=False`), and the worker acts on final turns only either way. Hindi recognition with Whisper small is weak. The Hindi Piper voice (pratham) is noncommercial licence. Piper synthesis is not streamed, so the first audio waits for the whole reply.

Models are never downloaded by the build or by compose. Fetch them once, on purpose, to a folder with room to spare (about 0.6 GB):

1. `python services/voice/prepare_models.py --output <models folder>` (pinned revisions, sha256 checked), for example `G:\work\speech-models`.
2. Set `STT_PROVIDER=local` and `SPEECH_MODELS_DIR=<models folder>` in .env (Configure.ps1 asks for both when you choose local). Compose mounts that folder read-only at `/models`.
3. `docker compose up --build -d`, then `docker compose exec -T voice python check_local_speech.py` to run Piper to Whisper for one English and one Hindi phrase and print transcripts, timings and capabilities.

If the folder or files are missing, or the key is missing for sarvam, the worker exits at start with a message naming the fix.

Choose English or हिन्दी on the patient page before starting the call. The choice controls recognition, spoken replies and captions for the call. In Hindi, say “मैं नया मरीज हूँ” to register, “पुष्टि करें” to confirm a proposed action, or “स्टाफ से बात कराएँ” for staff. On a later call, “मेरा अपॉइंटमेंट बदलें” starts verified rescheduling. For same-day arrival, say “मेरा चेक इन करें”. After a completed visit, say “फॉलो अप”. A new booking receipt includes a synthetic patient number and appointment reference. For a return call, a staff member opens **Caller verification** on the dashboard, enters the appointment reference and reviewed identity record ID, and chooses the permitted scope. Proxy access also requires a reviewed consent record ID. Staff deliver the displayed six-digit code through the verified contact channel. Record review and code delivery are manual in this demo.

On a new call, say “Reschedule my appointment” or “Check my appointment,” then speak the patient number and code one digit at a time. A code can be redeemed on one call and expires ten minutes after issuance. Staff can revoke it during the call. Three unsuccessful attempts with a recognized patient number lock verification for that number across calls for the remainder of its ten-minute attempt window. Three failed attempts on a single call also lock that call. A view-only proxy can hear the authorized slot. With rescheduling permission, the receptionist offers a replacement and changes the booking after “Yes, confirm.” Staff see the new time under the original reference.

During an offered booking, say “I have chest pain and need help” to exercise urgent triage. Booking pauses. Every staff desk turns red and chimes; the first to accept takes the call. If that person's microphone has not connected within 90 seconds, the call goes back to every desk, and if nobody accepts within a minute, staff phones are alerted. The caller sees transfer updates and hears the fallback. Use synthetic callers for these checks.

If the room connects but the receptionist stays silent, inspect `docker compose logs --tail 60 voice` locally for worker registration, provider authentication or quota errors. If speech works but no slot is offered, run the backend check. Do not share .env or expanded Compose configuration. A passing backend check does not verify the microphone or provider speech path.

## Guided registration and staff transfer

The staff console refreshes **Live calls** every two seconds. Each connected caller has a short call ID, language and conversation stage. Any desk can follow registration, verification, booking, visit follow-up and staff handoff, and the **Calls** page keeps every finished call with its transcript. A caller drops off the list after disconnecting, even if a worker or staff member stays in the room. An unavailable live feed shows a reconnecting status.

Say “I am a new patient” to start a synthetic registration. Give a demo preferred name, choose a first consultation or referral, and state whether you want assistance on arrival. The receptionist reads the intake back. Say “change details,” “cancel,” or “yes confirm.” After confirming, ask to book a slot. The booking uses the same patient number and the dashboard shows the visit type and arrival assistance. The original quick-booking and verified return paths are also available. An unfinished intake has a draft reference and can continue on a verified later call. Staff review possible duplicate records.

Say “speak to staff” during any active workflow. Explicit distress interrupts immediately. Other free-form speech passes through the local intent model before verification, knowledge lookup or appointment changes. If screening fails, the call goes to staff. Exact confirmations and numeric verification replies use local rules. Staff see the reason, urgency, workflow summary and available operational context. The handoff omits the transcript, preferred name and verification code. A waiting caller can raise the priority of an existing request.

Run the database-backed feature checks with `run_tests.py` in the isolated stack (see the [README](../README.md#tests)). They use isolated schemas and a controlled intent model. The separate `check_booking.py` command exercises the actual local Qwen model.

## Continue the patient journey

- **Resume registration.** The first call gives the patient a D-number. “Save my intake” repeats it. In **Caller verification**, staff enter that reference, review the patient's identity and choose **Resume intake and book first visit**. Staff give the patient number and one-time code through the verified contact channel. On a new call say “Resume my intake” and speak both numbers. The first unanswered question or pending review returns. After confirmation, book on that call. Another verified recovery transfers control of the draft.
- **Confirmations and reminders.** The PostgreSQL mock inbox gets a booking confirmation or time-change notice in the booking transaction. The API checks due reminders every 15 seconds. Reminders are scheduled 24 hours before the visit or at booking for shorter lead times. Rescheduling replaces the previous messages. Checked-in and past appointments receive no new reminders. On a later call, the patient can say “Read my messages” and use a staff-issued appointment viewing code. Delivery is local to the synthetic inbox.
- **Arrival and queue.** Staff issue a patient-only **Manage visit and follow-up** code using the booking reference. On the appointment date in India time, say “Check me in”, verify, then say “Yes confirm”. “Queue status” gives the number of waiting patients ahead in general medicine. Staff use **Start visit** and **Complete visit** on the dashboard.
- **Post-visit follow-up.** Once staff complete the visit, the patient can use a fresh visit code on a later call and say “Follow up on my visit”. “Request a callback” creates a staff task. “Cancel callback” withdraws it. Staff manually make the call and mark it handled. Clinical concerns continue through the escalation path.
- **Billing and report status.** Staff record a verified administrative status under **Visit desk**, in **Verified record status**. The patient requests a **Read billing and report status** code and asks “What is my bill status?” or “Where is my report?”. The response uses the latest recorded status. Missing records direct the caller to reception. This demo stores status labels only.

## Replay the browser checks

### Bilingual spoken journeys

Run `docker compose exec -T api python check_bilingual.py` for an API replay in both languages using the local intent model and an isolated PostgreSQL schema. This covers resumed intake, booking, check-in, queue position, follow-up, and record status.

On a disposable demo stack, set `TEST_STAFF_LOGIN` and `TEST_STAFF_PASSWORD` to one disposable staff login and `TEST_SUPERVISOR_LOGIN` and `TEST_SUPERVISOR_PASSWORD` to a second one (every login has the same desk; the variable names are kept from earlier versions). When reusing a booking from a resumed intake, set `TEST_IDENTITY_RECORD` to the synthetic identity record printed by that run. The voice harness generates synthetic microphone audio, receives captions and audio through LiveKit, and uses authenticated staff actions for verification and visit updates.

```powershell
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD -e TEST_SUPERVISOR_LOGIN -e TEST_SUPERVISOR_PASSWORD -e TEST_IDENTITY_RECORD voice python check_journey.py --language hi-IN --resume
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD -e TEST_SUPERVISOR_LOGIN -e TEST_SUPERVISOR_PASSWORD -e TEST_IDENTITY_RECORD voice python check_journey.py --language hi-IN --reference $env:VOCURA_TEST_REF --stage return
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD -e TEST_SUPERVISOR_LOGIN -e TEST_SUPERVISOR_PASSWORD -e TEST_IDENTITY_RECORD voice python check_journey.py --language hi-IN --reference $env:VOCURA_TODAY_REF --stage onsite
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD -e TEST_SUPERVISOR_LOGIN -e TEST_SUPERVISOR_PASSWORD -e TEST_NURSE_LOGIN -e TEST_NURSE_PASSWORD voice python check_journey.py --language hi-IN --urgent --wait-fallback
```

Use the synthetic booking reference printed by the first check for `VOCURA_TEST_REF`. The on-site check needs a booked appointment dated today in India time. It checks in the caller, completes the visit, opens and closes a callback, and reads billing and report status. Use `--stage followup` to continue with a completed visit that has an open follow-up offer, or `--stage records` to replay only the record-status call. Repeat with `en-IN` and separate synthetic bookings for English.

### Browser microphone and staff dashboard

With the local stack running, use Windows Chrome, Node.js 20 or newer, and an account with sufficient speech-provider quota. From the project directory run `npm ci --prefix tests/browser`. These checks open two browser pages and send synthetic microphone audio through the configured speech services. Running `node tests/browser/check.mjs` with no mode selected first creates a synthetic booking. For the access checks, set `VOCURA_TEST_REF` to the reference of a disposable **upcoming** synthetic booking. The patient check reschedules that booking.

```powershell
$env:CHECK_URGENT = '1'
node tests/browser/check.mjs
Remove-Item Env:CHECK_URGENT

$env:VOCURA_TEST_REF = Read-Host 'Upcoming synthetic appointment reference'
$env:CHECK_RETURN = '1'
node tests/browser/check.mjs
Remove-Item Env:CHECK_RETURN

$env:CHECK_PROXY = '1'
node tests/browser/check.mjs
Remove-Item Env:CHECK_PROXY
```

The urgent check deliberately accepts the request from one desk without joining the room, waits for the 90-second fallback, then connects from another desk. The patient check exercises a wrong code, a staff-issued code and an explicitly confirmed reschedule. The proxy check exercises view-only access, refusal of a change, and revocation during the call. The separate API integration check covers cross-call lockout, expiry, contention and retry behavior.

## Safeguards for running with real staff

These are on by default. Each is covered by tests; none is a measured capacity figure.

- **Separate database logins.** The API and the hospital system each log in with their own account (`vocura_app`,
  `hospital_app`) that owns only its own database and is not a superuser. A one-shot `db-setup` service creates them at
  every `docker compose up` (services/db/setup.sh). Their passwords are `VOCURA_DB_PASSWORD` and `HOSPITAL_DB_PASSWORD`
  in `.env`; Configure.ps1 adds them to an existing `.env`. Scripts that read both databases run in the `tools` service:
  `docker compose run --rm tools seed_calls.py`. Demo follow-ups on the Messages page: the same with
  `seed_followups.py`. They use numbers no phone can have, so nothing is ever sent; `--remove` takes them out.
- **Backups.** The `backup` service dumps both databases at start-up and then every `BACKUP_EVERY_HOURS` (24) into
  `./backups`, keeping the newest `BACKUP_KEEP` (14). Check that the newest backups restore:
  `docker compose exec backup sh /setup/backup.sh verify`. Dumps are not encrypted: keep the folder on an encrypted disk
  and copy it off the machine. To replace a database from a dump, stop `api` and `hospital` first, then run
  `docker compose run --rm -e CONFIRM=yes backup sh /setup/backup.sh restore vocura vocura-<time>.dump`.
- **Restarts and health checks.** Every long-running service restarts on failure. The API (`/api/health`), the hospital
  (`/health`) and the web server are checked, and each health check also checks the database.
- **Other people in the room.** The voice service lets through the voice nearest the phone and leaves out people talking
  behind it. `VOCURA_NEAREST_VOICE=off` turns that off. It costs almost no processor time and downloads nothing.
- **Waiting in line, for browser and phone callers.** When every reception line is busy (`MAX_ACTIVE_CALLS`, 12) or
  too many calls started this minute (`MAX_CALLS_PER_MINUTE`, 20), the caller waits in line instead of being turned
  away. Lines are handed out one at a time under a database lock, so two API processes never give the same line twice.
  A browser caller sees their place and a rough wait; a phone caller hears it, with "press 1 for a call back, press 9
  if this is urgent". Every message says that waiting is not emergency help: "In a medical emergency, do not wait: call
  112". A caller who closes the page leaves the line within 20 seconds, a phone caller who hangs up at once (45 seconds
  if the carrier's hang-up notice is lost). After `QUEUE_MAX_WAIT_MINUTES` (5) the caller is asked to try again later;
  a phone caller is held at most 10 minutes. At most `QUEUE_MAX` (20) wait; the next caller is told the lines are full
  and to call 112 in an emergency.
- **Urgent callers go first.** A waiting caller who says it is urgent (the page's urgent button or 9 on the phone) moves
  to the front and may use one of `URGENT_RESERVE_LINES` (2) lines kept back for urgent calls. The call is marked for
  staff at once (the same handoff as urgent words on a call) and the receptionist opens by saying the hospital staff
  have been alerted to join, to stay on the line, and to dial 112 now in an emergency. Waiting is never described as
  a promise of medical help.
- **A phone caller's number is saved when the call starts**, from the phone network, so a caller who is cut off can be rung
  even if they never gave a number. Staff see it with the middle hidden on the live card, on the card of a call that ended
  early, and as **Call back** in the details of any finished call. It is deleted a day after the call. A withheld or foreign
  number is not saved. It is only a number to ring: it never identifies the patient.
- **Call-back requests** (`/api/staff/callbacks`). A waiting caller can leave a mobile number instead of waiting; staff
  can also add one. Each request has one owner at a time and moves queued → assigned → attempted → completed,
  unreachable or cancelled. Only "reached" completes it; a note never does. No answer, busy or a left message counts
  as a try and sets the next try 30 minutes, 2 hours, then 6 hours later; three tries, or a wrong number, close it as
  unreachable. Every step is in the call's audit trail, and the phone number is removed when the request closes.
  Post-visit follow-ups work the same way: "Left message" and "Unable to reach patient" count as tries and keep it
  open (three tries close it as "Not reached after 3 tries"); "Referred to reception" passes it to another staff member.
- **Messages: sent is not delivered.** A reminder the hospital accepted shows "queued at hospital"; it becomes
  "delivered" or "failed" only when the hospital reports what its SMS gateway said (`GET /messages/{id}` on the hospital
  API; the gateway posts receipts to `/messages/{id}/delivery`). A hospital outage is retried 1, 5, 15 and 60 minutes
  later; after 5 tries the message is marked failed for staff to see. A message the hospital refuses fails at once.
- **Sending real texts.** Set `SMS_GATEWAY_URL` (https only) and `SMS_GATEWAY_TOKEN` on the hospital service and every
  queued text, including the one-time codes, is posted to the hospital's SMS company as `{"id", "to", "text"}`
  (`services/hospital/sms.py`). Most companies need a small adapter for their own field names. Each text is sent once,
  retried up to five times if the company does not answer, and dropped when it is a day old (five minutes for a code).
  Left empty, as in the demo, texts stay on the Messages screen. Tested against a stand-in company, not a real one.
  The demo sends no SMS; its messages go out on WhatsApp (`docs/WHATSAPP.md`).
- **When a booking's answer is lost.** The caller hears that it is not confirmed yet and is asked whether to try again;
  a second try uses the first try's key, so it can never book twice. If they hang up, a background check asks the
  hospital: a visit that was made is confirmed by text, and one that was not puts "Call them back" in front of staff.
  `tests/faults` breaks the connection in thirteen scenarios and compares both databases.
- **The model's time budget.** The default `MODEL_TURN_SECONDS` budget is 14 seconds including ordinary
  dispatch time. Identical in-flight intent prompts can share one classification. Each caller still has
  a separate safety check, deadline, confirmation and transaction. Screens can wait beyond
  `MODEL_WAIT_SECONDS` (6) only while the model keeps answering within the turn budget. Each request
  gets at most `MODEL_TIMEOUT_SECONDS` (8). The CPU default is one request at a time
  (`MODEL_CONCURRENCY`). [Measure parallel capacity](RECEPTION_RECOVERY.md) before increasing it.
  The safety screen goes ahead of
  hospital-guide questions when both wait. A turn that cannot get the model in time goes the same way as a model that
  is down: a screening question goes to staff, and a guide question gets "I'm not sure". Urgent words are checked
  before the model and never wait for it. After `MODEL_BREAKER_FAILURES` (3) failures in a row the model is not asked
  for `MODEL_BREAKER_SECONDS` (15), so callers are not each kept waiting 8 seconds for a model that is down; one trial
  request then decides whether it is back. A timeout caused by a turn's own budget does not count as a failure.
- **No database transaction waits for the model.** A turn that needs the model leaves the database first (no row lock,
  no open transaction), asks the model, then comes back and finishes. If the turn already wrote to the hospital system,
  it asks the model in place instead, so the hospital write is never repeated.
- **Limits per caller.** One call may have at most `TURNS_PER_MINUTE` (20) turns a minute (more gets "please say that
  again, one request at a time") and `MODEL_CALLS_PER_CALL` (40) model answers in all (after that its screening goes to staff).
  New calls are limited per browser (`CALLS_PER_DEVICE_PER_MINUTE`, 4), per address (`CALLS_PER_ADDRESS_PER_MINUTE`,
  10) and per phone number (`CALLS_PER_NUMBER_PER_HOUR`, 6); the refusal says to call 112 in an emergency. Counters are
  kept in Postgres, so every API process shares them, and hold a keyed hash, not the number itself. Per-address limits
  only apply to public addresses: behind a proxy, list it in `TRUSTED_PROXIES` and have it send `X-Forwarded-For`
  (the web container's proxy does not yet). Urgent words, the urgent button and handoffs are never limited.
- **One process runs the background jobs.** Reminders, retention, the hospital sync and the other loops run only in
  the API process that holds a Postgres advisory lock; if it stops, another process takes over within
  `LEADER_RETRY_SECONDS` (10). Schema changes at start-up take a lock too, so two processes starting together do not
  apply them at once.
- **Database logins are bounded.** `vocura_app` may hold at most `VOCURA_DB_CONNECTIONS` (60) connections and
  `hospital_app` `HOSPITAL_DB_CONNECTIONS` (25), under Postgres's 100. For both, a transaction left idle is ended after
  30 seconds, a lock wait after 15 and a statement after 60 (services/db/setup.sh says how to undo these).
- **Status for operators.** `GET /api/staff/system` (staff) shows the database, model (breaker, places in use),
  hospital system and LiveKit, and whether this process runs the background jobs. `GET /internal/metrics` (service
  token) adds model and queue wait percentiles, database connections and the process's CPU and memory.
- **The password bypass is refused outside development.** `DEV_NO_PASSWORD=1` logs a warning at every start, and the
  API will not start with it when `VOCURA_ENV` is `production` or `pilot`. To remove it, delete the `DEV_NO_PASSWORD`
  line from `compose.override.yaml` and run `docker compose up -d api`.
- **Staff sign-in lockout.** Five wrong passwords for one account name within 15 minutes lock that name until the 15
  minutes have passed, even for the right password. The desk says so. Other accounts are not affected.
- **Transcripts are kept 30 days** (`TRANSCRIPT_DAYS`). After that, what was said on a call (both sides), the handoff
  summary and the staff write-up are removed; times, steps and booking references stay. Backups hold older copies
  until they are rotated out.
- **Patient search** in the hospital system uses trigram indexes, so a search by part of a name or the last digits of a
  phone number does not read the whole patients table.

- **Everyday lines skip the language model.** "Thank you", "11 AM", a mobile number read out, "Where can I park?",
  "Is the pharmacy open on Sunday?" and lines like them are made only of known words, so they are answered without
  waiting for the safety screen (natural.plain_reply, natural.facility_question). One word outside those lists, such
  as "dizzy", "bleeding" or "pain", sends the line through the screen as before, and urgent words are still checked
  first. Facility questions still go to the approved hospital guide, which may use the model to pick a passage.
- **The caller hears that the line is alive.** If a reply takes longer than 1.8 seconds, the receptionist says "One
  moment, please" ("एक पल रुकिए") once, then the reply.

### Measured on the development laptop (18 Dec 2026)

Measured on one Windows laptop (16 CPUs, Docker Desktop), the model on its CPU. These are not capacity figures:
re-measure on the machine you deploy to. Each simulated caller joins (waiting in line if needed), says "hello", a
health line the safety screen sends to the model, a hospital-guide question, and "thank you", then hangs up; every
model question is new, so nothing comes from model memory. "Before" is commit 1cc3b72 run the same way.

```powershell
docker compose exec -e MODEL_CONCURRENCY=1 api python check_load.py --callers 1,5,10,20 --model-delay 1 --model-parallel 1
docker compose exec api python check_load.py --real --callers 1,5
docker compose exec api python check_two_apis.py
```

**Stand-in model**: one second a request, one at a time (like a CPU-only model), `MODEL_CONCURRENCY=1`, 12 lines.

| Callers | Turn p50 / p95 / p99, after (before) | Turns/s | Screens sent to staff | DB connections, peak | Held open in a transaction while waiting |
| --- | --- | --- | --- | --- | --- |
| 1 | 1.07 / 2.09 / 2.09 s (1.03 / 2.03 / 2.03) | 0.92 (0.96) | 0 (0) | 1 (1) | 0 (1) |
| 5 | 5.02 / 10.07 / 10.07 s (5.01 / 9.03 / 9.03) | 1.04 (1.04) | 0 (0) | 1 (5) | 0 (5) |
| 10 | 1.10 / 10.03 / 10.04 s (1.05 / 9.03 / 9.04) | 2.61 (2.82) | 5 (5) | 2 or fewer (10) | 0 (10) |
| 20 | 1.06 / 10.03 / 10.04 s (1.07 / 9.03 / 9.03) | 3.16 (3.29) | 10 (11) | 2 (12) | 0 (12) |

At 20 callers, 8 waited in line (p50 10.4 s, p95 11.4 s; before 9.4 s and 11.4 s) and none was refused or errored. The
API process used about 11% of one core and 104 MB. "Held open" counts connections idle inside a transaction for more
than half a second: before, every caller waiting for the model held one, with its row lock, so 12 callers held 12.

**Real model** (qwen3.5:4b on the CPU, `MODEL_CONCURRENCY` 2): one caller, turn p50 3.6 s, p95 3.8 s (before 3.9 s
and 4.1 s); five callers, p50 4.2 s, p95 10.1 s (before 4.1 s and 10.8 s), 0.78 turns a second, 0 errors, DB
connections 2 (before 7), held open 0 (before 5). The model took 3.8 s a request at p50 and 7.6 s at p95 (two requests
share the CPU). "Thank you" stayed under 0.11 s throughout.

**Two API processes on one database** (check_two_apis.py): only one ran the background jobs; five waiting callers
asking both processes at once for three free lines got exactly three; when the leading process was killed the other
took over the jobs in 0.5 to 1.1 s. With the model returning errors, screening turns went to staff in 0.03 to 0.04 s
each, the breaker opened, urgent words still escalated in 0.02 s, and the breaker closed once the model answered.

These earlier measurements used a ten-second model budget. The current [load study](CAPACITY.md)
covers the longer budget, separate ordinary workers, repeated and distinct input, admission queue,
real local model and simultaneous voice rooms. CPU inference remains a limit. Unavailable screening
still leads to staff review. Keep the urgent and staff routes available under load.

Not pooling database connections is still deliberate: two connections served 20 callers above, and opening one costs
about 6 ms. Redis, Kafka and PgBouncer are not used: the queue, the limits and the leader lock are a few rows and
advisory locks in the Postgres that already holds the calls, at well under a hundred writes a second. Revisit when
several API hosts share one database or the connection count nears the role limits above.

Not done yet, and needed before real patient data: HTTPS for the staff desk, caller page and phone bridge; removing
`DEV_NO_PASSWORD` from `compose.override.yaml`; encrypting the backup folder; a proxy that forwards caller addresses
(for per-address limits); a contract with an SMS company (the sending side is ready, see "Sending real texts"); and agreements with
the speech, phone and hosting providers. docs/TECHNICAL_AUDIT.md lists the rest.

## Staff accounts and consent

On first startup the API provisions the two named accounts in the local environment file. Each login has its own salted password hash. There is one desk role: both logins, and any you add, get the same desk. Add a staff member with `docker compose exec api python accounts.py USERNAME create`. The command prompts for a password. Disable a login with `docker compose exec api python accounts.py USERNAME disable`.

For an existing installation created with the old shared staff password, run Configure.ps1 to add the four named-account settings before rebuilding. Issued codes from earlier proxy grants need a fresh consent review. On the staff desk, open **Manage recorded proxy consent**, enter the appointment reference, reviewed proxy identity, signed consent record and scope. The receptionist must match that record when issuing access. Withdrawing consent closes all linked grants, including active calls. Signature collection and verified delivery remain manual.

## Urgent handoff test

Sign in at `/staff` in two browser profiles (any two staff logins; every desk is the same).

1. Start a synthetic patient call. Interrupt booking with the urgent phrase above. Both desks turn red and chime. On one, choose **Accept and talk** and enable the microphone; the other stops ringing and shows who has the call. The patient status changes from **Staff accepted** to **Staff joined** when LiveKit confirms an active, unmuted microphone. Check both people can hear one another. Confirm the exchange in the audio dock before recording the outcome. If either side cannot hear, report failed audio to return the caller to every desk.
2. Repeat and accept without granting microphone access. After the join deadline and a monitor cycle the call goes back to every desk as **Waiting for staff** and the caller receives a transfer update. The other desk can join the call and press how it ended. The API checks the deadline even when every desk is closed.
3. Repeat without accepting. With `PAGER_URL` configured, check for a page without patient details after a minute and another at three minutes. Check receipt on a real device separately.

For the automated urgent browser or voice harness, set `TEST_NURSE_LOGIN` and `TEST_NURSE_PASSWORD` to a disposable second staff login (the names are kept from earlier versions). Pass both with `-e` when using Compose, along with the `TEST_SUPERVISOR_*` login. The browser urgent check accepts from one desk, leaves the room token unused, waits for fallback, and exercises pickup by another desk. A physical audio test requires two devices with a reachable media address.

For remote browsers, set PUBLIC_LIVEKIT_URL to the deployment's trusted WSS signaling endpoint. The public HTTPS frontend and advertised ICE media address also need to be reachable from both devices. Localhost is the default. Voice admission defaults to 12 open calls and 20 starts per minute, and sessions expire after 15 minutes.


## Two physical devices

For Android USB signaling, connect with a data cable, enable USB debugging, and authorize this PC. The phone and PC also need a shared reachable media network. Set VOCURA_MEDIA_IP for this run to the PC's Wi-Fi IPv4 address so that LiveKit advertises a candidate reachable by the phone. Keep signaling on localhost. Run:

```powershell
$env:VOCURA_MEDIA_IP = Read-Host 'PC Wi-Fi IPv4 address reachable from the phone'
docker compose up -d
adb devices -l
adb reverse tcp:5173 tcp:5173
adb reverse tcp:7880 tcp:7880
adb shell am start -a android.intent.action.VIEW -d http://localhost:5173/
```

Allow the phone microphone. Use the PC staff page with headphones. Verify an urgent request, answer on the PC, speak a different phrase in each direction, and compare exactly what each person heard. The media ports are TCP 7881 and UDP 7882. Run `adb reverse --remove tcp:5173` and `adb reverse --remove tcp:7880` after testing. Remove the temporary VOCURA_MEDIA_IP environment override and run Compose again to return to the usual local configuration.

For HTTPS on a trusted LAN set VOCURA_MEDIA_IP, VOCURA_TLS_CERT and VOCURA_TLS_KEY in the operator environment. Supply a certificate valid for the LAN hostname and trusted by both devices. Keep certificate keys outside the project. Start `docker compose -f compose.yaml -f compose.lan.yaml up -d --build`. Open https://HOST:5443 on both devices. The TLS listener proxies signaling at /media. This is a demo deployment.

## Current synthetic workflows

- Set clinic, date, time preference, visit type and synthetic name before calling. Calendar closures are set under Settings when the hospital system is not connected. Existing bookings remain available for staff follow-up after a clinic closes.
- Link a reviewed patient identity on the staff desk before issuing patient access. A verified return with fresh permission can resume an unexpired reschedule offer. Expired and contested offers are rechecked.
- A patient issued **Manage visit** access can ask for queue, bill, report availability, reminder status or follow-up. Cancellation requires a separate spoken confirmation. **Visit desk** is the staff entry point for status updates and follow-up requests.
- Booking, rescheduling and cancellation enqueue notices within the database transaction. Due notices go to a simulated inbox, with one receipt per notice. No real SMS or email is sent.
- Publish an approved version with the staff endpoint `POST /api/staff/guides` and withdraw it with `POST /api/staff/guides/{document_id}/{version}/withdraw`. Supply reviewed hospital content and permissions before real use.
- Run `docker compose exec -T api python check_routing.py` for the labeled multilingual text fixtures. Set CHECK_HINDI=1 to test the Hindi booking offer and urgent handoff in the voice browser harness. Run browser modes individually.

## Patient identification

Open **Patient identification** on the patient page or say “Am I already registered?” during a voice call. “I am a new patient” continues the existing guided voice intake and saved-draft workflow. Use the identification form before starting a call to register a contact-verified patient record, then book using the same patient number. Registration takes a name, date of birth and email. Existing patients enter their name and birth date and may include a patient number. Codes expire in ten minutes. A verified session can link to one call and use the same patient number for booking.

In **Patient registry desk**, reception compares possible matches and records the evidence for linking, approving a distinct patient, or closing the request. Linking sends a fresh code to the existing record's contact. Staff can enroll an older patient number from a reviewed hospital record. The local registry contains Vocura records.

On the local demo, staff open **Demo verification mailbox** using the request reference. For delivery to patients' real inboxes, configure an authorized STARTTLS relay with REGISTRY_SMTP_HOST, REGISTRY_SMTP_PORT and REGISTRY_MAIL_FROM. Set REGISTRY_SMTP_USER and REGISTRY_SMTP_PASSWORD if the relay requires authentication, then recreate the API service. Relay delivery retries until code expiry and keeps email-mode codes out of the demo mailbox.

Run `docker compose exec -T api python check_registry.py` for isolated database checks. With the local demo mailbox enabled, `node tests/browser/check_registry.mjs` exercises verified patient registration, lookup, staff review and spoken booking continuity through Chrome using synthetic contacts.

### Appointment choices and waitlist

After verifying under Patient identification, use Appointments to choose a doctor, date and time of day.
Book one of the three matching times or join the waitlist for another opening. On a call, ask to book an
appointment, ask in your own words ("the second one", "something later", "Friday morning"), or tap a time on the patient page, then say yes.
Say "join waitlist" to enroll with the call's preferences. Waitlist access requires verified registry identity.

Offers go to eligible patients in enrollment order. A slot is held for up to 15 minutes.
Check the verified Appointments panel or say "waitlist status" on a verified call, then
"accept waitlist offer" or "decline waitlist offer". Reception can view pending offers on its dashboard.
Declining or letting the offer expire ends that enrollment and releases the slot to the next match.
The demo delivers offers in Vocura. A patient returning later can verify again with the same record.

### Waiting for a full day (connected to the hospital)

When a caller asks for a day with no free time, Vocura offers the first free time after it, books that as a backup
and keeps the caller waiting for the day they wanted. A worker checks every 3 seconds. When a time opens on that day
(a cancellation or an unblocked time, at least an hour ahead, same department and time of day, the same doctor first),
it moves the appointment through the hospital's reschedule API and the hospital texts the patient. Moving or
cancelling the backup on a call ends the wait. The desk's Departments page lists who is waiting and who was moved.
While a caller asks about times, the caller page shows the doctor and free times as Vocura says them.

### A call that drops, and first-time callers

A returning browser or a phone number reported by the authenticated phone bridge can suggest continuity.
The server uses separate keyed digests for those channels. A match never verifies a person. A quiet call
does not count as a hang-up. Use the fresh-start control on a shared browser.

- An unresolved request that ended before communication was confirmed can alert staff again for up to two hours.
  Staff must review the original callback separately. Multiple people may share a device.
- For a recent completed action, the greeting asks the caller to check with staff before trying again.
  It does not read back an appointment, patient name or result.
- For an unfinished request within 30 minutes, the caller can choose whether to continue.
  Only after agreement can the clinic, a still-valid date and time preference carry over.
  Identity and live availability are checked again.

### Visit reminders and waitlist delivery

The verified patient Appointments panel shows the booked time, document checklist, preparation and
check-in desk. The reminder becomes due 24 hours before the visit, or immediately for a closer booking.
The confirmed replacement time gets a new reminder when a patient reschedules. Cancellation retires
the pending reminder. Staff edit the content under **Approved reminder guides**,
by clinic and visit type. Seeded guides are synthetic demo logistics. A booking without a recorded visit
type uses the clinic's general visit guide.

Reminders and active waitlist offers also use the verification SMTP settings described above when
a relay is configured and the patient has a registry email on file. Otherwise patients can check
Vocura directly. Failed email deliveries retry while the appointment or offer is current.
An email already accepted by the relay cannot be recalled.

### Lab reports, billing and callbacks

To run the two independent synthetic source systems with Vocura, use the normal configured
checkout and start it with the additional Compose file:

```powershell
docker compose -f compose.yaml -f compose.sources.yaml up -d --build
```

Book a synthetic visit, then substitute its actual reference in these commands. Each source
records its own UTC update timestamp and persists independently. Unseeded references return 404.

```powershell
docker compose -f compose.yaml -f compose.sources.yaml exec lab python /demo_source.py set V-0123456789 "Ready for collection"
docker compose -f compose.yaml -f compose.sources.yaml exec billing python /demo_source.py set V-0123456789 "Payment due"
```

Verify patient identity and use **Check report status** or **Check billing status** under Appointments,
or ask by voice with a status grant. To demonstrate an outage, first read the record, then stop
`lab` or `billing` using the same Compose files. Vocura identifies an unavailable source and shows
the last verified value and its original timestamp, or explains that no verified value is available.
Start the source again and check the record to refresh it.

For compatible external systems, omit the sources override and configure LAB_STATUS_URL and
BILLING_STATUS_URL independently. Vocura requests GET {base URL}/{visit reference}. Each adapter
expects JSON with a matching reference, status and timezone-qualified updated_at (ISO 8601).
Lab accepts Processing or Ready for collection. Billing accepts Processing, Payment due or Settled.
Use HTTPS and the corresponding LAB_STATUS_TOKEN or BILLING_STATUS_TOKEN for bearer authentication.
An authoritative 404 clears a previously cached record. An unconfigured source uses reception's
recorded status. Neither credentials nor raw source responses are sent to the browser.

Callback requests are assigned to the signed-in member of staff with the fewest pending requests.
In **Visit desk**, open **Show follow-up requests** to see the owner and record a contact outcome.
Any member of staff can close the request. Vocura records who closed it and when, and patients can check the outcome on the web or by voice.

### Inbound phone calls

A Twilio Voice number can connect an inbound caller to the same receptionist and staff dashboard as a
browser call. On the configured host, set `TWILIO_AUTH_TOKEN` to the account's webhook signing token
and `PHONE_PUBLIC_ORIGIN` to the public HTTPS origin, for example `https://phone.example.org`.
Use a single gateway instance. Set `PHONE_LANGUAGE` to `en-IN` (default) or `hi-IN` for that number.

```powershell
docker compose -f compose.yaml -f compose.phone.yaml up -d --build
```

Route HTTPS POST `/phone/incoming` and the WebSocket upgrade at `/phone/media` from the public TLS
reverse proxy to `127.0.0.1:8090`. Configure the number's **A call comes in** webhook to POST to
`https://phone.example.org/phone/incoming`, substituting your origin. The gateway authenticates
the webhook and stream handshake and binds the stream to a short-lived, single-use call ticket.
It bridges 8 kHz mono μ-law audio into a private LiveKit room. The assistant clears queued phone
audio when interrupted. Staff accept in Vocura and speak to the caller on the same line.

Returning callers ask for a report, billing status, or another permitted task and speak their patient
number and reception-issued one-time code. Caller ID grants no record access. For a registry lookup
that normally uses the web form, reception joins the call to assist. The existing capacity limits,
15-minute call limit and urgent alerts to every desk apply to phone calls. When every line is busy the caller is held:
the bridge reads out their place, offers 1 for a call back and 9 for urgent, and connects them when a line frees.
Also point the number's **Call status changes** callback at `https://phone.example.org/phone/status`, so a caller who
hangs up while held leaves the line at once. Hold messages use the carrier's own text-to-speech (`<Say>`), because
no Sarvam speech session exists until a line is free.

**Local phone-audio test.** On a disposable stack with the speech service configured, pass a test
receptionist login to the voice container and supply the repository's prerecorded request.
This test starts a local simulated carrier and uses the actual worker, transcription service,
staff acceptance endpoint and two LiveKit audio connections. It needs no public number or browser.

```powershell
docker compose cp tests/browser/handoff.wav voice:/tmp/phone-handoff.wav
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD voice python check_phone.py /tmp/phone-handoff.wav
```

The carrier protocol and webhook authentication are described in the
[Twilio Media Streams reference](https://www.twilio.com/docs/voice/media-streams/websocket-messages)
and [request validation guide](https://www.twilio.com/docs/usage/security).
