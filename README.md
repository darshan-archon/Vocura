# Vocura

[4.0 integration candidate, local setup and validation](docs/V4.md) · Optional Exotel, Google sign-in, installable web app, staff push and demo deployment.

Vocura answers a hospital's phone. A caller speaks English or Hindi, in their own words, and gets their appointment
booked, moved or cancelled, their question answered, or a member of staff. Staff see every call on one desk as it
happens. Made for CodeRed'26, problem statement 1.

It runs on one Windows laptop with an invented hospital, Nivara. No real patient data is used anywhere.

## What it does

- **Callers** open the patient page and talk. They can interrupt, change their mind, ask something else in the middle of
  a booking, and call back later to carry on.
- **Staff** open the desk: live calls, what each caller wants, appointments, patients, departments, and a short summary of
  every finished call. An urgent call rings every desk, and the first person to accept takes it.
- **Hospitals** connect their own database with one mapping file. See [connect your hospital](docs/CONNECT_YOUR_HOSPITAL.md).

## How it works

```mermaid
flowchart LR
    caller([Caller]) <-->|voice| speech[Speech<br/>LiveKit + Sarvam]
    speech <--> brain[Vocura<br/>safety, conversation, booking rules]
    model[Qwen2.5 3B<br/>on this computer] <--> brain
    brain <--> hospital[Hospital service]
    hospital <--> his[(The hospital's<br/>own database)]
    brain <--> desk([Staff desk])
```

One language model works out what the caller means and words the replies. It never sees the database. Vocura's own code
checks who the caller is, reads facts from the hospital, and makes the booking only after a clear yes. Urgent symptoms are
checked first on every turn and go to staff. Vocura gives no medical advice.

More: [architecture](docs/ARCHITECTURE.md), [how one turn is handled](docs/V25_ARCHITECTURE.md),
[product brief](docs/PRODUCT_BRIEF.md).

## Start it

You need Windows with [Docker Desktop](https://www.docker.com/products/docker-desktop/), [Ollama](https://ollama.com) and a
[Sarvam](https://www.sarvam.ai) key for speech. In PowerShell, from this folder:

```powershell
ollama pull qwen2.5:3b
powershell -ExecutionPolicy Bypass -File .\Configure.ps1
docker compose up --build -d
```

`Configure.ps1` asks for the Sarvam key and writes `.env`, which stays on your computer. Then open:

| Page | Address |
|---|---|
| Patient page | http://localhost:5173 |
| Staff desk | http://localhost:5173/staff |
| Hospital's own screens | http://localhost:8100 |

Allow the microphone, use headphones, and say "I'd like to see a doctor tomorrow morning". `docker compose stop` stops
everything and keeps the appointments. The [demo runbook](docs/DEMO_RUNBOOK.md) has the three journeys to show.

## Tests

The tests run in a separate copy with its own throwaway database. They never touch the running site.

```powershell
$env:VQEVAL_SECRET = [guid]::NewGuid().ToString("N"); $env:ENGINE = "unified"
docker compose -f tests/remediation/eval.compose.yaml up -d --build
docker exec -w /app vqeval-api-1 python run_tests.py --jobs 10
docker compose -f tests/remediation/eval.compose.yaml down
```

`run_tests.py` runs every API test (add `--engine unified` for the current conversation engine only). Please use it instead of `unittest discover`: a running
server's settings change what the product rightly does, and make sound tests fail.

Last full run, 24 December 2026 (the load, noise and failure rows are from the 23rd):

| What | Result |
|---|---|
| API tests | 1,245 on the current conversation engine, all pass |
| Voice service tests | 192, all pass |
| Hospital service tests | 69, all pass |
| Browser tests of the patient page and the desk | all pass |
| 50 typed booking conversations at once (scripts, not voices) | 50 booked, no time given twice, half of the replies within 0.26 s |
| Five spoken calls at once in a noisy room (computer-made voices) | four booked, the emergency reached staff in 4.1 s |
| The hospital's system failing during a booking | 13 of 13 cases right |

The 50 callers were scripts that typed, not people speaking. [What was tested](docs/EVIDENCE.md) says what each number does
and does not show.

Before a demo, run `python tests/demo_check.py`: it uses the model, every speech key and the hospital the way a call does.

## Phone line (Exotel)

An ExoPhone routes the caller to the **Vocura Inbound** flow in Exotel App Bazaar.
The Voicebot applet opens a secure WebSocket to the gateway. The gateway checks the
password and account SID, asks the API for a phone call and sends audio both ways
between Exotel and a private LiveKit room. The voice worker and the staff desk
join that same room. The gateway clears queued playback when the caller interrupts.

#### Windows trial with Docker Desktop

Run these from the VS Code PowerShell terminal in the project root. The first
command checks an existing setup. The second starts missing services and the
temporary Cloudflare tunnel, preserving running containers.

```powershell
.\Start-Exotel.ps1 -CheckOnly
.\Start-Exotel.ps1
```

This PC uses the Windows account's encrypted `.runtime/exotel/stream-key.dpapi`
and local `.runtime/exotel/account-sid`. Both are ignored by Git. On another
machine, supply the two Exotel settings below. The launcher uses LiveKit ports
17880–17882 on loopback so another local stack can use 7880–7882.

The tunnel forwards to the gateway on port 8090. Keep the PC awake and Docker
running. Restarting the tunnel generates a new hostname. In **App Bazaar →
Installed Apps → Vocura Inbound → Voicebot**, replace only the hostname between
`@` and `/phone/media`, save and reload. Keep the password private.

For a handset test, use synthetic details. Call the assigned ExoPhone, listen
for the greeting, ask for reception and accept at the [staff desk](http://localhost:5173/staff).
Check speech in both directions and confirm the call leaves the live list after hang-up.

Before stopping or replacing this gateway, reassign the ExoPhone to its previous
flow and let active calls finish. To apply gateway code changes, run the following
on the trial PC after verifying the named tunnel belongs to this trial.

```powershell
docker stop vocura-exotel-tunnel
docker rm vocura-exotel-tunnel
.\Start-Exotel.ps1 -RebuildGateway
```

Save the new hostname in Voicebot before routing the ExoPhone back to Vocura.

#### Stable hostname

Configure `EXOTEL_ACCOUNT_SID` and a dedicated `EXOTEL_STREAM_SECRET` (32 random bytes
encoded as hex) in the deployment environment. Use one gateway per number.
Set `PHONE_LANGUAGE` to `en-IN` (default) or `hi-IN`.

```powershell
docker compose -f compose.yaml -f compose.phone.yaml up -d --build exotel-inbound web
```

Forward only the WebSocket upgrade at `/phone/media` from the public TLS reverse proxy to
`127.0.0.1:8090`, preserving the Authorization header. In Voicebot use
`wss://vocura:STREAM_SECRET@YOUR_HOST/phone/media` with the actual password and hostname.
Choose 8 kHz audio, enable plain keypad events and connect Voicebot to Hangup.
Save the flow and select it under **Manage → ExoPhones → Installed App**.
See the [Exotel Voicebot setup](https://developer.exotel.com/docs/getting-started/quickstart-voice-bot)
and [WebSocket protocol](https://developer.exotel.com/docs/agentstream/websocket-protocol).

Returning callers ask for a report, billing status, or another permitted task and speak their patient
number and reception-issued one-time code. Caller ID grants no record access. For a registry lookup
that normally uses the web form, reception joins the call to assist. The existing capacity limits,
15-minute call limit and urgent alerts to every desk apply to phone calls. When every line is busy the caller is held:
the bridge reads out their place, offers 1 for a call back and 9 for urgent, and connects them when a line frees.
The gateway generates English and Hindi hold prompts locally with eSpeak NG.
A stop event or socket disconnect releases the call, including while the caller is on hold.

**Local phone-audio test.** On a disposable stack with the speech service configured, pass a test
receptionist login to the voice container and supply the repository's prerecorded request.
This test starts a local simulated carrier and uses the actual worker, transcription service,
staff acceptance endpoint and two LiveKit audio connections. It needs no public number or browser.

```powershell
docker compose cp tests/browser/handoff.wav voice:/tmp/phone-handoff.wav
docker compose exec -T -e TEST_STAFF_LOGIN -e TEST_STAFF_PASSWORD voice python check_phone.py /tmp/phone-handoff.wav
```

Use `--media-only` instead of the WAV path to check two-way audio without speech recognition.

## Before real patients

Vocura is a prototype. A hospital would first need:

- a clinician to review the [safety rules and wording](docs/CLINICAL_REVIEW.md),
- a test with real callers, on real phones, in noisy rooms,
- staff accounts with passwords (the demo has them switched off), and a privacy review of cloud speech.

## More

[All documents](docs/README.md) · 
[What was tested, and what still goes wrong](docs/EVIDENCE.md) · [Evaluation](docs/EVALUATION.md) · [Latest engineering report](docs/V25_REPORT.md) ·
[Hospital service](docs/HOSPITAL_SYSTEM.md) · [Integration contract](docs/INTEGRATION.md) ·
[Long operating reference](docs/OPERATIONS.md) · [Settings](.env.example)
