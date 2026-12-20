# Follow-up functional checks only. Uses fresh test DBs and the same two tags.
$ErrorActionPreference = 'Stop'
$base = 'tests/qwen_retest'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
python -B "$base/prepare.py"
if ($LASTEXITCODE) {throw 'Preparation failed'}
& "./$base/start.ps1"
if ($LASTEXITCODE) {throw 'Private Ollama startup failed'}
try {
    foreach ($size in 3,4) {
        & "./$base/stack.ps1" $size up
        try {
            Start-Sleep -Seconds 14
            docker exec "vqbench$size-api-1" python -B -u /bench/followup.py run | Out-File "$base/followup$size.jsonl" -Encoding utf8
            if ($LASTEXITCODE) {throw "Replay failed on $size"}
        } finally {
            & "./$base/stack.ps1" $size down
        }
    }
} finally {
    python -B "$base/stop.py"
    if ($LASTEXITCODE) {throw 'Private runner cleanup failed'}
}
python -B "$base/followup.py" check
if ($LASTEXITCODE) {throw 'Inspect clinical and conversation outcomes'}
