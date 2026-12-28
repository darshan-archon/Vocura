# Integration contract

## 4.0 opt-in surface

See [configuration, grants and tests](V4.md). Both gateways use the existing phone admission API, with separate origins and carrier auth. A browser Google session identifies a visitor only. The staff ticket continues to authorize desk events and device registration. The approved patient verification path is unchanged. A push, a read receipt, a staff claim and an established audio link are four different events.

## Combined V3 local candidate

Release the API, worker and web client together. The changes below are exercised in isolated tests. The local Compose stack has not been redeployed.

- `POST /internal/calls/{call}/owner` issues the voice worker epoch. Send it as `owner_epoch` on `POST /internal/turn`, playback notifications and `GET /internal/calls/{call}/outcome`. Claimed calls reject missing, future and obsolete epochs. A stale outcome returns unknown with an empty reply. Recovered content from another owner must not be spoken.
- `POST /internal/calls/{call}/playback` adds the negative phase `substituted`. A transport completion is not proof that the approved words played. On a claimed call, the next voice request needs a matching `heard.turn_id`, completed phase, `heard.after_playout=true` and no interruption for a protected write. Substitute clips, silence, overlap and missing evidence require re-presentation. A worker clock proves callback order only.
- `POST /api/calls/{call}/text` accepts `displayed_turn`, the UUID of the previous text request whose answer was presented on this call. Bind it to the original text request on retries. The close secret remains mandatory. A voice offer cannot be accepted directly over text or vice versa. Older typing clients without this evidence can still ask questions. They must update before confirming protected actions in enforcement mode.
- `POST /internal/calls/{call}/speech-loss` accepts the current positive owner epoch under the service token. On an open phone call with enforced control, a persistent recognizer outage can request review. The `requested` boolean only indicates a new request. It never proves a staff member joined. Web callers use the existing typing and urgent controls.
- Do not use mode off or shadow as a compatibility workaround. A test double in `services/api/synthetic_media.py` supplies the preceding playback receipt for older transcript tests. Explicit protocol tests bypass that helper. The public-answer adapter has no production initialization. See [release and recovery notes](VOCURA_3_WORK.md).

## Additive field diagnostics

Existing service authentication still applies. GET /internal/metrics now includes runtime release ID, source fingerprint, configured model and observed digest when available. A missing digest means unknown. Do not publish this endpoint. The authenticated POST /internal/calls/{call}/playback also accepts optional media timings defined by runtime_trace.Media. Extra fields and negative or unbounded intervals are rejected. Older workers can omit media. A turn can be committed before any speech, then started, completed, interrupted or suppressed under the existing playback rules.

turns.dialogue.runtime includes an opaque per-turn trace, release, API source, optional digest, ready_ms and up to 32 spans. The trace is derived from the call and turn IDs. It is not an authorization credential. turns.dialogue.media carries observations once available. Worker and API clocks differ. Missing measurements mean unknown. Never add values for overlapping spans. Memory version 2 is a conversation projection, never proof of permission. Staff call rows expose optional per-turn presentation fields. A handoff claim is still distinct from audio connection. See [field evidence](FIELD_ENGINEERING.md).

The surfaces below are the ones the code serves on this branch (`services/api/main.py`, `registry.py`, `staff_stream.py`, `triage.py`, `audit.py`). The API is FastAPI on port 8000 inside the compose network; the web container proxies the browser-facing paths. Everything is synthetic-data only. See the [evaluation index](EVALUATION.md) for what has been verified against each surface.

## Caller interruptions and current-call context

The service-only turn input now accepts optional `interrupted` (default false). The voice worker sets it when the prior reply handle was interrupted. It participates in the turn digest, so retrying the same ID with different interruption state is rejected. Short affirmative replies that interrupt an offer require a new confirmation after a readback. This also guards spoken agreement on hospital changes and explicit cancellation confirmations. A typed turn cannot set the flag. The flag cannot undo a submitted operation or block safety screening.

`services/api/conversation.py` resolves closed follow-ups within the existing transaction. Pending offers retain their expiry. Questions about location or preparation read active directory data. Explicit preference resets clear the pending offer, day, period and doctor choice. Identity and private confirmations use existing workflows. Public repeats recheck current guide evidence rather than playing a stored reply. See [conversation and speech checks](CONVERSATION_AUDIO.md).

## Secondary speech review

`POST /internal/calls/{call}/overlap-check` uses the service token and accepts a committed turn_id and exactly two independent track strings up to 300 characters each. The optional worker sends them asynchronously to the local API after the primary turn. Never forward them to a model or booking workflow. A deterministic warning can upgrade a matching recent negative turn on an open, unclaimed clinical or unavailable-screening handoff to urgent verification. The call and handoff are locked. `upgraded` is false for stale, unrelated, already urgent, closed, accepted or resolved cases. The audit event `audio.overlap_warning` contains the turn ID only. The worker has no authority to reduce urgency or mark a staff connection. See [scope and limitations](SPEAKER_CHECKS.md).

## Authentication

| Caller | Mechanism |
|---|---|
| Patient browser | Keep the per-call `close_secret` in memory. Send it as `secret` for this call's status, end, waiting-line and assistance requests. |
| Voice worker and phone gateway | Send `X-Service-Token` on internal requests and when opening a phone call. The phone gateway validates the carrier signature. |
| Staff | The web console uses HTTP Basic once with `X-Vocura-Client: console` on `GET /api/staff/session`, then uses the returned `X-Desk-Ticket` header. Sign out with `DELETE /api/staff/session` using that ticket. Direct scripts can still use Basic. All active accounts use the shared desk policy. Password-free sign-in is for isolated development. |

See [deployment and verification](RECOVERY_PASS.md) before upgrading a running instance.

## Caller and turn boundary

| Surface | Contract |
|---|---|
| `POST /api/calls` | Optional intake covers channel, language, clinic, preferences, device and registry credentials. Admission returns a room grant, call id and close secret. When capacity runs out, a waiting caller must use `/wait` until admitted. `/urgent` requests the priority route and `/callback` requests a return call. A full or disabled queue can return 429. |
| `POST /api/calls/{call}/end` | Send `{secret}`. Idempotent. Returns `ended` and, on first close when available, a final `progress` snapshot. A wrong secret returns 404. Unresolved staff work remains available for review. |
| `POST /api/calls/{call}/transfer` | Send `{secret}` for status, phase, attempt, confirmation and caller progress. |
| `POST /api/calls/{call}/text` | Send `{secret, turn_id, text}` with a UUID and 1 to 1000 characters. Retry the same message with the same UUID. The admitted browser call runs through the voice turn handler. |
| `POST /api/calls/{call}/assist` | Send `{secret, action}` for `staff` or `urgent`. For `audio_failed`, include the current `attempt` UUID. A stale failure returns 409. |
| `GET /internal/calls/{call}/language` | -> `{language}`. |
| `GET /internal/calls/{call}/transfer` | -> `{status, phase, attempt, confirmed, firstTime, welcome, urgentLine, urgentRecorded, awaiting_digits, cloudAllowed}` (the worker speaks changes). |
| `POST /internal/turn` | Request `{call_id: uuid, turn_id: uuid, text: 1..3000 chars}`. One call row is locked for the turn. Replaying a `turn_id` with the same text rechecks verification before returning a stored reply; a different text under a used `turn_id` is 409. Unknown or closed or older-than-15-minute call is 404. Response `{reply, fallback_after, triage, awaiting_digits}`: `reply` is localised for `hi-IN` calls (empty string while the call is paused for staff), `fallback_after` is the seconds left of the routine-handoff deadline or null, `triage` is true for an urgent nurse route, `awaiting_digits` is true while the worker should collect a spoken patient number or code. 503 `Booking outcome not confirmed` means a booking write rolled back with the turn (see below). Example bodies are in `services/api/turn-examples.json`. |
| `GET /internal/calls/{call}/outcome?turn_id=` | Read-only lookup for a turn whose response never reached the worker. Returns `{status, reply}`: `succeeded` or `failed` (a `booking_attempts` row committed with the turn; `reply` is the stored answer), `none` (the turn committed without a booking), `pending` (the call's row lock is held, so a turn is still running, or a safety screen is pending), `unknown` (nothing committed; the reply says the outcome could not be confirmed and nothing will be retried automatically). 403 wrong token, 404 unknown call, 422 missing `turn_id`. The worker asks this before apologising after a failed turn (`services/voice/outcome.py`). |

### Recovery and version compatibility

The admitted patient's urgent button requires an explicit `urgentRecorded` flag from `/assist` and an active attempt. After 3.5 seconds without confirmation, the browser offers direct contact and continues to reconcile server status. The desk uses existing alert and fallback events to refresh the queue earlier. The normal two-second polling loop remains in place. See [speech latency and limitations](SPEECH_LATENCY.md).

- A voice worker posting `bilingual: true` gets `language` and `pending_offer` alongside the ordinary turn fields. `pending_offer` signals a question that requires a complete readback. It can cover a slot, identity confirmation, cancellation or move. It never authorizes a write. When speech interrupts a question the next affirmative must not silently accept it.
- For an uncertain response the worker can add `&voice=true` to the internal outcome lookup. A committed turn with a stored reply can include `language`, `pending_offer`, `awaiting_digits` and `triage`. These reflect current call state. A superseded prompt returns empty speech. Legacy clients keep the two-field response. Keep prior settings on incomplete, pending or unknown responses and do not issue another operation under a new ID. The hospital reconciliation path can recover a booking receipt even without a stored turn.
- Web clients can supply a fresh UUIDv4 `request_id` per dial attempt. Reuse it only on a retry with unchanged intake. A matching active request returns the same call and secret and the current queue state or a renewed room grant. A changed body or ended admission returns 409 while the keyed digest exists. The retention sweep clears admission state after two hours closed. Never log the request ID or store it with credentials.
- The patient transfer response includes `urgentRecorded` for an unresolved urgent episode. An acknowledgement of recording does not establish contact. Browser status checks renew the lease for retry-aware calls. After 60 seconds without a heartbeat, early closure requires LiveKit to report the caller absent. The normal admitted-call age limit is 15 minutes. Ended handoffs remain actionable for follow-up. A waiting queue entry has its own timeout.
- `pending_screens` records the call, turn, keyed input digest and start time when a free-speech safety check leaves the call transaction. Overlapping work must not authorize an appointment. A lost screen triggers staff review after 30 seconds or on close. The outcome endpoint also returns `pending` during this interval. A patient identity dispute blocks the visit slip and handback. Start a new verified call.
- Hybrid recognition uses `awaiting_digits` and `cloudAllowed` from the service-authenticated transfer poll. Private prompts, stale or paused calls, pending safety work and missing permission block hybrid uploads. The worker rechecks before each upload. This does not protect streaming cloud mode.
- A lost cancel or move response triggers a read-only hospital `GET /api/v1/appointments/{appointment_id}/receipt/{action}` with the same `Idempotency-Key` and integration authentication. Actions are `cancel` and `reschedule`. An absent, stale, mismatched or unavailable receipt leaves the change unconfirmed and sends it to staff. Never retry a change based on an unconfirmed reply.
- `/api/staff/operations` and `/internal/metrics` expose `coverage`. The API counts distinct active accounts with an unexpired desk ticket polling handoffs within 30 seconds. Basic scripts do not count. Monitor `urgentWithoutDeskPoll`, `oldestUrgentSeconds` and `unconfirmedChanges`. A queue request does not establish an available human. The worker check on `/api/staff/system` probes HTTP reachability only.
- A confirmed absent participant on a lost urgent connection uses `STAFF_ABSENT_SECONDS` (default 5, bounded by the normal reconnect grace). Mute or uncertain probe results use `STAFF_GRACE_SECONDS` (default 15). Both start after loss is observed. See [audit follow-up and deployment order](SAFETY_RECOVERY.md).

### Booking outcome vocabulary

Booking attempts identify a confirmation by `(call_id, turn_id)`. New rows use a separate UUID primary key, `op_id`. Existing rows retain their original primary keys and use `op_id` as the turn ID when `turn_id` is null. `kind` is `book`, `reschedule` or `waitlist`. `status` is `pending`, `succeeded`, `failed` or `unknown`. A definite rejection (slot taken, no longer available) is recorded `failed` with the spoken reason. A scheduler failure or timeout rolls the whole turn back (booking, notices, attempt row), the API answers 503 and records `booking.unknown` from a fresh connection; retrying the same `turn_id` is safe and books once. A notification-enqueue failure rolls the booking back with it (atomic by design). The registry API (`/api/registry/requests/{ref}/appointments`) writes an attempt with a generated operation id.

### The event engine (`V2S_ENGINE=event`)

`V2S_ENGINE` is `legacy` (default), `shadow` or `event`. `V2S_NATURAL_REPLIES` is `0` (default) or `1`. Any other value stops the API at start. Both are stored in `call_runtime` when a call is admitted, and that row decides from then on, so a restart or a changed setting does not change a running call. A call without a row is legacy.

The requests and responses above are the same for every engine. In an event call:

- **Playback receipts are required.** After each reply the worker sends `POST /internal/calls/{call}/timing` with `turn_id`, `spoken`, `played_ms` and `interrupted`. A spoken yes books, moves or cancels only if the offer was made in the turn directly before it and was heard to the end. Otherwise the offer is read out again. If a receipt cannot be stored the answer is an error. The worker tries up to 3 times (after 0.5 and 2 seconds, not after a 4xx answer), beside the call.
- **An offer names one time.** It is stored with a digest in `call_runtime.proposal`. Before a booking, the consent rule of `reception/reducer.py` and `tool_gateway.revalidate` run in the transaction of the write. If the time was just taken, the next one is offered at once and needs its own yes.
- **Identity belongs to one family member** (`hospital_sessions.verified_subject`). When the call turns to someone else, the old patient, code and offer are dropped, and the identity check starts again, also when that happens in the middle of the check. A relative's report or bill is never answered from the checked person's record.
- If voice booking is switched off or the hospital is unavailable, the call goes to staff.
- A turn, its memory and its events are committed together. Event times always rise within a call, even if the clock is set back.

With `V2S_NATURAL_REPLIES=1`, free speech that passed the safety screen gets one more model call instead of the older dialogue call. Plain answers such as "I have never been there" are read by fixed patterns and need no second call, but only if nothing except filler words is left over. The model gets one of two short prompts: the public subjects if the words ask something, or else the meanings that fit the open question. With it go the open question, the goal, the family relation and the words of this turn with numbers hidden. It returns one meaning, or up to three subjects, from closed lists. It writes nothing that the caller hears. Code reads the facts and chooses the reply. `turns.dialogue` holds `plan` (meaning and question), `outcomes` (each part of the turn: `answered`, `asked_back` or `not_known`), and `sources`. It never holds the caller's words. If the model fails, the desk asks its question again and nothing is lost.

### Optional communication check

With `VOCURA_AUDIO_CHECKS=1` and a verified local model, the worker may call
`POST /internal/calls/{call}/audio-check` using `X-Service-Token`. Send only
`{"cue":"repeated_sound"}` or `{"cue":"fading_speech"}`. No waveform or score is accepted.
The API locks a recent open call, ignores handoffs, paused calls, waiting callers and checks
within the previous 30 seconds, or records `audio.check_in` and returns `action=ask` with
a numeric `check_id`. After the bilingual worker plays a check-in in the current language,
it waits 12 seconds. If still eligible and unanswered, repeat the request with the original
cue and `check_id`. Only the latest check, aged 12 through 45 seconds with no later caller
turn, can create a staff review. The API records `audio.unanswered` and returns
`action=review`. An ineligible or stale proposal returns `action=ignore` and an expired
or closed call returns 404. An audio cue alone cannot assign emergency priority or claim
a staff connection. See the [local checks and limitations](OFFLINE_CHECKS.md).

An active check ignores only transcripts made entirely of cough labels from the voice worker. A typed response still reaches the server. When no check is active, an isolated cough report gets clinical staff review. If additional words accompany a cough, the full turn follows the existing safety path. See the [routing evidence](SPEECH_EVALUATION.md).

## Staff read and write surfaces

| Path | Contract |
|---|---|
| `GET /api/staff/session` | The authenticated `{username, role}`. |
| `GET /api/staff/active-calls` | Active call summaries for the desk. |
| `GET /api/staff/handoffs` | Open work including `call`, `attempt`, `state`, `owner`, `urgency`, `waiting`, `ended`, `confirmed`, permissions, context and history. Sensitive desk data must stay off the wall. |
| `POST /api/staff/handoffs/{call}/accept` | Claim and obtain an audio grant. See below. |
| `POST /api/staff/handoffs/{call}/communication` | Send `{attempt, action}`. The current owner can report `failed` or mark `confirmed` after the audio check. |
| `POST /api/staff/handoffs/{call}/resolve` | Send a nonblank `note` of up to 500 characters. Requires the confirmed owner on a live call, or staff review after hang-up. |
| `POST /api/staff/access` | Issue a caller access grant: `{reference, actor: "patient"\|"proxy", identity_record, consent_record?, scope: "view"\|"reschedule"\|"intake"\|"visit"\|"status"}`. Returns the patient number and a one-time code (ten minutes). `visit` and `status` need `actor: "patient"`. Proxy grants need a recorded consent. `GET /api/staff/access` lists active grants, `POST /api/staff/access/{id}/revoke` revokes. |
| `POST /api/staff/identities` | Staff record a reviewed identity for a reference. |
| `POST /api/staff/consents`, `.../{record}/withdraw` | Staff record or withdraw proxy consent (withdrawal revokes linked grants). |
| `POST /api/staff/guides`, `.../{document_id}/{version}/withdraw` | Staff publish a reviewed guide version `{document_id, version, title, lang: "en"\|"hi", category?, sections: [{heading, search_terms, passage, fact_key?}]}` (a version must exceed the latest; a document cannot change language) or withdraw one. |
| `POST /api/staff/visits/{ref}/status`, `/records`, `/callback/close`; `PUT /api/staff/bookings/{ref}/visit` | Visit desk: start or complete a visit, record bill or report status labels, close a callback with an outcome. |
| `PUT /api/staff/clinics/{clinic}/closures/{day}`, `GET /api/staff/waitlist`, `GET /api/staff/followups`, `GET /api/staff/bookings/{ref}/history` | Clinic closures, waitlist, follow-up and reschedule history views. |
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
data: {"seq": 305, "call": "<call uuid>", "kind": "handoff.alerted", "at": "2026-12-12T05:20:00+00:00", "detail": {"desks": true}}
```

`GET /api/staff/calls/{call}/timeline` returns `{call, events: [...], fields: {intake, returnPurpose}}` for reception and supervisors: the newest 500 visible events for this call in sequence order, role-masked, plus the extracted intake fields (the preferred name only for supervisors). 404 for an unknown call.

Selected audited event kinds (`audit.py`): `turn.received knowledge.answered knowledge.abstained knowledge.conflict handoff.requested handoff.alerted handoff.accepted handoff.token_issued handoff.joined handoff.confirmed handoff.page_failed handoff.fallback handoff.resolved handoff.failed booking.pending booking.succeeded booking.failed booking.unknown booking.reconciled notification.queued notification.failed`. The log refuses unknown kinds and any key whose name looks like a code, token, secret or password. The stream and timeline expose the fields in `staff_stream.SHOWN`. Supervisors also see the fixed category `booking_transaction_failed` for unknown booking outcomes. This applies to historical events with free-text reasons.

## Handoff status and takeover

All desks see the same waiting work. A priority caller awaiting admission cannot be claimed yet.
A browser sends its per-tab `X-Desk-Session` UUID with acceptance, the communication result and resolution.
The server locks the handoff during a claim. A competing login receives 403 and a different tab using
the same login receives 409. A successful accept grants a 60-second LiveKit join token for one room
with microphone-only publishing and no data publishing. Track the returned `attempt` and retire old grants.

The elected worker checks media. Reading the queue does not run LiveKit probes. Acceptance stops ringing.
A staff microphone moves the transfer to `checking_audio`, which silences the receptionist. The console also
checks that remote audio is playing before enabling the staff confirmation. The staff member must check
with the caller. Only confirmation moves the phase to `connected`. Treat the display label “Staff joined”
as a media observation. Track `confirmed` separately.

Failed communication, an unconfirmed timeout or sustained loss releases ownership, rotates the attempt
and alerts the shared desk again. A stale audio report cannot release the new attempt. An ended call
stays reviewable. An outcome requires a separate staff action. See [the recovery checklist](RECOVERY_PASS.md)
for deadlines, pager delivery limits and evidence.

### Urgent admission, retries and operations

A queued caller may send `/urgent` while `/wait` finishes. A successful request raises
the same live queue entry once and creates the urgent handoff even when no room is free.
A client receiving `admitted: true` must use the returned token. Do not reuse the
original queued response as a media grant. An expired or closed call cannot rejoin via
a queue retry. The phone adapter retains an unconfirmed urgent keypress for another
hold redirect in the same process.

A fresh urgent report can upgrade an active handoff without ejecting a joined responder.
During staff control a new text turn still receives deterministic warning checks.
Ordinary automation remains suspended. A new urgent episode after resolution archives
the previous episode. A repeated typed turn keeps its original ID and cannot by itself
reopen an episode. Queue history and the event stream share the staff field allowlist.

An uncaught PostgreSQL operational error returns HTTP 503 with an unconfirmed outcome
and `Cache-Control: no-store`. A dropped response alone cannot establish rollback.
Reconcile the original request before starting another operation.

`GET /api/staff/operations` and `GET /internal/metrics` include `handoffs` with
counts of unresolved urgent calls awaiting communication confirmation
(`urgentUnconfirmed`), unresolved ended urgent calls (`urgentFollowUp`) and open
screening failures (`screeningReview`). The first requires staff pickup or a communication
check, the second needs human review after hang-up and the third needs manual screening.
See [the failure probes and measured limits](RELIABILITY_PASS.md).

## Integrations the API consumes

| Setting | Contract |
|---|---|
| `OLLAMA_URL` | `POST {url}/api/chat` with the model in `VOCURA_MODEL` (default `qwen2.5:3b`), for the urgent check, understanding the caller and wording replies. If unreachable the call fails closed to staff (`Safety screening unavailable`) and the guide abstains. |
| `LAB_STATUS_URL`, `BILLING_STATUS_URL` (+ `_TOKEN`) | `GET {base}/{visit reference}` returns JSON with a matching `reference`, `status` and timezone-qualified `updated_at`. Lab: `Processing` or `Ready for collection`. Billing: `Processing`, `Payment due` or `Settled`. An authoritative 404 clears a cached record. |
| `REGISTRY_SMTP_*`, `REGISTRY_MAIL_FROM` | Optional STARTTLS relay for verification and reminder email; otherwise the demo mailbox. |
| `LIVEKIT_*`, `PUBLIC_LIVEKIT_URL` | Room tokens and participant checks (the triage monitor). |

## Voice worker and phone gateway

The worker joins each call's room, posts completed speech turns to `/internal/turn` and
speaks the localized reply. `STT_PROVIDER=sarvam` uses cloud streaming, `local` uses
Whisper or IndicConformer and Piper, and `hybrid` optionally sends completed Hindi turns
to Sarvam with local fallback. [Hybrid scope and budget](SPEECH_EVALUATION.md#safe-demo-configuration).
The [Exotel gateway](../README.md#inbound-phone-calls) authenticates the Voicebot WebSocket
at `/phone/media`, checks the account SID and rejects duplicate call SIDs. It creates
a `channel: "phone"` call and bridges 8 kHz, 16-bit mono PCM between Exotel and LiveKit.
Keypad events and hang-up arrive on the same connection.

The worker has a 20-second delivery budget including one possible retry with the **same**
turn ID and text on connection failures or HTTP 502/504. For an uncertain response,
including a read timeout, malformed success or 503, it looks up the original outcome
with a separate six-second deadline. It does not look up or retry a rejected 4xx turn
except for a 408 outcome check. In particular, 409 can indicate different text under
the same ID and the outcome endpoint does not accept a text fingerprint. If the
outcome cannot be confirmed, the worker directs the caller to contact staff directly.
This message does not establish a handoff. A deadline cannot cancel a server-side commit.

The worker requires both `phase` and `status` for transfer monitoring. An incomplete
poll cannot release human control. Staff takeover suspends reception and detaches the
agent's speech input. An explicit cleared state with no live takeover microphone
restores it. See [recovery checks](RECOVERY_PASS.md#voice-delivery-and-privacy-review).

### Optional public answer on the unified voice path

The existing authenticated `POST /internal/turn` request is unchanged. A screened public definition may carry `discard_on_interrupt: true` alongside `interruptible: true`. The worker must suppress a stale answer and never queue it for a later question. This hint never grants consent or alters urgent, handoff or booking authority. The authenticated `GET /api/staff/runtime` adds a `groq` object with enabled status and optional process counters. The hosted provider is disabled by default. See the [restricted provider report](VOCURA_3_RESTRICTED_PROVIDER.md) for lifecycle, database fencing and test boundaries.
