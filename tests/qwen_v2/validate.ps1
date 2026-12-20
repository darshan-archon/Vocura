param([ValidateSet("3","4")]$size)
$ErrorActionPreference='Stop'
$base='tests/qwen_v2'
& "./$base/stack.ps1" $size up
Start-Sleep -Seconds 14
docker exec "vqbench$size-api-1" python -B -u /bench/validate.py|Out-File "$base/validation$size.jsonl" -Encoding utf8
if($LASTEXITCODE){throw 'Validation failed'}
& "./$base/stack.ps1" $size voice
& "./$base/barge.ps1" $size
