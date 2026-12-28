# Vocura 3.0 · How a call actually works

Combined checkout · local demo · 26 December 2026 UTC. This describes the inspected Docker configuration and working tree. Nivara is the synthetic hospital. The public phone network and a real hospital integration have not been established.

## System map

```text
Patient browser (apps/web/patient)                     Staff browser (apps/web/staff)
    |  create call, text, transfer, end                   |  authenticated HTTP
    |                                                    |  accept / resolve
    |  microphone & playback via WebRTC                   |  listen / take over
    +-----------------> LiveKit room <--------------------+
                             |
                    Python voice worker per call
                   Silero VAD   YAMNet audio cues
                             |          |
                 Sarvam streaming STT   +--> audio-check endpoint
                             |                         |
              owner epoch + transcript + prior playback|
                             v                         v
Patient text ------> FastAPI dispatcher / locked call / versioned decision
                             |
                 hard warnings + across-turn checks --+--> staff handoff
                             |                         |       |
                  local Qwen screens when needed       |   staff desk
                             |                         |
           +-----------------+-----------------+       |
           |                                   |       |
    approved public information         protected workflows
    and process explanations            verification, offer, consent
           |                                   |
    selective Groq or local              operation journal + hospital API
    response with validation                   |
           |                            hospital records and slots
           +-----------------+-----------------+
                             |
                  persisted turn + delivery controls
                     |                   |
                 typed reply       Sarvam TTS => LiveKit => patient
                                          |
                                receipt or interruption
```

Arrows describe allowed routes. A caller asking about parking does not need a patient lookup. A caller reporting an emergency does not need to wait for Groq to compose an answer. The worker does not have authority to book a visit.

## Processes and boundaries

| Runtime | Responsibility | Relevant code |
|---|---|---|
| Web at localhost:5173 | Patient call UI, captions, typing, call controls and staff desk. Browser has its own room token and call secret. Staff actions use separate authorization. | apps/web/patient/Assistance.tsx, apps/web/staff/HandoffCard.tsx |
| LiveKit | Authenticated room, audio tracks and participant events. WebRTC transports audio. LiveKit is separate from speech recognition. | compose.yaml, services/voice/room_roles.py |
| Voice | LiveKit agent, speech segmentation, recognition, language selection, barge-in, handback, audio checks, speech output and receipts. Five idle job processes configured. This is not a guarantee of five responsive calls. | services/voice/worker.py, outcome.py, media_trace.py |
| API | Patient and staff HTTP endpoints, conversation state, permission checks, routing, recovery and event records. | services/api/main.py and control/ |
| Hospital | Demo hospital service owns connected patient and appointment records. Vocura syncs catalogue, slots and changes. | services/hospital, services/api/hospital_link.py |
| PostgreSQL 16 | Separate app and hospital data in the Compose database service. Local backup job configured. No restore drill in this pass. | compose.yaml, services/api/schema.sql, services/db/backup.sh |
| Ollama on host | Local Qwen2.5 3B at http://host.docker.internal:11434. No 7B or 9B in this active path. | services/api/model_gate.py |
| External services | Sarvam receives speech for cloud recognition and response text for synthesis. Groq receives eligible, restricted semantic projections. Separate network and quota failures are possible. | services/voice/cloud_speech.py, services/api/restricted_groq.py |

## 1. Opening, speaking and interrupting

1. POST /api/calls creates a call or queues it. An admitted browser gets a room token, address and a separate secret used for call actions. The worker claims an owner epoch at /internal/calls/{call}/owner. A replacement owner invalidates the previous worker's authority.
2. LiveKit delivers microphone frames. Silero detects periods of speech. In the active Sarvam mode, Saaras v4 runs with code mixing, fast streaming and Hindi as the base recognition language. The listener can change hints for name collection. This differs from selecting the assistant's reply language. There is no reliable detector of every language.
3. YAMNet is enabled for acoustic checks. Sounds can trigger a separate API check-in or review path. Sounds do not establish a diagnosis. Unavailable audio checks cannot be treated as a clean bill of health.
4. Final transcript fragments can be joined. The pause policy in pauses.py distinguishes a complete answer, an unfinished thought and a partial number. A complete short answer normally waits 0.6 seconds, an incomplete thought 1.7 and a partial number 2.2. The streaming provider has its own detection settings. These waits may overlap, so adding every configured timeout would misstate latency.
5. On eligible speech the worker may send /internal/think before the turn ends. This is speculative work. Public provider candidates are excluded. Rehearsal uses rollback and restricted hospital reads. The final turn still has to pass the authoritative checks.
6. POST /internal/turn includes a new turn ID, owner epoch, transcript and available playback or interruption details. Typed input follows /api/calls/{call}/text. Both share server turn processing. They do not have identical model eligibility. In particular, the hosted workflow projection excludes typed, interrupted and late turns.

## 2. Conversation, memory and model selection

- main.py routes through dispatch_turn, process_turn, run_turn, turn_once and the locked transaction. A digest distinguishes a retry from reuse of the same turn ID with different input. call_control and control_events track state and proposal revisions. The number of earlier turns is a separate version.
- control/decision.py resolves a typed action, origin, workflow stage, references, pending offer, ambiguities, requested tool and optional public brief. Eligibility can narrow at later checks. Several legacy handlers still determine wording, and Qwen or Groq does not own every response.
- reception_memory.py tracks topics, who the request concerns, preferences, corrections and unfinished goals. The latest verified records and active proposal override conversational recollection. dialogue_state records decisions and support moves. A played response, an interrupted one and a suppressed one have different implications.
- Safety rules examine immediate warnings and indications spread over turns. Qwen performs additional interpretation for free speech, with a second danger check and residual clause review where required. A missing or conflicted screen can send the call to human review. A fully parsed process question can now avoid redundant model work after the hard and cross-turn checks. Unexpected words disqualify the new grammar. The shortcut cannot confirm a field, choose a patient or authorize a write.
- Local model work has two concurrent places, a queue limit of 16, 8-second request timeout and a 14-second model-turn budget in the inspected configuration. These are limits, not expected response times. model_memory keys classifications by purpose, model and normalized content with prompt and evidence information where applicable. In-flight sharing and reusable decision evidence are different from replaying someone else's spoken reply.
- Hosted mode uses Groq openai/gpt-oss-20b selectively. public_dialogue.py projects public topics, location, hours or policies onto verified spans. workflow_dialogue.py can represent a question about the purpose of verification, privacy, typing or pausing. During verification the prompt uses the check category, previous help and ordered cues or approved phrase pairs. It does not give Groq a hospital database connection. It is not a general-purpose chat session with the full transcript.
- public_route.py verifies the call, channel, stage, revision, previous playback and dispatch identity. The provider checks the budget and validates structured output, exact facts, permitted relations and language. A rejected answer, a timeout or HTTP 429 can lead to approved local wording instead. Some non-hosted turns use Qwen. A Groq failure does not always trigger another LLM call. Configured limits include two in-flight calls, eight requests per minute and a 32-request budget limit, plus cost reservations. Upstream rate limits are independent.

## 3. Hospital operations and escalation

- A request for an appointment can collect date and department preferences and detour into hospital information. A directory listing is checked against actual clinics. Identity prompts and sensitive operations remain in hospital_desk and related controllers. An active offer is not a booking. A changed time, an interruption, an expired offer or an unplayed prompt can invalidate confirmation.
- Long inference runs outside the database lock. A deferred turn rechecks state on return. pending_screens protects unresolved risk. control/gate.py checks actor, readback, offer revision, expiry and approval. open_writes tracks operations. hospital_link uses operation keys and lookup after uncertain responses. A successful HTTP response alone does not prove an appointment.
- Relevant tables include calls, turns, hospital_sessions, call_control, control_events, call_events, handoffs, pending_screens, open_writes, knowledge_sections, answer_sources, public_dispatches, groq_attempts and groq_control. Transcripts and metadata can be sensitive even without an audio recording. Restrict exports and backups. This report is not a retention or regulatory certification.
- A staff request, an urgent marker, delivery to the desk, acceptance and actual audio connection are distinct. /api/staff/handoffs/{call}/accept, /communication and /resolve govern staff activity. A caller correction may withdraw an unclaimed, voluntary transfer only if the verification and pending-screen checks permit it. A reassurance alone cannot clear a safety review. The worker suppresses stale assistant audio during staff takeover.
- Voice output uses Bulbul v4 Flash with v3 and a recorded fallback. The emergency or screen-reading recording is not a synthesis of the full failed reply. The cloud STT adapter has multiple configured listener options when keys exist. This does not imply transparent Whisper takeover. Local and hybrid modes separately provide Whisper Small, IndicConformer, an optional mixed-language decoder and Piper. A local speech benchmark cannot establish Sarvam performance.
- /internal/calls/{call}/playback records delivery phases. Unknown outcomes are reconciled through /internal/calls/{call}/outcome. POST /api/calls/{call}/end closes using the caller secret. The browser may receive a final recap. Ending a call is separate from resolving a pending staff review.

## 4. Verification boundaries

Use /api/health and /api/staff/runtime for current health and configuration. Neither proves available Groq credits, recognizer quality or audible staff media. The paired API benchmark excludes audio. The offline speech test excludes the API. The LiveKit replay uses two audio peers, synthesized speech, a local recognizer and the real API turn entry in a disposable environment. It does not exercise the complete deployed worker or establish real patient readiness.
