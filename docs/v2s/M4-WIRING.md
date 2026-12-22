# M4 part 2: wiring the routers in

Part 1 added `services/api/reception/{model_router,providers}.py` and `services/voice/engine/speech_router.py`. Nothing calls
them yet. Line numbers were read while M3 was still changing these folders, so find each site by its name.

## Build once, in `services/api/main.py` (startup)

```python
registry = providers.Registry(providers.OllamaLocal(model_gate, verify=knowledge.ollama_tls))
router = model_router.Router(registry, model_router.Settings.read(os.environ, registry))
# VOCURA_DIALOGUE_MODEL changes only the dialogue planner, and only names an Ollama model:
dialogue = router
if router.settings.llm_provider == "ollama":
    dialogue = model_router.Router(registry, dataclasses.replace(router.settings, llm_model=dialogue_tools.model()),
                                   ledger=router.ledger)
```

Put these in a small new module (for example `services/api/models.py`) so `knowledge` and `dialogue_tools` do not import `main`.
The adapter takes `model_gate` as an argument, so `reception/` imports no HTTP client and the isolation test
`test_reception_shadow.IsolationTests` needs no change. The gate stays the only queue, turn budget and breaker.

One helper replaces the direct calls. Callers catch `httpx.HTTPError` and `ValueError`, not `providers.Failed`:

```python
def ask_model(router, role, system, user, schema, tokens):
    try:
        result = router.send(providers.Request(role, ({"role": "system", "content": system},
            {"role": "user", "content": user}), schema=schema, max_tokens=tokens))
        return result.value, result.outcome
    except providers.Failed as failed:
        if failed.code == "bad_response":
            raise ValueError(failed.code) from None
        raise model_gate.Unavailable(failed.code) from None
```

## Call sites

Wire in this order, testing each with the model down: `booking_intent`, `pick`, `draft`, then the cache key.

| Site | Today | Replacement |
|---|---|---|
| 1. `main.py:952` `booking_intent` | `model_gate.chat`, `"qwen3.5:4b"` | `ask_model(router, "classify", PROMPT, text, "json", 96)`, then `["intent"]` and the label check |
| 2. `knowledge.py:153` `pick` (model on 157) | same | `ask_model(router, "select_evidence", PROMPT, json.dumps(...), selection, 8)`; keep the int check |
| 3. `dialogue_tools.py:132` `draft` | `model_gate.chat`, `model()` | `ask_model(dialogue, role, ...)`; keep its `turn_budget` wrapper |
| `dialogue_tools.py:197` `propose` | calls `draft` twice | pass role `"clarify"` (35 tokens) and `"plan"` (25 or 45) |
| `dialogue_tools.py:21-27` `MODELS`, `model()` | own allow-list | keep only to build `dialogue` |
| 4. `model_memory.py:33` `MODEL`, `:109` `key` | constant in every digest | first part becomes `model_router.cache_identity(provider, model, VERSIONS[purpose], schema, "", "")`; evidence stays appended |
| `model_memory.py:148` `ask` | memory hit | call `router.cache_hit()` where `recall` returns an answer |
| `main.py:128` `model_gate.warm` | default `qwen3.5:4b` | in the thread: `router.send(providers.Request("warm"))`, then log `router.check_ready()` |
| `main.py` metrics and health (near 739) | `model_gate.snapshot()` | add `dict(router.counters)` and the last `check_ready()` list |

Never exit at startup because Ollama is missing: the desk must still come up and hand calls to staff. `check_ready()`
returns the providers that are not ready; log it and expose it. It asks `GET /api/tags`, which the stand-in models in the
tests (POST only) do not serve, so they will show as not ready and must keep working.

Do not learn an answer that came from a fallback, because the cache key names the primary provider. Add
`model_memory.Unlearned(value)`: `model()` returns it when the outcome is `"fallback"`, `screen` checks its `.value` and
passes it to followers, and `ask` returns the value without calling `learn` (as it does for `SharedIntent`).

`compose` has no call site until M6. `model_memory.warm` (line 205) goes through `booking_intent`, so it needs no change.

Environment: add `V2S_LLM_PROVIDER`, `V2S_LLM_MODEL` and both cost caps (0) to the `api` service in `compose.yaml` (near
line 93), and `V2S_STT=local`, `V2S_TTS=local` to `voice` (near line 155). Pass `V2S_REMOTE_SERVICES:
${V2S_REMOTE_SERVICES:-}` to both and leave it unset in `.env.example`: empty means none to the routers, and only a lab
that writes `none` gets the voice refusal below. Each service accepts only remote names it registers.

## Voice worker

`speech_router.py` holds settings, readiness and the local adapter. Managed speech adapters, with their policy gate, spend
and health, wait for Phase 2.

1. In `worker.py`, inside `if __name__ == "__main__":` where `check_startup()` is called (near line 667):

   ```python
   speech_router.Settings.read()
   provider = check_startup()
   if os.environ.get("V2S_REMOTE_SERVICES") == "none" and provider in ("sarvam", "hybrid"):
       raise ProviderError("V2S_REMOTE_SERVICES=none needs STT_PROVIDER=local.")
   ```

   Keep it inside the existing `try`, so it exits with that message. The test is for the literal `none`: the original demo
   leaves the variable unset and keeps its `STT_PROVIDER=sarvam` default.
2. Keep `speech_providers` (`worker.py:79`) and `take_models`. `AgentSession` consumes LiveKit STT and TTS objects, so the
   adapter's `recognize` and `synthesize` are for the isolated integration run until the M5 event path.

## Spend table (proposed; not in `schema.sql`)

```sql
CREATE TABLE IF NOT EXISTS spend_ledger (
    request_id text PRIMARY KEY,          -- the bare request id (amount 0), or request:provider:key index
    call_id text NOT NULL,
    day date NOT NULL DEFAULT current_date,
    amount bigint NOT NULL CHECK (amount >= 0),  -- micro-units: reserved, then actual
    overrun bigint NOT NULL DEFAULT 0,    -- billed above the reservation; any row above 0 blocks remote calls
    settled boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS spend_ledger_day ON spend_ledger (day);
CREATE INDEX IF NOT EXISTS spend_ledger_call ON spend_ledger (call_id);
```

`reserve`: one short transaction of its own (never the turn's) holding `pg_advisory_xact_lock`, both sums and the overrun check, then insert.
`settle` and `release` touch only rows with `settled = false`. If this lives under `reception/`, add the table to `TABLES`
for `test_the_package_writes_only_its_own_tables`. It is needed before any real remote provider: today's ledger is per
process, resets on restart, and the two services would each get the full daily cap.

## Risks

- **Existing cloud speech bypasses the API's gate.** `STT_PROVIDER=sarvam` (the Compose default) and `hybrid` send audio
  unless the lab writes `V2S_REMOTE_SERVICES=none` and the voice check above is in place. Claim "no egress" only then.
- Changing the digest material empties the fast-answer memory once. Run `model_memory.py warm` after deploy.
- A forgotten `providers.Failed` translation turns "staff fallback" into a 500. Test each site with the model down.
- Existing tests that patch `httpx.post` still reach the gate. Tests that stub `booking_intent`, `pick` or `draft` by name
  keep working only if those names stay.
- Model version is the Ollama tag. A re-pulled tag with new weights keeps old answers; bump `VERSIONS` or add the digest.
- `warm` cannot fail (`model_gate.warm` swallows errors); `check_ready` is the readiness check. It does not check memory
  headroom or locale.
- A call that turns private must be reported through `Request.policy`, a function read before every send. A missing or
  failing one denies remote.
