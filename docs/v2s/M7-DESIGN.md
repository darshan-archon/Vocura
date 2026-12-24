# M7 design: control push and staff takeover

Today the voice worker asks `GET /internal/calls/{call}/transfer` every 2 seconds. M7 adds a link on which the API tells it
at once. `V2S_CONTROL_PUSH=1` turns it on. With 0 (default) sockets are refused and no row is written.

## 1. `control_outbox`: what changed
One append-only row per call and transaction. PostgreSQL triggers on `handoffs`, `calls`, `turns` and `pending_screens`
write it in the transaction that made the change, so no route can forget it. They cover every table that
`voice_transfer` reads, except `hospital_sessions` and `intake`, which only change together with one of these four.

- **Only for followed calls.** The triggers write nothing until a worker has bound to the call. Binding needs the flag.
- **`revision` is the number of committed rows of the call.** It cannot skip, and rises in commit order. A stored counter
  would need a lock per call. `communication`, `resolve` and the triage monitor lock only `handoffs`, while closing locks
  `calls` and then `handoffs`, so that extra lock could deadlock them. Counting needs none.
- **`ownership_epoch` is the number of rows marked `owner`**: a new worker bound, staff got a live microphone
  (`joined_at`), or staff handed back (`paused` became false).
- A row holds no facts, words, names, numbers or codes. It says that something changed. The plan allows a reference.
- Rows older than a day are deleted. A call lasts 15 minutes, so its count never falls while it is live.

## 2. `WS /internal/v2/calls/{call}/control`
Request headers: `X-Service-Token`, `X-Worker-Lease` (a UUID made once per worker job), `X-Worker-Started` (when that
job began, in ms), `X-Control-After` (last revision, or 0). Version: subprotocol `vocura.control.2`; another version is refused, and the worker polls.

Refused before the upgrade (HTTP 403): flag off, wrong or missing token, unknown version, bad lease, too many links,
unknown call. An ended call and an earlier lease are accepted and closed with their code, so that the worker stops asking.

**Lease.** An unseen lease becomes the owner and raises the epoch. The current lease may reconnect without a new epoch. An
earlier lease is closed with `REPLACED`, so two workers cannot take turns, and so is an unseen lease whose job began more than 2 s before the
owner's: a late old worker. The 2 s allow for a clock that is set back. It is refused only once two more
acknowledgements of the owner have been written down (the first may be old news). If the owner stays silent for 6 s, the
older job gets the call. After 7 s without a decision it is refused for now and asks again. At most 20 leases per call.
Binding locks `calls`, then `handoffs`, like the takeover routes, so no change can slip between it and the first snapshot.

| Server sends | Fields |
|---|---|
| `snapshot` | `revision`, `epoch`, `state` (every fact) |
| `delta` | `after`, `revision`, `epoch`, `state` (only facts that changed) |
| `heartbeat` | `revision`, `epoch`, after 2 s without another message |

The worker sends `ack` (`revision`), after applying, and `refresh` (`id`) when it sees a gap.

- `state`: phase, status, confirmed, urgentRecorded, language, awaiting_digits, conversational, reviewFirst, cloudAllowed.
  It comes from `voice_transfer` itself. `welcome` is a sentence, so it is left out. The first poll still brings it.
- The head is read before and after the facts, and again if it moved, so facts always belong to their revision.
- A reconnect with a valid cursor gets a delta: empty if nothing changed, else all facts. A cursor that is ahead, unknown
  or more than 100 behind gets a snapshot.
- Close codes: 4000 call ended, 4001 replaced (both final), 4002 bad message, 4003 not acknowledged in 6 s, 4004 the same
  worker connected again.

**Database.** One connection per API process, open only while a worker is linked. It listens for `NOTIFY` and reads the
heads of all linked calls at least every 2 s. A heartbeat follows such a read, so a dead database stops the heartbeats.
Idle calls hold nothing. Links keep one "look again" flag, not a queue, so a slow worker gets the latest state only.

## 3. `engine/control_client.py`
`Control(dial, apply, lost, replaced)` has no LiveKit import. The transport is injected; `dialer()` is the aiohttp one.

- `apply(facts, epoch, revision)` runs before the ack. Older epochs and revisions and repeated deltas are ignored.
- A gap clears `connected` and asks for a snapshot. 5 s of silence counts as a lost link.
- Loss clears `connected` and calls `lost()`. It never unmutes or resumes anything. Retry after 0.5 s, doubling to 15 s,
  with jitter.
- `replaced` is final: that worker must stay silent and must not go back to polling.

## 4. The 2-second poll
It stays. While `connected` is true the worker asks only every 10 s, as a safety net. A poll answer that was requested
before a pushed change is dropped. An accepted answer that differs from the pushed facts is newer than they are: the worker
keeps polling and takes nothing from the link until it has sent a snapshot that was asked for after the poll (`id`).

## 5. A stale worker
Its speech is stopped by the epoch in `engine/session.py`. In the API, a turn from a replaced lease, or from an older job that never linked, is still screened for
emergencies but counts as `interrupted`, which never confirms anything. Its playback receipt is refused. Refusing the turn
itself could lose "I have chest pain".

## 6. Staff pages
Built on the redesigned pages. `journey.py` turns stored rows into closed words for the call
transcript (`notes`, `actions`): each request to the hospital with its own state, and what the caller asked for, corrected items struck through.
A call without those rows gets neither field. `call_summary.py` writes the brief and recap from recorded facts,
`step_times.py` the waiting times. The queue keeps one card per call, and a
`handoff.failed` event with `call_closed` ends the ringing at once, even when an older queue answer arrives later.
Free times can be tapped only when the worker sets its `vocura.ask` attribute (M7-WIRING.md); otherwise they are plain text.
