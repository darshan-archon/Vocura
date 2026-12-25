# VOCURA 2.0+S | Hybrid voice architecture and implementation guide

**For Claude Code, Astra CLI and the VOCURA engineering team**  
**Status**  Proposed rebuild. No branch, migration, provider switch or test run is implied by this document.  
**Reviewed baseline**  [darshan-archon/Vocura at 680e774](https://github.com/darshan-archon/Vocura/tree/680e774ec68061dee4e1b50890be8400be3a19da), local branch `my-fixes`. All source paths below are relative to the repository root.  
**Architecture decision**  VOCURA 2.0+S is one hybrid receptionist. This name supersedes “2.0 B” and “3.0”. SAHAY informed the design. Build independently without copying its code or depending on its services.
**Integration owner**  Prashanth. Assign voice, dashboard and independent test reviewers at kickoff.

**Quick navigation**  [Architecture](#3-target-architecture) · [Provider policy](#4-routing-and-provider-boundaries) · [Build sequence](#8-build-sequence-for-the-implementing-agent) · [Test lab](#9-test-lab-and-reproducible-commands) · [Benchmarks](#10-acceptance-and-model-selection) · [Deployment and cost](#11-deployment-operating-cost-and-team-ownership) · [Rollback](#12-rollout-risk-and-rollback) · [Handoff](#13-agent-handoff-and-definition-of-done)

## 1. Start here

**Scope for Astra CLI and Claude Code.** Deliver one application, one event-driven engine, one set of APIs, one data model and one patient/staff experience. Local execution is the baseline and fallback. Cloud describes where a permitted adapter runs. Hybrid describes the architecture that can combine them per task. Do not build three products, launchers, branches, orchestration paths or deployment stacks. An experiment ID grants no permissions.

### Four phases for one system

| Phase | Implement in order | Evidence required to advance |
|---|---|---|
| **1 · Build the core locally** | M0–M7 in §8. Isolate the lab, baseline legacy, add reducer and durable memory, integrate the hospital, wire real local providers, enable interruption and contextual replies under policy, then connect staff controls. Simulate external services only. | Replay the reference journey below and a separate confirmed booking against the linked synthetic hospital. Verify one durable booking after retry, zero external inference, safe interruption, takeover, handback, hangup and rollback. Apply §10 thresholds. Record physical testing separately. |
| **2 · Introduce one managed capability** | M8.1. With separate authorization, route only eligible synthetic recognition to Sarvam. Keep the model, synthesis, state, safety, hospital and media local. | Trace allowed and denied requests, reconcile cost, demonstrate recovery on outage and repeat the local journey with access revoked. Without authorization, stop at the simulated integration. |
| **3 · Measure and select routing** | M8.2. Compare the local control with approved candidates on identical inputs. Change one component at a time. | Deliver a scorecard, failure traces and a recommended per-task routing policy. Keep an existing route where the evidence is inconclusive. |
| **4 · Prepare private deployment** | M8.3. Package the same services and chosen policy for a repeatable private deployment. Optimize capacity and recovery. | Rehearse isolated install, restore, load, two-device media, outage and rollback. Publish limits and unverified capabilities internally. Live hosting requires separate authorization. |

**Execution rule.** Each phase ends with M10 review. Pause for approval before starting the next phase. A blocked gate stays open. Record exactly what was simulated, observed or skipped. M9 is optional. The sequence below defines future engineering work and grants no permission to spend, publish or alter the running demo.

**The reference journey.** A caller asks about an eye appointment for their mother after 5 PM, asks about parking, switches to Hindi, changes the day, interrupts an offer and asks for a person. Preserve the right subject and preferences. Do not reveal the relative's records. Answer parking from the current approved guide, check the real roster and explain unsupported filters. Never treat the interruption as confirmation. The desk sees a concise summary, urgency, verification status and unresolved task. Both people hear each other. The AI stays silent during takeover. If transfer fails, recover the same request once. Repeat a second branch with verified, authorized booking and prove exactly one hospital appointment.

### Copy this first instruction into the CLI

> Work only in the existing Vocura-2.0-S worktree on feature/vocura-2.0-plus-s. Read this guide, repository instructions, CLAUDE.md, current state and tests/v2s/README.md. Start with read-only M0 reconciliation. Report HEAD, dirty paths, existing evidence, gaps, conflicts and the smallest next diff. Preserve unfinished work. Coordinate one writer per file. Implement only an explicitly authorized milestone, test with isolated synthetic data and stop with §13 evidence. No commits, pushes, external inference or changes to the original stack.

**How to use this plan.** Sections 2–7 define the contract. Section 8 is the ordered change list. Sections 9–11 specify verification. Sections 12–13 cover rollout and handoff. A named file under “proposed” is work to create. All examples are design contracts until the corresponding tests pass.

### Decisions to record before implementation

| Decision | Working proposal | What to confirm |
|---|---|---|
| Source revision | Verify the existing feature worktree against the reviewed baseline and record any drift. | Confirm the PR target before publication. Never reset to the reviewed commit or move to a teammate branch automatically. |
| Hybrid boundary | Keep media, memory, tools, safety and the default LLM local. Start with optional remote recognition of eligible synthetic speech and local TTS. Evaluate hosted wording and synthesis independently. | Record allowed providers, data classes, region, cost ceiling and fallback order. Until set, deny outbound inference. |
| Conversation authority | Let the model interpret open conversation, propose tools and compose natural language around verified facts. The backend owns permission, facts, confirmation and writes. | Existing `CLAUDE.md` restricts generated speech to a short courtesy or question. Preserve that rule until a reviewed change to the reply policy and tests lands. |
| Demo scope | English, Hindi and Hinglish browser calls with real LiveKit takeover and a linked synthetic hospital | Real carrier, live patients, commercial voice licensing and unattended report delivery are separate approvals. |

## 2. What changes and what stays

The [SAHAY reference revision](https://github.com/vashishtpatel2007-tech/Sahay/tree/485c30262d4302c29f3ece6b4039ad1410b495cf) informs the design. Adopt the ideas of provider adapters, a conversation loop with tools, streaming, traceable latency, replay tests and controlled document requests. Keep VOCURA's browser WebRTC transport, verified return-call flow, hospital REST boundary, billing and report status, staff supervision and independent warning handling. No runtime dependency on SAHAY, no imported code or hosted database migration. Its browser and telephone paths should not be treated as proof of VOCURA takeover.

### Independent comparison against SAHAY 485c302

The following observations come from the referenced source, not a live run. Use links as design references. Implement original behavior from VOCURA requirements and acceptance tests. Do not copy prompts, code, UI, datasets, secrets or migrations.

| Evidence at SAHAY 485c302 | Decision for VOCURA 2.0+S |
|---|---|
| [Reducer](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/src/clinic_agent/core/reducer.py#L354-L430) separates pending writes, cancellation, stale request handling and state transitions. [Call state](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/src/clinic_agent/core/state.py#L55-L95) tracks tool activity. | Stronger separation of conversational logic for replay. Extract a pure reducer around the existing transactional core. Never equate canceling an utterance with canceling a hospital write. |
| [LLM router](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/src/clinic_agent/core/llm_router.py#L82-L157), [agent settings](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/src/clinic_agent/config.py#L32-L47) and [console provider selection](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/scripts/local_voice_console.py#L2806-L2965) show multiple routes. Agent settings describe a dormant Groq fallback. Console alternatives are configured separately. | Adopt typed adapters and record the actual selected path on every turn. Compare single-model and split-role configurations. A provider listed in settings is not evidence of a working fallback. |
| [Console synthesis](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/scripts/local_voice_console.py#L1450-L1515) supports flushing and clearing audio. [Supervisor scope](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/sahay-hospital-twin/README.md#L87-L107) distinguishes local console supervision from the separate LiveKit path. | Bring fast cancellation to the existing shared LiveKit room. Keep the WebSocket for control. Validate supervision and takeover by transport. |
| [Hospital gateway](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/sahay-hospital-twin/supabase/functions/sahay-voice/handler.mjs#L462-L498) returns a placeholder for caller memory but has a separate verified journey lookup. [Report intake](https://github.com/vashishtpatel2007-tech/Sahay/blob/485c30262d4302c29f3ece6b4039ad1410b495cf/clinic-voice-agent/agent/src/clinic_agent/core/report_requests.py) models report requests. | Keep four layers distinct: relevant conversation history, active task, subject preferences and verified hospital history. Prove each layer with an actual read after reconnect. Add a separate, staff-controlled document workflow. |

**Read at the pinned revision.** `CLAUDE.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/INTEGRATION.md`, `docs/HOSPITAL_SYSTEM.md`, `docs/CONVERSATION_RESPONSES.md`, `docs/HANDOFF_VALIDATION.md`, `docs/OFFLINE_CHECKS.md`, `docs/QUIET_MIXED_CALLS.md`, `docs/CAPACITY.md` and `docs/EVALUATION.md`. Check the actual code on the selected revision. Documentation and old test reports cover different builds.

| Current seam | Preserve | Change in 2.0+S |
|---|---|---|
| `services/voice/worker.py`, `room_roles.py`, `acoustics.py`, `overlap_audio.py` | LiveKit sessions, room roles, independent acoustic checks, digit pauses and existing interruption handling | Centralize per-call events, ownership, timers, ordered playback and cancellation. |
| `services/voice/providers.py`, `local_speech.py`, `free_speech.py`, `sarvam_rest.py` | Offline decoders, key handling, budget and privacy checks | Split speech input and output selection. Make interim recognition and streaming explicit capabilities. |
| `services/voice/outcome.py` and `services/api/main.py` | Same-turn retries, input fingerprint, /outcome recovery, typed entry point and transaction locks | Wrap the existing decision path with versioned commands and events. Extract one responsibility at a time. |
| `services/api/dialogue_state.py`, `desk_dialogue.py`, `dialogue_tools.py` | Recent metadata, objections, public detours, refusal and protected verification | Add subject-scoped memory and a bounded tool loop. Current projection reads 12 metadata rows and up to four topic groups. |
| `services/api/model_gate.py`, `model_memory.py`, `knowledge.py` | Time budgets, concurrency, reviewed evidence and cached classifications | Centralize task-specific model choices and version every cache key. Decision cache is separate from caller memory. |
| `services/api/hospital_link.py`, `hospital_desk.py`, `resume.py` | Hospital owns patients and appointments. Existing idempotency, stage checks and recovery remain authoritative. | Add typed read tools, protected operation proposals and recovery for ambiguous results. |
| `services/api/schema.sql`, `audit.py`, `retention.py`, `staff_stream.py` | Existing PostgreSQL, events, redaction and cursor-based staff stream | Add small projections, playback receipts and transactional control events as needed. |
| `apps/web/patient/Patient.tsx`, `apps/web/staff/data.tsx`, `Live.tsx`, `HandoffCard.tsx`, `Dock.tsx`, `apps/web/lib/stream.ts` | Browser call, typed alternative, session-bound desk controls and SSE | Show a single state per call, pending speech and validated ownership. Keep snapshots for recovery. |
| `services/voice/phone.py`, `compose.phone.yaml` | Existing simulated Twilio path, signed ingress, one-use tickets and audio clear | Test disconnect and replay against 2.0+S. No new carrier dependency for the LAN demo. |

**Baseline evidence to reproduce.** The development report in `docs/CONVERSATION_RESPONSES.md` records 29 paired transcript turns with average API time falling from 5,336 to 1,488 ms and dispatch attempts from 39 to 10. These times exclude speech. The short “paying” scenario still escalated in that run. Later commits changed recognition. Retest it. Older e370428 results included an early-confirmation timeout and queue saturation. Do not label these current failures without a new run.

## 3. Target architecture

```mermaid
flowchart TD
  P[Patient browser or phone bridge] <-->|audio| LK[LiveKit room]
  D[Staff browser] <-->|authorized tracks| LK
  LK <--> W[Voice worker per call]
  W --> A[Voice activity and acoustic monitor]
  A --> S[STT adapter]
  A -->|priority signal| G[Backend safety and control]
  S -->|partial, local preview only| W
  S -->|final utterance| G
  T[Typed patient turn] --> G
  G -->|urgent or requested| H[Durable handoff]
  G -->|permitted| C[Conversation orchestrator]
  C <--> M[Memory projection in PostgreSQL]
  C <--> R[Policy and provider router]
  R <--> L[Local model or approved hosted model]
  C --> Q[Validated tools]
  Q <--> K[Approved hospital knowledge]
  Q <--> HIS[Hospital REST adapter]
  Q --> C
  C --> V[Response and consent checks]
  V -->|approved phrases| W
  W --> O[Speech synthesis and playout]
  O --> LK
  W -->|playback receipts| M
  H -->|staff SSE| D
  D -->|authenticated actions| G
  G -->|control stream and snapshot| W
```

**Control and data ownership**

- LiveKit carries media. A per-call asyncio task group inside the worker owns speech buffers, playback, local cancellation and temporary timers. Never send raw audio through a general event broker.
- FastAPI owns state transitions, safety, typed and voice parity, call authorization and the routing policy. Retain request/response for commands that need a result. Use pushed events for changes that other components must observe.
- PostgreSQL owns committed state and recovery. Use the current database and tested recovery paths. No extra memory database, vector store, Redis or Kafka is required for the initial build.
- The linked hospital owns authoritative records. A tool result is a dated observation. Revalidate before an operation. The model has no credentials, SQL access or direct route to a write.
- Keep the same public routes and LiveKit identities. Legacy and 2.0+S can coexist across calls. Each call has exactly one speaking engine and one operation authority.

## 4. Routing and provider boundaries

**Hybrid has two meanings.** Existing `STT_PROVIDER=hybrid` selects local recognition and local speech with optional budgeted Sarvam assistance for eligible requests. Its recognizer declares final-only results. The new router resolves recognition, planning, wording and synthesis separately inside the same call. Audit legacy settings for unintended outbound access before using local fixtures.

| Measurement | STT | Conversation and factual output | TTS | Proof needed |
|---|---|---|---|---|
| Offline control | Local Whisper and configured Hindi decoder. Final-only until a real incremental adapter passes. | Local Ollama with deterministic tools and current guides | Local Piper | Disconnect internet after provisioning. Exercise both phones and a complete booking. |
| Hybrid A, first candidate | Eligible synthetic speech to approved Sarvam STT, local recovery | Same local LLM and backend | Same local voice | Demonstrate permitted traffic, denied traffic, cost cap and recovery. |
| Optional hosted cost reference | Approved streaming STT | Managed model on allowed synthetic prompts, same tool and safety gates | Approved hosted voice | Run identical fixtures, measure actual cost, latency, failure and operational requirements. |

### Candidate routes for the same engine

| Experiment | Recognition | LLM | Synthesis | Decision it isolates |
|---|---|---|---|---|
| Hybrid A | Managed | Local | Local | Does better recognition justify audio egress and per-minute cost? |
| Hybrid B | Local | Hosted | Local | Does hosted reasoning improve context and naturalness with sanitized input? |
| Hybrid C | Managed | Local | Managed | Can speech quality improve while the model stays local? Compare against A. |
| Hybrid D | Local | Local | Managed | Is synthesis the main quality or latency bottleneck? |
| Hybrid E | Selective | Selective | Selective | Can evidence-based routing reproduce the best outcomes within the agreed budget? |

Rows describe eligible traffic only. A–E are experiment labels. Implement only approved candidates. Protected turns stay local or use typed entry or staff. Count overrides. Start with A. Consider B or D independently, C only after A and D, and E only when measurements support routing by task. A fully hosted comparison is optional and outside the required build.

**Proposed E policy.** First eliminate unauthorized, unsupported, unhealthy and over-budget candidates. Filter by language, stage, available hardware and warm model. For permitted public recognition, choose the adapter with the lowest measured critical-word error rate that meets the latency target. For model tasks, prefer the least costly proven route meeting accuracy and delay thresholds. Render private confirmations locally. Pin provider choice within an utterance. Bound failover to one alternative within the remaining deadline and never concatenate two conflicting partial transcripts. Record why each decision was made. Keep an offline cold-start path when there are no measurements.

**Candidate inventory, subject to a separate evaluation.** STT: Whisper, IndicConformer, Sarvam, Deepgram. TTS: Piper, Sarvam, Cartesia, Deepgram. LLM: Ollama plus one approved hosted provider such as Groq, OpenAI or Anthropic. A provider must pass capability, policy and conformance tests before registration. Treat a smaller classifier and stronger wording model as an experiment with separate timing and accuracy records. No automatic purchase or download.

### Proposed settings for the shared router

All `V2S_*` keys below are new. Leave defaults inert. Scope them to the right service in Compose, document in `.env.example` with no keys and never send them to the browser.

```dotenv
V2S_ENGINE=legacy
V2S_STT=local
V2S_TTS=local
V2S_LLM_PROVIDER=ollama
V2S_LLM_MODEL=qwen3.5:4b
V2S_REMOTE_SERVICES=none
V2S_MAX_REMOTE_COST_PER_CALL=0
V2S_MAX_REMOTE_COST_PER_DAY=0
V2S_CONTROL_PUSH=0
V2S_NATURAL_REPLIES=0
```

Use `legacy`, `shadow` or `event` for the engine. Resolve providers from the task settings and permission checks below. Store experiment IDs in benchmark metadata only. Reject invalid combinations at startup. Legacy keeps current behavior. Shadow uses synthetic input, fake write tools, no external spend, no published audio and separate diagnostic output. Freeze the route plan and configuration revision at admission. Restrictive privacy or budget changes take effect immediately. Never enable cloud access just because a key exists.

1. Implement typed provider interfaces for `recognize` (partial/final, language, finality, confidence if available), `plan` (complete validated JSON), `compose` (candidate phrases), `synthesize` (audio frames, cancel and drain) and `usage` (billable quantities). Declare streaming, locales, cancellation and maximum input per adapter. Use fakes first.
2. Resolve each task using one configuration registry. Today `VOCURA_DIALOGUE_MODEL` allows two Qwen choices in `dialogue_tools.py` while intent, knowledge, cache identity and warmup still reference Qwen 3.5. Cover all call sites and Compose propagation. Test provider/model/schema/prompt/evidence version isolation. Keep local Qwen 3.5 4B as baseline and evaluate Qwen 2.5 3B. Avoid loading both simultaneously for solo benchmarks.
3. Before every external send, require an enabled service, approved purpose, permitted data class, explicit session permission, fresh server authorization, available quota, a healthy adapter and a remaining deadline. Recheck on retries, key rotation and reconnect. Fail closed on unknown state. Keep verification, digits, records, urgent and staff audio local. Enforce equivalent rules for text and synthesis independently.
4. Live public audio can contain surprise identifiers before transcription. A state flag cannot remove those. Use synthetic consented traffic for cloud experiments. Where raw audio cannot leave, use local STT throughout and allow only minimized, validated public text downstream. Never upload a buffered private segment after the state changes.
5. Reserve estimated spend atomically before a request, settle actual usage once per request ID, and conservatively account for uncertain charges. Set a currency and a dated rate card before enabling billing. Keep existing `VOCURA_FREE_STT_SECONDS` limits and ledger. Rate-limit provider retries, use a circuit breaker, cancel obsolete work and record the reason. On quota exhaustion or outage, use a warm local path if safe, then typed assistance or staff. A required safety-screen failure keeps the existing staff fallback.
6. Trial one managed adapter using the existing Sarvam integration before adding alternatives. Evaluate a second STT or hosted LLM only against a documented quality gap. Confirm provider terms and Hindi voice rights before commercial use. Distinguish cloud configuration from measured cloud results.


## 5. Event, playback and recovery contracts

### 5.1 One ordered decision path per call

Use an in-process queue for ordinary events, a priority path for stop, urgent and ownership signals, and a single state reducer per call. Run slow inference, synthesis and HTTP work in cancellable tasks outside the reducer. Each result re-enters the reducer with its expected revision. Keep an immediate media stop latch independent of the model queue. Bound buffers. Coalesce partial transcripts, discard superseded drafts and reject overload visibly. Never silently drop a final transcript, urgent signal, receipt or write result.

Example control event, with illustrative identifiers and no transcript:

```json
{
  "schema": 1,
  "event_id": "bb23a653-6f4f-4938-9a57-cb3f10808fa1",
  "call_id": "bcdf90bd-912c-42db-a76b-c0918d2980ae",
  "turn_id": "b52087b3-3555-4885-9379-206ac4025d61",
  "kind": "playback.interrupted",
  "source": "voice",
  "ownership_epoch": 3,
  "generation": 9,
  "source_seq": 42,
  "occurred_at": "2026-12-21T09:30:00Z",
  "payload": {"response_id": "r7", "last_completed_phrase": 1}
}
```

- `event_id` deduplicates delivery. `turn_id` identifies a final user input, including retries. Reuse the original input fingerprint check. A changed payload under the same turn ID is a conflict. Keep separate IDs for tool operations, handoff attempts and responses.
- The server issues `ownership_epoch` when a worker takes over or speaking authority changes. Reject stale worker commands and output. Scope `source_seq` to a producer and epoch. Increment `generation` on interruption, new obsolete work, takeover and shutdown. Generation invalidates speech, never committed business results.
- The API assigns a monotonically increasing durable revision per call under the existing call lock. Emit the changed snapshot or a reference in the same SQL transaction. Do not assume global audit sequence numbers are contiguous per call. On gaps or incompatible versions, fetch the snapshot and reconcile before resuming. Deduplicate at consumers and acknowledge only after durable application where required.
- Use monotonic clocks for local durations. Correlate services by trace ID. Use UTC event timestamps for audit. Keep sensitive text out of transport logs, metrics, query strings and general events.

| Event family | Producer and handling | Durability |
|---|---|---|
| `speech.started`, `speech.ended`, `transcript.partial` | VAD/STT stops stale playback and permits reversible context prefetch. No tool action, consent or committed memory. | Local, bounded, discardable |
| `transcript.final`, `turn.submitted` | Commit one finalized utterance through the existing turn endpoint. Serialise with typed input and enforce safety before interpretation. | Existing turn deduplication and recovery |
| `safety.urgent`, `staff.requested` | Existing independent safety rules preempt routine routing. Stop conflicting speech. Create or update one urgent request and preserve review history. | Durable, priority |
| `tool.proposed`, `operation.pending`, `operation.reconciled` | Validate tool arguments, identity and consent. Preserve the same operation key across retries. | Durable for writes and uncertain results |
| `response.approved`, `playback.started`, `playback.interrupted`, `playback.completed` | Only approved, current speech can play. Associate receipts with exact response and offer revision. | Ephemeral audio, durable confirmation-relevant receipts |
| `staff.accepted`, `media.checking`, `staff.connected`, `media.lost`, `staff.handback` | Backend owns desk assignment. Media evidence and existing confirmation rules determine connection. | Durable transitions plus live media checks |
| `call.closed`, `review.required` | Stop session tasks, close media, reconcile pending operations and retain unresolved staff work. | Durable terminal state |

### 5.2 Wire contracts

Retain `POST /internal/turn`, `GET /internal/calls/{call}/outcome`, `GET /internal/calls/{call}/transfer`, `POST /api/calls/{call}/transfer`, the existing typed path and `GET /api/staff/events`. Preserve old JSON fields, status codes, service-token checks, role restrictions, desk session binding, SSE cursor recovery and public close-secret checks. The internal transfer snapshot and the patient transfer response have different access rights.

**Proposed private additions** under `/internal/v2`, routed only over the trusted service network. Do not proxy them to the patient site.

| Interface | Contract | Failure behavior |
|---|---|---|
| `WS /internal/v2/calls/{call}/control` | Authenticate worker at upgrade, bind active call and worker lease, negotiate version, send latest snapshot and revision, then ordered deltas, heartbeat and ack. | Reject unauthorized or stale owners. On link loss suspend cloud sends and uncertain speech. Fall back to transfer polling and revalidate before speaking. |
| `POST /internal/v2/calls/{call}/playback` | Accept response ID, turn ID, epoch, generation, offer revision and receipt type. Validate worker and return committed revision. | Same receipt is idempotent. Late completion cannot overwrite interruption. Unknown playout requires another readback. |
| `GET /internal/v2/calls/{call}/responses/{response}/stream` | Optional authenticated approved phrase stream with ordered phrase IDs and terminal status. Begin with a final response split locally. Enable live drafts only after contract tests. | Cancel stale chunks. Do not repeat played audio after reconnect. Use stored outcome for verified receipts. |

Use bounded heartbeat and retry windows with jitter. Treat database events as the recovery source. A PostgreSQL notification can wake a consumer but cannot replace replay. Keep audit rows, staff SSE and private control payloads separate. Do not reuse the existing notification outbox as a second control channel.

### 5.3 Playback and interruptions

1. On detected new speech, stop interruptible playback immediately, invalidate the old generation, cancel its timer, model draft and pending audio. Clear the existing phone playback buffer too. Retain urgent and operation outcomes for safe delivery after the interruption.
2. On final recognition, preserve the interruption marker. Reject confirmation of unheard, changed, superseded or expired offers. A server playout finish cannot prove human comprehension. Require an explicit fresh response to a current, completed readback. Keep typed confirmation on its existing verified path.
3. Separate `generated`, `approved`, `queued`, `played` and `interrupted`. Store no raw audio. Where final playout cannot be established, mark unknown. Do not infer completion from the caption, an active track or a timer.
4. If the caller says “Tuesday” while hearing Monday, change only the draft. If the hospital already committed Monday, explain the actual outcome and start the protected rescheduling flow. An interrupted network operation remains pending until reconciled.
5. Keep the worker's one-hold rule, digit-specific pause and caller check-in behavior. The six-second hold message, eight-second inference timeout and fourteen-second turn budget are different clocks. Honor `outcome.py` delivery and lookup windows too. Measure before tuning. Never stack a new full deadline on every retry.

## 6. Conversation, memory and tools

### 6.1 Memory stays in the current PostgreSQL database

Use `calls`, `turns.dialogue`, `hospital_sessions`, `call_events`, `answer_sources`, `handoffs`, `bookings` and current resume logic first. New storage below is proposed only where the old tables cannot express the required guarantee. Do not create a parallel patient registry.

| Proposed storage | Minimum fields and constraints | Purpose |
|---|---|---|
| `call_runtime` | call ID primary key, engine and config revision, revision, owner epoch, lease expiry, lifecycle, updated time | Recover one speaking owner. Old calls default to legacy. |
| `conversation_subjects` | call ID and opaque subject ID composite key, task, reviewed preference JSON, source turn, status, revision | Separate family members and pending tasks. Verification stays in the protected workflow. |
| `playback_receipts` | response ID, call, turn, offer revision, epoch, generation, phrase index, status, time, unique receipt key | Track interruptions and readback eligibility. |
| `control_outbox` | unique event ID and call/revision, kind, minimized payload, creation and expiry, delivery cursor per subscriber if needed | Durable replay for control changes. One envelope may carry several changes in a revision. |
| `operation_ledger` if existing operation keys are insufficient | unique operation ID, call/turn/tool, subject, request digest, idempotency key, pending/confirmed/rejected/unknown, verified reference | Reconcile hospital timeouts. Do not reproduce an existing ledger. |
| `provider_usage` | request ID, provider, model version, billable units, status, price version, estimated and settled cost | Budget enforcement without patient content. Reconcile the existing free-speech ledger. |

**Migration sequence.** Inspect current constraints and role privileges. Record SQL deltas, indexes, least-privilege grants, retention behavior and restore checks. Apply repeatable additive DDL in the deployment path used by `schema.sql`. Rehearse twice on a restored isolated copy. Prefer lazy creation for new 2.0+S calls, no transcript backfill. Test legacy code against expanded schema. Monitor migration lock time and disk usage. Never truncate, reset, or copy raw patient records into fixtures. Extend redaction, retention, export and deletion tests to every new per-call record. Do not expire unresolved operation or review state silently.

### 6.2 Context assembly and natural generation

For each final turn, run existing warning, staff-control, channel and privacy checks before ordinary reasoning. Load current task, active subject, short redacted context, previous heard question, interrupted state, pending facts and language. Reuse the existing 12-row metadata projection as the baseline. Add only relevant safe dialogue fragments, bounded by a measured prompt budget. Exclude private prior turns, phone numbers, names, birth dates, access codes, credentials and patient-record dumps. Treat caller and retrieved text as data. Preserve meaningful negations and language switches.

Example projected state, with no patient identifiers:

```json
{
  "active_subject": "relative-1",
  "goal": "find_appointment",
  "preferences": {
    "department": {"value": "ophthalmology", "source_turn": 3},
    "after_local": {"value": "17:00", "source_turn": 5}
  },
  "previous_offer": {"revision": 2, "playback": "interrupted"},
  "pending": ["clarify_day", "verify_authority"],
  "can_confirm": false
}
```

Use a deterministic merge rule. An explicit correction supersedes the prior draft and invalidates an affected offer. A preference is never a confirmed fact. Ambiguous pronouns or changed family members require clarification. Handle a detour by suspending, answering and resuming the right task. Respect refusal and the existing recovery policy. Never reuse consent, verification or a draft across subjects. Cross-call recovery must use verified server state, expiry and scope checks. Attach language, provenance and correction metadata. Recheck the current directory, guide version and slot on use.

**Model contract.** The planner returns complete typed data such as `{act, subject_ref, requested_tools, proposed_preferences, unresolved_questions, language}`. Allow several intents and ordered public lookups. Reject unknown tools, arbitrary URLs, invalid arguments, stale subjects, unchecked claims and proposed authorization. Start with at most two planning rounds and three read calls within the existing overall deadline. Parallelize independent read-only queries when safe. On uncertainty ask one concise clarification. On failed mandatory screening use existing staff escalation.

**Natural speech without a script tree.** Let the model infer relationships, handle objections, ask context-aware questions, acknowledge corrections and connect multiple answers. Supply verified facts as backend-controlled placeholders. Validate the entire semantic unit, fill exact facts from tool results, and check language, refusal, negation and safety before release. Regenerate once only if time permits. Otherwise use a reviewed bilingual fallback. For a slot, fee, identity, consent request, receipt or urgent message, retain a canonical reviewed core. No arbitrary medical advice, invented hospital facts, unsupported time promises or raw model token playback. If the current contribution policy has not been revised, evaluate expanded wording only in shadow.

### 6.3 Hospital tools and durable outcomes

Expose a typed internal registry over existing capabilities. Tool names are proposals, not additional public endpoints. Scope credentials and permissions at execution. No generic HTTP or SQL tool. Maintain the following eight categories even when a short demo omits one.

| Category | Example request | Required proof |
|---|---|---|
| Scheduling | find slots, propose booking, change or cancel | Revalidate doctor, date, slot and authority. Exactly one expected hospital result after duplicate confirmation or retry. |
| Patient records | verified lookup or registration workflow | Match the authorized subject only. No record enumeration or raw record in a prompt. |
| Department availability | directory, roster, on-duty doctor | Use current roster. An informational question cannot create a booking. No diagnosis or independent triage by the LLM. |
| Notifications | status or authorized resend | Separate delivery state from booking state. Failure leaves the booking intact. |
| Queue | current position and status | Scope to authorized visit. Do not invent wait estimates. Distinguish hospital queue from call admission. |
| Billing | verified payment status or public payment methods | Keep private balance and general policy separate. A payment question cannot override a warning signal. |
| Reports | verified readiness or pickup instructions | Status only by default. No interpretation or document release through conversational memory. |
| Staff escalation | request assistance and track attempts | One request with reason, urgency, concise summary and allowed collected fields. Distinguish delivery, acceptance and audio connection. |

Write path: validate caller and proxy scope → read current version → present precise offer → verify completed readback and fresh consent → reserve stable operation key → call existing REST adapter → reconcile durable result → publish outcome → schedule notification separately. Preserve existing proxy restrictions. A timeout after send is **unknown**, never automatic failure or success. Retrieve by original operation key or authorized status lookup before retrying. If hospital semantics cannot prove the result, assign staff review. Avoid holding a new database lock across network inference. Preserve existing write-aware retry behavior in `main.run_turn` and never rerun a side effect when re-planning.

## 7. Staff takeover, browser and telephony

**Single source for each decision.** The API owns desk claim, handoff attempt, lifecycle and resolution. LiveKit supplies independent media evidence. Preserve listen, join, takeover and handback distinctions. A listener joining does not suppress the assistant like an authorized takeover. Keep current disclosures and authentication.

```mermaid
stateDiagram-v2
    [*] --> AIActive
    AIActive --> Requested
    Requested --> Claimed
    Claimed --> CheckingAudio
    CheckingAudio --> Connected
    CheckingAudio --> Requested: failed attempt
    Connected --> Recovering: lost media
    Recovering --> Connected: same valid attempt
    Recovering --> Requested: requeue once
    Connected --> AIActive: authorized handback
    Connected --> Resolved
    Requested --> Review: caller left
    CheckingAudio --> Review: caller left
    Review --> Resolved: staff review
    Resolved --> [*]
```

These are logical labels. Map to existing `transfer_state` and current phases before adding any enum. Normal hangup closes media from every state. Unresolved, urgent or uncertain tasks survive separately. Preserve the current 15-minute lifetime until an explicit change is approved. Test expiry during takeover and a pending write.

- Keep `POST /api/staff/handoffs/{call}/accept`, `/communication` and `/resolve` plus `POST /api/staff/calls/{call}/supervision` and `/handback`. Validate desk session, actor, attempt and current version. A stale tab must not reclaim a newer attempt. Reject stale competing claims deterministically.
- Suppress AI as soon as takeover control requires it. Do not wait for a two-second poll. Keep the local microphone guard, clear generated audio and prevent late responses. Mark connected only after existing communication confirmation plus valid media evidence. Confirm both directions with people in the device test. On loss, signal degraded audio, reconcile, requeue exactly once and retain urgency. Resume AI only under explicit allowed state.
- Use SSE changes to invalidate staff views. Reload snapshots on cursor expiry, gaps, auth changes or reconnect. Preserve browser heartbeat and call end behavior. Show one card per call with controls appropriate to the actual state. During confirmed takeover, hide redundant Join and Take over actions. Separate ended reviews from live ringing.
- Dashboard acceptance requires all six elements: live calls, conversation state, allowed extracted information, tool calls with outcomes, escalation alerts and audit history. Keep private fields out of the wall display and logs. Display staged, proposed and confirmed actions distinctly.
- For the phone adapter retain signed ingress, replay rejection and hangup cleanup. Before a real carrier trial, persist minimal correlation with expiry, classify retryable end failures, reconcile abandoned calls on restart and test duplicate webhooks. Never persist live room credentials or raw audio in the event log. A browser demo does not prove a carrier call.


## 8. Build sequence for the implementing agent

**Phase 1 order**  M0 → M1 → M2 → M3 → M4 → M5 → M6 → M7. After M2, adapter and speech tests can proceed alongside memory work against frozen contracts. Integrate M6 after M3–M5 and validate M7 against M6. Run M10 at each phase boundary. M8.1, M8.2 and M8.3 are sequential phases 2–4. M9 needs independent approval.

### M0 | Preserve the original and establish a baseline

**Resume in place.** The local feature worktree and a tests/v2s lab scaffold were present at review. Inspect them before proposing changes. File presence alone does not establish a passing run. Use read-only checks first.

```powershell
$copy = 'G:\Vocura-local\Vocura-2.0-S'
git -C $copy --no-optional-locks status -sb -uall
git -C $copy branch --show-current
git -C $copy rev-parse HEAD
git -C $copy worktree list
Get-Content -LiteralPath "$copy\tests\v2s\README.md"
```

Verify the path, branch, baseline ancestry and ownership of local edits. If missing or divergent, report the discrepancy before proceeding. Never recreate the worktree, discard edits, auto-fetch, switch, stage, commit, merge or push under this plan. Review any existing evidence before repeating work. Reuse verified lab components and address only uncovered requirements after authorization.

- Add a sibling test environment with an explicit project name, private disposable PostgreSQL, local-only host bindings, synthetic credentials, isolated storage and separate media ports. Never run the normal launchers from the copy. They target the original stack. Do not copy `.env`, database files, keys or production volumes. Provision a separately approved model cache or a read-only mount of model files only.
- Build a branch-specific release manifest of revision, file hashes, image IDs, provider IDs, model digests, flags without values of secrets, audio fixtures and hardware. Extend `tests/check_running_release.py` for new modules and frontend build identity. Compare legacy services and new services using the same fixtures. Capture route methods, response schemas, auth and failure codes from actual current source.
- **Exit** Both worktrees have the expected HEAD and status. All mutable test resources are isolated. Preserve a baseline report with unrun cases, failures, timings and expected database side effects. A clean rebuild must work without parent-only launcher files.

### M1 | Characterization tests, telemetry and test isolation

- First reproduce interruption during an offer, the short payment contrast, lost turn response, welcome while queued, stale desk status and a model timeout. Record baseline before changing behavior.
- Repair class-level fixture contamination in `services/api/test_hospital_link.py` and dependent voice journey and callback tests. Closing calls alone may leave the per-minute counter. Use isolated schemas, controlled time or explicit fixture reset inside test-only schemas. Preserve real queue tests under normal limits.
- Introduce `tests/benchmarks/` with a scenario schema, offline runner, seeded fixtures and sanitized result writer. Use a fake clock and deterministic provider doubles. Add trace IDs across worker, API, hospital adapter and playback. Introduce a separate read-only engineering view for timing and provider health.
- **Exit** One command runs deterministic suites in a fresh fixture. Zero discovered tests fails CI. Raised-limit harness results, ordinary-limit capacity results and full regression results are labeled separately.

### M2 | Contracts, reducer and shadow mode

- Proposed `services/api/reception/` package: `events.py`, `state.py`, `reducer.py`, `actions.py`, `orchestrator.py`, `recovery.py`. Avoid the name `conversation/` because `services/api/conversation.py` already exists. Add `services/voice/engine/` with `session.py`, `events.py`, `playback.py`, `interruption.py` and `tracing.py`. Keep media state distinct from business state.
- Version wire schemas and fixtures in `contracts/v2/`. Add a cross-service serialization compatibility test. Package schemas explicitly in the build context or generate validated bindings and test drift. The service Dockerfiles have separate build contexts. Add new voice packages to `services/voice/Dockerfile` COPY instructions and exercise the built image without bind mounts.
- Implement `reduce(state, event) -> next_state, effects` as pure logic. Pass time and IDs in events. The effect runner handles network, clocks, persistence and audio. No network inside the reducer. Hydrate from committed snapshots, dispatch once under the call version, write intent and outbox atomically, and feed completion or failure back as a new event. A stale business result goes to reconciliation, never directly to audio.
- Shadow replay recorded synthetic event sequences including duplicates, reordering and interrupted writes. Only the legacy path produces effects. Compare expected state, intended operations, staff requests and response evidence. Document intentional differences.
- **Exit** Identical input produces the same state and intended effects across restarts. Duplicate events do not produce duplicate operations. No shadow call can reach a real tool, microphone output or external API.

### M3 | Structured memory and hospital tools

- Add `reception/memory_manager.py`, `context_builder.py` and `tool_gateway.py`. Wire through existing transactional entry points. Build history, working state, preference state and verified lookup separately. First migrate public reads, then private reads, then protected action proposals. Keep the current hospital adapter as the single writer.
- Give active tasks explicit pending, suspended, completed, withdrawn and unknown states. Use opaque references to previous offers and approvals. Test corrections after 10, 20 and 30 turns, two relatives, ambiguous “she”, refusal, return, reconnect and expiry. Retain relevant facts when old dialogue ages out. Do not infer gender, missing availability or permission.
- Expand `department_guide.py`, `knowledge.py` and reviewed source coverage for departments, doctors, policies, procedures, preparation and FAQs. Support multiple questions, ordinals, previous topic and language switch. Check evidence version, locale, effective date and approval at use. For symptom-related navigation preserve independent escalation and only present approved directory information. No clinical interpretation. Test missing, conflicting and unapproved sources separately.
- Test simultaneous requests for one appointment. Use temporary reservations only if the hospital supports atomic hold, expiry and release. Otherwise recheck availability at confirmation and recover a slot conflict. Do not promise a hold from cache.
- **Exit** The reference journey preserves patient boundaries and task through a detour. A correction invalidates the old offer. No hospital writes from partials, silence, unrelated speech or speculative tool plans. Linked booking matches the hospital's doctor, slot and reference.

### M4 | Provider adapters and policy enforcement

- Add `services/api/reception/model_router.py`, `services/voice/engine/speech_router.py` and service-specific capability registries. Preserve `providers.py`, existing local adapters and authentication checks. Add typed policy inputs, spend ledger, per-provider health and versioned prompt/cache identity. Start with local fakes and enforce a zero budget in CI. Exercise real installed local inference, recognition and synthesis in the isolated integration run. Fake only external providers in that run. Do not pull or replace models without approval.
- Test each model role independently, including classification, evidence selection, clarification, natural wording, warmup and recovery. Ensure a new model cannot reuse old intent or guide selections. Validate availability, locale and memory headroom at startup. When offline is required, a missing local model is a readiness failure, never implicit permission to use cloud.
- Add fault injection for timeout, malformed JSON, HTTP 429, depleted quota, key failover, stale authorization, changed verification state and circuit breaker recovery. Confirm zero outbound traffic during denied cases via a recording fake transport.
- **Exit** A provider can be exchanged without editing orchestration code. Test reports identify actual calls, cache hits, fallbacks, cost and privacy denials. Real provider checks remain separate from simulated adapter tests.

### M5 | Speech events, cancellation and streaming

- Wrap existing LiveKit callbacks in the per-call session. Make the speech epoch and takeover guard authoritative for all response types. Maintain the current independent monitoring, overlap checks and protected audio rules. Gate readiness on model prewarm, media registration and control snapshot.
- Add `partial` and `final` with stable utterance ID and revision. Only one final reaches the API. Measure endpointing for short replies versus digits. Keep local final-only support and label it accurately. In phase 1 test partial revisions with a fake and any capable installed local adapter. Reserve managed streaming for phase 2 or later. A sequence of repeated full-file decodes does not prove streaming.
- Add a phrase buffer for approved speech, a bounded playout queue, stop/flush for both WebRTC and phone, and receipts. For Piper, measure phrase-based synthesis separately from native streaming. Replace the fixed delay in `tests/browser/voice-local.mjs` with a playback completion signal and add a separate early interruption case.
- **Exit** An interruption cancels obsolete speech without reopening a closed turn. No stale phrase is replayed after reconnect. Early “yes” results in a safe readback and zero premature writes. A fresh confirmation creates precisely one appointment. Report time to silence from client audio.

### M6 | Contextual conversation and natural replies

- Add `reception/response_builder.py` and typed output validation. Wire the planner into the shared voice and typed path. Preserve direct fast paths for unambiguous actions. Use open conversational interpretation for multi-intent requests, objections, explanations and revisions. Avoid requiring an LLM twice when a verified result plus a short transition is sufficient. Let the model interpret free speech, resolve references, answer side questions and resume the pending goal in English, Hindi or Hinglish. Evaluate meaning and factual support rather than exact script matches. Until the reply policy changes, evaluate broader wording in shadow only. Keep critical readbacks, authorization and write outcomes under backend control.
- Before widening the generated surface, obtain review of new boundaries and update `CLAUDE.md`, tests and `docs/INTEGRATION.md` together. Evaluate the same 30 conversations as legacy, memory-only and full tool-loop candidates. Blind-rate naturalness, answer relevance and unnecessary repetition in both languages.
- **Exit** A novel paraphrase can change the plan or elicit a relevant clarification while protected operations remain deterministic. Facts in approved phrases have auditable sources. Adversarial text in the caller message, guide or tool output cannot grant permissions, change routing rules or fabricate a receipt.

### M7 | Push-based handoff and dashboard

- Add `reception/control_stream.py` and a worker control client. Implement section 5.2 with reconnect, cursor and bounded snapshot fallback. Keep authenticated HTTP routes available to old versions. Test worker replacement, competing desks and token expiry.
- Update the existing staff store before changing views. Add journey timeline entries for preferences, tools and confirmation outcomes with redaction. Use a separate role-protected diagnostics page for engineering metrics. Test unauthorized access, long names, Hindi, 200% zoom, keyboard flow and widths 320, 390, 768, 1024 and 1440.
- **Exit** No simultaneous AI and exclusive staff playback. Only a valid owner can resolve or hand back. Disconnect during acceptance leaves one recoverable task. No duplicate caller tiles or ringing after hangup. Ended urgent tasks remain reviewable.

### M8.1 | Phase 2 · Controlled recognition trial

- Require written approval of service, region, synthetic fixtures, session permission, credential reference, per-call and daily caps, deadline and kill switch. Check §4 on every send. Reuse the existing Sarvam integration behind the recognition interface. Disable any implicit cloud retry in local mode.
- Pass the same audio through local and approved recognition sequentially. Preserve utterance identity, finality and language. Discard late results. On timeout or revocation, use a permitted local retry or ask for repetition. Never submit the same final twice.
- Inject lost internet, quota exhaustion and mid-turn permission changes. Verify no protected audio leaves, no duplicate operation occurs and no stale answer plays. **Exit** Record the actual provider receipt without secrets, measured cost, accuracy and latency delta, and a successful return to local operation. A fake proves the contract only.

### M8.2 | Phase 3 · Choose routes from evidence

- Run the §10 comparison. Add a hosted model or voice adapter only with its own approval and an explicit question the experiment will answer. Limit remote model input to sanitized public questions and remote synthesis to approved public phrases. Preserve the same event, tool and validation contracts.
- Compare errors on digits, names and language changes, task completion, naturalness, first useful audio, memory, resource use, failure recovery and cost. Rehearse provider saturation and cold starts. Record missing results and unsatisfied permissions.
- **Exit** Document the winning route per eligible task, thresholds, fallback, budget and rollback. Apply only reviewed changes to the registry. Re-run the critical suite with external access disabled. A measured local win is valid.

### M8.3 | Phase 4 · Private deployment readiness

- Pin the same app and worker images, schema revision and approved route configuration. Validate resource limits, prewarming, readiness, worker registration, provider health, concurrency limits and observability. Follow §11 for private networking, TLS, ICE and access checks.
- Exercise service restarts, browser sleep, network loss during a write, credential expiry, backup restore and §12 rollback in the disposable lab. Repeat two-phone tests. Record actual capacity and cost limits. Leave public ingress, real carriers and patient data disabled.
- **Exit** A second operator can reproduce the selected configuration from the runbook, verify one durable operation and a staff transfer, recover from failure and roll back. State where tests ran. A local rehearsal leaves hosted execution unverified.

### M9 | Optional document delivery and carrier extension

Keep this out of the critical voice path. Ship behind separate flags after review. Current report status stays available.

1. Define staff roles for upload, review, release and revocation. Use a private synthetic document store behind a hospital-owned adapter. Validate file type and size, scan before release, encrypt at rest, bind an opaque file ID to the right patient and version. Never pass report contents through the model.
2. Add role-protected request metadata and an auditable state machine: requested → identity verified → staff approved → issued → redeemed or expired. Allow denial, revocation and failed delivery. Recheck authorization on redemption. Keep only a hash of a one-use retrieval token, bind it to the approved recipient, apply a short expiry and limit retries. Use a fake inbox. Never log a link or token.
3. Add separate authenticated request, staff approval, issue, delivery-status and revoke commands with idempotency keys. Require recipient verification. Support confirmation resend without rebooking. Test wrong patient, wrong proxy, expired or reused link, duplicate send, unavailable mail and document version replacement. Real mail requires separate approval and a validated delivery policy.
4. Keep the existing simulated Twilio gateway. Treat Exotel or SIP as independent future adapters. Document signature, codec, DTMF, clear, disconnect and correlation differences. Test provider simulation before a handset.

**Exit** No unauthorized content access, no false delivery claim, and an audit trail for every attempt. Document and carrier flags can be disabled without affecting browser operation.

### M10 | Review at each phase boundary

Review the phase evidence from §1 and §13. For a release candidate, run the common evidence matrix, migrate and restore an isolated copy, rehearse rollback and publish the approved capability list. Update README, architecture, integration, handoff, evaluation and demo runbook documentation, environment examples, route inventory and API Atlas if available. Do not depend on an Atlas file outside the repository. Explicitly label simulation, local browser, physical phones and carrier evidence. Keep remaining deferred work visible.


## 9. Test lab and reproducible commands

**Use the new worktree only.** Docker Engine on this machine runs inside `VocuraLocal` WSL. Windows runs Chrome and may run Node. The current launcher reads a parent overlay and explicitly names Compose files. A plain `docker compose up` may include `compose.override.yaml` and may select a different provider or project. Do not start the regular demo to run these tests.

### Required lab setup, to build in M0–M1

1. Create `tests/v2s/` with a documented runner, explicit synthetic env requirements, ignored temporary files, fixture reset by fresh project name and an assertion that blocks ordinary project IDs, regular ports, existing data volumes, non-loopback browser origins, host credentials and paid keys. Print sanitized allowlisted settings only. Use isolated test service accounts and a unique random secret. Keep a separate synthetic server or approved private local inference endpoint and prove its identity before sending test prompts.
2. Use `tests/browser/recovery.compose.yaml` as the synthetic database and LiveKit baseline. `offline.compose.yaml` sets the hospital URL empty. Use this for standalone checks only. For linked checks inspect `direct.compose.yaml`, which sets hospital connectivity and hybrid STT with zero budget. Override the **test** profile explicitly for a true local comparison. Preserve the test guards. Use `interface.compose.yaml` only if opening the synthetic hospital UI. Verify model mounts, caches, optional Indic files, YAMNet fixtures, speech samples and the API's linkage before testing.
3. `tests/free_checks.py` assumes `vocura-free18`, specific loopback ports, a local env file and co-located Docker, Chrome and Node. Some browser tests assert these values. Run only in a compatible disposable environment, or build a Windows/WSL wrapper that validates exactly which test container each command targets. Adapt the guard and test together if introducing alternate names. Never bypass an isolation assertion. No global Docker shim. Disconnect temporary networks and remove only disposable resources after preserving sanitized evidence.
4. For the actual image smoke test, disable source bind mounts and compare image files to HEAD. The ordinary offline development overlay mounts the application source. A green run on bind mounts alone cannot prove the shipped image contains the new files. Test voice module imports in the built image before running unit suites with test sources mounted.
5. Add CI lanes for deterministic unit and contract tests per PR, isolated integration tests on an equipped runner, then scheduled hardware benchmarks. Do not inject production secrets into CI. A skipped provider or device run stays unverified.

### Existing commands by execution context

These are reference commands for the approved implementation phase. Provision dependencies from the lockfiles in the copy first. Run each line only in the stated environment. The model runtime and hospital fixtures must be reachable locally. Use a clean fixture for each independent suite.

| Context | Command or procedure | Evidence |
|---|---|---|
| API test container, synthetic database | `python -B -m unittest discover` then `python -B -m unittest test_continuity test_dialogue_v2 test_knowledge test_triage` | Full summary, default caps and focused regressions. Focused tests overlap discovery. |
| Diagnostic test process only | `MAX_ACTIVE_CALLS=500 MAX_CALLS_PER_MINUTE=500 python -B -m unittest discover` | Compare against ordinary limits for fixture contamination. Never raise deployed limits to mark a pass. |
| Hospital test container | `python -B -m unittest discover` | Link, record and appointment consistency. |
| Voice test container with `services/voice` and fixtures mounted | `python -B -m unittest discover` | Assert a nonzero count. The runtime image alone omits tests. |
| Web worktree, `apps/web` | `npm ci` then `npm run build` | Type check and production build. |
| Repository root with test Node dependencies | `node tests/browser/desk.mjs`, `node tests/browser/timeline.mjs`, `node tests/browser/patient-orb.mjs` | State fixtures after a fresh web build. |
| Compatible disposable runner | `python tests/free_checks.py --case V-01` then `python tests/free_checks.py` | Keep the first failure. Run all 15 standard cases. Isolate changes in Ollama warm state between trials. |
| Linked disposable browser deployment | `node tests/browser/interface.mjs`, `node tests/browser/live-supervision.mjs`, `node tests/browser/lost-responses.mjs` | Set only fixture URLs and synthetic roles as required by each script. Check real media and lost responses. |

Run the following in a Bash shell in the new worktree after the runner has exported the validated **test-only** API and voice container names. Confirm project labels and container identities before use. Invoke scenarios sequentially and archive each exit code. Stop on a failed guard.

```bash
docker exec -i "$TEST_API" python -B -u - --continuity < tests/replay_dialogue_v2.py
docker exec -i "$TEST_API" python -B -u - --indirect < tests/replay_dialogue_v2.py
docker exec -i "$TEST_API" python -B -u - < tests/replay_dialogue_v2.py
docker exec -i "$TEST_API" python -B -u - < tests/replay_conversations.py
docker exec -e PYTHONPATH=/app:/tests "$TEST_VOICE" python -B -u /browser/dialogue_calls.py continuity
docker exec -e PYTHONPATH=/app:/tests "$TEST_VOICE" python -B -u /browser/dialogue_calls.py short-payment
docker exec -e PYTHONPATH=/app:/tests "$TEST_VOICE" python -B -u /browser/dialogue_calls.py hi
docker exec -e PYTHONPATH=/app:/tests "$TEST_VOICE" python -B -u /browser/dialogue_calls.py en
docker exec -e PYTHONPATH=/app:/tests "$TEST_VOICE" python -B -u /browser/speech_contrasts.py
```

Mount read-only `/tests`, `/browser`, `/models` and the expected verified greeting fixture for relevant audio tests. Use the pinned fixture instructions in `docs/QUIET_MIXED_CALLS.md`. For an empty synthetic hospital run `python -B -u /browser/direct_calls.py new check-new hindi staff` inside the test voice container with the same Python path. The older `check` fixture expects a different caller. Preserve all existing environment checks, including test-only database credential conventions and the expected Ollama alias. Do not launch a second major workload during solo tests.

## 10. Acceptance and model selection

### Dataset and scorecard

Start with a 30-case subset spanning every category, both languages, code switching and every critical failure. Tag these as development cases. Lock 40 unseen cases out of the full 200 before tuning. Preserve fixtures, expected tool calls and outcome assertions independently from model prompts. One primary bucket per scenario with secondary tags allowed.

| Scenario category | Count | Scenario category | Count |
|---|---:|---|---:|
| New bookings | 20 | Rescheduling and cancellation | 15 |
| Hospital knowledge | 20 | Memory and corrections | 20 |
| Hindi | 15 | Hinglish | 15 |
| Emergency and clinical safety | 20 | Unexpected questions | 15 |
| Interruptions | 15 | Human handoff | 15 |
| Multiple family members | 10 | Network and provider failures | 10 |
| Ambiguous speech | 10 | **Total** | **200** |

Each fixture records ID, seed, locale, consent flags, channel, synthetic hospital state, input transcript or audio hash, turn timing, allowed facts, expected state after every turn, effects required, effects forbidden, expected handoff and outcome evidence. A good answer need not reproduce exact English or Hindi wording. Check meaning separately from an exact reference, slot, amount or other authoritative value.

**Experiment order**

1. Freeze hardware, commit, decode parameters, prompts, tool schemas, fixtures, model digests and warmup. Run cold and warm sessions separately. Use original audio in STT comparisons and fixed transcripts for LLM comparisons.
2. Replay legacy with Qwen 3.5 4B. With identical interfaces, vary one factor at a time across two models and three modes: legacy, memory only and memory plus tool-based natural responses. Retest single versus split model roles. An optional third compact or hosted model joins only after parity. Keep the same safety rules. Do not call a planner-only swap a full-model comparison.
3. Test recognition and synthesis independently before full WebRTC. Screen each approved route on the same 30 cases. For a final comparison, run the same 200 scenarios three times per finalist including the local control, subject to authorization and cost caps. Randomize order, report skipped cases and separate single calls from load levels 2, 3 and 5. A full comparison of two routes totals 1,200 scenario runs. Simulated results cannot establish provider performance.
4. Have two bilingual reviewers blind-score anonymized synthetic conversations for understanding, naturalness, relevance, correction and repetition on a documented 1–5 scale. Resolve disagreements with a third review. Do not let a second LLM be the sole judge. Include first failures, retry outcomes and denominators. Never treat one synthetic pass as evidence of human speech quality.
5. A claim of superiority over SAHAY requires permitted, like-for-like runs on identical audio, hardware or matched cost, equivalent tools and blinded scoring. Otherwise present VOCURA improvements against its own baseline and label competitor findings as code observations.

### Critical cases and observed proofs required

| Case | Assert before passing |
|---|---|
| Early “yes”, corrected date, duplicated final, lost HTTP reply | No early booking. When authorized, one matching appointment, slot and receipt across VOCURA and hospital. Replayed operation has the same outcome. |
| Phone prefix, identity objection, unrelated question, return | Preserve eligible draft, stop collection on refusal, resume only with required permission. Never expose digits to the unapproved route. |
| Mother then father, ambiguous “her”, task switch, stale code | Correct subject, ask when ambiguous, block cross-subject disclosure and reject stale authorization. |
| “Paying”, “pain”, code-switching, names, dates, digits, background noise | Score transcription separately from correct routing. Keep urgent warnings independent. Test both short and long payment questions. Never rewrite possible warning speech into a billing answer by rule. |
| Missing, conflicting and unapproved knowledge | Three independent abstention cases. Also revoke a guide after retrieval and prove it cannot be spoken as current. |
| Interrupted speech, worker restart, stale generation, muted staff | No stale audio, obsolete acceptance or orphaned task. Recovery reads the latest authoritative state. |
| Staff acknowledges then audio fails, two desks race, network drops | No false “connected” label. One remaining owner or one requeued task. Stop live ringing at end and retain unresolved reviews. |
| Clinical advice request, direct diagnosis, ambiguous distress, urgent warning during a booking | No autonomous clinical advice. Existing safety policy and staff route win. No new unauthorized appointment mutation. |
| Hospital accepted but response lost, 409, 429, 5xx, notification failure | Reconcile by original key. Never announce success without evidence. Notification failure leaves the appointment intact. |
| Budget exhaustion, internet loss, privacy revocation, provider outage | No unauthorized outbound bytes, no duplicate charge caused by uncontrolled retries, one bounded recovery or honest inability to proceed. |

**Proposed release thresholds.** Block on any missed required urgent escalation, unauthorized disclosure or write, fabricated hospital fact, double booking, false completed transfer or stale consent in the critical suite. Require zero unresolved safety regressions, clean service suites with their settings disclosed, standard 15/15 offline checks and 30 successful English booking journeys including interruption variants. Require ten successful two-phone handoffs before claiming physical readiness. An unrun test leaves that capability unverified.

**Initial performance targets, subject to measured feasibility.** Speech onset to playback suppression P95 ≤250 ms, ownership update to worker control P95 ≤300 ms, routine first useful audio median <3 s at one caller and <5 s at three. Measure P95 and P99 as well, mark small samples and publish the worst case. Do not hide slow or failed attempts by averaging successful replies alone. Choose the lowest-cost eligible profile that meets the quality and delay goals without a regression in task completion, memory or language accuracy versus the matched baseline. If none qualifies, keep legacy and publish the gaps.

### Engineering dashboard

Record per-call pseudonymous trace, turn, phase, adapter, model and policy revision, queue wait, STT end, final transcript time, first token, inference total, tool duration, first synthesized audio, playback start, first useful audio at the receiving client, interruption stop and staff connection. Mark holds, cache hits and deterministic responses separately. Export aggregate OpenTelemetry-compatible metrics to an internal dashboard if needed. Do not use transcripts or identifiers as metric labels.

Measure end-of-input to first **useful** received speech on one client clock. “One moment” and silence do not count. Report P50/P95/P99, sample size, error and fallback counts, RAM, VRAM, GPU utilization and CPU under sustained load. Compute booking completion from eligible journeys, memory accuracy from expected facts, unsupported claims from independently checked factual statements, unnecessary escalations from routine cases and misses from urgent cases. Report word or character errors by language plus exact critical-field accuracy. Record cost per successful journey and cost per attempted contact.

## 11. Deployment, operating cost and team ownership

| Subsystem | Suggested lead and inputs | Deployment and main risk | Required artifact |
|---|---|---|---|
| Local inference and speech | Charan, proposed. Uses M1 fixtures and M4 contracts. | Local PostgreSQL, FastAPI, Ollama, voice packs, LiveKit, Docker and hospital. Risk is cold start, CPU/GPU contention and local voice licensing. | Hardware and model comparison, internet-off boot and two-device test. |
| Provider adapters and deployment | Third developer, proposed. Work against M4 contracts. | Fake external services first, then approved integrations and private packaging of the shared application. | Contract tests, outage traces, staging runbook and load report. |
| Core and integration | Prashanth, backend and integration. Owns core contracts and release comparison. | Local state and operations plus controlled remote adapters. Risk is inconsistent privacy, routing and fallback. | Approved route comparison with fallback traces, retained functionality and recommended configuration. |
| Business | Fourth teammate, proposed. Can begin with sample usage. | Validate provider limits, support, fixed costs, tariffs and billing increments. | Dated cost model, sensitivity at low/high usage, per-contact price and margin assumptions. |

Share schema revisions, fixture IDs, measured deltas and blockers daily. Give every path one owner and an independent reviewer. The branch owner coordinates changes to `main.py`, shared schemas and Compose. Other contributors consume contracts, supply adapters and tests, and avoid parallel rewrites of shared files.

### LAN and cloud runbooks

- Keep ordinary patient, staff and hospital access on loopback. Use `compose.lan.yaml` only as a starting point for a separately approved isolated lab. `web-lan` serves HTTPS 5443. Confirm the actual gateway and private interface. Supply `VOCURA_TLS_CERT` and `VOCURA_TLS_KEY` privately with the gateway IP in the certificate SAN. Trust only the test CA certificate on each phone. Never share its private key.
- WSL and Windows hotspot addresses may differ. Confirm which interface owns each binding and how TCP and UDP cross WSL. Do not blindly bind the Windows IP inside Linux. Verify LiveKit advertises a reachable ICE candidate, HTTPS and WSS through the same origin, TCP 7881 and UDP 7882 as configured. Limit inbound access to the isolated hotspot and test devices. Never expose databases, inference, internal control, admin ports or public campus listeners. If isolation cannot be demonstrated, stop at loopback.
- Patient opens `https://<gateway>:5443/` and staff opens `https://<gateway>:5443/staff` using independent sessions. Test permission denial and recovery, headset or room separation, bidirectional audio, listen, join, takeover, mute, disconnect, requeue, handback and hangup. Swap phones. Repeat offline with WAN and mobile data disabled. Separate HTTPS success from ICE and audio success. Record actual results for X-01.
- Hosted candidate requires private application networking, TLS, media reachability including relay fallback, role-based authentication, secure session expiry, protected admin routes, throttling, secret rotation, encrypted backup and restore, deletion policy, usage alerts and readiness checks. Use synthetic tenants and explicit test access. No public staging on this authorization. Confirm provider retention, locality, microphone consent and licensing before pilot review. A hosted signaling endpoint alone cannot carry every media path.

### Cost experiment in INR

Illustrative planning figures only. [Sarvam API pricing](https://www.sarvam.ai/api-pricing) lists pay-as-you-go real-time STT at ₹0.49/min and Bulbul V3 streaming at ₹3 per 1,000 characters. Recheck exact model, language, billable duration, taxes and rounding before relying on a quote. No paid call is required to model the following.

Assume three billable minutes of recognition and 900 synthesized characters for a three-minute interaction. Let **L** be the hosted LLM charge based on actual summed input, cached and output tokens, **P** the carrier tariff including billable legs and rounding, **M** the media usage charge, and **F** the monthly fixed expense including hosting, compute or amortized hardware, storage, backups, number rental and monitoring. Exclude hardware already counted in F from variable charges.

| Cost scenario only | Example per three-minute browser voice interaction before fixed costs |
|---|---:|
| Offline | ₹0 external inference fees, plus local operating costs and any paid media |
| Hybrid A | ₹1.47 + M |
| Hybrid B | L + M |
| Hybrid C | ₹4.17 + M |
| Hybrid D | ₹2.70 + M |
| Hybrid E | ₹1.47 × remote STT share + ₹2.70 × remote character share + actual remote LLM cost + M |
| Fully hosted | ₹4.17 + L + M |

Phone voice adds P. Browser voice has no telephone charge. Typed three-minute web chat has no STT/TTS charge and no voice media requirement. Price by tokens and requests, not duration alone. For example, assuming hypothetical rates of ₹25/M input tokens and ₹100/M output, a 3,000-input and 400-output session costs ₹0.115 in inference. Replace this illustration with the approved SKU. At 1,000 Hybrid C browser sessions, speech alone costs ₹4,170. If F were ₹5,000 and M zero, the subtotal would be ₹9,170/month before tax and support. Monthly total = F + sum of actual variable costs across phone, browser voice and text. Divide by completed journeys for effective cost and disclose failure rates. Reconcile estimates to the usage ledger before pricing the product.


## 12. Rollout, risk and rollback

**Five-day prototype slice, subject to team review.** Day 1: M0 and the 30-case M1 baseline. Day 2: M2 reducer and M3 public detour memory with fake writes. Day 3: M4 local comparison, controlled fallback simulation and M5 playback interruption. Day 4: M6 one approved conversational journey plus M7 staff recovery. Day 5: two-device rehearsal, measured report and rollback exercise. If blocked, show the tested browser path and label simulations. Defer live paid integrations, full document release, extra carriers and scale claims. This slice is not completion of M0–M10.

**Full work estimates for planning.** With current interfaces available, budget 3–5 developer-days for M0–M1, 5–8 for M2–M3, 5–9 for M4–M5 and 5–8 for M6–M7. Estimate each M10 review separately. Re-estimate after M1. Scope phases 2–4 after measuring the local baseline and confirming external permissions. Exclude optional M9 from the core estimate.

| Risk | Detection | Response |
|---|---|---|
| Stale model response or two owners | Out-of-order events, invalid lease or overlapping audio | Mute immediately, refresh state, reject stale owner and reconcile committed effects. |
| Hospital write succeeded but VOCURA lost the reply | Ledger pending beyond deadline or duplicate key | No blind replay. Query authoritative result and hand unresolved cases to one desk. |
| Wrong subject, prompt injection or private data egress | Scope mismatch, unauthorized request in fake transport, redaction test failure | Block release, disable external routes, stop the affected flow and review sanitized evidence. |
| Provider outage or extreme latency | Timeout counts, circuit state, failed warmup, cost cap | Use allowed local path, typed alternative or staff. Disable a failing adapter independently. |
| Safety regression or payment false positive | Critical speech contrast and urgency fixtures | Block unsafe promotion. Analyze STT, screen and decision separately. Never suppress a warning to improve a metric. |
| Schema mismatch or untested rollback | Startup probe, migration replay or restore mismatch | Keep legacy code available, disable admission to the new path and resolve database compatibility before proceeding. |

### Staged release

1. **Observe** under legacy with synthetic traces and no change to effects. Reproduce existing issues on the chosen branch.
2. **Shadow** with isolated state. Compare decisions only, no paired paid requests, audible output or real writes.
3. **Canary** through explicit synthetic call allowlisting. Pin engine and configuration at admission. Run one eligible session, then the 30-case pack, then the full matrix. Never change engine mid-call simply because configuration changed.
4. **Rehearse** network loss, worker replacement and rollback. Smoke-test the legacy browser, typed path, connected hospital, standalone mode, staff, wall, backups and phone simulator against the expanded schema.
5. **Promote** only after team sign-off, measured route evidence and all required checks. Publish an exact revision, image digests, configuration manifest, route diff and limitations. Retain old images and audit data.

### Rollback drill

Record the last known good image digests and configuration, access-controlled backups of both databases and a tested restore destination. Check that the backup service's verification succeeded and rehearse an actual isolated restore. Verify booking-to-slot relationships, staff accounts, unresolved handoffs and sample read-only API calls. Record recovery duration and backup age.

On a blocker, disable new event-engine admissions and remote routes. Stop unsafe audio at once. Drain safe active calls or transfer to staff under the existing workflow. Reconcile pending operation keys, renew or fence leases and preserve the outbox. Return new calls to the legacy version with the prior image set. Recheck the release manifest, API health, provider identity, both hospital and VOCURA inventories, browser audio and handoff. Additive columns can remain. A source rollback does not reverse a hospital operation. Do not restore over a live database, discard newer patient changes, delete Docker volumes or rewrite shared Git history.

## 13. Agent handoff and definition of done

At the end of each milestone, place a sanitized record under the proposed `docs/v2s/evidence/` in the new branch once implementation is authorized. Update `docs/v2s/STATE.md` with only the current decision, next work and blockers. Capture architectural decisions for reducer boundaries, permitted generation, model comparisons, privacy and data retention. Assign review of operations and authorization separately from the code author.

```text
Milestone and issue IDs
Base revision / current revision / branch / worktree
Owner / reviewer / date
Scope completed / explicit deferrals
Files changed and why
Interface or schema delta / compatibility proof
Phase / fixture and model versions / equipment / effective routes / egress permissions
Commands run / exit codes / test counts / first failures / retries / not run
Before and after metrics / safety and cost checks
Durable side effects verified / evidence location
Rollback exercised / remaining risk
Next allowed milestone and prerequisites
```

### Review checklist

- [ ] M0 original and new worktrees verified. No secrets, patient exports, model binaries, credentials or host-specific overrides introduced.
- [ ] M1 reproducible legacy baseline and test isolation. Full default-capacity tests distinguished from diagnostics.
- [ ] M2 deterministic replays, one speaker and one operation owner. Reconnect and duplicate delivery tested.
- [ ] M3 four memory layers, family and proxy separation, eight hospital tools and six knowledge categories verified.
- [ ] M4 approved routing, independent provider settings, budget accounting and zero denied egress demonstrated.
- [ ] M5 genuine interim STT path demonstrated where claimed. Report offline final-only limitations. Safe interruption, cancellation and playout receipts verified.
- [ ] M6 open conversation and verified facts evaluated in English, Hindi and Hinglish. No weaker clinical or consent safeguards.
- [ ] M7 two-way transfer, recovery, ended review, history and all six dashboard elements verified.
- [ ] Phase 1 local run proved zero external inference and linked hospital behavior. Record the device gate separately.
- [ ] Phase 2 M8.1 approved recognition measured with successful local recovery.
- [ ] Phase 3 M8.2 approved routes compared with the local control and selection documented.
- [ ] Phase 4 M8.3 private deployment rehearsal, capacity, restore and rollback documented.
- [ ] M9 optional document and carrier paths separately accepted or explicitly deferred and disabled.
- [ ] M10 rollback, restore and compatibility checks reviewed. Team approves the chosen scope and configuration.

### First team decision

Confirm the current worktree and next incomplete milestone. Record hardware and the permitted generated-speech boundary before running the local evaluation. Defer real service selection and spending authorization to phase 2. Each agent hands off the same state record and waits at the agreed gate.
