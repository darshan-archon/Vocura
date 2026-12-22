# Run on a private empty synthetic stage with a single available call seat.
param([Parameter(Mandatory=$true)][string]$Out)
$ErrorActionPreference='Stop'
if (Test-Path -LiteralPath $Out) { throw 'Choose a fresh output path' }
$worker='vocura-field-stage-voice-1'
if ((docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' $worker) -ne 'vocura-field-stage') {throw 'Wrong worker'}
foreach ($p in @('tests/context_eval/quiet.pcm.json','tests/field_eval/stage_media.py','tests/field_eval/room_trials.py')){
    docker cp $p "$($worker):/tmp/"
    if ($LASTEXITCODE) { throw 'Copy failed' }
}
docker exec -e PYTHONPATH=/app $worker python -B /tmp/room_trials.py prepare
if ($LASTEXITCODE) { throw 'Could not prepare audio' }
docker exec -e PYTHONPATH=/app $worker python -B -u /tmp/room_trials.py x:hi x:en x:mixed x:directory x:hindi y:hindi y:directory y:mixed y:en y:hi | Out-File -FilePath $Out -Encoding utf8 -NoClobber
if ($LASTEXITCODE) {throw 'RTC run failed'}
$rows=Get-Content $Out -Encoding utf8 | ConvertFrom-Json
if ($rows.Length -ne 40 -or ($rows | Where-Object { $_.error })) {throw 'Incomplete run, retain evidence'}
