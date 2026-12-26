# VOCURA 2.0+S | Technical audit before commit

**Snapshot** 25 December 2026, 18:25 local time · voice and cancellation evidence refreshed at 18:41 · `feature/vocura-2.0-plus-s` · base `5b6c27b6d2acd0c5362fe35a5649f3427ef84184`

**Recommendation.** Keep the local demo. The event engine is a candidate for the scripted journey. Groq is a disconnected planning experiment. Confirm proxy permission, audio stability and human takeover before describing the journey as complete.

This audit covers the current checkout and the 13 modified and 10 untracked paths present before this document. Nothing was staged. No remote comparison, service start, model request or test run was performed for this report. Evidence below comes from existing notes, source inspection and team reports. File references are relative to `services/api/` unless otherwise marked. Line numbers can drift as edits continue.

## 1. What changes for a caller?

The event engine now handles a changed date, a language switch and a side question in one booking. Groq is a separate offline experiment. The running app still uses local Qwen for model decisions.

| Area | Behavior and review points | Source or status |
|---|---|---|
| **Admission** | POST /api/calls opens the browser journey. The API pins the engine and reply mode for this call. A missing runtime row defaults to legacy. Changing configuration affects new calls. | main.py:405  ·  reception/orchestrator.py:28  ·  reception/event_call.py:23 |
| **Audio and text** | LiveKit carries WebRTC audio. The worker detects speech, transcribes it and posts the final utterance to /internal/turn. Local recognition is final-only. Typed details use POST /api/calls/{call}/text. | services/voice/worker.py:101  ·  services/voice/outcome.py:50  ·  main.py:935,2323 |
| **Decision** | The FastAPI backend serializes turns per call. Rules, local safety screening and workflow checks constrain the answer. On event calls, the desk merges proposals into per-person memory. A model can suggest a label when rules are insufficient. | main.py:976,2361,2482  ·  reception/event_desk.py:413,614 |
| **Hospital action** | The desk retrieves approved facts and slots, checks identity and validates the current offer. On explicit confirmation it calls waitlist.book with the turn ID. hospital_link bridges the stand-in hospital. A retry should recover the same outcome. | main.py:2062  ·  waitlist.py:112,138,162  ·  hospital_link.py |
| **Reply and recovery** | The backend chooses the words. The voice worker synthesizes the reply and streams audio back through LiveKit. If a result is lost, it looks up the original turn via /internal/calls/{call}/outcome. An unknown result cannot prove success. | services/voice/outcome.py:16,43  ·  main.py:2625 |
| **Human branch** | The staff dashboard reads events and handoffs. Acceptance claims the call and grants room access. The worker observes transfer state. Confirm both microphones, AI silence during takeover and a clean end before reporting a transfer. | main.py:2677,2851,3027,3083  ·  services/voice/worker.py:525,588 |

**Configuration boundary.** V2S_ENGINE defaults to legacy. Shadow observes after legacy commits. The candidate uses event with V2S_NATURAL_REPLIES=1. The switch enables backend dialogue rules. It does not enable free-form model speech.

```mermaid
flowchart TD
  Patient["Browser / microphone"] <-->|WebRTC| Room["LiveKit room"]
  Room <-->|"Audio in / speech out"| Worker["Voice worker · VAD, STT, TTS"]
  Worker -->|POST /internal/turn| API["FastAPI · turn lock and safety"]
  Patient -->|Typed identity| API
  API -->|Local screening as needed| Local["Ollama / Qwen"]
  API --> Mode{"Engine pinned to call"}
  Mode -->|Legacy or shadow| Legacy["Legacy desk"]
  Legacy -.->|Shadow only, after commit| Shadow["Observe and compare"]
  Mode -->|Event| Events["Extract, merge memory, apply rules"]
  Events -->|Unresolved words only| Plan["Restricted plan"]
  Plan -->|Default model| Local
  Plan -.->|Synthetic scope only| Trial["Groq trial · fake transport"]
  Local -->|Labels| Desk["Backend validation and reply"]
  Trial -.->|Validated labels only| Desk
  Legacy --> Desk
  Events --> Desk
  Desk <--> DB[("PostgreSQL · calls, events, offers, audit")]
  Desk <-->|Facts and authorized writes| Hospital["Hospital adapter and stand-in"]
  Desk -->|Reply| Worker
  Desk -->|Escalation| Staff["Staff dashboard"]
  Staff -->|Accept and join| Room
```

**Staff lifecycle.** `GET /api/staff/events` and `GET /api/staff/handoffs` update the desk. `POST /api/staff/handoffs/{call}/accept` checks the operator and desk session, then grants room access. `POST /api/calls/{call}/transfer` reads patient-facing state. `GET /internal/calls/{call}/transfer` informs the voice worker. A joined microphone can still be in `checking_audio` until confirmation. Verify human control, `POST /api/staff/calls/{call}/handback` when applicable, then `POST /api/calls/{call}/end` and removal from the live desk.

**Failure boundary.** [Voice outcome handling](../../services/voice/outcome.py#L10) gives delivery 20 seconds and status recovery a separate 6 seconds. These are upper wait budgets, not performance targets. [Event recording](../../services/api/reception/orchestrator.py) shares the API transaction. [Hospital recovery](../../services/api/waitlist.py#L162) looks up the original operation across the service boundary. A local transaction alone cannot prove a remote write.

## 2. How the event engine handles a change

The caller wants an eye appointment for their mother after 5 pm on 30 December. They ask if parking is free, then interrupt the offer to request 4 January in Hindi.

| Area | Behavior and review points | Source or status |
|---|---|---|
| **Understand dates** | The extractor now resolves explicit calendar dates across year boundaries, including English dates transcribed in Hindi script. It checks weekday agreement over a 60-day window starting today. Ambiguous ranges should prompt clarification. | reception/extract.py  ·  CALENDAR, on_date, _clauses, _mentions |
| **Keep identity apart** | The open identity question takes precedence over extracting visit preferences. A date-only birth answer has a dedicated guard. Correcting the relative can carry preferences forward only under narrow conditions. Verification never follows a preference. | reception/extract.py  ·  birthday_like, denies  /  reception/event_desk.py:586,639 |
| **Remember the request** | The planner receives the last question, goal, relationship, clinic, day, part of day and after-time where available. A new morning preference clears a conflicting evening constraint. Memory keeps proposed wishes separate from verified outcomes. | reception/planner.py:135  ·  reception/event_desk.py:586  ·  reception/memory_manager.py |
| **Handle two intentions** | The desk answers an accompanying question before returning to the booking. For parking, it can give supported directions and say charges are unverified. Embedded requests to switch language are separated from booking details. | conversation.py  ·  split_language, language_in  /  main.py:2550  /  event_desk.py:100 |
| **Replace the offer** | The corrected day is read back. If there is no match, explain the missing availability and propose a nearby time on that day or a later day. A date beyond published slots needs clarification. A clinic change clears the prior offer and expiry. | reception/event_desk.py:183,255,293,306  ·  hospital_desk.py:595 |
| **Protect confirmation** | A stale yes after an offer has been cleared must lead to a new offer. A question answered alongside an offer should not force two confirmations. The system still needs explicit permission to book for another person. | main.py:1657,2189  ·  reception/event_desk.py:133,521  ·  test_demo_call.py |

**Developer check.** Ask for a different relative, change the day, interrupt the new offer and replay a prior yes. Verify zero writes until the caller hears and confirms the current slot. Retry the confirmed turn and verify one hospital appointment.

**Rehearsal script.** Use invented people and recheck the hospital schedule first. “I need an eye appointment for my mother after five on Wednesday the thirtieth of December. Is parking free?” Interrupt the offer with “नहीं, सोमवार चार जनवरी को। हिंदी में बताइए।” Verify the date is 4 January 2027. Do not hard-code a free slot. The current lab schedule has no Friday evening eye slots.

| Change one thing | Preserve | Invalidate or recheck |
|---|---|---|
| Wednesday to Monday | Mother, eye care and time preference | Old day and offer. Check availability again. |
| Morning instead | Person and clinic | Conflicting after-5 preference. |
| Different doctor | Compatible preferences | Old offer, choices and expiry when clinic changes. |
| Father instead of mother | Wishes only if correcting a mistaken relationship and no separate task conflicts | Identity, permission and any old confirmation. |
| Ask about parking | Pending booking | Unsupported charge claim. A location does not establish a fee. |
| Interrupt during confirmation | Verified facts | Do not bind a new yes to an unheard offer. |

**Review targets.** [Birthday handling](../../services/api/reception/event_desk.py#L639), [confirmation refusal reasons](../../services/api/reception/event_desk.py#L521), [clinic invalidation](../../services/api/hospital_desk.py#L595), [language changes](../../services/api/main.py#L2544). The new embedded-language branch runs for eligible bilingual voice turns. Test typed and spoken requests separately.

## 3. Groq only proposes a label

The optional hosted path is confined to synthetic planning tests. No production route constructs a trial, reads a Groq key or connects the running receptionist to Groq.

| Area | Behavior and review points | Source or status |
|---|---|---|
| **Entry point** | EVENT_DESK.plan builds a redacted prompt. model_memory.ask defers work outside the transaction when safe. dialogue_tools.draft calls models.ask. Only a scoped models.plan_trial can divert the plan role. Keep the scope through deferred fetch. | main.py:2223  ·  model_memory.py:139  ·  dialogue_tools.py:133  ·  models.py:47,58 |
| **Eligibility** | Require explicit enablement, a candidate, key, positive budgets, call ID and a current policy for a public, consented, synthetic event turn. Authorization expires after 5 seconds. Simple or ineligible turns stay local. Classification always stays local. | groq_adapter.py:38,48,143  ·  reception/model_router.py:30,230 |
| **Routing** | Complexity uses cue words or ten or more words. The trial tries one candidate at a time. Test order is GPT-OSS 120B, GPT-OSS 20B and Qwen 3.8 27B. Tests inject a fake transport. No live winner has been selected. | groq_adapter.py  ·  _complex, Groq.send, Trial.send |
| **Output contract** | Accept a finished JSON object with one permitted meaning or up to three allowed topics. One valid result is `{"about":["parking"]}`. The desk validates it again and looks up the answer. The model has no booking authority and never writes spoken copy. | groq_adapter.py:67,95  ·  reception/planner.py  ·  schema, read, supported |
| **Quota and cost** | Workers sharing one SQLite file reserve requests and tokens in rolling minute and day windows. Usage and headers reconcile reservations. Timeouts retain estimates. Retry-After blocks the pool. Simulated cost caps are per process. | model_quota.py:41,58,82,87  ·  reception/model_router.py  ·  MemoryLedger |
| **Fallback** | At most two hosted sends share 60% of remaining planning time. Only a full pool, throttling or an open circuit permits an alternate. Invalid output, auth errors and timeouts fall back locally if time remains. Drop stale or expired trial results. | groq_adapter.py:170  ·  reception/model_router.py:230  ·  test_model_groq.py |

**A 4.5-second planning budget.** With the full budget, hosted attempts get up to 2.7 seconds, leaving about 1.8 seconds for local recovery. This is a scheduling target. Late answers are rejected. A realistic slow-fallback test remains open.

```mermaid
flowchart TD
  Ask["models.ask"] --> Role{"Plan with explicit trial scope?"}
  Role -->|No| Normal["Normal role router · local"]
  Role -->|Yes| Check{"Enabled, synthetic, public, consented, fresh and complex?"}
  Check -->|No| Q["Local planner within remaining time"]
  Check -->|Yes| Pool{"Reserve quota and simulated cost"}
  Pool -->|Allowed| Send["Injected transport · tests only"]
  Pool -->|Full| Retry{"Independent capacity or eligible alternate left?"}
  Send -->|429 or circuit open| Retry
  Retry -->|Yes, at most two sends total| Pool
  Retry -->|No| Q
  Send -->|Invalid, timeout or unavailable| Q
  Send -->|Valid| Current{"Policy and time still valid?"}
  Current -->|Yes| Read["planner.read and backend checks"]
  Current -->|Stale| Drop["Discard result"]
  Q -->|Valid in time| Read
  Q -->|Unavailable| Fail["Existing no-plan handling"]
```

**Concrete contract.** [The scope](../../services/api/models.py#L47) wraps the full synthetic turn, including `NeedModel.fetch`. [Plan memory](../../services/api/model_memory.py#L139) already skips persistent recall and learning for `plan` and `dialogue`. No change to `model_memory.py` was needed. Authoritative state belongs in PostgreSQL. The temporary SQLite file contains quota accounting only.

- `ASKED`, `CALL` and `CALLER` form the planner message. Redaction can miss names. Never derive synthetic status from user text. The fixture must revoke its policy when the turn is superseded or staff take control.
- The transport targets `POST https://api.groq.com/openai/v1/chat/completions` with strict JSON schema, no streaming and no redirects. Only an injected test double is exercised. A valid example is `{"about":["parking"]}`. A booking instruction is invalid. Known topics can bypass the model entirely.
- Candidates in the test order are `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`. Ordering comes from the supplied candidate list. There is no enforced preview exclusion or production winner. Check [model status](https://console.groq.com/docs/models) and [reasoning options](https://console.groq.com/docs/reasoning) before a future trial.
- The request reserves serialized prompt and schema bytes plus a framing allowance and the completion cap. Never assume independent pools by model name. Headers tighten remaining capacity. A shared database path is required across workers. Verify [organization limits](https://console.groq.com/settings/limits) including any separate input and output caps. No guaranteed free allowance is assumed.
- `compare_plans` in [test_model_groq.py](../../services/api/test_model_groq.py) feeds three matching English, Hindi and Hinglish prompts to each route. It counts fallback separately and reports planning latency. Mock medians and p95 values do not establish real model quality or audio speed.

## 4. What the results actually show

The latest three Chrome calls completed without a drop on the normal TCP route. These results come from the lab report. A physical microphone and two-way staff audio still need rehearsal.

| Area | Behavior and review points | Source or status |
|---|---|---|
| **Typed journey** | Before the fixes, legacy booked 0 of 3 versions and event booked 1 of 3. Afterwards the event engine booked once in each of those three and the Wednesday variant. These are practice scenarios against the stand-in hospital. | docs/v2s/evidence/DEMO-CALL.md  ·  Before and after the fixes |
| **Browser voice** | Two of the first five runs passed. The next three passed with synthetic speech over LiveKit, interruption, Hindi correction, booking and a staff request. The demo checks only that a transfer status exists. Spoken identity is a separate test. | tests/browser/voice-local.mjs:180-239  ·  DEMO-CALL.md  ·  Live calls |
| **Connection** | Earlier calls rejoined after 85 to 130 seconds. Adding faint room noise to the fake microphone coincided with three stable runs. Silence is the leading hypothesis. The UDP trial is off. Test a real microphone and mute separately. | DEMO-CALL.md  ·  Live calls  /  agent coordination and team update |
| **Timing** | In the latest three runs, sound resumed 3.1 to 5.3 seconds after the correction. Speech stopped 0.67 to 0.90 seconds after interruption. Earlier cooled runs took 6.8 and 7.4 seconds on the opening turn. First sound may include filler. | DEMO-CALL.md  ·  Live calls  /  separate typed delay about 2.5 to 3 seconds |
| **Correction accuracy** | On new synthesized recordings, the Hindi line got date and language right in 30/32 cases. Mixed speech did so in 25/32. Neither set produced a wrong date. Keep the earlier 28-per-line tuning samples separate. Human callers remain untested here. | DEMO-CALL.md  ·  Which correction to say |
| **Offline checks** | Codex recorded 71/71 passing checks. Claude repeated all 71. The 22 adapter and quota tests are a subset. The board also records 46 demo tests and a wider run of 1,132/1,133 with a later fix. No final all-green run is inferred. | docs/v2s/AGENT_COORDINATION.md  ·  Current tasks and Progress |

**What to say on stage.** Describe a local browser voice booking with synthetic input and a request for staff. Disclose any typed identity steps. Demonstrate a transfer only after checking both microphones and AI silence. Confirm that the booked time meets the requested hour.

**Evidence hierarchy.** Use [the live-call and correction sections](evidence/DEMO-CALL.md#live-calls-25-december-event-engine-real-audio-from-chrome) for the Chrome runs. The opening typed-test note and the older open voice item do not describe the later browser tests. The 28 recordings per line used for tuning are excluded from the 32-per-line comparison. The [coordination board](AGENT_COORDINATION.md#progress) records separate regression jobs.

**Rehearsal result versus appointment quality.** The first series used typed identity details. In demo mode, `DEMO_SPOKEN=1` enables the separate spoken phone and birth-date path. Its follow-up result, the full regression and independent review were pending at this update. The current test checks the calendar date and appointment count. It does not check that the booked time satisfies the evening request. Three calls reported no evening availability after earlier runs consumed the slots. Log the offered time, the caller’s explicit acceptance of any relaxation and the booked time separately.

**Test coverage gaps.** The demo asserts an initial date string, a Hindi date, zero bookings before yes, one after yes and a truthy transfer status. It does not automatically verify the parking fee wording, all retained constraints, staff audio or a duplicate confirmation over the live connection. The Hindi date matcher still expects 4 January even if the second date setting changes. The silence probe observes browser warnings. A quiet log alone cannot establish audibility.

## 5. How Claude and Codex split the work

Claude owns the conversation. Codex owns routing. Claude rechecked the model tests. Both kept models.ask compatible. On feature/vocura-2.0-plus-s, 23 files differed from 5b6c27b before this audit. M = modified. New = untracked.

| Area | Behavior and review points | Source or status |
|---|---|---|
| **Claude · dialogue** | Extract visit dates, handle relative corrections and language requests, carry preferences into the planner and answer side questions. EventTurn selects the next conversational step. | M  conversation.py, reception/extract.py, reception/event_desk.py, reception/planner.py |
| **Claude · integration** | Expose desk helpers, detect a final offer, persist the requested language, clear incompatible offers and localize the relative’s record acknowledgement. Legacy callers share several helpers, so regression coverage matters. | M  main.py, hospital_desk.py, hindi_replies.txt |
| **Claude · tests** | Update expected extraction results. Add demo and regression cases for dates, birthdays, relative changes, readback, parking uncertainty, repeat confirmation and recognition variants. | M  test_reception_extract.py    /    New  test_demo_call.py |
| **Browser work** | Chrome demo adds synthesized audio, optional spoken identity, connection logging, low background noise and fixture cleanup. The silence probe compares silence, noise and disabled discontinuous transmission. Confirm ownership with the voice developer. | M  tests/browser/voice-local.mjs    /    New  tests/browser/quiet-line.mjs |
| **Codex · models** | The agreed models.py hook scopes trials. The router adds synthetic policy and tighter attempt controls. providers.py changes documentation only. The adapter, quota ledger and both test modules must travel with this change. | M  models.py, reception/model_router.py, reception/providers.py<br>New  groq_adapter.py, model_quota.py, test_model_groq.py, test_model_quota.py |
| **Shared documentation** | State records the demo exception. The board coordinates ownership, evidence records results, the weekend plan sets priorities and the longer conversation draft remains deferred. Review internal notes before publication. | M  STATE.md    /    New  AGENT_COORDINATION.md, evidence/DEMO-CALL.md,<br>HACKATHON-PLAN.md, CONVERSATION-PLAN.md |

**Paths and ownership.** Code paths are relative to services/api unless prefixed. Documentation paths on this page are relative to docs/v2s. No pending change to model_memory.py, model_gate.py, schema.sql, Compose, the voice service or apps/web was visible at capture.

**How Claude Code and Codex worked together.** Claude owned the desk, language work and demo evidence. Codex owned the provider, quotas, model hook and offline comparison. They agreed on the shared interface through [the board](AGENT_COORDINATION.md#requests). Claude retained the existing `EVENT_DESK.plan` call signature while changing other parts of `main.py`. Codex kept `models.ask` compatible, and Claude independently reran its tests. This describes developer collaboration. Neither coding assistant handles a patient turn.

**Suggested review units.** Review the conversation and its tests together, then the provider code, hook and mock tests together. Review browser diagnostics separately because they can mutate test records. Finally reconcile the planning drafts, internal board and evidence before deciding which documents belong in a shared commit. The paths below were observed locally. A fresh clone of the base commit omits all pending changes.

| Status | File |
|---|---|
| Modified | [`docs/v2s/STATE.md`](../../docs/v2s/STATE.md) |
| Modified | [`services/api/conversation.py`](../../services/api/conversation.py) |
| Modified | [`services/api/hindi_replies.txt`](../../services/api/hindi_replies.txt) |
| Modified | [`services/api/hospital_desk.py`](../../services/api/hospital_desk.py) |
| Modified | [`services/api/main.py`](../../services/api/main.py) |
| Modified | [`services/api/models.py`](../../services/api/models.py) |
| Modified | [`services/api/reception/event_desk.py`](../../services/api/reception/event_desk.py) |
| Modified | [`services/api/reception/extract.py`](../../services/api/reception/extract.py) |
| Modified | [`services/api/reception/model_router.py`](../../services/api/reception/model_router.py) |
| Modified | [`services/api/reception/planner.py`](../../services/api/reception/planner.py) |
| Modified | [`services/api/reception/providers.py`](../../services/api/reception/providers.py) |
| Modified | [`services/api/test_reception_extract.py`](../../services/api/test_reception_extract.py) |
| Modified | [`tests/browser/voice-local.mjs`](../../tests/browser/voice-local.mjs) |
| Untracked | [`docs/v2s/AGENT_COORDINATION.md`](../../docs/v2s/AGENT_COORDINATION.md) |
| Untracked | [`docs/v2s/CONVERSATION-PLAN.md`](../../docs/v2s/CONVERSATION-PLAN.md) |
| Untracked | [`docs/v2s/HACKATHON-PLAN.md`](../../docs/v2s/HACKATHON-PLAN.md) |
| Untracked | [`docs/v2s/evidence/DEMO-CALL.md`](../../docs/v2s/evidence/DEMO-CALL.md) |
| Untracked | [`services/api/groq_adapter.py`](../../services/api/groq_adapter.py) |
| Untracked | [`services/api/model_quota.py`](../../services/api/model_quota.py) |
| Untracked | [`services/api/test_demo_call.py`](../../services/api/test_demo_call.py) |
| Untracked | [`services/api/test_model_groq.py`](../../services/api/test_model_groq.py) |
| Untracked | [`services/api/test_model_quota.py`](../../services/api/test_model_quota.py) |
| Untracked | [`tests/browser/quiet-line.mjs`](../../tests/browser/quiet-line.mjs) |

## 6. What should block a release?

Review the local demo and hosted planning separately. The results support further testing with fictional people. Live hospital use would require a separate review.

| Area | Behavior and review points | Source or status |
|---|---|---|
| **Booking safety** | Conversation owner • verify explicit proxy permission before calling this a complete family journey. Recheck “Yes, 2 January” during phone readback and “haan, pakka karein”. An ambiguous answer must not change the visit or confirm a slot. | Open  /  test independent wording, corrected relationships, birthdays and stale offers |
| **Hospital state** | Both engines hide cancelled slots. Availability excludes every booking row. The database also reserves each clinic and start time even after cancellation. Recheck 4 January evening inventory before each rehearsal. Defer schema repair until after the demo. | Open  /  waitlist.py:50-52  ·  schema.sql:403-406  ·  test cancel, rebook and delayed sync |
| **Harness isolation** | Voice owner • voice-local.mjs allows two bases but held() and release() hard-code V2S containers. Cleanup can cancel every booked visit for the fixture phone. Require one verified stack and match the exact created IDs before reuse. | Static finding  /  tests/browser/voice-local.mjs:7,139,151-178,236-239 |
| **Audio and takeover** | Run three two-device rehearsals beyond 130 seconds. Test quiet and muted real microphones. Verify the requested hour, one booking, staff acceptance, two-way audio, AI silence and clean hang-up. Log any reconnects. | Open  /  an issued room token or a truthy transfer status cannot prove these steps |
| **Groq readiness** | Codex • test separate hosted output and reasoning settings against the local 30-token cap. Verify organization limits, default to shared quotas, keep the preview Qwen candidate optional and simulate a slow local fallback. No approved hosted winner yet. | Blocked  /  real calls require approval, budget enforcement and synthetic input controls |
| **Review and revert** | Prashanth • inspect the exact file set, rerun isolated checks after the lab is free, review remaining failures and approve each commit. To back out, omit the trial and restore legacy for new calls. Rehearse that path separately or use verified footage. | Pending  /  existing calls retain their pinned engine. Never reset patient records. |

**Decision for Monday.** Prioritize a verified local run. Publish measured timings and limitations. No Groq credentials, synthetic test logs, temporary network overrides or patient data belong in the proposed commits.

### Cancelled appointments and rehearsal data

- **Availability defect shared by both engines.** [The slot query](../../services/api/waitlist.py#L50) excludes any matching booking, including cancelled rows. [The composite unique constraint](../../services/api/schema.sql#L404) independently prevents another row using the same clinic and start time. Changing only the query could offer a slot that cannot be booked.
- **Separate synchronization defect.** Front-office cancellation may leave the desk booking active. Reconcile against the original appointment and operation IDs. A delayed cancellation for an old appointment must never release its replacement.
- **Before Monday.** Verify an evening slot on 4 January in both systems before each run. [The browser helper](../../tests/browser/voice-local.mjs#L165) clears a desk start time by call ID and cancels hospital visits by phone. It is a test workaround, not a safe manual reset. Wait for a reviewed, isolated reset that targets only the exact synthetic appointments it created. If none is available, use another confirmed free slot and disclose any change. Never clear a shared schedule.
- **After Monday.** Review a migration that preserves cancelled history while enforcing uniqueness for active reservations. Align availability, booking and recovery rules. Prove that cancel then rebook works on both engines, simultaneous attempts produce one winner, and replaying the old cancellation leaves the new booking intact.

**Safe verification sequence.** This document records a plan. Only the Git inspections were used during documentation. The test command is for a later run. Wait for the lab owner to release the shared lab. Use the isolated lane from the V2S root and check the board for concurrent work.

```powershell
git --no-optional-locks status --porcelain -uall
git --no-optional-locks diff --stat HEAD
git --no-optional-locks diff --check
git --no-optional-locks diff --cached --name-only
wsl.exe -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S --exec bash tests/v2s/try.sh xgroq api test_model_groq test_model_quota test_reception_router test_models test_reception_shadow.IsolationTests
```

The narrow offline suite excludes the database journey and live audio. Coordinate the demo regressions and browser run separately. Inspect new files explicitly because ordinary Git diff omits untracked files. Do not run the browser cleanup against shared data. Never use plain Docker Compose in this workspace.

**What to capture for approval.** Record the reviewed tree, test counts and failures, engine settings, artificial versus human input, media route, exact time window and before/after appointment counts. Check first useful speech separately from first sound. The [weekend plan](HACKATHON-PLAN.md) targets under 3 seconds median to useful speech and 250 ms p95 to stop speech. The reported runs do not demonstrate either target. Record the selected fallback and obtain approval before staging for publication.
