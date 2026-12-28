# Navigation root cause before changes

The voice worker and typed submissions reach main.process_turn and decision.resolve. The controller records revision, offer and ownership, but has no explicit back destination. Workflow help and waiting can answer a question without changing hospital_sessions.stage. In hospital_desk the code handler checks expiry then treats a non-digit reply as ASK_CODE. reception_memory.edit_draft applies only to confirm_phone. A caller in code, move or cancellation therefore lacks a transition to reopen an earlier identity field. A different phone must never redirect a challenge. No evidence yet of a delayed SMS writing the old stage back. The message POST is synchronous, and delivery itself does not grant authorization. Keep the existing locked turn, duplicate-turn protection and media outcome controls.

## Implementation and ownership

Both /api/calls/{call}/text (authorized_text) and /internal/turn feed main.process_turn. In control/decision.py the existing resolve function identifies an Edit action with origin navigation. A stale, language-uncertain or paused turn is ineligible. Main retains emergency, identity-dispute, handoff and late-turn handling. The selected action is applied by control/navigation.py inside the locked attempt. The caller's transcript is never used as an authorization grant. No extra model request is needed for the closed navigation grammar. Existing language understanding, date and doctor handling continue to handle concrete selections outside this grammar.

The control decision includes base version, controller revision and source. The reducer checks the session stage and pending writes before changing an active workflow. It uses existing hospital_sessions, calls, intake and slot_holds. A transition is committed with its turn. The existing controls for duplicate turns, ownership, audio receipts and interrupted confirmations still apply. The intake adapter uses the same Edit classification after checking its draft owner. No model or SMS delivery callback is allowed to restore an expired proposal.

* Phone correction withdraws the challenge before asking whether to enter a different number. Go back at a code prompt reopens phone input immediately. A separate readback precedes lookup. The original workflow request survives. A corrected number is never written to a patient record.
* hospital_sessions.edit_patient binds a correction during a protected change to the patient already identified. A second number without that patient receives the same message whether or not someone else is on file. Lookup does not issue an OTP. Identification must run again. A fresh request after a full restart is a separate identity flow.
* A new code supersedes the old digest. A failed attempt cannot be reset through resend. Hospital message limits remain enforced. The hospital queues messages synchronously. A request that has already left Vocura may still deliver after correction. A late message cannot independently write patient state. There is no carrier cancellation, and a slow send may still delay a subsequent turn.
* Back from a replacement time withdraws that proposal. Back from an uncommitted name confirmation asks for a new name. Skip cannot skip identity checks. Cancelling a request is distinct from cancelling a booked visit. Existing appointment reset, second-visit withdrawal and staff handoff retain their specialized transitions.

The existing event log adds navigation.transition (action, source and destination step, and for hospital turns base version and turn ID), verification.invalidated (purpose and version) and hospital.demo_verification (purpose). These are recorded by the backend. No phone, date of birth or code is included. Existing hospital.code_sent records real requests. The staff projection only exposes allowed details. The existing turn decision is still the source of interpretation. This is not a new event store or full event sourcing of every historical workflow.

## Demo configuration

Localhost uses compose.demo-no-sms.yaml in addition to the existing Compose layers. The API requires development, the local password-free desk, the built-in hospital URL and the explicit switch. The authenticated hospital /api/v1/demo-verification route must also acknowledge development with no external mapping, source URL or SMS gateway. Code-gated synthetic transactions use a separate local-demo marker for five minutes. It is not accepted with the switch off. No real SMS success or durable code verification is recorded. Normal phone and DOB matching still apply. The standalone return code in returning.py, staff authentication, restrictions requiring a person and clinical escalation remain separate. Never use this overlay with real records.

To restore SMS verification, use the same local Compose environment (including the existing Groq environment), omit the demo overlay and recreate just api and hospital. To enable again, add -f compose.demo-no-sms.yaml before up. Check the staff runtime demo_sms_skip_requested setting and confirm the hospital eligibility separately. Do not recreate services during active calls.

```powershell
docker compose -p vocura -f compose.yaml -f compose.override.yaml -f compose.groq-demo.yaml up -d --no-deps --no-build --wait api hospital
```

Database migration: the nullable edit_patient bigint column is additive. Older code ignores it. If retiring it, first drain calls and revert the application, then the optional rollback is ALTER TABLE hospital_sessions DROP COLUMN IF EXISTS edit_patient. No rollback was run.

## Verification commands

From the Combined checkout with prepared local images, test data and models:

```powershell
python -B -X utf8 tests/v3_lab.py all
python -B -X utf8 tests/v3_lab.py restart
python -B -X utf8 tests/v3_lab.py navigation
python -B -X utf8 tests/evidence/worker_trial.py navigation
```

The timing probe uses synthetic patient records, a fake hospital transport and no live language model. Across ten API calls median command classification took 0.029 ms, transition 14.214 ms and end-to-end back 84.216 ms (max 117.339 ms). The separate synthetic message POST during setup took 1.338 ms median. This is not carrier time. Timings include contention with the regression runner.

## Reproduction and results

The original control sequence is covered by test_navigation.NavigationTests.test_back_from_code. It requests a reschedule, confirms a phone and DOB, reports an undelivered code, corrects the number, confirms the edit and receives a readback. The wrong number cannot redirect the challenge. The original number must pass identification again. A subsequent back invalidates the new challenge. Both the recognition worker endpoint and authorized browser text endpoint have navigation tests. The delayed-send fixture uses a blocked transport and concurrent back submission in two threads, not a carrier.

Initial runs exposed a stale-session SQL binding error, lost doctor choices, a withdrawn second visit losing its first patient, and regression in reset/withdrawal behavior. Fixed these and reran the failing scenarios. Earlier failed run totals are not counted as passes. The final clean all run passed 1,619 API tests per mode in 530 seconds, 234 voice tests, 83 hospital tests, linked, restore and race stages. Restart and two-API checks also exited successfully in their separate group. Tests use both demo-on and normal OTP configurations. The existing worker uses interruption receipts and owner epochs. A speech interrupt is not a confirmation.

In the real local worker trial, a synthetic patient was created in an isolated demo hospital. The test used typed setup and number readbacks plus a Piper-generated English “No, go back” through LiveKit, real local speech recognition and audio output. It checked the new prompt and rejection of the replacement number. The first run during heavy API testing passed with first audio at 12.94 seconds. Repeating after the suite finished passed at 2.03 seconds to first audio. Two samples do not establish a general distribution. The loaded delay is a performance concern, not a latency target.

### Remaining limits

This is not general free-form undo. Navigation uses bounded multilingual expressions plus the existing dialog engine. It does not reverse committed operations, edit a registered contact, remove standalone return credentials, or replace the other workflow controllers with a single universal event reducer. More complex multi-field corrections may require clarification. The verification POST uses the existing synchronous transaction boundary. The tests do not prove every ordering of delayed carrier, model and media events. Existing worker and transcript tests do not establish natural live barge-in across languages. No volunteers, live carrier, protected hospital records or paid provider traffic were used for the above probes.

## Rescheduling under interruption

The controller recognizes a switch to rescheduling during appointment setup. The current contact and proof gates still apply. In a verified move, repeating the goal withdraws the proposed slot. An ordinal can be completed by a month within sixty seconds. An ambiguous date withdraws the proposal and prompts for one date. A time-only correction keeps the day. A specific unavailable day no longer silently falls back to another day.

The active move draft keeps offered hospital slot IDs in hospital_sessions.move_choices, scoped to the appointment being changed. Try “go back to the second option”, “previous option”, “पहला विकल्प”, “go back to the date”, “peeche jao” or “go back to the beginning”. Reopening checks the original appointment, proof, clinician, department and schedulable times again. It still needs a newly heard or displayed proposal and consent. Repeated back commands can walk through time, doctor and re-verification. Changing identity or starting over clears the move draft. A reset cannot undo a completed hospital write. This is scoped navigation, not unrestricted transcript replay. Previous options refer to generated proposals and may include a cut-off response.

### Voice evaluation

Run `python tests/evidence/worker_trial.py nav-load` and `python tests/evidence/worker_trial.py load` from the checkout with built local images and the fixtures described in [Quiet mixed calls](QUIET_MIXED_CALLS.md). The runner creates a disposable linked hospital and isolated LiveKit stack. Client audio includes any filler. The first sound can also catch residual speech, especially at goodbye. The [recorded results](../tests/evidence/combined_move_load.json) keep both the failed and successful instrumented runs. Room ranks in server timings are independent of client labels. Recognition is part of turn duration. Model waits are part of API time. Do not add overlapping measurements.

Three concurrent English Piper back commands took 7.57, 7.64 and 7.57 seconds before shortening the padding and 2.98, 3.07 and 2.75 seconds after. Both runs passed all three. The old 12.94 s result was a different workload. During simultaneous API regression traffic a separate booking batch completed six calls but a greeting took 18.63 seconds. The subsequent isolated instrumented run completed five of six, timing out at the second English opening. After structured scheduling routing, six of six finished with matching receipts and disconnects. For sixteen non-farewell voice turns, median first audio was 4.575 seconds, maximum 9.06. The two English booking requests spent 187 and 107 ms inside the API. Hindi spellings were expanded after this run. These are small samples with varying contention, not a capacity guarantee.

The three-room scenarios use real L2-ARCTIC ASI and RRBI a0390 excerpts, a DataHive Hindi greeting, Piper prompts and typed synthetic identification and confirmation. They do not measure unscripted patient conversations, Groq, telephony, word error rate or clinical safety. The emergency regression uses a synthetic transcript. The original live classifier output was not captured.

### Interruption replay

Run `python tests/evidence/worker_trial.py barge booking` for an interruption during the welcome and a separate long spoken booking. The caller started speaking after 28 audible packets. The API recorded the interrupted reschedule and asked for the mobile number. Recognition later returned “Now go back” for “No, go back”. This initially repeated the code prompt. The navigation parser now accepts a temporal adverb only on an otherwise complete back command. A negation or a danger clause must not qualify.

In the other room, a Hindi and English booking passed greeting, booking, real English time preference, a pause, Friday morning correction, repeat, spoken phone, readback, registration, spoken name confirmation, date of birth, doctor clarification, explicit confirmation, disconnect and matching receipt. No typed recovery was used in this run. Its appointment outcome is independent of the failed interruption case.

After the repair, `python tests/evidence/worker_trial.py barge nav2 nav3` passed all three rooms. One interrupted the welcome and two started by text. Each sent a spoken back command at the verification step, reopened identity and rejected redirection. Client times for the command were 2.32, 2.10 and 2.26 seconds. The API handled those turns in 85–116 ms. Early recognition overlaps the digit pause, so zero remaining recognition time on a receipt does not imply zero compute. The fixtures do not simulate every kind of overlap.

Run `python tests/v3_lab.py moves` for the isolated API suite. Final result 326 tests per mode in 112 seconds. The targeted voice suite passed 152 tests. Localhost is separate, using the existing Sarvam and Groq configuration. Running files matched the checkout. No measured live provider timings are claimed.
