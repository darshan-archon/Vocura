# Text replay through the real /internal/turn entry point in the synthetic
# 3B fixture. Supply an evidence filename, then a NEW destination path.
param([Parameter(Mandatory=$true)][string]$Trace,
      [Parameter(Mandatory=$true)][string]$Out)
$ErrorActionPreference="Stop"
$OutputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=$OutputEncoding
if(Test-Path -LiteralPath $Out){throw 'Use a new destination'}
$tracePath=(Resolve-Path -LiteralPath $Trace).Path
$allowed=@("tests/field_eval/fresh.jsonl","tests/meaning_eval/open-first.jsonl","tests/meaning_eval/blind.jsonl","tests/meaning_eval/follow.jsonl","tests/meaning_eval/diagnostic.jsonl","tests/meaning_eval/fresh-final.jsonl","tests/meaning_eval/holdout.jsonl","tests/meaning_eval/voice-reference.jsonl","tests/meaning_eval/voice-caption-input.jsonl","tests/meaning_eval/voice-heard.jsonl")
if($tracePath -notin ($allowed | Where-Object {Test-Path $_} |ForEach-Object {(Resolve-Path $_).Path})){throw 'Synthetic traces only'}
$cases=@(Get-Content -LiteralPath $tracePath -Encoding utf8|ConvertFrom-Json)
$run="read"+[guid]::NewGuid().ToString("N").Substring(0,16)
$events=foreach($row in $cases){
    if ($row.case -notmatch '^[a-z0-9_-]+$' -or !$row.text){throw 'Invalid case'}
    @{($row.case)=$row.text}
}
$events+=foreach($key in ($cases.case|Select-Object -Unique)){@{($key)=$null}}
$events | ConvertTo-Json -Compress | docker exec -i vqbench3-api-1 python -B /bench/adaptive.py $run
if($LASTEXITCODE){throw 'Synthetic replay failed'}
$results=@(docker exec vqbench3-api-1 python -B /bench/adaptive.py $run export|ConvertFrom-Json)
if($LASTEXITCODE -or $results.Length -ne $cases.Length){throw 'Incomplete export'}
$results|ForEach-Object {
    $_|Select-Object case,text,answer,engine,language,ms,stage,booked,urgent,staff,topics,author,dispatch,expects,mode,contract,recovery|
        ConvertTo-Json -Depth 8 -Compress
} | Out-File -FilePath $Out -Encoding utf8 -NoClobber
