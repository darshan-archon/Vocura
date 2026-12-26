# Vocura 3.0 | Turn authority and remaining gaps

## Before and after

Before, typed and voice entry points already shared a call lock, but subsequent stages could parse consent and a follow-up differently. The existing event reducer remains the transaction authority. A typed decision now travels with each fresh, ordinary caller turn inside that same gate. It is reconstructed on a deferred pass using the locked state. No second conversation table, remote agent or model-driven write service was added.

```text
LiveKit → worker STT → authenticated POST /internal/turn ─┐
patient + secret → POST /api/calls/{call}/text ───────────┤
                                                        ↓
     dispatch_turn → process_turn → run_turn → turn_once / transaction
       row lock, digest, epoch, replay, pending screens, recovery
       call_control.begin → prior playback, staff state, turn.submitted
       control.decision.resolve → typed Decision + references
       safety and transfer precedence → authorized reader or workflow
       gate.refused / reducer → exact proposal + actor + playout + expiry
       hospital write journal → outcome and fresh readback
       reception_memory.commit + gate.finish + decision.outcome + turns
                                                        ↓
     typed response or worker speech → playback and supersession evidence
```

- **Source of truth.** The hospital owns appointments and records. The existing call row and hospital session hold workflow facts. The reducer owns the event revision, offer identity, approval, pending operations and worker epoch. Caller speech, typed text and model inferences are proposals. A guide answers only the public question it supports. The decision records projections and sources, never credentials or a new patient record.
- **Version and repetition.** The turn count and reducer revision are different counters. `base_version` is the number of earlier persisted turns. The controller records the event revision and offer revision. A stale epoch cannot authorize a write. Retrying the same fingerprint reads the existing committed result subject to verification and ownership. Reusing an ID with different input fails. A conflicting new turn detected after deferral is rejected or sent to protective handling. Duplicate requests do not mint a second approval.
- **Safety.** Explicit warning rules and split-utterance checks take precedence. The administrative closure requires bounded language and a successful ordinary screen. A complete nonpersonal routine policy may answer a nonurgent clinical label after independent review. Incomplete screening never qualifies for hosted dispatch. Joined staff suppress automated speech. A queue, claim and confirmed audio are different records.
- **Transaction.** A read, clarification, delay, refusal, revision, status check or transfer cannot authorize a write through the gate. The booking workflow checks the original date and time against the current proposal and rechecks permissions. The reducer checks the digest, revision, playout or authenticated text display, age, owner and unsettled operations. API state changes commit together. Cross-service writes use a journal and reconciliation, not a globally atomic transaction.
- **Deferred work.** Context variables scope the decision to the current attempt. An inference deferral rolls the savepoint back, persists any required guard, releases the connection and repeats with the result. The speculative voice path runs under rollback. Model results cannot confer authorization. Admission and call lock times now have separate bounded spans. See [timings](VOCURA_3_PERFORMANCE_REPORT.md).
- **Provider boundary.** Qwen via local Ollama handles nonpublic inference. Only approved, pinned, first-turn public concepts on eligible voice calls can be submitted to the hosted transport. A local follow-up can refer to a previous public answer. No caller history is exported. See [provider evidence](VOCURA_3_GROQ_LIVE_VALIDATION.md).
- **Delivery.** A committed reply is not proof of playback. The worker checks the media epoch and current ownership and suppresses superseded text. A later authenticated voice turn supplies a receipt or the text channel supplies the displayed revision. Playback updates remain in the existing ledger and dialogue metadata. Read stale-owner or human-control terminal events separately from the ordinary path. A direct assistance button is an explicit handoff control. It does not imply a natural-language decision.

## Where authority remains incomplete

This is a consolidation inside the current controller. `Act.WORKFLOW` delegates complex input to existing protected handlers. Those handlers and some legacy dialogue fallbacks still parse words, and not all of their derived intents are represented as typed fields. The event ledger and the new gate narrow the consequences of conflicting interpretations but do not prove one semantic interpretation for every utterance. Direct overlap/speech-loss signals and staff commands remain separate protective events. Public provider eligibility intentionally differs by channel. Channel parity tests cover specific paths, not every supported workflow. A full cutover still needs typed outputs for every residual workflow, termination and identity handler, together with parity and failure-injection tests for those paths.

## Post-holdout corrections

The [first K score](../tests/evidence/K_scores.json) exposed a difference between a committed queue update and a heard warning. The API now records `urgent_notice` in the existing turn JSON, with separate origins for the safety screen and direct warning path. The short repeat-suppression window requires matching prior provenance plus a completed playback receipt or corresponding text display. A queue update that includes the emergency number cannot itself silence a new warning. This is still a coarse distinction. Two direct warnings within ten seconds may describe different events. The handoff remains urgent and is not automatically closed. Staff ownership and media fencing still apply. UI display or receipt is not proof of comprehension.

The Hindi clock interpreter now recognizes a fully specified affirmative imperative as a command only with one exact time and no question, conflicting date or negation. The workflow and gate retain the final checks. Arrival assistance can use approved accessibility information for a bounded transport and contact question. A generic plea for help cannot use this shortcut. Neither change establishes open-ended Hindi comprehension. See [K replay](../tests/evidence/K_followup_scores.json).

On the final branch, if the scoped provider decision selects local processing and a reviewed, version-checked source is already present, the API records that source and uses it directly. This prevents another planner from reinterpreting the same public question. All earlier admission guards still apply. See [provider comparison](VOCURA_3_GROQ_LIVE_VALIDATION.md).
