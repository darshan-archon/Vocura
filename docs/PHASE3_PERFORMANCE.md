# Phase 3 performance and takeover reliability

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

13 December 2026 · integration baseline `b8d8034` · native Windows demo with synthetic records

The earlier [validation run](PHASE3_VALIDATION.md) measured a 9.37 s median for 18 guide turns while other tests ran. Repeating the same questions and ordering during concurrent tests after this change gave **6.54 s**, with the correct source and language on **18/18**. Background load was variable. The separately instrumented comparison below is the better estimate of the change.

## Guide timing

We measured a warmed instance of Ollama 0.40.22 running `qwen3.5:4b` with a 4,096-token context and partial GPU placement. Each run used a new PostgreSQL schema, one unmeasured intent warm-up and the same ordered set of public questions from `test_hospital_guide.PROBES`. Each question started a fresh call through FastAPI TestClient and `/internal/turn`. The expected key and language were checked against the actual persisted source, outside the timed interval. Neither timed run included speech, a network hop from a phone, or a concurrent test suite.

| Component, median over 18 turns | Before | After |
|---|---:|---:|
| API turn | 6,583 ms | 5,810 ms |
| PostgreSQL ranked retrieval and conflict query execution | 16.53 ms | 27.23 ms |
| Guide input processing, row materialization, filtering and prompt preparation | 0.32 ms | 0.46 ms |
| Intent request, HTTP send to response | 2,103 ms | 2,697 ms |
| Passage selection request, HTTP send to response | 3,594 ms | 2,786 ms |
| Remaining API work, including client setup, routing, writes and TestClient | 1,005 ms | 214 ms |
| Ollama model loading, both requests combined | 11.90 ms | 32.44 ms |
| Ollama prompt evaluation | 3,931 ms | 3,970 ms |
| Ollama generation | 1,502 ms | 1,231 ms |
| Prompt tokens per turn | 466 | 398.5 |
| Output tokens per turn | 13 | 8 |

The [paired observations](phase3-guide-latency.csv) include each fixture. The last five rows use [Ollama response metrics](https://docs.ollama.com/api/chat) inside the two HTTP spans. Medians are independent and cannot be added. One complete facility question follows the existing deterministic path and has zero intent time. Prompt preparation includes Python processing between guide entry and the selector call, less the two database executions. The profiler uses the real classifier and selector.

The paired median fell **11.7%**. English went from 6.55 to 5.55 s, Hindi from 7.26 to 5.94 s and Hinglish from 6.17 to 5.95 s. Three individual turns were slower. Both runs passed all six topics in all three language variants. The fixed set is small and was used during development. The same protocol under concurrent tests gave a 30% lower median than the historical run. Neither observation establishes a production latency bound.

### What changed

- The selector now returns one constrained integer. Qwen still sees the full approved passages. Zero, invalid types, out-of-range values and unreadable responses abstain. The API still checks conflicts, validity and language, returns the exact approved text and records the source. Intent classification, emergency precedence, protected workflows and the provider are unchanged.
- The API reuses a verified TLS context. In eight local HTTPX client constructions per variant, median setup fell from 367.53 ms to 0.12 ms. Clients, cookies and patient responses remain isolated. Restart the service to reload trust-store changes. The worker creates its TLS context at startup before handling live media.
- Prompt evaluation is still the largest cost. Shortening the selector reduced token count but prompt evaluation time did not improve in this sample. The unchanged intent classifier also ran slower. No clinical screening was skipped to save time. No static answer cache or model change was introduced.

Two general preparation questions returned a valid general checklist. The two unsupported enquiries about a helicopter landing pad and a monthly parking pass both abstained. The English and Hindi journey replays passed with real Qwen on applicable turns. Deterministic commands do not require inference.

## Takeover under load

`services/voice/check_interruption.py` uses a real LiveKit server, the normal patient call and supervisor takeover API, an AgentSession, and a continuous synthetic tone. A simulated HTTP reply stays pending during microphone publication. This isolates a delayed backend response without real patient data or speech providers. Each sample starts a fresh process and room. The measured time starts just before staff publication. The reply is released after the speech handle is interrupted. The test requires at least 500 ms of quiet at the end of a one-second observation window following interruption. It does not impose a 500 ms deadline from publication.

| Run | Client ready (ms) | Interrupted (ms) | Last audible frame (ms) | Quiet (ms) | Result |
|---|---:|---:|---:|---:|---|
| Before 1 | 438 | 458 | 441 | 1,034 | Pass |
| Before 2 | 2,678 | 3,434 | 3,499 | 959 | Pass |
| Before 3 | 4,211 | 4,701 | 5,371 | 425 | Fail |
| After 1 | 3 | 185 | 340 | 846 | Pass |
| After 2 | 14 | 252 | 573 | 681 | Pass |
| After 3 | 9 | 254 | 444 | 829 | Pass |

Client readiness includes scheduling and construction before entering the simulated POST. Synchronous trust-store loading on the audio event loop delayed processing of track events. The probe reproduced the silence failure with overlapping local workloads. Moving initialization out of the loop removed that specific delay. We cannot attribute the original prerecorded-speech failure solely to that mechanism. The new runs used the same overlap scenario with varying machine load, including other API and inference runs. This is a single-machine test with a shared event loop. Recheck on two physical devices under load.

A second failure was independent of latency. If staff took over and handed back while a response was delayed, the previous response could play on the resumed call. A takeover counter now invalidates those responses and suppresses stale turn retries and pause-detector changes. It does not undo an already committed database operation. Two unit regressions exercise those cases.

### LiveKit cleanup

Temporary handle tracing with Python LiveKit 1.2.1 and Agents 1.9.1 mapped all three warnings in one phone and interruption replay to remote audio tracks constructed in `rtc/room.py` on track subscription and later disposed from `FfiHandle.__del__`. The audio stream and source handles had separate explicit close paths. Requesting explicit unsubscription before disconnect still produced warnings (four in the paired diagnostic replay). The loaded baseline also logged one publisher negotiation error during close. The simulated carrier still closed the call and the API rejected subsequent turns.

The native handle warning remains unresolved. The trace does not prove the absence of a resource leak. We did not suppress SDK logs, alter private SDK internals in the application or change the pinned worker dependency. Check sustained room turnover and compare SDK versions on the credentialed host before production sign-off.

## Regression evidence

- All 185 API tests passed in 534.579 s, as did 105 routing fixtures (22 urgent), 24 voice unit tests and the live-model booking check. The API run included the expected synthetic visit 404s, email retry warning and Starlette test client deprecation warning.
- The final Chrome replay passed seven LiveKit tone directions (104–212 ms). It used real media, synthetic microphones and text turns. Nurse mute showed loss in 1.38 s, unmute reconnected in 2.45 s, and leaving triggered fallback in 17.26 s.
- The simulated signed phone bridge passed both audio directions, hangup, unsigned request rejection and ticket reuse rejection. The separate prerecorded media probe interrupted in 92 ms with the last audible frame at 221 ms. The SDK cleanup warnings remained visible.

## Reproduction

Use the [host setup and account instructions](PHASE3_VALIDATION.md#credentialed-windows-host). Keep credentials in the local environment. To measure the baseline, use a separate clean checkout of `b8d8034` and copy just `services/api/check_guide_latency.py` and `services/voice/check_interruption.py` from this revision into the matching directories. Use the same model, machine, terminal environment and workload on both revisions. Run the API checks from `services/api` with the existing PostgreSQL test environment loaded.

```bash
export OLLAMA_URL=http://127.0.0.1:11434 PYTHONUTF8=1
python check_guide_latency.py
python check_booking.py
python check_bilingual.py
python check_routing.py
python -m unittest discover -q
```

From `services/voice` in the voice environment run `python -m unittest discover -q`. For the timed media probe use a disposable API and isolated LiveKit server **without an auto-dispatched voice worker**. Set `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `TEST_API_URL`, `SERVICE_TOKEN`, `TEST_SUPERVISOR_LOGIN` and `TEST_SUPERVISOR_PASSWORD` locally. Run `python check_interruption.py` three times under the same load. The local Windows fixture supplied those settings and started disposable servers. The probe creates and ends a synthetic call on each invocation.

With the normal credentialed Compose stack running, use `docker compose exec -T voice python check_speech.py` to record Bulbul time to first audio and complete synthesis, then buffered Saaras transcription. Use `check_journey.py` for separate caller-to-agent estimates. Sarvam timings and real handset audio remain unmeasured here. The native runs do not verify the Docker image.
