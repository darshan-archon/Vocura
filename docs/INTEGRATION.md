# Integration contract

The surfaces below are the ones the code serves on this branch (`services/api/main.py`, `registry.py`, `staff_stream.py`, `triage.py`, `audit.py`). The API is FastAPI on port 8000 inside the compose network; the web container proxies the browser-facing paths. Everything is synthetic-data only. See the [evaluation index](EVALUATION.md) for what has been verified against each surface.

## Authentication

| Caller | Mechanism |
|---|---|
| Patient browser | `POST /api/calls` returns a short-lived LiveKit token for one room and a `close_secret` that authorises `end` and `transfer` for that call only. |
| Voice worker and phone gateway | Header `X-Service-Token: <SERVICE_TOKEN>` on every `/internal/*` request (missing header returns 422, incorrect value returns 403). |
| Staff | HTTP Basic with a named account. Roles: `receptionist`, `supervisor`, `triage_nurse`. Reception endpoints refuse nurses (403); supervisor endpoints need `supervisor`. Accounts come from `RECEPTION_*` / `SUPERVISOR_*` at start and `python accounts.py USER ROLE`. |

## Caller and turn boundary

| Surface | Contract |
|---|---|
| `POST /api/calls` | Body (all optional): `{channel: "web"\|"phone", language: "en-IN"\|"hi-IN", clinic, preferred_date, period: "any"\|"morning"\|"afternoon", alias, reason: ""\|"New visit"\|"Follow-up", registry_ref, registry_token, registry_mode}`. `?language=` is also accepted. Returns `{token, rtc_url, call, close_secret}`. 429 with `Retry-After: 60` past `MAX_ACTIVE_CALLS` (12) or `MAX_CALLS_PER_MINUTE` (20); 422 for an unknown clinic or language. The language is bound to the room token metadata and stored on the call. |
| `POST /api/calls/{call}/end` | `{secret}` -> `{ended: true}`; 404 for a wrong secret. Idempotent. Hanging up before staff joined fails the open handoff once (`handoff.failed`, reason `call_closed`). |
| `POST /api/calls/{call}/transfer` | `{secret}` -> `{status, registry_mode}`; `status` is the patient-facing triage status (below) or null. |
| `GET /internal/calls/{call}/language` | -> `{language}`. |
| `GET /internal/calls/{call}/transfer` | -> `{status}` (the worker speaks changes). |
| `POST /internal/turn` | Request `{call_id: uuid, turn_id: uuid, text: 1..3000 chars}`. One call row is locked for the turn. Replaying a `turn_id` with the same text rechecks verification before returning a stored reply; a different text under a used `turn_id` is 409. Unknown or closed or older-than-15-minute call is 404. Response `{reply, fallback_after, triage, awaiting_digits}`: `reply` is localised for `hi-IN` calls (empty string while the call is paused for staff), `fallback_after` is the seconds left of the routine-handoff deadline or null, `triage` is true for an urgent nurse route, `awaiting_digits` is true while the worker should collect a spoken patient number or code. 503 `Booking outcome not confirmed` means a booking write rolled back with the turn (see below). Example bodies are in `services/api/turn-examples.json`. |
| `GET /internal/calls/{call}/outcome?turn_id=` | Read-only lookup for a turn whose response never reached the worker. Returns `{status, reply}`: `succeeded` or `failed` (a `booking_attempts` row committed with the turn; `reply` is the stored answer), `none` (the turn committed without a booking), `pending` (the call's row lock is held, so a turn is still running), `unknown` (nothing committed; the reply says the outcome could not be confirmed and nothing will be retried automatically). 403 wrong token, 404 unknown call, 422 missing `turn_id`. The worker asks this before apologising after a failed turn (`services/voice/outcome.py`). |

### Booking outcome vocabulary

Booking attempts identify a confirmation by `(call_id, turn_id)`. New rows use a separate UUID primary key, `op_id`. Existing rows retain their original primary keys and use `op_id` as the turn ID when `turn_id` is null. `kind` is `book`, `reschedule` or `waitlist`. `status` is `pending`, `succeeded`, `failed` or `unknown`. A definite rejection (slot taken, no longer available) is recorded `failed` with the spoken reason. A scheduler failure or timeout rolls the whole turn back (booking, notices, attempt row), the API answers 503 and records `booking.unknown` from a fresh connection; retrying the same `turn_id` is safe and books once. A notification-enqueue failure rolls the booking back with it (atomic by design). The registry API (`/api/registry/requests/{ref}/appointments`) writes an attempt with a generated operation id.

## Staff read and write surfaces

| Path | Contract |
|---|---|
| `GET /api/staff/session` | The authenticated `{username, role}`. |
| `GET /api/staff/active-calls` | Connected calls `[{call, language, stage}]`, `Cache-Control: no-store`. Reception or supervisor. |
| `GET /api/staff/handoffs` | Open handoffs (nurses see only their own). Each item: `{call, reason, urgency, summary, context, owner, assignedNurse, state, canAccept, canResolve, history, destination?, ended?}`. `history` is `[{kind, at, detail}]` from the audit log. `context` never carries the transcript, name or a code. |
| `POST /api/staff/handoffs/{call}/accept` | See accept grant below. |
| `POST /api/staff/handoffs/{call}/resolve` | `{note: 1..500}`; allowed for a supervisor on a fallback or ended handoff, or the assigned nurse after joining (or on an ended handoff). 409 if nothing is resolvable. |
| `GET/PUT /api/staff/triage-duty` | Supervisor: roster `{nurses, assigned}` and `PUT {nurse: name\|null}` (null = no nurse on duty, so urgent calls go straight to the supervisor queue). |
| `POST /api/staff/access` | Issue a caller access grant: `{reference, actor: "patient"\|"proxy", identity_record, consent_record?, scope: "view"\|"reschedule"\|"intake"\|"visit"\|"status"}`. Returns the patient number and a one-time code (ten minutes). `visit` and `status` need `actor: "patient"`. Proxy grants need a recorded consent. `GET /api/staff/access` lists active grants, `POST /api/staff/access/{id}/revoke` revokes. |
| `POST /api/staff/identities` | Supervisor: record a reviewed identity for a reference. |
| `POST /api/staff/consents`, `.../{record}/withdraw` | Supervisor: record or withdraw proxy consent (withdrawal revokes linked grants). |
| `POST /api/staff/guides`, `.../{document_id}/{version}/withdraw` | Supervisor: publish a reviewed guide version `{document_id, version, title, lang: "en"\|"hi", category?, sections: [{heading, search_terms, passage, fact_key?}]}` (a version must exceed the latest; a document cannot change language) or withdraw one. |
| `POST /api/staff/visits/{ref}/status`, `/records`, `/callback/close`; `PUT /api/staff/bookings/{ref}/visit` | Visit desk: start or complete a visit, record bill or report status labels, close a callback with an outcome. |
| `PUT /api/staff/clinics/{clinic}/closures/{day}`, `GET /api/staff/waitlist`, `GET /api/staff/followups`, `GET /api/staff/bookings/{ref}/history` | Supervisor closures; waitlist, follow-up and reschedule history views. |
| `/api/staff/registry/*`, `/api/registry/*` | Patient registry desk and verified patient registration (see README). |

### Event stream and cursor

`GET /api/staff/events` is server-sent events for receptionists and supervisors (nurses get none). Resume from the `Last-Event-ID` header, or `?after=`. The cursor format is `b<n>.e<m>`: `n` is the last `booking_updates.seq` and `m` the last `call_events.seq` already delivered. They are separate sequences, so one number cannot cover both. Each frame's `id:` is the cursor after that frame, so reconnecting with the last id replays exactly the frames after it, without duplicates or gaps.

| Frame | Meaning |
|---|---|
| unnamed message, first on a fresh connect | Snapshot: the 100 most recent bookings `[{reference, slot, visitType, arrivalSupport, visitStatus, followUp}]`, followed by up to 20 recent call events. |
| `event: changes` | Booking changes since the cursor. |
| `event: call` | One audited call event `{seq, call, kind, at, detail}`, role-masked. |
| `event: stream.reset` | Cursor malformed, ahead of the head, or more than `WINDOW` (2000) behind: carries `{cursor}` of the current head and the stream ends. The client reconnects with no cursor and gets a fresh snapshot. |
| id-only frame, `: live` comment | Hidden events advance the cursor without a payload; a comment keeps idle connections alive. The server polls once a second and ends the stream when the account is deactivated. |

Example (sanitised):

```text
id: b41.e305
event: call
data: {"seq": 305, "call": "<call uuid>", "kind": "handoff.alerted", "at": "2026-12-12T05:20:00+00:00", "detail": {"nurse": "<nurse login>", "fallback": false}}
```

`GET /api/staff/calls/{call}/timeline` returns `{call, events: [...], fields: {intake, returnPurpose}}` for reception and supervisors: the newest 500 visible events for this call in sequence order, role-masked, plus the extracted intake fields (the preferred name only for supervisors). 404 for an unknown call.

Audited event kinds (`audit.py`): `turn.received knowledge.answered knowledge.abstained knowledge.conflict handoff.requested handoff.alerted handoff.accepted handoff.token_issued handoff.joined handoff.fallback handoff.resolved handoff.failed booking.pending booking.succeeded booking.failed booking.unknown booking.reconciled notification.queued notification.failed`. The log refuses unknown kinds and any key whose name looks like a code, token, secret or password. The stream and timeline expose the fields in `staff_stream.SHOWN`. Supervisors also see the fixed category `booking_transaction_failed` for unknown booking outcomes. This applies to historical events with free-text reasons.

## Handoff status and takeover

Patient-facing status (`triage.status`) for an urgent call:

| Status | Meaning |
|---|---|
| `Waiting for triage nurse` | An urgent handoff is recorded and routed to the assigned nurse. |
| `Nurse accepted` | The assigned nurse accepted. This is not a connection. |
| `Triage nurse joined` | The monitor saw an active, unmuted staff microphone in the room. |
| `Fallback open` | No nurse on duty, the 90 s deadline passed, or the nurse became unavailable: the supervisor queue owns it. |
| `Supervisor joined` | A supervisor accepted the fallback and a microphone is confirmed. |
| `Resolved` | Staff recorded an outcome. |

Staff queue states on `GET /api/staff/handoffs` for non-urgent handoffs are `Queued`, `Accepted`, `Staff microphone connected`, `Fallback open`; a hung-up call shows `Call ended`. The routine queue and the background monitor verify the staff microphone and persist the first confirmed join. Ending a joined routine call preserves its successful handoff history.

History kinds (the `handoff.` prefix dropped in the `history` array): `requested`, `alerted`, `accepted`, `token_issued`, `joined`, `fallback` (detail reason `timeout`, `no_coverage` or `nurse_unavailable`), `failed` (reason `call_closed`), `resolved`.

### Accept grant

`POST /api/staff/handoffs/{call}/accept` as the assigned nurse (urgent) or any reception or supervisor account (routine), or a supervisor once the handoff is in fallback. Returns `{token, rtc_url, call}`: a LiveKit token for that call's room only, 60 seconds, publish microphone only, `canPublishData` false, identity `staff-nurse-<call>` / `staff-supervisor-<call>` / `staff-<call>`. 403 for a different responder, 409 `This call has ended`, 404 when nothing is open. The browser console holds the queue still while the pointer is over it and checks both the returned `call` and the signed grant’s room claim against the clicked row before joining. A retry re-issues a grant but does not record a second acceptance.

## Integrations the API consumes

| Setting | Contract |
|---|---|
| `OLLAMA_URL` | `POST {url}/api/chat` with model `qwen3.5:4b`, JSON format, for intent screening and guide-passage selection. If unreachable the call fails closed to staff (`Safety screening unavailable`) and the guide abstains. |
| `LAB_STATUS_URL`, `BILLING_STATUS_URL` (+ `_TOKEN`) | `GET {base}/{visit reference}` returns JSON with a matching `reference`, `status` and timezone-qualified `updated_at`. Lab: `Processing` or `Ready for collection`. Billing: `Processing`, `Payment due` or `Settled`. An authoritative 404 clears a cached record. |
| `REGISTRY_SMTP_*`, `REGISTRY_MAIL_FROM` | Optional STARTTLS relay for verification and reminder email; otherwise the demo mailbox. |
| `LIVEKIT_*`, `PUBLIC_LIVEKIT_URL` | Room tokens and participant checks (the triage monitor). |

## Voice worker and phone gateway

The worker (`services/voice/worker.py`) joins each call's room, recognises and synthesises speech through the selected provider (`STT_PROVIDER=sarvam` default, or `local` for faster-whisper and Piper from `SPEECH_MODELS`), posts finals to `/internal/turn`, speaks the reply, polls `/internal/calls/{call}/transfer`, and after a failed turn asks `/internal/calls/{call}/outcome`. The API receives completed text turns. The local recognizer produces final transcripts only. The phone gateway (`services/voice/phone.py`, `compose.phone.yaml`) validates Twilio signatures, creates a `channel: "phone"` call through `POST /api/calls` and bridges 8 kHz mu-law audio into the room.
