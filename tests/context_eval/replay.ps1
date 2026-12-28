# Run from the repository root after starting the isolated 3B stack.
# Every batch uses a different call set. Never append to an earlier trial.
param([ValidatePattern('^[a-zA-Z0-9_-]{1,40}$')][string]$Label="trial-$([guid]::NewGuid().ToString('N').Substring(0,8))",
      [ValidateSet('suite','replay','followups','phrasing','returning','everyday','holdout','independent','blind')][string[]]$Modes=@('replay','suite','followups','phrasing'))
$ErrorActionPreference = 'Stop'
$names = @{suite="cases";followups="followups";replay="adaptive";phrasing="phrasing";returning="returning";everyday="everyday";holdout="held";independent="independent";blind="blind"}
foreach ($mode in $Modes) {
    $run = "$Label-$mode"
    $dest = Join-Path $PSScriptRoot "$($names[$mode])_$Label.jsonl"
    if (Test-Path -LiteralPath $dest) { throw "Evidence already exists in $dest. Use a fresh label." }
    docker exec vqbench3-api-1 python -B /bench/adaptive.py $run $mode
    if ($LASTEXITCODE) { throw "Failed $mode" }
    $lines = docker exec vqbench3-api-1 python -B /bench/adaptive.py $run export
    if ($LASTEXITCODE -or !$lines) { throw "Failed export of $mode" }
    $lines | Set-Content -LiteralPath $dest -Encoding utf8
    Write-Output "Saved $($lines.Count) turns to $dest"
}
