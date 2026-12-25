# VOCURA 2.0+S: Phase 1 build plan (M0–M7, local)

## Context

VOCURA answers safely, but its conversation is a long chain of rules in `reply_for` (`services/api/main.py`). The model only picks labels, and generated speech must match narrow patterns (`SOCIAL`, `valid_question`). The worker learns about staff takeover from a 2-second poll. The goal is **one** hybrid-first receptionist with SAHAY's best ideas (pure reducer, swappable providers, fast cancel, replayable traces) on top of VOCURA's strengths (WebRTC, verified identity, hospital writes, safety rules, staff takeover).

Source of truth: `VOCURA-Team-Roadmap/VOCURA-2.0+S-Architecture-Rebuild-Plan.md` (updated copy in the worktree). This plan covers **Phase 1 only**. Phases 2–4 and M9 are not started.

**Your decisions**
- One application. Offline, cloud and hybrid are provider settings, not separate builds.
- Real local providers (Qwen 3.5 4B, Whisper, Piper). External services are mocked. No paid APIs, no model downloads or replacements.
- The model may write fuller replies. CLAUDE.md is not followed for this project.
- Work only in `G:\Vocura-local\Vocura-2.0-S`. The original app and its databases stay untouched.
- **You make every commit.** I never commit, push or start the next phase without approval.

**What still binds without CLAUDE.md** (from the document and your message): the backend owns facts, identity, permission, confirmation and writes; warning checks run before the model; secrets are never printed; no command deletes demo data.

## Reconciliation against M0–M7

| Milestone | Done | Remaining |
|---|---|---|
| M0 | Worktree on `feature/vocura-2.0-plus-s` at `680e774`, no tracked edits. `tests/v2s/` lab with own project, ports, DB and synthetic credentials. It started once: health checks passed, web and hospital returned 200. Rebuild needs no parent launcher. | Stronger guards, no-egress proof, release manifest, baseline report, `docs/v2s/STATE.md` |
| M1 | Existing unit suites and replay scripts | Reproduce six known failures, fix fixture leakage, benchmark runner, trace IDs |
| M2–M7 | Nothing. No `reception/`, `engine/` or `contracts/` | All |

No voice call, unit suite or replay has been run in the lab yet, so there is **no baseline**.

**Conflicts found, and how the plan handles them**
1. The document keeps wider AI wording in shadow until the reply policy changes. Your answer is that approval. It still ships behind `V2S_NATURAL_REPLIES` and must pass M6 checks. Agents load CLAUDE.md automatically, so every brief says it is superseded. I will propose a matching CLAUDE.md edit in M6 so teammates' tools do not undo the work.
2. `compose.yaml` hard-codes `name: vocura`, and `tests/check_running_release.py` runs plain `docker compose`. From the worktree that would **target the demo**. Fixed first in M0.
3. My lab env file has `V2S_PROFILE`, which the updated document removed, and Compose does not pass any `V2S_*` value to the services. Both get corrected.
4. `qwen2.5:3b` is not installed. The two-model comparison is recorded as **not run**.
5. The local recognizer is final-only. Partial-transcript handling is proven with a fake and labelled that way.
6. The GPU has 4 GB. The demo stays stopped during lab runs. The under-3-second target is measured, not promised.
7. SAHAY has no licence. Agents get design notes only, never its code, prompts or data.

## Design

**Where the new engine attaches.** `run_turn` → `turn_once` → `_locked_turn` keep their locks, deduplication, fingerprints and recovery. In `reply_for`, everything up to and including the warning, staff-request, interrupted-yes, withdrawal and resume checks stays first and unchanged. For calls pinned to the `event` engine, the rule chain after that point is replaced by `reception.orchestrator.respond(...)`. Legacy calls take the old path.

```
final turn → existing safety and consent checks → load memory → plan (model)
  → validated tools → compose (model, facts as placeholders) → validate → reply + events
                    ↘ protected stages (digits, identity, offers, yes/no) → existing hospital_desk code
```

**Reuse, do not rebuild**
- `model_memory.NeedModel` / `ask`: runs the model outside the database lock. Add `plan` and `compose` purposes, never cached across calls. `run_turn` allows four deferred answers, which fits two planning rounds plus compose.
- `model_gate`: time budget, queue and circuit breaker. `hospital_link.send`: only hospital writer, with idempotency keys. `booking_attempts` and `/outcome`: existing write recovery, so add `operation_ledger` only if a test proves a gap.
- `dialogue_state.project`, `knowledge`, `department_guide`, `doctor_choice`, `waitlist.choices`, `redact`, `audit`, `staff_stream`.

**New code**
- `services/api/reception/`: `events`, `state`, `reducer`, `actions`, `orchestrator`, `recovery`, `memory_manager`, `context_builder`, `tool_gateway`, `model_router`, `response_builder`, `control_stream`
- `services/voice/engine/`: `session`, `events`, `playback`, `interruption`, `tracing`, `speech_router`, `control_client`
- `contracts/v2/`: JSON schemas and shared fixtures, with a drift test in both services
- `schema.sql`, additive only: `call_runtime`, `conversation_subjects`, `playback_receipts`, `control_outbox`, `provider_usage`

**Natural replies.** The model writes the whole reply but uses placeholders such as `{slot_1}` for facts. Code fills them from tool results. The validator rejects unknown placeholders, literal times, amounts, names or references, medical advice, claims of a completed action, wrong language and lost negation. One retry if time allows, then a reviewed bilingual fallback. Offers, fees, identity questions, consent, receipts and urgent messages keep fixed wording, with natural phrasing allowed around them.

## Agent orchestration

I (Opus) am the orchestrator: I freeze interfaces, write briefs, integrate, run all lab tests and report. Agents never touch Docker, git or the network.

| Model | Used for |
|---|---|
| **Opus** | Reducer and state, memory merge rules, tool gateway, response validator, takeover control, edits to `main.py`, `worker.py` and `schema.sql`, plus an independent review of each milestone |
| **Sonnet** | Adapters, router, playback queue, control client, benchmark runner, dashboard views, integration tests |
| **Haiku** | Schemas and fixtures, scenario files, Dockerfile COPY lines, manifest script, docs, mechanical test cases |

Rules in every brief: exact files owned, frozen interface, failing test first, acceptance command, CLAUDE.md superseded, no SAHAY code, no commits. **One writer per file**, at most three agents at once. All agents share this worktree because the work is uncommitted, so I save a patch of the current diff to the scratchpad before each batch to allow a clean undo. The author of a change never reviews it.

## Milestones

Each ends with tests, an evidence record in `docs/v2s/evidence/`, an updated `docs/v2s/STATE.md`, a suggested commit message, and a **stop for your commit and go-ahead**.

**M0 · Finish the baseline**
- `tests/v2s/v2s.sh`: assert project label, ports, volumes and origins before every command; add `test` and `manifest`; print only allowlisted settings. Correct the env keys and pass `V2S_*` through `compose.v2s.yaml` with inert defaults.
- Put api, db, hospital and ollama on an internal network. Record outbound connections from voice and livekit to prove zero external traffic.
- `check_running_release.py`: require an explicit project and file set. Extend it to the new modules.
- Run and record API (normal and raised limits), hospital, voice, web build and replay suites on unchanged code.
- *Exit:* isolated lab, manifest, honest baseline with failures and unrun cases.

**M1 · Characterize and measure**
- Reproduce: interruption during an offer, short "paying", lost reply, welcome while queued, stale desk status, model timeout.
- Fix call and rate-counter leakage in `ConnectedCase` (`test_hospital_link.py`), which ten test files import. Do not raise limits to hide it.
- `tests/benchmarks/`: scenario schema, 30 development cases, fake clock, provider doubles, sanitized results. Write and lock 40 unseen cases before any prompt tuning.
- Trace IDs across worker, API, hospital and playback, with a protected timing view.
- *Exit:* one command runs everything; zero discovered tests fails.

**M2 · Contracts, reducer, shadow** (Opus core)
- Freeze `contracts/v2`, then the pure `reduce(state, event) → (state, effects)`, covering duplicates, stale generations, pending writes and ownership.
- `call_runtime` pins the engine at admission. Shadow mode computes and logs decisions with fake tools only.
- *Exit:* replay gives identical results after restart; duplicates create no second operation; shadow cannot reach a tool, audio or network.

**M3 · Memory and hospital tools** (Opus core)
- Subject-scoped memory with explicit task states and deterministic corrections. A correction invalidates the affected offer. Ambiguous "her" triggers a question.
- Eight typed tool categories over existing functions, in order: public reads, verified reads, protected proposals.
- *Exit:* the mother, parking, Hindi, changed-day journey keeps its task; corrections hold at 10, 20 and 30 turns; no write from partial or silent input; concurrent requests for one slot give one booking.

**M4 · Provider interfaces**
- One registry for every model role, replacing the hard-coded names in `main.booking_intent`, `knowledge.pick`, `model_memory.MODEL`, `model_gate.warm` and `dialogue_tools`. Cache keys include provider, model, prompt, schema and evidence version.
- Typed recognize, plan, compose, synthesize and usage interfaces. Real local adapters, fake external ones, policy gate and spend ledger with a zero budget.
- *Exit:* swapping a provider needs no orchestration change; fault injection passes; a recording transport shows zero bytes on denied calls.

**M5 · Speech events and interruption**
- Wrap `Receptionist` callbacks in the per-call session. Phrase-by-phrase Piper playback, bounded queue, immediate stop latch, durable receipts, phone buffer clear.
- Replace the fixed wait in `voice-local.mjs` with a playback-finished signal and add an early-interruption case.
- *Exit:* no stale phrase plays; an early "yes" causes a readback and no booking; a fresh yes creates exactly one; time to silence is reported from client audio.

**M6 · Natural conversation** (Opus core)
- Connect plan, tools, compose and validate for voice and typed turns. Keep direct paths for clear actions so they need no model call.
- Compare legacy, memory-only and full engine on the same 30 cases, then run the locked 40 once. Prepare a blind scoring sheet; **two bilingual people must do the scoring**.
- Update `docs/INTEGRATION.md` and propose the CLAUDE.md edit.
- *Exit:* new phrasings work in English, Hindi and Hinglish; every spoken fact has a source; injected text cannot grant permission, change routing or fake a receipt.

*Decision 2026-12-25:* the legacy engine stays in operation as the default. **Promotion of the event engine is paused, not cancelled**: code, memory, interfaces and tests stay, and shared safety fixes still go to both. To resume it needs a new unseen set by an independent author, live voice tests, and both engines on the same scenarios. The next conversation work (memory, several wishes in one sentence, grounded model replies, corrections and interruptions, model comparison and speed, languages) gets its own architecture document first.

**M7 · Staff takeover and dashboard**
- `WS /internal/v2/calls/{call}/control` backed by `control_outbox`, with snapshot, replay and heartbeat. The existing poll stays as fallback.
- Update the staff store (`data.tsx`), then `Live`, `HandoffCard`, `Dock` and `Timeline`. Separate protected diagnostics page.
- *Exit:* AI and staff never speak together; competing desks leave one owner; a dropped acceptance leaves one task; no ringing after hangup.

**M10 · Phase 1 review:** §10 critical cases, migration rehearsed twice on a restored lab copy, rollback to `V2S_ENGINE=legacy`, final report. Then stop.

Order: M0 → M1 → M2. M4 and M5 adapter work may then overlap M3 against frozen contracts. M6 waits for M3–M5, and M7 follows M6.

## Verification

- **Every milestone:** rebuild lab images with no source mounts, then run API, hospital and voice suites (nonzero counts), the web build and replays. Compare with the M0 baseline. Any legacy regression blocks.
- **End to end:** the document's reference journey, then a separate verified booking. Check exactly one appointment with the same doctor, slot and reference in both databases, including after a lost reply.
- **Browser:** `voice-local.mjs`, `live-supervision.mjs`, `lost-responses.mjs` and `interface.mjs` from Windows Chrome against the lab ports. The 15 `free_checks.py` cases need a guarded Windows/WSL wrapper, because Docker is only in WSL and Node only on Windows.
- **Targets:** interruption to silence P95 ≤ 250 ms, takeover control P95 ≤ 300 ms, first useful audio median < 3 s for one caller. Misses are published.
- **Blocks the phase:** a missed urgent escalation, wrong disclosure or write, invented hospital fact, double booking, false "connected", or stale consent.
- **Needs people, reported as unverified until done:** ten two-phone handoffs and the bilingual scoring.

## Start point after approval

M0 only: guard fixes, env correction, network isolation, manifest and baseline runs. Then I report and stop for your commit. The untracked `VOCURA-Team-Roadmap/` folder contains the plan plus a Word and a PDF roadmap; you decide whether those belong in the commit.
