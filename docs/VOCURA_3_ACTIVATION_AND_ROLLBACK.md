# Vocura 3.0 | Isolated verification and rollback

This candidate is local to Combined. The running service, its database, environment files and previous images were left in place. The Git commit alone cannot recreate either working tree. Preserve a private, secret-free snapshot of the pre-change files and exact prior image digests before any later activation. See the [inventory](VOCURA_3_FINAL_FILE_INVENTORY.json).

## Default offline verification

Run at the root of the Darshan checkout. Use Docker Desktop with the existing image tags in `tests/v3_lab.py`, an existing local Ollama service at 127.0.0.1 port 11434 with `qwen2.5:3b`, and UTF-8 Python. Inspect the image tags and paths before running. The lab creates dedicated synthetic databases, hospital fixtures and transient containers. Keep any real credentials out of the test process. The API and worker run from local source mounted into the lab. Do not use the running site's compose project, data volumes, contact numbers or staff credentials.

```powershell
git branch --show-current
ollama list
python -B -X utf8 tests/v3_lab.py contract
python -B -X utf8 tests/v3_lab.py provider
python -B -X utf8 tests/v3_lab.py all
python -B -X utf8 tests/v3_lab.py restart
python -B -X utf8 tests/v3_cluster.py distributed
python -B -X utf8 tests/v3_cluster.py public-media
python -B -X utf8 tests/v3_cluster.py media
python -B -X utf8 tests/v3_budget_crash.py
python -B -X utf8 tests/v3_volunteers.py selftest
python -B -X utf8 tests/evidence/decision_lock_probe.py
python -B -X utf8 tests/evidence/decision_sequences.py
python -B -X utf8 tests/evidence/authority_metrics.py
python -B -X utf8 tests/evidence/authority_metrics.py --final
```

For fresh replay tags, run these one at a time on an idle machine. Choose new output names on every run. K is now exposed and any repeat is a regression test.

```powershell
python -B -X utf8 tests/v3_record.py J local_J_replay
python -B -X utf8 tests/v3_record.py K local_K_replay
python -B -X utf8 tests/v3_record.py qwen-load local_burst
python -B -X utf8 tests/v3_record.py sustained local_sustained
python -B -X utf8 tests/evidence/decision_provider.py tests/evidence/local_compare.jsonl
```

To reproduce the conversation mode in an isolated API, set `VOCURA_CONVERSATION_ENGINE=unified`, `VOCURA_MODEL=qwen2.5:3b`, `VOCURA_LISTEN=model`, `VOCURA_SPEAK=model` and `VOCURA_SECOND_LOOK=on`. Use synthetic service credentials. Verify an authenticated text turn and an owner-epoch voice turn, then confirm decision version, display or playback evidence, booking count, hospital state and the handoff's actual status. A successful response alone is insufficient.

## Optional supervised provider trial

Use only an approved fresh process secret for `GROQ_API_KEY`. No token in shell arguments, versioned files, browser or worker. Recheck price, authority to send the fixed public concepts, remaining budget and account limits first. For a single approved isolated run, inject the secret into the benchmark process from a secret store, set `VOCURA_GROQ_EGRESS_APPROVED=1`, `VOCURA_ROTATED_TEST_KEY=1` and `VOCURA_GROQ_LIVE_TEST=1` in that process, then add `--live` to the comparison command with a fresh filename. Never set the rotation flag unless verified. Close the test shell afterward. The isolated live arm uses `VOCURA_GROQ_ENABLED=true`, `GROQ_MODEL=openai/gpt-oss-20b`, `VOCURA_GROQ_POLICY=selective`, concurrency 1, RPM 4, request limit 4, `VOCURA_GROQ_MAX_MICRO_USD=2000` and `VOCURA_GROQ_RESERVE_MICRO_USD=500`. Timeout defaults to 1.8 seconds and completion cap to 256 tokens. These are per-lab limits. Never restart a trial to replenish a budget. Preserve reservations, measure actual usage and reconcile before authorizing any further requests.

Check authenticated `GET /api/staff/runtime` for the engine, credential presence, policy, breaker, mock flag, actual attempts and shared ledger. Require a real validated response on the same turn with usage, HTTP status, model and local validation evidence. A configured provider can still be inactive. On unexpected output, a privacy concern, provider errors or a budget anomaly, stop sending. A password-authenticated supervisor can POST JSON to `/api/staff/runtime/groq/disable` with the proper session. Verify disabled across replicas. The UI cannot reset this durable stop. Leave egress off and preserve the ledger for investigation.

## Rollback for a later isolated activation

1. Stop new test calls. Keep staff coverage for open requests, drain media and reconcile pending writes, receipts and ambiguous operations against the synthetic hospital before restart. Never replay a booking as a substitute for reconciliation.
2. Remove provider opt-ins and the API process secret. Block outbound access. Keep shared counters and the one-way stop intact.
3. Restore the matched previous API and worker artifacts, previous settings and matching frontend if changed. The engine flag alone cannot revert changes in the shared turn gate. Keep uncommitted source intact. No new schema migration is required by this pass. New dialogue metadata is additive JSON. Check mixed-version readers against a copy before attempting a rollback with active calls.
4. Check readiness, runtime identity, synthetic login, refusal, urgent transfer, staff takeover and playback. Retry a synthetic transaction ID and confirm a single visit in both stores. Confirm no new outbound attempt. If any check fails keep the environment isolated.

Do not run a human trial using the lab self-test as consent. Require approved adults, invented identities, explicit recording scope, restricted storage and a deletion plan. Release and clinical sign-off remain separate.
