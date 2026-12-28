# Reception workflow and direct conversations

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Claim and handoff

Charan's branch covers the patient and staff screens in `apps/web`, API conversation and supervision handling in `services/api`, the greeting and voice checks in `services/voice`, browser journeys and release checks under `tests`, and these evaluation notes. Existing endpoints, storage and service roles remain in use. No new model, schema migration or API key is required.

## What a receiving desk does

1. Read the single request on Live. Check urgency, wait, caller, recent words and whether a desk has already claimed it. Automatic transcripts can be wrong. A hidden identity answer is not evidence of a symptom. Expand alert history for delivery details.
2. Choose **Accept and talk**. This takes responsibility, opens the microphone and pauses Vocura. A request no longer appears again under other live calls. A desk elsewhere can open the request from the alert. A separate set of supervision actions is for calls still being handled by Vocura. Listening, speaking alongside the assistant and taking responsibility have different microphone and automation effects.
3. Check the audio in both directions with the caller. The staff tab needs an active microphone, playback from this room and server evidence of joining. The nurse must still report whether communication works. If audio fails, requeue. Claiming a call alone cannot establish contact.
4. Record what happened after confirmation. Saving an outcome and handing back to the assistant are separate decisions. Disconnecting a saved attempt must not report a new failure. Leaving an unresolved attempt still releases it to the queue.

Desktop navigation stays in a narrower sidebar so a desk can move between calls and the appointment book while the audio controls keep their place. The controls have their own row outside scrolling content. Small screens use a compact menu during a call. Appointments has explicit controls to reach more doctors. The messages screen distinguishes demo scheduling from verified phone delivery.

## What changed on the line

- The greeting ends with a question. After safety and transfer checks, short complete phrases such as “Can you hear me?” are handled directly. Asking for a repeat or an explanation during linked verification re-asks an approved question without replaying the private answer or using another attempt.
- Booking preferences given early can be remembered while verification continues. Availability still comes from the booking workflow. A repeat of a backup offer includes the automatic move condition. Confirmation includes the doctor and time.
- If a name is hard to recognize, the caller can refer to a doctor by position. The last complete English menu must match the current ordered roster for that department. An interruption or changed roster requires a new prompt. Choosing a doctor cannot confirm a slot. Do not generalize the tested English recovery to every language or speaker.
- The paused-call check rejects a stale request to speak alongside Vocura. The current room owns its playback elements. On exit, stale tracks are detached. This fixed a blocked confirmation when the same desk had listened to that caller earlier.

## Verification and failures found

| Check | Observed result |
| --- | --- |
| API unit and integration suite | 469 passed with PostgreSQL 16 and controlled model fixtures. Isolated test limits were raised for the suite sharing one service. |
| Voice unit suite | 109 passed offline. |
| Web build and Chrome fixtures | TypeScript and production build passed. Vite warned about a chunk over 500 kB. Desk, timeline and patient orb suites passed. |
| Chrome with disposable services | Recovery, paired media, takeover binding and live supervision passed. Covered missing microphone, typed escalation, failed transport, two distinct browser tones, four callers, mismatched grants, listening, mute and restore, fallback to another desk, confirmation from Appointments, resolution and return to automation. |
| Layout | Checked the active desk at 1280×660, 1024×720, 390×844 and 320×568. Verified the doctor pager moved the book and checked all seven staff views on desktop and mobile. |
| Quiet English new patient | 12 synthetic caller turns. Verified the mobile and name readbacks, date of birth step, a doctor retry by position, an uncommitted offer, explicit booking, and thanks. Cross-checked one matching appointment in Vocura and the linked disposable hospital for Dr Anil Rao. |
| Quiet English contact | Two turns. Contact check received a direct reply, then an explicit request for staff created a non-urgent handoff. |
| Quiet Hindi | Three turns. Appointment request, repeat during verification, then a warning. The server recorded urgency and no booking. This case ends at the request for help. |

An early run misheard General Medicine. A stricter run misheard the doctor's name and failed to book. The final run also misheard the name but recovered with “The first doctor please.” That is conversation recovery, not evidence of improved transcription accuracy. The quiet checks used synthesized Piper Lessac and Pratham voices through LiveKit, local Whisper Small and IndicConformer with a linked synthetic hospital and local Ollama available. They check received audio activity, expected captions and API state. They do not independently transcribe the spoken reply.

The first supervision run exposed a stale audio element. A later quick hang-up also produced a rejected failure report after a successful resolution. The browser tests now check that a returning desk has one active caller track and that a saved attempt sends no late failure. The supervision test requires the worker running. Omitting it causes a timeout waiting for the initial audio track. A three-line test limit also rejected simultaneous fixture calls. The four-caller check ran with twelve lines enabled. This does not establish sustained capacity.

No new human recordings, overlap or noise scores, real handset checks, real paging or clinical validation are included. Before a live trial, verify these controls with staff, actual microphones and consented callers. Retain the previous noisy-speech limitations in [the evaluation index](EVALUATION.md).

## Repeating the quiet journeys

Use a fresh disposable project with an empty environment file, a random test-only `VOCURA_TEST_SECRET`, reachable private `VOCURA_MEDIA_IP`, local speech models in `.runtime/speech-models`, and Ollama serving `qwen3.5:4b` on the test host. Set `VOCURA_OFFLINE_VOICE_IMAGE` to the tag of the prepared offline image. The linked demo must be empty of previous test registrations. Never point the runner at a real hospital. The recovery stack uses demo sign-in and temporary PostgreSQL storage.

From the repository root run the following with those variables exported. The final overlay reproduces the relevant settings used for this pass. Use a separate disposable image tag if building from scratch.

```sh
demo() {
  docker compose -p vocura-direct --env-file "$EMPTY_ENV_FILE" \
    -f tests/browser/recovery.compose.yaml \
    -f tests/browser/offline.compose.yaml \
    -f tests/browser/direct.compose.yaml "$@"
}
demo up -d --wait db livekit hospital api voice
demo exec -T -e PYTHONPATH=/app voice python -B -u /browser/direct_calls.py
demo down
```

The runner refuses provider credentials and a nonzero free-speech budget. The default cases are `new`, `staff` and `hindi`. Repeating `new` on a used database changes the identity path. Inspect the corresponding booking and hospital appointment separately. The runner asserts the caller-visible offer and receipt.

For Chrome, use a separate disposable stack and the loopback site on port 15173. Set `VOCURA_ISOLATED_URL` for `recovery.mjs`, `paired-media.mjs` and `takeover-binding.mjs` and leave the voice worker off for these three. Start the worker for `live-supervision.mjs`. Use the disposable desk accounts, `TEST_WEB_URL`, and a loopback-only `TEST_API_URL` with its disposable `SERVICE_TOKEN` for the test turn injection. The two-way check uses simulated staff confirmation. Run `desk.mjs`, `timeline.mjs` and `patient-orb.mjs` against a fresh web build.

A fresh local voice dependency download failed pip's integrity check during this pass. No checksum check was disabled. The updated worker ran with the previously installed packages. A clean voice image rebuild is still unverified.
