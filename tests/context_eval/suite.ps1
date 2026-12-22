# Uses no live ports or provider endpoints. Run prepare.py first.
param([ValidateSet("legacy","contextual")][string]$Engine="contextual",
      [string[]]$Tests=@("discover"))
$ErrorActionPreference="Stop"
$env:ENGINE=$Engine
$env:ARM="qwen2.5:3b"
$env:VOCURA_MEDIA_IP="127.0.0.1"
$env:VOCURA_TEST_SECRET="isolated-"+[guid]::NewGuid().ToString("N")
$project="vqverify"+$Engine+[guid]::NewGuid().ToString("N").Substring(0,8)
function Invoke-TestStack {
    docker compose -p $project --env-file tests/context_eval/isolated.conf -f tests/browser/recovery.compose.yaml -f tests/browser/offline.compose.yaml -f tests/browser/direct.compose.yaml -f tests/context_eval/overlay.yaml @args
    if($LASTEXITCODE){throw "Isolated test command failed ($LASTEXITCODE)"}
}
try {
    Invoke-TestStack up -d --pull never --no-build --wait db
    Invoke-TestStack run --rm --no-deps -T --pull never -e DEV_NO_PASSWORD=0 -e HOSPITAL_API_URL= -e OLLAMA_URL=http://127.0.0.1:1 -e SUPERVISOR_LOGIN=supervisor -e SUPERVISOR_PASSWORD=SyntheticTesting908 -e RECEPTION_PASSWORD=SyntheticTesting909 -e MAX_ACTIVE_CALLS=500 -e MAX_CALLS_PER_MINUTE=10000 -e CALLS_PER_ADDRESS_PER_MINUTE=10000 api python -B -m unittest @Tests
} finally {
    Invoke-TestStack down
}
