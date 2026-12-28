param([ValidateSet("3","4")]$size)
$path='tests/qwen_v2'
if(!(Test-Path "$path/fixture.pcm.json")){
 docker exec "vqbench$size-voice-1" python -B /bench/fixture.py |Out-File "$path/fixture.pcm.json" -Encoding utf8
 if($LASTEXITCODE){throw 'fixture'}
}
python -B "$path/monitor.py" $size barge
if($LASTEXITCODE){throw 'barge failed'}
$from=(Get-Content "$path/barge$size.host.jsonl" -First 1|ConvertFrom-Json).at
docker exec "vqbench$size-api-1" python -B /bench/grab.py|Where-Object {($_|ConvertFrom-Json).at -gt $from}|Out-File "$path/barge$size.db.jsonl" -Encoding UTF8
if($LASTEXITCODE){throw 'barge results failed'}
