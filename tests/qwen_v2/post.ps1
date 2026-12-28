param([ValidateSet("3","4")]$size)
$ErrorActionPreference='Stop'
$base='tests/qwen_v2'
docker exec "vqbench$size-api-1" python -B -u /bench/extra.py|Out-File "$base/extra$size.jsonl" -Encoding utf8
if($LASTEXITCODE){throw 'extra'}
 $ErrorActionPreference="Continue"
docker logs "vqbench$size-api-1" 2>$null|Where-Object {$_ -like 'BENCH *'}|ForEach-Object {$_.Substring(6)}|Out-File "$base/infer$size.jsonl" -Encoding utf8
$ErrorActionPreference='Stop'
if($LASTEXITCODE){throw 'trace'}
python -B "$base/monitor.py" $size stream
if($LASTEXITCODE){throw 'stream'}
