param([ValidateSet("3","4")]$size, [ValidateSet("up","down","voice","api","logs")]$step)
$ErrorActionPreference="Stop"
$env:ARM=if($size -eq "3"){"qwen2.5:3b"}else{"qwen3.5:4b"}
$env:VOCURA_MEDIA_IP=((Get-Content .env|Where-Object {$_ -match '^VOCURA_MEDIA_IP=[0-9.]+$'}) -split '=')[1]
if($env:VOCURA_MEDIA_IP -notmatch '^(172\.|192\.168\.|10\.)'){throw 'Need local media IP'}
function Invoke-PairedCompose {
 docker compose -p "vqbench$size" --env-file tests/qwen_v2/isolated.conf -f tests/browser/recovery.compose.yaml -f tests/browser/offline.compose.yaml -f tests/browser/direct.compose.yaml -f tests/qwen_v2/overlay.yaml @args
 if($LASTEXITCODE){throw 'Compose error'}
}
$env:VOCURA_TEST_SECRET='isolated-'+[guid]::NewGuid().ToString("N")
if($step -eq 'up'){
 if(docker ps -a --filter "name=vqbench$size-" --format '{{.Names}}'){throw 'Existing run'}
 Invoke-PairedCompose up -d --no-build --pull never --wait api
} else {
 $env:VOCURA_TEST_SECRET=(docker inspect "vqbench$size-db-1" --format '{{json .Config.Env}}'|ConvertFrom-Json|Where-Object {$_ -like 'POSTGRES_PASSWORD=*'}).Substring(18)
 if($env:VOCURA_TEST_SECRET -notlike 'isolated-*'){throw 'Expected isolated db'}
 switch($step){
 'api' { Invoke-PairedCompose exec -T api python -B /bench/run.py }
 'voice' { Invoke-PairedCompose up -d --no-build --pull never --wait --wait-timeout 200 voice }
 'logs' { docker logs "vqbench$size-api-1" 2>&1|Where-Object {$_ -like 'BENCH *'} }
 'down' { Invoke-PairedCompose down }
 }
}
