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

This demo supports English outpatient bookings in general medicine. A new booking receipt includes a synthetic patient number and appointment reference. For a return call, a staff member opens **Caller verification** on the dashboard, enters the appointment reference and reviewed identity record ID, and chooses the permitted scope. Proxy access also requires a reviewed consent record ID. Staff deliver the displayed six-digit code through the verified contact channel. Record review and code delivery are manual in this demo.

On a new call, say “Reschedule my appointment” or “Check my appointment,” then speak the patient number and code one digit at a time. A code can be redeemed on one call and expires ten minutes after issuance. Staff can revoke it during the call. Three unsuccessful attempts with a recognized patient number lock verification for that number across calls for the remainder of its ten-minute attempt window. Three failed attempts on a single call also lock that call. A view-only proxy can hear the authorized slot. With rescheduling permission, the receptionist offers a replacement and changes the booking after “Yes, confirm.” Staff see the new time under the original reference.

During an offered booking, say “I have chest pain and need help” to exercise the urgent handoff. The receptionist pauses booking, and the staff dashboard shows the request. A staff member can choose **Accept and join** to connect a microphone over LiveKit. If a staff microphone has not connected by the 90-second deadline, the queue displays **Fallback open** and the voice worker gives the caller the front-desk fallback. Staff can still pick up after timeout. Use synthetic callers for these checks. The demo uses a shared staff account, a limited set of English urgency phrases, and a local browser connection.

If the room connects but the receptionist stays silent, inspect `docker compose logs --tail 60 voice` locally for worker registration, provider authentication or quota errors. If speech works but no slot is offered, run the backend check. Do not share .env or expanded Compose configuration. A passing backend check does not verify the microphone or provider speech path.

## Replay the browser checks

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
