# The call controller: events and rules

`events.json` lists every event, `events.py` builds and checks them, `reducer.py` applies them, and `gate.py` decides when they are sent. `sequences.json` holds worked examples and `fixtures.json` valid and invalid events; both are tests. No field is for free text: only generated ids, keyed digests and reason codes.

The reducer came from `feature/vocura-2.0-plus-s` (8fecf60) and its rules are unchanged. Its effects are recorded with every event, but only one kind decides anything here: a `tool.proposed` that is rejected is not written. The staff record, the voice worker and the queue keep their own controls, which the reducer follows (docs/UNIFIED_ARCHITECTURE.md).

## Reducer

`control.reducer.reduce(state, event) -> (state, effects)`. Pure: no clock, randomness, network, database, logging or globals. It never changes its inputs. State and effects are plain JSON values. `control.state.initial(call_id, engine)` makes the first state. The event is already validated.

State fields, exactly:

```
schema 1 | call_id | engine | lifecycle "active"|"closed" | revision int | epoch int | generation int
seen      [event_id, ...]                 in order applied
turns     {turn_id: {digest, interrupted, source, at, order}}    order = 1, 2, 3...
responses {response_id: {turn_id|null, protected, status, ended_at|null}}
offer     null | {offer_id, offer_revision, tool, digest, response_id, turn_id, made_at, expires_at}
offers    {offer_id: highest revision ever made or cleared}    never forgotten during the call
offer_responses [response_id, ...]        every response that has carried an offer
operations{operation_id: {tool, digest, write, turn_id, status, unknowns int}}
staff     {phase, attempt|null, urgent bool, reason|null, muted bool}
```

An effect is `{"id": "<event_id>:<n>", "kind": ..., ...fields}`, n from 0 in list order. Kinds and fields:

| Kind | Fields |
|---|---|
| `event.rejected` | reason |
| `turn.process` | turn_id, generation |
| `playback.play` | response_id, generation (the current `state.generation`) |
| `playback.stop` | generation |
| `offer.readback` | offer_id, offer_revision |
| `operation.send` | operation_id, tool, digest |
| `operation.reconcile` | operation_id |
| `staff.request` | reason, urgent |
| `review.open` | reason |
| `assistant.mute`, `assistant.unmute`, `media.close`, `snapshot.refresh` | none |

### Rules, in the order they are checked

1. **Duplicate.** `event_id` in `seen`: return the same state and no effects.
2. Otherwise append to `seen` and add 1 to `revision`, even if a later rule rejects the event. A rejection is exactly one `event.rejected` effect (plus what the rule names) and changes nothing else.
3. **Wrong call.** `call_id` differs: reject `wrong_call`.
4. **Owner.** Source `voice` only. Epoch below `state.epoch`: reject `stale_owner`. Above: reject `unknown_owner` and add `snapshot.refresh`.
5. **Closed call.** Only `operation.reconciled`, `staff.resolved`, `safety.urgent` and `playback.*` are still handled. Anything else: reject `call_closed`.

### By event

- **turn.submitted** Known turn id: same digest and `interrupted` gives no effects, otherwise reject `turn_conflict`. A new turn is stored and `generation` rises by 1. If any unprotected response has status `approved` or `started`, emit `playback.stop`. Then emit `turn.process`, unless `staff.muted`.
- **response.approved** The id already has a `turn_id`: no effects. The event's `generation` is below `state.generation` and it is not protected: reject `stale_generation`. Staff muted: store it with status `approved`, no play. Otherwise store it, keeping a receipt that arrived first, and emit `playback.play` only if the status is `approved`.
- **playback.\*** The status only moves up: `approved` < `started` < `completed` < `unknown` < `interrupted`. A late completion therefore never hides an interruption. A receipt can arrive before its approval: store it with `turn_id` null, `protected` false. `ended_at` is the event time that set `completed`, `unknown` or `interrupted`, otherwise null. A receipt that does not raise the status has no effects. A receipt that first sets `interrupted` raises `generation` by 1 (not on a closed call).
- **offer.made** Staff muted: reject `staff_in_control`. An urgent request is open: reject `urgent_open`. `offers` already has this `offer_id` at an equal or higher revision: reject `stale_offer`, so a used, withdrawn or replaced offer never comes back. The turn is not the newest known turn: reject `stale_turn`. `response_id` has carried an offer before: reject `response_reused`, because hearing that reply says nothing about a changed offer. Otherwise it replaces the offer and records the revision and the response. `digest` identifies exactly what is offered (tool and arguments). `made_at` is the event time.
- **offer.cleared** Lower than the revision in `offers`: reject `stale_offer`. Otherwise record the revision, even if no offer is live, so that a delayed `offer.made` is refused. Clear the offer if `offer_id` matches.
- **tool.proposed**
  - Known operation id: same digest, tool and `write` gives no effects, otherwise reject `operation_conflict`.
  - Only `read` may have `write` false, and `read` must. Anything else: reject `invalid_tool`. A read is stored as `pending` and emits `operation.send`.
  - Write checks, first failure rejects: staff muted `staff_in_control`; an urgent request is open (`urgent` true) `urgent_open`; another write is `pending` or `unknown` `operation_outstanding`; the turn is not the newest turn, or not known, `stale_turn`.
  - Consent tools also need: a current offer with the same id, revision, tool and digest, else `offer_mismatch`; `occurred_at` before `expires_at`, else `offer_expired`; the turn is newer than the offer's turn, and its `at` is later than the offer's `made_at`, else `no_fresh_consent`; the turn was not `interrupted`, else `offer_unheard`; the offer's response was approved for the same turn as the offer, else `offer_unheard`; and for a `voice` turn that response has status `completed` with `ended_at` after `made_at` and no later than the turn's `at`, else `offer_unheard`. A `typed` turn needs no playback receipt, even if the spoken offer was cut off, because a released offer is on the caller's screen. `offer_expired` and `offer_unheard` also emit `offer.readback`.
  - Accepted write: store as `pending` and emit `operation.send`. A consent tool also clears the offer.
- **operation.reconciled** Accepted whatever the owner, generation, staff phase or lifecycle. Unknown operation id: reject `unknown_operation`. Status already `confirmed` or `rejected`: no effects if equal, else reject `operation_settled`. Outcome `confirmed` or `rejected`: store it. Outcome `unknown`: status `unknown`, `unknowns` + 1. The first time emit `operation.reconcile`. From the second time emit `review.open` with reason `operation_unknown`.
- **owner.changed** `epoch` must be above `state.epoch`, else reject `stale_owner`. Sets it, `generation` + 1, emits `playback.stop` and `snapshot.refresh`.
- **call.closed** `lifecycle` closed, `generation` + 1, offer cleared, emits `media.close`, then `operation.reconcile` for each `pending` or `unknown` write in id order. If the staff phase is not `none`, `review` or `resolved`: phase `review`, attempt null, `muted` false, emits `review.open` with the staff reason.

### Staff

Phases: `none`, `requested`, `claimed`, `checking`, `connected`, `recovering`, `review`, `resolved`. `muted` is true exactly in `checking`, `connected` and `recovering`. Leaving those three on an active call emits `assistant.unmute` last.

- **staff.requested / safety.urgent** Phase `none` or `resolved`: phase `requested`, attempt null, store reason, urgent true for `safety.urgent` and false otherwise, emit `staff.request`. Any other phase: only an urgent signal on a request that is not urgent changes anything (urgent true, new reason, emit `staff.request`). On a closed call `safety.urgent` from `none` or `resolved` goes to phase `review` and emits `review.open`. In `review`, it sets urgent and emits `review.open` if it was not urgent.
  `safety.urgent` on an active call also emits `playback.stop` first, and raises `generation` by 1, whenever it changes something.
  Whenever either event changes something, the offer is cleared. So do `staff.accepted`, when it moves to `claimed`, and `media.checking`. A yes from before staff were involved can never be used afterwards.
- **staff.accepted** From `none`, `resolved` or `requested`: phase `claimed` with this attempt. In another phase with the same attempt: no effects. With another attempt: reject `stale_attempt`.
- The other five events carrying `attempt` need the current attempt, else reject `stale_attempt`. A transition not listed: no effects if the phase is already the target, else reject `invalid_transition`.
  - `media.checking`: `claimed` to `checking`. `generation` + 1, emits `playback.stop`, `assistant.mute`.
  - `staff.connected`: `checking` or `recovering` to `connected`.
  - `media.lost`: `connected` to `recovering`.
  - `staff.failed`: `claimed`, `checking` or `recovering` to `requested`, attempt null, emits `staff.request` with the stored urgency. A null reason becomes `connection_failed`.
  - `staff.handback`: `claimed`, `checking`, `connected` or `recovering` to `none`, attempt null, urgent false, reason null.
- **staff.resolved** Any phase except `none` and `resolved` to `resolved`, attempt null, urgent false, reason null. In `none` or `resolved`: no effects.

`sequences.json` holds worked examples. Both the reducer and any later change must satisfy them.
