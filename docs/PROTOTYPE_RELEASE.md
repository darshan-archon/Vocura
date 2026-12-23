# Vocura prototype delivery

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

This release combines backend a6011a1 and UI d4ecedd on release/prototype. Use synthetic patients only. The release targets a laptop demonstration. Physical two-device audio and public telephone delivery are still open.

## Start the configured laptop

Start Docker Desktop and Ollama. Run the following from the repository root in PowerShell. Keep the existing .env, media address, model cache, named accounts and records volume. Do not rerun Configure.ps1 on this machine. A fresh machine needs the [initial setup](../README.md).

~~~powershell
git switch release/prototype
ollama list
docker compose up -d --build
docker compose ps
~~~

Check for qwen3.5:4b and five running services including healthy db and voice. Open [patient](http://localhost:5173/) in Chrome and [staff](http://localhost:5173/staff) in a separate browser profile. Authorize the microphone, sign in before recording, confirm Live and verify the nurse under Triage coverage. Use separate staff profiles for supervisor and nurse. For a pause, use docker compose stop. Restore with docker compose start. Avoid volume removal.

## Implementation and architecture

~~~mermaid
flowchart LR
  Browser[Patient browser] <--> LK[LiveKit]
  Phone[Optional signed Twilio bridge] <--> LK
  LK <--> Worker[Voice worker]
  Worker <--> Speech[Sarvam Saaras and Bulbul]
  Worker <--> API[FastAPI]
  API <--> PG[(PostgreSQL)]
  API <--> Model[Ollama Qwen 3.5 4B]
  API -->|events and staff APIs| Staff[React staff console]
  Staff -->|authorized actions| API
  Staff <-->|scoped audio grants| LK
  Jobs[Reminder and handoff monitors] <--> PG
  Jobs <--> LK
~~~

Sarvam transcribes and synthesizes audio. Safety rules and classification precede guide or workflow handling. PostgreSQL ranks approved synthetic passages. Qwen selects evidence, and the API records the source and version. Database transactions control verification, slot changes, consent, confirmation and callback ownership. Patient-specific requests require authorization. Staff handle urgent requests, manual verification, outcomes and explicit hand-back.

* The redesigned patient orb, appointment table, supervisor views and nurse queue retain the service APIs. The browser checks use the new navigation and call-progress region.
* Reminder status survives verification and reflects the patient inbox. Check-in retires pending reminders. Visit desk follow-up checks use the completed visit's callback state. Request, withdrawal, assigned closure and outcome lookup are covered in database tests. Reminders use the demo inbox. No live outbound reminder or staff callback was sent.
* An overlapping Hindi booking took an offered English reschedule slot. The server rejected the stale change and preserved the original appointment. A separate verified retry succeeded. Offers are provisional.
* Sarvam separated “Yes” from “Confirm to cancel”. The original run escalated and retained the appointment. Exact administrative commands now allow the second phrase only as a cancellation confirmation within the pending verified flow. “Yes” alone repeats the prompt. The spoken retry cancelled the disposable booking. No database teardown was used on the demo records.
* The mixed-script report collection question originally returned the greeting. The full public question now matches the procedure route after safety screening. The live replay returned HOSP-GUIDE-PROCEDURE-hi v2, रिपोर्ट लेने की प्रक्रिया. A returning caller asking what to bring used DEMO-OPD-001 v1, What to bring. These are demo sources.
* Mock microphone tests previously competed with the background LiveKit poller. The three controlled suites now drive media inspection explicitly. The deployed monitor remains active and was tested independently with Chrome and audio.

## Recording plan, 4 minutes 40 seconds

Use headphones. Keep account prompts, .env, codes, patient numbers, terminal output and other records out of frame. Use two browser windows for the recording, with only one local microphone transmitting at a time. A second physical participant is needed to claim a human conversation across devices.

| Time | Show and say |
|---|---|
| 0:00–0:30 | Show the patient disclosure and supervisor overview. Start a fresh English call. Let the AI introduction finish. |
| 0:30–1:35 | Say “I am a new patient”, “Call me Rima”, “First consultation”, “No thanks”, then “Confirm”. Ask for the next available appointment. Listen to the actual time before confirming. Show the new row in Appointments. |
| 1:35–2:20 | Start a Hindi call. Ask “Report लेने का तरीका क्या है?” Show the Hindi answer and the approved synthetic procedure source from the evidence. Explain that personal results require verification. |
| 2:20–3:15 | Use a fresh call with a separate disposable booking. Say “Reschedule my appointment”. Pause capture for the reviewed patient number and one-use reschedule code from Verification. Resume on the read-back, confirm, then ask “What should I bring?” Show the changed appointment and history. |
| 3:15–4:15 | Start a new call, request a slot and interrupt before confirmation with the synthetic urgent phrase “Mujhe saans nahi aa rahi”. Show the assigned nurse alert and Accept and join. Show the patient status. Resolve with a synthetic outcome, leave and explicitly hand back to AI. Show that the interrupted offer created no booking. |
| 4:15–4:40 | Show the Visit desk and evidence for reminders, callbacks and recovery. Name the untested physical and carrier steps. End the call. |

The two active synthetic appointments created here were verified in Chrome for 17 December, 10:00 and 11:00 IST. They are time-bound. Use new voice bookings once the slots pass. Keep an extra appointment for rehearsals. Do not alter prior records to simulate a visit date.

## Reproduce checks

~~~powershell
docker compose exec -T api python -m unittest discover -q
docker compose exec -T api python check_eval.py --output /tmp/evaluation.json
docker compose exec -T api python check_guide_latency.py
docker compose exec -T api python check_booking.py
docker compose exec -T api python check_bilingual.py
docker compose exec -T api python check_routing.py
docker compose exec -T api python check_restart.py
docker compose exec -T voice python check_speech.py
docker compose -f compose.yaml -f compose.verify.yaml run --rm --no-deps verify python -m unittest discover -q
docker compose -f compose.yaml -f compose.verify.yaml run --rm --no-deps verify python check_mixed.py
docker compose -f compose.yaml -f compose.verify.yaml run --rm --no-deps verify python check_phone.py /handoff.wav
~~~

The optional verify client uses the local vocura-voice image and local account variables. Live probes consume Sarvam usage and create synthetic call history. Use only on a demo stack. For appointments substitute check_journey.py --language en-IN or hi-IN as the verify command. Run sequentially. For a fresh escalation append --urgent --wait-fallback with the configured nurse on duty. Browser checks require installed dependencies in apps/web and tests/browser and Chrome. Run npm run build in apps/web. Run node tests/browser/live-supervision.mjs from root with TEST_SUPERVISOR_LOGIN, TEST_SUPERVISOR_PASSWORD, TEST_NURSE_LOGIN and TEST_NURSE_PASSWORD set privately in the process environment. See [two-device and manual steps](DEMO_RUNBOOK.md#validate-supervisor-audio-on-two-devices).

## Remaining sign-off

* The default deployment stays on loopback. For a second laptop or phone, use a trusted network, a certificate trusted on both devices, a matching LAN hostname and the LAN override in the README. Have two people exchange distinct phrases in both directions, test mute, disconnect, fallback and hand-back. No external listener or certificate installation was enabled here.
* Real Twilio requires a configured inbound number, local auth token, public HTTPS origin and secure WebSocket routing. Follow the phone section of the README. The signed carrier simulation uses a temporary key. No real number was called or webhook changed.
* The demo has synthetic registry, inbox and hospital records. No live hospital, production clinical, SMTP or real telephone acceptance is implied. A simulated carrier run reported an unknown LiveKit FFI handle during teardown after all four checks passed. Review before a carrier pilot.
[Measured performance, replay details and evaluation ledger](PROTOTYPE_EVIDENCE.md)
