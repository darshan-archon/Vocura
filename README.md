# Vocura | First voice booking

Local Windows demo for a synthetic outpatient. The patient chooses the next available general medicine slot in India time. A real voice turn passes through LiveKit WebRTC, Sarvam Saaras, FastAPI, local Qwen through Ollama, PostgreSQL and Sarvam Bulbul. The React staff console receives confirmed appointments through authenticated server-sent events.

## Run from this directory in PowerShell

1. Start Docker Desktop in Linux container mode. Run `docker info --format '{{.OSType}}'` and `docker compose version`. The engine should report linux.
2. Start Ollama. Run `ollama pull qwen3.5:4b` and `ollama run qwen3.5:4b "Reply with OK"`. Keep Ollama running.
3. Run `powershell -ExecutionPolicy Bypass -File .\Configure.ps1`. Enter your Sarvam key in the hidden prompt. Use the account with Saaras streaming and Bulbul access. This creates a local ignored .env and random service credentials. Protect that file as a password file.
4. Run `docker compose up --build -d` and `docker compose ps`. The worker downloads its VAD assets during the build.
5. Run `docker compose exec -T api python check_booking.py` for a backend integration check using the real model and an isolated schema. This also checks Ollama reachability from the container. If Ollama is unreachable, verify Docker Desktop host networking, Ollama's listen address and Windows firewall scope.
6. Open http://localhost:5173/staff in one tab. Sign in with username staff and the STAFF_PASSWORD value from .env. Then open http://localhost:5173/ in another tab. Use the microphone permission prompt and headphones. Say “Book the next available appointment.” Listen to the offered date and time. The staff view should still be empty on a new database. Say “Yes, confirm.” Match the spoken reference with the new staff row. Repeat the confirmation and reload the staff tab. The same reference should appear once.
7. Run `docker compose stop` when finished. Appointments persist in the named PostgreSQL volume.

## Scope and troubleshooting

The patient and staff pages bind to localhost. LiveKit media binds to the Windows WSL virtual adapter using ICE Lite. If the virtual adapter address changes after reboot, update VOCURA_MEDIA_IP in .env to the IPv4 address reported by `Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -like '*WSL*'`, then run `docker compose up -d`.

For an independent provider check, run `docker compose exec -T voice python check_speech.py`. It synthesizes one booking phrase with streaming Bulbul and sends that audio to streaming Saaras. A pass requires a matching final transcript.

Choose English or हिन्दी on the patient page before starting the call. The choice controls recognition, spoken replies and captions for the call. In Hindi, say “मैं नया मरीज हूँ” to register, “पुष्टि करें” to confirm a proposed action, or “स्टाफ से बात कराएँ” for staff. On a later call, “मेरा अपॉइंटमेंट बदलें” starts verified rescheduling. For same-day arrival, say “मेरा चेक इन करें”. After a completed visit, say “फॉलो अप”. A new booking receipt includes a synthetic patient number and appointment reference. For a return call, a staff member opens **Caller verification** on the dashboard, enters the appointment reference and reviewed identity record ID, and chooses the permitted scope. Proxy access also requires a reviewed consent record ID. Staff deliver the displayed six-digit code through the verified contact channel. Record review and code delivery are manual in this demo.

On a new call, say “Reschedule my appointment” or “Check my appointment,” then speak the patient number and code one digit at a time. A code can be redeemed on one call and expires ten minutes after issuance. Staff can revoke it during the call. Three unsuccessful attempts with a recognized patient number lock verification for that number across calls for the remainder of its ten-minute attempt window. Three failed attempts on a single call also lock that call. A view-only proxy can hear the authorized slot. With rescheduling permission, the receptionist offers a replacement and changes the booking after “Yes, confirm.” Staff see the new time under the original reference.

During an offered booking, say “I have chest pain and need help” to exercise the urgent handoff. The receptionist pauses booking, and the staff dashboard shows the request. A staff member can choose **Accept and join** to connect a microphone over LiveKit. If a staff microphone has not connected by the 90-second deadline, the queue displays **Fallback open** and the voice worker gives the caller the front-desk fallback. Staff can still pick up after timeout. Use synthetic callers for these checks. The demo uses a shared staff account, English and Hindi urgency rules with local-model screening of free-form speech, and a local browser connection.

If the room connects but the receptionist stays silent, inspect `docker compose logs --tail 60 voice` locally for worker registration, provider authentication or quota errors. If speech works but no slot is offered, run the backend check. Do not share .env or expanded Compose configuration. A passing backend check does not verify the microphone or provider speech path.

## Guided registration and staff transfer

The staff dashboard refreshes **Active calls** every two seconds. Each connected caller has a short call ID, language and conversation stage. Supervisors can follow registration, verification, booking, visit follow-up and staff handoff. A caller drops off the list after disconnecting, even if a worker or staff member stays in the room. An unavailable live feed shows a reconnecting status.

Say “I am a new patient” to start a synthetic registration. Give a demo preferred name, choose a first consultation or referral, and state whether you want assistance on arrival. The receptionist reads the intake back. Say “change details,” “cancel,” or “yes confirm.” After confirming, ask to book a slot. The booking uses the same patient number and the dashboard shows the visit type and arrival assistance. The original quick-booking and verified return paths are also available. An unfinished intake has a draft reference and can continue on a verified later call. Staff review possible duplicate records.

Say “speak to staff” during any active workflow. Explicit distress interrupts immediately. Other free-form speech passes through the local intent model before verification, knowledge lookup or appointment changes. If screening fails, the call goes to staff. Exact confirmations and numeric verification replies use local rules. Staff see the reason, urgency, workflow summary and available operational context. The handoff omits the transcript, preferred name and verification code. A waiting caller can raise the priority of an existing request.

Run the database-backed feature checks with `docker compose exec -T api python -m unittest discover -v`. They use isolated schemas and a controlled intent model. The separate `check_booking.py` command exercises the actual local Qwen model.

## Continue the patient journey

- **Resume registration.** The first call gives the patient a D-number. “Save my intake” repeats it. In **Caller verification**, staff enter that reference, review the patient's identity and choose **Resume intake and book first visit**. Staff give the patient number and one-time code through the verified contact channel. On a new call say “Resume my intake” and speak both numbers. The first unanswered question or pending review returns. After confirmation, book on that call. Another verified recovery transfers control of the draft.
- **Confirmations and reminders.** The PostgreSQL mock inbox gets a booking confirmation or time-change notice in the booking transaction. The API checks due reminders every 15 seconds. Reminders are scheduled 24 hours before the visit or at booking for shorter lead times. Rescheduling replaces the previous messages. Checked-in and past appointments receive no new reminders. On a later call, the patient can say “Read my messages” and use a staff-issued appointment viewing code. Delivery is local to the synthetic inbox.
- **Arrival and queue.** Staff issue a patient-only **Manage visit and follow-up** code using the booking reference. On the appointment date in India time, say “Check me in”, verify, then say “Yes confirm”. “Queue status” gives the number of waiting patients ahead in general medicine. Staff use **Start visit** and **Complete visit** on the dashboard.
- **Post-visit follow-up.** Once staff complete the visit, the patient can use a fresh visit code on a later call and say “Follow up on my visit”. “Request a callback” creates a staff task. “Cancel callback” withdraws it. Staff manually make the call and mark it handled. Clinical concerns continue through the escalation path.
- **Billing and report status.** Staff record a verified administrative status under **Hospital record status**. The patient requests a **Read billing and report status** code and asks “What is my bill status?” or “Where is my report?”. The response uses the latest recorded status. Missing records direct the caller to reception. This demo stores status labels only.

## Replay the browser checks

### Bilingual spoken journeys

Run `docker compose exec -T api python check_bilingual.py` for an API replay in both languages using the local intent model and an isolated PostgreSQL schema. This covers resumed intake, booking, check-in, queue position, follow-up, and record status.

On a disposable demo stack, set `TEST_STAFF_PASSWORD` in the calling shell to that stack’s staff password. The voice harness generates synthetic microphone audio, receives captions and audio through LiveKit, and uses authenticated staff actions for verification and visit updates.

```powershell
docker compose exec -T -e TEST_STAFF_PASSWORD voice python check_journey.py --language hi-IN --resume
docker compose exec -T -e TEST_STAFF_PASSWORD voice python check_journey.py --language hi-IN --reference $env:VOCURA_TEST_REF --stage return
docker compose exec -T -e TEST_STAFF_PASSWORD voice python check_journey.py --language hi-IN --reference $env:VOCURA_TODAY_REF --stage onsite
docker compose exec -T -e TEST_STAFF_PASSWORD voice python check_journey.py --language hi-IN --urgent --wait-fallback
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

The urgent check deliberately accepts the staff request without joining the room, waits for the 90-second fallback, then connects staff. The patient check exercises a wrong code, a staff-issued code and an explicitly confirmed reschedule. The proxy check exercises view-only access, refusal of a change, and revocation during the call. The separate API integration check covers cross-call lockout, expiry, contention and retry behavior.
