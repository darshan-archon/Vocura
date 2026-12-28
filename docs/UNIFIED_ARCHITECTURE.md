# Vocura Unified: how it works now

The model understands the caller. Plain code decides what happens. The hospital's own system has the last word on appointments.

This is the one description of how a call is controlled. It joins two versions of Vocura: `charan's-branch` at 52a375a (called A below) and `feature/vocura-2.0-plus-s` at 8fecf60 (B). What was taken from each, and why, is in [BRANCH_INTEGRATION_AUDIT.md](BRANCH_INTEGRATION_AUDIT.md). The wording and understanding side is described in [V25_ARCHITECTURE.md](V25_ARCHITECTURE.md), which still holds.

## One turn, from words to answer

1. **The voice worker** sends the caller's words to `POST /internal/turn`. With them go two facts: its number for this call (`owner_epoch`) and what became of the last reply (`heard`: completed, interrupted, started or suppressed).
2. **The call's row is locked** in the database. Everything below happens in one transaction, so a turn is kept whole or not at all. The lock is let go whenever the model is asked, and the turn starts over with the answer.
3. **The controller is told** (`control/gate.py`, `begin`): what was heard, who has the call, and that there is a new turn. Words from a voice worker that has been replaced are read for danger only.
4. **Safety comes first** (`safety.py`, `danger.py`, `main.py`). Fixed rules, then the model's screens. A possible emergency rings the desk, ends any offer and goes no further. If the model cannot be reached, words the rules cannot clear go to a person.
5. **Understanding** (`orchestrator.py`, `steps.py`, `listen.py`, `contextual.py`). The model names what the caller means. It never writes to the database or the hospital.
6. **The workflow** (`hospital_desk.py`, `waitlist.py`, `more_visits.py`) looks up free times, checks identity, and asks `permission.py` whether this caller may act for this patient.
7. **The gate** (`gate.refused`) is asked before a booking, a move or a cancellation. See below.
8. **The hospital** is asked to write, with a key that makes a repeated request harmless.
9. **The controller is told the result** (`finish`): the reply that was approved, and the offer it reads out.
10. After the commit, the model may put the reply in friendlier words (`voice.py`). It may not change a fact.

## The three questions before a write

| Question | Who answers | When |
|---|---|---|
| May this caller act for this patient? | `permission.py` | Before a time is offered, and again as the visit is written |
| Did they agree to exactly this? | the controller, `control/` | Right before the write |
| Is the time free, does the visit exist? | the hospital's own system | As it writes |

None answers for another. What the conversation remembers never answers any of them.

A yes counts only if all of this is true:

- an offer is open, and it is for the same call, patient, doctor, time and operation (compared by a keyed digest that is worked out again from the values about to be written);
- the reply that read the offer out was heard to its end;
- the yes came in a later turn, and was not spoken over the offer;
- the offer has not run out, been replaced or been withdrawn;
- no urgent request is open and no member of staff has the call;
- no earlier write on this call is still without an answer.

Otherwise nothing is written and the offer is read again. After three refusals in a row, or at once if the controller itself has failed, the call goes to a person ("Confirmation needs staff").

There is a second lock: `gate.require` sits inside the functions that send the request to the hospital. A path through the conversation that skipped the gate would raise an error there instead of booking.

## The controller

`control/reducer.py` is one pure function: `reduce(state, event) -> (new state, effects)`. It has no clock, network, database, model or logging. The events are in `control/events.json` and the rules in [control/CONTRACT.md](../services/api/control/CONTRACT.md).

- Every event is kept in order in `control_events`, with the state after it in `call_control`. Replaying the events gives the same state. `python -m control.gate` checks that for recent calls. `python -m control.gate <call id>` lists what happened on one call and why a visit was or was not booked, without names or words.
- Events hold ids, keyed digests and reason codes. They hold no words, names, numbers or symptoms. They are deleted together with the transcript (`retention.py`).
- The chain of a booking can be followed by id: `offer.made` → `playback.completed` → `turn.submitted` → `tool.proposed` → `operation.reconciled`.

## Who is in charge of which fact

| Fact | Where it is decided | Who follows it |
|---|---|---|
| Appointments, patients, free times | the hospital's system | Vocura's copies (`bookings`, `slots`) |
| Which voice worker speaks for the call | controller (`epoch`) | the turn |
| Whether an offer can be agreed to | controller (`offer`, `responses`) | the workflow |
| Whether a write is open or unanswered | controller (`operations`), together with the `booking.unknown` event that holds the key | `booking_check.py` |
| The time on offer | `calls`, `hospital_sessions`, `return_sessions`, `appointment_waitlist` | controller |
| Staff: requested, accepted, joined, lost, handed back | `handoffs` | controller, voice worker, desk |
| Whether something is an emergency | the safety code of A | `handoffs`, controller |
| What the caller said earlier | `turns` and the facts kept with them | understanding only |

`handoffs` was not replaced. It is what the desk, the queue, the pager and the voice worker already use. Two owners of one fact would be worse than one follower.

## When something fails

| Failure | What happens |
|---|---|
| The model does not answer | Fixed rules still ring for danger. Words they cannot clear go to a person. |
| The hospital does not answer a booking | Never repeated blindly and never called booked. The next yes, or the background check, asks the hospital by the same key. |
| The hospital stops answering altogether | After three requests without an answer the next ones fail at once and one at a time asks again (`hospital_link.BREAKER`), so callers who do not need it are not kept waiting. |
| The hospital does not answer a move from the day waiting list | The move was written down first. The same one is asked for again, with the same key and only from the slot the visit was in (`day_wait.py`). |
| A background job hangs | Logged once after several missed passes. `jobSeconds` in the desk's operations status shows the time since each job's last pass (`leader.py`). |
| The hospital does not answer a move or a cancellation | A person takes over. The outcome is looked up before anything else may be written. |
| The controller has a fault | It is noted in `control_checks`. Nothing is booked, danger still rings, and the call goes to a person. |
| The voice worker restarts | The new one claims the call. The old one can no longer book or answer. |
| The API cannot be reached for a while | The voice worker keeps the caller's words and hands them in later. They are read for danger. A late yes books nothing. |
| Staff take over | Vocura is silent until they hand the call back. Offers from before cannot be agreed to. |

## The switch

`VOCURA_CONTROL` is `on`, `shadow` or `off`. A call keeps the setting it began with.

- **on** (the default): the gate decides.
- **shadow**: the controller watches and notes what it would refuse. Nothing changes for the caller.
- **off**: it is not used. Calls work as they did in A.

## Decisions

| Decision | Other choices | Why | Risk | How it was checked | Still unsure |
|---|---|---|---|---|---|
| Keep A's conversation, add B's controller | Use B's engine; write a new one | A does far more (permission, family booking, waiting list, handoff, desk). B's strength is its controller. | Two styles of code in one place | Same scenarios on both, see the test report | B is better on some follow-up questions |
| Run the controller inside the turn's transaction | A separate service or queue | Consent and the write are settled together. No new failure in between. | A slow controller would slow the turn | Measured, see the test report | |
| A gate before the write, and no other effect carried out | Let the reducer's effects drive staff and voice | The staff and voice paths of A already work and are tested | Effects are recorded but not used | Tests follow the staff record through every phase | Could be extended later |
| The receipt for a reply travels with the next words | A separate message | The yes and the proof that the offer was heard arrive together and cannot overtake each other | A client that sends none | Tested for every phase | |
| Older clients without receipts are taken at their `interrupted` flag | Refuse them | Test tools and a worker from before the update keep working | Weaker proof for those | Only used when neither a number nor a receipt is sent | Can be removed later |
| On by default | Shadow by default | It only ever makes a booking stricter, and a refusal costs one more question | A caller may hear an offer twice | Full test suite, spoken path in the worker's tests | Not yet watched on many real calls |
| Keep A's memory | B's memory manager | See the audit | | | |

## Limits of this design

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). Nothing here is a claim of clinical safety. The rules for what counts as urgent need review by qualified clinicians before any real patient depends on them.
