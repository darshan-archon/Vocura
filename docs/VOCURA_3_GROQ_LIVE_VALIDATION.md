# Vocura 3.0 | Hosted provider validation

## Live follow-up · 26 December 2026 UTC

**4/4 real provider calls verified.** The rotated credential was loaded only for this isolated test. The API used selective routing and Groq `openai/gpt-oss-20b` for four synthetic first-turn public questions. Each trace shows selection, HTTP 200, matching model, simulated=false and validated=true. No provider timeouts, rate errors, fallback substitutions on live turns or hospital writes. The last validated answer was recorded at 16:49:25 UTC. [All 20 observations](../tests/evidence/authority_live.jsonl) have file SHA-256 `65d0f650e28f87cfe13caa2d4f88b5227ac3c9c3457fcc5d0ea3ec3bb2d347b9`.

| Question | Local API ms | Live route API ms | Hosted input / output tokens |
|---|---:|---:|---:|
| Consultation fee | 1242 | 2077 | 279 / 76 |
| Eye clinic hours | 884 | 1680 | 338 / 96 |
| Canteen location, Hindi | 933 | 1404 | 288 / 62 |
| UPI payment | 1319 | 1245 | 272 / 65 |

All five arms passed all four topic and fact checks. Median API milliseconds were 1087.5 local, 920 local-first fallback, 1411 simulated outage, 1135.5 simulated selection and 1542 live. The outage arm saw three mock 503s and then an open breaker. Live answers used 1,177 input and 299 completion tokens. The ledger estimated $0.00030773 at the [published rates](https://console.groq.com/docs/models). All four reservations consumed the $0.002 trial allowance. This does not establish the actual invoice. Do not rerun on this authorization.

The same local screen was required for both routes. Groq selected an approved answer, including a concise Hindi location and shorter clinic hours. Three live turns took longer than their local equivalents. These four fixed-order API samples do not support a general speed or dialogue-quality claim. No microphone, playback, private workflow, Hinglish conversation or concurrent hosted load was tested. Keep local processing as the default for these cases pending wider evidence. The isolated containers were removed. Localhost remains unchanged. The following earlier findings are historical.

## Earlier offline run

**Live validation blocked.** The local checkout has an ignored credential file. Rechecking after the reported change still found the previously exposed credential markers. The file timestamp was unchanged. I could not verify a distinct secret in the shell, user or machine environment. The inspected running API had no provider key or enable flag. The brief requires a fresh credential for a live trial. I left the running app unchanged and sent no live Groq request. No evidence of an invalid key, 403, account quota, rate limit or provider outage can be inferred from that decision. Live requests and live tokens consumed here were both zero. No live latency, answer, cost per validated answer or model comparison is available.

## Candidate and limits

The isolated candidate is `openai/gpt-oss-20b`. The [model catalogue](https://console.groq.com/docs/models) lists 131,072 context tokens and 65,536 maximum completion tokens for both 20B and 120B, at $0.17/$0.36 and $0.33/$0.71 per million input/output tokens respectively. Both support [strict structured outputs](https://console.groq.com/docs/structured-outputs). The lower published price makes 20B a reasonable first constrained trial. Neither model has won a live test here. The [published free limits](https://console.groq.com/docs/rate-limits) list 10 requests per minute, 100 daily, 8,000 tokens per minute and 200,000 daily for 20B. Verify effective limits in the specific organization. A rate error must end this trial. The configured budget is independent of the provider's billing tier.

The single optional trial reserves 500 micro-USD per request up to four, for an authorization ceiling of $0.002. The configured estimate at 2,048 input and 256 output tokens is 440.32 micro-USD per request. This is a local conservative reservation policy, not a provider-side billing guarantee. All replicas for one environment must use one ledger. No existing reservations were reset. The crash test kept an expired reservation charged, rejected a late completion and blocked the next request on quota.

## Boundary and evidence

`services/api/model_router.py` restricts task, language, source version, privacy, capacity and deadline. `restricted_groq.payload` uses static questions built from approved keys and reviewed alternatives. For supported public attributes a hosted model can select the most appropriate alternative or abstain. Definitions have a single reviewed wording. This scope cannot measure free conversation, arbitrary paraphrasing, long references or protected workflows. Qwen can contribute the local safety screen even when the answer comes from a guide. A local route is not evidence of Qwen composing the words. The [provider tests](../services/api/test_model_router.py) exercise the boundary with mock HTTP. No real patient data or raw dialogue is required. Independently review each approved source and provider agreement before expanding this scope. [Provider data controls](https://console.groq.com/docs/your-data) describe exceptions for reliability and abuse monitoring, including possible retention for up to 30 days and optional zero retention. Organization settings were not inspected.

An authenticated runtime view distinguishes requested, credential present, configured, enabled, mock, attempt count, outcomes and shared ledger state. A particular turn's route and provider trace must be joined with the decision and playback evidence. A dashboard indicator cannot prove that a caller heard the answer. The staff view does not yet present every transition as a single per-turn timeline.

## Isolated route comparison

[Harness](../tests/evidence/decision_provider.py) · [raw data](../tests/evidence/authority_provider_comparison.jsonl) · [activation and stop](VOCURA_3_ACTIVATION_AND_ROLLBACK.md). Each arm uses its own synthetic database and fake hospital. Four first-turn public questions cover consultation cost, the eye desk, canteen and UPI. Each goes through the voice turn HTTP route with a synthetic transcript and real local Ollama. The harness checks key facts and topic metadata separately, and refuses to continue on hospital writes. Local token counts cover the calls observed by the relay. The fixed order, four samples, model warmup and a simulated transport preclude a causal speed comparison.

Two harness failures preceded the comparison. The first gave HTTP 422 when the synthetic hospital rejected the wrong fixture credential and no clinic was available. The second serialized two arms before encountering a PostgreSQL decimal on the outage path. `authority_providers.jsonl` and `authority_routes.jsonl` are incomplete traces and excluded. The runner now uses the matching synthetic fixture, serializes timestamps and counts, and requires four completed responses per arm.

The complete first run had 4/4 passes with the provider absent, 3/4 with fallback policy, 4/4 during simulated unavailability, and 4/4 with simulated selective routing. The local-first arm retained a `department_eye` decision but answered with general outpatient hours. The reason was visible in `turn_reference.answer` and `patient_scope.general`. The first deferred to the provider scope and the latter discarded the already matched topic on a local choice. A later generic answer then selected another schedule. The repaired local path can use the same verified, version-pinned passage when routing leaves the task local. It never sends a remote request to obtain that passage.

[Recheck with the local repair](../tests/evidence/authority_provider_recheck.jsonl) uses the same questions, source pins, deterministic guards, local model and synthetic API. Each mode incurred 2,631 local prompt and 48 local output tokens across four calls. Timing includes screen, HTTP handling and database activity during other test work. No real network time is represented for the hosted leg.

| Policy | Fact checks | Topic tags | API median / maximum ms | Remote observations |
|---|---:|---:|---:|---|
| local | 4/4 | 4/4 | 2899 / 3346 | Disabled |
| fallback | 4/4 | 4/4 | 3430 / 3641 | Local first, 0 requests |
| outage | 4/4 | 4/4 | 3492.5 / 3944 | 3 mock 503s, fourth stopped by breaker |
| selective-mock | 4/4 | 4/4 | 3193 / 3476 | 4 mock HTTP 200s, all validated |

The Hindi canteen answer in the simulated selective mode gave the requested location in one sentence. Local mode also provided opening hours and offered further help. Both contained the expected location. For the eye desk, a general OPD reply failed the original comparison even though those OPD times were valid elsewhere. A mocked response cannot establish a hosted model's naturalness or accuracy. Neither the four first-turn cases nor their fact fragments test correction quality, references or cross-language conversation depth. No hospital writes were observed. Do not enable hosted traffic on the strength of this experiment.
