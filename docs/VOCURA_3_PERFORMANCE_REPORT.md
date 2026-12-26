# Vocura 3.0 | Where the time goes

## What was measured

The [summary](../tests/evidence/authority_summary.json) and [recomputation script](../tests/evidence/authority_metrics.py) compare preserved context runs (`0de258d14345`) with the first decision candidate (`5bee4b99f1ac`). These numbers precede the follow-up warning and Hindi changes. These are individual runs on the local Docker and Ollama host. Qwen2.5 3B was observed on GPU with 4,096 context. No isolated GPU profiler or new driver measurement. Local Ollama requests use a serialized host relay with one model place, a finite queue and screen priority. Application time is from submission of a transcript to the HTTP response through the ASGI test client. It excludes call admission, transcription, network travel to a real patient, synthesis and playback. Queue and inference columns sum spans within each turn and then take percentiles across turns, including turns using no inference. Percentiles cannot be added. A missing span is not evidence that work cost zero.

## Burst results

One wave per size, in order. Distinct payment questions with a family member mentioned, plus one explicit warning for each wave larger than one. Milliseconds in **median / p95 / p99 / maximum** order. Nearest-rank tails are often the maximum at these sizes.

| Run | Calls | API | Model queue | Inference | Dispatches | Screen errors |
|---|---:|---|---|---|---:|---:|
| Prior | 1 | 1461 / 1461 / 1461 / 1461 | 0 / 0 / 0 / 0 | 1381 / 1381 / 1381 / 1381 | 1 | 0 |
| Prior | 5 | 1929 / 4079 / 4079 / 4079 | 876 / 2863 / 2863 / 2863 | 958 / 1104 / 1104 / 1104 | 4 | 0 |
| Prior | 10 | 4870 / 9150 / 9150 / 9150 | 3710 / 8108 / 8108 / 8108 | 967 / 1444 / 1444 / 1444 | 9 | 0 |
| Prior | 20 | 7291 / 13939 / 14313 / 14313 | 6157 / 12940 / 13210 / 13210 | 773 / 1034 / 1612 / 1612 | 16 | 3 |
| Decision | 1 | 1015 / 1015 / 1015 / 1015 | 0 / 0 / 0 / 0 | 917 / 917 / 917 / 917 | 1 | 0 |
| Decision | 5 | 1651 / 3067 / 3067 / 3067 | 772 / 2234 / 2234 / 2234 | 705 / 779 / 779 / 779 | 4 | 0 |
| Decision | 10 | 3746.5 / 7439 / 7439 / 7439 | 2750.5 / 6473 / 6473 / 6473 | 754.5 / 962 / 962 / 962 | 9 | 0 |
| Decision | 20 | 6199.5 / 13013 / 13832 / 13832 | 5194.5 / 11957 / 12689 / 12689 | 767.5 / 956 / 1016 / 1016 | 17 | 2 |

[Prior](../tests/evidence/context_burst.json) · [decision](../tests/evidence/authority_burst.json). No HTTP failure or inference timeout in the decision burst. Two 20-call screens were refused as busy. Both received a narrow payment-method answer, without a write or hosted dispatch. No full safety-screen success is claimed for those turns. All three scripted warnings produced urgent handoffs. The maximum warning API time was 149 ms versus 257 ms previously. These three identical cues say little about less explicit warnings.

At 20 callers, the decision run's p95 DB admission was 207 ms and the p95 call lock span was 16 ms, compared with 11,957 ms in the model queue. The earlier run lacks matching DB spans. The admission timer includes opening the database connection. The lock span measures the acquire statement, not total time holding a lock. The main measured bottleneck here is serialized inference admission. Existing prioritization, deferral outside the call transaction, speculative cancellation and bounded admission remain. The queue is per process. Strict cross-process fairness and cancellation of an already running Ollama decode are unproven. Additional API replicas without coordinated inference admission can increase pressure.

## Twelve consecutive waves of five calls

[Prior](../tests/evidence/context_sustained.json) · [decision](../tests/evidence/authority_sustained.json). Each wave includes four routine public questions and one explicit emergency. One ordinary input per wave sets the interruption flag. This is a short repeated arrival test, not an extended soak or live microphone interruption.

| Run | Calls | API | Ordinary API | Queue | Inference | Local dispatches |
|---|---:|---|---|---|---|---:|
| Prior | 60 | 3070 / 5777 / 6226 / 6226 | 3725 / 5862 / 6226 / 6226 | 2041 / 3403 / 3793 / 3793 | 1027 / 2446 / 2857 / 2857 | 74 |
| Decision | 60 | 2682.5 / 5109 / 5417 / 5417 | 3635 / 5356 / 5417 / 5417 | 1670 / 3018 / 3361 / 3361 | 920.5 / 2153 / 2194 / 2194 | 75 |

All 60 returned text with zero HTTP errors or unavailable screens. The 12 explicit warnings went to urgent handoff in at most 100 ms of API time, versus 83 ms previously. No routine caller was handed off. That does not establish answer quality. The p95 for the 48 routine answers decreased about 8.6% in this pair of runs and still exceeded the three-second first-audio target before synthesis. The small observed difference could include machine or warmup variation. J used 51 local dispatches versus 71 previously, but changed traffic, test overlap and cache conditions preclude attributing a speedup to code alone. Do not present these results as a hosted speedup.

## Other independent measurements

[Suite, two-replica and media evidence](../tests/evidence/authority_validation.json). The separate HTTP department exercise, without live model throughput, had 0 failures in 260 requests at concurrency 20, 12.74 requests/s, p95 760.52 ms, peak 24 DB sessions and up to 18 sampled sessions waiting for a lock. A sample is not proof of a particular lock owner. Inspect transaction scope and lock wait events with realistic mixed traffic before scaling.

| Controlled media path | Samples | Worker API ms | Piper buffer ms | Transport ms | First remote audio ms |
|---|---:|---:|---:|---:|---:|
| Public information | 4 | 291–348 | 286–461 | 101–124 | 678–895 |
| Definitions | 4 | 290–714 | 557–1021 | 90–154 | 937–1,872 |

These use real local speech synthesis and LiveKit transport, with injected English and Hindi text, mocked session callbacks and simulated provider responses. No STT measurement, Hinglish recording, patient listening test or end-to-end p95 under load. A received audio frame does not prove intelligibility. These measurements must not be combined with the unrelated burst timings. The next latency test needs timestamped speech endpoints, real receivers, sustained mixed calls and verified answers per turn.
