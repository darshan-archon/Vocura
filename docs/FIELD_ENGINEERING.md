# Vocura field engineering report

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

**Local candidate on Darshan’s charan's-branch · 21 December 2026 host clock · synthetic evaluation only**

## 1. Executive summary

**Decision — keep the candidate isolated.** It handles several multi-part directory questions better and exposes delivery failures that a text test cannot see. It is suitable for a supervised engineering demonstration with synthetic data, after a fresh smoke test. It is not approved for an unattended public demo, patient data, or hospital operations. The new unscripted challenge still exposes misrouting and omitted requests.

Evidence under [tests/field_eval](../tests/field_eval/README.md) is from this checkout. “Verified” below means a code inspection, an observed runtime value or a test under the stated conditions. Inferences are labelled. Missing evidence is unknown. The attached master directive and architecture discovery report were available. A separately referenced “Ultimate System Consolidation, Voice Intelligence & Deployment Engineering” document was not located in the searched sources. No findings are attributed to that document.

## 2. Previous architecture and actual starting state

The local checkout at c412497 contained important work outside the commit, including the v22 conversation implementation. The local upstream ref agreed with HEAD. No fetch was performed. Before edits, the developer’s running containers matched the sampled non-test service sources. Docker ran the English/Hindi capable worker, API, web, hospital, database, media server and backup. The development worker used hybrid speech. The API used contextual mode and Qwen2.5 3B. Installed or resident weights for other tags were not evidence of serving the call.

The main failure was divided ownership. A broad clinical rule could win before a safe directory answer. A successfully matched subject could hide an unanswered property. A workflow pause could consume a second question. Family facts could be stored without any relevant acknowledgment. A generated reply, a caption and completed playback had different meanings but were hard to compare. Replaying the initial 14 inputs on v22 produced six staff requests, one urgent. Four were nonurgent, ordinary directory requests. The distinction matters when estimating emergency false positives.

## 3. Changes made

| Problem | Implementation | Evidence and boundary |
|---|---|---|
| General navigation sent to staff | services/api/read_plan.py builds immutable subject/property goals only for complete, bounded queries. contextual.closed_plan resolves these after priority checks | Four specified directory turns changed from four staff requests to four directory answers. Scope is deliberately narrow |
| Inconsistent conversational precedence | contextual.screened_dialogue coordinates post-screen readers. main retains safety, access and operation gates | test_field.py and paired replay. Earlier stage-specific branches remain |
| Incomplete answers and suspended tasks | Explicit unsupported properties, ordered guide reads, separate pause and abandonment, privacy barrier, relationship checks in dialogue_tools | Parking price stays unverified. A separate parking payment-method question remains weak |
| Corrections and family context | reception_memory projection v2 with scoped labels, through-turn marker, goals and facts. Acknowledge unambiguous statements | Older and younger siblings separated. Reverse lookups remain incomplete |
| Variable Hindi output | Comparison-only normalization of local transcript variants, cautious fee interpretation for a narrow voice ambiguity, improved language-switch handling in conversation.py, reviewed bilingual fallbacks | No acoustic model training or general WER claim |
| Sequential work and observability | model_gate bounds waiting, preserves priority for screening. model_memory includes the observed digest. spoken_reply can skip optional framing once the budget is spent | Runtime spans, per-turn provenance, no inference skipped for an unresolved safety decision by the optional style budget |
| Media delivery | services/voice/media_trace.py, worker.py, local_speech.py and services/api/runtime_trace.py correlate bounded room events and server spans. calls.py and staff/Calls.tsx surface delivery, language, workflow and timing | JSON additions, no database schema change. Staff UI compiled, no current interactive browser sign-off |
| Shipping and recovery | Constrained Python dependencies, Docker exclusions, stage runner, conservative profiles, release history, sealed backup and scratch restore, CI checks | Tested with existing offline dependency bases only. Separate release controls below |

No model was added. No hospital write interface was replaced. The older engine, conventional workflow replies and provider adapters remain available. An architecture with only one decision maker has **not** been achieved. Prefixing every old path with another model call would add failure modes without solving the data ownership problem.

## 4. Updated architecture and turn lifecycle

    Browser microphone / typed assist / optional phone adapter
       | WebRTC audio through LiveKit               | HTTP
       v                                           |
    worker → speech boundary → recognition          |
       | warning cues and interruption status      |
       +---------------> FastAPI turn entry <------+
                           |
                      call lock + turn identity + replay
                           |
                   priority safety / staff control
                      |                   |
            handoff state machine       bounded complete read plan?
                      |                  | yes               | no
             desks and optional        approved guide     existing checks +
             external escalation       and directory      screened dialogue
                                                             |
                                           intent / tools / Qwen proposal
                                          /        |                  \
                                 unsupported    validated answer    protected task
                                                                     |
                                                      verified hospital adapter
                           |
         reply + state + provenance committed → worker → TTS → RTC
                           |                        |
                staff transcript ← playback receipts + timings

POST /api/calls admits a call. POST /internal/turn requires service authentication. Text and assist have their own validity checks. main.locked_turn and _locked_turn arbitrate state. A turn ID reused with a different input is rejected. NeedModel can unwind speculative work and release the DB connection before inference. On re-entry the persisted guard and call state are checked. This does not prove that every synchronous dependency releases every connection. The bounded read plan has no patient or slot mutation tool. The caller can explicitly drop a draft without cancelling a real appointment.

## 5. Complete voice pipeline

LiveKit transports audio between the participant and worker. The SDK and Silero VAD track speech boundaries. In the private local configuration, local_speech uses faster-whisper/Whisper Small for English and the configured Indic CPU recognizer for Hindi. Routing, optional auxiliary decoders and hybrid providers depend on configuration. Piper synthesizes local replies. The original hybrid deployment can have different behavior. Neither Sarvam nor external transcription was used for this evaluation. Optional YAMNet acoustic cues feed a separate safety path. An audio event cannot confirm a diagnosis or a successful handoff.

A per-room ring retains at most four recent segment fingerprints and eight pending events. Exact unique matches within the time window attach measurements. Ambiguous and unmatched timings may be absent. No raw PCM or transcript is part of the new runtime receipt. API timing uses a separate monotonic clock. Stage and fixture exports use truncated hashes to match synthetic rooms. They are pseudonymous identifiers and should not be treated as anonymous hospital records.

**Example from receiptsB.jsonl and mediaB.jsonl** — synthetic parking question, release b67b9a76, trace 4147d066d231b3d5de2447c9. VAD duration 1,300 ms, recognition 1,987 ms, estimated end-to-dispatch 1,991 ms, API 1,598 ms, worker request round trip 1,626 ms, first matching synthesized PCM 319 ms, worker dispatch-to-playout 1,956 ms, client end-of-input to audible energy 4,601 ms, completed. These intervals overlap. Adding them together would double-count work. The next document answer took 4,986 ms to first audio, with no matched first PCM time. No independent one-way network latency was measured.

## 6. Conversation intelligence and memory

SQL owns identity and current grants, drafts, offers, appointments, pending screens and handoff state. turns.dialogue carries a bounded conversational projection with source turns and status. It can guide a clarification, never grant access. Family labels such as elder daughter are preferences within a call. They are not patient identifiers. Recent evidence is fetched again for public facts. Interrupted, uncertain and disputed inputs need conservative handling.

A real replay now answers the department, fee and document question with the Orthopaedics doctors, the verified consultation amount and required papers. It does not promise availability. An objection about speaking digits aloud pauses collection and offers typing during the call. When asked to pause and answer a lab question, the assistant reports that lab facilities cannot be verified from the guide. It does not infer them from the existence of a report-status API. Results are in candidate.jsonl and replay.jsonl.

## 7. Qwen usage and inference performance

The isolated runtime used Ollama and qwen2.5:3b, Q4_K_M, observed digest 357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b. Context reported by the host was 4,096 tokens. The stage endpoint was host.docker.internal port 11446. Normal development can use 11434. Compose sets 3B explicitly. Do not infer the running tag from older bare-module defaults. The service probes list available models. The turn spans and dispatch records distinguish calls from declared configuration.

| Responsibility | Owner |
|---|---|
| Immediate warning or explicit request for a human | Backend rules before ordinary generation |
| Ambiguous screening, open intent, proposed topic or public tool selection | Existing Qwen calls via model_gate with time limits and checked structured results |
| Known read-only subjects and protected workflow acts | Backend tools and approved facts |
| Optional explanation or conversational framing | Qwen where eligible, with validation and a controlled fallback. Substantial guide and backend text remains |
| Verification, permissions, state changes, appointment results and handoff state | Backend and hospital only |

For the identical 14-input probe, dispatch entries went from 8 to 2. For the 23-turn regression, 29 to 19. Multiple entries can occur for one input. Timings include caching, changing load and warm-up. They are not a model throughput benchmark. Digest discovery occurs off the critical path at warm-up. A missing or changed digest still needs operational attention. Limit applies per API process. Priority does not preempt an in-flight generation. No independent token rate, first token, validation-only or sustained fairness result is claimed.

## 8. Hospital integration

The linked synthetic hospital is the authority for its patient directory, doctor schedules, slots and appointment state. The API handles eligibility, identity collection and explicit confirmation. hospital_link and hospital_desk remain the integration boundary. Approved guides provide general information, with directory reads using doctor_choice and public_schedule. Personal results, billing and queue data require the relevant verified state. Optional SMS, mail, lab, billing and phone adapters were not pointed at external systems. A public guide answer cannot imply an appointment or a financial promise.

## 9. Safety and staff coordination

Request, availability at desks, staff claim, joining, two-way audio confirmation and resolution are separate. Backup routing and callbacks need an accountable human owner. A muted or interrupted answer does not confirm the caller heard it. An expired grant or changed call can invalidate an old reply. The deterministic warning path precedes normal navigation, with the narrow exception for complete directory queries after priority checks. Clinical qualifiers, unknown clauses, combinations with warnings or private-data requests must not enter that shortcut. Tests include negative plan admissions and a mixed emergency through the actual turn interface. A single successful warning proves little about recall. No clinician, real staff coverage, pager delivery or shift handover was validated here.

## 10. Hardware portability

Run ops/diagnose.py and ops/field_profile.py. The latter prints advisory inputs only. Unknown resources select a light text-first trial. The auto rule for a voice trial looks for at least four visible CPUs, a six GiB Docker allowance and eight GiB available on the host. These are conservative engineering heuristics, not measured requirements. Memory already in use by other containers must be checked separately. Use --profile light or --profile trial to inspect overrides. The first uses two decoder threads and four waiters, the second four threads and sixteen waiters. Both start at one admitted call and one inference slot. Stage explicitly sets one active call and one idle worker. Some individual ONNX thread pools remain fixed. GPU availability is never inferred from a card name. Test actual inference placement and load before changing the budget. Linux and Windows detection paths have fixture coverage. Only this host ran the full stack.

## 11. CPU, RAM, GPU and memory results

**Verified snapshot** in host.json. Windows AMD Ryzen AI 7 350, 8 physical cores, 16 logical processors, ~31.2 GiB visible memory, ~4.8 GiB free at capture, Docker allowance ~15.2 GiB, Radeon 860M reported. Host Ollama 0.40.25 reported 2,168,371,280 bytes resident for 3B, zero bytes in VRAM. The observed path was CPU-based. No statement about unsupported GPUs is implied. The existing developer voice service alone showed ~7.2 GiB allocated in Docker during the evaluation.

Across 40 separate Docker stats samples during part of the series, the stage voice container used 2,161 MiB median and 3,092 MiB maximum observed memory. Its CPU samples were 86.9% median and 239.3% maximum on the Docker scale where 100% is approximately one logical CPU. The sample is not a peak guarantee, a per-call cost, a leak test or a measurement of the host model process. Worker logs included advisory memory warnings and one 146 ms event-loop stall during the smoke test. Investigate preload duplication and synchronous filesystem access before increasing concurrent workers. No sustained three- or five-worker voice test was attempted alongside the developer stack.

## 12. Voice quality

**Verified synthetic media** through the actual LiveKit server, real agent job, local recognizers, turn API and local TTS. Five groups of four unique recordings were each attempted twice per series. No real patient audio, native-speaker panel or telephone carrier was involved. English fixture voices include US English. The “mixed” group is Hindi with English loanwords. The “hi” group changes language mid-call. These are not an independent Indian Hinglish corpus.

| Stage | Attempts | Observed result | Source |
|---|---:|---|---|
| v22 baseline | 1 room, 4 responses | Four original hashes also appear in stage. First audio 4081, 4377, 1988, 3895 ms | original_pcm.jsonl |
| Early candidate | 10 rooms | First greeting assertion failed before four inputs were sent. 36 responses completed across nine rooms. Worker readiness is one possible cause, unconfirmed | rtc.jsonl and delivery.jsonl |
| Inspection | 12 turns | Same clip produced फीस and ठीस. The latter got a generic answer at 9155 ms. A missed language change corrupted the next question. A correctly transcribed fee question also got a doctor-list prompt | observed.jsonl |
| Repair and follow-up | 16 then 12 turns | A further फेस variant still failed on the intermediate attempt. Later three four-turn rooms delivered a fee, the pharmacy location, appropriate parking uncertainty and language switches for their respective prompts | repair.jsonl, final.jsonl |
| Released candidate in isolated stage | 10 rooms, 40 turns | All completed playback, zero recorded hold prefixes. One canteen answer failed on meaning. Nine pairs have private placeholders instead of inspectable words | series.jsonl and series-receipts.jsonl |

On stage, 19/20 pairs produced the same caption text after trimming whitespace. Of the **11 pairs with inspectable stored input**, eight matched exactly and three differed. Hindi appointment and parking spellings changed without changing the response. “Where is the Contine?” triggered an unhelpful generic response after 7,967 ms. The second “Where is the canteen?” got a useful answer after 4,736 ms. Staff redaction replaced 18 other inputs with a phone placeholder while the phone field was active. This protects private data but hides even innocuous spoken questions in that state. The staging ASR arrays are empty by design. Stored words are a partial diagnostic, not raw STT. No WER or semantic accuracy percentage follows from these numbers.

Changing leading sample alignment for ten Hindi inputs across eight offsets in ctc.jsonl produced seven फेस versus one फीस for the same underlying fee recording. That experiment changes the feature alignment, so it is separate from RTC repeats. The repair explicitly qualifies a possible fee when the pair is uncertain. It does not correct arbitrary acoustic errors or normalize negations.

**Interruption** — one independent real RTC run started the next utterance 194 ms after first audio. The ordered receipts in final-delivery.jsonl for 778af476deda7461 are completed, interrupted, completed. The client captured a fragment of the old document answer followed by the parking answer. The 194 ms measures when input restarted, not time to stop audio. No zero-leakage or interruption reliability rate is claimed.

## 13. Latency and concurrency

End of queued input to first non-silent agent frame. Nearest-rank percentiles. Early and final stacks used different configuration, warming, order and concurrent application activity. The initial series had a missing room. **These are observations, not a causal speedup estimate.**

| Cohort | n | Median ms | p90 | p95 | Worst |
|---|---:|---:|---:|---:|---:|
| Early candidate audio | 36 | 3277 | 6791 | 7473 | 8380 |
| Stage audio | 40 | 2315.5 | 4200 | 4736 | 7967 |
| Stage local recognition | 40 | 681.5 | 2360 | 2784 | 2935 |
| Stage endpoint estimate | 40 | 689.5 | 2369 | 2793 | 2944 |
| Stage server turn | 40 | 33.5 | 94 | 1773 | 5287 |
| Stage worker HTTP round trip | 40 | 53.5 | 140 | 1812 | 5309 |
| Stage dispatch to playout start | 40 | 319 | 989 | 2141 | 5451 |
| Matched TTS first PCM | 17 | 303 | — | — | 638 |
| Inference spans | 5 | 1683 | — | — | 4413 |
| Public guide reads | 12 | 4.5 | — | — | 10 |

Five queue spans measured zero ms at available resolution. The traces identify 24 guide, 13 backend, two directory and one model-with-tools replies. The observed timing largely represents controlled answers. It does not establish open-ended Qwen latency. The provisional 2.5 s median and 5 s p95 targets were met on the combined stage sample only. Two answers exceeded five seconds. Repeat x median was 2,200 ms and y was 2,813.5 ms. A separate test fixture sharing the inference server and a legacy test suite ran during portions of the later workload. This was not randomized. English appointment and English directory groups still took 3,060.5 and 3,949.5 ms median respectively, compared with 1,823 ms for the Hindi booking group, 1,517 ms for loanwords and 2,275.5 ms for language switching. Eight turns per group with different questions are too few for a language ranking.

**Separate warm API bursts** in burst.jsonl. No HTTP error rows. The sample count includes follow-ups. A staff request ends that synthetic call.

| Concurrent sessions | Turns | Median ms | Maximum ms |
|---:|---:|---:|---:|
| 1 | 2 | 2344.5 | 2779 |
| 2 | 4 | 1063.5 | 1945 |
| 3 | 6 | 574.5 | 1770 |
| 5 | 9 | 150 | 5134 |

Repeated warm questions dominate later bursts. The five-way urgent turn requested staff in 150 ms. The motorbike question still took 5,134 ms. This is not sustained voice capacity. Required next gate is a dedicated machine with one, two, three and five simultaneous rooms, sustained arrival and disconnect churn, queue age, exact dropped audio, end-to-end warning playback and memory after all calls drain. Stop increasing load on any missed warning, duplicate operation, prolonged queue or exhausted reserve.

## 14. Database integrity

No schema migration was introduced. Additional fields live in existing turns.dialogue JSON. The linked synthetic journeys exercised registration, phone and identity collection, doctor or slot selection and confirmation through the API. In **both** linked.jsonl and linked-final.jsonl there were three ten-turn journeys, English, Hindi and mixed. Each started with zero matching patients and bookings. Each ended with exactly one distinct patient and one booked voice-reception appointment queried from the hospital database by tests/context_eval/booking_check.py. The second batch used a fresh fixture. They are scripted API runs, not six independent voice calls. These checks do not prove correct scheduling across all doctors, simultaneous conflicting confirmations or recovery from all remote write timeouts.

The new faults.py drove the real HTTP handler inside its own process. Two conditions used a closed local port and an intentionally slow loopback endpoint with a one-second model timeout. Four inputs per condition were submitted twice with the same turn IDs. The open question generated a staff request in 145 and 1154 ms. The pharmacy read remained usable. The emergency requested urgent assistance in 58 and 37 ms, the explicit human request in 74 and 53 ms. Every case stored one turn, at most one handoff and zero bookings. Evidence is in refused-final.jsonl and slow-final.jsonl. The first test incorrectly required identical speech for every replay. Code inspection showed that voice_controls intentionally silences an already-paused non-urgent reply. The corrected test checks the stored answer and requires that exact suppression condition, retaining urgent replies. The server was not disconnected from the network and no actual provider was called.

## 15. Deployment architecture

Compose remains the local development route. ops/stage.py supplies an isolated environment and distinct project with a named database volume, encrypted backup volume, separate service credentials, static release tags, hashed manifests, private Ollama, protected staff login and local-only STT. Web, API and hospital use unprivileged stage users. The browser and hospital bind to loopback ports 25173 and 28100. Signaling uses loopback 27880, RTC TCP 27881 and UDP 27882 bind to the chosen private adapter. Restrict that interface by firewall. The API is reachable through the web proxy. Internal service and media connections remain trusted local development traffic. The worker shares the LiveKit network namespace.

A real installation needs a supervised reverse proxy with a trusted TLS certificate and secure cookies, HTTPS for the app and WSS for signaling. Forward only intended routes, enforce origin policy, rate limits, WebSocket upgrades and private service authentication. Keep internal endpoints, DB, Ollama, Docker and admin surfaces off the public edge. Plan routable ICE candidates, certificates, UDP/TCP firewall rules and TURN where clients cannot reach direct media. Test from another network before exposing a site. The provided stage uses Vite preview and private media addresses. It is not a public server or a tested production topology.

## 16. Development and staging evidence

The developer stack was inspected, not rebuilt. The isolated fixture used transient PostgreSQL, a linked synthetic hospital and a private Ollama process. Early stage attempts exposed CRLF handling in the secret file and an unprivileged Vite configuration-cache write. The runner now writes LF and uses the native config loader. The working stage started all seven long-running services plus the one-shot DB setup. Probes verified API health directly and via the web proxy, hospital health, LiveKit signaling, model digest discovery, worker health and backup freshness. A synthetic media call verified more than the health endpoints. Stage was stopped without removing its volumes. The pre-existing seven developer services remained running. This candidate is **not** served at the normal localhost address.

Verified releases and image identities are in deploy.json. A = 5073a0e025bb1daa59f31bffb99ba97ed86055573c5e09beeded882fdfee079d. B = b67b9a76e9216bda66912ee68d947c9e6c2cfcbbd010f9ec69f1ebd1bf18940f. B reported API source 0e1c3febe892a8fbfeae12fe0e5bc456f99d5e7314959a363d8f5da1b6202988. The deployed worker fingerprint was 5fbdc0d755827e85. A release includes more than a Git SHA. The source tree was dirty throughout.

## 17. CI and controlled delivery

.github/workflows/field-checks.yml defines read-only hosted pull-request and manual checks. It prepares synthetic fixtures, validates the stage configuration, parses backup shell syntax, summarizes evidence, runs profile tests, builds four images, checks installed Python requirements, and runs both API engines, the hospital suite and offline voice tests. CI does not receive hospital secrets or automatically promote an image. Manual deployment is a separate gated operation via ops/stage.py. A stage release checks config and schema compatibility, local service and infrastructure image IDs, and probes before appending successful history.

The workflow YAML parsed locally and its local test components ran. GitHub Actions, an external package fetch, package vulnerability scans, signed registry promotion, reproducible clean builds and automated production CD have not been verified. Offline builds used existing trusted local dependencies and --network=none. They are not clean images. Runtime constraints record Linux Python versions and do not pin every wheel or image digest. Resolve registry provenance, architecture support and all model licenses before distribution.

## 18. Backup and restore evidence

services/db/sealed.sh creates a pair of PostgreSQL custom-format dumps streamed through GPG symmetric encryption with AES256. It uses a private mounted passphrase, restrictive file permissions, scratch memory and an integrity manifest. The separate stage backup service uses a bounded volume rotation policy. The development backup mechanism is unchanged. A separate synthetic drill rejected the wrong key. After the B smoke test a new snapshot was taken. Both archives were decrypted into scratch storage, restored to newly created verification databases, and passed their respective orphan checks for handoffs to calls and appointments to patients and slots. The verification databases were then removed. This was not an overwrite of live records.

App rollback A → B → A → B preserved the two original call receipts exactly. Compare receiptsB.jsonl, rollback-data.jsonl and rollforward-data.jsonl. This is evidence for a schema-compatible application rollback, not a full-site disaster recovery. Dumps are sequential and not globally atomic. No offline key recovery, immutable off-site copies, recovery objectives, independent signature verification or real data reconciliation were tested. The synthetic key lives on the same host. Protect it separately and use managed key custody before any real deployment. Keep retention and legal holds subject to hospital approval.

## 19. Security and privacy

**Inspected boundaries.** Internal routes retain service-token checks, staff routes use staff authentication, and sensitive access stays behind hospital verification. The model has no SQL or arbitrary network executor. Tests cover rejected extra receipt fields, collisions with safety clauses and replay. The synthetic recovery fixture intentionally has relaxed staff access. Stage enforces login. Do not reuse development settings or empty passwords. External voice keys, pager and outbound email were not supplied to the isolated test services.

**Remaining risks.** Redacted dialogue and staff history still carry sensitive information. The new diagnostics exclude patient values, but that makes no guarantee about prior application logs, third-party SDK identifiers, backups or exports. Restrict staff access, rotate any credentials previously shared in chat, keep secrets out of build contexts and control host access to private files and the Docker socket. Review the effective Windows ACL as well as Unix file modes. Do not paste compose config or inspect output with environment values. Enable external audio only after explicit approval of processor contracts, retention, caller disclosure, consent handling, residency, billing limits, emergency continuity and model or dataset licenses. No statutory, clinical or independent security approval is claimed.

## 20. Test comparison

| Evaluation | Before | After | Evidence and limits |
|---|---|---|---|
| API contextual | 753 passed | 768 passed in 226.712 s | checks.json. Counts include added tests. Intermediate 762 run had an empty-transcript error and a repeated-details regression. Both fixed before full retests |
| API legacy | No separate pre-edit baseline captured | 768 passed in 311.781 s | Same underlying suite in another mode. Do not sum the two as unique tests |
| Hospital | 38 passed | 38 passed in 38.940 s | New disposable runner and database, unchanged hospital business logic |
| Voice | 145 passed | 147 passed in 6.736 s | Intermediate Piper mock failed on missing optional telemetry. Corrected and reran offline |
| Profile and web | No paired baseline | Two profile tests passed. TypeScript and Vite production build passed | Existing large chunk warning, no interactive browser coverage in this pass |
| v22 → candidate | Six handoffs in 14 turns, including one urgent | Two in 14, one urgent and one clinical advice request | baseline.jsonl and candidate.jsonl. Four routine cases resolved. Server-side median 38 → 24 ms. Different run order and cache temperature |
| First holdout → regression | Three handoffs in 23 turns, median 1056 ms, p95 4549 ms | Two in 23, median 743 ms, p95 4579 ms | unseen.jsonl → replay.jsonl. The tail did not improve. Responses were reviewed by this coding agent |
| Final, newly written challenge | No prior run | 18 turns, two intended handoffs, one urgent, median 1114.5 ms, worst 5853 ms | fresh.jsonl. These prompts were kept separate from development. A lower escalation count would not imply conversation success |
| Delivery and recovery | No prior comparable release drill | Two restored databases, one rollback and roll-forward, verified two retained receipts | deploy.json and receipt snapshots. Synthetic local environment only |

The earlier eight requested cases are preserved in audit.jsonl. The transcript examples include dermatology guidance, a document interruption, an unclear family concern, dual fee and doctor information, an uncertain first visit, a specialist detour, natural specialist wording and dropping a draft to ask about arrival. No automatic eight-of-eight grade is inferred from HTTP success.

**Fresh challenge review.** The following rubric assesses the visible response in context. A useful answer or appropriate handoff must address the stated request. Partial means some helpful information but at least one missed request or material qualification. Miss means no useful progress on the main request. This is one engineering review of scripted synthetic prompts, not a clinical or independent language score.

| Turns, one-based | Assessment | Reason |
|---|---|---|
| 1, 2, 5, 8, 9, 10, 17, 18 | Useful | Arrival directions, timing, anonymous enquiry, opening hours relevant to breakfast, two named family preferences, human and urgent requests |
| 6, 12, 14 | Partial | Handled referral uncertainty without the food question, gave only general privacy guidance in English, or omitted the fee from a mixed request |
| 3, 4, 7, 11, 13, 15, 16 | Miss | Missed a reschedule paraphrase and a privacy pause, supplied unrelated billing facts for parking, failed reverse family recall, missed a Hindi pharmacy question, missed the forgotten reports, or asked for a phone number on a directory-only request |

The fresh set therefore had **8 useful, 3 partial and 7 misses** by this stated rubric. The breakfast answer gives opening hours only. It does not establish a menu or a breakfast service. The parking answer did not explicitly claim that parking accepts UPI, but listing the billing counter's methods could mislead a caller. Never present this as generalized conversational accuracy. The test driver uses defined inputs and can end a synthetic session after a staff request. None of the scripted text conversations is a spontaneous human conversation.

## 21. Remaining limitations and release gates

- **Dialogue.** Replace broad workflow interception only after a stronger shared semantic representation is validated. A subject match still can mask an unanswered attribute. Improve subject-to-property binding, inverse preference lookup, multiple goals and recovery across a privacy pause. Constrain optional composition to independently supported facts. Keep the fresh challenge as evidence, and use a different blind set for the next decision.
- **Language and voice.** Phone-stage redaction obscures non-private questions. Preserve privacy while adding consented, ephemeral alignment in a controlled speech lab. Evaluate held-out Indian English, Hindi and code-switching speakers, quiet first, then noise, real overlap, silence, packet loss and telephony. Validate natural interruptions and stale audio on browsers. A single barge-in and four-turn rooms do not prove a complete spoken booking. No revised WER, real human rating or guarantee about a missed emergency.
- **Reliability.** Model failure isolation worked in the tested situations. No full-room provider quota, complete STT outage, TTS crash, device switch, carrier hang-up, multi-worker queue soak, stale browser session, shift handover or network-partition exercise on this build. No independent TTFT or per-token benchmark, automatic GPU placement or cross-host performance proof.
- **Clinical operation.** Review warnings, acoustic cues, escalation wording, transfer/connection evidence, alternate coverage, callback authorization and lost-caller rules with hospital staff. There is no validated clinical incident policy or measured production response guarantee.
- **Deployment.** Fresh internet installation, all runtime and model provenance, non-Windows media, production authentication, endpoint hardening, hosted CI, backup key recovery, disaster failover, operational alerting and TLS remain open. A public launch is blocked.

## 22. Deployment decisions still required

| Decision owner | Required decision | Why |
|---|---|---|
| Hospital operations and clinical safety | Triage language, staffed shifts, timeout, backup roster, explicit transfer confirmation, dropped callers | Defines safety responsibilities and staffing cost |
| Hospital IT and record owner | Synthetic versus live endpoint, integration identity, allowed reads and writes, deduplication, patient lookup, audit and reconciliation | Prevents irreversible duplicates and unauthorized record access |
| Privacy and legal | Audio processors, licensing, consent, retention, deletion, residency, key custody and incident reporting | Changes data exposure and compliance obligations |
| Infrastructure and network | Dedicated local or distributed hosts, budget, DNS, TLS, TURN, telephony, capacity and failover | Sets latency, call limits and recurring cost |
| Product owner | Languages, acceptable failure rate, supervised pilot scope and human acceptance | Quantifies usability beyond scripted examples |
| Engineering and security | Independent review, tested upgrade path, release signing, secrets vault, monitoring and recovery objectives | Required before any promotion. No tenant separation claim |

## 23. Run commands and operational guide

Use the complete **working tree**. A clone of c412497 lacks local source. The commands below assume project root. Follow [the fixture guide](../tests/field_eval/README.md) for exact replay, audio, failure and resource commands. PowerShell 7 is used for the test scripts. Have a recent Compose with !override support, git, a supported Python environment, Docker Linux containers and approved local model files. Production data must never enter these fixtures.

### Clean installation procedure for a new disposable host

These network-dependent steps document preparation. They were not executed against external registries during this run. Review distribution rights and downloaded file digests first. The tested runtime already had the approved weights and dependency images.

    python -B ops/diagnose.py
    python -B ops/field_profile.py
    ollama list
    docker pull postgres:16
    docker pull livekit/livekit-server:v1.13.11
    docker build -t vocura-api services/api
    docker build -t vocura-hospital services/hospital
    docker build -t vocura-voice services/voice
    docker build -t vocura-web apps/web
    python -B services/voice/prepare_models.py --output .runtime/speech-models --with-events --with-indic

If the approved 3B model is missing, obtain it through the approved model distribution route and verify the expected tag and digest before testing. On the tested Windows host, tests/context_eval/start.ps1 runs a private Ollama on 11446 using existing weights. Linux requires a private host endpoint reachable from the Docker bridge. Do not expose an unauthenticated model port to the LAN. Supply --port 11434 only when that is the intended test daemon. Ensure the chosen live media IP belongs to the host. Do not assume 127.0.0.1 can carry cross-device media.

For a **new isolated development project only**, use Configure.ps1 with local speech or fill a private .env from .env.example with distinct random values. Confirm every placeholder has been replaced and only local integration destinations are configured. Check ports first. Never run the development up command in the original checkout while protecting the existing service.

    docker compose -p vocura-development config --quiet
    docker compose -p vocura-development up -d --build --wait web voice

### Environment and safeguards

- Database variables POSTGRES_PASSWORD, VOCURA_DB_PASSWORD and HOSPITAL_DB_PASSWORD are different secrets. Set HOSPITAL_API_URL to the private adapter and protect HOSPITAL_API_KEY. Persist SERVICE_TOKEN and RESUME_KEY. Changing them can invalidate outstanding codes or replay keys.
- Set named RECEPTION_LOGIN and SUPERVISOR_LOGIN and their independent passwords. Do not allow passwordless access on stage. STT_PROVIDER=local, LOCAL_HINDI_MODEL=indic, VOCURA_FREE_STT_SECONDS=0, SPEECH_MODELS_DIR and VOCURA_AUDIO_CHECKS control this local trial. Do not enter external API keys.
- Use VOCURA_MODEL=qwen2.5:3b, empty VOCURA_DIALOGUE_MODEL and VOCURA_CONVERSATION_ENGINE=contextual. Set OLLAMA_URL to an approved private endpoint. Control MODEL_CONCURRENCY, MODEL_QUEUE_LIMIT, MODEL_WAIT_SECONDS, MODEL_TIMEOUT_SECONDS and MODEL_TURN_SECONDS separately. Stage sets MODEL_KEEP_ALIVE to ten minutes. OLLAMA_CONTEXT_LENGTH, OLLAMA_NUM_PARALLEL and OLLAMA_MAX_LOADED_MODELS belong to the model server.
- MAX_ACTIVE_CALLS, VOCURA_VOICE_IDLE and VOCURA_DECODER_THREADS affect different resources. Compose development defaults may differ from the example. The idle process count is not a safe capacity estimate. LIVEKIT_API_KEY, LIVEKIT_API_SECRET, VOCURA_MEDIA_IP and PUBLIC_LIVEKIT_URL govern media. Backup retention is controlled by BACKUP_KEEP and BACKUP_EVERY_HOURS. Size scratch for decrypted archives on the test host. Do not put secrets in shell history.

### Local stage release

Use init only once on an empty isolated stage. Keep the media address in the operator's shell. Never regenerate stage credentials over a database volume. This runner reads its own stage.env, not the developer .env. For a fresh build omit --cached. The offline path requires the four existing compatible vocura-* base images. On PowerShell set the release ID from the final line and check the exit code.

    python -B ops/stage.py init --ip $env:VOCURA_MEDIA_IP --port 11446
    python -B ops/stage.py check
    $build = python -B ops/stage.py build --cached
    if ($LASTEXITCODE) { throw 'Build failed' }
    $release = $build | Select-Object -Last 1
    python -B ops/stage.py up --release $release
    python -B ops/stage.py probe --release $release
    Get-Content -Raw tests/field_eval/stage_media.py | docker exec -i vocura-field-stage-voice-1 python -B -
    docker exec vocura-field-stage-backup-1 bash /setup/sealed.sh once
    python -B ops/stage.py restore-test --release $release

Use the stage web address http://127.0.0.1:25173 only after a successful probe. Review DB, volume and image ownership before starting a new run. Repeated builds may reuse an existing manifest. Never treat the tag alone as proof that the dependency image is current.

### Tests

    pwsh -NoProfile -File tests/context_eval/suite.ps1 contextual
    pwsh -NoProfile -File tests/context_eval/suite.ps1 legacy
    pwsh -NoProfile -File ops/hospital-tests.ps1
    docker run --rm --network none --pull never -v "$PWD/services/voice:/app:ro" vocura-voice python -B -m unittest discover
    python -B -m unittest discover -s ops -p test_profile.py
    python -B tests/field_eval/summarize.py

For the web check use npm ci and npm run build inside apps/web on a clean build host. The present check used local dependencies and a separate output directory. The stage build also compiled the app.

## 24. Rollback and incident commands

Drain test rooms, check encrypted snapshot health, confirm the prior manifest is present, and verify its source, config, schema, secrets and image IDs. Keep local model service and speech artifacts available. For the exact compatible pair tested here use the full A and B IDs above.

    $prior = '5073a0e025bb1daa59f31bffb99ba97ed86055573c5e09beeded882fdfee079d'
    $next = 'b67b9a76e9216bda66912ee68d947c9e6c2cfcbbd010f9ec69f1ebd1bf18940f'
    python -B ops/stage.py rollback --release $prior
    python -B ops/stage.py probe --release $prior
    python -B ops/stage.py up --release $next
    python -B ops/stage.py restore-test --release $next
    python -B ops/stage.py down --release $next

No volume deletion, Git checkout or live DB replacement is involved. A config or schema mismatch stops automatic activation. Failed health checks may leave a partially activated stack. Inspect state and explicitly select a compatible known-good artifact. Never roll back a schema without a separate reviewed data recovery plan.

**Runbooks**

1. Urgent call waiting or lost audio — alert the accountable operator, verify who owns the call, confirm two-way audio, use approved backup or callback procedures. Stop automated intake if staffed coverage cannot be established. Preserve the minimum trace and timestamps. Never clear the emergency just because a new transcript sounds reassuring.
2. Model slow or unreachable — check service-authenticated /internal/metrics for queue, breaker and connection pressure. Check observed digest and host memory. Keep the deterministic safety screen and staff route. Reduce admission before adding workers. Use faults.py only in a disposable fixture.
3. Silence or repeat — correlate worker, turn and release. Compare VAD, local STT, redacted said, topic, server result, suppression and playback. Check browser microphone, audio output permissions, signaling URL, ICE and worker readiness. Offer typing or staff help. Avoid collecting private recordings to debug.
4. Booking status unknown — stop retries that could create another mutation. Look up the operation and authoritative hospital status, reconcile with staff, and record the result before promising a visit.
5. Failed backup or compromised credential — stop promotion, isolate affected routes, protect audit evidence, rotate with the responsible owner, and test recovery in a separate database. A checksum alone cannot prove recovery.
6. Load incident — measure queue age, failed calls, handoff delay, DB usage and memory before and after draining. Prioritize human coverage and reduce admission. Resume only after probe, a synthetic voice call and a staff connection check.

## 25. Git state and file inventory

Darshan repository, charan's-branch, c412497. The original branch had 19 tracked modifications, 206 untracked entries and no staged changes. Local history agreed with the stored upstream branch ref and was 67 commits ahead of the local origin/main reference. No network refresh is implied. A local recovery snapshot and SHA-256 inventory were made before edits. Some ignored, generated, binary and sensitive files were intentionally excluded from the content archive. The baseline inventory covers 770 paths. Use the [change inventory](FIELD_CHANGES.md) to distinguish this work from pre-existing dirty files. No commit, push, branch change, main update, volume removal, external deployment or live service update was performed.

---

### Initial local engineering record

Candidate changes cover services/api (turn decision, retrieval, memory and operational traces),
services/voice (timing and resource configuration), staff call details, tests/field_eval,
deployment tooling, CI and documentation. No change to hospital write contracts or data ownership.

Design before editing the runtime
1. Keep call lock, turn digest, service authentication, priority warning checks and replay in main.
2. Distinguish complete public read plans from open speech. Route these through one evidence resolver.
   Keep the existing independent screen on open speech. A rejected plan has no write capability.
   Preserve desk_dialogue for objections and confirmation, hospital_desk for verified mutations and
   spoken_reply for validated composition. Deprecate duplicate decisions only where coverage overlaps.
3. Extend turns.dialogue, keeping reception_memory as the sole persistent conversational projection.
   SQL owns verification, consent, drafts, handoff and operations. Worker observations are delivery only.
4. Retain original release and old evidence. Run with synthetic data, no external speech or pager.
   Use existing per-process admission, expose queue and service time separately, and restrict diagnostics.
