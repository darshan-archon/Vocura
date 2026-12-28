# Same hashed quiet PCM and release isolation as verify_calls.ps1.
param([ValidatePattern('^[a-zA-Z0-9_-]{1,40}$')][string]$Label="rerun-$([guid]::NewGuid().ToString('N').Substring(0,8))")
$ErrorActionPreference = "Stop"
$dest = Join-Path $PSScriptRoot "switch_$Label.jsonl"
$server = Join-Path $PSScriptRoot "switch_$Label.server.jsonl"
if ((Test-Path $dest) -or (Test-Path $server)) {throw "Choose a fresh label"}
if (!(Test-Path "$PSScriptRoot/quiet.pcm.json")) {throw "Run verify_calls.ps1 first"}
& "$PSScriptRoot/stack.ps1" 3 up
try {
    & "$PSScriptRoot/stack.ps1" 3 voice
    foreach ($trial in 1,2) {
        $output = docker exec vqbench3-voice-1 python -B -u /bench/quiet.py switch
        if ($LASTEXITCODE -or !$output) {throw "Switch run failed"}
        $output | Add-Content -LiteralPath $dest -Encoding utf8
    }
    $turns = docker exec vqbench3-api-1 python -B -u /bench/grab.py
    if ($LASTEXITCODE -or !$turns) {throw "Could not verify committed turns"}
    $turns | Set-Content -LiteralPath $server -Encoding utf8
} finally {
    & "$PSScriptRoot/stack.ps1" 3 down
}
