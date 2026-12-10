# Vocura | First voice booking

Local Windows demo for a synthetic outpatient. The patient chooses the next available general medicine slot in India time. A real voice turn passes through LiveKit WebRTC, Sarvam Saaras, FastAPI, local Qwen through Ollama, PostgreSQL and Sarvam Bulbul. The React staff console receives confirmed appointments through authenticated server-sent events.

## Run from this directory in PowerShell

1. Start Docker Desktop in Linux container mode. Run `docker info --format '{{.OSType}}'` and `docker compose version`. The engine should report linux.
2. Start Ollama. Run `ollama pull qwen3.5:4b` and `ollama run qwen3.5:4b "Reply with OK"`. Keep Ollama running.
3. Run `powershell -ExecutionPolicy Bypass -File .\Configure.ps1`. Enter your Sarvam key in the hidden prompt. Use the account with Saaras streaming and Bulbul access. This creates a local ignored .env and random service credentials. Protect that file as a password file.
4. Run `docker compose up --build -d` and `docker compose ps`. The worker downloads its VAD assets during the build.
5. Run `docker compose exec -T api python check_booking.py` for the booking, roles, consent, scheduling and visit integration checks in an isolated schema. Explicit booking requests use deterministic routing. Ambiguous requests use Ollama. If Ollama is unreachable, verify Docker Desktop host networking, Ollama's listen address and Windows firewall scope.
6. Open http://localhost:5173/staff in one tab. Sign in with the named RECEPTION_LOGIN and RECEPTION_PASSWORD from .env. Then open http://localhost:5173/ in another tab. Use the microphone permission prompt and headphones. Say “Book the next available appointment.” Listen to the offered date and time. The staff view should still be empty on a new database. Say “Yes, confirm.” Match the spoken reference with the new staff row. Repeat the confirmation and reload the staff tab. The same reference should appear once.
7. Run `docker compose stop` when finished. Appointments persist in the named PostgreSQL volume.

## Scope and troubleshooting

The patient and staff pages bind to localhost. LiveKit media binds to the Windows WSL virtual adapter using ICE Lite. If the virtual adapter address changes after reboot, update VOCURA_MEDIA_IP in .env to the IPv4 address reported by `Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -like '*WSL*'`, then run `docker compose up -d`.

For an independent provider check, run `docker compose exec -T voice python check_speech.py`. It synthesizes one booking phrase with streaming Bulbul and sends that audio to streaming Saaras. A pass requires a matching final transcript.

This demo supports English outpatient bookings in general medicine. A new booking receipt includes a synthetic patient number and appointment reference. For a return call, a staff member opens **Caller verification** on the dashboard, enters the appointment reference and reviewed identity record ID, and chooses the permitted scope. Proxy access also requires a reviewed consent record ID. Staff deliver the displayed six-digit code through the verified contact channel. Record review and code delivery are manual in this demo.

On a new call, say “Reschedule my appointment” or “Check my appointment,” then speak the patient number and code one digit at a time. A code can be redeemed on one call and expires ten minutes after issuance. Staff can revoke it during the call. Three unsuccessful attempts with a recognized patient number lock verification for that number across calls for the remainder of its ten-minute attempt window. Three failed attempts on a single call also lock that call. A view-only proxy can hear the authorized slot. With rescheduling permission, the receptionist offers a replacement and changes the booking after “Yes, confirm.” Staff see the new time under the original reference.

During an offered booking, say “I have chest pain and need help” to exercise the urgent handoff. The receptionist pauses booking, and the staff dashboard shows the request. A staff member can choose **Accept and join** to connect a microphone over LiveKit. If a staff microphone has not connected by the 90-second deadline, the queue displays **Fallback open** and the voice worker gives the caller the front-desk fallback. Staff can still pick up after timeout. Use synthetic callers for these checks. The demo uses named staff accounts and a supervised fallback queue. English is the default. The optional Hindi voice mode covers booking and urgent staff requests.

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

## Staff accounts and consent

On first startup the API provisions the two named accounts in the local environment file. Each login has its own salted password hash. Use the RECEPTION_LOGIN account for desk work and the SUPERVISOR_LOGIN account for consent and fallback resolution. Add a staff member with `docker compose exec api python accounts.py USERNAME receptionist` or use `supervisor` as the role. The command prompts for a password. Disable a login with `docker compose exec api python accounts.py USERNAME disable`.

For an existing installation created with the old shared staff password, run Configure.ps1 to add the four named-account settings before rebuilding. Issued codes from earlier proxy grants need a fresh consent review. On the supervisor dashboard, open **Manage recorded proxy consent**, enter the appointment reference, reviewed proxy identity, signed consent record and scope. The receptionist must match that record when issuing access. Withdrawing consent closes all linked grants, including active calls. Signature collection and verified delivery remain manual.

## Urgent handoff test

Use separate caller, receptionist and supervisor sessions. Start a synthetic booking, ask urgently for help, and accept the request without joining audio. After 90 seconds the supervisor dashboard displays an alert. Join from staff, confirm speech in both directions, then record an outcome with **Resolve fallback**. This alert is delivered within the open dashboard. The automated browser check uses synthetic audio. A physical test needs two connected devices and a reachable WebRTC media address.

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

- Set clinic, date, time preference, visit type and synthetic name before calling. Calendar closures are supervisor-only. Existing bookings remain available for staff follow-up after a clinic closes.
- Link a reviewed patient identity on the supervisor dashboard before issuing patient access. A verified return with fresh permission can resume an unexpired reschedule offer. Expired and contested offers are rechecked.
- A patient issued **Manage visit** access can ask for queue, bill, report availability, reminder status or follow-up. Cancellation requires a separate spoken confirmation. **Visit desk** is the staff entry point for status updates and follow-up requests.
- Booking, rescheduling and cancellation enqueue notices within the database transaction. Due notices go to a simulated inbox, with one receipt per notice. No real SMS or email is sent.
- Publish an approved version with the supervisor endpoint `POST /api/staff/guides` and withdraw it with `POST /api/staff/guides/{document_id}/{version}/withdraw`. Supply reviewed hospital content and permissions before real use.
- Run `docker compose exec -T api python check_routing.py` for the labeled multilingual text fixtures. Set CHECK_HINDI=1 to test the Hindi booking offer and urgent handoff in the voice browser harness. Run browser modes individually.
