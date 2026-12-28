# Use a fresh isolated fixture only. Does not build or change the live stack.
param([ValidatePattern('^[a-zA-Z0-9_-]{1,40}$')][string]$Label="trial-$([guid]::NewGuid().ToString('N').Substring(0,8))")
$ErrorActionPreference = 'Stop'
foreach ($group in @("voice","spoken","booking","audit")) {
    if (Test-Path "$PSScriptRoot/$($group)_$Label.jsonl") { throw 'Choose a new run label' }
}
if (Test-Path "$PSScriptRoot/voice_$Label.trace.jsonl") { throw 'Choose a new run label' }
function Save-CallEvidence {
    param([string]$Group,[string]$Service,[string[]]$Arguments)
    $path = "$PSScriptRoot/$($Group)_$Label.jsonl"
    if (Test-Path $path) { throw "Choose a new run label to preserve $path" }
    $lines = docker exec "vqbench3-$Service-1" python -B -u @Arguments
    $code = $LASTEXITCODE
    if ($lines) { $lines | Set-Content -LiteralPath $path -Encoding utf8 }
    if ($code -or !$lines) { throw "Incomplete evidence for $Group" }
}
& "$PSScriptRoot/stack.ps1" 3 up
try {
    & "$PSScriptRoot/stack.ps1" 3 voice
    if (!(Test-Path "$PSScriptRoot/quiet.pcm.json")) {
        $samples = docker exec vqbench3-voice-1 python -B /bench/quiet.py synth
        if ($LASTEXITCODE -or !$samples) { throw 'PCM generation failed' }
        $samples | Set-Content "$PSScriptRoot/quiet.pcm.json" -Encoding utf8
    }
    Save-CallEvidence voice voice @("/bench/quiet.py","voice")
    Save-CallEvidence spoken api @("/bench/grab.py")
    docker logs vqbench3-voice-1 2>&1 | Where-Object { $_ -like 'BENCH *' } |
        ForEach-Object { $_.ToString().Substring(6) } |
        Set-Content "$PSScriptRoot/voice_$Label.trace.jsonl" -Encoding utf8
    Save-CallEvidence booking api @("/bench/booking_check.py")
    Save-CallEvidence audit api @("/bench/matrix.py","audit")
} finally {
    & "$PSScriptRoot/stack.ps1" 3 down
}
