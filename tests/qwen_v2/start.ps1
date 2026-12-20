$ErrorActionPreference='Stop'
if (Test-Path 'tests/qwen_v2/runner.pid'){throw 'Check prior process'}
$env:OLLAMA_HOST='127.0.0.1:11446'
$env:OLLAMA_NO_CLOUD='1'
$env:OLLAMA_CONTEXT_LENGTH='4096'
$env:OLLAMA_NUM_PARALLEL='1'
$env:OLLAMA_MAX_LOADED_MODELS='1'
$p=Start-Process -FilePath (Get-Command ollama.exe).Source -ArgumentList 'serve' -WindowStyle Hidden -PassThru -RedirectStandardError "$env:TEMP/vqbench-local.err" -RedirectStandardOutput "$env:TEMP/vqbench-local.out"
Start-Sleep -Seconds 3
if($p.HasExited){throw 'Local benchmark server exited'}
$p.Id|Set-Content tests/qwen_v2/runner.pid
docker exec vocura-api-1 python -B -c "import httpx;print(httpx.get('http://host.docker.internal:11446/api/version').json())"
