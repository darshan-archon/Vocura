# What was taken from each branch, and why

| | Branch | Commit |
|---|---|---|
| A | `charan's-branch` | `52a375a` |
| B | `feature/vocura-2.0-plus-s` | `8fecf60` |

Neither branch was changed. The work is in the working folder of `charan's-branch`, not committed.

## Taken from B

| Part | Where it is now | Changed? |
|---|---|---|
| The pure reducer | `services/api/control/reducer.py`, `state.py`, `actions.py` | No, only the import path |
| Event contract and its checks | `control/events.py`, `events.json`, `CONTRACT.md` | No |
| Worked examples | `control/sequences.json`, `fixtures.json` | No |
| Its tests | `test_control_reducer.py`, `test_control_sequences.py` | Only paths. 70 tests |
| Ledger with replay | `control/store.py` | Rewritten for A's tables: one row per call, kept in the turn's own transaction |
| Ownership number for the voice worker | `main.py`, `voice/worker.py` | The idea. The number travels with each turn instead of a separate connection |
| Consent that knows what was heard | `control/gate.py`, `voice/worker.py` | The rule is B's. The receipts come from A's worker |
| Shadow mode | `VOCURA_CONTROL=shadow` | The idea. It compares the gate's decision, not a second conversation |
| Settling a write without an answer | `control/gate.py`, `booking_check.py`, `hospital_desk.py` | B's states joined to A's lookup by key |
| Its benchmark conversations | used for testing, not copied into the project | |

## Kept from A

Safety rules and model screens, permission for booking on behalf of others, identity checks, booking with keys, several visits in one call, the waiting list, the connection to a hospital's own database, the staff handoff with its media checks, the queue, the pager, the desk, reminders, retention, and the way replies are worded. B was cut from an older version and has none of the newer parts.

## Not taken from B

| Part | Reason |
|---|---|
| Its conversation (`event_desk.py`, `planner.py`, `extract.py`) | B's own notes say its engine scored 29 of 40 on its locked conversations against 30 of 40 for its older engine, and it stays switched off there. It has no family permission, no several visits and no waiting list. It would replace working features. |
| Memory manager | Well made, with a clear rule that memory is never permission. A already keeps the patient, the subject and the preferences per call. A second memory would be a second owner of the same facts. |
| Tool gateway | Its idea, checking the exact terms again right before the write, is in the gate. Its read functions repeat A's. |
| Model router and providers | Made for choosing among several models and paid services. This project uses one local model. |
| Speech router, remote speech | Speech stays with Sarvam and its spare keys. |
| Phrase by phrase playback | A's voice library already stops at once and reports what was played. No fault was found that this would fix. |
| Control connection from API to worker | The worker asks every two seconds and at every turn. One more connection is one more thing that can fail. Worth another look if takeover ever has to be faster. |
| Documents and letters | Not part of this task. |

## Faults found in A while joining them

Each has a test.

| Fault | Effect | Fix |
|---|---|---|
| A yes booked when the voice worker had crashed while reading the offer, or when the stored time or patient had changed since. Ordinary interruptions were already handled. | A visit the caller did not agree to | The gate |
| "Okay, go back to the booking" counted as a yes | A visit nobody agreed to | `steps.consents`: "okay" with other words after it is no consent |
| A replaced voice worker could still book | Two voices on one call | Ownership number |
| A time marked as taken by the caller's own lost booking | "Another patient has taken that slot" | `waitlist.book` asks the hospital under the first key |
| "I want to see an eye doctor instead" kept the first doctor | "Instead" was read as a doctor's name | `natural.py`, `steps.py` |
| "Hindi mein baat kar sakte hain?" was answered in English | Language not switched | `conversation.asks_to_speak` |
| "और खाने की जगह है क्या?" was not understood | Canteen not found | `dialogue_tools.py` |
| A parking question was also answered with "which doctor?" | Confusing | `orchestrator.py` |
| "My name or my mother's name?" was not answered | Caller left guessing | `steps.py` |
| "I don't want to talk to staff, just tell me the visiting hours" called staff | Needless call for staff | `routing.without_refusals` |
| An emergency waited 3 seconds for somebody else's booking | Late alarm | `schema.sql`, `staff_stream.py` |
| A call with staff on the way was cut at 15 minutes | Lost caller | `call_live` in `schema.sql` |
| Words said while the API was away were lost | A missed emergency | `voice/outcome.py`, `voice/worker.py` |
| A caller over the turn limit who mentioned a health matter was only told to slow down | A missed health matter | `main.py` |

## Old tests that were changed, and why

No test was removed or made weaker.

| Test | Change |
|---|---|
| `test_booking_outcomes`, `test_shared_times` | The caller now hears the time before saying yes. A time put straight into the database was never read out. |
| `test_audit_recovery` | A call with staff requested stays open after 16 minutes, and ends after 2 hours. |
| `test_booking_check` | The time is also marked as taken, which is the harder case. |
| `test_hospital_desk` | A queue number of 26 clashed with "December 26" on Christmas Day. |
| `test_holds_up` | One sentence was replaced, because the fixed rules already caught it. |
