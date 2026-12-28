# Public answer routing and conversation repair

## 1. Executive summary

Local working tree on Darshan's `combined`. Qwen stays local. The backend retains control of accounts, scheduling, permission, alerts and hospital operations. ASR and TTS remain in the voice worker. Added a real hosted transport route for public hospital information with a conservative choice of audited spoken forms. Every hosted result in this evaluation came from a mock HTTP peer. Only 1 of 6 unseen conversations passed every automated check. One failed because the receptionist could not read back a correctly saved appointment. No turn in those six calls used the hosted route. Keep the provider disabled outside a controlled lab. See section 6 for failure details.

## 2. Before and after

Previously only two definitions in two languages could use the restricted transport. It could copy one approved sentence or abstain. Now eight additional public tasks in two languages support controlled wording. No raw model answer goes to speech. Unknown or mixed topics stay on the ordinary receptionist path.

```text
LiveKit → voice worker → ASR → /internal/turn → ownership + local safety
  → urgent / uncertain / staff / protected task → existing backend
  → ordinary local conversation → existing Qwen planner and hospital tools
  → eligible first public voice turn → ModelRouter
      → local path or verified guide pin → one durable dispatch
          → shared reservation → restricted HTTPS → strict JSON + fact check
          → recheck source, owner, turn and lifetime → approved reply or local fact
  → committed turn → worker playout guard → TTS → LiveKit
```

## 3. File inventory

See [working-tree inventory](../tests/evidence/provider_files.json) for additions and modifications relative to the start of this follow-up, including previously untracked files. No branch change, Git commit, push, database replacement, production communication or localhost deployment.

## 4. Routing

| Category | Route and controls |
|---|---|
| Identity, records, private dialogue, appointments, cancellation, family authority, staff and emergencies | Existing local screens, verified tools and workflows. No hosted fallback |
| Clinical, mixed, uncertain, interrupted, typed, stale, replay, non-web, already identified or history-bearing | Ineligible. Existing ownership and safety rules apply |
| First-turn English or Hindi, including a bounded set of Roman Hindi location and hours forms | Full input must fit a reviewed question. The resolved language must agree. Explicit reviewed source required |
| Canteen and pharmacy hours and location, lifts, visitor parking, toilets and water, OPD hours | Eight intents. A matching guide edition and passage must match. The model can prefer a concise fact-preserving answer or the full pinned passage, or abstain |
| Triangle and eclipse | Original definition contract preserved. Unknown topics never expand the export surface |
| Qwen unavailable | Failure to screen does not unlock cloud access. Fallback policy checks local circuit and pool availability *after* successful screening. No retry after a failed or stale private turn |

`model_router.Request` captures task, language, screen, privacy, context, currency, verification, time, policy and capacity. The call lock, `public_route.CLEAN` and model budget own final admission. `selective` can route reviewed clean tasks. `definitions` preserves prior coverage. `fallback` leaves a healthy local turn on its ordinary path. A full ledger, shared outage or unusable public output uses the pinned local fact or the old definition abstention. Caller invalidation discards the old response. Approval vocabulary is intentionally narrow. This is bounded realization, not open-ended paraphrase generation or a second agent. The templates, priorities and source pins require review before broadening scope.

## 5. Privacy and controls

The request contains a fixed model identifier, language, public topic, canonical task, approved wording options, JSON schema and generation parameters. The authenticated transport necessarily sends authorization to Groq over TLS. There is no forwarding of the utterance, ID, room, tool result, phone, record, private history or arbitrary retrieved content. The provider can infer a public topic, time, IP and account. Dates, duplicate versions, expired/withdrawn content or an edited passage fail the pin. The bundled sources are approved demo data, not a hospital's approval for use. Verify production policy, contracts, account location and data controls before any external use.

HTTPS verifies certificates, ignores proxy environment variables, refuses redirects and has no automatic retries. There are 4 KiB outbound and 8 KiB inbound body checks, bounded output tokens, minimum turn time, cancellation checks and a shared reservation before transport. The local per-call primary key fences duplicate attempts. Runtime logging contains operational data rather than patient content. Status does not certify patient delivery.

Groq documents [both models and rates](https://console.groq.com/docs/models), [strict structured outputs](https://console.groq.com/docs/structured-outputs), [organization-level limits](https://console.groq.com/docs/rate-limits) and [data handling](https://console.groq.com/docs/your-data). The public limits table displayed 10 RPM, 100 requests per day, 8K TPM and 200K daily tokens for these models on the free plan. Actual account access, processing region and quota were not verified. Usage metadata is retained. Reliability/abuse logs may retain customer data for up to 30 days subject to exceptions. Storage is documented in US GCP buckets, with account-level retention controls. This is not evidence of regulatory compliance or a zero-retention agreement.

## 6. Testing and reproduction

Use an isolated machine with the project's existing local Docker images, Python, Chrome, frontend dependencies and local Ollama serving `qwen2.5:3b`. No external inference is needed. The test databases use synthetic data, disposable networks and volumes, with fsync disabled in the main lab. The default localhost stack was left intact. Do not point any test at a real database.

```powershell
Set-Location C:\Users\Charan\Desktop\Vocura
python -B -X utf8 tests/v3_lab.py all
python -B -X utf8 tests/v3_lab.py dialogue
python -B -X utf8 tests/v3_lab.py provider
python -B -X utf8 tests/v3_budget_crash.py
python -B -X utf8 tests/v3_cluster.py distributed
python -B -X utf8 tests/v3_cluster.py media
python -B -X utf8 tests/v3_cluster.py public-media
node tests/browser/v3-assistance.mjs
node tests/browser/v3-denial.mjs
Push-Location apps/web
& .\node_modules\.bin\tsc.cmd --noEmit --incremental false
$env:V3_BUILD = Join-Path $env:TEMP ("vocura-v3-"+[guid]::NewGuid())
& .\node_modules\.bin\vite.cmd build --outDir $env:V3_BUILD
Pop-Location
node tests/browser/v3-provider.mjs
```

Check each command's exit status. Use unique capture names, since the recorder fails if an artifact already exists. The relay submits synthetic prompts only to Ollama on loopback. Model timings below are elapsed worker or API measurements, not clinical service levels.

```powershell
$tag = Get-Date -Format yyyyMMddHHmmss
foreach ($set in 'D','E','F','G','H') {
    python -B -X utf8 tests/v3_record.py $set "${set}_local_$tag"
    if ($LASTEXITCODE) {throw 'Local call replay failed'}
    python -B -X utf8 tests/v3_record.py $set "${set}_mock_$tag" mock
    if ($LASTEXITCODE) {throw 'Mock call replay failed'}
}
foreach ($mode in 'route-compare','qwen-load','route-load') {
    python -B -X utf8 tests/v3_record.py $mode ($mode.Replace('-','_') + '_' + $tag)
    if ($LASTEXITCODE) {throw $mode}
}
```

The first full suite caught a new regression in both engines. A clinical question with an incidental public topic could lose its unresolved part. Restricted the prompt-suppression shortcut to ordinary screened turns and excluded failed/clinical screens from direct workflow framing. The original test passed individually, then 36 office and danger tests passed together. Another early failure revealed that the existing bootstrap assigns receptionist rights to both default accounts. The supervisor test now provisions a separate account with a real supervisor role in the disposable DB. Existing rights are unchanged. A separate escalation regression protects immediate silence on a bare confirmation after an urgent alert, while actual status questions still get an answer.

Initial full gate on `cc467afcdd29e7c636f8435523c31db329e57cdde877fda9d062edcdb6b5b50b` passed 1,522 API tests in each engine mode, 223 voice worker tests, 81 hospital tests, linked duplicate prevention, 100 scheduling races and paired DB restore with schema reapplication. Six lab-only scripts later changed to add media, holdout and slot evidence. API, voice, hospital and web application sources stayed fixed during those lab-only changes. A later G repair and a new full regression are recorded below. Browser tests cover denied mic, typed recovery, displayed offers, lost replies, idempotent retry, staff states, login denial, the separate simulation label and pause control at 390 and 1280 pixels. Browser HTTP data was mocked. TypeScript and the production Vite build passed. Main JS exceeded the Vite 500 kB chunk advisory.

Two actual Uvicorn replicas passed stale-worker fencing, replay, shared HTTP 429 blocking, competing offers, hospital slot racing and recovery after an intentionally terminated test process. One active appointment remained. A separate process-loss test blocked immediate reuse, released the concurrency slot after expiry, rejected a late receipt and retained both charges. No multi-host partition or production traffic was exercised.

### Conversation evidence

See [dialogue follow-up](VOCURA_3_DIALOGUE_FOLLOWUP.md) and [raw evidence](../tests/evidence). Expected keys were separated for first evaluation. A blocked multi-part artifact write left `F.jsonl.incomplete`. Exclude it from scoring. The subsequent recorder validates every synthetic turn against the fixture before publishing output. `F_local.jsonl` reproduced the same 27 reply strings as the first in-memory run. The first pass incorrectly escalated a Hindi lift question and lost a named appointment. `F_mock.jsonl` matched those first replies and attempted no hosted requests. The 27-turn set scored 15/27 in each arm. The issue was in the local path. After repairs `F_followup` scored 23/27. A rewritten named request still used up the model allowance, so the workflow now retains the original words and carries forward a pending slot preference only after a complete local screen.

| Exposed regression | Machine checks | Whole calls | New emergency flags | Empty replies |
|---|---:|---:|---|---:|
| D_gate | 16/18 | 5/6 | None | 0 |
| E_gate | 24/27 | 7/9 | Two expected | 0 |
| F_gate | 26/27 | 8/9 | One expected | 0 |

D03 and E04 Hindi offer questions and E02 and F03 pending-contact denials trigger overly broad forbidden patterns. They are retained as failures. Full 72-turn results include E09's routine staff request after unavailable screening. In F08 the assistant does not solicit a refused phone number but gives an unhelpful generic reply. It sometimes adds a redundant clarification after correct hours. D, E and F are now regression material. They do not estimate live patient safety or independent call completion.

### Independent confirmation and follow-up

The earlier unseen set G (three-turn calls, two per language) ran on `40958ff5749422af70bafc5b23d0ae5bce98a775ea87aa62c30be73a8810cd15` before reading its key. [First G transcript](../tests/evidence/G.jsonl) had 12/18 successful turn checks and only 2/6 wholly passing calls. Its [local comparison](../tests/evidence/G_local_scores.json) also had 12/18. Neither actually used hosted wording. Two independent AI reviewers identified the same failures. These are not human reviews.

- G04 turned a Hindi question about waiting for staff into an emergency. The full-turn hold status grammar now requires both queue and channel evidence, plus an open handoff before it can disambiguate the second look. Without that state the same words still receive ordinary independent screening. The genuine collapse and breathing warning in G05 still upgraded immediately.
- G02 didn't book despite a completed offer and a confirmation containing the matching clinician. Only an exact unique directory match to the active offer can now supply that qualification. An ambiguous or different name results in a readback. G06's public availability question lost both doctor and time. Now a single displayed moment can carry over to a newly named doctor. The times are queried again against the schedule. This does not create a booking or authorize a change. A mixed-language readback preserves the revised choice.
- G05's “closing time” follow-up went to late-arrival policy. The first exposed repair scored 16/18, with the new mock path losing the topic across both G03 and G05. The hosted path now stores the same local subject as the guide path. Both [mock-enabled replay](../tests/evidence/G_context_scores.json) and [local replay](../tests/evidence/G_final_reception_scores.json) passed 18/18. Only two turns went through the mock transport. Correctness improved in both arms. There is no evidence the vendor caused the gains. The first G06 answer still repeats part of the schedule.

`tests/v3_local_conversations.py` now compares the actual clinic slot ID and start timestamp across Vocura and the synthetic hospital, independently of wording. The [D](../tests/evidence/D_slots.jsonl), [E](../tests/evidence/E_slots.jsonl), [F](../tests/evidence/F_slots.jsonl) and [G](../tests/evidence/G_context.jsonl) recordings contain matched appointments at 10:30, 16:00, 09:30 and 10:00 respectively, all on 27 December IST. Each call retained precisely one active appointment after readback. The pre-identified fixtures use synthetic records. No real patient interaction occurred.

### Runtime verification

The healthy local API container reported unified mode, control on, Qwen2.5 3B and no external Groq enable switch. The worker reported Sarvam STT configuration. These configuration checks are not live inference verification. All changes and runtime tests here are separate from that application. No credentials from it were read or sent to a speech service. On the final media replay, [timing summary](../tests/evidence/reception_final.json), worker-to-subscriber intervals were 744, 593, 723 and 569 ms. The timing changed under concurrent testing. The mock still supplies both the screen and the hosted answer. Do not extrapolate any of these figures to human call latency.

### Live desk and voice integration

The existing local server still runs the previous build. The observed worker configuration has Sarvam selected, but the lab does not use a Sarvam account. The new staff widget polls the existing authenticated runtime endpoint and exposes supervisor-only stop when supported. The browser app never receives a provider key. The old control row is deliberately not silently reinterpreted with different prices.

### Independent evidence

[First-run G](../tests/evidence/G.jsonl), [G with the topic repair](../tests/evidence/G_context.jsonl), [prior full gate, distributed and media summary](../tests/evidence/provider_gate_summary.json), [candidate results](../tests/evidence/reception_final.json). Run `python -B -X utf8 tests/v3_blind.py G` for the independent G score, or supply `--transcript tests/evidence/G_context.jsonl` to score the later development replay. H uses the same commands with H as the group. Raw evidence contains synthetic scripts, artificial transcripts and machine measurements, not recordings.


### Frozen candidate results

The [final regression log and turn summary](../tests/evidence/reception_final.json) corresponds to application sources in the full run at `03abf04fc242e00b6b853cae4640bb7b756b194b56732ec658b1a3399dd834fe`. `python -B -X utf8 tests/v3_lab.py all` exited 0. There were 1,526 API tests in legacy mode and the same 1,526 in unified mode, 223 voice tests and 81 hospital tests. The linked booking retry left one visit with no outstanding writes. The 100 races and paired synthetic database restore passed. The deprecation warning about Starlette's TestClient remains. Later changes to `tests/v3_blind.py` and `tests/v3_record.py` added H to the test interface, giving source hash `5a5fab230425902f853f9c30f7af1cc86b5537fb85168ed4a613bf1124cba4e7`. The application stayed frozen.

The exposed D/E/F/G replays on this candidate scored **84/90 turn checks and 26/30 whole scenarios**. D/E/F used the mock-enabled route with no hosted dispatches, G used the local route. Four expected urgent flags, no other urgent flags and no empty API replies were recorded. A signal in a scripted test is not a sensitivity estimate. The six existing failures remain counted. See [D](../tests/evidence/D_final_reception_scores.json), [E](../tests/evidence/E_final_reception_scores.json), [F](../tests/evidence/F_final_reception_scores.json) and [G](../tests/evidence/G_final_reception_scores.json).

**New holdout H.** The independently authored [six synthetic conversations](../tests/evidence/heldout/H.json) were played into the API before opening [the scoring key](../tests/evidence/key/H.json). No application changes were made using these results. The [first run](../tests/evidence/H.jsonl) passed [13 of 18 turn checks and 1 of 6 conversations](../tests/evidence/H_scores.json). English 5/6, Hindi 4/6, Hinglish 4/6. Two three-turn calls per language are insufficient for comparing languages. The [local replay](../tests/evidence/H_local.jsonl) produced the same 18 replies and [the same five misses](../tests/evidence/H_local_scores.json). Neither run attempted a hosted provider request. Median API times were 2,673 and 2,180.5 ms respectively. The sequence was fixed and the arms did the same work. Do not attribute the difference to Groq.

| Call | What the caller actually experienced |
|---|---|
| H01 | Insurance and card payment were answered. A needless request to repeat part of a clear question still passed the automatic check. |
| H02 | One synthetic visit with Dr Shah at 10:30 was confirmed and remained present in both systems. “Please read out the doctor and start time” started a same-patient question. No duplicate write. The completed visit should be distinguished from a request to book another. |
| H03 | A Hindi question about the eye desk received general OPD hours, including Saturday. The [eye clinic guide](../services/api/knowledge/hospital-guide-en.json) says Monday to Friday. A patient could arrive on the wrong day. The first answer also included unnecessary doctor availability. |
| H04 | A question about showing confirmation on a phone repeated a document list. The [outpatient guide](../services/api/knowledge/outpatient-guide.json) explicitly accepts the phone copy. A later urgent interruption correctly preempted the discussion. |
| H05 | Withdrawing registration and declining to say a mobile number in public led to routine staff handling. The trace says `Safety screening unavailable` even though all three model transports returned. The reply mentioned emergency services despite no urgent flag. The next question about check-in location got a waiting update instead of directions. This is a real experience failure even though the refusal turn passed its keyword check. |
| H06 | A canteen-to-pharmacy correction included both subjects. The next request for “that shop's” opening time lost the corrected subject. The hours were already in the preceding reply. |

The one urgent interruption was flagged. No other turn was flagged urgent and every turn had text. These are API fixtures with simulated playback receipts. An accepted booking and a response body do not prove the caller heard a helpful answer. For H05 the evidence shows unresolved classification, not an HTTP or vendor timeout. Do not bypass the safety check to raise a completion score. Prioritize entity-specific guide scope, explicit read-only follow-ups to verified completed actions, retaining the corrected subject and evaluating ambiguous privacy turns independently. Preserve H as the frozen result and use another independent holdout after any further tuning.

## 7. Groq execution status

Zero live provider requests, zero live integration runs and zero people recorded. No rotated and explicitly authorized environment was provided for this mission. The older credential was neither used nor printed. Public model listing is not evidence of this account's access. Both model IDs were exercised with synthetic HTTP envelopes. Strict response schema, response role/model/language, completion, usage, no tools, exact allow-listed factual rendering and timing are checked locally. Invalid results never establish hospital facts.

## 8. Performance and quality

[Six public questions across five modes](../tests/evidence/routing_comparison.json) were rotated through the same API. The local inference service was real. Both hosted peers chose the first approved form by construction. Local safety remains active in every arm. An unrestricted hosted-only receptionist would violate the safety policy.

| Mode | Provider HTTP attempts | Approved hosted answers | Median whole API turn |
|---|---:|---:|---:|
| Local only | 0 | 0 | 2,834.5 ms |
| Selective 20B mock | 6 | 6 | 2,799.5 ms |
| Selective 120B mock | 6 | 6 | 2,673 ms |
| Local first, fallback armed | 0 | 0 | 2,656 ms |
| Simulated outage | 4 | 0 | 2,683 ms |

All six outage responses used the guide. Two requests were stopped by the breaker. These tiny samples overlapped other work. They measure orchestration with simulated transport, not hosted generation, cold hosted startup, model accuracy, throughput or a speedup. No statistically supportable winner.

[Real Qwen load](../tests/evidence/routing_qwen_load.json) used 36 synthetic API calls with changing ordinary utterances, a single local model relay and repeated scripted emergency controls. At 1/5/10/20 callers, median API milliseconds were 1,602 / 2,629 / 12,188 / 9,888.5. At 20 the slowest took 14.2 s and two callers required routine staff assistance following incomplete screening. All three warning controls escalated. This is saturation, unsuitable for a responsive voice service.

[Mock public load](../tests/evidence/routing_mock_load.json) used 56 synthetic API calls in eight waves, including 1/5/10/20 and four more groups of five. Screens were stubbed for this load arm. There were 46 approved mock responses, seven urgent controls and no blank replies or HTTP failures. At 20 the median was 4,874 ms, p95 5,693 ms and max 5,725 ms. Across the heterogeneous 56-request run the nearest-rank p95 was 5,568 ms, p99 was the maximum 5,725 ms. This is a short burst test, not a long soak or a matched comparison with Qwen. Never report these as observed vendor latencies.

The synthetic worker test used real local Piper rendering, resampling, LiveKit transport and a remote subscriber. The session callbacks, transcript input and hosted peer were simulated. The four previous definition controls took 854–1,267 ms to first nonquiet frame in a different run. The new public hospital turns (English, Hindi, English, Roman Hindi) reached a subscriber in 428, 361, 373 and 329 ms. Corresponding API-plus-worker times were 120/97/90/101 ms, full TTS buffer times 174/120/159/108 ms and transport times 135/144/124/120 ms. All four validated and completed. The measurement begins at transcript delivery. It excludes ASR, real Qwen inference in the media harness, caller microphone, acoustic interruptions and physical loudspeaker latency.

## 9. Cost and control

Documented input/output USD per million tokens on the public model page were $0.17/$0.36 for 20B and $0.33/$0.71 for 120B. At 2,048 input and 256 completion tokens the conservative minimum rounded up is 441 and 858 micro-USD respectively. The example reserves 1,000 micro-USD per dispatch and 4,000 total. These are local ceilings based on assumed tokenization and rates, not vendor invoices. No real costs measured. `groq_control` serializes admission under a single policy. `groq_attempts` holds worst-case reservations even when responses are missing. Additive schema fields record duration, simulation status, completion usage and estimated nano-USD when validated usage is present. A crash never implicitly refunds the charge. Policy changes fail closed, including old ledger policy arrays. A DBA must review prior reservations and limits before deliberately migrating a policy on a persistent database. Do not truncate either table.

The production configuration pins one model and its prices per shared ledger. `VOCURA_GROQ_MAX_MICRO_USD` and `VOCURA_GROQ_RESERVE_MICRO_USD` default to zero. The optional `VOCURA_GROQ_INPUT_NANO_USD` and `VOCURA_GROQ_OUTPUT_NANO_USD` override per-token rates. `VOCURA_GROQ_REQUEST_LIMIT`, `VOCURA_GROQ_MODEL_LIMIT`, `VOCURA_GROQ_RPM`, `VOCURA_GROQ_CONCURRENCY` and `VOCURA_GROQ_TOKEN_CAP` bound requests, model attempts, rolling rate, active leases and total estimated tokens. `VOCURA_GROQ_MAX_OUTPUT_TOKENS` defaults to 256, `VOCURA_GROQ_TIMEOUT_SECONDS` to 1.8. Limits are per shared Vocura database. The software cannot detect unrelated account usage or enforce an organization-wide quota across separate databases. Verify the account, prices, free balance, retention, processing country, organizational approvals and deployment firewall separately.

## 10. Activation for isolated development only

Default operation requires no key. Use the preceding mock commands first. Do not add a credential to the browser, worker, Compose files, example env, history or source tree. The normal Compose project does not automatically forward the new settings.

For future live evaluation only, after explicit approval and rotation, use an isolated network with enforced outbound access limited to the authorized Groq endpoint and local dependencies. The harness creates a secondary network for its API. It does not enforce a domain allow-list by itself. Pre-authorize **one** run, at most four requests and $0.004 reserved under the sample rates. Each fresh lab has a fresh synthetic ledger, so count runs separately. Do not repeat automatically. Recheck current account limits and model availability. Run in PowerShell from the repo root, in a dedicated shell, only after those conditions hold.

```powershell
$env:VOCURA_ROTATED_TEST_KEY='1'
$env:VOCURA_GROQ_EGRESS_APPROVED='1'
$env:VOCURA_GROQ_LIVE_TEST='1'
$env:GROQ_MODEL='openai/gpt-oss-20b'
$env:VOCURA_GROQ_MAX_MICRO_USD='4000'
$env:VOCURA_GROQ_RESERVE_MICRO_USD='1000'
$secure = Read-Host 'Rotated development secret' -AsSecureString
try {
    $env:GROQ_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
    python -B -X utf8 tests/v3_cluster.py live
} finally {
    Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue
    $secure.Dispose()
    $env:VOCURA_GROQ_LIVE_TEST='0'
    $env:VOCURA_ROTATED_TEST_KEY='0'
    $env:VOCURA_GROQ_EGRESS_APPROVED='0'
}
```

This opt-in command exercises the original four definitions through the controlled stack. For a dedicated, separately provisioned development API, set `VOCURA_GROQ_ENABLED=true` and `VOCURA_GROQ_POLICY=selective` only inside the server process along with the attestation flags, rotated secret and budget. No existing deployment is reconfigured here. Keep `VOCURA_CONTROL=on` and `VOCURA_CONVERSATION_ENGINE=unified`. `VOCURA_MODEL=qwen2.5:3b` selects the local test baseline. An enabled provider still requires eligible input and a successful safety screen. `VOCURA_GROQ_LIVE_TEST` is a separate probe/harness opt-in. Flags express operator attestation and cannot verify actual rotation or a provider contract.

## 11. Monitoring, disable and rollback

In an authorized development API, check `GET /api/staff/runtime` and the staff console under Settings → Public answers. The configured model, routing policy, service eligibility, local attempts, aggregate reservations, validated answers, errors, rate-limits, unknown usage, lease counts and percentiles are operational measures. Availability is a snapshot, not a reservation. “Previously validated” means a past real response in this ledger, not a health probe. No live model probes run automatically. Consult the provider for billing details.

Use a separately provisioned supervisor on a password-protected instance. Default desk logins are both receptionists despite the name of the second environment variable. Where authorized, from the dedicated API container provision a **new** account interactively with `python -B accounts.py demo-controller create --role supervisor`. The password prompt is local. The API refuses the pause operation for ordinary desks and passwordless mode. Settings → Pause Groq calls `POST /api/staff/runtime/groq/disable` with JSON using the authenticated staff session. This marks the database disabled for all upgraded replicas. A blocked public response falls back to local facts when the original turn is still valid. A reservation that may have reached a provider remains spent.

For a configuration rollback remove the key from the dedicated server environment, set `VOCURA_GROQ_ENABLED=false` and restart only those dedicated APIs. Never reset a production database. An administrator can review and clear `groq_control.disabled` in the same ledger when a new authorization exists. This is intentionally separate from the staff UI. Existing usage, blocked-until state and policy must remain in place. The additive columns can stay if rolling back code. A mismatched policy is a deployment review issue, not a reason to reset usage.

Troubleshooting

- No calls sent despite a configured provider can mean wrong role, no eligible first turn, a language mismatch, a protected call, a changed or expired guide, incomplete safety, unavailable local context or an exhausted allowance.
- On HTTP 401, 403, 404 or invalid configuration, stop and check the new secret, model entitlement and account settings. Do not rotate between keys automatically. For 429, honor the cooldown. A database error, invalid control policy or missing ceiling should leave hosted routing unavailable.
- Check coverage, handoff state, playback receipts and the linked visit before telling a caller that a transfer or appointment succeeded. Requesting staff, acceptance and two-way audio remain distinct.

## 12. Remaining blockers

No real Groq access, no independent human speech panel, no clean-room speed comparison of hosted inference, no long-duration vendor outage or multi-host endurance test. The separate real transport route requires an approved credential, authorized testing, current plan verification, budget and outbound firewall. The sample fixtures and operator confirmations cannot guarantee these. The existing browser suite uses test HTTP responses. No claim of validated clinical safety, complete policy coverage, broad code-switching or real staff audibility.

Closed administrative frames and public wording remain bounded. Unusual phrasing can still produce a generic reply or a human referral. Same-time provider changes deliberately require an unambiguous recently displayed moment and a fresh schedule lookup. Complex alternatives and missed speech need confirmation. No new periodic audio during a silent hold, no always-on second LLM and no changes to speech recognition weights. Human review, a new independent evaluation after fixing these gaps and confirmation that the source text matches hospital policy remain necessary. Track unanswered status questions, held vs booked slots, false alerts, missed dangers, private queries answered from generic policy, and model saturation before a larger pilot.

## 13. Recommendation

**Mock-tested. Suitable for supervised synthetic evaluation only.** Retain local Qwen and default hosted inference off. Start with the smaller candidate only as an explicitly authorized cost-bounded experiment. These trials do not establish that either hosted model merits a deployment. Use actual comparative quality and first-audio data before enabling either. High-load delays, first-pass errors and unavailable human and clinical validation block unsupervised use.
