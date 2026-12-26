# Vocura 3.0 restricted provider and conversation follow-up

Local development candidate on Darshan's `combined` at `c987c61546b5ec3265e13a4d8dcdc77b99d13835`. The older [work log](VOCURA_3_WORK.md) described the simulation that preceded this change. No provider or post-rebuild development changes were deployed. The running 3.0 images were built before this follow-up. Rebuilding is a separate decision.

## Decision and boundary

Qwen2.5 3B on Ollama remains the primary conversation model. Groq is an optional, disabled provider for exactly the same four entries in `services/api/general_answers.py`. The examples are **eclipse and triangle**, in English and Hindi. The existing allow-list has no hospital abbreviation, Romanized Hinglish, clinical concept, appointment or hospital policy. Do not expand the list by inferred intent. Hospital questions still use local tools and approved records. The provider is not a failover when Qwen cannot screen a turn.

Sending a known answer to another model adds expense and failure modes. It is useful for a controlled integration trial. For a service that only needs these definitions, a reviewed local lookup would be simpler and faster. Keep production routing off pending a separately reviewed use case.

### Data flow and control

1. The service-authenticated voice endpoint in `main.py` opens a request scope. `/internal/think` and call rehearsal cannot dispatch Groq. The ordinary model and independent safety screens run first. An exact public candidate with the provider enabled requires fresh inference for the screen, with no persistent or concurrent cross-call reuse. The urgent route never calls or queues behind the provider.
2. `patient_scope.general` requires an exact, entire recognized public question in the active language, clean screen, original worker words, no previous response, no interruption, late transcript, typed input or offer, and enforced current ownership. `public_route.CLEAN` checks the live web call, initial clinic, absence of prior turns, linked patient, verification session, registration, active writes, conflicting screens and staff handoff. Closed or replaced calls cannot use the answer.
3. The existing deferred `NeedModel` mechanism releases the call lock and connection before inference. On deferral a single-column primary key on `public_dispatches.call_id` protects one attempt per call across processes. Only call and turn UUIDs are kept. They are deleted with the call. No transcript, credential, output or replay cache is introduced. A crash after reservation can forfeit the answer. This conservative trade-off avoids a repeated billable dispatch. A completed replay uses the committed turn.
4. `TurnAllowance.reserve_general` consumes one terminal place inside the shared three-dispatch budget. A new request will not start a fourth inference or call Qwen to rephrase the approved result. Spend limits apply before network I/O. A worker thread bridges to the FastAPI event loop through AnyIO. HTTPX uses a pooled async client, HTTPS certificate verification, no proxy inheritance, redirects or automatic retries, connect/write/pool/read bounds and a whole-request deadline. It rejects compressed and oversized bodies. The maximum response is 8 KiB.
5. Egress comprises the fixed Groq chat completions URL, normal HTTP metadata and server authentication header, model ID, output limit, low reasoning effort, temperature zero, nonstreaming mode, strict JSON schema, concept label, language, **canonical** public question and the locally reviewed definition. No call ID, previous text, other utterance, audio, private context, hospital document, tool or status from this call is passed into the transport. The original complete utterance is checked locally. The transport reconstructs the public request by enum. No patient identifier is sent for monitoring.
6. Local validation requires one stop-completed assistant answer for the requested model, bounded token accounting, no tool, refusal, audio or function call, valid unique-key JSON and precisely the expected language, concept, status and approved sentence (or an empty abstention). The legacy mock's three fields remain unchanged. The real contract adds a required concept field. Speech uses the local reviewed string. An invalid result gets the controlled abstention. No arbitrary fallback generation.
7. Invalidation happens on another turn, disconnect, changed owner, transfer or close. While the provider runs, short asynchronous database reads check eligibility about every 100 ms. No transaction spans the network request. Final eligibility and replay checks are under the normal call lock. The worker drops interrupted definitions instead of scheduling them again. Worker audio protection uses its existing onset epoch and optional `discard_on_interrupt` hint. Provider cancellation cannot recall a request already received externally. A caller starting speech without a new transcript is first observable to the worker. Other replicas rely on committed state. Physical playback, packet loss and cross-host timing still need testing.

## Operator guide

The default Compose services remain unchanged. No variables are forwarded to the browser or voice containers. Only a separately authorized API process should receive secrets. An API image built before this patch needs the updated code and the additive schema. No migration was run on the development database for this provider.

| API setting | Default and bounds |
|---|---|
| `VOCURA_GROQ_ENABLED` | `false`. Only an explicit true starts a provider. Missing credentials or invalid settings leave it disabled. |
| `GROQ_API_KEY` | Unset. Supply from a restricted server secret manager. Rotate any key shared outside the secret store. |
| `GROQ_MODEL` | `openai/gpt-oss-20b`. The only alternative is `openai/gpt-oss-120b`. No discovery or automatic switch. |
| `VOCURA_GROQ_TIMEOUT_SECONDS` | 1.8 maximum, minimum 0.1. Also bounded by remaining turn time. |
| `VOCURA_GROQ_MAX_OUTPUT_TOKENS` | 256, allowed 64–384. |
| `VOCURA_GROQ_CONCURRENCY` | 2, allowed 1–4. No waiting queue. |
| `VOCURA_GROQ_RPM` | 8, allowed 1–60, rolling minute per process. |
| `VOCURA_GROQ_REQUEST_LIMIT` | 32 attempts per process lifetime, allowed 1–1000. Restarts reset this limit. |
| `VOCURA_GROQ_LIVE_TEST` | 0. Only the dedicated synthetic check reads this opt-in. It does not enable API routing. |

Run these in PowerShell at the repository root with the existing Docker images. No public port or development database is used by the lab. Local Ollama is only needed for the last four model-driven commands.

```powershell
python -B -X utf8 tests/v3_lab.py provider
python -B -X utf8 tests/v3_lab.py conversation
python -B -X utf8 tests/v3_lab.py all
node tests/browser/v3-assistance.mjs
python -B -X utf8 tests/v3_lab.py public-pair
python -B -X utf8 tests/v3_lab.py natural
python -B -X utf8 tests/v3_lab.py detours
python -B -X utf8 tests/v3_lab.py local-qwen
```

The independent live test takes up to four requests for the reviewed triangle concept. Use an authorized, rotated key. The following reads it from a masked prompt and supplies it via the process input stream, never the command line or Docker container configuration. No API startup is needed. The Python probe reads the API key from its environment, with an optional stdin import for this disposable process.

```powershell
$source = (Get-Location).Path
$secret = Read-Host 'Groq test credential' -AsSecureString
try {
  [Net.NetworkCredential]::new('', $secret).Password | docker run --rm --pull=never --read-only --cap-drop ALL --security-opt=no-new-privileges -i -e VOCURA_GROQ_LIVE_TEST=1 -v "$source/services/api:/app:ro" -w /app vocura-api:latest python -B groq_probe.py --key-stdin
} finally {
  $secret.Dispose()
}
```

For future isolated API operation, inject `GROQ_API_KEY` into that process only. Set `VOCURA_GROQ_ENABLED=true` and `GROQ_MODEL=openai/gpt-oss-20b` in its server environment before startup. Require `VOCURA_CONTROL=on` and `VOCURA_CONVERSATION_ENGINE=unified`. No change to the application startup command. Inspect the authenticated `GET /api/staff/runtime` route's `groq` object for enabled state, model, breaker, attempts and outcomes. Log messages under `vocura.groq` report only provider metadata, status, duration and token counts. Keep HTTP debug logging and body tracing off. In a separately configured sandbox, a signed-in operator can use the following commands.

```powershell
(Invoke-RestMethod -Uri "$ApiBase/api/staff/runtime" -WebSession $StaffSession).groq
docker logs --since 15m $IsolatedApiContainer 2>&1 | Select-String 'provider=groq model='
```

Rollback by setting `VOCURA_GROQ_ENABLED=false`, removing the provider key from the isolated API environment and restarting that API after active calls drain. Revoke the credential and verify disabled health. The additive dispatch table can remain. Never drop application data to revert the feature. For a previous binary, use the recorded local image tags after reviewing migrations and open operations in the earlier work log.

### Failure policy and privacy

Authentication, forbidden, invalid request and unknown model responses disable the circuit until restart. Rate limiting honors Retry-After with a 60-second default and a bounded cooldown. Three consecutive transient errors open the circuit for 30 seconds. One half-open probe can restore service. Timeouts, disconnects, malformed replies and failed tests are not retried by the transport. Counters, cooldown and in-flight caps are per process. **There is no global spend limit**. Independent deployments require a shared budget, provider-side limits and an operator responsible for alerts. Review SQL polling costs under concurrency.

The [model catalogue](https://console.groq.com/docs/models), [deprecations](https://console.groq.com/docs/deprecations), [strict structured outputs](https://console.groq.com/docs/structured-outputs), [chat API](https://console.groq.com/docs/api-reference) and [limits](https://console.groq.com/docs/rate-limits) were checked for this pass. Both model IDs were production entries supporting strict schema output. Published per-million input/output rates were $0.17/$0.36 for 20B and $0.33/$0.71 for 120B. The free tier table listed 10 RPM, 100 requests/day, 8K TPM and 200K tokens/day per listed model. Check account-specific limits. No billing tier or actual charge was verified.

The [data policy](https://console.groq.com/docs/your-data) describes retained usage metadata, possible temporary storage of inputs and outputs for reliability or abuse monitoring for up to 30 days (longer if legally required), US storage and a separate zero-data-retention setting. No account-level ZDR setting was verified. Require privacy and contracting review of the data flow, location, retention, legal basis, account settings, ASR provenance, consent, staff procedures, key rotation and incident handling before clinical use. Provider logs are separate from existing hospital transcript retention. No claim of clinical approval or production readiness.

## Evaluation evidence

[Machine-readable traces](../tests/v3_followup.jsonl) hold synthetic API replays and **only metadata** for the live Groq check. Run `python -B -X utf8 tests/v3_score.py` to recompute the statistics. Within groups each logical call starts empty unless explicitly labelled a verified fixture. No new patient recording, real patient record or actual hospital communication was used. Times are wall clock in milliseconds. The median averages the two middle values for even samples. p95 uses nearest rank, which equals the maximum for small samples.

### Real external HTTP, no patient session

All four provider probes returned HTTP 200 with valid finish reason, identity, language, schema and exact reviewed sentence. There were no timeouts or validation rejections. Each model had an independent client and English ran first. Four requests are too few for any model-quality, scalability or latency ranking.

| Model | Language | Total | HTTP and body read | Validation | Total tokens |
|---|---|---:|---:|---:|---:|
| GPT-OSS 20B | English | 687.13 | 686.972 | 0.099 | 276 |
| GPT-OSS 20B | Hindi | 410.66 | 410.439 | 0.190 | 303 |
| GPT-OSS 120B | English | 351.18 | 351.076 | 0.077 | 284 |
| GPT-OSS 120B | Hindi | 561.73 | 561.610 | 0.090 | 319 |

Across the four calls the median was 486.20 ms, p95 and maximum 687.13 ms. Token usage was 1,182 total. No timeout, rate-limit response, authentication failure or invalid output was seen live. Failure paths were injected separately. Strict enum constraints measured reproduction of a supplied answer. They did not test open-ended model comprehension. Hinglish is deliberately excluded by the inherited policy, so no third language was sent. Choose 20B for these tests based on published cost and identical validation outcomes, not a speed claim.

### Integrated API and local dialogue

The public comparison runs both conditions through the service-authenticated turn endpoint. Only a synthetic internal hospital, an isolated database and the installed Qwen2.5 3B model are used. Four fresh calls per condition use the two concepts in both languages with alternating order, identical screening and empty model memory. The external leg uses an injected HTTPX response. Under parallel regression load, the disabled condition took 5,136 ms median and 7,154 ms p95 and max. The injected condition took 2,847.5 ms median and 3,066 ms p95 and max. Both arms had zero failed local dispatches. The disabled path returned the existing hospital scope clarification in the correct language in 4/4 cases. The enabled path validated the reviewed answer in 4/4. The disabled replies were expected behavior, not failed Groq validations. No arithmetic combination of mock and live times represents measured caller latency.

The broader replays use prewritten synthetic conversation turns and simulated playback receipts. They measure FastAPI processing including PostgreSQL, the hospital fixture and local model dispatches through a host relay. Think-ahead is disabled for repeatability. They exclude microphone, streaming ASR, TTS playback, WebRTC and staff response time. System load, model warmth, dynamic prompts and date can affect results. These replays are engineering probes, not a clinical or blinded study.

### Changed files in this follow-up

- `services/api/general_answers.py`, `services/api/public_route.py`, `services/api/restricted_groq.py`, `services/api/groq_probe.py`, `services/api/main.py`, `services/api/model_memory.py`, `services/api/patient_scope.py`, `services/api/schema.sql` implement provider configuration, lifecycle, routing, screened deadlines, dispatch identity, validation and tests of the real network leg.
- `services/api/visit_focus.py`, `services/api/dialogue_state.py`, `services/api/desk_dialogue.py`, `services/api/steps.py`, `services/api/orchestrator.py`, `services/api/turn_plan.py`, `services/api/listen.py`, `services/api/voice.py` and the same main and patient-scope modules carry a public department through related questions, protect refusals, narrow the model prompt to the open verification step and avoid redundant phrasing requests. Current catalog entries and approved guide text supply facts. Clarification and unresolved cases still depend on bounded language patterns and Qwen.
- `services/voice/worker.py` tracks disposable wait announcements separately and removes interrupted external definitions from the replay queue. `services/voice/test_owed_answer.py`, `services/api/test_visit_focus.py` and `services/api/test_restricted_groq.py` cover interruption, stale ownership, credentials, egress, concurrency, guard failure, inactive provider, real entry points, refusals and corrections.
- `tests/v3_lab.py`, `tests/v3_local_conversations.py`, `tests/v3_followup.jsonl`, `tests/v3_score.py` add test modes, measurement and evidence. `.env.example` and `.gitignore` document safe defaults and exclude local environment files. `docs/EVALUATION.md`, `docs/INTEGRATION.md`, `docs/VOCURA_3_WORK.md` and this report record the changes. Local secret material is excluded from the report and version control. The existing Compose override was preserved.

### Replay outcomes and status

The paired run repeated without other lab suites had four mock-enabled and four disabled turns. The mock condition had a median of 1,146 ms and a p95 and maximum of 1,364 ms. The disabled condition had a median of 2,193.5 ms and a p95 and maximum of 2,285 ms. Four definitions were accepted by the mock arm, with eight local dispatches plus four simulated external requests. The baseline returned four hospital-only clarifications from twelve local dispatches. No failures or timeouts were reported. These measurements include the API and local model, **not** remote Groq latency. No synthetic Groq request was counted as live.

| Synthetic set and stage | Turns | Local dispatches | Median ms | p95 ms | Max ms | Local failures |
|---|---:|---:|---:|---:|---:|---:|
| Exploration and continuity, initial | 23 | 57 | 2356 | 4128 | 4402 | 0 |
| Exploration and continuity, final | 23 | 45 | 1136 | 2346 | 2859 | 0 |
| Verification detours, initial | 22 | 49 | 1760 | 4128 | 4377 | 0 |
| Verification detours, intermediate | 22 | 32 | 981.5 | 3318 | 10277 | 1 |
| Verification detours, final | 22 | 27 | 928 | 1482 | 1989 | 0 |
| Original multilingual and booking set, final | 16 | 27 | 1256.5 | 2429 | 2429 | 0 |

- On the 23-turn set, browsing without commitment previously opened a phone collection step in both English and Hindi. In the final traces neither opened a session. The department survived a fee question. A phone refusal cleared the incomplete check and returned approved hours. Resuming asked permission first. A corrected specialty was used by the next directory answer. The collapse warning was escalated. Neither run created an appointment.
- In the 22-turn set two ordinary calls initially went to urgent staff after a typing question and a Hindi request to wait. A separate family enquiry exhausted the screening budget and went to routine staff. Six subsequent turns were silent during the handoffs. The last run had no empty replies, three requested routine handoffs and one urgent breathing warning. Closed contact moves only apply during the phone stage of a booking. Extra words invalidate them. Deterministic warnings retain precedence and `VOCURA_SCREEN_EVERY_ANSWER=1` retains the full model check. The intermediate 10,277 ms outlier included a local model relay timeout when the caller tried to stop for the day. Clear withdrawals now bypass an additional listener decode after safety screening. Unsupported transport modes are checked against the guide text, not its search terms. The penultimate run incorrectly returned taxi directions for a bus query. The final answer was “I don't have verified bus directions. Reception may be able to help.” The ambiguous location follow-up elicited “Which department do you mean, General Medicine or Ophthalmology?”
- In the 16-turn run the synthetic verified patient received the doctor, department and time again after a location question. One confirmation resulted in one booking. The staff request and urgent warning took distinct paths. Comparing to the earlier work log's 1,069 ms median and 4,113 ms maximum, this sample's median was higher and its maximum lower. Do not generalize the gains from the new cases to all calls. A small set of scripted prompts cannot establish a safety rate.
- Independent network-disabled speech check with two CPU cores and read-only local weights loaded in 23.7 seconds. Piper synthesized two fixed utterances. English synthesis was 0.61 seconds for 2.2 seconds of audio and Whisper took 1.84 seconds. Hindi synthesis was 0.21 seconds for 1.6 seconds of audio and IndicConformer took 0.30 seconds. Both phrase checks passed. These are separate component timings. No human Hindi, English or Hinglish microphone test, Sarvam, LiveKit end-device latency or acoustic safety validation was performed.
- The full development pass completed 1,467 API tests for each of legacy and unified in 444 seconds, 222 voice tests, 81 hospital tests, a linked hospital booking and replay with no outstanding writes, a synthetic paired database restore and 100 seeded ownership versus urgency races. Mocked outage tests deliberately logged errors. A Starlette test client deprecation warning remains. The full pass preceded the final fresh-screen, dispatch and dialogue refinements. The focused provider suite passed 29 tests per engine after the fresh-screen change. The expanded focused regression passed 428 tests per engine in 127 seconds. These are overlapping selections, not additional independent totals. The last transit pattern spacing fix landed during that focused run and is independently confirmed by the final model replay. TypeScript and a temporary Vite build passed with a 941 kB main chunk warning. Isolated browser checks passed on 390 px Hindi and 1280 px English layouts.
- A new negative regression exposed an intent cache hit that could allow a restricted request after the local model went offline. It failed on both configurations, including a diagnostic run proving that no fresh model call was attempted. The fix bypasses cross-call screen memory and in-flight sharing only for candidate external answers. The focused regression now warms the ordinary cache, injects a screening failure and verifies no request was sent.
