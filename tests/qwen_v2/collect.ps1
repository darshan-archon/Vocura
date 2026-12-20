param([ValidateSet("3","4")]$size)
$base='tests/qwen_v2'
$from=(Get-Content "$base/voice$size.host.jsonl" -First 1|ConvertFrom-Json).at
docker exec "vqbench$size-api-1" python -B /bench/grab.py|Where-Object {($_|ConvertFrom-Json).at -gt $from} |Out-File "$base/spoken$size.jsonl" -Encoding UTF8
if($LASTEXITCODE){throw 'spoken'}
foreach($service in 'api','voice'){
 docker logs "vqbench$size-$service-1" 2>&1 |ForEach-Object {
  if("$($_)" -match '^BENCH (\{.+\})$'){$Matches[1]}
 } |Out-File "$base/$service$size.trace.jsonl" -Encoding UTF8
}
