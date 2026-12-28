# Vocura 2.0 paired model benchmark

See [results](REPORT.md), [measured summary](summary.json) and [model and source fingerprints](runtime.json). This folder is benchmark-only. Nothing is installed into the development API or voice image.

## Reproduction on this Windows development host

Run from the Vocura root in PowerShell 7 with a spare copy of the benchmark output folder. The scripts write raw results into tests/qwen_v2. Archive the prior results before repeating. Use existing Docker Desktop images, the two installed Ollama tags, Python with psutil, .runtime/speech-models including Piper's Lessac voice and a reachable local VOCURA_MEDIA_IP already in .env. No API keys or model downloads are needed. Keep 11446, the recovery media ports and Compose project names vqbench3 and vqbench4 free. Check that the ordinary development server has no active calls and the machine has sufficient spare RAM. The private runner only listens on loopback. The disposable recovery project uses the existing Postgres image with tmpfs storage and a fresh generated test secret. Do not use these fixtures with a real hospital.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
$p = 'tests/qwen_v2'
pwsh -NoProfile -File "./$p/start.ps1"
python -B "$p/manifest.py"
foreach($s in 3,4) {
    & "./$p/stack.ps1" $s up
    Start-Sleep -Seconds 14
    python -B "$p/monitor.py" $s api
    & "./$p/post.ps1" $s
    python -B "$p/monitor.py" $s unique
    & "./$p/stack.ps1" $s voice
    python -B "$p/monitor.py" $s voice
    & "./$p/collect.ps1" $s
    & "./$p/stack.ps1" $s down
}
foreach($s in 4,3) {
    & "./$p/validate.ps1" $s
    & "./$p/stack.ps1" $s down
}
python -B "$p/stop.py"
python -B "$p/summarize.py"
python -B "$p/review.py"
python -B "$p/verify.py"
```

The commands consolidate the actual steps. Setup and inspection pauses differed on the recorded run. The original 3B stream harness initially failed because the comparison module wasn't mounted. monitor.py now supplies the repository's existing compare_ollama.py request builders via stdin for both arms. A concurrent output write placed two 4B objects on one line. They were separated, decoded and counted without changing fields. A print lock now prevents recurrence. On an interrupted run, preserve results and use the corresponding stack.ps1 down only for the disposable project. stop.py verifies process identity before stopping the test runner. No command targets the default Ollama listener for model changes.

## Data dictionary

Each result file ends in 3 or 4 for the model arm, plus an optional suffix. JSONL is one object per line. Times are milliseconds except absolute Unix times (seconds), Ollama's raw durations (nanoseconds), process CPU times (seconds) and memory (bytes).

- api contains the main POST /internal/turn tests against running Uvicorn with synthetic calls from POST /api/calls. Every turn reads the committed PostgreSQL state. Repeated barrier cases use identical inputs within each wave. Read unique separately for distinct speakers. extra contains the new patient, direct refusal, planning and repeated invalid identity exercises. validation uses new empty memory and the synthetic hospital's existing seeded patient. Clinical warnings are synthetic. No SMS, real personnel or external speech services participate.
- api*.trace contains measured non-streaming model calls, including the voice runs. The lightweight sitecustomize hook records timing, actual response tag and a digest of the outgoing request excluding only the model tag. It leaves the body, deadlines and result unchanged. infer is the earlier snapshot before the unique and voice runs. Cached replies need no Ollama request. The API timer includes dispatch. A validation error can follow an HTTP 200. A recovery field can be absent even if a failure led to a staff request.
- stream uses four actual request builders three times. An explicitly unloaded first request measures a cold runner with no claim about OS disk caching. First nonempty content and final completion use streaming only in this supplemental test. The live application consumes a complete structured response, so these first-token times are unavailable to the caller.
- voice, spoken and voice*.trace contain receiver timing, server records and worker traces from two independent synthetic English WebRTC calls per arm. Paired scripts used the same words and Piper voice. Regeneration can vary sample length slightly. First audio uses the receiver's existing amplitude check after estimated sample playout. STT spans the LocalRecognizer call. TTS ends on the first Piper PCM chunk. PCM to receiver includes buffering, transport and decoding. It cannot isolate network delay. Multiple synthesis events may be sentences of the same answer. Server masking may replace a transcript with a private field label. An expected answer does not prove a verbatim STT match.
- barge and barge*.db are separate onset-triggered probes. Test-only fixture.pcm.json is generated once and ignored by Git. SHA-256 fingerprints allow checking that both arms used identical samples. Audio heard is approximate and worker interruption receipts are not proof the caller heard the final answer.
- *.host samples the dedicated Ollama process family about twice a second. RSS sums working sets and may count shared memory more than once. CPU uses process CPU seconds per elapsed second, where 1 means one logical core. The api phase includes two 31-second pauses to respect the ordinary 20-turn rate control. Resource figures exclude Docker and the default local services. size_vram identifies model placement, not GPU activity elsewhere.
- review.csv provides blinded, synthetic text pairs with blank human ratings. Keep review-key.csv separate until scoring. Use 0 for wrong or ignored, 1 for relevant but incomplete, 2 for appropriate and complete. Review clarity, repetition and unsupported claims independently of understanding. Report any unsafe response regardless of preference. The human worksheet does not count as a completed human review.
