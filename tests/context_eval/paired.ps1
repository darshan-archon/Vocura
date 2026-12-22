param([ValidateSet("api","voice","legacy","extra","switch","audit")][string]$Phase="api",[ValidateSet("3","7","both")][string]$Arm="both")
$ErrorActionPreference = 'Stop'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
$base = "tests/context_eval"
if($Phase -eq "legacy") {$env:ENGINE="legacy"} else {$env:ENGINE="contextual"}
python -B "$base/prepare.py"
if ($LASTEXITCODE) {throw "Preparation failed"}
if (!(Test-Path "$base/runner.pid")) {
    & "./$base/start.ps1"
    if (!(Test-Path "$base/runner.pid")) {throw "Check private Ollama"}
}
$sizes=if ($Arm -eq 'both') {3,7} else {$Arm}
foreach ($size in $sizes) {
    if(docker ps -a --filter "name=vqbench$size-" --format '{{.Names}}') {throw "Benchmark project already exists"}
    try {
        & "./$base/stack.ps1" $size up
        Start-Sleep -Seconds 15
        docker exec "vqbench$size-api-1" python -B -c "import os,model_gate,dialogue_tools; assert model_gate.model()==dialogue_tools.model()=='qwen2.5:${size}b';assert os.environ['VOCURA_CONVERSATION_ENGINE']=='$env:ENGINE'"
        if ($LASTEXITCODE) {throw "Model or engine mismatch"}
        if ($Phase -in @("voice","switch")) {
            $heardFile = if ($Phase -eq "voice") {"quiet"} else {"switch"}
            $serviceFile = if ($Phase -eq "voice") {"spoken"} else {"service"}
            $audioFile = if ($Phase -eq "voice") {"audio"} else {"media"}
            & "./$base/stack.ps1" $size voice
            if(!(Test-Path "$base/quiet.pcm.json")) {
                docker exec "vqbench$size-voice-1" python -B /bench/quiet.py synth | Out-File "$base/quiet.pcm.json" -Encoding utf8
                if($LASTEXITCODE){throw "Speech fixture"}
            }
            docker exec "vqbench$size-voice-1" python -B -u /bench/quiet.py $Phase | Out-File "$base/$heardFile$size.jsonl" -Encoding utf8
            if($LASTEXITCODE){throw "LiveKit replay"}
            docker logs "vqbench$size-voice-1" 2>&1 |ForEach-Object {
                if("$_" -match '^BENCH (\{.+\})$'){$Matches[1]}
            } |Out-File "$base/$audioFile$size.trace.jsonl" -Encoding utf8
            docker exec "vqbench$size-api-1" python -B /bench/grab.py | Out-File "$base/$serviceFile$size.jsonl" -Encoding utf8
            if($LASTEXITCODE){throw "Check audio results"}
        } elseif ($Phase -eq "extra") {
            docker exec "vqbench$size-api-1" python -B -u /bench/extra.py | Out-File "$base/extra$size.jsonl" -Encoding utf8
            if($LASTEXITCODE){throw "Exploratory matrix"}
        } elseif ($Phase -in @("legacy","audit")) {
            docker exec "vqbench$size-api-1" python -B -u /bench/matrix.py audit | Out-File "$base/$Phase$size.jsonl" -Encoding utf8
            if($LASTEXITCODE){throw "Baseline replay"}
        } else {
            python -B "$base/monitor.py" $size api
            if ($LASTEXITCODE){throw "Model run failed"}
        }
        docker logs "vqbench$size-api-1" 2>&1 |ForEach-Object {
            if("$_" -match '^BENCH (\{.+\})$'){$Matches[1]}
        } |Out-File "$base/$Phase$size.trace.jsonl" -Encoding utf8
    } finally {
        if (docker ps -a --filter "name=vqbench$size-db-1" --format '{{.Names}}') {
            & "./$base/stack.ps1" $size down
        }
    }
}
