# Vocura: the old and the current architecture

| | Old | Current ("Unified") |
|---|---|---|
| Version | commit `52a375a` on `charan's-branch` | the working folder on top of it, not committed |
| Where it runs today | the site on this computer | test copies only |

**The difference in one sentence:** the services, the model, the conversation and the safety checks are the same; the current version adds a *call controller* that keeps an ordered record of each call and must agree before any visit is booked, moved or cancelled.

1. [What both share](#1-what-both-versions-share)
2. [The old architecture](#2-the-old-architecture)
3. [The current architecture](#3-the-current-architecture)
4. [Side by side](#4-side-by-side)
5. [The same call in both](#5-the-same-call-in-both)
6. [What did not change](#6-what-did-not-change)

---

## 1. What both versions share

### The services

```
   Caller (web page)                              Hospital staff (web page /staff)
        |  sound                                          |
        v                                                 v
  +-----------+     +----------------+   words    +------------------+
  |  LiveKit  |<--->|  Voice worker  |----------->|    Vocura API    |
  |  (sound)  |     |  (one per call)|<-----------|  decides replies |
  +-----------+     +----------------+   reply    +------------------+
                         |                          |      |       |
                         v                          v      v       v
                   Sarvam (cloud)              Qwen2.5  Vocura   Hospital system
                   speech to text              3B, on   data-    (own API and
                   text to speech              Ollama   base      own database)
```

| Service | Code | Job |
|---|---|---|
| Web | `apps/web` | The caller's page, the staff desk and the wall screen |
| LiveKit | ready-made | Carries the sound between caller, voice worker and staff |
| Voice worker | `services/voice` | Turns speech into words with Sarvam, sends each finished sentence to the API, speaks the reply. Changes to a spare Sarvam key when one runs out. |
| API | `services/api` | Everything that is decided |
| Model | Qwen2.5 3B on Ollama | Understands sentences and words replies. It has no access to a database or to the hospital. |
| Vocura database | PostgreSQL | Calls, turns, staff requests, events |
| Hospital system | `services/hospital` | A stand-in for a real hospital's software. It owns patients, doctors, free times and appointments. |
| Backup | `services/db` | A daily copy of both databases |

### The layers inside the API

| Layer | Main files | Job |
|---|---|---|
| Entry and turn loop | `main.py` | Takes a turn, locks the call, runs it, saves it |
| Safety | `safety.py`, `speech_rules.py`, `routing.py`, `danger.py`, `pieces.py`, `urgency.py` | Finds emergencies and medical questions |
| Understanding | `turn_plan.py`, `orchestrator.py`, `listen.py`, `steps.py`, `natural.py` | Works out what the caller wants |
| Workflow | `hospital_desk.py`, `waitlist.py`, `more_visits.py`, `returning.py` | Identity, offers, booking, moving, cancelling |
| Permission | `permission.py`, `on_behalf.py` | Who may book for whom |
| Hospital link | `hospital_link.py`, `booking_check.py` | Reads and writes at the hospital |
| Wording | `voice.py`, `hindi_voice.py` | Says the reply in a natural way without changing a fact |
| Memory of the call | `reception_memory.py`, `dialogue_state.py` | What was said earlier. It never proves who somebody is. |
| Staff | `triage.py`, `handoff_recovery.py`, `staff_stream.py`, `call_queue.py`, `pager.py`, `callbacks.py` | Handing over to a person |
| Model use | `model_gate.py`, `model_memory.py`, `ahead.py` | Time limits, order of requests, remembered answers, starting early |
| Later | `outreach.py`, `retention.py` | Reminders, deleting old transcripts |

---

## 2. The old architecture

### One turn

```
 caller's words
      |
      v
 POST /internal/turn
      |
      v
 lock the call's row ---------------------------------------------+
      |                                                           |
      v                                                           |
 1 SAFETY      fixed rules for emergency words                    |
               several turns read together (pieces.py)            |  one
               the model's screens                                |  database
                  emergency --> ring every desk, stop             |  transaction
      |                                                           |
      v                                                           |
 2 UNDERSTAND  is one of our questions open?                      |  (let go while
               yes: listen.py + steps.py                          |   the model is
               no:  turn_plan.py + orchestrator.py                |   asked, then
      |                                                           |   run again)
      v                                                           |
 3 WORKFLOW    identity, permission, offer                        |
               "yes" --> write to the hospital                    |
      |                                                           |
      v                                                           |
 save the turn ---------------------------------------------------+
      |
      v
 4 WORDING     the model rewords the reply, checked against the facts
      |
      v
 spoken to the caller
```

### How a booking was decided

1. The API found a free time and stored it on the call (`calls.offered`).
2. It read the time out.
3. The next turn was a yes. The checks were: a time is stored, it has not run out, the last reply was not cut off or held back, and `permission.py` allows it.
4. The visit was written at the hospital with the turn's id as a key, so sending the same turn twice booked once.

### Where the state of a call lived

There was no single place. Each part kept its own columns:

| Fact | Table |
|---|---|
| Time on offer | `calls` |
| Identity, moving, cancelling | `hospital_sessions`, `return_sessions` |
| Waiting-list offer | `appointment_waitlist` |
| Staff side | `handoffs` |
| What was said and understood | `turns` |
| What happened | `call_events`, for people to read |

### Weak points

- **Consent was spread out.** Each path checked a yes in its own way, against whatever time and patient were stored at that moment.
- **Consent relied on one flag.** The voice worker said whether its last reply was cut off or held back. That worked, but the flag was lost if the worker crashed. The detailed playback reports were only noted and no decision used them.
- **No owner of a call.** If a voice worker was replaced, the old one could still send turns and book.
- **No replay.** Afterwards you could read what happened, but not run it again to prove why.
- **Lost words.** What the caller said while the API was away was never read for danger.
- **Slow bookings blocked others.** The feed for the staff screen was locked during a hospital write, so an emergency on another call waited up to 3 seconds.
- **A fixed 15 minutes.** A call was cut even while staff were on their way.

---

## 3. The current architecture

### One turn

Lines marked `*` are new.

```
 caller's words
 * + number of this voice worker (owner_epoch)
 * + what became of the last reply (heard)
      |
      v
 POST /internal/turn
      |
      v
 lock the call's row ---------------------------------------------+
      |                                                           |
      v                                                           |
 * CONTROLLER, begin   a replaced worker? read for danger only    |
 *                     note what was heard, note the new turn     |
      |                                                           |
      v                                                           |
 1 SAFETY      as before                                          |
 *             an emergency ends any offer                        |  one
      |                                                           |  database
      v                                                           |  transaction
 2 UNDERSTAND  as before                                          |
      |                                                           |
      v                                                           |
 3 WORKFLOW    identity, permission, offer                        |
               "yes"                                              |
      |                                                           |
      v                                                           |
 * GATE        did they agree to exactly this?                    |
 *                no --> nothing is written, offer read again     |
 *                three times no --> a person takes the call      |
      | yes                                                       |
      v                                                           |
 hospital writes the visit                                        |
 * (a second lock in the hospital functions stops any path        |
 *  that did not pass the gate)                                   |
      |                                                           |
      v                                                           |
 * CONTROLLER, finish  note the reply, the offer in it, the result|
      |                                                           |
      v                                                           |
 save the turn ---------------------------------------------------+
      |
      v
 4 WORDING     as before
      |
      v
 spoken to the caller
 * the voice worker remembers: completed, interrupted, started or suppressed
```

### The controller

All of it is in `services/api/control/`.

| File | Job |
|---|---|
| `reducer.py` | One pure function: `reduce(state, event) -> (new state, effects)`. No clock, network, database or model. |
| `state.py` | What the state of a call looks like |
| `events.py`, `events.json` | The 21 kinds of event, and a check that each is well formed |
| `store.py` | Keeps the events and the state in the database, and can replay them |
| `gate.py` | Joins the controller to the rest of the API: `begin`, `refused`, `settled`, `finish`, `claim`, `follow` |
| `CONTRACT.md` | The rules in words |

**What the state holds**

| Part | Content |
|---|---|
| `epoch` | Which voice worker speaks for the call |
| `turns` | Order, time, typed or spoken, spoken over or not |
| `responses` | Each reply: approved, started, completed, unknown or interrupted |
| `offer` | The one open offer: operation, digest, the turn it was made in, when it ends |
| `operations` | Each write: pending, confirmed, rejected or unknown |
| `staff` | none, requested, claimed, checking, connected, recovering, review or resolved |

**The events**

| About | Events |
|---|---|
| The caller | `turn.submitted` |
| Replies | `response.approved`, `playback.started`, `playback.completed`, `playback.interrupted`, `playback.unknown` |
| Offers and writes | `offer.made`, `offer.cleared`, `tool.proposed`, `operation.reconciled` |
| Safety | `safety.urgent` |
| Staff | `staff.requested`, `staff.accepted`, `media.checking`, `staff.connected`, `media.lost`, `staff.failed`, `staff.handback`, `staff.resolved` |
| The call | `owner.changed`, `call.closed` |

Events hold ids, keyed digests and reason codes. They never hold words, names or numbers.

### When the gate says no

The checks run in this order. The first that fails is the reason.

| Reason | Meaning |
|---|---|
| `staff_in_control` | A person has the call |
| `urgent_open` | An emergency is open |
| `operation_outstanding` | An earlier write has no answer yet |
| `stale_turn` | A newer turn has come in |
| `offer_mismatch` | No offer is open, or the patient, doctor, time or operation is different |
| `offer_expired` | The offer is too old |
| `no_fresh_consent` | The yes did not come after the offer |
| `offer_unheard` | The offer was cut off, held back, never played, or spoken over |

### Three questions, three owners

| Question | Who answers |
|---|---|
| May this caller act for this patient? | `permission.py` |
| Did they agree to exactly this? | the controller |
| Is the time free? | the hospital's system |

### One booking on record

```
 offer.made  -->  playback.completed  -->  turn.submitted  -->  tool.proposed  -->  operation.reconciled
 "9:30?"          heard to the end         "yes, book it"       the gate agrees      hospital: confirmed
```

### New in the database

| New | For |
|---|---|
| `call_control` | One row per call: setting, state, refusals in a row |
| `control_events` | The events in order |
| `control_checks` | What was refused, and faults |
| `call_events.pos` | Order of the staff feed, given only as a transaction ends |
| `calls.clock_from` and three functions | How long a call may last |

### The switch

`VOCURA_CONTROL` is `on` (the gate decides), `shadow` (it only notes what it would refuse) or `off` (as in the old version). A call keeps the setting it began with.

---

## 4. Side by side

| Topic | Old | Current |
|---|---|---|
| Services, model, speech | | the same |
| State of a call | spread over several tables | those tables, and one controller state that follows them |
| What counts as a yes | checked in each path | one gate for booking, moving and cancelling |
| Was the offer heard? | trusted unless the voice worker said it was cut off or held back | not trusted until the voice worker says it played to its end |
| Yes to a different time or patient | relied on the stored offer | digest worked out again right before the write |
| Replaced voice worker | could still book | only read for danger |
| Hospital does not answer a booking | looked up by key | the same, and no other write until it is settled |
| Hospital does not answer a move or cancellation | a person takes over | the same, and the outcome is looked up before the next write |
| Emergency while an offer is open | desk rings, booking dropped | the same, and the offer can no longer be agreed to |
| Words said while the API was away | lost | read for danger later, never taken as a yes |
| Slow hospital write | other calls could wait | they do not wait |
| Length of a call | cut at 15 minutes | not cut while staff are wanted or connected, 2 hours at most |
| Proof afterwards | event list to read | events that can be replayed to the same state |
| Way back | | switch to `off`, or return to the old code on the same database |
| Extra time per turn | | 5 to 12 ms |
| Automatic tests | 1,506 | 1,636 |
| 40 unseen conversations | 30 pass | 30 pass |
| False alarms | 23 of 217 | 23 of 217 |

The last two rows matter: the new architecture makes bookings safer. It does not make Vocura understand people better.

---

## 5. The same call in both

These were run on both versions for this page, with typed turns and a stand-in hospital.

| What happens after Vocura offers 9:30 | Old | Current |
|---|---|---|
| The caller says "yes" over the offer | not booked, the time is read again | the same |
| The caller cuts it off with "is there parking?", then says "yes" | the time is read again with the answer, then booked | the same |
| The voice worker crashes while reading it out, a new one takes over, the caller says "yes" | **booked** | not booked, the time is read again |
| The stored time becomes 10:00 before the "yes" | **10:00 is booked** | not booked, the time is read again |
| The stored patient changes before the "yes" | **booked for the other patient** | not booked, the time is read again |

So the old version already handled ordinary interruptions well. The gate matters when something goes wrong inside the system. The last two rows were made by changing the database by hand. No conversation is known that causes them. The gate is there so that a future mistake in the code cannot turn into a wrong visit.

---

## 6. What did not change

- **One model.** Qwen2.5 3B understands and words. It cannot write to the hospital.
- **Safety comes first** and uses the same rules. They still need review by a clinician.
- **The staff record** is still `handoffs`. The controller follows it and does not replace it.
- **The hospital** still has the last word on every appointment.
- **The other branch's conversation engine, memory and model router** were not taken over. The reasons are in the [branch audit](BRANCH_INTEGRATION_AUDIT.md).

More detail: [current architecture and its decisions](UNIFIED_ARCHITECTURE.md), [old turn handling](V25_ARCHITECTURE.md), [test results](TEST_AND_BENCHMARK_REPORT.md), [known limits](KNOWN_LIMITATIONS.md).
