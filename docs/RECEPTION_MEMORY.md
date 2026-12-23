# Conversation, memory and spoken delivery

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Development review against fbcc32b on Darshan's charan's-branch. Synthetic hospital and local Ollama only. See [evidence](RECEPTION_EVIDENCE.json) for actual replies, latency and failures. This is a development build, not a hospital release.

## Path from microphone to speaker

```
Patient browser or telephone adapter
  → WebRTC / LiveKit room → services/voice/worker.py
  → voice activity detection and endpointing → configured STT
  → final transcript → outcome.deliver_turn → authenticated POST /internal/turn
  → dispatch_turn → run_turn → turn_once → locked_turn (PostgreSQL call lock)
       ├─ idempotency, staff ownership, independent safety, consent and controls
       ├─ explicit administrative operation → hospital_desk / hospital_link
       └─ conversation → desk_dialogue → reception_memory.context
              → dialogue_tools.propose → reception.compose or short clarification
              → model_gate → configured Ollama → validate speech and requested reads
              → current guide evidence / directory / question or supported capability
  → turn + dialogue memory committed together → voice_controls → Hindi localization
  → outcome recovery or worker playback → configured TTS → LiveKit
  → service-authenticated playback receipts against the original call AND turn
```

The website's typed path shares the server conversation and does not prove voice delivery. The web client, hospital REST service, authentication, migrations, LiveKit room ownership, local/cloud provider selection and staff takeovers were retained.

### What can change a reply

* The worker rejects audio during takeover. VAD, recognition, language normalization, overlap review and private-digit handling determine what reaches the API. Blank speech has its own recovery. Silence and sound checks are separate from administrative dialogue.
* The API rejects invalid service credentials, stale calls, conflicting reuse of turn IDs and overlapping changes. A duplicate reuses the committed result subject to current access. Staff control, unresolved alerts, explicit staff requests, withdrawal, identity disputes, consent, expiry, interruption and clinical checks take precedence. A handoff request does not prove someone connected.
* Exact administrative answers, menu choices, offer confirmations, language switches, direct guide requests and protected workflows still have short paths in main.reply_for, exploring, public_schedule, conversation, hospital_desk and desk_dialogue. The open speech intent model can require staff. It is a separate decision from wording, with its own failure route. Qwen is not responsible for every sentence.
* Before this change, open dialogue used topic labels and constrained topic selection or questions with a per-word allowlist. An unrelated family mention could trigger an identity explanation. A slow screen could skip the second request even on an idle host. Dialogue now includes bounded conversational wording, subject, open goals, previous interruptions and revisioned hints. An idle gate can use the remaining parent budget, while busy or time-limited calls can skip the optional draft. Model calls generally release the call lock and rerun the turn with the matching evidence digest. Existing in-transaction exceptions still apply after writes.
* Qwen can author a goal question, acknowledgement or description of supported capabilities, request public subjects in order, suggest a pause or privacy stop and combine a read with a follow-up. The planner never receives an executable tool handler. The application checks types, action count, topic eligibility and speech boundaries. Source text remains exact. A rejected draft cannot certify consent or invent an operation receipt. No model paraphrase of a successful write is required. Unknown policies go to abstention or staff. Some model choices still select backend language. Author, decisions, recovery, tool outcome and dispatch timing distinguish these cases.
* The committed reply can be suppressed by a stale turn or takeover, protected by current verification, or translated by hindi.localize. The worker can recover an uncertain outcome, suppress an obsolete question after barge-in, play a single hold after six seconds or use a transport fallback. Receipt events represent worker playout, not proof the other party heard the answer. A dropped callback leaves the last observed state. No receipt can grant consent.

## Memory and operations

* Existing turns.dialogue JSONB contains a bounded projection per committed exchange. Within a call the source sequence is the count of previous turns plus one under the call lock. Facts carry a source, status, turn, revision and superseded turn. The projection covers family roles, weekday and time-of-day hints, unresolved guide topics, workflow status, collection restrictions and references to the current editable phone draft. It is a derived summary, not a new system of record. No second model, job or schema migration.
* The model sees at most three eligible exchanges from eight recent rows. Private stages and masked text are omitted. Earlier public answers are referenced by topic so current facts must be read again. Model-authored conversational wording is eligible. Explicit stop and staff boundaries cut history. Existing transcript retention clears the entire projection. This reduces exposure but is not guaranteed de-identification of free speech.
* Separate subject hints cannot authenticate anyone. Unambiguous clauses can preserve different family preferences. Ambiguous or disputed statements must not become hospital facts. A correction command can target only a matching, unverified confirm_phone draft. A subsequent digit requires the pending position and session version. Lookup still requires a separate confirmation. A yes on a disputed draft requests re-entry. Confirmed records and profile changes are outside this tool.
* Tools remain server functions, not user-selected URLs. The guide retrieves eligible passages again at commit, records conflicts and answer_sources, and returns a typed result. Exact commands still pass through the live directory, availability, identity, offer expiry, confirmation and idempotency checks. The model cannot write a booking, reschedule, cancel or modify a verified patient. Staff control and urgent routing precede these decisions. No model output can resolve a handoff.
* Rollback requires restoring the previous API and worker images together. The new JSON keys are additive. Older readers ignore them. An older worker cannot report playback, and newly introduced correction prompts should be drained before rollback. No database downgrade or deletion required.

## Running the checks

Use the disposable recovery Compose project with its synthetic hospital, PostgreSQL, offline voice, direct and recorded overlays, empty provider credentials, zero cloud speech budget, and mounted current source. Do not use production records. Commands below run inside the corresponding service directory or use stdin from the checkout.

```powershell
docker exec -e DEV_NO_PASSWORD=0 -e HOSPITAL_API_URL= -e RECEPTION_LOGIN=trial1 -e SUPERVISOR_LOGIN=supervisor -e SUPERVISOR_PASSWORD=SyntheticTesting908 -e RECEPTION_PASSWORD=SyntheticTesting909 -e MAX_ACTIVE_CALLS=500 -e MAX_CALLS_PER_MINUTE=10000 -e CALLS_PER_ADDRESS_PER_MINUTE=10000 vocura-q33-api-1 python -B -m unittest discover
docker exec vocura-q33-voice-1 python -B -m unittest discover
docker exec vocura-q33-hospital-1 python -B -m unittest discover
python -B -m unittest discover -s tests
$OutputEncoding = [Text.UTF8Encoding]::new($false)
Get-Content tests/compare_reception.py -Raw -Encoding utf8 | docker exec -i vocura-q33-api-1 python -B -u -
Get-Content tests/compare_reception.py -Raw -Encoding utf8 | docker exec -i vocura-q33-api-1 python -B -u - --stories
Get-Content tests/reception_concurrent.py -Raw -Encoding utf8 | docker exec -i vocura-q33-api-1 python -B -u -
# Run the observer concurrently with the synthetic voice calls in another shell.
Get-Content tests/observe_turns.py -Raw -Encoding utf8 | docker exec -i vocura-q33-api-1 python -B -u -
docker exec -e PYTHONPATH=/app:/tests vocura-q33-voice-1 python -B -u /browser/compare_voice.py
```

The unit suites use controlled dependencies and isolated schemas. The long regression temporarily increases the turn rate limit in the test process. The 50- and 102-turn cases verify retention across repeated detours. They do not simulate 100 unique turns of natural speech, lift the application call duration limit or remove the inference cap.

## Measurements and known failures

All numbers here are observations from a shared Windows development host using CPU inference on qwen3.5:4b. No new provider, hosted speech or paid credits. The benchmark used real Ollama for application replays and actual synthetic speech over LiveKit. These are not spontaneous conversations with human speakers.

The JSON preserves stages of the investigation, including failures. The initial "before" state and the first integrated "after" state used the same 34 scripted turns. Both had two expected handoffs and no unexpected booking. One request involved payment followed by an explicit breathing warning. These numbers include instant administrative paths and do not measure generative performance alone.

| Request metric | Baseline | First integrated replay |
| --- | ---: | ---: |
| Median API response, ms | 36.5 | 35 |
| p95 API response, ms | 6996 | 8441 |
| Median for turns reporting model dispatch, ms | 5572 | 4485 |
| p95 for those turns, ms | 8654 | 8975 |

Nine turns per arm reported dispatch. Repeated prompts, load, short sample and uncontrolled model cache mean these results do not establish a speedup. The first integrated replay predates subsequent prompt changes. Statistics use nearest-rank p95.

### Patient experience

- The "stories" run stopped the planning call early. The actual intent screen classified discomfort reading a number aloud as urgent. "stories2" completed 19 turns after the channel-specific stop was added. Withdrawing disclosure entirely must still take precedence. "verified" includes both. During booking the spoken-channel objection now offers a supported alternative and the stronger refusal withdraws collection. "fees aur parking batao" now retrieves both consultation fees and parking in Hindi, distinct from a parking price.
- After one prompt iteration, an unverified support-animal policy question got a pause. The next running API check in "verified" correctly abstained and offered staff. The model did not get to approve a policy. A generic planning reply persisted on a different turn. "direct" exposed the last remaining validation failure. An instrumented synthetic call using the same entry point, mocked routing and real local dialogue inference returned “What specific logistical challenge are you facing regarding your mother's care?” The validator had dropped that question. After allowing activity questions, that original model output reached the API caller. The same reproduction asked whose visit to discuss first when the parents had opposing preferences. The multi-subject case sometimes uses the safe backend question instead. These last two are API-level checks, not acoustic evidence.
- The 34 records in "probe" are a separate model-only experiment with 17 assigned labels per variant. A shorter prompt plus constrained schema missed all eight designated staff labels, so it was discarded. The existing classifier matched all eight and missed one privacy objection. This is not an emergency detection score for the application. Do not promote a classification change from these examples.
- "parallel" records a three-call HTTP drill with a barrier, two partially entered numbers and one explicit urgent request. Both draft prefixes stayed separate. The urgent request was recorded in 67 ms. One clarification fell back under contention. This verifies queue creation and draft isolation in this drill, not staff pickup, sustained throughput or simultaneous audio capacity.

### Synthetic speech

Three independent calls per run said “I need an appointment” followed by “I'm not sure where to start.” The elapsed times are measured from sample end to first audio on the receiver. No hold was detected on these turns. Receipts observed as interrupted on the final reply are possible when the harness hangs up as soon as it matches the reply. They must not be scored as completed playback.

| Median time, ms | Baseline | First integrated | Follow-up |
| --- | ---: | ---: | ---: |
| First turn to audio | 1736 | 2390 | 2600 |
| Clarification to audio | 4854 | 6583 | 6130 |
| Clarification inside API | 1697 | 1865 | 2027 |
| Before API, estimated | 2807 | 3303 | 3590 |
| Commit observed to first audio | 412 | 434 | 513 |

The last two estimates use a database observer. Before-API time includes endpointing, recognition and transport. After-commit time includes synthesis and delivery. These components cannot be interpreted as isolated STT/TTS measurements. Each column takes separate medians. The baseline had three idle workers. Available memory required reducing the test stack's idle workers to one for the integrated replays. The follow-up overlapped other tests. This is a measured regression in the observed runs. The evidence cannot isolate its cause. Host samples in the JSON include other processes. The application waits for complete drafts. First-token, pure STT, pure TTS, interruption-to-silence, queue and database-only percentiles were not isolated here.

### Outstanding limits

This remains a hybrid. Existing workflow shortcuts can preempt dialogue. The model's unconstrained factual assertions, private lookups and mutations are intentionally unavailable. Conversational wording is still bounded by speech-act checks. They can reject useful language or miss unsafe phrasing. Multilingual language matching and transcription errors can lose negation or change the subject. Exact ordinal draft editing currently accepts English and numeric replacements. Distinct relatives sharing the same role, statements with implicit ownership and ambiguous time corrections require clarification. The versioned projection is deterministic. There is no trained summariser or general model-authored database patch language.

Before a pilot, test with real bilingual speakers, source-controlled clinician-reviewed safety cases, approved privacy and retention rules, concurrent rooms and actual staff takeover. Re-run on a controlled host with matching worker counts, instrument each recognition/synthesis stage, review service and database deadlines and extend the conversation corpus beyond scripted detours. No public or clinical readiness is claimed.

## Final verification

The unmodified checkout passed the 82 selected tests. The same selection passed following integration. Full discovery revealed two doctor selection failures and then a privacy objection precedence failure. The corrections kept the active menu binding and gave full withdrawal priority over changing channels. One interrupted run coincided with a restart of the disposable API and is excluded. A later 669-test run hit a PostgreSQL deadlock in restart setup. Startup now retries the entire rolled-back schema transaction at most twice, with no retries for permission errors or patient actions. A final clean API discovery passed.

| Suite | Passed | Failures or errors in final run |
| --- | ---: | ---: |
| API including PostgreSQL and restart | 671 | 0 |
| Voice | 139 | 0 |
| Hospital | 38 | 0 |
| Top-level tests | 4 | 0 |

These are separate discovery runs, 852 tests total. The 15 new API tests cover model output and unsupported tool requests, actual question wording, grounding, privacy, family preferences, ambiguous identity, delayed and interrupted corrections, disputed confirmation, multiple guide topics, urgent warnings, playback order, retention and startup recovery. Overlapping subsets were not added. An intermediate 148-test subset reported socket ResourceWarnings despite passing. The source of those warnings was not isolated.

### Final local model check

The last API replay ("latest") used the running isolated stack, full routing and the configured local model. Four scenarios produced 13 recorded replies. Two were attributed to the model, four to hospital guide text and seven to backend wording. These figures describe the mix of this small sample. Several backend replies are deliberate privacy and identity controls. The same inputs are now selectable with the following command inside the disposable test setup.

```powershell
Get-Content tests/compare_reception.py -Raw -Encoding utf8 | docker exec -i vocura-q33-api-1 python -B -u - --focused
```

The replay used an inline selection before the flag was added. The flag's 13 inputs were compared to the captured records in order. The guard rejects missing isolated credentials and optimized Python, which would otherwise disable assertions. No additional model calls were made to test the flag.

| Scenario | Understanding | Communication | Execution |
| --- | --- | --- | --- |
| Unknown policy | No evidence for support animals | Abstained and offered staff | Guide unavailable, no policy granted |
| Planning for mother | Recognized family logistics and a spoken-channel objection | Asked a specific question, then narrowed the next vague remark to booking prematurely | Phone stage preserved through companion and parking answers, offered typing |
| Privacy | Recognized full refusal | Stopped collection, answered the next question about documents | Session moved to done, no booking |
| Parents | Did not combine two people's preferences | Asked whose visit first using backend recovery, replied about the canteen later | No visit was booked, phone stage still pending |

No unexpected urgent or staff flags appeared on those 13 turns. These are manual assessments of scripted transcripts, not a general quality score. The replay asserts the absence of new bookings. It cannot demonstrate a successful booking or prove microphone quality.

### Localhost verification

After the isolated stack was stopped, the development API and voice worker were refreshed from local cached images with the changed source overlaid. A clean offline dependency build could not fetch packages. The running development stack had zero open calls before refresh. The previous local images remain tagged `vocura-api:before-memory-fbcc32b` and `vocura-voice:before-memory-fbcc32b`. No new migration or provider configuration was needed. Both services became healthy. `python -B tests/check_running_release.py` found no tracked release-file mismatches in API, hospital or voice and all checked configuration flags matched Compose. GET requests to /, /staff and /api/health on localhost port 5173 returned 200. These development checks did not place calls or exercise external speech services.
